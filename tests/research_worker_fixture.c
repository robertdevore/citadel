#include "../adapters/research.h"
#include "../adapters/crypto.h"

#include <string.h>

int fixture_worker(void) {
    const char source[] = "https://example.com/specs/fixture.txt";
    const unsigned char content[] = "Fictional Meridian research calibration is 42 units.\n";
    char received[RESEARCH_URL_LIMIT + 1];
    size_t used = fread(received, 1, sizeof received, stdin);
    if (used != sizeof source - 1 || memcmp(received, source, used) != 0) return 2;
    fputs("snapshot:txt:", stdout);
    print_encoded(stdout, content, sizeof content - 1);
    return 0;
}
