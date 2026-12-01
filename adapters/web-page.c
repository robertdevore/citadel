#include "web-page.h"
#include "crypto.h"

#include <libxml/HTMLparser.h>
#include <sodium.h>
#include <stdlib.h>
#include <string.h>

#define TEXT_LIMIT (96U * 1024U)
#define TITLE_LIMIT 4096
#define SECTION_LIMIT 64
#define NODE_LIMIT 24000
#define DEPTH_LIMIT 64

struct extracted {
    FILE *output;
    unsigned char buffer[TEXT_LIMIT];
    size_t used, emitted_bytes;
    unsigned sections, nodes;
    int gap, emitted;
};

static xmlParserInputPtr deny_external(const char *location, const char *name, xmlParserCtxtPtr context) {
    (void)location;
    (void)name;
    (void)context;
    return NULL;
}

static int tag(const xmlNode *node, const char *name) {
    return node->type == XML_ELEMENT_NODE && xmlStrEqual(node->name, BAD_CAST name);
}

static int in_tags(const xmlNode *node, const char *const *names, size_t count) {
    for (size_t i = 0; i < count; ++i) if (tag(node, names[i])) return 1;
    return 0;
}

static int heading(const xmlNode *node) {
    return node->type == XML_ELEMENT_NODE && node->name[0] == 'h' &&
        node->name[1] >= '1' && node->name[1] <= '6' && node->name[2] == '\0';
}

static int excluded(const xmlNode *node) {
    static const char *const excluded_tags[] = {
        "head", "script", "style", "template", "iframe", "frame", "frameset", "noframes",
        "noscript", "object", "embed", "svg", "math", "canvas", "audio", "video", "picture",
        "select", "textarea", "datalist", "input", "button"
    };
    // Suppression is structural. Citadel does not execute CSS or run layout.
    if (xmlHasProp(node, BAD_CAST "hidden") || xmlStrchr(node->name, ':') ||
        in_tags(node, excluded_tags, sizeof excluded_tags / sizeof *excluded_tags)) return 1;
    xmlChar *aria = xmlGetProp(node, BAD_CAST "aria-hidden");
    int hidden = aria != NULL && xmlStrcasecmp(aria, BAD_CAST "true") == 0;
    xmlFree(aria);
    return hidden;
}

static int block(const xmlNode *node) {
    static const char *const blocks[] = {
        "address", "article", "aside", "blockquote", "br", "caption", "dd", "div", "dl", "dt",
        "fieldset", "figcaption", "figure", "footer", "header", "hr", "li", "main", "nav", "ol",
        "p", "pre", "section", "table", "tbody", "td", "th", "thead", "tr", "ul"
    };
    return heading(node) || in_tags(node, blocks, sizeof blocks / sizeof *blocks);
}

static void boundary(struct extracted *out, int gap) {
    if (out->used && gap > out->gap) out->gap = gap;
}

static int append_text(struct extracted *out, const xmlChar *text) {
    if (text == NULL) return 1;
    for (const xmlChar *p = text; *p; ++p) {
        if (*p <= 32 || *p == 127) { boundary(out, 1); continue; }
        if (*p == 0xc2 && p[1] == 0xa0) { boundary(out, 1); ++p; continue; }
        size_t bytes = out->gap ? 2 : 1;
        if (bytes > TEXT_LIMIT - out->emitted_bytes - out->used) return 0;
        if (out->gap) out->buffer[out->used++] = out->gap == 2 ? '\n' : ' ';
        out->gap = 0;
        out->buffer[out->used++] = *p;
    }
    return 1;
}

static int emit(struct extracted *out, const char *name) {
    if (!out->used) return 1;
    if ((out->emitted && fputc(';', out->output) == EOF) ||
        !print_encoded(out->output, (const unsigned char *)name, strlen(name)) ||
        fputc(',', out->output) == EOF || !print_encoded(out->output, out->buffer, out->used)) return 0;
    out->emitted = 1;
    out->emitted_bytes += out->used;
    out->used = 0;
    out->gap = 0;
    return 1;
}

static int section(struct extracted *out) {
    if (!out->used) return 1;
    if (++out->sections > SECTION_LIMIT) return 0;
    char name[32];
    snprintf(name, sizeof name, "Page section %02u", out->sections);
    return emit(out, name);
}

static int walk(const xmlNode *node, unsigned depth, int headings, struct extracted *out) {
    if (depth > DEPTH_LIMIT && node != NULL) return 0;
    for (; node != NULL; node = node->next) {
        if (++out->nodes > NODE_LIMIT) return 0;
        if (node->type == XML_TEXT_NODE || node->type == XML_CDATA_SECTION_NODE) {
            if (!append_text(out, node->content)) return 0;
        } else if (node->type == XML_ELEMENT_NODE && !excluded(node)) {
            if (headings && heading(node) && !section(out)) return 0;
            int separated = block(node);
            if (separated) boundary(out, 2);
            if (tag(node, "img")) {
                xmlChar *alt = xmlGetProp(node, BAD_CAST "alt");
                int ok = append_text(out, alt);
                xmlFree(alt);
                if (!ok) return 0;
            } else if (!walk(node->children, depth + 1, headings, out)) {
                return 0;
            }
            if (separated) boundary(out, 2);
        }
    }
    return 1;
}

static const xmlNode *child(const xmlNode *node, const char *name) {
    if (node != NULL) {
        for (const xmlNode *part = node->children; part != NULL; part = part->next) {
            if (tag(part, name)) return part;
        }
    }
    return NULL;
}

static int has_markup(const unsigned char *data, size_t size) {
    for (size_t i = 0; i + 1 < size; ++i) {
        if (data[i] != '<') continue;
        unsigned char ch = data[i + 1];
        if (('A' <= ch && ch <= 'Z') || ('a' <= ch && ch <= 'z') || ch == '!') return 1;
    }
    return 0;
}

int collect_html(const unsigned char *data, size_t size, const char *charset, FILE *output) {
    if (!size || size > HTML_LIMIT || memchr(data, 0, size) || !has_markup(data, size)) return 0;
    xmlChar *source = xmlStrndup(data, (int)size);
    if (source == NULL) return 0;
    if (charset == NULL && xmlCheckUTF8(source)) charset = "UTF-8";
    xmlSetExternalEntityLoader(deny_external);
    int options = HTML_PARSE_NONET | HTML_PARSE_NODEFDTD | HTML_PARSE_NOERROR |
        HTML_PARSE_NOWARNING | HTML_PARSE_COMPACT;
    htmlDocPtr doc = htmlReadMemory((const char *)source, (int)size, NULL, charset, options);
    sodium_memzero(source, size);
    xmlFree(source);
    if (doc == NULL) return 0;

    const xmlNode *root = xmlDocGetRootElement(doc);
    const xmlNode *title = child(child(root, "head"), "title");
    const xmlNode *body = child(root, "body");
    struct extracted *out = calloc(1, sizeof *out);
    int ok = out != NULL;
    if (ok) {
        out->output = output;
        if (title != NULL) ok = walk(title->children, 0, 0, out) && out->used <= TITLE_LIMIT && emit(out, "Page title");
        if (ok && body != NULL) ok = walk(body->children, 0, 1, out) && section(out);
        // An HTML document can legitimately contain only suppressed or blank content.
        if (ok && !out->emitted) {
            ok = print_encoded(output, (const unsigned char *)"Page section 01", 15) && fputc(',', output) != EOF;
        }
        if (ok) ok = fflush(output) == 0;
        sodium_memzero(out, sizeof *out);
        free(out);
    }
    xmlFreeDoc(doc);
    return ok;
}
