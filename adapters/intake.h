#ifndef CITADEL_INTAKE_H
#define CITADEL_INTAKE_H

#include <stdio.h>

FILE *open_import_file(const char *path);
int list_import_tree(const char *path, int allow_empty, FILE *reply);

#endif
