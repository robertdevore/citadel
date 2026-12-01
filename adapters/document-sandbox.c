#include "office.h"

#include <CoreFoundation/CoreFoundation.h>
#include <sandbox.h>
#include <sys/resource.h>

int sandbox_document_worker(int graphics) {
    const struct rlimit cpu = {2, 3};
    const struct rlimit core = {0, 0};
    char *error = NULL;
    if (setrlimit(RLIMIT_CORE, &core) != 0 || setrlimit(RLIMIT_CPU, &cpu) != 0) return 0;
    if (graphics) {
        // ImageIO consults the running executable's bundle metadata lazily.
        // Cache it before the profile denies bundle lookups. Document input is still unread.
        CFBundleRef bundle = CFBundleGetMainBundle();
        if (!bundle) return 0;
        (void)CFBundleGetInfoDictionary(bundle);
    }
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
    int status = sandbox_init(kSBXProfilePureComputation, SANDBOX_NAMED, &error);
    if (error != NULL) sandbox_free_error(error);
#pragma clang diagnostic pop
    return status == 0;
}
