#ifndef CITADEL_STRUCTURED_H
#define CITADEL_STRUCTURED_H

#include <stdio.h>

#define STRUCTURED_LIMIT (256U * 1024U)

int structured_format(const char *format);
int collect_structured(const char *format, const unsigned char *data, size_t size, FILE *output);

#endif
