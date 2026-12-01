#include "structured.h"
#include "crypto.h"

#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sodium.h>

#define SECTION_LIMIT 512
#define CSV_COLUMNS 128
#define JSON_DEPTH 32
#define JSON_VALUES 8192

struct range { size_t start, end; unsigned ordinal; };

struct source {
    const unsigned char *bytes;
    size_t size, next;
    struct range ranges[SECTION_LIMIT];
    unsigned sections, values;
    const char *label;
};

static unsigned char peek(const struct source *in) {
    return in->next < in->size ? in->bytes[in->next] : 0;
}

static int take(struct source *in, unsigned char token) {
    if (peek(in) != token) return 0;
    ++in->next;
    return 1;
}

static void skip_space(struct source *in) {
    while (peek(in) == ' ' || peek(in) == '\t' || peek(in) == '\n' || peek(in) == '\r') ++in->next;
}

static int range(struct source *in, size_t start, size_t end, unsigned ordinal) {
    if (start == end) return 1;
    if (in->sections == SECTION_LIMIT) return 0;
    in->ranges[in->sections++] = (struct range){start, end, ordinal};
    return 1;
}

static int valid_text(const unsigned char *data, size_t size) {
    for (size_t i = 0; i < size;) {
        unsigned char lead = data[i++];
        if (lead < 128) {
            if (lead < 32 && lead != '\r' && lead != '\n' && lead != '\t') return 0;
            continue;
        }
        unsigned more;
        uint32_t codepoint, minimum;
        if (0xc2 <= lead && lead <= 0xdf) {
            more = 1; codepoint = lead & 0x1f; minimum = 0x80;
        } else if (0xe0 <= lead && lead <= 0xef) {
            more = 2; codepoint = lead & 0x0f; minimum = 0x800;
        } else if (0xf0 <= lead && lead <= 0xf4) {
            more = 3; codepoint = lead & 0x07; minimum = 0x10000;
        } else {
            return 0;
        }
        if (more > size - i) return 0;
        for (unsigned j = 0; j < more; ++j) {
            unsigned char tail = data[i++];
            if ((tail & 0xc0) != 0x80) return 0;
            codepoint = (codepoint << 6) | (tail & 0x3f);
        }
        if (codepoint < minimum || codepoint > 0x10ffff || (0xd800 <= codepoint && codepoint <= 0xdfff)) return 0;
    }
    return 1;
}

static int hex(unsigned char value) {
    if ('0' <= value && value <= '9') return value - '0';
    if ('a' <= value && value <= 'f') return value - 'a' + 10;
    if ('A' <= value && value <= 'F') return value - 'A' + 10;
    return -1;
}

static int unicode_quad(struct source *in, uint32_t *value) {
    *value = 0;
    for (unsigned i = 0; i < 4; ++i) {
        int digit = hex(peek(in));
        if (digit < 0) return 0;
        *value = *value * 16 + (unsigned)digit;
        ++in->next;
    }
    return 1;
}

static int unicode_escape(struct source *in, uint32_t *value) {
    if (!unicode_quad(in, value)) return 0;
    if (*value < 0xd800 || *value > 0xdfff) return 1;
    if (*value > 0xdbff || !take(in, '\\') || !take(in, 'u')) return 0;
    uint32_t low;
    if (!unicode_quad(in, &low) || low < 0xdc00 || low > 0xdfff) return 0;
    *value = 0x10000 + ((*value - 0xd800) << 10) + low - 0xdc00;
    return 1;
}

static void hash_codepoint(crypto_hash_sha256_state *key, uint32_t cp) {
    unsigned char data[4];
    unsigned length;
    if (cp < 0x80) {
        data[0] = (unsigned char)cp;
        length = 1;
    } else if (cp < 0x800) {
        data[0] = 0xc0 | (cp >> 6);
        length = 2;
    } else if (cp < 0x10000) {
        data[0] = 0xe0 | (cp >> 12);
        length = 3;
    } else {
        data[0] = 0xf0 | (cp >> 18);
        length = 4;
    }
    for (unsigned i = 1; i < length; ++i) data[i] = 0x80 | ((cp >> (6 * (length - i - 1))) & 0x3f);
    crypto_hash_sha256_update(key, data, length);
}

static int json_string(struct source *in, crypto_hash_sha256_state *key) {
    if (!take(in, '"')) return 0;
    while (in->next < in->size) {
        unsigned char value = in->bytes[in->next++];
        if (value == '"') return 1;
        if (value < 32) return 0;
        if (value == '\\') {
            unsigned char escaped = peek(in);
            if (!escaped) return 0;
            ++in->next;
            if (escaped == 'u') {
                uint32_t cp;
                if (!unicode_escape(in, &cp)) return 0;
                if (key != NULL) hash_codepoint(key, cp);
                continue;
            }
            const char *tokens = "\"\\/bfnrt";
            const char *found = strchr(tokens, escaped);
            if (found == NULL) return 0;
            value = (const unsigned char[]){'"', '\\', '/', '\b', '\f', '\n', '\r', '\t'}[found - tokens];
        }
        if (key != NULL) crypto_hash_sha256_update(key, &value, 1);
    }
    return 0;
}

static int digit(unsigned char value) { return '0' <= value && value <= '9'; }

static int digits(struct source *in) {
    if (!digit(peek(in))) return 0;
    do { ++in->next; } while (digit(peek(in)));
    return 1;
}

static int number(struct source *in) {
    take(in, '-');
    if (!take(in, '0') && !digits(in)) return 0;
    if (take(in, '.') && !digits(in)) return 0;
    if (take(in, 'e') || take(in, 'E')) {
        if (!take(in, '+')) take(in, '-');
        if (!digits(in)) return 0;
    }
    return 1;
}

static int literal(struct source *in, const char *value) {
    size_t length = strlen(value);
    if (length > in->size - in->next || memcmp(in->bytes + in->next, value, length) != 0) return 0;
    in->next += length;
    return 1;
}

static int json_value(struct source *in, unsigned depth);

static int distinct_key(struct source *in, unsigned char (*keys)[crypto_hash_sha256_BYTES], unsigned count) {
    if (count == SECTION_LIMIT) return 0;
    crypto_hash_sha256_state state;
    crypto_hash_sha256_init(&state);
    int ok = json_string(in, &state);
    if (ok) {
        crypto_hash_sha256_final(&state, keys[count]);
        for (unsigned i = 0; i < count; ++i) {
            if (!memcmp(keys[i], keys[count], crypto_hash_sha256_BYTES)) { ok = 0; break; }
        }
    }
    sodium_memzero(&state, sizeof state);
    return ok;
}

static int json_members(struct source *in, unsigned depth, unsigned char separator,
                        unsigned char (*keys)[crypto_hash_sha256_BYTES]) {
    unsigned count = 0;
    do {
        skip_space(in);
        size_t start = in->next;
        if (keys != NULL) {
            if (!distinct_key(in, keys, count)) return 0;
            skip_space(in);
            if (!take(in, ':')) return 0;
        }
        if (!json_value(in, depth + 1)) return 0;
        if (depth == 0 && !range(in, start, in->next, count + 1)) return 0;
        ++count;
        skip_space(in);
        if (take(in, separator)) return 1;
    } while (take(in, ','));
    return 0;
}

static int json_object(struct source *in, unsigned depth) {
    take(in, '{');
    skip_space(in);
    if (take(in, '}')) return 1;
    unsigned char (*keys)[crypto_hash_sha256_BYTES] = malloc(SECTION_LIMIT * sizeof *keys);
    if (keys == NULL) return 0;
    int ok = json_members(in, depth, '}', keys);
    sodium_memzero(keys, SECTION_LIMIT * sizeof *keys);
    free(keys);
    return ok;
}

static int json_value(struct source *in, unsigned depth) {
    if (depth > JSON_DEPTH || ++in->values > JSON_VALUES) return 0;
    skip_space(in);
    switch (peek(in)) {
        case '"': return json_string(in, NULL);
        case '{': return json_object(in, depth);
        case '[':
            ++in->next;
            skip_space(in);
            return take(in, ']') || json_members(in, depth, ']', NULL);
        case 't': return literal(in, "true");
        case 'f': return literal(in, "false");
        case 'n': return literal(in, "null");
        default: return number(in);
    }
}

static int json(struct source *in) {
    skip_space(in);
    size_t start = in->next;
    unsigned char root = peek(in);
    in->label = root == '{' ? "JSON member" : root == '[' ? "JSON item" : "JSON document";
    if (!json_value(in, 0)) return 0;
    size_t end = in->next;
    skip_space(in);
    if (in->next != in->size) return 0;
    if (in->sections != 0) return 1;
    in->label = "JSON document";
    return range(in, start, end, 1);
}

static int csv_field(struct source *in) {
    if (take(in, '"')) {
        while (in->next < in->size) {
            if (in->bytes[in->next++] == '"' && !take(in, '"')) return 1;
        }
        return 0;
    }
    while (in->next < in->size && peek(in) != ',' && peek(in) != '\n' && peek(in) != '\r') {
        if (peek(in) == '"') return 0;
        ++in->next;
    }
    return 1;
}

static int csv(struct source *in) {
    in->label = "CSV record";
    unsigned rows = 0;
    while (in->next < in->size) {
        if (++rows > SECTION_LIMIT) return 0;
        size_t start = in->next;
        unsigned columns = 0;
        do {
            if (++columns > CSV_COLUMNS || !csv_field(in)) return 0;
        } while (take(in, ','));
        size_t end = in->next;
        if (in->next < in->size) {
            take(in, '\r');
            if (!take(in, '\n')) return 0;
        }
        if (!range(in, start, end, rows)) return 0;
    }
    return 1;
}

static int emit(FILE *out, const char *name, const unsigned char *data, size_t length) {
    return print_encoded(out, (const unsigned char *)name, strlen(name)) &&
        fputc(',', out) != EOF && print_encoded(out, data, length);
}

static size_t characters(struct source *in, size_t end, size_t *bytes, size_t count) {
    for (; *bytes < end; ++*bytes) {
        if ((in->bytes[*bytes] & 0xc0) != 0x80) ++count;
    }
    return count;
}

static int emit_ranges(struct source *in, FILE *out) {
    if (!emit(out, "Structured text", in->bytes, in->size)) return 0;
    size_t bytes = 0, count = 0;
    for (unsigned i = 0; i < in->sections; ++i) {
        const struct range *part = &in->ranges[i];
        size_t start = characters(in, part->start, &bytes, count);
        count = characters(in, part->end, &bytes, start);
        char name[32], span[40];
        snprintf(name, sizeof name, "%s %04u", in->label, part->ordinal);
        int written = snprintf(span, sizeof span, "%zu:%zu", start, count);
        if (written < 0 || (size_t)written >= sizeof span || fputc(';', out) == EOF ||
            !emit(out, name, (const unsigned char *)span, (size_t)written)) return 0;
    }
    return fflush(out) == 0;
}

int structured_format(const char *format) { return !strcmp(format, "json") || !strcmp(format, "csv"); }

int collect_structured(const char *format, const unsigned char *data, size_t size, FILE *output) {
    if (size > STRUCTURED_LIMIT) return 0;
    // Discard only a leading UTF-8 BOM in the textual derivative. The original retains it.
    if (size >= 3 && !memcmp(data, "\xef\xbb\xbf", 3)) { data += 3; size -= 3; }
    if (!valid_text(data, size)) return 0;
    struct source in = {.bytes = data, .size = size};
    int ok = !strcmp(format, "json") ? json(&in) : csv(&in);
    return ok && emit_ranges(&in, output);
}
