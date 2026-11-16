/* A minimal test harness: CHECK counts failures and reports where; tests return the number of failures. */
#ifndef N3_TEST_CHECK_H
#define N3_TEST_CHECK_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int n3_checks = 0, n3_failures = 0;

#define CHECK(condition)                                                              \
    do {                                                                              \
        n3_checks++;                                                                  \
        if (!(condition)) {                                                           \
            n3_failures++;                                                            \
            if (n3_failures <= 20) {                                                  \
                fprintf(stderr, "FAILED %s:%d: %s\n", __FILE__, __LINE__, #condition); \
            }                                                                         \
        }                                                                             \
    } while (0)

/* Reads exactly `size` bytes of <root>/<set>/<name>; exits if the file is missing or has another size. */
static void load_file(const char *root, const char *set, const char *name, void *into, size_t size)
{
    char path[512];
    FILE *f;
    snprintf(path, sizeof path, "%s/%s/%s", root, set, name);
    f = fopen(path, "rb");
    if (f == NULL || fread(into, 1, size, f) != size || fgetc(f) != EOF) {
        fprintf(stderr, "cannot read %lu bytes from %s\n", (unsigned long)size, path);
        exit(2);
    }
    fclose(f);
}

static int report(const char *name)
{
    printf("%s: %d checks, %d failed\n", name, n3_checks, n3_failures);
    return n3_failures == 0 ? 0 : 1;
}

#endif /* N3_TEST_CHECK_H */
