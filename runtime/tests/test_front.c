/* The front contract (spec/front.md) as the C runtime holds it: a FRONT section opens only when it runs n³'s operations or a
 * core the device has, and its blob has its digest and declares what its header says; a step's units stay within their
 * ranges or the step fails, and the view's card flags the front until the view changes front; a front that keeps a state
 * steps from one buffer into another (section 6).
 *
 *   test_front <vectors root>
 */
#include "check.h"
#include "n3.h"
#include "n3_internal.h"
#include "probe_core.h"

#define SET "view_v1"
#define STATE_SET "view_state_v1"
#define TICKS 360
#define INPUT 196
#define FRONT_AT 16       /* the FRONT payload: a view bundle's first section */
#define DIGEST_AT (FRONT_AT + N3_FRONT_DIGEST_AT)
#define BLOB_AT (FRONT_AT + N3_FRONT_HEADER_BYTES + 2 * N3_FRONT_PORT_BYTES)

static uint32_t bundle_words[16384], copy_words[16384], state_bundle_words[1024];
static const uint8_t *bundle = (const uint8_t *)bundle_words, *state_bundle = (const uint8_t *)state_bundle_words;
static uint8_t *copy = (uint8_t *)copy_words;
static size_t bundle_len, state_bundle_len;
static uint8_t inputs[TICKS][INPUT];
static uint8_t scratch[4096];
static int32_t units[N3_MAX_UNITS];

static n3_view_t view;        /* static: whole view states do not belong on a test's stack */
static n3_view_state_t state;
static uint64_t state_memory[8192];

static void test_a_graph_opens_view_v1_and_declares_its_ports(void)
{
    n3_front_t front;
    const n3_front_declared_t *d = &front.declared;

    CHECK(n3_front_open(&front, bundle, bundle_len, &n3_cores) == N3_OK);
    CHECK(front.core == NULL && front.units == 252);
    CHECK(memcmp(front.digest, bundle + DIGEST_AT, N3_DIGEST_BYTES) == 0); /* its identity, with name and version */
    CHECK(d->in_h == 14 && d->in_w == 14 && d->in_c == 1 && d->n_ports == 2);
    CHECK(d->ports[0].port_id == 1 && d->ports[0].units == 216 && d->ports[0].largest == 255);
    CHECK(d->ports[1].port_id == 2 && d->ports[1].units == 36 && d->ports[1].largest == 196 * 255);
    CHECK(d->scratch_bytes == 2964 && /* the builder's first fit, pooling and wide-field sums included in the cost */
          d->cost == 14 * 14 * 12 * 9 + 7 * 7 * 24 * 9 * 12 + 14 * 14 * 12 + 14 * 14 * 12 + 7 * 7 * 24 + 7 * 7 * 24 +
          36);
}

/* front.md, 1: a core is the device's own, by its name and its version. */
static void test_a_core_the_device_does_not_have_is_unsupported(void)
{
    static const n3_core_t another = {"probe", 8, sizeof(probe_t), probe_step, probe_refusal, NULL, probe_keeps, probe_gives};
    static const n3_core_t *const others[] = {&another}, *const both[] = {&another, &probe};
    const n3_cores_t changed = {others, 1, NULL, 0}, several = {both, 2, NULL, 0};
    const size_t len = probe_view(copy, bundle, bundle_len);
    n3_front_t front;

    CHECK(n3_front_open(&front, copy, len, &n3_cores) == N3_ERR_UNSUPPORTED); /* n³ has none of its own */
    CHECK(n3_front_open(&front, copy, len, &changed) == N3_ERR_UNSUPPORTED);  /* the same name, other C */
    CHECK(n3_front_open(&front, copy, len, &several) == N3_OK && front.core == &probe);
    CHECK(front.units == 252 && front.declared.state_bytes == PROBE_STATE && front.declared.cost == 0);
    CHECK(n3_front_open(&front, bundle, bundle_len, &several) == N3_OK && front.core == NULL); /* a graph runs beside them */
    CHECK(n3_front_open(&front, bundle, bundle_len, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_front_open(NULL, bundle, bundle_len, &n3_cores) == N3_ERR_ARGUMENT);
}

/* front.md, 5: a front's vectors hold its blob alone, and the name and version of what runs it. */
static void test_a_front_opens_from_its_blob_as_from_its_bundle(void)
{
    const uint8_t *blob = bundle + BLOB_AT;
    const size_t len = n3_rd32(bundle + FRONT_AT + 80);
    n3_front_t front, bundled;

    CHECK(n3_front_open(&bundled, bundle, bundle_len, &n3_cores) == N3_OK);
    CHECK(n3_front_from_blob(&front, "graph", 2, blob, len, &n3_cores) == N3_OK && front.units == bundled.units);
    CHECK(memcmp(front.digest, bundled.digest, N3_DIGEST_BYTES) == 0);
    CHECK(n3_front_from_blob(&front, "graph", 1, blob, len, &n3_cores) == N3_ERR_UNSUPPORTED);
    CHECK(n3_front_from_blob(&front, "probe", 7, blob, len, &n3_cores) == N3_ERR_UNSUPPORTED);
    CHECK(n3_front_from_blob(&front, "probe", 7, blob, len, &probe_cores) == N3_ERR_BUNDLE); /* a graph is no core's blob */
    CHECK(n3_front_from_blob(&front, "graph", 2, blob, len - 4, &n3_cores) == N3_ERR_BUNDLE);
    CHECK(n3_front_from_blob(&front, NULL, 2, blob, len, &n3_cores) == N3_ERR_ARGUMENT);
}

static void put32(uint8_t *at, uint32_t value)
{
    at[0] = (uint8_t)value;
    at[1] = (uint8_t)(value >> 8);
    at[2] = (uint8_t)(value >> 16);
    at[3] = (uint8_t)(value >> 24);
}

/* A bundle with one byte of its FRONT section changed, or a 32-bit field when `wide`. */
static int open_changed_in(const uint8_t *source, size_t len, size_t at, uint32_t value, int wide)
{
    n3_front_t front;
    memcpy(copy, source, len);
    if (wide) {
        put32(copy + at, value);
    } else {
        copy[at] = (uint8_t)value;
    }
    return n3_front_open(&front, copy, len, &n3_cores);
}

static int open_changed(size_t at, uint32_t value, int wide)
{
    return open_changed_in(bundle, bundle_len, at, value, wide);
}

static void test_a_header_that_disagrees_with_its_blob_is_damaged(void)
{
    CHECK(open_changed(FRONT_AT + 2, 0, 0) == N3_ERR_BUNDLE);                 /* a name of no bytes */
    CHECK(open_changed(FRONT_AT + 2, 25, 0) == N3_ERR_BUNDLE);                /* longer than 24 */
    CHECK(open_changed(FRONT_AT + 3, 1, 0) == N3_ERR_BUNDLE);                 /* reserved */
    CHECK(open_changed(FRONT_AT + 4, '_', 0) == N3_ERR_BUNDLE);               /* not a name: "_raph" */
    CHECK(open_changed(FRONT_AT + 9, 1, 0) == N3_ERR_BUNDLE);                 /* a byte after the name */
    CHECK(open_changed(DIGEST_AT, bundle[DIGEST_AT] ^ 1u, 0) == N3_ERR_BUNDLE);         /* the digest */
    CHECK(open_changed(DIGEST_AT + 31, bundle[DIGEST_AT + 31] ^ 1u, 0) == N3_ERR_BUNDLE); /* its last byte */
    CHECK(open_changed(BLOB_AT + 20, bundle[BLOB_AT + 20] ^ 1u, 0) == N3_ERR_BUNDLE);     /* the blob */
    CHECK(open_changed(FRONT_AT + 60, 7, 0) == N3_ERR_BUNDLE);                /* input height */
    CHECK(open_changed(FRONT_AT + 67, 1, 0) == N3_ERR_BUNDLE);                /* the header's reserved byte */
    CHECK(open_changed(FRONT_AT + 66, 0, 0) == N3_ERR_BUNDLE);                /* no port */
    CHECK(open_changed(FRONT_AT + 68, 1, 1) == N3_ERR_BUNDLE);                /* scratch bytes */
    CHECK(open_changed(FRONT_AT + 72, 1, 1) == N3_ERR_BUNDLE);                /* cost */
    CHECK(open_changed(FRONT_AT + 76, 4, 1) == N3_ERR_BUNDLE);                /* state bytes: this graph keeps none */
    CHECK(open_changed(FRONT_AT + 80, 8, 1) == N3_ERR_BUNDLE);                /* blob length */
    CHECK(open_changed(FRONT_AT + 85, 1, 0) == N3_ERR_BUNDLE);                /* a port's reserved byte */
    CHECK(open_changed(FRONT_AT + 88, 254, 1) == N3_ERR_BUNDLE);              /* the columnar port's largest value */
    CHECK(open_changed(FRONT_AT + 4, 'k', 0) == N3_ERR_UNSUPPORTED);          /* "kraph": neither a graph nor a core of this device */
    CHECK(open_changed(FRONT_AT, 1, 0) == N3_ERR_UNSUPPORTED);                /* graph 1 */
    CHECK(open_changed(FRONT_AT + 66, N3_MAX_PORTS + 1, 0) == N3_ERR_UNSUPPORTED); /* more ports than this runtime */
    CHECK(open_changed(FRONT_AT + 76, 1, 1) == N3_ERR_BUNDLE); /* a state it did not declare */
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
    static int32_t again[N3_MAX_UNITS];
    uint16_t j;
    int ok = 1;

    CHECK(n3_front_open(&front, bundle, bundle_len, &n3_cores) == N3_OK);
    CHECK(n3_front_run(&front, inputs[0], 0, scratch, front.declared.scratch_bytes - 1, NULL, NULL, units) == N3_ERR_BUFFER);
    CHECK(n3_front_run(&front, inputs[0], 0, scratch, front.declared.scratch_bytes, NULL, NULL, units) == N3_OK);
    CHECK(n3_front_run(&front, inputs[0], 0, scratch, sizeof scratch, NULL, NULL, again) == N3_OK);
    for (j = 0; j < front.units; j++) {
        const uint32_t largest = front.declared.ports[j < 216 ? 0 : 1].largest;
        ok &= units[j] == again[j] && units[j] >= 0 && (uint32_t)units[j] <= largest;
    }
    CHECK(ok);
    CHECK(n3_front_run(&front, NULL, 0, scratch, sizeof scratch, NULL, NULL, units) == N3_ERR_ARGUMENT);
}

/* front.md, 4 and 8: a core's unit past its largest is told as the largest; one below 0 fails the step. */
static void test_a_unit_outside_its_range_fails_the_step_not_the_runtime(void)
{
    static uint8_t before[PROBE_STATE], after[PROBE_STATE];
    const size_t len = probe_view(copy, bundle, bundle_len);
    n3_front_t front;

    CHECK(n3_front_open(&front, copy, len, &probe_cores) == N3_OK && n3_front_start(&front, before, sizeof before) == N3_OK);
    probe_adds = 0;
    CHECK(n3_front_run(&front, inputs[0], 0, scratch, sizeof scratch, before, after, units) == N3_OK);
    CHECK(units[0] == inputs[0][0] && units[195] == inputs[0][195] && units[196] == inputs[0][0] && units[216] == 1);
    probe_adds = 256;
    CHECK(n3_front_run(&front, inputs[0], 0, scratch, sizeof scratch, before, after, units) == N3_OK && units[0] == 255);
    probe_adds = -256;
    CHECK(n3_front_run(&front, inputs[0], 0, scratch, sizeof scratch, before, after, units) == N3_ERR_FRONT);
    probe_adds = 0;
    copy[16 + N3_FRONT_HEADER_BYTES + 2 * N3_FRONT_PORT_BYTES] = 3; /* its blob, damaged in memory after it opened */
    CHECK(n3_front_run(&front, inputs[0], 0, scratch, sizeof scratch, before, after, units) == N3_ERR_FRONT);
}

/* arithmetic.md, 16j: a step after skipped ticks starts from what they left. The probe's count halves on each, and what it
 * had before is read where it lies, on any byte. */
static void test_what_a_core_keeps_fades_over_skipped_ticks_as_it_states(void)
{
    static uint8_t before[PROBE_STATE + 1], after[PROBE_STATE];
    static const struct { uint32_t skipped, left; } gaps[] = {{0, 1000}, {1, 500}, {3, 125}, {4, 62}, {40, 0}, {UINT32_MAX, 0}};
    const size_t len = probe_view(copy, bundle, bundle_len);
    n3_front_t front;
    size_t k;

    probe_adds = 0;
    CHECK(n3_front_open(&front, copy, len, &probe_cores) == N3_OK && n3_front_start(&front, before + 1, PROBE_STATE) == N3_OK);
    probe_put32(before + 1, 1000);
    for (k = 0; k < sizeof gaps / sizeof *gaps; k++) {
        CHECK(n3_front_run(&front, inputs[0], gaps[k].skipped, scratch, sizeof scratch, before + 1, after, units) == N3_OK);
        CHECK(n3_rd32(after) == gaps[k].left + 1u && n3_rd32(before + 1) == 1000);
    }
}

static void test_a_front_that_never_opened_runs_nothing(void)
{
    n3_front_t front;
    memset(&front, 0, sizeof front);
    CHECK(n3_front_run(&front, inputs[0], 0, scratch, sizeof scratch, NULL, NULL, units) == N3_ERR_ARGUMENT);
    CHECK(n3_front_start(&front, scratch, sizeof scratch) == N3_ERR_ARGUMENT);
}

/* The offset of a section's payload in `bytes`. */
static size_t section_at(const uint8_t *bytes, uint16_t tag)
{
    const uint8_t *payload;
    size_t payload_len;
    CHECK(n3_bundle_section(bytes, bundle_len, tag, &payload, &payload_len) == N3_OK);
    return (size_t)(payload - bytes);
}

/* The view bundle in `copy` with its two ports renamed, in the FRONT header and in PORTS. */
static void rename_ports(uint8_t first, uint8_t second)
{
    size_t at;

    memcpy(copy, bundle, bundle_len);
    at = section_at(copy, N3_TAG_FRONT) + N3_FRONT_HEADER_BYTES;
    copy[at] = first;
    copy[at + N3_FRONT_PORT_BYTES] = second;
    at = section_at(copy, N3_TAG_PORTS) + 4; /* past the count: the first port, then its segments of 8 bytes */
    copy[at] = first;
    copy[at + 4u + 8u * copy[at + 1]] = second;
}

static int tick(int t)
{
    uint8_t out[N3_RADIO_FRAME_BYTES];
    n3_report_t report;
    size_t written;
    return n3_view_step(&view, &state, NEXT(&state), inputs[t], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                        &report);
}

static uint8_t card_flags(void)
{
    uint8_t card[N3_CARD_BYTES];
    n3_view_card(&view, &state, card);
    return card[11];
}

/* protocol.md, 2: a port travels under the id its front declares, and FRONT and PORTS name the same ones. */
static void test_a_view_sends_the_port_ids_its_front_declares(void)
{
    uint8_t out[N3_RADIO_FRAME_BYTES];
    n3_report_t report;
    size_t written = 0;

    CHECK(n3_view_open(&view, bundle, bundle_len, &n3_cores) == N3_OK);
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_view_step(&view, &state, NEXT(&state), inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_OK);
    CHECK(report.sent == N3_KIND_PORTS && written == 138 && out[8] == 1 && out[118] == 2); /* each port's section */
    rename_ports(1, 3); /* the blob declares 1 and 2 */
    CHECK(n3_view_open(&view, copy, bundle_len, &n3_cores) == N3_ERR_BUNDLE);
    rename_ports(1, 255); /* no port: it marks an extension */
    CHECK(n3_view_open(&view, copy, bundle_len, &n3_cores) == N3_ERR_BUNDLE);
    memcpy(copy, bundle, bundle_len);
    copy[section_at(copy, N3_TAG_PORTS) + 4] = 0; /* PORTS alone: 0 is no port id either */
    CHECK(n3_view_open(&view, copy, bundle_len, &n3_cores) == N3_ERR_BUNDLE);
}

/* front.md, 4: a failed step changes nothing but the flag, which stays until the view changes front. */
static void test_a_front_that_fails_a_step_is_flagged_until_the_view_changes_front(void)
{
    const size_t len = probe_view(copy, bundle, bundle_len);
    uint32_t ticks;

    probe_adds = 0;
    CHECK(n3_view_open(&view, copy, len, &probe_cores) == N3_OK);
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(tick(0) == N3_OK && (card_flags() & N3_FLAG_FRONT) == 0);
    probe_adds = -256;
    ticks = state.counters.ticks;
    CHECK(tick(1) == N3_ERR_FRONT && state.counters.ticks == ticks); /* the tick did not happen */
    CHECK(card_flags() & N3_FLAG_FRONT);
    probe_adds = 0;
    CHECK(tick(2) == N3_OK && (card_flags() & N3_FLAG_FRONT)); /* the front broke its contract once */
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK((card_flags() & N3_FLAG_FRONT) == 0); /* a restart */
}

/* front.md, 6: a graph that keeps a state lives in buffers its caller holds; a step reads one and writes the other. */
static void test_a_front_that_keeps_a_state_steps_from_one_buffer_into_another(void)
{
    static uint8_t before[4096], after[4096], fresh[4096];
    const uint8_t dark = 40, bright = 200;
    n3_front_t front;

    CHECK(n3_front_open(&front, state_bundle, state_bundle_len, &n3_cores) == N3_OK);
    CHECK(front.core == NULL && front.declared.state_bytes == 24 && front.units == 8);
    memset(before, 0xAB, sizeof before);
    CHECK(n3_front_start(&front, before, 23) == N3_ERR_BUFFER);
    CHECK(n3_front_start(&front, before, sizeof before) == N3_OK);
    memcpy(fresh, before, sizeof fresh);
    CHECK(n3_front_run(&front, &dark, 0, scratch, sizeof scratch, before, after, units) == N3_OK);
    CHECK(memcmp(before, fresh, sizeof fresh) == 0 && units[0] == 40 * 256); /* the state before is only read */
    CHECK(n3_front_run(&front, &bright, 0, scratch, sizeof scratch, after, before, units) == N3_OK);
    CHECK(units[0] > 40 * 256 && units[1] > 0); /* the fastest mean rose above the slower ones */
    CHECK(n3_front_run(&front, &dark, 0, scratch, sizeof scratch, NULL, after, units) == N3_ERR_ARGUMENT);
    CHECK(n3_front_run(&front, &dark, 0, scratch, sizeof scratch, before, before + 4, units) == N3_ERR_ARGUMENT); /* shared */
    CHECK(n3_front_start(&front, NULL, sizeof before) == N3_ERR_ARGUMENT);
}

/* A mean of what is usual is as it was, however long nobody looked (arithmetic.md, 16j). */
static void test_a_leaky_mean_stays_over_skipped_ticks(void)
{
    static uint8_t before[4096], ran[4096], slept[4096];
    static const uint8_t bright = 200, dark = 40;
    n3_front_t front;

    CHECK(n3_front_open(&front, state_bundle, state_bundle_len, &n3_cores) == N3_OK);
    CHECK(n3_front_start(&front, ran, sizeof ran) == N3_OK);
    CHECK(n3_front_run(&front, &bright, 0, scratch, sizeof scratch, ran, before, units) == N3_OK);
    CHECK(n3_front_run(&front, &dark, 0, scratch, sizeof scratch, before, ran, units) == N3_OK);
    CHECK(n3_front_run(&front, &dark, 1000000, scratch, sizeof scratch, before, slept, units) == N3_OK);
    CHECK(memcmp(ran, slept, front.declared.state_bytes) == 0 && memcmp(ran, before, front.declared.state_bytes) != 0);
}

static void test_a_state_the_header_and_the_runtime_disagree_on_is_refused(void)
{
    CHECK(open_changed_in(state_bundle, state_bundle_len, FRONT_AT + 76, 20, 1) == N3_ERR_BUNDLE); /* it declares 24 */
    CHECK(open_changed_in(state_bundle, state_bundle_len, FRONT_AT + 76, 0, 1) == N3_ERR_BUNDLE);
    CHECK(open_changed_in(state_bundle, state_bundle_len, FRONT_AT + 76, 257, 1) == N3_ERR_BUNDLE);
}

static uint32_t blob_words[2048];
static uint8_t *blob_copy = (uint8_t *)blob_words;

static const uint8_t *state_blob(size_t *len)
{
    const uint8_t *front;
    size_t front_len;
    CHECK(n3_bundle_section(state_bundle, state_bundle_len, N3_TAG_FRONT, &front, &front_len) == N3_OK);
    CHECK(front_len >= N3_FRONT_HEADER_BYTES);
    *len = n3_rd32(front + 80);
    return front + N3_FRONT_HEADER_BYTES + (size_t)front[66] * N3_FRONT_PORT_BYTES;
}

static int open_blob_copy(size_t at, uint32_t value, int wide)
{
    size_t len;
    const uint8_t *blob = state_blob(&len);
    n3_front_t front;
    memcpy(blob_copy, blob, len);
    if (wide) {
        put32(blob_copy + at, value);
    } else {
        blob_copy[at] = (uint8_t)value;
    }
    return n3_front_from_blob(&front, N3_GRAPH, N3_GRAPH_VERSION, blob_copy, len, &n3_cores);
}

static void test_a_graph_blob_with_a_reserved_byte_or_a_bad_value_is_refused(void)
{
    size_t len;
    const uint8_t *blob = state_blob(&len);
    n3_front_t front;
    CHECK(n3_front_from_blob(&front, N3_GRAPH, N3_GRAPH_VERSION, blob, len, &n3_cores) == N3_OK);
    CHECK(open_blob_copy(11, 1, 0) == N3_ERR_BUNDLE);                 /* the header's reserved byte */
    CHECK(open_blob_copy(12 + 3, 1, 0) == N3_ERR_BUNDLE);             /* the record's reserved byte */
    {
        size_t at = 12 + 32;
        CHECK(open_blob_copy(at, 1, 0) == N3_ERR_BUNDLE);             /* a value not below its own */
    }
    CHECK(open_blob_copy(0, 3, 0) == N3_ERR_UNSUPPORTED);             /* a set above 2 */
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s <vectors root>\n", argv[0]);
        return 2;
    }
    bundle_len = load_bundle(argv[1], SET, "view.n3b", bundle_words, sizeof bundle_words);
    load_file(argv[1], SET, "inputs.bin", inputs, sizeof inputs);
    state_bundle_len = load_bundle(argv[1], STATE_SET, "view.n3b", state_bundle_words, sizeof state_bundle_words);
    test_a_graph_opens_view_v1_and_declares_its_ports();
    test_a_core_the_device_does_not_have_is_unsupported();
    test_a_front_opens_from_its_blob_as_from_its_bundle();
    test_sha256_gives_the_standards_digests();
    test_a_header_that_disagrees_with_its_blob_is_damaged();
    test_a_step_fills_every_port_within_its_range();
    test_a_unit_outside_its_range_fails_the_step_not_the_runtime();
    test_what_a_core_keeps_fades_over_skipped_ticks_as_it_states();
    test_a_front_that_never_opened_runs_nothing();
    test_a_view_sends_the_port_ids_its_front_declares();
    test_a_front_that_fails_a_step_is_flagged_until_the_view_changes_front();
    test_a_front_that_keeps_a_state_steps_from_one_buffer_into_another();
    test_a_leaky_mean_stays_over_skipped_ticks();
    test_a_state_the_header_and_the_runtime_disagree_on_is_refused();
    test_a_graph_blob_with_a_reserved_byte_or_a_bad_value_is_refused();
    return report("test_front");
}
