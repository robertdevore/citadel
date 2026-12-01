#include "office.h"

#include <sandbox.h>
#include <sys/resource.h>

int sandbox_document_worker(void) {
    const struct rlimit cpu = {2, 3};
    const struct rlimit core = {0, 0};
    char *error = NULL;
    if (setrlimit(RLIMIT_CORE, &core) != 0 || setrlimit(RLIMIT_CPU, &cpu) != 0) return 0;
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
    int status = sandbox_init(kSBXProfilePureComputation, SANDBOX_NAMED, &error);
    if (error != NULL) sandbox_free_error(error);
#pragma clang diagnostic pop
    return status == 0;
}
