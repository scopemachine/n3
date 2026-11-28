/* The front contract (spec/front.md) as the C runtime holds it: a FRONT section opens only with a plug-in the runtime
 * offers, a blob that has its digest and a header equal to what the plug-in declares; a step's units stay within their
 * declared ranges or the step fails.
 *
 *   test_front <vectors root>
 */
#include "check.h"
#include "n3.h"
#include "n3_internal.h"
#include "n3_plugins.h"

#define SET "node_v1"
#define TICKS 360
#define INPUT 196
#define FRONT_AT 16       /* the FRONT payload: a node bundle's first section */
#define DIGEST_AT (FRONT_AT + 28)
#define BLOB_AT (FRONT_AT + 76 + 2 * 8)

static uint32_t bundle_words[16384], copy_words[16384], blob_words[16384], given_words[16384], expected_words[16384];
static const uint8_t *bundle = (const uint8_t *)bundle_words;
static uint8_t *copy = (uint8_t *)copy_words;
static size_t bundle_len;
static uint8_t inputs[TICKS][INPUT];
static uint8_t scratch[4096];
static int32_t units[N3_MAX_UNITS];

static int liar_open(void *params, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    return n3_conv_plugin.open(params, blob, len, declared);
}

static int32_t lie; /* what the liar puts in the columnar port's last unit */

static int liar_step(const void *params, const uint8_t *input, uint8_t *work, int32_t *out)
{
    const int status = n3_conv_plugin.step(params, input, work, out);
    out[215] = lie;
    return status;
}

static int failing_step(const void *params, const uint8_t *input, uint8_t *work, int32_t *out)
{
    (void)params, (void)input, (void)work, (void)out;
    return N3_ERR_BUNDLE;
}

static const n3_front_plugin_t liar = {"conv", 1, liar_open, liar_step};
static const n3_front_plugin_t failing = {"conv", 1, liar_open, failing_step};
static const n3_front_plugin_t conv2 = {"conv", 2, NULL, NULL}; /* never called: no bundle names it */

static void test_conv_opens_node_v1_and_declares_its_ports(void)
{
    n3_front_t front;
    const n3_front_declared_t *d = &front.declared;

    CHECK(n3_front_open(&front, &n3_standard_plugins, bundle, bundle_len, N3_TAG_FRONT) == N3_OK);
    CHECK(front.plugin == &n3_conv_plugin && front.units == 252);
    CHECK(memcmp(front.digest, bundle + DIGEST_AT, N3_DIGEST_BYTES) == 0); /* its identity, with name and version */
    CHECK(d->in_h == 14 && d->in_w == 14 && d->in_c == 1 && d->n_ports == 2);
    CHECK(d->ports[0].port_id == N3_PORT_COLUMNAR && d->ports[0].units == 216 && d->ports[0].largest == 255);
    CHECK(d->ports[1].port_id == N3_PORT_WIDE && d->ports[1].units == 36 && d->ports[1].largest == 196 * 255);
    CHECK(d->scratch_bytes == 2352 && d->cost == 14 * 14 * 12 * 9 + 7 * 7 * 24 * 9 * 12);
    CHECK(n3_front_open(&front, &n3_standard_plugins, bundle, bundle_len, N3_TAG_SHADOW) == N3_OK);
}

static void test_a_plugin_the_runtime_does_not_offer_is_unsupported(void)
{
    static const n3_front_plugin_t *const others[] = {&conv2};
    const n3_plugins_t none = {NULL, 0}, wrong = {others, 1};
    n3_front_t front;

    CHECK(n3_front_open(&front, &none, bundle, bundle_len, N3_TAG_FRONT) == N3_ERR_UNSUPPORTED);
    CHECK(n3_front_open(&front, &wrong, bundle, bundle_len, N3_TAG_FRONT) == N3_ERR_UNSUPPORTED);
    CHECK(n3_front_open(&front, NULL, bundle, bundle_len, N3_TAG_FRONT) == N3_ERR_ARGUMENT);
    CHECK(n3_front_open(NULL, &n3_standard_plugins, bundle, bundle_len, N3_TAG_FRONT) == N3_ERR_ARGUMENT);
}

static void put32(uint8_t *at, uint32_t value)
{
    at[0] = (uint8_t)value;
    at[1] = (uint8_t)(value >> 8);
    at[2] = (uint8_t)(value >> 16);
    at[3] = (uint8_t)(value >> 24);
}

/* The bundle with one byte of the FRONT section changed, or a 32-bit field when `wide`. */
static int open_changed(size_t at, uint32_t value, int wide)
{
    n3_front_t front;
    memcpy(copy, bundle, bundle_len);
    if (wide) {
        put32(copy + at, value);
    } else {
        copy[at] = (uint8_t)value;
    }
    return n3_front_open(&front, &n3_standard_plugins, copy, bundle_len, N3_TAG_FRONT);
}

static void test_a_header_that_disagrees_with_its_blob_is_damaged(void)
{
    CHECK(open_changed(FRONT_AT + 2, 0, 0) == N3_ERR_BUNDLE);                 /* a name of no bytes */
    CHECK(open_changed(FRONT_AT + 2, 25, 0) == N3_ERR_BUNDLE);                /* longer than 24 */
    CHECK(open_changed(FRONT_AT + 3, 1, 0) == N3_ERR_BUNDLE);                 /* reserved */
    CHECK(open_changed(FRONT_AT + 4, '_', 0) == N3_ERR_BUNDLE);               /* not a name: "_onv" */
    CHECK(open_changed(FRONT_AT + 9, 1, 0) == N3_ERR_BUNDLE);                 /* a byte after the name */
    CHECK(open_changed(DIGEST_AT, bundle[DIGEST_AT] ^ 1u, 0) == N3_ERR_BUNDLE);         /* the digest */
    CHECK(open_changed(DIGEST_AT + 31, bundle[DIGEST_AT + 31] ^ 1u, 0) == N3_ERR_BUNDLE); /* its last byte */
    CHECK(open_changed(BLOB_AT + 20, bundle[BLOB_AT + 20] ^ 1u, 0) == N3_ERR_BUNDLE);     /* the blob */
    CHECK(open_changed(FRONT_AT + 60, 7, 0) == N3_ERR_BUNDLE);                /* input height */
    CHECK(open_changed(FRONT_AT + 63, 0, 0) == N3_ERR_BUNDLE);                /* no port */
    CHECK(open_changed(FRONT_AT + 64, 1, 1) == N3_ERR_BUNDLE);                /* scratch bytes */
    CHECK(open_changed(FRONT_AT + 68, 1, 1) == N3_ERR_BUNDLE);                /* cost */
    CHECK(open_changed(FRONT_AT + 72, 8, 1) == N3_ERR_BUNDLE);                /* blob length */
    CHECK(open_changed(FRONT_AT + 77, 1, 0) == N3_ERR_BUNDLE);                /* a port's reserved byte */
    CHECK(open_changed(FRONT_AT + 80, 254, 1) == N3_ERR_BUNDLE);              /* the columnar port's largest value */
    CHECK(open_changed(FRONT_AT + 4, 'k', 0) == N3_ERR_UNSUPPORTED);          /* "konv": a plug-in nobody offers */
    CHECK(open_changed(FRONT_AT, 2, 0) == N3_ERR_UNSUPPORTED);                /* conv 2 */
    CHECK(open_changed(FRONT_AT + 63, N3_MAX_PORTS + 1, 0) == N3_ERR_UNSUPPORTED); /* more ports than this runtime */
}

/* FIPS 180-4's examples: one block, none, and a message whose padding takes a second block. */
static void test_sha256_gives_the_standards_digests(void)
{
    static const uint8_t abc[32] = {0xba, 0x78, 0x16, 0xbf, 0x8f, 0x01, 0xcf, 0xea, 0x41, 0x41, 0x40, 0xde, 0x5d, 0xae, 0x22,
                                    0x23, 0xb0, 0x03, 0x61, 0xa3, 0x96, 0x17, 0x7a, 0x9c, 0xb4, 0x10, 0xff, 0x61, 0xf2, 0x00,
                                    0x15, 0xad};
    static const uint8_t empty[32] = {0xe3, 0xb0, 0xc4, 0x42, 0x98, 0xfc, 0x1c, 0x14, 0x9a, 0xfb, 0xf4, 0xc8, 0x99, 0x6f, 0xb9,
                                      0x24, 0x27, 0xae, 0x41, 0xe4, 0x64, 0x9b, 0x93, 0x4c, 0xa4, 0x95, 0x99, 0x1b, 0x78, 0x52,
                                      0xb8, 0x55};
    static const uint8_t two_blocks[32] = {0x24, 0x8d, 0x6a, 0x61, 0xd2, 0x06, 0x38, 0xb8, 0xe5, 0xc0, 0x26, 0x93, 0x0c, 0x3e,
                                           0x60, 0x39, 0xa3, 0x3c, 0xe4, 0x59, 0x64, 0xff, 0x21, 0x67, 0xf6, 0xec, 0xed, 0xd4,
                                           0x19, 0xdb, 0x06, 0xc1};
    static const char long_message[] = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";
    uint8_t digest[N3_DIGEST_BYTES];

    n3_sha256((const uint8_t *)"abc", 3, digest);
    CHECK(memcmp(digest, abc, sizeof digest) == 0);
    n3_sha256(NULL, 0, digest);
    CHECK(memcmp(digest, empty, sizeof digest) == 0);
    n3_sha256((const uint8_t *)long_message, sizeof long_message - 1, digest);
    CHECK(memcmp(digest, two_blocks, sizeof digest) == 0);
}

static void test_a_step_fills_every_port_within_its_range(void)
{
    n3_front_t front;
    int32_t again[N3_MAX_UNITS];
    uint16_t j;
    int ok = 1;

    CHECK(n3_front_open(&front, &n3_standard_plugins, bundle, bundle_len, N3_TAG_FRONT) == N3_OK);
    CHECK(n3_front_run(&front, inputs[0], scratch, front.declared.scratch_bytes - 1, units) == N3_ERR_BUFFER);
    CHECK(n3_front_run(&front, inputs[0], scratch, front.declared.scratch_bytes, units) == N3_OK);
    CHECK(n3_front_run(&front, inputs[0], scratch, sizeof scratch, again) == N3_OK);
    for (j = 0; j < front.units; j++) {
        const uint32_t largest = front.declared.ports[j < 216 ? 0 : 1].largest;
        ok &= units[j] == again[j] && units[j] >= 0 && (uint32_t)units[j] <= largest;
    }
    CHECK(ok);
    CHECK(n3_front_run(&front, NULL, scratch, sizeof scratch, units) == N3_ERR_ARGUMENT);
}

static void test_a_unit_outside_its_range_fails_the_step_not_the_runtime(void)
{
    static const n3_front_plugin_t *const lying[] = {&liar}, *const broken[] = {&failing};
    const n3_plugins_t with_liar = {lying, 1}, with_failing = {broken, 1};
    n3_front_t front;

    CHECK(n3_front_open(&front, &with_liar, bundle, bundle_len, N3_TAG_FRONT) == N3_OK);
    lie = 255;
    CHECK(n3_front_run(&front, inputs[0], scratch, sizeof scratch, units) == N3_OK); /* the largest value is allowed */
    lie = 256;
    CHECK(n3_front_run(&front, inputs[0], scratch, sizeof scratch, units) == N3_ERR_FRONT);
    lie = -1;
    CHECK(n3_front_run(&front, inputs[0], scratch, sizeof scratch, units) == N3_ERR_FRONT);
    CHECK(n3_front_open(&front, &with_failing, bundle, bundle_len, N3_TAG_FRONT) == N3_OK);
    CHECK(n3_front_run(&front, inputs[0], scratch, sizeof scratch, units) == N3_ERR_FRONT);
}

/* front.md, 5: the conv plug-in alone, outside any bundle, gives the units of its own vectors (spec/vectors/conv_v1). */
static void test_the_conv_plugin_reproduces_its_vectors(const char *root)
{
    static const char *const cases[] = {"imagery", "sound", "three-layers"};
    const int32_t *expected = (const int32_t *)(const void *)expected_words;
    char file[64];
    size_t k, n, at, j;

    for (k = 0; k < sizeof cases / sizeof cases[0]; k++) {
        n3_front_t front;
        size_t blob_len, given_len, expected_len, input_bytes, count;
        uint8_t p;
        int same = 1;

        memset(&front, 0, sizeof front);
        snprintf(file, sizeof file, "%s.blob", cases[k]);
        blob_len = load_bundle(root, "conv_v1", file, blob_words, sizeof blob_words);
        CHECK(n3_conv_plugin.open(front.params, (const uint8_t *)blob_words, blob_len, &front.declared) == N3_OK);
        front.plugin = &n3_conv_plugin;
        for (p = 0; p < front.declared.n_ports; p++) {
            front.units = (uint16_t)(front.units + front.declared.ports[p].units);
        }
        snprintf(file, sizeof file, "%s.inputs.bin", cases[k]);
        given_len = load_bundle(root, "conv_v1", file, given_words, sizeof given_words);
        snprintf(file, sizeof file, "%s.units.bin", cases[k]);
        expected_len = load_bundle(root, "conv_v1", file, expected_words, sizeof expected_words);
        input_bytes = (size_t)front.declared.in_h * front.declared.in_w * front.declared.in_c;
        count = given_len / input_bytes;
        CHECK(count > 0 && count * input_bytes == given_len && expected_len == count * front.units * 4u);
        for (n = 0, at = 0; n < count && expected_len == count * front.units * 4u; n++) {
            CHECK(n3_front_run(&front, (const uint8_t *)given_words + n * input_bytes, scratch, sizeof scratch, units) ==
                  N3_OK);
            for (j = 0; j < front.units; j++, at++) {
                same &= units[j] == expected[at];
            }
        }
        CHECK(same);
    }
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s <vectors root>\n", argv[0]);
        return 2;
    }
    bundle_len = load_bundle(argv[1], SET, "node.n3b", bundle_words, sizeof bundle_words);
    load_file(argv[1], SET, "inputs.bin", inputs, sizeof inputs);
    test_conv_opens_node_v1_and_declares_its_ports();
    test_a_plugin_the_runtime_does_not_offer_is_unsupported();
    test_sha256_gives_the_standards_digests();
    test_a_header_that_disagrees_with_its_blob_is_damaged();
    test_a_step_fills_every_port_within_its_range();
    test_a_unit_outside_its_range_fails_the_step_not_the_runtime();
    test_the_conv_plugin_reproduces_its_vectors(argv[1]);
    return report("test_front");
}
