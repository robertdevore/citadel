#ifndef CITADEL_OFFICE_H
#define CITADEL_OFFICE_H

#include <stdio.h>

int document_worker_main(const char *format);
int sandbox_document_worker(int graphics);
int document_ocr_available(const char *program);
int document_parts(const char *program, const char *format, const char *key, const char *context,
                 const char *source, size_t expected, FILE *reply);

#endif
