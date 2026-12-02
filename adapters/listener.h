#ifndef CITADEL_LISTENER_H
#define CITADEL_LISTENER_H

int managed_listen(const char *root);
int managed_stop(const char *root);
void managed_listener_join(void);
int managed_listener_finish(void);
int detach_listener(int json);

#endif
