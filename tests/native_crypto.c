#include "../adapters/crypto.h"

#include <assert.h>
#include <limits.h>
#include <sodium.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static const char seed[] =
    "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb";
static const char public_key[] =
    "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c";
static const char signature[] =
    "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
    "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00";

static void checkpoint_vector(void) {
    /* RFC 8032 §7.1, Test 2 uses the single octet 0x72. */
    FILE *receipt = tmpfile();
    assert(receipt != NULL);
    assert(sign_checkpoint(seed, "cg==", receipt));
    rewind(receipt);
    char actual[256], expected[256];
    assert(fgets(actual, sizeof actual, receipt) != NULL);
    assert(snprintf(expected, sizeof expected, "OK %s:%s\n", public_key, signature) > 0);
    assert(strcmp(actual, expected) == 0);
    assert(verify_checkpoint(public_key, signature, "cg==", receipt));
    assert(!verify_checkpoint(public_key, signature, "cw==", receipt));
    assert(!verify_checkpoint(seed, signature, "cg==", receipt));
    fclose(receipt);
}

static void inspect_header(const char *path, unsigned char *header, size_t length) {
    FILE *stream = fopen(path, "rb");
    assert(stream != NULL);
    assert(fread(header, 1, length, stream) == length);
    fclose(stream);
}

static void stream_context(void) {
    FILE *receipt = tmpfile();
    assert(receipt != NULL);
    assert(seal_object("seal-text", seed, "test-context", "c3ludGhldGlj", "sealed-first", 64, receipt));
    assert(seal_object("seal-text", seed, "test-context", "c3ludGhldGlj", "sealed-second", 64, receipt));
    assert(read_object("verify", seed, "test-context", "sealed-first", receipt));
    assert(read_object("verify", seed, "test-context", "sealed-second", receipt));
    assert(!read_object("verify", seed, "wrong-context", "sealed-first", receipt));
    assert(!read_object("verify", public_key, "test-context", "sealed-first", receipt));
    unsigned char first[32], second[32];
    inspect_header("sealed-first", first, sizeof first);
    inspect_header("sealed-second", second, sizeof second);
    assert(memcmp(first, second, 8) == 0);
    assert(memcmp(first + 8, second + 8, sizeof first - 8) != 0);
    FILE *cipher = fopen("sealed-first", "rb+");
    assert(cipher != NULL);
    assert(fseek(cipher, -1, SEEK_END) == 0);
    int last = fgetc(cipher);
    assert(last != EOF);
    assert(fseek(cipher, -1, SEEK_END) == 0);
    assert(fputc(last ^ 1, cipher) != EOF);
    assert(fclose(cipher) == 0);
    assert(!read_object("verify", seed, "test-context", "sealed-first", receipt));
    fclose(receipt);
}

static void export_no_replace(void) {
    FILE *receipt = tmpfile();
    assert(receipt != NULL);
    const unsigned char original[] = "synthetic";
    unsigned char hash[crypto_hash_sha256_BYTES];
    char digest[2 * sizeof hash + 1];
    assert(crypto_hash_sha256(hash, original, sizeof original - 1) == 0);
    assert(sodium_bin2hex(digest, sizeof digest, hash, sizeof hash) != NULL);
    FILE *collision = fopen("export-result", "wx");
    assert(collision != NULL && fputs("existing", collision) >= 0 && fclose(collision) == 0);
    assert(!extract_object(seed, "test-context", "sealed-second", "./export-result", digest, receipt));
    unsigned char preserved[8];
    inspect_header("export-result", preserved, sizeof preserved);
    assert(memcmp(preserved, "existing", sizeof preserved) == 0);
    assert(unlink("export-result") == 0);
    assert(extract_object(seed, "test-context", "sealed-second", "./export-result", digest, receipt));
    unsigned char exported[sizeof original - 1];
    inspect_header("export-result", exported, sizeof exported);
    assert(memcmp(exported, original, sizeof exported) == 0);
    fclose(receipt);
}

static void streamed_media_sample(void) {
    enum { SIZE = 180000, EDGE = 30001 };
    unsigned char original[SIZE], sampled[2 * EDGE], hash[crypto_hash_sha256_BYTES];
    char path[PATH_MAX], encoded[sodium_base64_ENCODED_LEN(PATH_MAX, sodium_base64_VARIANT_ORIGINAL)];
    char digest[65], actual[65];
    for (size_t i = 0; i < sizeof original; ++i) original[i] = (unsigned char)(i ^ (i >> 9));
    assert(getcwd(path, sizeof path) != NULL && strlen(path) + sizeof "/media-source" <= sizeof path);
    strcat(path, "/media-source");
    FILE *source = fopen(path, "wb");
    assert(source != NULL && fwrite(original, 1, sizeof original, source) == sizeof original && fclose(source) == 0);
    assert(sodium_bin2base64(encoded, sizeof encoded, (const unsigned char *)path, strlen(path),
                             sodium_base64_VARIANT_ORIGINAL) != NULL);
    FILE *receipt = tmpfile();
    assert(receipt != NULL && seal_object("seal", seed, "sample-context", encoded, "sealed-media", SIZE, receipt));
    assert(read_authenticated_edges(seed, "sample-context", "sealed-media", sampled, SIZE, EDGE, actual));
    assert(memcmp(sampled, original, EDGE) == 0);
    assert(memcmp(sampled + EDGE, original + SIZE - EDGE, EDGE) == 0);
    assert(crypto_hash_sha256(hash, original, SIZE) == 0);
    assert(sodium_bin2hex(digest, sizeof digest, hash, sizeof hash) != NULL && strcmp(actual, digest) == 0);
    assert(!read_authenticated_edges(seed, "sample-context", "sealed-media", sampled, SIZE - 1, EDGE, actual));
    assert(!read_authenticated_edges(seed, "sample-context", "sealed-media", sampled, SIZE + 1, EDGE, actual));
    assert(!read_authenticated_edges(seed, "wrong-scope", "sealed-media", sampled, SIZE, EDGE, actual));
    FILE *cipher = fopen("sealed-media", "rb+");
    assert(cipher != NULL && fseek(cipher, SIZE / 2, SEEK_SET) == 0);
    int middle = fgetc(cipher);
    assert(middle != EOF && fseek(cipher, SIZE / 2, SEEK_SET) == 0);
    assert(fputc(middle ^ 1, cipher) != EOF && fclose(cipher) == 0);
    assert(!read_authenticated_edges(seed, "sample-context", "sealed-media", sampled, SIZE, EDGE, actual));
    fclose(receipt);
}

int main(int argc, char **argv) {
    if (argc == 3 && strcmp(argv[1], "--export-cleanup") == 0) return export_cleanup_worker(argv[2]);
    assert(argc == 2 && chdir(argv[1]) == 0);
    assert(sodium_init() >= 0);
    checkpoint_vector();
    stream_context();
    export_no_replace();
    streamed_media_sample();
    puts("native RFC 8032 vector and authenticated stream checks passed");
    return 0;
}
