#ifndef CITADEL_JOB_H
#define CITADEL_JOB_H

#include <stddef.h>

enum job_status { JOB_FAILED, JOB_OK, JOB_CANCELED };

struct job_spec {
    const char *program;
    char *const *argv;
    char *const *environment;
    long long timeout_ms;
    unsigned long long footprint_limit;
    int (*continue_running)(void *);
    void *context;
};

enum job_status run_job(const struct job_spec *spec, const unsigned char *data, size_t length,
                        unsigned char *output, size_t capacity, size_t *used);

#endif
