/* n³'s operations on their own vectors (front.md, 5): each case's blob, a graph, opens, and its inputs, run in order from one
 * fresh state (front.md, 6), give its units bit for bit. A set is known by its folder alone.
 *
 *   test_ops <vectors root> [set ...]      (with no set named, those n³ keeps)
 */
#include "check.h"
#include "n3.h"

static const char *const shipped[] = {"conv_v1", "leaky_bank_v1", "graph_v2"};
#define FILE_WORDS 32768 /* room for any file of a set */
#define FILE_BYTES (FILE_WORDS * sizeof(uint32_t))
static uint32_t *blob_words, *given_words, *expected_words; /* FILE_WORDS each, taken by main */
static char manifest[8192];
static uint8_t scratch[4096], state_a[4096], state_b[4096];
static int32_t units[N3_MAX_UNITS];

/* One case: its blob opened, its inputs run in order from a fresh state, every unit compared. */
static void run_case(const char *root, const char *set, const char *runs, uint16_t version, const char *blob,
                     const char *inputs, const char *expected_units)
{
    const int32_t *expected = (const int32_t *)(const void *)expected_words;
    uint8_t *before = state_a, *after = state_b, *swap;
    n3_front_t front;
    size_t blob_len, given_len, expected_len, input_bytes, count, n, j, at = 0;
    int same = 1;

    blob_len = load_bundle(root, set, blob, blob_words, FILE_BYTES);
    CHECK(n3_front_from_blob(&front, runs, version, (const uint8_t *)blob_words, blob_len, &n3_cores) == N3_OK);
    CHECK(front.declared.scratch_bytes <= sizeof scratch);
    given_len = load_bundle(root, set, inputs, given_words, FILE_BYTES);
    expected_len = load_bundle(root, set, expected_units, expected_words, FILE_BYTES);
    input_bytes = (size_t)front.declared.in_h * front.declared.in_w * front.declared.in_c;
    count = input_bytes ? given_len / input_bytes : 0;
    CHECK(count > 0 && count * input_bytes == given_len && expected_len == count * front.units * 4u);
    CHECK(n3_front_start(&front, before, sizeof state_a) == N3_OK);
    for (n = 0; n < count && expected_len == count * front.units * 4u; n++) {
        CHECK(n3_front_run(&front, (const uint8_t *)given_words + n * input_bytes, 0, scratch, sizeof scratch, before, after,
                           units) == N3_OK);
        for (j = 0; j < front.units; j++, at++) {
            same &= units[j] == expected[at];
        }
        swap = before;
        before = after;
        after = swap;
    }
    if (!same) {
        fprintf(stderr, "%s/%s: the units differ from the vectors\n", set, blob);
    }
    CHECK(same);
}

static void test_a_sets_vectors_hold(const char *root, const char *set)
{
    char name[32], blob[64], inputs[64], expected_units[64];
    const char *at;
    uint16_t version;
    int cases = 0;

    load_manifest(root, set, manifest, sizeof manifest);
    CHECK(manifest_text(manifest, "name", name, sizeof name) != NULL);
    version = (uint16_t)manifest_number(manifest, "version");
    at = manifest_value(manifest, "cases");
    while (at != NULL && (at = manifest_text(at, "blob", blob, sizeof blob)) != NULL) {
        CHECK((at = manifest_text(at, "inputs", inputs, sizeof inputs)) != NULL);
        CHECK(at != NULL && (at = manifest_text(at, "units", expected_units, sizeof expected_units)) != NULL);
        if (at != NULL) {
            run_case(root, set, name, version, blob, inputs, expected_units);
            cases++;
        }
    }
    CHECK(cases > 0);
}

int main(int argc, char **argv)
{
    int k;
    if (argc < 2) {
        fprintf(stderr, "usage: %s <vectors root> [set ...]\n", argv[0]);
        return 2;
    }
    TEST_TAKE(blob_words, FILE_WORDS);
    TEST_TAKE(given_words, FILE_WORDS);
    TEST_TAKE(expected_words, FILE_WORDS);
    if (argc == 2) {
        for (k = 0; k < (int)(sizeof shipped / sizeof shipped[0]); k++) {
            test_a_sets_vectors_hold(argv[1], shipped[k]);
        }
    }
    for (k = 2; k < argc; k++) {
        test_a_sets_vectors_hold(argv[1], argv[k]);
    }
    return report("test_ops");
}
