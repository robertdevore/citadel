#include "research.h"
#include "crypto.h"

#include <arpa/inet.h>
#include <curl/curl.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>

#define ROBOTS_LIMIT 512U * 1024U
#define AGENT "CitadelResearch"

static int alpha(char c) { return c >= 'a' && c <= 'z'; }
static int digit(char c) { return c >= '0' && c <= '9'; }

static int unreserved(char c) {
    return alpha(c) || (c >= 'A' && c <= 'Z') || digit(c) || c == '-' ||
        c == '.' || c == '_' || c == '~';
}

static int source_parts(const char *url, const char **path) {
    const char prefix[] = "https://";
    size_t size = strlen(url);
    if (size > RESEARCH_URL_LIMIT || strncmp(url, prefix, sizeof prefix - 1) != 0) return 0;
    const char *host = url + sizeof prefix - 1;
    *path = strchr(host, '/');
    if (*path == NULL || *path - host > 253) return 0;
    const char *label = host;
    unsigned dots = 0;
    for (const char *p = host; p <= *path; ++p) {
        if (*p == '.' || p == *path) {
            if (p == label || p - label > 63 || *label == '-' || p[-1] == '-') return 0;
            if (p == *path) break;
            ++dots;
            label = p + 1;
        } else if (!alpha(*p) && !digit(*p) && *p != '-') {
            return 0;
        }
    }
    if (!dots || *path - label < 2) return 0;
    for (const char *p = label; p < *path; ++p) {
        if (!alpha(*p)) return 0;
    }
    const char *internal[] = {"local", "localhost", "internal", "lan", "home",
        "test", "invalid", "example", "onion", "arpa"};
    for (size_t n = 0; n < sizeof internal / sizeof internal[0]; ++n) {
        if ((size_t)(*path - label) == strlen(internal[n]) &&
            strncmp(label, internal[n], strlen(internal[n])) == 0) return 0;
    }
    for (const char *p = *path + 1; *p; ++p) {
        if (!unreserved(*p) && *p != '/') return 0;
        if (*p == '/' && p[-1] == '/') return 0;
    }
    for (const char *p = *path; *p;) {
        const char *segment = ++p;
        while (*p && *p != '/') ++p;
        if ((p - segment == 1 && segment[0] == '.') ||
            (p - segment == 2 && segment[0] == '.' && segment[1] == '.')) return 0;
    }
    return 1;
}

int research_validate_url(const char *url) {
    const char *path;
    return source_parts(url, &path);
}

static int public_ipv4(uint32_t ip) {
    switch (ip >> 24) {
        case 0: case 10: case 127: return 0;
        case 100: return (ip & 0xffc00000U) != 0x64400000U;
        case 169: return (ip >> 16) != 0xa9feU;
        case 172: return (ip & 0xfff00000U) != 0xac100000U;
        case 192: return (ip >> 16) != 0xc0a8U && (ip >> 8) != 0xc00000U &&
            (ip >> 8) != 0xc00002U && (ip >> 8) != 0xc05863U;
        case 198: return (ip >> 17) != (0xc6120000U >> 17) && (ip >> 8) != 0xc63364U;
        case 203: return (ip >> 8) != 0xcb0071U;
        default: return (ip >> 24) < 224U;
    }
}

static curl_socket_t public_socket(void *unused, curlsocktype purpose, struct curl_sockaddr *peer) {
    (void)unused;
    if (purpose != CURLSOCKTYPE_IPCXN || peer->socktype != SOCK_STREAM ||
        peer->family != AF_INET || peer->addrlen < sizeof(struct sockaddr_in)) return CURL_SOCKET_BAD;
    struct sockaddr_in address;
    memcpy(&address, &peer->addr, sizeof address);
    if (ntohs(address.sin_port) != 443 || !public_ipv4(ntohl(address.sin_addr.s_addr))) return CURL_SOCKET_BAD;
    return socket(peer->family, peer->socktype, peer->protocol);
}

struct download {
    unsigned char *bytes;
    size_t capacity;
    size_t length;
    long status;
    const char *extension;
};

static size_t write_body(char *data, size_t size, size_t count, void *context) {
    struct download *body = context;
    if (size != 0 && count > (body->capacity - body->length) / size) return 0;
    size_t bytes = size * count;
    memcpy(body->bytes + body->length, data, bytes);
    body->length += bytes;
    return bytes;
}

static const char *known_content_type(const char *value) {
    if (value == NULL) return NULL;
    size_t length = strcspn(value, "; \t");
    const struct { const char *type; const char *extension; } supported[] = {
        {"text/plain", "txt"}, {"text/html", "html"}, {"text/markdown", "md"},
        {"application/xhtml+xml", "html"}, {"application/pdf", "pdf"}, {"application/json", "json"},
        {"application/xml", "xml"}, {"text/xml", "xml"}, {"text/csv", "csv"}
    };
    for (size_t n = 0; n < sizeof supported / sizeof supported[0]; ++n) {
        if (length == strlen(supported[n].type) && strncasecmp(value, supported[n].type, length) == 0) {
            return supported[n].extension;
        }
    }
    return NULL;
}

static int fetch(const char *url, struct download *body) {
    CURL *curl = curl_easy_init();
    if (curl == NULL) return 0;
    int ok = curl_easy_setopt(curl, CURLOPT_URL, url) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_PROTOCOLS_STR, "https") == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 0L) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_PROXY, "") == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_NETRC, CURL_NETRC_IGNORED) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 1L) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 2L) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_SSLVERSION, CURL_SSLVERSION_TLSv1_2) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_IPRESOLVE, CURL_IPRESOLVE_V4) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_HTTP_VERSION, CURL_HTTP_VERSION_1_1) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_PATH_AS_IS, 1L) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_OPENSOCKETFUNCTION, public_socket) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_NOSIGNAL, 1L) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT_MS, 2500L) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, 4000L) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_MAXFILESIZE_LARGE, (curl_off_t)body->capacity) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_USERAGENT, AGENT "/1.0") == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, write_body) == CURLE_OK &&
        curl_easy_setopt(curl, CURLOPT_WRITEDATA, body) == CURLE_OK;
    char *type = NULL;
    ok = ok && curl_easy_perform(curl) == CURLE_OK;
    if (curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &body->status) != CURLE_OK) ok = 0;
    if (curl_easy_getinfo(curl, CURLINFO_CONTENT_TYPE, &type) != CURLE_OK) ok = 0;
    body->extension = known_content_type(type);
    curl_easy_cleanup(curl);
    return ok;
}

static char *trim(char *s) {
    while (*s == ' ' || *s == '\t') ++s;
    size_t end = strlen(s);
    while (end && (s[end - 1] == '\r' || s[end - 1] == ' ' || s[end - 1] == '\t')) --end;
    s[end] = '\0';
    return s;
}

static int hex_value(char c) {
    if (digit(c)) return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static void normalize_pattern(char *rule) {
    char *out = rule;
    for (const char *in = rule; *in; ++in) {
        if (in[0] == '%' && in[1] && in[2]) {
            int high = hex_value(in[1]), low = hex_value(in[2]);
            if (high >= 0 && low >= 0 && unreserved((char)(high * 16 + low))) {
                *out++ = (char)(high * 16 + low);
                in += 2;
                continue;
            }
        }
        *out++ = *in;
    }
    *out = '\0';
}

static int path_matches(const char *pattern, const char *path) {
    const char *star = NULL, *resume = NULL;
    while (*path) {
        if (*pattern == '\0') return 1;
        if (*pattern == '*') { star = ++pattern; resume = path; }
        else if (*pattern == *path) { ++pattern; ++path; }
        else if (star != NULL) { pattern = star; path = ++resume; }
        else return 0;
    }
    while (*pattern == '*') ++pattern;
    return *pattern == '\0' || strcmp(pattern, "$") == 0;
}

struct robots_match {
    size_t specificity;
    int denied;
};

static void apply_rule(struct robots_match *match, char *rule, const char *path, int denied) {
    if (rule[0] != '/') return;
    normalize_pattern(rule);
    size_t weight = strlen(rule);
    if (weight >= match->specificity && path_matches(rule, path) &&
        (weight > match->specificity || !denied)) {
        match->specificity = weight;
        match->denied = denied;
    }
}

static int robots_rules(char *remaining, const char *path) {
    struct robots_match wildcard = {0}, specific = {0};
    int group_wildcard = 0, group_specific = 0, seen_specific = 0, saw_rule = 0;
    int wildcard_delay = 0, specific_delay = 0;
    char *line;
    while ((line = strsep(&remaining, "\r\n")) != NULL) {
        char *comment = strchr(line, '#');
        if (comment != NULL) *comment = '\0';
        char *value = strchr(line, ':');
        if (value == NULL) continue;
        *value++ = '\0';
        value = trim(value);
        char *name = trim(line);
        if (strcasecmp(name, "user-agent") == 0) {
            if (saw_rule) { group_wildcard = group_specific = saw_rule = 0; }
            if (strcmp(value, "*") == 0) group_wildcard = 1;
            if (strcasecmp(value, AGENT) == 0) group_specific = seen_specific = 1;
        } else if (strcasecmp(name, "crawl-delay") == 0 && strcmp(value, "0") != 0) {
            if (group_wildcard) wildcard_delay = 1;
            if (group_specific) specific_delay = 1;
        } else if (strcasecmp(name, "allow") == 0 || strcasecmp(name, "disallow") == 0) {
            saw_rule = 1;
            int denied = strcasecmp(name, "disallow") == 0;
            if (strlen(value) > RESEARCH_URL_LIMIT) return 0;
            if (group_wildcard) apply_rule(&wildcard, value, path, denied);
            if (group_specific) apply_rule(&specific, value, path, denied);
        }
    }
    return !(seen_specific ? specific.denied || specific_delay : wildcard.denied || wildcard_delay);
}

static int robots_allows(const char *url, const char *path, struct download *body) {
    char robots[RESEARCH_URL_LIMIT + 16];
    snprintf(robots, sizeof robots, "%.*s/robots.txt", (int)(path - url), url);
    if (!fetch(robots, body)) return 0;
    if (body->status == 404 || body->status == 410) return 1;
    if (body->status != 200 || body->extension == NULL || strcmp(body->extension, "txt") != 0 ||
        memchr(body->bytes, 0, body->length) != NULL) return 0;
    body->bytes[body->length] = 0;
    char *rules = (char *)body->bytes;
    if (body->length >= 3 && memcmp(rules, "\xef\xbb\xbf", 3) == 0) rules += 3;
    return robots_rules(rules, path);
}

static int restricted(long status) {
    return status == 401 || status == 403 || status == 429;
}

int research_worker(void) {
    char url[RESEARCH_URL_LIMIT + 1];
    size_t length = fread(url, 1, sizeof url, stdin);
    if (!length || length >= sizeof url || ferror(stdin) || memchr(url, 0, length) != NULL) return 2;
    url[length] = 0;
    const char *path;
    if (!source_parts(url, &path) || curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK) return 2;
    unsigned char *buffer = malloc(ROBOTS_LIMIT + 1);
    if (buffer == NULL) { curl_global_cleanup(); return 2; }
    struct download robots = {.bytes = buffer, .capacity = ROBOTS_LIMIT};
    struct download content = {.bytes = buffer, .capacity = RESEARCH_CONTENT_LIMIT};
    if (!robots_allows(url, path, &robots)) {
        if (restricted(robots.status)) printf("http-%ld", robots.status);
        else fputs("robots-denied", stdout);
    } else if (!fetch(url, &content)) {
        if (restricted(content.status)) printf("http-%ld", content.status);
        else fputs("transfer-failed", stdout);
    } else if (content.status != 200) {
        printf("http-%ld", content.status);
    } else if (content.extension == NULL || !content.length) {
        fputs("unsupported-content", stdout);
    } else {
        printf("snapshot:%s:", content.extension);
        print_encoded(stdout, content.bytes, content.length);
    }
    free(buffer);
    curl_global_cleanup();
    return ferror(stdout) ? 2 : 0;
}
