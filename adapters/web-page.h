#ifndef CITADEL_WEB_PAGE_H
#define CITADEL_WEB_PAGE_H

#include <stdio.h>

#define HTML_LIMIT (512U * 1024U)
#define MHTML_LIMIT (2U * 1024U * 1024U)

int collect_html(const unsigned char *data, size_t size, const char *charset, FILE *output);
int collect_mhtml(const unsigned char *data, size_t size, FILE *output);

#endif
