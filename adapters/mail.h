#ifndef CITADEL_MAIL_H
#define CITADEL_MAIL_H

#include <stdio.h>

#define MAIL_LIMIT (256U * 1024U)
#define MBOX_LIMIT (1024U * 1024U)

int collect_mail(const char *format, const unsigned char *data, size_t size, FILE *output);

#endif
