#include "listener.h"

#include <curl/curl.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <sodium.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static volatile sig_atomic_t cancelled;

static void cancel_start(int signal_number) { cancelled = signal_number; }

static long long milliseconds(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return now.tv_sec * 1000LL + now.tv_nsec / 1000000;
}

struct probe {
    const char *proof;
    int matched;
};

static size_t match_proof(char *header, size_t size, size_t count, void *context) {
    static const char name[] = "X-Citadel-Desktop-Proof:";
    struct probe *probe = context;
    size_t length = size * count;
    size_t offset = sizeof name - 1;
    if (length > offset && strncasecmp(header, name, offset) == 0) {
        while (offset < length && (header[offset] == ' ' || header[offset] == '\t')) offset++;
        probe->matched = length - offset == 66 && memcmp(header + offset, probe->proof, 64) == 0 &&
            header[offset + 64] == '\r' && header[offset + 65] == '\n';
    }
    return length;
}

static int listener_port(const char *line, int json) {
    const char *prefix = "http://127.0.0.1:";
    if (json) {
        const char *envelope = "{\"ok\":true,\"result\":{";
        if (strncmp(line, envelope, strlen(envelope)) != 0) return 0;
        line = strstr(line + strlen(envelope), "\"url\":\"");
        if (!line) return 0;
        line += sizeof "\"url\":\"" - 1;
    }
    size_t length = strlen(prefix);
    if (strncmp(line, prefix, length) != 0) return 0;
    const char *digits = line + length;
    char *end;
    long port = strtol(digits, &end, 10);
    const char *suffix = json ? "/\"" : "/  Access code: ";
    if (end == digits || port < 1024 || port > 65535 || strncmp(end, suffix, strlen(suffix)) != 0) return 0;
    return (int)port;
}

static int probe_listener(CURL *curl, int port, const char *proof) {
    char address[32];
    snprintf(address, sizeof address, "http://127.0.0.1:%d/", port);
    struct probe probe = {.proof = proof};
    curl_easy_setopt(curl, CURLOPT_URL, address);
    curl_easy_setopt(curl, CURLOPT_PROXY, "");
    curl_easy_setopt(curl, CURLOPT_NOSIGNAL, 1L);
    curl_easy_setopt(curl, CURLOPT_NOBODY, 1L);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, 250L);
    curl_easy_setopt(curl, CURLOPT_HEADERFUNCTION, match_proof);
    curl_easy_setopt(curl, CURLOPT_HEADERDATA, &probe);
    long status = 0;
    return curl_easy_perform(curl) == CURLE_OK && curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &status) == CURLE_OK &&
        status == 200 && probe.matched;
}

static int await_listener(int fd, pid_t child, const char *proof, int json) {
    char output[512] = {0};
    size_t used = 0;
    int complete = 0, status = 0, reaped = 0, result = 1;
    CURL *curl = curl_easy_init();
    long long deadline = milliseconds() + 10000;
    while (curl != NULL && !cancelled && milliseconds() < deadline) {
        if (!complete) {
            struct pollfd readable = {.fd = fd, .events = POLLIN};
            int events = poll(&readable, 1, 50);
            if (events < 0 && errno != EINTR) break;
            if (events > 0) {
                ssize_t count = read(fd, output + used, sizeof output - used - 1);
                if (count < 0 && errno != EINTR) break;
                if (count > 0) used += (size_t)count;
                char *newline = strchr(output, '\n');
                complete = newline != NULL;
                if (complete) newline[1] = '\0';
                if (!complete && (count == 0 || used == sizeof output - 1)) break;
            }
        } else {
            poll(NULL, 0, 50);
        }
        pid_t observed = waitpid(child, &status, WNOHANG);
        if (observed == child) { reaped = 1; break; }
        if (observed < 0 && errno != EINTR) break;
        int port = complete ? listener_port(output, json) : 0;
        if (port && probe_listener(curl, port, proof) && !cancelled && fputs(output, stdout) >= 0 && fflush(stdout) == 0) {
            result = 0;
            break;
        }
    }
    if (curl != NULL) curl_easy_cleanup(curl);
    if (result != 0 && !reaped) {
        kill(child, SIGTERM);
        while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
    }
    if (result != 0 && WIFEXITED(status) && WEXITSTATUS(status) == 2 && complete && !listener_port(output, json)) {
        fputs(output, stdout);
        result = 2;
    }
    sodium_memzero(output, sizeof output);
    return result;
}

// The launching process returns a CLI exit code. Only the detached supervisor returns -1.
int detach_listener(int json) {
    unsigned char random[32];
    char proof[65];
    randombytes_buf(random, sizeof random);
    sodium_bin2hex(proof, sizeof proof, random, sizeof random);
    sodium_memzero(random, sizeof random);
    int pipe_ends[2];
    if (pipe(pipe_ends) != 0) return 1;
    signal(SIGINT, cancel_start);
    signal(SIGTERM, cancel_start);
    signal(SIGHUP, cancel_start);
    pid_t supervisor = fork();
    if (supervisor == 0) {
        close(pipe_ends[0]);
        signal(SIGINT, SIG_DFL);
        signal(SIGTERM, SIG_DFL);
        signal(SIGHUP, SIG_DFL);
        if (cancelled) _exit(1);
        int null = open("/dev/null", O_RDWR);
        if (setsid() < 0 || null < 0 || dup2(null, STDIN_FILENO) < 0 || dup2(null, STDERR_FILENO) < 0 ||
            dup2(pipe_ends[1], STDOUT_FILENO) < 0 || setenv("CITADEL_DESKTOP_PROOF", proof, 1) != 0) _exit(1);
        close(null);
        close(pipe_ends[1]);
        sodium_memzero(proof, sizeof proof);
        return -1;
    }
    close(pipe_ends[1]);
    signal(SIGPIPE, SIG_IGN);
    int result = supervisor < 0 ? 1 : await_listener(pipe_ends[0], supervisor, proof, json);
    close(pipe_ends[0]);
    sodium_memzero(proof, sizeof proof);
    if (result == 1) {
        if (json) puts("{\"code\":\"operation_failed\",\"error\":\"Citadel could not start the background listener.\",\"ok\":false}");
        else fputs("Citadel could not start the background listener.\n", stderr);
    }
    return result;
}
