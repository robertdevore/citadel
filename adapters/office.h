#ifndef CITADEL_OFFICE_H
#define CITADEL_OFFICE_H

#include <stdio.h>

int office_worker_main(const char *format);
int office_parts(const char *program, const char *format, const char *key, const char *context,
                 const char *source, FILE *reply);

#endif
