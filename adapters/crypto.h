#ifndef CITADEL_CRYPTO_H
#define CITADEL_CRYPTO_H

#include <stdio.h>

#define MAX_PREVIEW (256U * 1024U)
#define MAX_OBJECT (2ULL * 1024ULL * 1024ULL * 1024ULL)
int derive_key(const char *encoded_salt, const char *encoded_passphrase, FILE *reply);
int seal_object(const char *mode, const char *key, const char *context,
                const char *encoded_source, const char *destination, unsigned long long limit, FILE *reply);
int reencrypt_object(const char *old_key_hex, const char *old_context, const char *source_path,
                     const char *new_key_hex, const char *new_context, const char *destination,
                     FILE *reply);
int read_authenticated_bytes(const char *key_hex, const char *context, const char *path,
                             unsigned char *buffer, size_t limit, size_t *size, char digest_hex[65]);
int read_authenticated_edges(const char *key_hex, const char *context, const char *path,
                             unsigned char *buffer, size_t size, size_t edge, char digest_hex[65]);
int read_object(const char *mode, const char *key, const char *context,
                const char *path, FILE *reply);
char *decode_field(const char *encoded, size_t limit, size_t *size);
int print_encoded(FILE *reply, const unsigned char *data, size_t size);

int sign_checkpoint(const char *seed_hex, const char *encoded_message, FILE *reply);
int verify_checkpoint(const char *public_hex, const char *signature_hex,
                      const char *encoded_message, FILE *reply);

int courier_public(const char *seed_hex, FILE *reply);
int courier_encrypt(const char *public_hex, const char *encoded_plaintext, FILE *reply);
int courier_decrypt(const char *seed_hex, const char *encoded_ciphertext, FILE *reply);

int export_cleanup_worker(const char *name);
int extract_object(const char *key, const char *context, const char *source,
                   const char *destination, const char *expected_digest, FILE *reply);

#endif
