#ifndef CITADEL_MEDIA_H
#define CITADEL_MEDIA_H

#include <stdio.h>

#define MEDIA_EDGE (1024U * 1024U)
#define MEDIA_SAMPLE_LIMIT (2U * MEDIA_EDGE + 8U)

int media_format(const char *format);
void media_sample_header(unsigned char header[8], size_t size);
int collect_media(const char *format, const unsigned char *sample, size_t length, FILE *output);
int wave_preview_start(const char *format, size_t *start);
int render_wave_preview(const unsigned char *bytes, size_t length, size_t start, FILE *output);

#endif
