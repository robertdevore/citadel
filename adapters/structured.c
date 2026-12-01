#include "structured.h"
#include "crypto.h"

#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <expat.h>
#include <sodium.h>
#include <yaml.h>

#define SECTION_LIMIT 512
#define CSV_COLUMNS 128
#define STRUCTURED_DEPTH 32
#define STRUCTURED_VALUES 8192
#define XML_ATTRIBUTES 128
#define YAML_DOCUMENTS 32

struct range { size_t start, end; unsigned ordinal, last_line; };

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
    if (end > in->size || start > end || (in->sections && start < in->ranges[in->sections - 1].end)) return 0;
    if (start == end) return 1;
    if (in->sections == SECTION_LIMIT) return 0;
    in->ranges[in->sections++] = (struct range){.start = start, .end = end, .ordinal = ordinal};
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
    if (depth > STRUCTURED_DEPTH || ++in->values > STRUCTURED_VALUES) return 0;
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

struct xml_span {
    size_t start, opening_end;
    int empty;
};

struct xml_state {
    struct source *in;
    XML_Parser parser;
    unsigned depth;
    struct xml_span outer[2];
};

static void xml_abort(struct xml_state *state) {
    XML_StopParser(state->parser, XML_FALSE);
}

static int xml_position(struct xml_state *state, size_t *start, size_t *end) {
    XML_Index position = XML_GetCurrentByteIndex(state->parser);
    int length = XML_GetCurrentByteCount(state->parser);
    if (position < 0 || length < 0 || (size_t)position > state->in->size ||
        (size_t)length > state->in->size - (size_t)position) return 0;
    *start = (size_t)position;
    *end = *start + (size_t)length;
    return 1;
}

static void XMLCALL xml_open(void *context, const XML_Char *name, const XML_Char **attributes) {
    (void)name;
    struct xml_state *state = context;
    unsigned attributes_count = 0;
    while (attributes[2 * attributes_count] != NULL) {
        if (++attributes_count > XML_ATTRIBUTES) { xml_abort(state); return; }
    }
    if (state->depth == STRUCTURED_DEPTH || ++state->in->values > STRUCTURED_VALUES) {
        xml_abort(state);
        return;
    }
    if (state->depth < 2) {
        struct xml_span *span = &state->outer[state->depth];
        if (!xml_position(state, &span->start, &span->opening_end) || span->opening_end - span->start < 3) {
            xml_abort(state);
            return;
        }
        span->empty = state->in->bytes[span->opening_end - 2] == '/';
    }
    ++state->depth;
}

static void XMLCALL xml_close(void *context, const XML_Char *name) {
    (void)name;
    struct xml_state *state = context;
    if (!state->depth) { xml_abort(state); return; }
    --state->depth;
    if (state->depth > 1 || (state->depth == 0 && state->in->sections != 0)) return;
    const struct xml_span *span = &state->outer[state->depth];
    size_t end = span->opening_end;
    if (!span->empty) {
        size_t close;
        if (!xml_position(state, &close, &end) || close < span->opening_end || end <= close) {
            xml_abort(state);
            return;
        }
    }
    if (!range(state->in, span->start, end, state->in->sections + 1)) xml_abort(state);
}

static void XMLCALL xml_declaration(void *context, const XML_Char *version, const XML_Char *encoding, int standalone) {
    (void)standalone;
    if (version == NULL || strcmp(version, "1.0") || (encoding != NULL && strcasecmp(encoding, "UTF-8"))) {
        xml_abort(context);
    }
}

static void XMLCALL xml_doctype(void *context, const XML_Char *name, const XML_Char *system,
                                const XML_Char *public_id, int subset) {
    (void)name;
    (void)system;
    (void)public_id;
    (void)subset;
    xml_abort(context);
}

static int XMLCALL xml_external(XML_Parser parser, const XML_Char *context, const XML_Char *base,
                                const XML_Char *system, const XML_Char *public_id) {
    (void)parser;
    (void)context;
    (void)base;
    (void)system;
    (void)public_id;
    return XML_STATUS_ERROR;
}

static int xml(struct source *in) {
    struct xml_state state = {.in = in, .parser = XML_ParserCreateNS("UTF-8", '\x1f')};
    if (state.parser == NULL) return 0;
    in->label = "XML element";
    XML_SetUserData(state.parser, &state);
    XML_SetElementHandler(state.parser, xml_open, xml_close);
    XML_SetXmlDeclHandler(state.parser, xml_declaration);
    XML_SetStartDoctypeDeclHandler(state.parser, xml_doctype);
    XML_SetExternalEntityRefHandler(state.parser, xml_external);
    XML_SetParamEntityParsing(state.parser, XML_PARAM_ENTITY_PARSING_NEVER);
    int ok = XML_Parse(state.parser, (const char *)in->bytes, (int)in->size, XML_TRUE) == XML_STATUS_OK &&
        in->sections > 0;
    XML_ParserFree(state.parser);
    return ok;
}

struct yaml_frame {
    size_t start, key_start;
    unsigned entries;
    int mapping, pending_key;
    unsigned char (*keys)[crypto_hash_sha256_BYTES];
};

struct yaml_state {
    struct source *in;
    struct yaml_frame stack[STRUCTURED_DEPTH];
    const size_t *byte_offsets;
    size_t characters;
    unsigned depth, documents, initial_sections;
};

static int yaml_range(struct yaml_state *state, size_t start, size_t end) {
    if (start > end || end > state->characters) return 0;
    return range(state->in, state->byte_offsets[start], state->byte_offsets[end], state->in->sections + 1);
}

static int yaml_key(struct yaml_frame *frame, const yaml_event_t *event) {
    const unsigned char *name = event->data.scalar.value;
    size_t length = event->data.scalar.length;
    if (frame->entries == SECTION_LIMIT ||
        (event->data.scalar.style == YAML_PLAIN_SCALAR_STYLE && length == 2 && !memcmp(name, "<<", 2))) return 0;
    if (frame->keys == NULL) {
        frame->keys = malloc(SECTION_LIMIT * sizeof *frame->keys);
        if (frame->keys == NULL) return 0;
    }
    unsigned char *digest = frame->keys[frame->entries];
    if (crypto_hash_sha256(digest, name, length) != 0) return 0;
    for (unsigned i = 0; i < frame->entries; ++i) {
        if (!memcmp(frame->keys[i], digest, crypto_hash_sha256_BYTES)) return 0;
    }
    frame->key_start = event->start_mark.index;
    frame->pending_key = 1;
    return 1;
}

static int yaml_complete(struct yaml_state *state, size_t start, size_t end) {
    if (!state->depth) {
        return state->in->sections != state->initial_sections || yaml_range(state, start, end);
    }
    struct yaml_frame *parent = &state->stack[state->depth - 1];
    if (parent->mapping) {
        if (!parent->pending_key) return 0;
        start = parent->key_start;
        parent->pending_key = 0;
        ++parent->entries;
    }
    return state->depth > 1 || yaml_range(state, start, end);
}

static void yaml_release(struct yaml_frame *frame) {
    if (frame->keys != NULL) {
        sodium_memzero(frame->keys, SECTION_LIMIT * sizeof *frame->keys);
        free(frame->keys);
    }
    *frame = (struct yaml_frame){0};
}

static int yaml_node(struct yaml_state *state, const yaml_event_t *event) {
    if (++state->in->values > STRUCTURED_VALUES) return 0;
    struct yaml_frame *parent = state->depth ? &state->stack[state->depth - 1] : NULL;
    int key = parent != NULL && parent->mapping && !parent->pending_key;
    if (event->type == YAML_SCALAR_EVENT) {
        if (event->data.scalar.anchor || event->data.scalar.tag) return 0;
        if (key) return yaml_key(parent, event);
        return yaml_complete(state, event->start_mark.index, event->end_mark.index);
    }
    int mapping = event->type == YAML_MAPPING_START_EVENT;
    if (key || state->depth == STRUCTURED_DEPTH) return 0;
    if (mapping) {
        if (event->data.mapping_start.anchor || event->data.mapping_start.tag) return 0;
    } else if (event->data.sequence_start.anchor || event->data.sequence_start.tag) {
        return 0;
    }
    state->stack[state->depth++] = (struct yaml_frame){.start = event->start_mark.index, .mapping = mapping};
    return 1;
}

static int yaml_extract_event(struct yaml_state *state, const yaml_event_t *event) {
    switch (event->type) {
        case YAML_STREAM_START_EVENT:
        case YAML_STREAM_END_EVENT: return 1;
        case YAML_DOCUMENT_START_EVENT:
            state->initial_sections = state->in->sections;
            return ++state->documents <= YAML_DOCUMENTS &&
                event->data.document_start.tag_directives.start == event->data.document_start.tag_directives.end;
        case YAML_DOCUMENT_END_EVENT: return state->depth == 0;
        case YAML_SCALAR_EVENT:
        case YAML_MAPPING_START_EVENT:
        case YAML_SEQUENCE_START_EVENT: return yaml_node(state, event);
        case YAML_MAPPING_END_EVENT:
        case YAML_SEQUENCE_END_EVENT: {
            if (!state->depth) return 0;
            struct yaml_frame *frame = &state->stack[--state->depth];
            size_t start = frame->start;
            int complete = !frame->pending_key && frame->mapping == (event->type == YAML_MAPPING_END_EVENT);
            yaml_release(frame);
            return complete && yaml_complete(state, start, event->end_mark.index);
        }
        default: return 0;
    }
}

static int yaml_document(struct source *in) {
    size_t *offsets = malloc((in->size + 1) * sizeof *offsets);
    if (offsets == NULL) return 0;
    // LibYAML marks count Unicode characters. The common receipt emitter takes byte ranges.
    size_t characters = 0;
    for (size_t i = 0; i < in->size; ++i) {
        if ((in->bytes[i] & 0xc0) != 0x80) offsets[characters++] = i;
    }
    offsets[characters] = in->size;
    struct yaml_state state = {.in = in, .byte_offsets = offsets, .characters = characters};
    yaml_parser_t parser;
    int ok = yaml_parser_initialize(&parser);
    in->label = "YAML section";
    if (ok) {
        yaml_parser_set_encoding(&parser, YAML_UTF8_ENCODING);
        yaml_parser_set_input_string(&parser, in->bytes, in->size);
        int done = 0;
        while (ok && !done) {
            yaml_event_t event;
            if (!yaml_parser_parse(&parser, &event)) { ok = 0; break; }
            done = event.type == YAML_STREAM_END_EVENT;
            ok = yaml_extract_event(&state, &event);
            yaml_event_delete(&event);
        }
        yaml_parser_delete(&parser);
    }
    while (state.depth) yaml_release(&state.stack[--state.depth]);
    free(offsets);
    return ok;
}

struct text_line { size_t start, content_end, end; };

static struct text_line text_line(const struct source *in, size_t start) {
    size_t content = start;
    while (content < in->size && in->bytes[content] != '\r' && in->bytes[content] != '\n') ++content;
    size_t end = content;
    if (end < in->size && in->bytes[end] == '\r') ++end;
    if (end < in->size && in->bytes[end] == '\n') ++end;
    return (struct text_line){start, content, end};
}

static int code_lines(struct source *in) {
    unsigned lines = 0;
    for (size_t at = 0; at < in->size; at = text_line(in, at).end) ++lines;
    unsigned per_section = (lines + SECTION_LIMIT - 1) / SECTION_LIMIT;
    if (per_section < 32) per_section = 32;
    unsigned first = 1;
    for (size_t at = 0; at < in->size;) {
        size_t start = at;
        unsigned last = first;
        for (unsigned count = 0; count < per_section && at < in->size; ++count) {
            at = text_line(in, at).end;
            last = first + count;
        }
        if (!range(in, start, at, first)) return 0;
        in->ranges[in->sections - 1].last_line = last;
        first = last + 1;
    }
    return 1;
}

static int horizontal(unsigned char value) { return value == ' ' || value == '\t'; }

static int padding(const unsigned char *data, size_t size) {
    for (size_t i = 0; i < size; ++i) if (!horizontal(data[i])) return 0;
    return 1;
}

static size_t run(const unsigned char *data, size_t size, unsigned char value) {
    size_t i = 0;
    while (i < size && data[i] == value) ++i;
    return i;
}

static int bounded_marker(const unsigned char *data, size_t size, const char *marker) {
    size_t width = strlen(marker);
    return size >= width && !memcmp(data, marker, width) && padding(data + width, size - width);
}

static int token_in_line(const unsigned char *data, size_t size, const char *token) {
    size_t width = strlen(token);
    if (width > size) return 0;
    for (size_t i = 0; i <= size - width; ++i) {
        if (strncasecmp((const char *)data + i, token, width) == 0) return 1;
    }
    return 0;
}

static int tag_start(const unsigned char *data, size_t size, const char *tag) {
    size_t width = strlen(tag);
    return size >= width && strncasecmp((const char *)data, tag, width) == 0 &&
        (size == width || horizontal(data[width]) || data[width] == '>' || data[width] == '/');
}

// Return a closing token, an empty string for a blank-terminated block, or NULL for ordinary text.
static const char *markdown_html(const unsigned char *data, size_t size) {
    static const struct { const char *tag, *close; } raw[] = {
        {"<script", "</script>"}, {"<style", "</style>"}, {"<pre", "</pre>"}, {"<textarea", "</textarea>"},
    };
    for (size_t i = 0; i < sizeof raw / sizeof *raw; ++i) {
        if (tag_start(data, size, raw[i].tag)) return raw[i].close;
    }
    if (size >= 4 && !memcmp(data, "<!--", 4)) return "-->";
    if (size >= 2 && !memcmp(data, "<?", 2)) return "?>";
    if (size >= 9 && !memcmp(data, "<![CDATA[", 9)) return "]]>";
    if (size >= 3 && data[0] == '<' && data[1] == '!' && 'A' <= data[2] && data[2] <= 'Z') return ">";
    static const char *const blocks[] = {
        "address", "article", "aside", "base", "blockquote", "body", "caption", "center", "col", "colgroup",
        "dd", "details", "dialog", "dir", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer",
        "form", "frame", "frameset", "h1", "h2", "h3", "h4", "h5", "h6", "head", "header", "hr", "html",
        "iframe", "legend", "li", "link", "main", "menu", "menuitem", "nav", "noframes", "ol", "optgroup",
        "option", "p", "param", "search", "section", "summary", "table", "tbody", "td", "tfoot", "th",
        "thead", "title", "tr", "track", "ul"
    };
    if (size < 2 || data[0] != '<') return NULL;
    size_t start = data[1] == '/' ? 2 : 1;
    for (size_t i = 0; i < sizeof blocks / sizeof *blocks; ++i) {
        if (tag_start(data + start, size - start, blocks[i])) return "";
    }
    return NULL;
}

static int markdown_paragraph_line(const unsigned char *data, size_t size, size_t indent) {
    if (!size || indent > 3 || data[0] == '\t' || data[0] == '>' || padding(data, size)) return 0;
    unsigned char marker = data[0];
    if (marker == '-' || marker == '+' || marker == '*' || marker == '_') {
        unsigned marks = 0;
        size_t i = 0;
        for (; i < size && (data[i] == marker || horizontal(data[i])); ++i) marks += data[i] == marker;
        if ((i == size && marks >= 3 && marker != '+') ||
            (marker != '_' && (size == 1 || horizontal(data[1])))) return 0;
    }
    size_t i = 0;
    while (i < size && i < 9 && digit(data[i])) ++i;
    if (i > 0 && i < size && (data[i] == '.' || data[i] == ')') &&
        (i + 1 == size || horizontal(data[i + 1]))) return 0;
    return 1;
}

static size_t front_matter_end(const struct source *in) {
    struct text_line opening = text_line(in, 0);
    if (!bounded_marker(in->bytes, opening.content_end, "---")) return 0;
    int mapping = 0;
    for (size_t at = opening.end; at < in->size;) {
        struct text_line closing = text_line(in, at);
        size_t size = closing.content_end - at;
        const unsigned char *line = in->bytes + at;
        if (bounded_marker(line, size, "---") || bounded_marker(line, size, "...")) return mapping ? closing.end : 0;
        if (!mapping && !padding(line, size) && line[0] != '#') {
            const unsigned char *colon = memchr(line, ':', size);
            if (colon == NULL || colon == line ||
                (colon + 1 < line + size && !horizontal(colon[1]))) return 0;
            mapping = 1;
        }
        at = closing.end;
    }
    return 0;
}

static int markdown(struct source *in) {
    in->label = "Markdown section";
    size_t section = 0, paragraph = SIZE_MAX, fence_width = 0;
    unsigned char fence = 0;
    const char *html = NULL;
    for (size_t at = front_matter_end(in); at < in->size;) {
        struct text_line line = text_line(in, at);
        const unsigned char *data = in->bytes + at;
        size_t length = line.content_end - at;
        size_t indent = run(data, length, ' ');
        data += indent;
        length -= indent;
        at = line.end;
        unsigned char first = length ? data[0] : 0;
        size_t width = length ? run(data, length, first) : 0;
        if (fence) {
            if (indent <= 3 && first == fence && width >= fence_width && padding(data + width, length - width)) fence = 0;
            continue;
        }
        if (html != NULL) {
            if (*html ? token_in_line(data, length, html) : padding(data, length)) html = NULL;
            continue;
        }
        if (indent <= 3 && width >= 3 && (first == '`' || first == '~') &&
            (first == '~' || !memchr(data + width, '`', length - width))) {
            fence = first;
            fence_width = width;
            paragraph = SIZE_MAX;
            continue;
        }
        html = indent <= 3 ? markdown_html(data, length) : NULL;
        if (html != NULL) {
            if (*html && token_in_line(data, length, html)) html = NULL;
            paragraph = SIZE_MAX;
            continue;
        }
        size_t heading = SIZE_MAX;
        if (indent <= 3 && first == '#' && width <= 6 && (width == length || horizontal(data[width]))) {
            heading = line.start;
        } else if (indent <= 3 && paragraph != SIZE_MAX && (first == '=' || first == '-') &&
                   padding(data + width, length - width)) {
            heading = paragraph;
        }
        if (heading != SIZE_MAX) {
            if (!range(in, section, heading, in->sections + 1)) return 0;
            section = heading;
            paragraph = SIZE_MAX;
        } else if (!markdown_paragraph_line(data, length, indent)) {
            paragraph = SIZE_MAX;
        } else if (paragraph == SIZE_MAX) {
            paragraph = line.start;
        }
    }
    return range(in, section, in->size, in->sections + 1);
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
        if (part->last_line) {
            snprintf(name, sizeof name, "Source lines %06u-%06u", part->ordinal, part->last_line);
        } else {
            snprintf(name, sizeof name, "%s %04u", in->label, part->ordinal);
        }
        int written = snprintf(span, sizeof span, "%zu:%zu", start, count);
        if (written < 0 || (size_t)written >= sizeof span || fputc(';', out) == EOF ||
            !emit(out, name, (const unsigned char *)span, (size_t)written)) return 0;
    }
    return fflush(out) == 0;
}

int structured_format(const char *format) {
    return !strcmp(format, "json") || !strcmp(format, "csv") || !strcmp(format, "xml") ||
        !strcmp(format, "yaml") || !strcmp(format, "yml") || !strcmp(format, "markdown") || !strcmp(format, "source-code");
}

int collect_structured(const char *format, const unsigned char *data, size_t size, FILE *output) {
    if (size > STRUCTURED_LIMIT) return 0;
    // Discard only a leading UTF-8 BOM in the textual derivative. The original retains it.
    if (size >= 3 && !memcmp(data, "\xef\xbb\xbf", 3)) { data += 3; size -= 3; }
    if (!valid_text(data, size)) return 0;
    struct source in = {.bytes = data, .size = size};
    int ok;
    if (!strcmp(format, "json")) ok = json(&in);
    else if (!strcmp(format, "csv")) ok = csv(&in);
    else if (!strcmp(format, "xml")) ok = xml(&in);
    else if (!strcmp(format, "markdown")) ok = markdown(&in);
    else if (!strcmp(format, "source-code")) ok = code_lines(&in);
    else ok = yaml_document(&in);
    return ok && emit_ranges(&in, output);
}
