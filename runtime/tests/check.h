/* A minimal test harness: CHECK counts failures and reports where; tests return the number of failures. */
#ifndef N3_TEST_CHECK_H
#define N3_TEST_CHECK_H

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* The block a device lives in, in the tests: room for any device of the golden vectors (the largest needs about
 * 130 kB), and its guards in a sanitised build. */
#define TEST_DEVICE_BYTES (192u * 1024u)

/* A test's large buffers come from the heap: the board links every test into one firmware, runs them one at a time and
 * has 8 MB of PSRAM for all of it. A test holds at most TEST_HEAP_MIB at once, on the host too, and
 * tools/check_esp_ram.py adds that to what the firmware links static. */
#define TEST_HEAP_MIB 3u
#define TEST_HEAP_BUFFERS 32

/* Points `pointer` at `count` zeroed elements of its type. */
#define TEST_TAKE(pointer, count) ((pointer) = test_take((count) * sizeof *(pointer)))

static int n3_checks = 0, n3_failures = 0;
static struct {
    void *at;
    size_t bytes;
} n3_buffers[TEST_HEAP_BUFFERS];
static size_t n3_n_buffers = 0, n3_heap_bytes = 0;

static inline size_t test_misalignment(const void *at)
{
    return (uintptr_t)at % 8u;
}

/* `bytes` zeros, 8-aligned, held until test_release() or report(); exits when the test's heap has no room for them. */
static inline void *test_take(size_t bytes)
{
    const int room = n3_n_buffers < TEST_HEAP_BUFFERS && bytes <= TEST_HEAP_MIB * 1024u * 1024u - n3_heap_bytes;
    unsigned char *at = room ? calloc(1, bytes) : NULL;
    if (at != NULL && test_misalignment(at) != 0) { /* ESP-IDF's heap aligns to 4; a host's exact size stays exact */
        free(at);
        at = calloc(1, bytes + 7u);
    }
    if (at == NULL) {
        fprintf(stderr, "no room for a test buffer of %lu bytes beside %lu held\n", (unsigned long)bytes,
                (unsigned long)n3_heap_bytes);
        exit(2);
    }
    n3_buffers[n3_n_buffers].at = at;
    n3_buffers[n3_n_buffers].bytes = bytes;
    n3_n_buffers++;
    n3_heap_bytes += bytes;
    return at + (8u - test_misalignment(at)) % 8u;
}

/* How many buffers are held: what test_release() keeps. */
static inline size_t test_held(void)
{
    return n3_n_buffers;
}

/* Frees every buffer taken after the first `kept`. */
static inline void test_release(size_t kept)
{
    while (n3_n_buffers > kept) {
        n3_n_buffers--;
        n3_heap_bytes -= n3_buffers[n3_n_buffers].bytes;
        free(n3_buffers[n3_n_buffers].at);
    }
}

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
    test_release(0);
    printf("%s: %d checks, %d failed\n", name, n3_checks, n3_failures);
    return n3_failures == 0 ? 0 : 1;
}

/* The now of a part ticking on its own (arithmetic.md, 16j): the tick after its last. */
#define NEXT(state) (&(n3_now_t){(state)->counters.ticks, 0u, 0u, 0u})

#endif /* N3_TEST_CHECK_H */
