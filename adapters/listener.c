#include "listener.h"

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

static const char control_name[] = ".listener.sock";
static int directory = -1;
static int lease = -1;
static int listener = -1;
static int accepted = -1;
static int wake[2] = {-1, -1};
static pthread_t monitor;
static int monitoring;
static int published;

static int open_address(const char *root, struct sockaddr_un *address) {
    int fd = open(root, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) return -1;
    struct stat st, resolved;
    char *path = realpath(root, NULL);
    *address = (struct sockaddr_un){.sun_family = AF_UNIX};
    int length = path ? snprintf(address->sun_path, sizeof address->sun_path, "%s/%s", path, control_name) : -1;
    int valid = length > 0 && (size_t)length < sizeof address->sun_path &&
        fstat(fd, &st) == 0 && st.st_uid == geteuid() && (st.st_mode & 07777) == 0700 &&
        stat(path, &resolved) == 0 && st.st_dev == resolved.st_dev && st.st_ino == resolved.st_ino;
    free(path);
    if (!valid) { close(fd); return -1; }
    address->sun_len = SUN_LEN(address);
    return fd;
}

// Return zero for absence, one for an owner-only endpoint, and minus one for an unsafe path.
static int control_state(int fd) {
    struct stat st;
    if (fstatat(fd, control_name, &st, AT_SYMLINK_NOFOLLOW) != 0) return errno == ENOENT ? 0 : -1;
    return S_ISSOCK(st.st_mode) && st.st_uid == geteuid() && (st.st_mode & 0077) == 0 ? 1 : -1;
}

static int same_user(int fd) {
    uid_t uid;
    gid_t gid;
    return getpeereid(fd, &uid, &gid) == 0 && uid == geteuid();
}

static int wait_input(struct pollfd *fds, nfds_t count, int timeout) {
    int result;
    do { result = poll(fds, count, timeout); } while (result < 0 && errno == EINTR);
    return result;
}

static void *serve_control(void *unused) {
    (void)unused;
    struct pollfd events[] = {{.fd = wake[0], .events = POLLIN}, {.fd = listener, .events = POLLIN}};
    while (wait_input(events, 2, -1) > 0 && !events[0].revents && events[1].revents == POLLIN) {
        int client = accept(listener, NULL, NULL);
        if (client < 0) {
            if (errno == EINTR || errno == EAGAIN) continue;
            break;
        }
        if (fcntl(client, F_SETFD, FD_CLOEXEC) == 0 && same_user(client) && write(client, "S", 1) == 1) {
            accepted = client;
            kill(getpid(), SIGTERM);
            break;
        }
        close(client);
    }
    return NULL;
}

int managed_listen(const char *root) {
    if (directory >= 0) return 0;
    struct sockaddr_un address;
    directory = open_address(root, &address);
    if (directory < 0) return 0;
    lease = openat(directory, ".listener.lock", O_CREAT | O_RDWR | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC, 0600);
    struct stat st;
    if (lease < 0 || fstat(lease, &st) != 0 || !S_ISREG(st.st_mode) || st.st_uid != geteuid() ||
        st.st_nlink != 1 || (st.st_mode & 07777) != 0600 || flock(lease, LOCK_EX | LOCK_NB) != 0) goto failure;
    int state = control_state(directory);
    if (state < 0 || (state == 1 && unlinkat(directory, control_name, 0) != 0)) goto failure;
    listener = socket(AF_UNIX, SOCK_STREAM, 0);
    if (listener < 0 || fcntl(listener, F_SETFD, FD_CLOEXEC) != 0 || fcntl(listener, F_SETFL, O_NONBLOCK) != 0 ||
        bind(listener, (struct sockaddr *)&address, address.sun_len) != 0) goto failure;
    published = 1;
    if (listen(listener, 4) != 0 || pipe(wake) != 0 || fcntl(wake[0], F_SETFD, FD_CLOEXEC) != 0 ||
        fcntl(wake[1], F_SETFD, FD_CLOEXEC) != 0 || pthread_create(&monitor, NULL, serve_control, NULL) != 0)
        goto failure;
    monitoring = 1;
    return 1;
failure:
    managed_listener_finish();
    return 0;
}

void managed_listener_join(void) {
    if (!monitoring) return;
    close(wake[1]);
    wake[1] = -1;
    pthread_join(monitor, NULL);
    monitoring = 0;
}

int managed_listener_finish(void) {
    int requested = accepted >= 0;
    if (listener >= 0) close(listener);
    if (published) unlinkat(directory, control_name, 0);
    if (lease >= 0) close(lease);
    if (directory >= 0) close(directory);
    if (wake[0] >= 0) close(wake[0]);
    if (wake[1] >= 0) close(wake[1]);
    if (accepted >= 0) close(accepted);
    directory = lease = listener = accepted = wake[0] = wake[1] = -1;
    published = 0;
    return requested;
}

// Return one after the supervisor releases its lease, zero if absent, or minus one on error.
int managed_stop(const char *root) {
    struct sockaddr_un address;
    int fd = open_address(root, &address);
    if (fd < 0) return -1;
    int state = control_state(fd);
    close(fd);
    if (state != 1) return state;
    int client = socket(AF_UNIX, SOCK_STREAM, 0);
    if (client < 0) return -1;
    int result = -1;
    if (fcntl(client, F_SETFL, O_NONBLOCK) != 0) goto done;
    if (connect(client, (struct sockaddr *)&address, address.sun_len) != 0) {
        if (errno == ENOENT || errno == ECONNREFUSED) result = 0;
        goto done;
    }
    if (!same_user(client)) goto done;
    struct pollfd event = {.fd = client, .events = POLLIN};
    char response;
    if (wait_input(&event, 1, 5000) > 0 && read(client, &response, 1) == 1 && response == 'S' &&
        wait_input(&event, 1, 5000) > 0 && read(client, &response, 1) == 0) result = 1;
done:
    close(client);
    return result;
}
