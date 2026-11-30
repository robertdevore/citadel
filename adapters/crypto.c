#include "crypto.h"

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

void print_encoded(FILE *reply, const unsigned char *data, size_t size) {
    size_t bound = sodium_base64_encoded_len(size, BASE64);
    char *encoded = malloc(bound);
    if (encoded == NULL) return;
    sodium_bin2base64(encoded, bound, data, size, BASE64);
    fputs(encoded, reply);
    sodium_memzero(encoded, bound);
    free(encoded);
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

static int encrypt_stream(FILE *source, FILE *out, const unsigned char key[32], const char *context,
                   crypto_hash_sha256_state *digest, unsigned long long *total) {
    crypto_secretstream_xchacha20poly1305_state state;
    unsigned char header[crypto_secretstream_xchacha20poly1305_HEADERBYTES], plain[CHUNK];
    int ok = crypto_secretstream_xchacha20poly1305_init_push(&state, header, key) == 0 &&
        fwrite(magic, 1, sizeof magic - 1, out) == sizeof magic - 1 &&
        fwrite(header, 1, sizeof header, out) == sizeof header;
    while (ok) {
        size_t length = fread(plain, 1, sizeof plain, source);
        if (ferror(source) || length + *total > MAX_OBJECT) {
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
                const char *encoded_source, const char *destination, FILE *reply) {
    unsigned char key[32];
    size_t size = 0;
    int inline_text = strcmp(mode, "seal-text") == 0;
    FILE *source = NULL, *output = NULL;
    int ok = 0, created = 0;
    char *value = NULL;
    unsigned long long total = 0;
    crypto_hash_sha256_state digest;
    crypto_hash_sha256_init(&digest);
    if (!stream_key(key, encoded_key)) goto done;
    value = decode_field(encoded_source, inline_text ? MAX_PREVIEW : 4096, &size);
    if (value == NULL) goto done;
    if (inline_text) {
        source = fmemopen(value, size > 0 ? size : 1, "rb");
        if (source != NULL && size == 0) goto done;
    } else if (strlen(value) == size) {
        source = open_regular(value);
    }
    if (source == NULL) goto done;
    int fd = open(destination, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) goto done;
    created = 1;
    output = fdopen(fd, "wb");
    if (output == NULL) {
        close(fd);
        goto done;
    }
    ok = encrypt_stream(source, output, key, context, &digest, &total) &&
         fflush(output) == 0 && fsync(fd) == 0;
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

static int decrypt(FILE *source, const unsigned char key[32], const char *context,
                   crypto_hash_sha256_state *digest, unsigned long long *total,
                   unsigned char *preview) {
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
            complete = length == 0 && fgetc(source) == EOF && !ferror(source);
            break;
        }
        if (tag != MESSAGE || length == 0 || length + *total > MAX_OBJECT) break;
        if (preview != NULL && length + *total > MAX_PREVIEW) break;
        if (preview != NULL) memcpy(preview + *total, plain, (size_t)length);
        crypto_hash_sha256_update(digest, plain, length);
        *total += length;
    }
    sodium_memzero(plain, sizeof plain);
    sodium_memzero(&state, sizeof state);
    return complete;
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
        stream_key(key, encoded_key) && decrypt(source, key, context, &digest, &total, preview);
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
