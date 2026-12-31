#include "crypto.h"
#include "embedding.h"
#include "intake.h"
#include "job.h"
#include "listener.h"
#include "office.h"
#include "pdf.h"
#include "research.h"

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <libproc.h>
#include <pthread.h>
#include <readpassphrase.h>
#include <signal.h>
#include <sodium.h>
#include <stdlib.h>
#include <string.h>
#include <sys/clonefile.h>
#include <sys/event.h>
#include <sys/mount.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define MAX_LINE (512U * 1024U)
#define RPC "CITADEL_RPC "

static const char *program_path;
static const char *runtime_path;
static volatile sig_atomic_t interrupted;
static volatile sig_atomic_t child_process;

static void forward_signal(int signal_number) {
    interrupted = 1;
    if (child_process > 0) kill((pid_t)child_process, signal_number);
}

static int watch_desktop_parent(const char *configured) {
    char *end = NULL;
    long parent = strtol(configured, &end, 10);
    if (end == configured || *end || parent <= 1 || parent != getppid() || getpgrp() != getpid()) return -1;
    int queue = kqueue();
    if (queue < 0) return -1;
    struct kevent event;
    EV_SET(&event, (uintptr_t)parent, EVFILT_PROC, EV_ADD | EV_ONESHOT, NOTE_EXIT, 0, NULL);
    if (fcntl(queue, F_SETFD, FD_CLOEXEC) == 0 && kevent(queue, &event, 1, NULL, 0, NULL) == 0 &&
        parent == getppid()) return queue;
    close(queue);
    return -1;
}

static void *stop_when_desktop_exits(void *argument) {
    int queue = *(int *)argument;
    struct kevent event;
    int count;
    do { count = kevent(queue, NULL, 0, &event, 1, NULL); } while (count < 0 && errno == EINTR);
    close(queue);
    kill(-getpid(), SIGTERM);
    return NULL;
}

static int prompt(FILE *reply, int confirm) {
    char first[1025], second[1025];
    int ok = readpassphrase("Vault passphrase: ", first, sizeof first, RPP_REQUIRE_TTY) != NULL &&
        strlen(first) >= 12 && strlen(first) < sizeof first - 1;
    if (ok && confirm) {
        ok = readpassphrase("Confirm passphrase: ", second, sizeof second, RPP_REQUIRE_TTY) != NULL &&
             strlen(first) == strlen(second) && sodium_memcmp(first, second, strlen(first)) == 0;
    }
    if (ok) {
        fputs("OK ", reply);
        print_encoded(reply, (unsigned char *)first, strlen(first));
        fputc('\n', reply);
    }
    sodium_memzero(first, sizeof first);
    sodium_memzero(second, sizeof second);
    return ok;
}

static int request(FILE *reply) {
    char *line = calloc(MAX_LINE, 1);
    if (line == NULL) return 0;
    size_t size = 0;
    int byte;
    while (size < MAX_LINE - 5 && (byte = fgetc(stdin)) != EOF && byte != 0 && byte != '\n') {
        line[size++] = (char)byte;
    }
    int ok = size > 0 && size < MAX_LINE - 5 &&
        (byte == EOF || (byte == '\n' && fgetc(stdin) == EOF)) && !ferror(stdin);
    if (ok) fprintf(reply, "OK %s\n", line);
    sodium_memzero(line, MAX_LINE);
    free(line);
    return ok;
}

static int private_directory(const char *encoded, const char *mode, FILE *reply) {
    size_t length = 0;
    char *path = decode_field(encoded, 4096, &length);
    if (path == NULL) return 0;
    struct stat st;
    int valid_path = strlen(path) == length && path[0] == '/' && length > 1;
    int ok = valid_path;
    if (ok && strcmp(mode, "check") != 0) {
        ok = mkdir(path, 0700) == 0 || (strcmp(mode, "create") == 0 && errno == EEXIST);
    }
    ok = ok && lstat(path, &st) == 0 && S_ISDIR(st.st_mode) &&
        st.st_uid == geteuid() && (st.st_mode & 07777) == 0700;
    if (ok) fputs("OK ready\n", reply);
    free(path);
    return ok;
}

static int absent_destination(const char *encoded, FILE *reply) {
    size_t length = 0;
    char *path = decode_field(encoded, 4096, &length);
    if (path == NULL) return 0;
    struct stat st;
    int ok = strlen(path) == length && path[0] == '/' && lstat(path, &st) < 0 && errno == ENOENT;
    if (ok) fputs("OK absent\n", reply);
    free(path);
    return ok;
}

static char *decode_absolute_path(const char *encoded) {
    size_t length = 0;
    char *value = decode_field(encoded, 4096, &length);
    if (value != NULL && (strlen(value) != length || value[0] != '/')) {
        free(value);
        return NULL;
    }
    return value;
}

static int opaque_name(const char *name) {
    static const char alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-";
    return strlen(name) == 24 && strspn(name, alphabet) == 24;
}

static int private_stat(const struct stat *st) {
    return S_ISDIR(st->st_mode) && st->st_uid == geteuid() && (st->st_mode & 07777) == 0700;
}

static int path_contains(const char *parent, const char *child) {
    size_t length = strlen(parent);
    return strcmp(parent, "/") == 0 ||
        (strncmp(parent, child, length) == 0 && (child[length] == '/' || child[length] == '\0'));
}

static int separate_snapshot_paths(const char *left, const char *right, FILE *reply) {
    char *lhs = decode_absolute_path(left);
    char *rhs = decode_absolute_path(right);
    char *first = lhs == NULL ? NULL : realpath(lhs, NULL);
    char *second = rhs == NULL ? NULL : realpath(rhs, NULL);
    int ok = first != NULL && second != NULL && !path_contains(first, second) && !path_contains(second, first);
    free(lhs);
    free(rhs);
    free(first);
    free(second);
    if (ok) fputs("OK separate\n", reply);
    return ok;
}

static int canonical_snapshot_parent(const char *encoded, FILE *reply) {
    char *path = decode_absolute_path(encoded);
    char *canonical = path == NULL ? NULL : realpath(path, NULL);
    free(path);
    if (canonical == NULL) return 0;
    struct stat status;
    size_t size = strlen(canonical);
    char encoded_path[sodium_base64_ENCODED_LEN(4096, sodium_base64_VARIANT_ORIGINAL)];
    int ok = size <= 4096 && stat(canonical, &status) == 0 && private_stat(&status);
    if (ok) fprintf(reply, "OK %s\n", sodium_bin2base64(encoded_path, sizeof encoded_path,
        (const unsigned char *)canonical, size, sodium_base64_VARIANT_ORIGINAL));
    free(canonical);
    return ok;
}

static void writable_snapshot_identity(const struct stat *st, char *identity, size_t size) {
    snprintf(identity, size, "writable:%" PRIuMAX ":%" PRIuMAX, (uintmax_t)st->st_dev, (uintmax_t)st->st_ino);
}

static int snapshot_source_identity(const char *encoded, FILE *reply) {
    char *path = decode_absolute_path(encoded);
    if (path == NULL) return 0;
    int fd = open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    free(path);
    if (fd < 0) return 0;
    struct stat source;
    struct statfs volume;
    int ok = fstat(fd, &source) == 0 && private_stat(&source) && fstatfs(fd, &volume) == 0;
    if (ok && (volume.f_flags & MNT_RDONLY) == 0) {
        char identity[80];
        writable_snapshot_identity(&source, identity, sizeof identity);
        fprintf(reply, "OK %s\n", identity);
    } else if (ok) {
        int objects = openat(fd, "objects", O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        struct stat directory;
        struct statfs object_volume;
        ok = objects >= 0 && fstat(objects, &directory) == 0 && private_stat(&directory) &&
            fstatfs(objects, &object_volume) == 0 && (object_volume.f_flags & MNT_RDONLY) != 0 &&
            memcmp(&volume.f_fsid, &object_volume.f_fsid, sizeof volume.f_fsid) == 0;
        if (objects >= 0) close(objects);
        if (ok) {
            fprintf(reply, "OK readonly:%d:%d:%" PRIuMAX ":%" PRIuMAX "\n", volume.f_fsid.val[0], volume.f_fsid.val[1],
                    (uintmax_t)source.st_ino, (uintmax_t)directory.st_ino);
        }
    }
    close(fd);
    return ok;
}

static int retire_snapshot(const char *parent, const char *vault, const char *backup, const char *identity, FILE *reply) {
    if (!opaque_name(vault) || !opaque_name(backup)) return 0;
    char quarantine[64];
    snprintf(quarantine, sizeof quarantine, ".citadel-retired-%s", backup);
    char *path = decode_absolute_path(parent);
    if (path == NULL) return 0;
    int fd = open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    free(path);
    if (fd < 0) return 0;
    struct stat status;
    char actual[80];
    int ok = fstat(fd, &status) == 0 && private_stat(&status) &&
        fstatat(fd, vault, &status, AT_SYMLINK_NOFOLLOW) == 0 && private_stat(&status);
    if (ok) {
        writable_snapshot_identity(&status, actual, sizeof actual);
        ok = strcmp(actual, identity) == 0 && mkdirat(fd, quarantine, 0700) == 0;
    }
    if (ok) {
        int target = openat(fd, quarantine, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        int moved = target >= 0 && fstat(target, &status) == 0 && private_stat(&status) &&
            fsync(fd) == 0 && renameatx_np(fd, vault, target, vault, RENAME_EXCL) == 0;
        if (!moved) unlinkat(fd, quarantine, AT_REMOVEDIR);
        ok = moved && fsync(target) == 0 && fsync(fd) == 0;
        if (target >= 0) close(target);
    }
    close(fd);
    if (ok) fputs("OK retired\n", reply);
    return ok;
}

static int publish_snapshot(const char *parent, const char *kind, const char *vault, FILE *reply) {
    if (!opaque_name(vault) || (strcmp(kind, "backup") != 0 && strcmp(kind, "restore") != 0)) return 0;
    char staging[64];
    snprintf(staging, sizeof staging, ".citadel-%s-%s", kind, vault);
    char *path = decode_absolute_path(parent);
    if (path == NULL) return 0;
    int fd = open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    free(path);
    if (fd < 0) return 0;
    struct stat status;
    int ok = fstat(fd, &status) == 0 && private_stat(&status) &&
        fstatat(fd, staging, &status, AT_SYMLINK_NOFOLLOW) == 0 && private_stat(&status) &&
        renameatx_np(fd, staging, fd, vault, RENAME_EXCL) == 0 && fsync(fd) == 0;
    close(fd);
    if (ok) fputs("OK published\n", reply);
    return ok;
}

static int unlink_owned_file(const char *encoded_directory, const char *name, FILE *reply) {
    char *path = decode_absolute_path(encoded_directory);
    if (path == NULL) return 0;
    int fd = open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    free(path);
    if (fd < 0) return 0;
    struct stat st;
    int ok = fstat(fd, &st) == 0 && st.st_uid == geteuid() && (st.st_mode & 07777) == 0700;
    if (ok && fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW) == 0) {
        ok = S_ISREG(st.st_mode) && st.st_uid == geteuid() && unlinkat(fd, name, 0) == 0;
    } else if (ok) {
        ok = errno == ENOENT;
    }
    close(fd);
    if (ok) fputs("OK retired\n", reply);
    return ok;
}

static int retire_object(const char *encoded_directory, const char *name, FILE *reply) {
    return opaque_name(name) && unlink_owned_file(encoded_directory, name, reply);
}

static int private_snapshot_directory(const char *encoded) {
    char *path = decode_absolute_path(encoded);
    if (path == NULL) return -1;
    int fd = open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    free(path);
    if (fd < 0) return -1;
    struct stat st;
    if (fstat(fd, &st) == 0 && private_stat(&st)) return fd;
    close(fd);
    return -1;
}

static int clone_snapshot_object(const char *base, const char *target, const char *name,
                                 const char *size_text, FILE *reply) {
    if (!opaque_name(name) || *size_text == '\0' || strspn(size_text, "0123456789") != strlen(size_text)) return 0;
    errno = 0;
    uintmax_t size = strtoumax(size_text, NULL, 10);
    if (errno != 0 || size > 2 * MAX_OBJECT) return 0;
    int previous = private_snapshot_directory(base);
    int destination = private_snapshot_directory(target);
    int source = previous < 0 ? -1 : openat(previous, name, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
    struct stat st;
    int ok = source >= 0 && destination >= 0 && fstat(source, &st) == 0 && S_ISREG(st.st_mode) &&
        st.st_uid == geteuid() && (st.st_mode & 07777) == 0600 && st.st_nlink == 1 && (uintmax_t)st.st_size == size;
    if (ok) {
        if (fclonefileat(source, destination, name, CLONE_NOOWNERCOPY) == 0) {
            int copied = openat(destination, name, O_RDWR | O_NOFOLLOW | O_CLOEXEC);
            ok = copied >= 0 && fsync(copied) == 0;
            if (copied >= 0) close(copied);
            if (ok) fputs("OK cloned\n", reply);
            else unlinkat(destination, name, 0);
        } else if (errno == EXDEV || errno == ENOTSUP || errno == EOPNOTSUPP) {
            fputs("OK copy\n", reply);
        } else ok = 0;
    }
    if (source >= 0) close(source);
    if (destination >= 0) close(destination);
    if (previous >= 0) close(previous);
    return ok;
}

static int remove_snapshot_temporary(const char *directory, const char *name, FILE *reply) {
    const char prefix[] = ".kujo-beneath-";
    const size_t prefix_size = sizeof prefix - 1;
    if (strlen(name) != prefix_size + 40 || strncmp(name, prefix, prefix_size) != 0 ||
        strcmp(name + prefix_size + 36, ".tmp") != 0) return 0;
    for (size_t i = 0; i < 36; ++i) {
        char ch = name[prefix_size + i];
        if (i == 8 || i == 13 || i == 18 || i == 23) {
            if (ch != '-') return 0;
        } else if (strchr("0123456789abcdef", ch) == NULL) return 0;
    }
    return unlink_owned_file(directory, name, reply);
}

struct protection_lease {
    const char *path;
    unsigned char expected[crypto_hash_sha256_BYTES];
};

static int protection_lease_valid(void *context) {
    const struct protection_lease *lease = context;
    if (interrupted) return 0;
    int fd = open(lease->path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0 && errno != ENOENT) return 0;
    crypto_hash_sha256_state digest;
    crypto_hash_sha256_init(&digest);
    if (fd >= 0) {
        struct stat st;
        int valid = fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_uid == geteuid() &&
            (st.st_mode & 077) == 0;
        unsigned char buffer[4096];
        size_t total = 0;
        while (valid) {
            ssize_t count = read(fd, buffer, sizeof buffer);
            if (count < 0 && errno == EINTR) continue;
            if (count < 0) valid = 0;
            if (count <= 0) break;
            total += (size_t)count;
            if (total > 98304) { valid = 0; break; }
            crypto_hash_sha256_update(&digest, buffer, (size_t)count);
        }
        close(fd);
        if (!valid) return 0;
    }
    unsigned char actual[crypto_hash_sha256_BYTES];
    crypto_hash_sha256_final(&digest, actual);
    return sodium_memcmp(actual, lease->expected, sizeof actual) == 0;
}

static int model_job(const char *script, const char *protection, const char *expected,
                     const char *encoded, FILE *reply) {
    struct protection_lease lease = {.path = protection};
    if (strlen(expected) != 2 * sizeof lease.expected ||
        sodium_hex2bin(lease.expected, sizeof lease.expected, expected, strlen(expected),
                       NULL, NULL, NULL) != 0) return 0;
    size_t length = 0, used = 0;
    char *data = decode_field(encoded, 65536, &length);
    unsigned char *output = malloc(65536);
    enum job_status status = JOB_FAILED;
    if (data != NULL && output != NULL && length > 0) {
        char *const argv[] = {(char *)runtime_path, "run", "--isolated-imports", "--untrusted",
            "--allow-net-client", "--scheduler-no-timeout", (char *)script, NULL};
        char *const environment[] = {"KUJO_ALLOW_PRIVATE_NETWORK_DESTINATIONS=1",
            "NO_PROXY=127.0.0.1", "no_proxy=127.0.0.1", NULL};
        const struct job_spec job = {runtime_path, argv, environment, 122000,
            256U * 1024U * 1024U, protection_lease_valid, &lease};
        status = run_job(&job, (const unsigned char *)data, length, output, 65536, &used);
    }
    if (status == JOB_CANCELED) fputs("OK canceled\n", reply);
    if (status == JOB_OK) {
        fputs("OK result:", reply);
        print_encoded(reply, output, used);
        fputc('\n', reply);
    }
    if (data != NULL) { sodium_memzero(data, length); free(data); }
    if (output != NULL) { sodium_memzero(output, used); free(output); }
    return status != JOB_FAILED;
}

static int research_job(const char *protection, const char *expected, const char *encoded, FILE *reply) {
    struct protection_lease lease = {.path = protection};
    if (strlen(expected) != 2 * sizeof lease.expected ||
        sodium_hex2bin(lease.expected, sizeof lease.expected, expected, strlen(expected),
                       NULL, NULL, NULL) != 0) return 0;
    size_t length = 0, used = 0;
    char *url = decode_field(encoded, RESEARCH_URL_LIMIT, &length);
    unsigned char *output = malloc(RESEARCH_REPLY_LIMIT);
    enum job_status status = JOB_FAILED;
    if (url != NULL && output != NULL && strlen(url) == length && research_validate_url(url)) {
        char *const argv[] = {(char *)program_path, "--research-worker", NULL};
        char *const environment[] = {NULL};
        const struct job_spec job = {program_path, argv, environment, 9500,
            128U * 1024U * 1024U, protection_lease_valid, &lease};
        status = run_job(&job, (const unsigned char *)url, length, output, RESEARCH_REPLY_LIMIT, &used);
    }
    if (status == JOB_CANCELED) fputs("OK canceled\n", reply);
    if (status == JOB_OK) {
        fputs("OK ", reply);
        fwrite(output, 1, used, reply);
        fputc('\n', reply);
    }
    if (url != NULL) { sodium_memzero(url, length); free(url); }
    if (output != NULL) { sodium_memzero(output, used); free(output); }
    return status != JOB_FAILED;
}

static int resource_usage(FILE *reply) {
    struct rusage_info_v4 host, runtime;
    if (child_process <= 0 ||
        proc_pid_rusage(getpid(), RUSAGE_INFO_V4, (rusage_info_t *)&host) != 0 ||
        proc_pid_rusage((pid_t)child_process, RUSAGE_INFO_V4, (rusage_info_t *)&runtime) != 0) return 0;
    fprintf(reply, "OK %llu:%llu:%llu:%llu\n",
        (unsigned long long)host.ri_phys_footprint, (unsigned long long)runtime.ri_phys_footprint,
        (unsigned long long)(host.ri_user_time + host.ri_system_time),
        (unsigned long long)(runtime.ri_user_time + runtime.ri_system_time));
    return 1;
}

static int rpc(char *line, FILE *reply) {
    char *fields[7];
    size_t count = 0;
    char *remaining = line;
    while (remaining != NULL && count < sizeof fields / sizeof fields[0]) {
        fields[count++] = strsep(&remaining, " ");
    }
    if (remaining != NULL || count == 0) return 0;
    const char *op = fields[0];
    if (count == 1 && strcmp(op, "request") == 0) return request(reply);
    if (count == 2 && strcmp(op, "report-pdf") == 0) return render_report_pdf(fields[1], reply);
    if (count == 2 && (strcmp(op, "import-tree") == 0 || strcmp(op, "import-tree-watch") == 0)) {
        char *source = decode_absolute_path(fields[1]);
        int ok = source != NULL && list_import_tree(source, strcmp(op, "import-tree-watch") == 0, reply);
        free(source);
        return ok;
    }
    if (count == 1 && strcmp(op, "platform-architecture") == 0) {
#if defined(__x86_64__)
        fputs("OK x86_64\n", reply);
#elif defined(__arm64__) || defined(__aarch64__)
        fputs("OK arm64\n", reply);
#else
        fputs("OK unknown\n", reply);
#endif
        return 1;
    }
    if (count == 1 && strcmp(op, "ocr-available") == 0) {
        fputs(document_ocr_available(program_path) ? "OK yes\n" : "OK no\n", reply);
        return 1;
    }
    if (count == 3 && strcmp(op, "embed-texts") == 0) return embed_texts(program_path, fields[1], fields[2], reply);
    if (count == 1 && strcmp(op, "resource-usage") == 0) return resource_usage(reply);
    if (count == 2 && strcmp(op, "prompt") == 0) return prompt(reply, strcmp(fields[1], "confirm") == 0);
    if (count == 3 && strcmp(op, "derive") == 0) return derive_key(fields[1], fields[2], reply);
    if (count == 3 && strcmp(op, "sign-checkpoint") == 0) {
        return sign_checkpoint(fields[1], fields[2], reply);
    }
    if (count == 4 && strcmp(op, "verify-checkpoint") == 0) {
        return verify_checkpoint(fields[1], fields[2], fields[3], reply);
    }
    if (count == 2 && strcmp(op, "courier-public") == 0) return courier_public(fields[1], reply);
    if (count == 2 && (strcmp(op, "courier-binary-digest") == 0 ||
                       strcmp(op, "research-binary-digest") == 0)) {
        size_t size = 0;
        size_t limit = strcmp(op, "research-binary-digest") == 0 ? RESEARCH_CONTENT_LIMIT : 49152;
        char *bytes = decode_field(fields[1], limit, &size);
        if (bytes == NULL || size == 0) { free(bytes); return 0; }
        unsigned char digest[crypto_hash_sha256_BYTES];
        char hex[2 * sizeof digest + 1];
        crypto_hash_sha256(digest, (const unsigned char *)bytes, size);
        sodium_memzero(bytes, size);
        free(bytes);
        fprintf(reply, "OK %zu:%s\n", size, sodium_bin2hex(hex, sizeof hex, digest, sizeof digest));
        return 1;
    }
    if (count == 3 && strcmp(op, "courier-encrypt") == 0) return courier_encrypt(fields[1], fields[2], reply);
    if (count == 3 && strcmp(op, "courier-decrypt") == 0) return courier_decrypt(fields[1], fields[2], reply);
    if (count == 2 && strcmp(op, "salt") == 0 && strcmp(fields[1], "argon2id") == 0) {
        unsigned char salt[crypto_pwhash_SALTBYTES];
        char hex[2 * crypto_pwhash_SALTBYTES + 1];
        randombytes_buf(salt, sizeof salt);
        fprintf(reply, "OK %s\n", sodium_bin2hex(hex, sizeof hex, salt, sizeof salt));
        return 1;
    }
    if (count == 2 && strcmp(op, "destination-absent") == 0) return absent_destination(fields[1], reply);
    if (count == 2 && (strcmp(op, "managed-listen") == 0 || strcmp(op, "managed-stop") == 0)) {
        char *root = decode_absolute_path(fields[1]);
        if (root == NULL) return 0;
        int start = strcmp(op, "managed-listen") == 0;
        int result = start ? managed_listen(root) : managed_stop(root);
        free(root);
        if (result < 0 || (start && result == 0)) return 0;
        fputs(result ? "OK yes\n" : "OK no\n", reply);
        return 1;
    }
    if (count == 3 && strcmp(op, "snapshot-separate") == 0) return separate_snapshot_paths(fields[1], fields[2], reply);
    if (count == 2 && strcmp(op, "snapshot-canonical-parent") == 0) return canonical_snapshot_parent(fields[1], reply);
    if (count == 2 && strcmp(op, "snapshot-source-identity") == 0) return snapshot_source_identity(fields[1], reply);
    if (count == 5 && strcmp(op, "snapshot-retire") == 0) return retire_snapshot(fields[1], fields[2], fields[3], fields[4], reply);
    if (count == 5 && strcmp(op, "snapshot-clone-object") == 0) {
        return clone_snapshot_object(fields[1], fields[2], fields[3], fields[4], reply);
    }
    if (count == 4 && strcmp(op, "snapshot-publish") == 0) return publish_snapshot(fields[1], fields[2], fields[3], reply);
    if (count == 3 && strcmp(op, "snapshot-remove-temp") == 0) return remove_snapshot_temporary(fields[1], fields[2], reply);
    if (count == 3 && strcmp(op, "directory") == 0) {
        if (strcmp(fields[1], "check") != 0 && strcmp(fields[1], "create") != 0 &&
            strcmp(fields[1], "new") != 0) return 0;
        return private_directory(fields[2], fields[1], reply);
    }
    if (count == 3 && strcmp(op, "retire-object") == 0) return retire_object(fields[1], fields[2], reply);
    if (count == 2 && strcmp(op, "research-validate-url") == 0) {
        size_t size = 0;
        char *url = decode_field(fields[1], RESEARCH_URL_LIMIT, &size);
        int ok = url != NULL && strlen(url) == size && research_validate_url(url);
        free(url);
        if (ok) fputs("OK valid\n", reply);
        return ok;
    }
    if (count == 4 && strcmp(op, "research-job") == 0) {
        char *control = decode_absolute_path(fields[1]);
        int ok = control != NULL && research_job(control, fields[2], fields[3], reply);
        free(control);
        return ok;
    }
    if (count == 5 && strcmp(op, "model-job") == 0) {
        char *script = decode_absolute_path(fields[1]);
        char *control = decode_absolute_path(fields[2]);
        int ok = script != NULL && control != NULL && model_job(script, control, fields[3], fields[4], reply);
        free(script);
        free(control);
        return ok;
    }
    if ((count == 5 || count == 6) && (strcmp(op, "document-parts") == 0 || strcmp(op, "office-parts") == 0)) {
        unsigned long long expected = 0;
        if (count == 6) {
            if (strlen(fields[5]) == 0 || strlen(fields[5]) > 10 ||
                strspn(fields[5], "0123456789") != strlen(fields[5])) return 0;
            expected = strtoull(fields[5], NULL, 10);
            if (expected > MAX_OBJECT) return 0;
        }
        char *source = decode_absolute_path(fields[4]);
        int ok = source != NULL && document_parts(program_path, fields[1], fields[2], fields[3],
                                                  source, (size_t)expected, reply);
        free(source);
        return ok;
    }
    if (count == 7 && strcmp(op, "reencrypt") == 0) {
        char *source = decode_absolute_path(fields[3]);
        char *destination = decode_absolute_path(fields[6]);
        int ok = source != NULL && destination != NULL &&
            reencrypt_object(fields[1], fields[2], source, fields[4], fields[5], destination, reply);
        free(source);
        free(destination);
        return ok;
    }
    if (count == 6 && strcmp(op, "extract") == 0) {
        char *source = decode_absolute_path(fields[3]);
        char *destination = decode_absolute_path(fields[4]);
        int ok = source != NULL && destination != NULL &&
            extract_object(fields[1], fields[2], source, destination, fields[5], reply);
        free(source);
        free(destination);
        return ok;
    }
    if ((count == 4 && (strcmp(op, "verify") == 0 || strcmp(op, "preview") == 0)) ||
        ((count == 5 || count == 6) && (strcmp(op, "seal") == 0 || strcmp(op, "seal-text") == 0 ||
                        strcmp(op, "seal-bytes") == 0 || strcmp(op, "seal-import") == 0 ||
                        strcmp(op, "seal-member") == 0))) {
        unsigned long long limit = MAX_OBJECT;
        if (count == 6) {
            if (strlen(fields[5]) == 0 || strlen(fields[5]) > 10 ||
                strspn(fields[5], "0123456789") != strlen(fields[5])) return 0;
            limit = strtoull(fields[5], NULL, 10);
            if (limit > MAX_OBJECT) return 0;
        }
        size_t length = 0;
        char *path = decode_field(fields[count == 4 ? 3 : 4], 4096, &length);
        int ok = 0;
        if (path != NULL && strlen(path) == length && path[0] == '/') {
            ok = count == 4 ? read_object(op, fields[1], fields[2], path, reply) :
                 seal_object(op, fields[1], fields[2], fields[3], path, limit, reply);
        }
        free(path);
        return ok;
    }
    return 0;
}

static void relay(FILE *child, FILE *reply) {
    char *line = calloc(MAX_LINE, 1);
    if (line == NULL) return;
    const size_t prefix = sizeof RPC - 1;
    int continuation = 0;
    while (fgets(line, MAX_LINE, child) != NULL) {
        if (!continuation && strncmp(line, RPC, prefix) == 0) {
            char *newline = strchr(line + prefix, '\n');
            if (newline == NULL) break;
            *newline = '\0';
            if (!rpc(line + prefix, reply)) fputs("ERR operation-failed\n", reply);
            if (fflush(reply) != 0) break;
        } else {
            continuation = strchr(line, '\n') == NULL;
            fputs(line, stdout);
            fflush(stdout);
        }
        sodium_memzero(line, MAX_LINE);
    }
    sodium_memzero(line, MAX_LINE);
    free(line);
}

int main(int argc, char **argv) {
    if (argc == 3 && strcmp(argv[1], "--export-cleanup") == 0) return export_cleanup_worker(argv[2]);
    program_path = argv[0];
    if (argc == 3 && (strcmp(argv[1], "--document-worker") == 0 || strcmp(argv[1], "--office-worker") == 0)) {
        return sodium_init() < 0 ? 2 : document_worker_main(argv[2]);
    }
    if (argc == 2 && strcmp(argv[1], "--research-worker") == 0) {
        return sodium_init() < 0 ? 2 : research_worker();
    }
    if (argc == 2 && strcmp(argv[1], "--embedding-worker") == 0) {
        return sodium_init() < 0 ? 2 : embedding_worker_main();
    }
    if (argc < 3 || sodium_init() < 0) return 1;
    umask(077);
    struct rlimit core = {0, 0};
    if (setrlimit(RLIMIT_CORE, &core) != 0) return 1;
    int background_json = strcmp(argv[1], "--background-supervisor-json") == 0;
    if (background_json || strcmp(argv[1], "--background-supervisor") == 0) {
        if (argc < 4 || getenv("CITADEL_DESKTOP_PARENT") != NULL) return 1;
        int result = detach_listener(background_json);
        if (result >= 0) return result;
        argv++;
    }
    runtime_path = argv[1];
    const char *desktop = getenv("CITADEL_DESKTOP_PARENT");
    int parent_watch = desktop ? watch_desktop_parent(desktop) : -1;
    if (desktop && parent_watch < 0) return 1;
    int to_child[2], from_child[2];
    if (pipe(to_child) != 0 || pipe(from_child) != 0) return 1;
    sigset_t forwarded, previous;
    sigemptyset(&forwarded);
    sigaddset(&forwarded, SIGINT);
    sigaddset(&forwarded, SIGTERM);
    sigaddset(&forwarded, SIGHUP);
    if (sigprocmask(SIG_BLOCK, &forwarded, &previous) != 0) return 1;
    pid_t child = fork();
    if (child < 0) return 1;
    if (child == 0) {
        if (dup2(to_child[0], STDIN_FILENO) < 0 || dup2(from_child[1], STDOUT_FILENO) < 0) _exit(127);
        close(to_child[0]); close(to_child[1]); close(from_child[0]); close(from_child[1]);
        if (sigprocmask(SIG_SETMASK, &previous, NULL) != 0) _exit(127);
        execv(argv[1], argv + 1);
        _exit(127);
    }
    child_process = child;
    struct sigaction action = {0};
    action.sa_handler = forward_signal;
    sigemptyset(&action.sa_mask);
    action.sa_flags = SA_RESTART;
    sigaction(SIGINT, &action, NULL);
    sigaction(SIGTERM, &action, NULL);
    sigaction(SIGHUP, &action, NULL);
    sigprocmask(SIG_SETMASK, &previous, NULL);
    close(to_child[0]);
    close(from_child[1]);
    signal(SIGPIPE, SIG_IGN);
    if (desktop) {
        pthread_t monitor;
        if (pthread_create(&monitor, NULL, stop_when_desktop_exits, &parent_watch) != 0) {
            kill(child, SIGTERM);
            while (waitpid(child, NULL, 0) < 0 && errno == EINTR) {}
            return 1;
        }
        pthread_detach(monitor);
    }
    FILE *requests = fdopen(from_child[0], "r");
    FILE *replies = fdopen(to_child[1], "w");
    if (requests == NULL || replies == NULL) {
        kill(child, SIGTERM);
        return 1;
    }
    relay(requests, replies);
    managed_listener_join();
    fclose(replies);
    fclose(requests);
    int status;
    while (waitpid(child, &status, 0) < 0) {
        if (errno != EINTR) { managed_listener_finish(); return 1; }
    }
    int requested_stop = managed_listener_finish();
    if (requested_stop && WIFSIGNALED(status) && WTERMSIG(status) == SIGTERM) return 0;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
