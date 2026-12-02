#ifndef CITADEL_EMBEDDING_H
#define CITADEL_EMBEDDING_H

#include <stdio.h>

int embedding_worker_main(void);
int embed_texts(const char *program, const char *encoded, const char *budget, FILE *reply);

#endif
