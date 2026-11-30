#include "office.h"
#include "crypto.h"

#include <archive.h>
#include <archive_entry.h>
#include <errno.h>
#include <libproc.h>
#include <poll.h>
#include <sandbox.h>
#include <signal.h>
#include <sodium.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define ARCHIVE_LIMIT (16U * 1024U * 1024U)
#define MEMBER_LIMIT (128U * 1024U)
#define XML_LIMIT (288U * 1024U)
#define REPLY_LIMIT (416U * 1024U)
#define ENTRY_COUNT 512
#define NAME_LIMIT 240

static int equal(const char *left, const char *right) { return strcmp(left, right) == 0; }

static int valid_name(const char *name) {
    if (name == NULL || *name == '\0' || *name == '/' || strlen(name) > NAME_LIMIT) return 0;
    const char *part = name;
    for (const char *p = name;; ++p) {
        if (*p == '/' || *p == '\0') {
            size_t length = (size_t)(p - part);
            if (length == 0) return *p == '\0' && p > name && p[-1] == '/';
            if ((length == 1 && part[0] == '.') ||
                (length == 2 && part[0] == '.' && part[1] == '.')) return 0;
            if (*p == '\0') return 1;
            part = p + 1;
        } else if ((unsigned char)*p < 32 || *p == 127 || *p == '\\' || *p == ':') {
            return 0;
        }
    }
}

static int numbered_member(const char *name, const char *prefix) {
    size_t length = strlen(prefix);
    if (strncmp(name, prefix, length) != 0) return 0;
    const char *number = name + length;
    if (*number < '1' || *number > '9') return 0;
    const char *end = number;
    while (*end >= '0' && *end <= '9') ++end;
    return end - number <= 5 && equal(end, ".xml");
}

static int selected(const char *format, const char *name) {
    if (equal(name, "[Content_Types].xml")) return 1;
    if (equal(format, "docx")) return equal(name, "word/document.xml");
    if (equal(format, "xlsx")) {
        return equal(name, "xl/workbook.xml") || equal(name, "xl/_rels/workbook.xml.rels") ||
            equal(name, "xl/sharedStrings.xml") ||
            numbered_member(name, "xl/worksheets/sheet");
    }
    return equal(name, "ppt/presentation.xml") || equal(name, "ppt/_rels/presentation.xml.rels") ||
        numbered_member(name, "ppt/slides/slide");
}

static int read_member(struct archive *zip, struct archive_entry *entry,
                       unsigned char *buffer, size_t available, size_t *size) {
    la_int64_t declared = archive_entry_size(entry);
    if (declared < 1 || (unsigned long long)declared > MEMBER_LIMIT ||
        (unsigned long long)declared > available) return 0;
    size_t total = 0;
    while (total < (size_t)declared) {
        la_ssize_t bytes = archive_read_data(zip, buffer + total, (size_t)declared - total);
        if (bytes <= 0) return 0;
        total += (size_t)bytes;
    }
    unsigned char extra;
    if (archive_read_data(zip, &extra, 1) != 0) return 0;
    *size = total;
    return 1;
}

static int collect(const char *format, const unsigned char *data, size_t length, FILE *output) {
    struct archive *zip = archive_read_new();
    if (zip == NULL) return 0;
    unsigned char *part = malloc(MEMBER_LIMIT);
    char (*names)[NAME_LIMIT + 1] = calloc(ENTRY_COUNT, NAME_LIMIT + 1);
    int ok = part != NULL && names != NULL &&
        archive_read_support_format_zip_seekable(zip) == ARCHIVE_OK &&
        archive_read_open_memory(zip, data, length) == ARCHIVE_OK;
    size_t count = 0, expanded = 0, emitted = 0;
    struct archive_entry *entry;
    while (ok) {
        int status = archive_read_next_header(zip, &entry);
        if (status == ARCHIVE_EOF) break;
        if (status != ARCHIVE_OK || count == ENTRY_COUNT) { ok = 0; break; }
        const char *name = archive_entry_pathname(entry);
        mode_t type = archive_entry_filetype(entry);
        if (!valid_name(name) || (type != AE_IFREG && type != AE_IFDIR) ||
            archive_entry_hardlink(entry) != NULL || archive_entry_symlink(entry) != NULL ||
            archive_entry_is_encrypted(entry)) { ok = 0; break; }
        for (size_t i = 0; i < count; ++i) {
            if (equal(names[i], name)) { ok = 0; break; }
        }
        if (!ok) break;
        strcpy(names[count++], name);
        if (!selected(format, name)) continue;
        size_t size = 0;
        if (type != AE_IFREG || emitted == 64 ||
            !read_member(zip, entry, part, XML_LIMIT - expanded, &size)) { ok = 0; break; }
        expanded += size;
        if (emitted++ > 0) fputc(';', output);
        print_encoded(output, (const unsigned char *)name, strlen(name));
        fputc(',', output);
        print_encoded(output, part, size);
        if (ferror(output)) { ok = 0; break; }
    }
    free(names);
    if (part != NULL) {
        sodium_memzero(part, MEMBER_LIMIT);
        free(part);
    }
    archive_read_free(zip);
    return ok && emitted > 0 && fflush(output) == 0;
}

static int sandbox_worker(void) {
    const struct rlimit cpu = {2, 3};
    char *error = NULL;
    if (setrlimit(RLIMIT_CPU, &cpu) != 0) return 0;
    // This helper performs pure computation. Fail closed if the local
    // macOS worker profile is unavailable.
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
    int status = sandbox_init(kSBXProfilePureComputation, SANDBOX_NAMED, &error);
    if (error != NULL) sandbox_free_error(error);
#pragma clang diagnostic pop
    return status == 0;
}

static int supported(const char *format) {
    return equal(format, "docx") || equal(format, "xlsx") || equal(format, "pptx");
}

int office_worker_main(const char *format) {
    if (!supported(format)) return 2;
    signal(SIGALRM, SIG_DFL);
    alarm(7);
    if (!sandbox_worker()) return 2;
    unsigned char *archive = malloc(ARCHIVE_LIMIT + 1);
    if (archive == NULL) return 2;
    size_t size = fread(archive, 1, ARCHIVE_LIMIT + 1, stdin);
    int ok = !ferror(stdin) && size >= 4 && size <= ARCHIVE_LIMIT &&
        memcmp(archive, "PK\003\004", 4) == 0 && collect(format, archive, size, stdout);
    sodium_memzero(archive, size);
    free(archive);
    return ok ? 0 : 1;
}

static void launch_worker(int input_fd, int output_fd, const char *program, const char *format) {
    int descriptors = getdtablesize();
    if (dup2(input_fd, STDIN_FILENO) < 0 || dup2(output_fd, STDOUT_FILENO) < 0) _exit(2);
    close(STDERR_FILENO);
    for (int i = 3; i < descriptors; ++i) close(i);
    char *const argv[] = {(char *)program, "--office-worker", (char *)format, NULL};
    char *const empty_environment[] = {NULL};
    execve(program, argv, empty_environment);
    _exit(2);
}

static long long milliseconds(void) {
    struct timespec time;
    if (clock_gettime(CLOCK_MONOTONIC, &time) != 0) return -1;
    return (long long)time.tv_sec * 1000 + (long long)time.tv_nsec / 1000000;
}

static int collect_isolated(const char *program, const char *format,
                           const unsigned char *data, size_t length, char *output, size_t *used) {
    int input[2], result[2];
    if (pipe(input) != 0) return 0;
    if (pipe(result) != 0) { close(input[0]); close(input[1]); return 0; }
    pid_t pid = fork();
    if (pid == 0) launch_worker(input[0], result[1], program, format);
    close(input[0]);
    close(result[1]);
    if (pid < 0) { close(input[1]); close(result[0]); return 0; }

    long long start = milliseconds();
    size_t sent = 0;
    int complete = 0;
    while (start >= 0 && *used < REPLY_LIMIT) {
        long long now = milliseconds();
        if (now < 0 || now >= start + 9000) break;
        struct rusage_info_v4 usage;
        if (proc_pid_rusage(pid, RUSAGE_INFO_V4, (rusage_info_t *)&usage) == 0 &&
            usage.ri_phys_footprint > 256U * 1024U * 1024U) break;
        struct pollfd descriptors[] = {{result[0], POLLIN, 0}, {input[1], POLLOUT, 0}};
        int ready = poll(descriptors, 2, 50);
        if (ready == 0 || (ready < 0 && errno == EINTR)) continue;
        if (ready < 0) break;
        if (descriptors[0].revents != 0) {
            ssize_t count = read(result[0], output + *used, REPLY_LIMIT - *used);
            if (count < 0 && errno == EINTR) continue;
            if (count == 0) complete = 1;
            if (count <= 0) break;
            *used += (size_t)count;
        }
        if (descriptors[1].revents != 0) {
            size_t chunk = length - sent;
            if (chunk > 512) chunk = 512;
            ssize_t count = write(input[1], data + sent, chunk);
            if (count < 0 && errno == EINTR) continue;
            if (count <= 0) break;
            sent += (size_t)count;
            if (sent == length) { close(input[1]); input[1] = -1; }
        }
    }
    if (input[1] >= 0) close(input[1]);
    close(result[0]);
    if (!complete) kill(pid, SIGKILL);
    int status;
    pid_t waited;
    do { waited = waitpid(pid, &status, 0); } while (waited < 0 && errno == EINTR);
    if (!complete || sent != length || waited != pid || !WIFEXITED(status) ||
        WEXITSTATUS(status) != 0 || *used == 0) return 0;

    // Treat worker output as untrusted and guarantee a single broker line.
    const char *alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=,;";
    for (size_t i = 0; i < *used; ++i) {
        if (output[i] == '\0' || strchr(alphabet, output[i]) == NULL) return 0;
    }
    return 1;
}

int office_parts(const char *program, const char *format, const char *key, const char *context,
                 const char *source, FILE *reply) {
    if (!supported(format)) return 0;
    unsigned char *archive = malloc(ARCHIVE_LIMIT);
    char *parts = malloc(REPLY_LIMIT);
    char digest[65];
    size_t size = 0, written = 0;
    int ok = archive != NULL && parts != NULL &&
        read_authenticated_bytes(key, context, source, archive, ARCHIVE_LIMIT, &size, digest) &&
        size >= 4 && memcmp(archive, "PK\003\004", 4) == 0 &&
        collect_isolated(program, format, archive, size, parts, &written);
    if (ok) {
        fprintf(reply, "OK %zu:%s:", size, digest);
        fwrite(parts, 1, written, reply);
        fputc('\n', reply);
    }
    if (archive != NULL) {
        sodium_memzero(archive, size);
        free(archive);
    }
    if (parts != NULL) {
        sodium_memzero(parts, written);
        free(parts);
    }
    return ok;
}
