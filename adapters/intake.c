#include "intake.h"
#include "crypto.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { FILE_LIMIT = 16, ENTRY_LIMIT = 128, DEPTH_LIMIT = 8, PATH_LIMIT = 4096 };

static int open_absolute(const char *path, int flags) {
    if (path[0] != '/' || path[1] == '\0') return -1;
    int parent = open("/", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    const char *part = path + 1;
    while (parent >= 0) {
        const char *slash = strchr(part, '/');
        size_t length = slash ? (size_t)(slash - part) : strlen(part);
        if (length == 0 || length > NAME_MAX || (length == 1 && part[0] == '.') ||
            (length == 2 && memcmp(part, "..", 2) == 0)) break;
        char name[NAME_MAX + 1];
        memcpy(name, part, length);
        name[length] = '\0';
        struct stat selected;
        if (fstatat(parent, name, &selected, AT_SYMLINK_NOFOLLOW) != 0) break;
        if (slash || (flags & O_DIRECTORY)) {
            if (!S_ISDIR(selected.st_mode)) break;
        } else if (!S_ISREG(selected.st_mode)) break;
        int next = openat(parent, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC |
                          (slash ? O_DIRECTORY : flags));
        close(parent);
        struct stat opened;
        if (next < 0) return -1;
        if (fstat(next, &opened) != 0 || opened.st_dev != selected.st_dev || opened.st_ino != selected.st_ino) {
            close(next);
            return -1;
        }
        if (!slash) return next;
        parent = next;
        part = slash + 1;
    }
    if (parent >= 0) close(parent);
    return -1;
}

FILE *open_import_file(const char *path) {
    int fd = open_absolute(path, 0);
    if (fd < 0) return NULL;
    struct stat st;
    FILE *file = NULL;
    if (fstat(fd, &st) == 0 && S_ISREG(st.st_mode)) file = fdopen(fd, "rb");
    if (!file) close(fd);
    return file;
}

struct tree {
    char files[FILE_LIMIT][PATH_LIMIT];
    size_t count, entries;
    dev_t device;
};

static int walk(int fd, const char *prefix, size_t depth, struct tree *tree) {
    DIR *directory = fdopendir(fd);
    if (!directory) { close(fd); return 0; }
    int ok = 1;
    while (ok) {
        errno = 0;
        struct dirent *entry = readdir(directory);
        if (!entry) { ok = errno == 0; break; }
        const char *name = entry->d_name;
        if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0) continue;
        struct stat st;
        if (++tree->entries > ENTRY_LIMIT || fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW) != 0 ||
            st.st_dev != tree->device) { ok = 0; break; }
        char path[PATH_LIMIT];
        int length = snprintf(path, sizeof(path), "%s%s%s", prefix, *prefix ? "/" : "", name);
        if (length <= 0 || (size_t)length >= sizeof(path)) { ok = 0; break; }
        if (S_ISDIR(st.st_mode) && depth < DEPTH_LIMIT) {
            int child = openat(fd, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
            struct stat opened;
            if (child < 0) { ok = 0; break; }
            if (fstat(child, &opened) != 0 || opened.st_dev != st.st_dev || opened.st_ino != st.st_ino) {
                close(child);
                ok = 0;
                break;
            }
            ok = walk(child, path, depth + 1, tree);
        } else if (S_ISREG(st.st_mode) && tree->count < FILE_LIMIT) {
            memcpy(tree->files[tree->count++], path, (size_t)length + 1);
        } else {
            ok = 0;
        }
    }
    closedir(directory);
    return ok;
}

static int compare_path(const void *left, const void *right) {
    return strcmp(left, right);
}

int list_import_tree(const char *path, int allow_empty, FILE *reply) {
    int fd = open_absolute(path, O_DIRECTORY);
    if (fd < 0) return 0;
    struct stat root;
    if (fstat(fd, &root) != 0) { close(fd); return 0; }
    struct tree tree = {.device = root.st_dev};
    if (!walk(fd, "", 0, &tree)) return 0;
    if (tree.count == 0) {
        if (allow_empty) fputs("OK empty\n", reply);
        return allow_empty && !ferror(reply);
    }
    qsort(tree.files, tree.count, sizeof(tree.files[0]), compare_path);
    fputs("OK ", reply);
    for (size_t i = 0; i < tree.count; ++i) {
        if (i > 0) fputc(';', reply);
        print_encoded(reply, (const unsigned char *)tree.files[i], strlen(tree.files[i]));
    }
    fputc('\n', reply);
    return !ferror(reply);
}
