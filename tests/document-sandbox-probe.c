#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <sandbox.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>

static int denied(void) { return errno == EPERM || errno == EACCES; }

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    struct sockaddr_in address = {0};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    address.sin_port = htons((uint16_t)atoi(argv[2]));

    int file = open(argv[1], O_RDONLY);
    int network = socket(AF_INET, SOCK_STREAM, 0);
    if (file < 0 || network < 0 ||
        connect(network, (struct sockaddr *)&address, sizeof address) != 0) return 3;
    close(file);
    close(network);

    char *error = NULL;
    if (sandbox_init(kSBXProfilePureComputation, SANDBOX_NAMED, &error) != 0) {
        if (error != NULL) sandbox_free_error(error);
        return 4;
    }

    file = open(argv[1], O_RDONLY);
    if (file >= 0 || !denied()) return 5;
    network = socket(AF_INET, SOCK_STREAM, 0);
    if (network < 0) return denied() ? 0 : 6;
    if (connect(network, (struct sockaddr *)&address, sizeof address) == 0) return 7;
    return denied() ? 0 : 8;
}
