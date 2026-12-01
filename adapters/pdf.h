#ifndef CITADEL_PDF_H
#define CITADEL_PDF_H

#include <stdio.h>
#include <CoreGraphics/CoreGraphics.h>

enum { PDF_PAGE_LIMIT = 64, IMAGE_PAGE_LIMIT = 128 };

int load_pdf_processor(void);
int collect_pdf_pages(const unsigned char *data, size_t length, FILE *output);
int raster_pdf_page(const unsigned char *data, size_t length, size_t page, FILE *output);
int raster_image(const unsigned char *data, size_t length, const char *type, size_t page, FILE *output);
CGImageRef draw_pdf_page(CGPDFPageRef page, size_t max_edge);
int render_report_pdf(const char *encoded, FILE *output);
int pdf_mask_format(const char *format);
int redact_pdf(const unsigned char *data, size_t length, const char *format, FILE *output);

#endif
