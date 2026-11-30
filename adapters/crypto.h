#ifndef CITADEL_CRYPTO_H
#define CITADEL_CRYPTO_H

#include <stdio.h>

#define MAX_PREVIEW (256U * 1024U)
#define MAX_OBJECT (2ULL * 1024ULL * 1024ULL * 1024ULL)
int derive_key(const char *encoded_salt, const char *encoded_passphrase, FILE *reply);
int seal_object(const char *mode, const char *key, const char *context,
                const char *encoded_source, const char *destination, FILE *reply);
int read_object(const char *mode, const char *key, const char *context,
                const char *path, FILE *reply);
char *decode_field(const char *encoded, size_t limit, size_t *size);
void print_encoded(FILE *reply, const unsigned char *data, size_t size);

#endif
