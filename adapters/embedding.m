#import <Foundation/Foundation.h>
#import <NaturalLanguage/NaturalLanguage.h>

#include "crypto.h"
#include "embedding.h"
#include "job.h"
#include "office.h"

#include <math.h>
#include <sodium.h>
#include <stdlib.h>
#include <string.h>

enum {
    REVISION = 1,
    DIMENSIONS = 512,
    MAX_TEXTS = 16,
    MAX_TEXT_BYTES = 3072,
    INPUT_LIMIT = 52 * 1024,
    REPLY_LIMIT = 64 * 1024
};

static NSArray<NSNumber *> *normalized_vector(NLEmbedding *model, NSString *text) {
    NSArray<NSNumber *> *vector = [model vectorForString:text];
    if (vector.count != DIMENSIONS) return nil;
    double squares = 0;
    for (NSNumber *number in vector) {
        double value = number.doubleValue;
        if (!isfinite(value)) return nil;
        squares += value * value;
    }
    if (!isfinite(squares) || squares <= 0) return nil;
    double scale = 32767.0 / sqrt(squares);
    NSMutableArray<NSNumber *> *quantized = [NSMutableArray arrayWithCapacity:DIMENSIONS];
    for (NSNumber *number in vector) {
        [quantized addObject:@(lround(number.doubleValue * scale))];
    }
    return quantized;
}

int embedding_worker_main(void) {
    @autoreleasepool {
        NLEmbedding *model = [NLEmbedding sentenceEmbeddingForLanguage:NLLanguageEnglish revision:REVISION];
        // Load the macOS assets and lazy language identifier with a public constant before
        // entering the pure-computation sandbox. No request bytes have been read yet.
        if (model.dimension != DIMENSIONS ||
            !normalized_vector(model, @"A local English sentence initializes the embedding model.") ||
            !sandbox_document_worker(0)) return 2;

        unsigned char bytes[INPUT_LIMIT + 1];
        size_t size = fread(bytes, 1, sizeof bytes, stdin);
        if (ferror(stdin) || size == 0 || size > INPUT_LIMIT) return 2;
        NSData *input = [NSData dataWithBytesNoCopy:bytes length:size freeWhenDone:NO];
        id textList = [NSJSONSerialization JSONObjectWithData:input options:0 error:NULL];
        sodium_memzero(bytes, size);
        if (![textList isKindOfClass:NSArray.class] || [textList count] == 0 || [textList count] > MAX_TEXTS) return 2;
        NSMutableArray *vectors = [NSMutableArray arrayWithCapacity:[textList count]];
        for (id text in textList) {
            if (![text isKindOfClass:NSString.class] ||
                [text lengthOfBytesUsingEncoding:NSUTF8StringEncoding] > MAX_TEXT_BYTES ||
                [[text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet] length] == 0) return 2;
            NSArray *vector = normalized_vector(model, text);
            if (!vector) return 2;
            [vectors addObject:vector];
        }
        NSData *result = [NSJSONSerialization dataWithJSONObject:vectors options:0 error:NULL];
        if (!result || result.length >= REPLY_LIMIT) return 2;
        return fwrite(result.bytes, 1, result.length, stdout) == result.length && fflush(stdout) == 0 ? 0 : 2;
    }
}

int embed_texts(const char *program, const char *encoded, const char *budget, FILE *reply) {
    size_t digits = strspn(budget, "0123456789");
    if (digits == 0 || digits > 4 || budget[digits] != '\0') return 0;
    int timeout = atoi(budget);
    if (timeout < 1 || timeout > 3500) return 0;
    size_t length = 0, used = 0;
    char *input = decode_field(encoded, INPUT_LIMIT, &length);
    unsigned char *output = malloc(REPLY_LIMIT);
    int ok = 0;
    if (input && output) {
        char *const argv[] = {(char *)program, "--embedding-worker", NULL};
        char *const environment[] = {NULL};
        const struct job_spec job = {program, argv, environment, timeout, 256U * 1024U * 1024U, NULL, NULL};
        if (run_job(&job, (const unsigned char *)input, length, output, REPLY_LIMIT, &used) == JOB_OK) {
            ok = fputs("OK ", reply) != EOF && print_encoded(reply, output, used) && fputc('\n', reply) != EOF;
        }
    }
    if (input) { sodium_memzero(input, length); free(input); }
    if (output) { sodium_memzero(output, used); free(output); }
    return ok;
}
