/* Test-only interposer. Stop the disposable fixture at a named publication syscall. */
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static const char *basename_of(const char *path) {
    const char *last = strrchr(path, '/');
    return last == NULL ? path : last + 1;
}

static bool matches(const char *expected, const char *prefix, const char *source, const char *target) {
    const char *configured = getenv("CITADEL_TEST_CRASH_TARGET");
    return configured != NULL && strcmp(configured, expected) == 0 &&
        strcmp(basename_of(target), expected) == 0 &&
        strncmp(basename_of(source), prefix, strlen(prefix)) == 0;
}

static void stop_at(bool applicable, const char *boundary, const char *operation) {
    const char *configured = getenv("CITADEL_TEST_CRASH_EDGE");
    if (!applicable || configured == NULL || strcmp(configured, boundary) != 0) return;
    char marker[80];
    int length = snprintf(marker, sizeof(marker), "citadel crash boundary reached %s %s\n", operation, boundary);
    if (length < 1 || (size_t)length >= sizeof(marker) ||
        write(STDERR_FILENO, marker, (size_t)length) != length) _exit(126);
    raise(SIGSTOP);
    const char *resume = getenv("CITADEL_TEST_RESUME_AFTER_STOP");
    if (resume != NULL && strcmp(resume, "1") == 0) return;
    _exit(125);
}

static int intercepted_rename(const char *source, const char *target) {
    bool matched = matches("vault.json", ".kujo-beneath-", source, target) ||
        matches("protection.json", ".kujo-beneath-", source, target);
    stop_at(matched, "before", "rename");
    int result = rename(source, target);
    stop_at(matched && result == 0, "after", "rename");
    return result;
}

static int intercepted_renameat(int source_dir, const char *source, int target_dir, const char *target) {
    bool matched = matches("vault.json", ".kujo-beneath-", source, target) ||
        matches("protection.json", ".kujo-beneath-", source, target);
    stop_at(matched, "before", "renameat");
    int result = renameat(source_dir, source, target_dir, target);
    stop_at(matched && result == 0, "after", "renameat");
    return result;
}

static int intercepted_renameatx(int source_dir, const char *source,
                                int target_dir, const char *target, unsigned int flags) {
    const char *slot = getenv("CITADEL_TEST_CRASH_TARGET");
    bool matched = slot != NULL && (matches(slot, ".citadel-backup-", source, target) ||
                                   matches(slot, ".citadel-restore-", source, target));
    stop_at(matched, "before", "renameatx_np");
    int result = renameatx_np(source_dir, source, target_dir, target, flags);
    stop_at(matched && result == 0, "after", "renameatx_np");
    return result;
}

static int intercepted_renamex(const char *source, const char *target, unsigned int flags) {
    bool matched = matches("synthetic-export.bin", ".citadel-export-", source, target);
    stop_at(matched, "before", "renamex_np");
    int result = renamex_np(source, target, flags);
    stop_at(matched && result == 0, "after", "renamex_np");
    return result;
}

static int intercepted_unlinkat(int directory, const char *name, int flags) {
    const char *target = getenv("CITADEL_TEST_CRASH_TARGET");
    char path[PATH_MAX];
    bool matched = flags == 0 && target != NULL && strlen(target) == 24 &&
        strcmp(name, target) == 0 && fcntl(directory, F_GETPATH, path) == 0 &&
        strcmp(basename_of(path), "objects") == 0;
    int result = unlinkat(directory, name, flags);
    stop_at(matched && result == 0, "after", "unlinkat");
    return result;
}

#define INTERPOSE(replacement, original) \
    __attribute__((used)) static const struct { const void *replacement_address; const void *original_address; } \
    interpose_##original __attribute__((section("__DATA,__interpose"))) = { \
        (const void *)(replacement), (const void *)(original) \
    }

INTERPOSE(intercepted_rename, rename);
INTERPOSE(intercepted_renameat, renameat);
INTERPOSE(intercepted_renameatx, renameatx_np);
INTERPOSE(intercepted_renamex, renamex_np);
INTERPOSE(intercepted_unlinkat, unlinkat);
