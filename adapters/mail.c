#include "mail.h"
#include "crypto.h"
#include "web-page.h"

#include <sodium.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#define HEADER_LIMIT (32U * 1024U)
#define FIELD_LIMIT 2048
#define TEXT_LIMIT (96U * 1024U)
#define MESSAGE_LIMIT 32
#define ENTITY_LIMIT 64
#define DEPTH_LIMIT 6

struct span { const unsigned char *bytes; size_t size; };

enum field {
    FROM, TO, DATE, SUBJECT, MESSAGE_ID, TYPE, DISPOSITION, ENCODING, CONTENT_LENGTH, CONTENT_ID, FIELD_COUNT
};
static const char *const header_names[] = {
    "From", "To", "Date", "Subject", "Message-ID", "Content-Type",
    "Content-Disposition", "Content-Transfer-Encoding", "Content-Length", "Content-ID"
};

struct headers {
    char values[FIELD_COUNT][FIELD_LIMIT + 1];
    unsigned seen;
};

struct mail_output {
    FILE *file;
    unsigned int message, entities, text_parts, emitted;
    size_t bytes;
    int mbox;
};

static int space(unsigned char value) { return value == ' ' || value == '\t'; }

static struct span trim(struct span value) {
    while (value.size && space(value.bytes[0])) { ++value.bytes; --value.size; }
    while (value.size && space(value.bytes[value.size - 1])) --value.size;
    return value;
}

static int equal(struct span value, const char *text) {
    return value.size == strlen(text) && strncasecmp((const char *)value.bytes, text, value.size) == 0;
}

static struct span line(struct span *remaining) {
    struct span part = *remaining;
    const unsigned char *next = memchr(part.bytes, '\n', part.size);
    if (next == NULL) {
        remaining->bytes += remaining->size;
        remaining->size = 0;
        return part;
    }
    part.size = (size_t)(next - part.bytes);
    remaining->bytes = next + 1;
    remaining->size -= part.size + 1;
    if (part.size && part.bytes[part.size - 1] == '\r') --part.size;
    return part;
}

static int field_name(struct span name) {
    for (size_t i = 0; i < name.size; ++i) {
        if (name.bytes[i] < 33 || name.bytes[i] > 126) return 0;
    }
    return name.size > 0;
}

static int parse_headers(struct span *body, struct headers *headers) {
    size_t initial = body->size;
    int previous = -1, observed = 0;
    while (body->size != 0) {
        struct span part = line(body);
        if (initial - body->size > HEADER_LIMIT) return 0;
        if (part.size == 0) return 1;
        for (size_t i = 0; i < part.size; ++i) {
            if ((part.bytes[i] < 32 && part.bytes[i] != '\t') || part.bytes[i] == 127) return 0;
        }
        int continuation = space(part.bytes[0]);
        if (!continuation) {
            const unsigned char *colon = memchr(part.bytes, ':', part.size);
            if (colon == NULL) return 0;
            struct span name = {part.bytes, (size_t)(colon - part.bytes)};
            if (!field_name(name)) return 0;
            previous = -1;
            for (int i = 0; i < FIELD_COUNT; ++i) {
                if (equal(name, header_names[i])) { previous = i; break; }
            }
            if (previous >= 0) {
                unsigned bit = 1U << previous;
                if ((headers->seen & bit) != 0) {
                    if (previous >= TYPE) return 0;
                    previous = -1;
                } else {
                    headers->seen |= bit;
                }
            }
            part = (struct span){colon + 1, part.size - name.size - 1};
            observed = 1;
        } else if (!observed) {
            return 0;
        }
        if (previous < 0) continue;
        part = trim(part);
        char *target = headers->values[previous];
        size_t used = strlen(target);
        if (used && part.size) {
            if (used == FIELD_LIMIT) return 0;
            target[used++] = ' ';
        }
        if (part.size > FIELD_LIMIT - used) return 0;
        memcpy(target + used, part.bytes, part.size);
        target[used + part.size] = '\0';
    }
    return 0;
}

static int mime_token(unsigned char ch) {
    return ch > 32 && ch < 127 && strchr("()<>@,;:\\\"/[]?=", ch) == NULL;
}

struct mime {
    char value[64];
    char boundary[71];
    char charset[40];
    char start[256];
    int named;
};

static int read_parameter(const char **cursor, char *output, size_t capacity) {
    size_t used = 0;
    const char *at = *cursor;
    int quoted = *at == '"';
    if (quoted) {
        ++at;
        while (*at != '"') {
            if (*at == '\\') ++at;
            if (*at == '\0' || used + 1 >= capacity) return 0;
            output[used++] = *at++;
        }
        ++at;
    } else {
        while (mime_token((unsigned char)*at)) {
            if (used + 1 >= capacity) return 0;
            output[used++] = *at++;
        }
    }
    output[used] = '\0';
    *cursor = at;
    return quoted || used != 0;
}

static int parse_mime(const char *value, struct mime *mime) {
    const char *p = value;
    while (mime_token((unsigned char)*p) || *p == '/') ++p;
    if (p == value || (size_t)(p - value) >= sizeof mime->value) return 0;
    memcpy(mime->value, value, (size_t)(p - value));
    while (space((unsigned char)*p)) ++p;
    while (*p) {
        if (*p++ != ';') return 0;
        while (space((unsigned char)*p)) ++p;
        const char *name = p;
        while (mime_token((unsigned char)*p)) ++p;
        struct span key = {(const unsigned char *)name, (size_t)(p - name)};
        while (space((unsigned char)*p)) ++p;
        if (*p++ != '=' || key.size == 0) return 0;
        while (space((unsigned char)*p)) ++p;
        char parameter[FIELD_LIMIT + 1];
        if (!read_parameter(&p, parameter, sizeof parameter)) return 0;
        if (equal(key, "boundary")) {
            if (*mime->boundary || !*parameter || strlen(parameter) >= sizeof mime->boundary) return 0;
            if (parameter[strlen(parameter) - 1] == ' ' ||
                strspn(parameter, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'()+_,-./:=? ") != strlen(parameter)) {
                return 0;
            }
            strcpy(mime->boundary, parameter);
        } else if (equal(key, "charset")) {
            if (*mime->charset || !*parameter || strlen(parameter) >= sizeof mime->charset) return 0;
            strcpy(mime->charset, parameter);
        } else if (equal(key, "start")) {
            if (*mime->start || !*parameter || strlen(parameter) >= sizeof mime->start) return 0;
            strcpy(mime->start, parameter);
        } else if (equal(key, "filename") || equal(key, "name") ||
                   (key.size >= 9 && strncasecmp(name, "filename*", 9) == 0) ||
                   (key.size >= 5 && strncasecmp(name, "name*", 5) == 0)) {
            mime->named = 1;
        }
        while (space((unsigned char)*p)) ++p;
    }
    return 1;
}

static int hex(unsigned char ch) {
    if ('0' <= ch && ch <= '9') return ch - '0';
    if ('A' <= ch && ch <= 'F') return ch - 'A' + 10;
    if ('a' <= ch && ch <= 'f') return ch - 'a' + 10;
    return -1;
}

static int quoted_printable(struct span source, unsigned char *target, size_t limit, size_t *used) {
    *used = 0;
    for (size_t i = 0; i < source.size; ++i) {
        unsigned char ch = source.bytes[i];
        if (ch == '=') {
            size_t left = source.size - i;
            if (left >= 2 && source.bytes[i + 1] == '\n') { ++i; continue; }
            if (left >= 3 && source.bytes[i + 1] == '\r' && source.bytes[i + 2] == '\n') { i += 2; continue; }
            if (left < 3) return 0;
            int hi = hex(source.bytes[i + 1]), lo = hex(source.bytes[i + 2]);
            if (hi < 0 || lo < 0) return 0;
            ch = (unsigned char)(hi * 16 + lo);
            i += 2;
        }
        if (*used == limit) return 0;
        target[(*used)++] = ch;
    }
    return 1;
}

static int utf8_text(struct span data, const char *charset, unsigned char *target, size_t limit, size_t *used) {
    int ascii = strcasecmp(charset, "us-ascii") == 0;
    int latin = strcasecmp(charset, "iso-8859-1") == 0;
    *used = 0;
    for (size_t i = 0; i < data.size; ++i) {
        unsigned char ch = data.bytes[i];
        if (ch == '\r' && i + 1 < data.size && data.bytes[i + 1] == '\n') continue;
        if ((ch < 32 && ch != '\n' && ch != '\t') || ch == 127 || (ascii && ch >= 128)) return 0;
        if (latin && ch >= 128) {
            if (ch < 160 || limit - *used < 2) return 0;
            target[(*used)++] = 0xc0 | (ch >> 6);
            ch = 0x80 | (ch & 0x3f);
        }
        if (*used == limit) return 0;
        target[(*used)++] = ch;
    }
    return 1;
}

static int supported_charset(const char *charset) {
    return !*charset || !strcasecmp(charset, "utf-8") ||
        !strcasecmp(charset, "us-ascii") || !strcasecmp(charset, "iso-8859-1");
}

static int base64_text(struct span source, const char *ignore, unsigned char *target, size_t *used) {
    const char *start = (const char *)source.bytes;
    const char *end = NULL;
    return sodium_base642bin(target, source.size, start, source.size, ignore, used, &end,
                             sodium_base64_VARIANT_ORIGINAL) == 0 && end == start + source.size;
}

static size_t encoded_word(const char *word, unsigned char *text, size_t limit, size_t *written) {
    if (strncmp(word, "=?", 2) != 0) return 0;
    const char *charset = word + 2;
    const char *marker = strchr(charset, '?');
    if (marker == NULL || marker == charset || marker - charset >= 40 || !marker[1] || marker[2] != '?') return 0;
    const char *source = marker + 3;
    const char *end = strstr(source, "?=");
    if (end == NULL || end == source || end + 2 - word > 75 || strcspn(source, " ?\t\r\n") < (size_t)(end - source)) return 0;
    char name[40] = {0};
    memcpy(name, charset, (size_t)(marker - charset));
    if (!supported_charset(name)) return 0;
    unsigned char bytes[75];
    size_t used = 0;
    struct span encoded = {(const unsigned char *)source, (size_t)(end - source)};
    int ok = 0;
    if (marker[1] == 'b' || marker[1] == 'B') {
        ok = base64_text(encoded, NULL, bytes, &used);
    } else if (marker[1] == 'q' || marker[1] == 'Q') {
        unsigned char payload[75];
        for (size_t i = 0; i < encoded.size; ++i) payload[i] = source[i] == '_' ? ' ' : (unsigned char)source[i];
        ok = quoted_printable((struct span){payload, encoded.size}, bytes, sizeof bytes, &used);
        sodium_memzero(payload, sizeof payload);
    }
    if (ok && (memchr(bytes, '\n', used) || memchr(bytes, '\r', used))) ok = 0;
    if (ok) ok = utf8_text((struct span){bytes, used}, name, text, limit, written);
    sodium_memzero(bytes, sizeof bytes);
    return ok ? (size_t)(end + 2 - word) : 0;
}

static int header_text(const char *value, unsigned char *target, size_t limit, size_t *used) {
    *used = 0;
    int encoded = 0;
    while (*value) {
        const char *word = value;
        if (encoded) while (space((unsigned char)*word)) ++word;
        size_t written = 0;
        size_t consumed = encoded_word(word, target + *used, limit - *used, &written);
        if (consumed) {
            value = word + consumed;
            *used += written;
            encoded = 1;
        } else {
            if (*used == limit) return 0;
            target[(*used)++] = (unsigned char)*value++;
            encoded = 0;
        }
    }
    return 1;
}

static int emit(struct mail_output *out, const char *name, const unsigned char *bytes, size_t size) {
    if (size == 0) return 1;
    if (size > TEXT_LIMIT - out->bytes) return 0;
    if ((out->emitted && fputc(';', out->file) == EOF) ||
        !print_encoded(out->file, (const unsigned char *)name, strlen(name)) ||
        fputc(',', out->file) == EOF || !print_encoded(out->file, bytes, size)) return 0;
    ++out->emitted;
    out->bytes += size;
    return 1;
}

static void unquote_mbox(struct span *body, unsigned char *buffer) {
    struct span original = *body;
    size_t used = 0;
    while (original.size) {
        const unsigned char *start = original.bytes;
        struct span part = line(&original);
        size_t quotes = 0;
        while (quotes < part.size && start[quotes] == '>') ++quotes;
        if (quotes && part.size - quotes >= 5 && memcmp(start + quotes, "From ", 5) == 0) ++start;
        size_t count = (size_t)(original.bytes - start);
        memmove(buffer + used, start, count);
        used += count;
    }
    *body = (struct span){buffer, used};
}

static int plain_text(struct span body, const char *encoding, const char *charset, struct mail_output *out) {
    if (!supported_charset(charset)) return 1;
    size_t capacity = body.size ? body.size : 1;
    unsigned char *decoded = malloc(capacity);
    unsigned char *text = malloc(TEXT_LIMIT);
    int ok = decoded != NULL && text != NULL;
    size_t decoded_size = body.size;
    if (ok && strcasecmp(encoding, "base64") == 0) {
        ok = base64_text(body, " \t\r\n", decoded, &decoded_size);
        body = (struct span){decoded, decoded_size};
    } else if (ok && strcasecmp(encoding, "quoted-printable") == 0) {
        if (out->mbox) unquote_mbox(&body, decoded);
        ok = quoted_printable(body, decoded, body.size, &decoded_size);
        body = (struct span){decoded, decoded_size};
    } else if (ok && out->mbox) {
        unquote_mbox(&body, decoded);
    }
    size_t written = 0;
    if (ok) ok = utf8_text(body, charset, text, TEXT_LIMIT, &written);
    size_t significant = 0;
    while (ok && significant < written && (space(text[significant]) || text[significant] == '\n')) ++significant;
    if (ok && significant < written) {
        char name[36];
        snprintf(name, sizeof name, "Message %02u text %02u", out->message, ++out->text_parts);
        ok = emit(out, name, text, written);
    }
    if (decoded) sodium_memzero(decoded, capacity);
    if (text) sodium_memzero(text, TEXT_LIMIT);
    free(decoded);
    free(text);
    return ok;
}

static int collect_entity(struct span body, const struct headers *headers, unsigned depth, struct mail_output *out);

static int delimiter(struct span part, const char *boundary) {
    size_t size = strlen(boundary);
    if (part.size < size + 2 || part.bytes[0] != '-' || part.bytes[1] != '-' ||
        memcmp(part.bytes + 2, boundary, size) != 0) return 0;
    struct span tail = {part.bytes + size + 2, part.size - size - 2};
    if (!trim(tail).size && (!tail.size || space(tail.bytes[0]))) return 1;
    if (tail.size >= 2 && tail.bytes[0] == '-' && tail.bytes[1] == '-') {
        tail.bytes += 2;
        tail.size -= 2;
        if (!trim(tail).size) return 2;
    }
    return 0;
}

static int multipart(struct span body, const struct mime *type, unsigned depth, struct mail_output *out) {
    if (!*type->boundary) return 0;
    int alternatives = strcasecmp(type->value, "multipart/alternative") == 0;
    unsigned initial_parts = out->text_parts;
    const unsigned char *start = NULL;
    while (body.size) {
        const unsigned char *end = body.bytes;
        struct span row = line(&body);
        int mark = delimiter(row, type->boundary);
        if (!mark) continue;
        if (start != NULL) {
            struct span child = {start, (size_t)(end - start)};
            struct headers headers = {0};
            int ok = parse_headers(&child, &headers);
            if (ok && (!alternatives || initial_parts == out->text_parts)) {
                ok = collect_entity(child, &headers, depth + 1, out);
            } else if (ok) {
                ok = ++out->entities <= ENTITY_LIMIT;
            }
            sodium_memzero(&headers, sizeof headers);
            if (!ok) return 0;
            if (mark == 2) return 1;
        } else if (mark == 2) {
            return 0;
        }
        start = body.bytes;
    }
    return 0;
}

static int ordinary_encoding(const char *value) {
    return !*value || !strcasecmp(value, "7bit") || !strcasecmp(value, "8bit");
}

static int collect_entity(struct span body, const struct headers *headers, unsigned depth, struct mail_output *out) {
    if (++out->entities > ENTITY_LIMIT || depth > DEPTH_LIMIT) return 0;
    struct mime type = {0}, disposition = {0};
    const char *content_type = headers->values[TYPE];
    const char *encoding = headers->values[ENCODING];
    if (!parse_mime(*content_type ? content_type : "text/plain", &type)) return 0;
    if (headers->seen & (1U << DISPOSITION)) {
        if (!parse_mime(headers->values[DISPOSITION], &disposition)) return 0;
        if (disposition.named || strcasecmp(disposition.value, "inline") != 0) return 1;
    }
    if (type.named) return 1;
    if (!strcasecmp(type.value, "multipart/mixed") || !strcasecmp(type.value, "multipart/alternative")) {
        return ordinary_encoding(encoding) && multipart(body, &type, depth, out);
    }
    if (strcasecmp(type.value, "text/plain") != 0) return 1;
    if (ordinary_encoding(encoding) || !strcasecmp(encoding, "base64") || !strcasecmp(encoding, "quoted-printable")) {
        return plain_text(body, encoding, type.charset, out);
    }
    return 1;
}

static int collect_message(struct span body, struct mail_output *out) {
    if (++out->message > MESSAGE_LIMIT) return 0;
    out->text_parts = 0;
    struct headers headers = {0};
    int ok = parse_headers(&body, &headers) && (headers.seen & ((1U << TYPE) - 1)) != 0;
    if (out->mbox && (headers.seen & (1U << CONTENT_LENGTH))) ok = 0;
    enum { META_SIZE = TYPE * (FIELD_LIMIT + 24) };
    unsigned char metadata[META_SIZE];
    size_t used = 0;
    for (int i = 0; ok && i < TYPE; ++i) {
        if (!*headers.values[i]) continue;
        int length = snprintf((char *)metadata + used, sizeof metadata - used, "%s: ", header_names[i]);
        if (length < 0 || (size_t)length >= sizeof metadata - used) { ok = 0; break; }
        used += (size_t)length;
        size_t remaining = sizeof metadata - used - 1;
        size_t written = strlen(headers.values[i]);
        if (i == SUBJECT) {
            if (!header_text(headers.values[i], metadata + used, remaining, &written)) { ok = 0; break; }
        } else {
            if (written > remaining) { ok = 0; break; }
            memcpy(metadata + used, headers.values[i], written);
        }
        used += written;
        metadata[used++] = '\n';
    }
    if (ok && used) {
        char name[30];
        snprintf(name, sizeof name, "Message %02u headers", out->message);
        ok = emit(out, name, metadata, used);
    }
    if (ok) ok = collect_entity(body, &headers, 0, out);
    sodium_memzero(&headers, sizeof headers);
    sodium_memzero(metadata, sizeof metadata);
    return ok;
}

static int standard_separator(struct span row) {
    if (row.size < 25 || row.size > 320 || memcmp(row.bytes, "From ", 5) != 0 ||
        memchr(row.bytes, '\0', row.size)) return 0;
    char buffer[321], sender[256], weekday[4], month[4];
    memcpy(buffer, row.bytes, row.size);
    buffer[row.size] = '\0';
    unsigned day, hour, minute, second, year;
    int end = 0;
    if (sscanf(buffer, "From %255s %3s %3s %2u %2u:%2u:%2u %4u %n",
               sender, weekday, month, &day, &hour, &minute, &second, &year, &end) != 8 ||
        (size_t)end != row.size || day < 1 || day > 31 || hour > 23 || minute > 59 || second > 60 || year < 1900) return 0;
    static const char *const weekdays[] = {"Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"};
    static const char *const months[] = {"Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"};
    int week = 0, calendar = 0;
    for (size_t i = 0; i < sizeof weekdays / sizeof *weekdays; ++i) week |= !strcmp(weekday, weekdays[i]);
    for (size_t i = 0; i < sizeof months / sizeof *months; ++i) calendar |= !strcmp(month, months[i]);
    return week && calendar;
}

int collect_mail(const char *format, const unsigned char *data, size_t size, FILE *output) {
    int mbox = strcmp(format, "mbox") == 0;
    struct mail_output out = {.file = output, .mbox = mbox};
    struct span input = {data, size};
    if (!size || size > (mbox ? MBOX_LIMIT : MAIL_LIMIT)) return 0;
    int ok;
    if (mbox) {
        if (!standard_separator(line(&input))) return 0;
        const unsigned char *start = input.bytes;
        while (input.size) {
            const unsigned char *end = input.bytes;
            if (!standard_separator(line(&input))) continue;
            if (!collect_message((struct span){start, (size_t)(end - start)}, &out)) return 0;
            start = input.bytes;
        }
        ok = collect_message((struct span){start, (size_t)(input.bytes - start)}, &out);
    } else {
        ok = collect_message(input, &out);
    }
    return ok && out.emitted && fflush(output) == 0;
}

static int mhtml_page(struct span body, const struct headers *headers, FILE *output) {
    struct mime type = {0};
    if (!parse_mime(headers->values[TYPE], &type) ||
        (strcasecmp(type.value, "text/html") && strcasecmp(type.value, "application/xhtml+xml"))) return 0;
    if (!supported_charset(type.charset) && strcasecmp(type.charset, "windows-1252")) return 0;
    const char *charset = *type.charset ? type.charset : NULL;
    const char *encoding = headers->values[ENCODING];
    if (ordinary_encoding(encoding) || !strcasecmp(encoding, "binary")) {
        return collect_html(body.bytes, body.size, charset, output);
    }
    unsigned char *decoded = malloc(body.size ? body.size : 1);
    if (decoded == NULL) return 0;
    size_t used = 0;
    int ok = 0;
    if (!strcasecmp(encoding, "base64")) {
        ok = base64_text(body, " \t\r\n", decoded, &used);
    } else if (!strcasecmp(encoding, "quoted-printable")) {
        ok = quoted_printable(body, decoded, body.size, &used);
    }
    if (ok) ok = collect_html(decoded, used, charset, output);
    sodium_memzero(decoded, body.size);
    free(decoded);
    return ok;
}

static int related_root(struct span input, const struct mime *type, FILE *output) {
    const unsigned char *start = NULL;
    struct span root = {0};
    struct headers root_headers = {0};
    unsigned entries = 0;
    int closed = 0, ok = 1;
    while (input.size) {
        const unsigned char *end = input.bytes;
        int mark = delimiter(line(&input), type->boundary);
        if (!mark) continue;
        if (start != NULL) {
            struct span part = {start, (size_t)(end - start)};
            struct headers headers = {0};
            ok = ++entries <= ENTITY_LIMIT && parse_headers(&part, &headers);
            if (ok && (*type->start ? !strcmp(type->start, headers.values[CONTENT_ID]) : entries == 1)) {
                if (root.bytes != NULL) ok = 0;
                else { root = part; root_headers = headers; }
            }
            sodium_memzero(&headers, sizeof headers);
            if (!ok) break;
        }
        if (mark == 2) { closed = 1; break; }
        start = input.bytes;
    }
    if (ok) ok = closed && root.bytes != NULL && mhtml_page(root, &root_headers, output);
    sodium_memzero(&root_headers, sizeof root_headers);
    return ok;
}

int collect_mhtml(const unsigned char *data, size_t size, FILE *output) {
    if (!size || size > MHTML_LIMIT) return 0;
    struct headers headers = {0};
    struct mime type = {0};
    struct span input = {data, size};
    int ok = parse_headers(&input, &headers) && parse_mime(headers.values[TYPE], &type)
        && !strcasecmp(type.value, "multipart/related") && *type.boundary &&
        (ordinary_encoding(headers.values[ENCODING]) || !strcasecmp(headers.values[ENCODING], "binary"));
    if (ok) ok = related_root(input, &type, output);
    sodium_memzero(&headers, sizeof headers);
    return ok;
}
