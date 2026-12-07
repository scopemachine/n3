/* A minimal test harness: CHECK counts failures and reports where; tests return the number of failures. */
#ifndef N3_TEST_CHECK_H
#define N3_TEST_CHECK_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* The block a device lives in, in the tests: room for any device of the golden vectors (the largest needs about
 * 130 kB), and its guards in a sanitised build. */
#define TEST_DEVICE_BYTES (192u * 1024u)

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
static inline void load_file(const char *root, const char *set, const char *name, void *into, size_t size)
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

/* Reads a whole file of at most `max` bytes (a bundle, whose size the test need not know); returns its size. */
static inline size_t load_bundle(const char *root, const char *set, const char *name, void *into, size_t max)
{
    char path[512];
    FILE *f;
    size_t size;
    snprintf(path, sizeof path, "%s/%s/%s", root, set, name);
    f = fopen(path, "rb");
    size = f == NULL ? 0 : fread(into, 1, max, f);
    if (f == NULL || size == 0 || fgetc(f) != EOF) {
        fprintf(stderr, "cannot read %s into %lu bytes\n", path, (unsigned long)max);
        exit(2);
    }
    fclose(f);
    return size;
}

/* A set's manifest.json as text, ending in a zero byte. */
static inline void load_manifest(const char *root, const char *set, char *text, size_t max)
{
    const size_t size = load_bundle(root, set, "manifest.json", text, max - 1);
    text[size] = '\0';
}

/* Where the value of the next "key" after `from` starts in a manifest, or NULL. A scan, not a parser: the manifests are
 * tools/make_vectors.py's (spec/vectors/README.md), a key, a colon, a space and the value. */
static inline const char *manifest_value(const char *from, const char *key)
{
    char quoted[64];
    const char *at;
    snprintf(quoted, sizeof quoted, "\"%s\": ", key);
    at = strstr(from, quoted);
    return at == NULL ? NULL : at + strlen(quoted);
}

/* The number after the next "key", or -1. */
static inline long manifest_number(const char *from, const char *key)
{
    const char *at = manifest_value(from, key);
    return at == NULL ? -1 : strtol(at, NULL, 10);
}

/* The string after the next "key" into `out` (size bytes); returns where the scan goes on, or NULL. */
static inline const char *manifest_text(const char *from, const char *key, char *out, size_t size)
{
    const char *at = manifest_value(from, key), *end;
    if (at == NULL || *at != '"' || (end = strchr(at + 1, '"')) == NULL || (size_t)(end - at - 1) >= size) {
        return NULL;
    }
    memcpy(out, at + 1, (size_t)(end - at - 1));
    out[end - at - 1] = '\0';
    return end + 1;
}

static inline int report(const char *name)
{
    printf("%s: %d checks, %d failed\n", name, n3_checks, n3_failures);
    return n3_failures == 0 ? 0 : 1;
}

/* The now of a part ticking on its own (arithmetic.md, 16j): the tick after its last. */
#define NEXT(state) (&(n3_now_t){(state)->counters.ticks, 0u, 0u, 0u})

#endif /* N3_TEST_CHECK_H */
