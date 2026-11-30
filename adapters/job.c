#include "job.h"

#include <errno.h>
#include <libproc.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static long long milliseconds(void) {
    struct timespec time;
    if (clock_gettime(CLOCK_MONOTONIC, &time) != 0) return -1;
    return (long long)time.tv_sec * 1000 + (long long)time.tv_nsec / 1000000;
}

static int allowed(const struct job_spec *spec) {
    return spec->continue_running == NULL || spec->continue_running(spec->context);
}

static int launch_worker(pid_t *pid, int input, int output, const struct job_spec *spec) {
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attributes;
    if (posix_spawn_file_actions_init(&actions) != 0) return 0;
    if (posix_spawnattr_init(&attributes) != 0) {
        posix_spawn_file_actions_destroy(&actions);
        return 0;
    }
    int started = posix_spawnattr_setflags(&attributes, POSIX_SPAWN_CLOEXEC_DEFAULT) == 0 &&
        posix_spawn_file_actions_adddup2(&actions, input, STDIN_FILENO) == 0 &&
        posix_spawn_file_actions_adddup2(&actions, output, STDOUT_FILENO) == 0 &&
        posix_spawn_file_actions_addclose(&actions, STDERR_FILENO) == 0 &&
        posix_spawn(pid, spec->program, &actions, &attributes, spec->argv, spec->environment) == 0;
    posix_spawn_file_actions_destroy(&actions);
    posix_spawnattr_destroy(&attributes);
    return started;
}

enum job_status run_job(const struct job_spec *spec, const unsigned char *data, size_t length,
                        unsigned char *output, size_t capacity, size_t *used) {
    *used = 0;
    if (!allowed(spec)) return JOB_CANCELED;
    int input[2], result[2];
    if (pipe(input) != 0) return JOB_FAILED;
    if (pipe(result) != 0) {
        close(input[0]);
        close(input[1]);
        return JOB_FAILED;
    }
    pid_t pid;
    int started = launch_worker(&pid, input[0], result[1], spec);
    close(input[0]);
    close(result[1]);
    if (!started) {
        close(input[1]);
        close(result[0]);
        return JOB_FAILED;
    }

    long long start = milliseconds();
    size_t sent = 0;
    int complete = 0, canceled = 0;
    if (length == 0) { close(input[1]); input[1] = -1; }
    while (start >= 0 && *used < capacity) {
        long long now = milliseconds();
        if (now < 0 || now - start >= spec->timeout_ms) break;
        if (!allowed(spec)) { canceled = 1; break; }
        if (spec->footprint_limit != 0) {
            struct rusage_info_v4 usage;
            if (proc_pid_rusage(pid, RUSAGE_INFO_V4, (rusage_info_t *)&usage) == 0 &&
                usage.ri_phys_footprint > spec->footprint_limit) break;
        }
        struct pollfd descriptors[] = {{result[0], POLLIN, 0}, {input[1], POLLOUT, 0}};
        int ready = poll(descriptors, 2, 50);
        if (ready == 0 || (ready < 0 && errno == EINTR)) continue;
        if (ready < 0) break;
        if (descriptors[0].revents != 0) {
            ssize_t count = read(result[0], output + *used, capacity - *used);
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
    pid_t waited = 0;
    if (complete) {
        while (waited == 0) {
            if (!allowed(spec)) { canceled = 1; break; }
            long long now = milliseconds();
            if (now < 0 || now - start >= spec->timeout_ms) break;
            waited = waitpid(pid, &status, WNOHANG);
            if (waited < 0 && errno == EINTR) { waited = 0; continue; }
            if (waited == 0) poll(NULL, 0, 10);
        }
        if (waited == 0) kill(pid, SIGKILL);
    }
    if (waited == 0) {
        do { waited = waitpid(pid, &status, 0); } while (waited < 0 && errno == EINTR);
    }
    if (canceled || !allowed(spec)) return JOB_CANCELED;
    if (!complete || sent != length || waited != pid || !WIFEXITED(status) ||
        WEXITSTATUS(status) != 0 || *used == 0) return JOB_FAILED;
    return JOB_OK;
}
