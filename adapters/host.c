#include "crypto.h"
#include "office.h"

#include <errno.h>
#include <fcntl.h>
#include <readpassphrase.h>
#include <signal.h>
#include <sodium.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define MAX_LINE (512U * 1024U)
#define RPC "CITADEL_RPC "

static const char *program_path;
static volatile sig_atomic_t child_process;

static void forward_signal(int signal_number) {
    if (child_process > 0) kill((pid_t)child_process, signal_number);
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

static int retire_object(const char *encoded_directory, const char *name, FILE *reply) {
    static const char alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-";
    if (strlen(name) != 24 || strspn(name, alphabet) != 24) return 0;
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
    if (count == 2 && strcmp(op, "prompt") == 0) return prompt(reply, strcmp(fields[1], "confirm") == 0);
    if (count == 3 && strcmp(op, "derive") == 0) return derive_key(fields[1], fields[2], reply);
    if (count == 3 && strcmp(op, "sign-checkpoint") == 0) {
        return sign_checkpoint(fields[1], fields[2], reply);
    }
    if (count == 4 && strcmp(op, "verify-checkpoint") == 0) {
        return verify_checkpoint(fields[1], fields[2], fields[3], reply);
    }
    if (count == 2 && strcmp(op, "courier-public") == 0) return courier_public(fields[1], reply);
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
    if (count == 3 && strcmp(op, "directory") == 0) {
        if (strcmp(fields[1], "check") != 0 && strcmp(fields[1], "create") != 0 &&
            strcmp(fields[1], "new") != 0) return 0;
        return private_directory(fields[2], fields[1], reply);
    }
    if (count == 3 && strcmp(op, "retire-object") == 0) return retire_object(fields[1], fields[2], reply);
    if (count == 5 && strcmp(op, "office-parts") == 0) {
        char *source = decode_absolute_path(fields[4]);
        int ok = source != NULL && office_parts(program_path, fields[1], fields[2], fields[3], source, reply);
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
        (count == 5 && (strcmp(op, "seal") == 0 || strcmp(op, "seal-text") == 0 ||
                        strcmp(op, "seal-bytes") == 0))) {
        size_t length = 0;
        char *path = decode_field(fields[count - 1], 4096, &length);
        int ok = 0;
        if (path != NULL && strlen(path) == length && path[0] == '/') {
            ok = count == 4 ? read_object(op, fields[1], fields[2], path, reply) :
                 seal_object(op, fields[1], fields[2], fields[3], path, reply);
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
    program_path = argv[0];
    if (argc == 3 && strcmp(argv[1], "--office-worker") == 0) {
        return sodium_init() < 0 ? 2 : office_worker_main(argv[2]);
    }
    if (argc < 3 || sodium_init() < 0) return 1;
    umask(077);
    struct rlimit core = {0, 0};
    if (setrlimit(RLIMIT_CORE, &core) != 0) return 1;
    int to_child[2], from_child[2];
    if (pipe(to_child) != 0 || pipe(from_child) != 0) return 1;
    pid_t child = fork();
    if (child < 0) return 1;
    if (child == 0) {
        if (dup2(to_child[0], STDIN_FILENO) < 0 || dup2(from_child[1], STDOUT_FILENO) < 0) _exit(127);
        close(to_child[0]); close(to_child[1]); close(from_child[0]); close(from_child[1]);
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
    close(to_child[0]);
    close(from_child[1]);
    signal(SIGPIPE, SIG_IGN);
    FILE *requests = fdopen(from_child[0], "r");
    FILE *replies = fdopen(to_child[1], "w");
    if (requests == NULL || replies == NULL) {
        kill(child, SIGTERM);
        return 1;
    }
    relay(requests, replies);
    fclose(replies);
    fclose(requests);
    int status;
    while (waitpid(child, &status, 0) < 0) {
        if (errno != EINTR) return 1;
    }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
