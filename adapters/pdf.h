#ifndef CITADEL_PDF_H
#define CITADEL_PDF_H

#include <stdio.h>

int load_pdf_processor(void);
int collect_pdf_pages(const unsigned char *data, size_t length, FILE *output);

#endif
