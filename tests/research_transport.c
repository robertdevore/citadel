#include "../adapters/research.c"

#include <assert.h>

static int allowed(const char *rules, const char *path) {
    char *copy = strdup(rules);
    assert(copy != NULL);
    int result = robots_rules(copy, path);
    free(copy);
    return result;
}

int main(void) {
    assert(research_validate_url("https://example.com/"));
    assert(research_validate_url("https://www.example.com/research/report.pdf"));
    assert(!research_validate_url("https://www.example.com./"));
    assert(!research_validate_url("https://www.example.com/path//child"));
    assert(!research_validate_url("https://www.example.com/path/../child"));
    assert(!research_validate_url("https://user@example.com/"));
    assert(!research_validate_url("https://[::1]/"));
    assert(!research_validate_url("https://test.local/"));
    assert(!research_validate_url("https://example.com/path?query"));
    assert(public_ipv4(0x68121451U));
    const uint32_t rejected[] = {
        0x00000000U, 0x0a000001U, 0x64400001U, 0x7f000001U, 0xa9fe0101U,
        0xac100001U, 0xc0000201U, 0xc0a80101U, 0xc6120001U, 0xc6336401U,
        0xcb007101U, 0xe0000001U, 0xf0000001U
    };
    for (size_t i = 0; i < sizeof rejected / sizeof rejected[0]; ++i) assert(!public_ipv4(rejected[i]));

    assert(!allowed("User-agent: *\rDisallow: /closed\r", "/closed/index"));
    assert(allowed("User-agent: *\nDisallow: /closed\n", "/opened/index"));
    assert(allowed("User-agent: *\nDisallow: /\nAllow: /open\n", "/open/file"));
    assert(!allowed("User-agent: *\nDisallow: /%70rivate/*/source$\n", "/private/test/source"));
    assert(allowed("User-agent: *\nDisallow: /%70rivate/*/source$\n", "/private/test/source.txt"));
    assert(!allowed("User-agent: *\nCrawl-delay: 5\n", "/any"));
    assert(!allowed("User-agent: *\nDisallow: /\n"
                    "User-agent: CitadelResearch\nAllow: /\n"
                    "User-agent: CitadelResearch\nDisallow: /closed\n", "/closed"));
    assert(allowed("User-agent: *\nDisallow: /\n"
                   "User-agent: CitadelResearch\nAllow: /open\n", "/open"));
    puts("research transport policy passed");
    return 0;
}
