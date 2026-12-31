#include "crypto.h"
#include "intake.h"
#include <errno.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <spawn.h>
#include <sys/socket.h>
#include <sys/wait.h>

#include <fcntl.h>
#include <sodium.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define CHUNK (64U * 1024U)
#define OVERHEAD crypto_secretstream_xchacha20poly1305_ABYTES
#define FINAL crypto_secretstream_xchacha20poly1305_TAG_FINAL
#define MESSAGE crypto_secretstream_xchacha20poly1305_TAG_MESSAGE
#define BASE64 sodium_base64_VARIANT_ORIGINAL

static const unsigned char magic[] = "CITADEL1";

char *decode_field(const char *encoded, size_t limit, size_t *size) {
    char *value = calloc(limit + 1, 1);
    if (value == NULL) return NULL;
    if (sodium_base642bin((unsigned char *)value, limit, encoded, strlen(encoded),
                          NULL, size, NULL, BASE64) != 0) {
        sodium_memzero(value, limit + 1);
        free(value);
        return NULL;
    }
    return value;
}

int print_encoded(FILE *reply, const unsigned char *data, size_t size) {
    size_t bound = sodium_base64_encoded_len(size, BASE64);
    char *encoded = malloc(bound);
    if (encoded == NULL) return 0;
    sodium_bin2base64(encoded, bound, data, size, BASE64);
    int ok = fputs(encoded, reply) != EOF;
    sodium_memzero(encoded, bound);
    free(encoded);
    return ok;
}

int derive_key(const char *encoded_salt, const char *encoded_passphrase, FILE *reply) {
    unsigned char salt[crypto_pwhash_SALTBYTES], key[32];
    char hex[65];
    size_t length = 0;
    char *passphrase = decode_field(encoded_passphrase, 1024, &length);
    int ok = passphrase != NULL && length >= 12 &&
        sodium_hex2bin(salt, sizeof salt, encoded_salt, strlen(encoded_salt),
                       NULL, NULL, NULL) == 0 && strlen(encoded_salt) == 32 &&
        crypto_pwhash(key, sizeof key, passphrase, length, salt, 3, 64U * 1024U * 1024U,
                      crypto_pwhash_ALG_ARGON2ID13) == 0;
    if (ok) fprintf(reply, "OK %s\n", sodium_bin2hex(hex, sizeof hex, key, sizeof key));
    if (passphrase != NULL) {
        sodium_memzero(passphrase, 1025);
        free(passphrase);
    }
    sodium_memzero(key, sizeof key);
    sodium_memzero(hex, sizeof hex);
    return ok;
}

static FILE *open_regular(const char *path) {
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    struct stat st;
    if (fd < 0) return NULL;
    if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
        close(fd);
        return NULL;
    }
    FILE *stream = fdopen(fd, "rb");
    if (stream == NULL) close(fd);
    return stream;
}

static int stream_key(unsigned char key[32], const char *hex) {
    return strlen(hex) == 64 && sodium_hex2bin(key, 32, hex, 64, NULL, NULL, NULL) == 0;
}

static int write_frame(FILE *out, crypto_secretstream_xchacha20poly1305_state *state,
                       const unsigned char *plain, size_t length, unsigned char tag,
                       const char *context) {
    unsigned char frame[CHUNK + OVERHEAD];
    unsigned long long size = 0;
    if (crypto_secretstream_xchacha20poly1305_push(
            state, frame, &size, plain, length,
            (const unsigned char *)context, strlen(context), tag) != 0) return 0;
    unsigned char prefix[3] = {(unsigned char)(size >> 16), (unsigned char)(size >> 8),
                               (unsigned char)size};
    return fwrite(prefix, 1, sizeof prefix, out) == sizeof prefix &&
           fwrite(frame, 1, (size_t)size, out) == size;
}

static int start_encrypted_stream(FILE *out, crypto_secretstream_xchacha20poly1305_state *state,
                                  const unsigned char key[32]) {
    unsigned char header[crypto_secretstream_xchacha20poly1305_HEADERBYTES];
    return crypto_secretstream_xchacha20poly1305_init_push(state, header, key) == 0 &&
           fwrite(magic, 1, sizeof magic - 1, out) == sizeof magic - 1 &&
           fwrite(header, 1, sizeof header, out) == sizeof header;
}

static int encrypt_stream(FILE *source, FILE *out, const unsigned char key[32], const char *context,
                   crypto_hash_sha256_state *digest, unsigned long long *total, unsigned long long limit) {
    crypto_secretstream_xchacha20poly1305_state state;
    unsigned char plain[CHUNK];
    int ok = start_encrypted_stream(out, &state, key);
    while (ok) {
        size_t length = source == NULL ? 0 : fread(plain, 1, sizeof plain, source);
        if ((source != NULL && ferror(source)) || length + *total > limit) {
            ok = 0;
            break;
        }
        if (length == 0) {
            ok = write_frame(out, &state, plain, 0, FINAL, context);
            break;
        }
        *total += length;
        crypto_hash_sha256_update(digest, plain, length);
        ok = write_frame(out, &state, plain, length, MESSAGE, context);
    }
    sodium_memzero(plain, sizeof plain);
    sodium_memzero(&state, sizeof state);
    return ok;
}

static void report(FILE *reply, crypto_hash_sha256_state *digest, unsigned long long total,
                   const unsigned char *preview, size_t preview_size) {
    unsigned char hash[crypto_hash_sha256_BYTES];
    char hex[65];
    crypto_hash_sha256_final(digest, hash);
    fprintf(reply, "OK %llu:%s:", total, sodium_bin2hex(hex, sizeof hex, hash, sizeof hash));
    if (preview_size > 0) print_encoded(reply, preview, preview_size);
    fputc('\n', reply);
}

int seal_object(const char *mode, const char *encoded_key, const char *context,
                const char *encoded_source, const char *destination, unsigned long long limit, FILE *reply) {
    unsigned char key[32];
    size_t size = 0;
    int member = strcmp(mode, "seal-member") == 0;
    int inline_text = member || strcmp(mode, "seal-text") == 0 || strcmp(mode, "seal-bytes") == 0;
    int empty_member = member && strcmp(encoded_source, "-") == 0;
    int batch_file = strcmp(mode, "seal-import") == 0;
    FILE *source = NULL, *output = NULL;
    int ok = 0, created = 0;
    char *value = NULL;
    struct stat before = {0};
    unsigned long long total = 0;
    crypto_hash_sha256_state digest;
    crypto_hash_sha256_init(&digest);
    if (!stream_key(key, encoded_key)) goto done;
    if (!empty_member) {
        value = decode_field(encoded_source, inline_text ? MAX_PREVIEW : 4096, &size);
        if (value == NULL) goto done;
        if (inline_text) {
            if (size == 0 || size > limit) goto done;
            source = fmemopen(value, size, "rb");
        } else if (strlen(value) == size) {
            source = batch_file ? open_import_file(value) : open_regular(value);
        }
        if (source == NULL) goto done;
    }
    if (batch_file && (fstat(fileno(source), &before) != 0 || before.st_size < 0 ||
                      (unsigned long long)before.st_size > limit)) goto done;
    int fd = open(destination, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) goto done;
    created = 1;
    output = fdopen(fd, "wb");
    if (output == NULL) {
        close(fd);
        goto done;
    }
    ok = encrypt_stream(source, output, key, context, &digest, &total, limit) &&
         fflush(output) == 0 && fsync(fd) == 0;
    if (ok && batch_file) {
        struct stat after;
        ok = fstat(fileno(source), &after) == 0 && total == (unsigned long long)before.st_size &&
            after.st_size == before.st_size &&
            after.st_mtimespec.tv_sec == before.st_mtimespec.tv_sec &&
            after.st_mtimespec.tv_nsec == before.st_mtimespec.tv_nsec &&
            after.st_ctimespec.tv_sec == before.st_ctimespec.tv_sec &&
            after.st_ctimespec.tv_nsec == before.st_ctimespec.tv_nsec;
    }
    if (fclose(output) != 0) ok = 0;
done:
    if (source != NULL) fclose(source);
    if (value != NULL) {
        sodium_memzero(value, size);
        free(value);
    }
    sodium_memzero(key, sizeof key);
    if (ok) report(reply, &digest, total, NULL, 0);
    else if (created) unlink(destination);
    sodium_memzero(&digest, sizeof digest);
    return ok;
}

struct stream_sample {
    unsigned char *buffer;
    size_t size, prefix, tail, offset;
};

struct stream_output {
    FILE *file;
    crypto_secretstream_xchacha20poly1305_state *encryption;
    const char *context;
    struct stream_sample *sample;
};

static int sample_edges(struct stream_sample *sample, const unsigned char *plain, size_t length) {
    size_t start = sample->offset;
    if (length > sample->size - start) return 0;
    size_t end = start + length;
    if (start < sample->prefix) {
        size_t limit = end < sample->prefix ? end : sample->prefix;
        memcpy(sample->buffer + start, plain, limit - start);
    }
    if (end > sample->tail) {
        size_t from = start > sample->tail ? start : sample->tail;
        memcpy(sample->buffer + sample->prefix + from - sample->tail, plain + from - start, end - from);
    }
    sample->offset = end;
    return 1;
}

static int emit_plaintext(const struct stream_output *out, const unsigned char *plain,
                          size_t length, unsigned char tag) {
    if (out == NULL) return 1;
    if (out->sample != NULL) return sample_edges(out->sample, plain, length);
    if (out->encryption != NULL) {
        return write_frame(out->file, out->encryption, plain, length, tag, out->context);
    }
    return length == 0 || fwrite(plain, 1, length, out->file) == length;
}

static int decrypt(FILE *source, const unsigned char key[32], const char *context,
                   crypto_hash_sha256_state *digest, unsigned long long *total,
                   unsigned char *preview, size_t preview_limit, const struct stream_output *output) {
    crypto_secretstream_xchacha20poly1305_state state;
    unsigned char actual[sizeof magic - 1], header[crypto_secretstream_xchacha20poly1305_HEADERBYTES];
    unsigned char plain[CHUNK], ciphertext[CHUNK + OVERHEAD];
    int valid = fread(actual, 1, sizeof actual, source) == sizeof actual &&
        memcmp(actual, magic, sizeof actual) == 0 &&
        fread(header, 1, sizeof header, source) == sizeof header &&
        crypto_secretstream_xchacha20poly1305_init_pull(&state, header, key) == 0;
    int complete = 0;
    while (valid) {
        unsigned char size[3], tag;
        unsigned long long length;
        if (fread(size, 1, sizeof size, source) != sizeof size) break;
        size_t count = ((size_t)size[0] << 16) | ((size_t)size[1] << 8) | size[2];
        if (count < OVERHEAD || count > sizeof ciphertext ||
            fread(ciphertext, 1, count, source) != count ||
            crypto_secretstream_xchacha20poly1305_pull(
                &state, plain, &length, &tag, ciphertext, count,
                (const unsigned char *)context, strlen(context)) != 0) break;
        if (tag == FINAL) {
            complete = length == 0 && fgetc(source) == EOF && !ferror(source) &&
                emit_plaintext(output, plain, 0, FINAL);
            break;
        }
        if (tag != MESSAGE || length == 0 || length + *total > MAX_OBJECT) break;
        if (preview != NULL && length + *total > preview_limit) break;
        if (preview != NULL) memcpy(preview + *total, plain, (size_t)length);
        if (!emit_plaintext(output, plain, (size_t)length, MESSAGE)) break;
        crypto_hash_sha256_update(digest, plain, length);
        *total += length;
    }
    sodium_memzero(plain, sizeof plain);
    sodium_memzero(&state, sizeof state);
    return complete;
}

int reencrypt_object(const char *old_key_hex, const char *old_context, const char *source_path,
                     const char *new_key_hex, const char *new_context, const char *destination,
                     FILE *reply) {
    unsigned char old_key[32], new_key[32];
    crypto_secretstream_xchacha20poly1305_state encryption;
    crypto_hash_sha256_state digest;
    unsigned long long total = 0;
    FILE *source = open_regular(source_path);
    int ok = 0, created = 0;
    crypto_hash_sha256_init(&digest);
    if (source == NULL || !stream_key(old_key, old_key_hex) ||
        !stream_key(new_key, new_key_hex)) goto done;
    int fd = open(destination, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) goto done;
    created = 1;
    FILE *output = fdopen(fd, "wb");
    if (output == NULL) {
        close(fd);
        goto done;
    }
    struct stream_output encrypted_output = {.file = output, .encryption = &encryption, .context = new_context};
    ok = start_encrypted_stream(output, &encryption, new_key) &&
         decrypt(source, old_key, old_context, &digest, &total, NULL, 0, &encrypted_output) &&
         fflush(output) == 0 && fsync(fd) == 0;
    if (fclose(output) != 0) ok = 0;
done:
    if (source != NULL) fclose(source);
    if (ok) report(reply, &digest, total, NULL, 0);
    else if (created) unlink(destination);
    sodium_memzero(old_key, sizeof old_key);
    sodium_memzero(new_key, sizeof new_key);
    sodium_memzero(&encryption, sizeof encryption);
    sodium_memzero(&digest, sizeof digest);
    return ok;
}

static int read_authenticated(const char *key_hex, const char *context, const char *path,
                              unsigned char *buffer, size_t limit, size_t *size, char digest_hex[65],
                              const struct stream_output *output) {
    unsigned char key[32], hash[crypto_hash_sha256_BYTES];
    unsigned long long total = 0;
    crypto_hash_sha256_state digest;
    crypto_hash_sha256_init(&digest);
    FILE *source = open_regular(path);
    int ok = source != NULL && stream_key(key, key_hex) &&
        decrypt(source, key, context, &digest, &total, buffer, limit, output);
    if (ok) {
        crypto_hash_sha256_final(&digest, hash);
        sodium_bin2hex(digest_hex, 65, hash, sizeof hash);
    }
    *size = (size_t)total;
    if (source != NULL) fclose(source);
    sodium_memzero(key, sizeof key);
    sodium_memzero(&digest, sizeof digest);
    return ok;
}

int read_authenticated_bytes(const char *key_hex, const char *context, const char *path,
                             unsigned char *buffer, size_t limit, size_t *size, char digest_hex[65]) {
    return read_authenticated(key_hex, context, path, buffer, limit, size, digest_hex, NULL);
}

int read_authenticated_edges(const char *key_hex, const char *context, const char *path,
                             unsigned char *buffer, size_t size, size_t edge, char digest_hex[65]) {
    size_t prefix = size < edge ? size : edge;
    size_t tail = size - prefix < edge ? prefix : size - edge;
    struct stream_sample sample = {.buffer = buffer, .size = size, .prefix = prefix, .tail = tail};
    struct stream_output output = {.sample = &sample};
    size_t observed = 0;
    return read_authenticated(key_hex, context, path, NULL, 0, &observed, digest_hex, &output) && observed == size;
}

int read_object(const char *mode, const char *encoded_key, const char *context,
                const char *path, FILE *reply) {
    unsigned char key[32];
    unsigned long long total = 0;
    crypto_hash_sha256_state digest;
    crypto_hash_sha256_init(&digest);
    int wants_preview = strcmp(mode, "preview") == 0;
    unsigned char *preview = wants_preview ? calloc(MAX_PREVIEW, 1) : NULL;
    FILE *source = open_regular(path);
    int ok = source != NULL && (!wants_preview || preview != NULL) &&
        stream_key(key, encoded_key) && decrypt(source, key, context, &digest, &total, preview, MAX_PREVIEW, NULL);
    if (ok) report(reply, &digest, total, preview, wants_preview ? (size_t)total : 0);
    if (source != NULL) fclose(source);
    if (preview != NULL) {
        sodium_memzero(preview, MAX_PREVIEW);
        free(preview);
    }
    sodium_memzero(key, sizeof key);
    sodium_memzero(&digest, sizeof digest);
    return ok;
}

int sign_checkpoint(const char *seed_hex, const char *encoded_message, FILE *reply) {
    unsigned char seed[crypto_sign_SEEDBYTES], secret[crypto_sign_SECRETKEYBYTES];
    unsigned char public[crypto_sign_PUBLICKEYBYTES], signature[crypto_sign_BYTES];
    char public_hex[2 * crypto_sign_PUBLICKEYBYTES + 1], signature_hex[2 * crypto_sign_BYTES + 1];
    size_t size = 0;
    char *message = decode_field(encoded_message, 4096, &size);
    int ok = message != NULL && stream_key(seed, seed_hex) &&
        crypto_sign_seed_keypair(public, secret, seed) == 0 &&
        crypto_sign_detached(signature, NULL, (unsigned char *)message, size, secret) == 0;
    if (ok) fprintf(reply, "OK %s:%s\n",
        sodium_bin2hex(public_hex, sizeof public_hex, public, sizeof public),
        sodium_bin2hex(signature_hex, sizeof signature_hex, signature, sizeof signature));
    sodium_memzero(seed, sizeof seed);
    sodium_memzero(secret, sizeof secret);
    free(message);
    return ok;
}

int verify_checkpoint(const char *public_hex, const char *signature_hex,
                      const char *encoded_message, FILE *reply) {
    unsigned char public[crypto_sign_PUBLICKEYBYTES], signature[crypto_sign_BYTES];
    size_t size = 0;
    char *message = decode_field(encoded_message, 4096, &size);
    int ok = message != NULL && stream_key(public, public_hex) &&
        strlen(signature_hex) == 2 * sizeof signature &&
        sodium_hex2bin(signature, sizeof signature, signature_hex, strlen(signature_hex),
                       NULL, NULL, NULL) == 0 &&
        crypto_sign_verify_detached(signature, (unsigned char *)message, size, public) == 0;
    if (ok) fputs("OK verified\n", reply);
    free(message);
    return ok;
}

#define MAX_COURIER (96U * 1024U)

static int box_keypair(const char *seed_hex, unsigned char public[32], unsigned char secret[32]) {
    unsigned char seed[crypto_box_SEEDBYTES];
    int ok = stream_key(seed, seed_hex) && crypto_box_seed_keypair(public, secret, seed) == 0;
    sodium_memzero(seed, sizeof seed);
    return ok;
}

int courier_public(const char *seed_hex, FILE *reply) {
    unsigned char public[crypto_box_PUBLICKEYBYTES], secret[crypto_box_SECRETKEYBYTES];
    char hex[2 * crypto_box_PUBLICKEYBYTES + 1];
    int ok = box_keypair(seed_hex, public, secret);
    if (ok) fprintf(reply, "OK %s\n", sodium_bin2hex(hex, sizeof hex, public, sizeof public));
    sodium_memzero(secret, sizeof secret);
    return ok;
}

int courier_encrypt(const char *public_hex, const char *encoded_plaintext, FILE *reply) {
    unsigned char public[crypto_box_PUBLICKEYBYTES];
    size_t size = 0;
    char *plain = decode_field(encoded_plaintext, MAX_COURIER, &size);
    unsigned char *cipher = plain == NULL ? NULL : malloc(size + crypto_box_SEALBYTES);
    int ok = cipher != NULL && stream_key(public, public_hex) &&
        crypto_box_seal(cipher, (unsigned char *)plain, size, public) == 0;
    if (ok) {
        fputs("OK ", reply);
        print_encoded(reply, cipher, size + crypto_box_SEALBYTES);
        fputc('\n', reply);
    }
    if (plain != NULL) {
        sodium_memzero(plain, size);
        free(plain);
    }
    free(cipher);
    return ok;
}

int courier_decrypt(const char *seed_hex, const char *encoded_ciphertext, FILE *reply) {
    unsigned char public[crypto_box_PUBLICKEYBYTES], secret[crypto_box_SECRETKEYBYTES];
    size_t size = 0;
    char *cipher = decode_field(encoded_ciphertext, MAX_COURIER + crypto_box_SEALBYTES, &size);
    unsigned char *plain = cipher == NULL || size <= crypto_box_SEALBYTES ?
        NULL : malloc(size - crypto_box_SEALBYTES);
    int ok = plain != NULL && box_keypair(seed_hex, public, secret) &&
        crypto_box_seal_open(plain, (unsigned char *)cipher, size, public, secret) == 0;
    if (ok) {
        fputs("OK ", reply);
        print_encoded(reply, plain, size - crypto_box_SEALBYTES);
        fputc('\n', reply);
    }
    if (plain != NULL) {
        sodium_memzero(plain, size - crypto_box_SEALBYTES);
        free(plain);
    }
    free(cipher);
    sodium_memzero(secret, sizeof secret);
    return ok;
}

// The cleanup process receives no vault keys, environment or destination path.
// A private socket closes even when the exporting process group is killed.
static int same_stage(int dir, int fd, const char *name) {
    struct stat live, entry;
    return fstat(fd, &live) == 0 && S_ISREG(live.st_mode) && live.st_uid == geteuid() &&
        live.st_nlink == 1 && fstatat(dir, name, &entry, AT_SYMLINK_NOFOLLOW) == 0 &&
        live.st_dev == entry.st_dev && live.st_ino == entry.st_ino;
}

int export_cleanup_worker(const char *name) {
    const char prefix[] = ".citadel-export-";
    if (strncmp(name, prefix, sizeof prefix - 1) || strlen(name) != sizeof prefix - 1 + 16 ||
        strspn(name + sizeof prefix - 1, "0123456789abcdef") != 16 || !same_stage(1, 3, name)) return 1;
    char byte = 'R';
    if (write(0, &byte, 1) != 1) return 1;
    while (read(0, &byte, 1) < 0 && errno == EINTR) {}
    if (same_stage(1, 3, name)) {
        if (unlinkat(1, name, 0) != 0 || fsync(1) != 0) return 1;
    }
    return 0;
}

static pid_t start_cleanup(int dir, int fd, char *name, int control[2]) {
    char executable[PATH_MAX];
    uint32_t capacity = sizeof executable;
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attr;
    if (_NSGetExecutablePath(executable, &capacity) || posix_spawnattr_init(&attr)) return -1;
    pid_t pid = -1;
    if (posix_spawn_file_actions_init(&actions) == 0) {
        char *args[] = {executable, "--export-cleanup", name, NULL}, *env[] = {NULL};
        if (posix_spawnattr_setflags(&attr, POSIX_SPAWN_CLOEXEC_DEFAULT | POSIX_SPAWN_SETPGROUP) == 0 &&
            posix_spawnattr_setpgroup(&attr, 0) == 0 &&
            posix_spawn_file_actions_adddup2(&actions, control[1], 0) == 0 &&
            posix_spawn_file_actions_adddup2(&actions, dir, 1) == 0 &&
            posix_spawn_file_actions_adddup2(&actions, fd, 3) == 0 &&
            posix_spawn(&pid, executable, &actions, &attr, args, env) != 0) pid = -1;
        posix_spawn_file_actions_destroy(&actions);
    }
    posix_spawnattr_destroy(&attr);
    return pid;
}

int extract_object(const char *encoded_key, const char *context, const char *source_path,
                   const char *destination, const char *expected_digest, FILE *reply) {
    unsigned char key[32], hash[crypto_hash_sha256_BYTES];
    char hex[65], stage[40], ready;
    FILE *source = open_regular(source_path), *output = NULL;
    unsigned long long total = 0;
    crypto_hash_sha256_state digest;
    crypto_hash_sha256_init(&digest);
    int ok = 0, dir = -1, fd = -1, control[2] = {-1, -1};
    pid_t worker = -1;
    struct stat parent;
    const char *slash = strrchr(destination, '/');
    if (!source || !stream_key(key, encoded_key) || strlen(expected_digest) != 64 ||
        !slash || !slash[1]) goto done;
    char *directory = strndup(destination, slash - destination);
    if (!directory) goto done;
    dir = open(directory, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    free(directory);
    if (dir < 0 || fstat(dir, &parent) || parent.st_uid != geteuid() ||
        (parent.st_mode & 07777) != 0700 || socketpair(AF_UNIX, SOCK_STREAM, 0, control)) goto done;
    snprintf(stage, sizeof stage, ".citadel-export-%08x%08x", arc4random(), arc4random());
    fd = openat(dir, stage, O_CREAT | O_EXCL | O_NOFOLLOW | O_WRONLY | O_CLOEXEC, 0600);
    if (fd < 0) goto done;
    worker = start_cleanup(dir, fd, stage, control);
    close(control[1]);
    control[1] = -1;
    if (worker < 0 || read(control[0], &ready, 1) != 1 || ready != 'R') goto done;
    int stream = dup(fd);
    if (stream < 0) goto done;
    output = fdopen(stream, "wb");
    if (!output) { close(stream); goto done; }
    struct stream_output plain_output = {.file = output};
    int complete = decrypt(source, key, context, &digest, &total, NULL, 0, &plain_output);
    crypto_hash_sha256_final(&digest, hash);
    sodium_bin2hex(hex, sizeof hex, hash, sizeof hash);
    int synced = complete && strcmp(hex, expected_digest) == 0 && fflush(output) == 0 &&
        fsync(fd) == 0;
    if (fclose(output) == 0 && synced && same_stage(dir, fd, stage) &&
        renameatx_np(dir, stage, dir, slash + 1, RENAME_EXCL) == 0) ok = 1;
done:
    if (fd >= 0) {
        if (!ok && same_stage(dir, fd, stage)) unlinkat(dir, stage, 0);
        close(fd);
    }
    if (control[1] >= 0) close(control[1]);
    if (control[0] >= 0) close(control[0]);
    if (worker > 0) while (waitpid(worker, NULL, 0) < 0 && errno == EINTR) {}
    if (dir >= 0) close(dir);
    if (source != NULL) fclose(source);
    if (ok) fprintf(reply, "OK %llu:%s:\n", total, hex);
    sodium_memzero(key, sizeof key);
    sodium_memzero(&digest, sizeof digest);
    return ok;
}
