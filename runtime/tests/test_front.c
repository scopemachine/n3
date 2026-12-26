/* The front contract (spec/front.md) as the C runtime holds it: a FRONT section opens only with a plug-in the runtime
 * offers, a blob that has its digest and a header equal to what the plug-in declares; its ports may have any id 1-254
 * (protocol.md, 2); a step's units stay within their declared ranges or the step fails, and the node's card flags the
 * front until the node changes front; a front that keeps a state steps from one buffer into another (section 6).
 *
 *   test_front <vectors root>
 */
#include "check.h"
#include "n3.h"
#include "n3_internal.h"
#include "n3_plugins.h"

#define SET "node_v1"
#define STATE_SET "node_state_v1"
#define TICKS 360
#define INPUT 196
#define FRONT_AT 16       /* the FRONT payload: a node bundle's first section */
#define DIGEST_AT (FRONT_AT + N3_FRONT_DIGEST_AT)
#define BLOB_AT (FRONT_AT + N3_FRONT_HEADER_BYTES + 2 * N3_FRONT_PORT_BYTES)

static uint32_t bundle_words[16384], copy_words[16384], state_bundle_words[1024];
static const uint8_t *bundle = (const uint8_t *)bundle_words, *state_bundle = (const uint8_t *)state_bundle_words;
static uint8_t *copy = (uint8_t *)copy_words;
static size_t bundle_len, state_bundle_len;
static uint8_t inputs[TICKS][INPUT];
static uint8_t scratch[4096];
static int32_t units[N3_MAX_UNITS];

static int liar_open(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    return n3_graph_plugin.open(params, params_len, blob, len, declared);
}

static int32_t lie; /* what the liar puts in the columnar port's last unit */

static int liar_step(const void *params, const uint8_t *input, uint8_t *work, const uint8_t *before, uint8_t *after,
                     int32_t *out)
{
    const int status = n3_graph_plugin.step(params, input, work, before, after, out);
    out[215] = lie;
    return status;
}

static int failing_step(const void *params, const uint8_t *input, uint8_t *work, const uint8_t *before, uint8_t *after,
                        int32_t *out)
{
    (void)params, (void)input, (void)work, (void)before, (void)after, (void)out;
    return N3_ERR_BUNDLE;
}

static int breaking; /* while set, the flaky plug-in gives a unit below its range */

static int flaky_step(const void *params, const uint8_t *input, uint8_t *work, const uint8_t *before, uint8_t *after,
                      int32_t *out)
{
    const int status = n3_graph_plugin.step(params, input, work, before, after, out);
    if (breaking) {
        out[0] = -1;
    }
    return status;
}

/* graph under other port ids, as another plug-in might declare them. */
static int renumbered_open(void *params, size_t params_len, const uint8_t *blob, size_t len,
                           n3_front_declared_t *declared)
{
    const int status = n3_graph_plugin.open(params, params_len, blob, len, declared);
    declared->ports[0].port_id = 3;
    declared->ports[1].port_id = 254;
    return status;
}

static int graph_step(const void *params, const uint8_t *input, uint8_t *work, const uint8_t *before,
                      uint8_t *after, int32_t *out)
{
    return n3_graph_plugin.step(params, input, work, before, after, out);
}

static const n3_front_plugin_t liar = {N3_FRONT_PLUGIN_SIZES, .name = "graph", .version = 2, .open = liar_open,
                                       .step = liar_step};
static const n3_front_plugin_t failing = {N3_FRONT_PLUGIN_SIZES, .name = "graph", .version = 2, .open = liar_open,
                                          .step = failing_step};
static const n3_front_plugin_t flaky = {N3_FRONT_PLUGIN_SIZES, .name = "graph", .version = 2, .open = liar_open,
                                        .step = flaky_step};
static const n3_front_plugin_t renumbered = {N3_FRONT_PLUGIN_SIZES, .name = "graph", .version = 2,
                                             .open = renumbered_open, .step = graph_step};
static const n3_front_plugin_t graph2 = {N3_FRONT_PLUGIN_SIZES, .name = "graph",
                                         .version = 3}; /* never called: no bundle names it */
static int bank_open(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    return n3_graph_plugin.open(params, params_len, blob, len, declared);
}

static int bank_step(const void *params, const uint8_t *input, uint8_t *work, const uint8_t *before, uint8_t *after,
                     int32_t *out)
{
    return n3_graph_plugin.step(params, input, work, before, after, out);
}

/* A graph front without its `start`: a plug-in that declares a state it cannot begin. */
static const n3_front_plugin_t unstarted = {N3_FRONT_PLUGIN_SIZES, .name = "graph", .version = 2, .open = bank_open,
                                            .step = bank_step};

static n3_node_t node;        /* static: whole node states do not belong on a test's stack */
static n3_node_state_t state;
static uint64_t state_memory[8192];

static void test_conv_opens_node_v1_and_declares_its_ports(void)
{
    n3_front_t front;
    const n3_front_declared_t *d = &front.declared;

    CHECK(n3_front_open(&front, &n3_standard_plugins, bundle, bundle_len) == N3_OK);
    CHECK(front.plugin == &n3_graph_plugin && front.units == 252);
    CHECK(memcmp(front.digest, bundle + DIGEST_AT, N3_DIGEST_BYTES) == 0); /* its identity, with name and version */
    CHECK(d->in_h == 14 && d->in_w == 14 && d->in_c == 1 && d->n_ports == 2);
    CHECK(d->ports[0].port_id == 1 && d->ports[0].units == 216 && d->ports[0].largest == 255);
    CHECK(d->ports[1].port_id == 2 && d->ports[1].units == 36 && d->ports[1].largest == 196 * 255);
    CHECK(d->scratch_bytes == 2964 && /* the builder's first fit, pooling and wide-field sums included in the cost */
          d->cost == 14 * 14 * 12 * 9 + 7 * 7 * 24 * 9 * 12 + 14 * 14 * 12 + 14 * 14 * 12 + 7 * 7 * 24 + 7 * 7 * 24 +
          36);
}

static void test_a_plugin_the_runtime_does_not_offer_is_unsupported(void)
{
    static const n3_front_plugin_t *const others[] = {&graph2};
    const n3_plugins_t none = {N3_PLUGINS_SIZES, NULL, 0}, wrong = {N3_PLUGINS_SIZES, others, 1};
    n3_front_t front;

    CHECK(n3_front_open(&front, &none, bundle, bundle_len) == N3_ERR_UNSUPPORTED);
    CHECK(n3_front_open(&front, &wrong, bundle, bundle_len) == N3_ERR_UNSUPPORTED);
    CHECK(n3_front_open(&front, NULL, bundle, bundle_len) == N3_ERR_ARGUMENT);
    CHECK(n3_front_open(NULL, &n3_standard_plugins, bundle, bundle_len) == N3_ERR_ARGUMENT);
}

/* graph as plug-ins compiled against another n3.h record it: a wider plug-in record, or an older declaration
 * (front.md, 3). Not offered, so a bundle naming graph finds no plug-in. */
static const n3_front_plugin_t same_sizes = {N3_FRONT_PLUGIN_SIZES, .name = "graph", .version = 2, .open = bank_open,
                                             .step = bank_step};
static const n3_front_plugin_t wider = {.plugin_bytes = sizeof(n3_front_plugin_t) + 8,
                                        .declared_bytes = sizeof(n3_front_declared_t), .name = "graph", .version = 2,
                                        .open = bank_open, .step = bank_step};
static const n3_front_plugin_t older = {.plugin_bytes = sizeof(n3_front_plugin_t),
                                        .declared_bytes = sizeof(n3_front_declared_t) - 8, .name = "graph",
                                        .version = 1, .open = bank_open, .step = bank_step};

static void test_a_plugin_compiled_at_other_sizes_is_not_offered(void)
{
    static const n3_front_plugin_t *const same_set[] = {&same_sizes}, *const wider_set[] = {&wider},
                                          *const older_set[] = {&older};
    const n3_plugins_t same = {N3_PLUGINS_SIZES, same_set, 1}, wide = {N3_PLUGINS_SIZES, wider_set, 1},
              old = {N3_PLUGINS_SIZES, older_set, 1};
    n3_front_t front;

    CHECK(n3_front_open(&front, &same, bundle, bundle_len) == N3_OK);
    CHECK(n3_front_open(&front, &wide, bundle, bundle_len) == N3_ERR_UNSUPPORTED);
    CHECK(n3_front_open(&front, &old, bundle, bundle_len) == N3_ERR_UNSUPPORTED);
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
    return n3_front_open(&front, &n3_standard_plugins, copy, len);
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
    CHECK(open_changed(FRONT_AT + 4, '_', 0) == N3_ERR_BUNDLE);               /* not a name: "_onv" */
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
    CHECK(open_changed(FRONT_AT + 4, 'k', 0) == N3_ERR_UNSUPPORTED);          /* "konv": a plug-in nobody offers */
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

    CHECK(n3_front_open(&front, &n3_standard_plugins, bundle, bundle_len) == N3_OK);
    CHECK(n3_front_run(&front, inputs[0], scratch, front.declared.scratch_bytes - 1, NULL, NULL, units) == N3_ERR_BUFFER);
    CHECK(n3_front_run(&front, inputs[0], scratch, front.declared.scratch_bytes, NULL, NULL, units) == N3_OK);
    CHECK(n3_front_run(&front, inputs[0], scratch, sizeof scratch, NULL, NULL, again) == N3_OK);
    for (j = 0; j < front.units; j++) {
        const uint32_t largest = front.declared.ports[j < 216 ? 0 : 1].largest;
        ok &= units[j] == again[j] && units[j] >= 0 && (uint32_t)units[j] <= largest;
    }
    CHECK(ok);
    CHECK(n3_front_run(&front, NULL, scratch, sizeof scratch, NULL, NULL, units) == N3_ERR_ARGUMENT);
}

static void test_a_unit_outside_its_range_fails_the_step_not_the_runtime(void)
{
    static const n3_front_plugin_t *const lying[] = {&liar}, *const broken[] = {&failing};
    const n3_plugins_t with_liar = {N3_PLUGINS_SIZES, lying, 1}, with_failing = {N3_PLUGINS_SIZES, broken, 1};
    n3_front_t front;

    CHECK(n3_front_open(&front, &with_liar, bundle, bundle_len) == N3_OK);
    lie = 255;
    CHECK(n3_front_run(&front, inputs[0], scratch, sizeof scratch, NULL, NULL, units) == N3_OK); /* the largest value is allowed */
    lie = 256;
    CHECK(n3_front_run(&front, inputs[0], scratch, sizeof scratch, NULL, NULL, units) == N3_ERR_FRONT);
    lie = -1;
    CHECK(n3_front_run(&front, inputs[0], scratch, sizeof scratch, NULL, NULL, units) == N3_ERR_FRONT);
    CHECK(n3_front_open(&front, &with_failing, bundle, bundle_len) == N3_OK);
    CHECK(n3_front_run(&front, inputs[0], scratch, sizeof scratch, NULL, NULL, units) == N3_ERR_FRONT);
}

/* The offset of a section's payload in `bytes`. */
static size_t section_at(const uint8_t *bytes, uint16_t tag)
{
    const uint8_t *payload;
    size_t payload_len;
    CHECK(n3_bundle_section(bytes, bundle_len, tag, &payload, &payload_len) == N3_OK);
    return (size_t)(payload - bytes);
}

/* The node bundle in `copy` with its two ports renamed, in the FRONT header and in PORTS. */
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
    return n3_node_step(&node, &state, NEXT(&state), inputs[t], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                        &report);
}

static uint8_t card_flags(void)
{
    uint8_t card[N3_CARD_BYTES];
    n3_node_card(&node, &state, card);
    return card[11];
}

/* protocol.md, 2: a port id is whatever the front declares, 1 to 254; 255 marks an extension and is no port. */
static void test_a_node_sends_the_port_ids_its_front_declares(void)
{
    static const n3_front_plugin_t *const set[] = {&renumbered};
    const n3_plugins_t offered = {N3_PLUGINS_SIZES, set, 1};
    uint8_t out[N3_RADIO_FRAME_BYTES];
    n3_report_t report;
    size_t written = 0;

    rename_ports(3, 254);
    CHECK(n3_node_open(&node, copy, bundle_len, &offered) == N3_OK);
    CHECK(n3_node_start(&node, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_node_step(&node, &state, NEXT(&state), inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_OK);
    CHECK(report.sent == N3_KIND_PORTS && written == 138 && out[8] == 3 && out[118] == 254); /* each port's section */
    rename_ports(3, 255);
    CHECK(n3_node_open(&node, copy, bundle_len, &offered) == N3_ERR_BUNDLE);
    memcpy(copy, bundle, bundle_len);
    copy[section_at(copy, N3_TAG_PORTS) + 4] = 0; /* PORTS alone: 0 is no port id either */
    CHECK(n3_node_open(&node, copy, bundle_len, &n3_standard_plugins) == N3_ERR_BUNDLE);
}

/* front.md, 4: a failed step changes nothing but the flag, which stays until the node changes front. */
static void test_a_front_that_fails_a_step_is_flagged_until_the_node_changes_front(void)
{
    static const n3_front_plugin_t *const set[] = {&flaky};
    const n3_plugins_t offered = {N3_PLUGINS_SIZES, set, 1};
    uint32_t ticks;

    breaking = 0;
    CHECK(n3_node_open(&node, bundle, bundle_len, &offered) == N3_OK);
    CHECK(n3_node_start(&node, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(tick(0) == N3_OK && (card_flags() & N3_FLAG_FRONT) == 0);
    breaking = 1;
    ticks = state.counters.ticks;
    CHECK(tick(1) == N3_ERR_FRONT && state.counters.ticks == ticks); /* the tick did not happen */
    CHECK(card_flags() & N3_FLAG_FRONT);
    breaking = 0;
    CHECK(tick(2) == N3_OK && (card_flags() & N3_FLAG_FRONT)); /* the front broke its contract once */
    CHECK(n3_node_start(&node, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK((card_flags() & N3_FLAG_FRONT) == 0); /* a restart */
}

/* front.md, 6: a graph that keeps a state lives in buffers its caller holds; a step reads one and writes the other. */
static void test_a_front_that_keeps_a_state_steps_from_one_buffer_into_another(void)
{
    static uint8_t before[4096], after[4096], fresh[4096];
    const uint8_t dark = 40, bright = 200;
    n3_front_t front;

    CHECK(n3_front_open(&front, &n3_standard_plugins, state_bundle, state_bundle_len) == N3_OK);
    CHECK(front.plugin == &n3_graph_plugin && front.declared.state_bytes == 24 && front.units == 8);
    memset(before, 0xAB, sizeof before);
    CHECK(n3_front_start(&front, before, 23) == N3_ERR_BUFFER);
    CHECK(n3_front_start(&front, before, sizeof before) == N3_OK);
    memcpy(fresh, before, sizeof fresh);
    CHECK(n3_front_run(&front, &dark, scratch, sizeof scratch, before, after, units) == N3_OK);
    CHECK(memcmp(before, fresh, sizeof fresh) == 0 && units[0] == 40 * 256); /* the state before is only read */
    CHECK(n3_front_run(&front, &bright, scratch, sizeof scratch, after, before, units) == N3_OK);
    CHECK(units[0] > 40 * 256 && units[1] > 0); /* the fastest mean rose above the slower ones */
    CHECK(n3_front_run(&front, &dark, scratch, sizeof scratch, NULL, after, units) == N3_ERR_ARGUMENT);
    CHECK(n3_front_run(&front, &dark, scratch, sizeof scratch, before, before + 4, units) == N3_ERR_ARGUMENT); /* shared */
    CHECK(n3_front_start(&front, NULL, sizeof before) == N3_ERR_ARGUMENT);
}

static void test_a_state_the_header_and_the_runtime_disagree_on_is_refused(void)
{
    static const n3_front_plugin_t *const set[] = {&unstarted};
    const n3_plugins_t without_start = {N3_PLUGINS_SIZES, set, 1};
    n3_front_t front;

    CHECK(open_changed_in(state_bundle, state_bundle_len, FRONT_AT + 76, 20, 1) == N3_ERR_BUNDLE); /* it declares 24 */
    CHECK(open_changed_in(state_bundle, state_bundle_len, FRONT_AT + 76, 0, 1) == N3_ERR_BUNDLE);
    CHECK(open_changed_in(state_bundle, state_bundle_len, FRONT_AT + 76, 257, 1) == N3_ERR_BUNDLE);
    CHECK(n3_front_open(&front, &without_start, state_bundle, state_bundle_len) == N3_ERR_UNSUPPORTED);
}

static uint8_t blob_copy[8192];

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
    static uint8_t params[N3_FRONT_PARAMS_BYTES];
    n3_front_declared_t declared;
    memcpy(blob_copy, blob, len);
    if (wide) {
        put32(blob_copy + at, value);
    } else {
        blob_copy[at] = (uint8_t)value;
    }
    return n3_graph_plugin.open(params, sizeof params, blob_copy, len, &declared);
}

static void test_a_graph_blob_with_a_reserved_byte_or_a_bad_value_is_refused(void)
{
    size_t len;
    const uint8_t *blob = state_blob(&len);
    static uint8_t params[N3_FRONT_PARAMS_BYTES];
    n3_front_declared_t declared;
    CHECK(n3_graph_plugin.open(params, sizeof params, blob, len, &declared) == N3_OK);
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
    bundle_len = load_bundle(argv[1], SET, "node.n3b", bundle_words, sizeof bundle_words);
    load_file(argv[1], SET, "inputs.bin", inputs, sizeof inputs);
    state_bundle_len = load_bundle(argv[1], STATE_SET, "node.n3b", state_bundle_words, sizeof state_bundle_words);
    test_conv_opens_node_v1_and_declares_its_ports();
    test_a_plugin_the_runtime_does_not_offer_is_unsupported();
    test_a_plugin_compiled_at_other_sizes_is_not_offered();
    test_sha256_gives_the_standards_digests();
    test_a_header_that_disagrees_with_its_blob_is_damaged();
    test_a_step_fills_every_port_within_its_range();
    test_a_unit_outside_its_range_fails_the_step_not_the_runtime();
    test_a_node_sends_the_port_ids_its_front_declares();
    test_a_front_that_fails_a_step_is_flagged_until_the_node_changes_front();
    test_a_front_that_keeps_a_state_steps_from_one_buffer_into_another();
    test_a_state_the_header_and_the_runtime_disagree_on_is_refused();
    test_a_graph_blob_with_a_reserved_byte_or_a_bad_value_is_refused();
    return report("test_front");
}
