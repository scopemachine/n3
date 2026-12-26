/* Robustness: a caller's mistakes are refused with an error, never a crash, and nothing a radio or
 * a damaged bundle can deliver crashes the runtime or leaves undefined behaviour (the sanitiser build checks that).
 *
 *   test_robust <vectors root> [seed]
 *
 * Fuzzing is deterministic (xorshift32; the seed is fixed unless given), so a failure always reproduces. A longer
 * campaign: build with -DBUNDLE_MUTATIONS=... -DMESSAGE_MUTATIONS=... and run with several seeds.
 */
#include "check.h"
#include "n3.h"
#include "n3_device.h"
#include "n3_internal.h"
#include "n3_plugins.h"

#define SET "node_v1"
#define STATE_SET "node_state_v1" /* a node whose front keeps a state: the graph's parser and step */
#define TICKS 360
#define SLOTS 4
#define SLOT 140
#define INPUT 196
#ifndef BUNDLE_MUTATIONS
#define BUNDLE_MUTATIONS 3000
#endif
#ifndef MESSAGE_MUTATIONS
#define MESSAGE_MUTATIONS 20000
#endif
#define MAX_MESSAGE 300
#define SNAPSHOT_MAX 32768 /* room for any snapshot of the fuzzed devices */

static uint32_t bundle_words[16384], mutated_words[16384], resolver_set_words[4096], reader_words[1024], natural_words[1024];
static uint32_t acting_words[1024];
static n3_acting_t acting;
static n3_rows_t rows;
static n3_natural_t natural;
static n3_natural_work_t natural_work;
/* A reader's statistics, rows and refit work area, at the largest a reader has. */
static uint64_t natural_memory[10240], rows_memory[2400], work_memory[4096];
static uint32_t state_bundle_words[1024];
static uint8_t inputs[TICKS][INPUT];
static uint8_t (*heard)[SLOTS][SLOT]; /* TICKS of them, taken by main */
static const uint8_t *bundle = (const uint8_t *)bundle_words;
static uint8_t *mutated = (uint8_t *)mutated_words;
static const uint8_t *resolver_set_bundle = (const uint8_t *)resolver_set_words, *reader_bundle = (const uint8_t *)reader_words,
                     *natural_bundle = (const uint8_t *)natural_words, *acting_bundle = (const uint8_t *)acting_words;
static const uint8_t *state_bundle = (const uint8_t *)state_bundle_words;
static size_t bundle_len, resolver_set_len, reader_len, natural_len, acting_len, state_bundle_len;
static n3_node_t node;
static n3_node_state_t state;
static uint64_t state_memory[8192], reader_memory[8192], acting_memory[2048];
static n3_reader_t reader;
static n3_reader_state_t reader_state;
static uint8_t scratch[4096], out[256];
static uint32_t device_words[8192], acting_device_words[8192];

/* A device bundle to fuzz and the names a firmware wires it by. */
typedef struct {
    const uint8_t *bundle;
    size_t len;
    const char *inputs[2], *outputs[2];
} fuzzed_device_t;
static fuzzed_device_t demo_device = {(const uint8_t *)device_words, 0, {"light-window", "light-lamp"},
                                      {"night-light", "reading-light"}};
static fuzzed_device_t acting_device = {(const uint8_t *)acting_device_words, 0, {"light-left", "light-right"},
                                        {"steer", "night-light"}};
static const uint8_t *device_bundle = (const uint8_t *)device_words;
static size_t device_len;
static uint64_t block[TEST_DEVICE_BYTES / 8]; /* the block a device lives in */
static n3_device_t *device;                    /* the device that opened last */
static n3_device_report_t device_report;
static uint32_t rng = 2463534242u;

static uint32_t next(void)
{
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng;
}

/* A little-endian uint32 of a bundle, read as the spec lays it out. */
static uint32_t n3_rd32_test(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static int is_error(int status)
{
    return status >= N3_ERR_FRONT && status <= N3_ERR_BUNDLE;
}

static int step(const uint8_t *input, const uint8_t *const *messages, const size_t *lengths, size_t n)
{
    n3_report_t report;
    size_t written = 0;
    return n3_node_step(&node, &state, NEXT(&state), input, messages, lengths, n, scratch, sizeof scratch, out, sizeof out, &written,
                        &report);
}

/* --- a caller's mistakes ---------------------------------------------------------------------------------------- */

static void test_null_arguments_are_refused_not_followed(void)
{
    const uint8_t *messages[1] = {NULL};
    size_t lengths[1] = {10}, written = 0;
    n3_report_t report;
    n3_header_t header;
    uint8_t card[N3_CARD_BYTES];

    CHECK(n3_node_open(NULL, bundle, bundle_len, &n3_standard_plugins) == N3_ERR_ARGUMENT);
    CHECK(n3_node_open(&node, NULL, bundle_len, &n3_standard_plugins) == N3_ERR_ARGUMENT);
    CHECK(n3_node_open(&node, bundle, bundle_len, &n3_standard_plugins) == N3_OK);
    CHECK(n3_node_start(&node, NULL, NULL, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_node_start(NULL, &state, state_memory, sizeof state_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_node_start(&node, &state, NULL, sizeof state_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_node_start(&node, &state, (uint8_t *)state_memory + 4, sizeof state_memory - 8) == N3_ERR_ARGUMENT);
    CHECK(n3_node_start(&node, &state, state_memory, 1) == N3_ERR_BUFFER);
    CHECK(n3_node_start(&node, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_node_step(NULL, &state, NEXT(&state), inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, NULL, &(n3_now_t){0}, inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, &state, NEXT(&state), NULL, NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, &state, NEXT(&state), inputs[0], NULL, NULL, 1, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT); /* one message announced, none given */
    CHECK(n3_node_step(&node, &state, NEXT(&state), inputs[0], NULL, NULL, 0, NULL, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, &state, NEXT(&state), inputs[0], NULL, NULL, 0, scratch, sizeof scratch, NULL, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, &state, NEXT(&state), inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, NULL,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, &state, NEXT(&state), inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       NULL) == N3_ERR_ARGUMENT);
    CHECK(state.counters.ticks == 0); /* every refusal left the node as it was */
    CHECK(step(inputs[0], messages, lengths, 1) == N3_OK); /* a NULL message in the list is skipped */
    CHECK(n3_node_mute(NULL, &state, 2) == N3_ERR_ARGUMENT);
    CHECK(n3_node_unmute(&node, NULL, 2) == N3_ERR_ARGUMENT);
    CHECK(n3_node_publish(&node, &state, 0, NULL, 250, &written) == N3_ERR_ARGUMENT);
    n3_node_recalibrate(&node, NULL);
    n3_node_card(&node, NULL, card);
    n3_node_card(&node, &state, NULL);
    CHECK(n3_message_check(NULL, 10, &header) == N3_ERR_MESSAGE);
    CHECK(n3_message_check(heard[0][0] + 1, heard[0][0][0], NULL) == N3_ERR_ARGUMENT);
}

static void test_a_state_that_was_never_started_is_refused(void)
{
    n3_node_state_t blank;
    n3_report_t report;
    size_t written = 0;
    memset(&blank, 0, sizeof blank);
    CHECK(n3_node_open(&node, bundle, bundle_len, &n3_standard_plugins) == N3_OK);
    CHECK(n3_node_step(&node, &blank, NEXT(&blank), inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_STATE);
    CHECK(n3_node_mute(&node, &blank, 2) == N3_ERR_STATE);
    CHECK(n3_node_start(&node, &blank, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_node_step(&node, &blank, NEXT(&blank), inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_OK);
}

/* A state no memory holds is never started: where size_t is 32 bits, its size does not fit one. */
static void test_a_state_that_does_not_fit_is_not_started(void)
{
    static n3_node_t vast;
    n3_node_state_t unstarted;
    vast.units = 1;
    vast.front.units = 1;
    vast.front.declared.state_bytes = UINT32_MAX - 3u;
    CHECK(n3_node_state_bytes(&vast) > UINT32_MAX - 3u);
    CHECK(n3_node_start(&vast, &unstarted, state_memory, sizeof state_memory) == N3_ERR_BUFFER);
}

/* --- what a radio or a damaged bundle can deliver ---------------------------------------------------------------- */

static void mutate(uint8_t *bytes, size_t len)
{
    uint32_t k, flips = 1 + next() % 8;
    switch (next() % 3) {
    case 0: /* bit flips */
        for (k = 0; k < flips && len; k++) {
            bytes[next() % len] ^= (uint8_t)(1u << (next() % 8));
        }
        break;
    case 1: /* random bytes over a stretch */
        for (k = 0; k < 4 * flips && len; k++) {
            bytes[next() % len] = (uint8_t)next();
        }
        break;
    default: /* a counter or a length pushed to an extreme */
        if (len) {
            bytes[next() % len] = (next() & 1) ? 0xFF : 0x00;
        }
        break;
    }
}

/* What a receiver's check may answer: taken, damaged, or of a protocol version it does not read (protocol.md, 1). */
static int heard_or_refused(int status)
{
    return status == N3_OK || status == N3_ERR_MESSAGE || status == N3_ERR_UNSUPPORTED;
}

/* A bundle or a message of a version this runtime does not read is unsupported, not damaged (decision 85). */
static void test_a_version_this_runtime_does_not_read_is_unsupported(void)
{
    uint8_t message[SLOT];
    n3_header_t header;
    size_t needed = 0, slot = 0;
    memcpy(mutated, bundle, bundle_len);
    mutated[4] = 2;
    CHECK(n3_node_open(&node, mutated, bundle_len, &n3_standard_plugins) == N3_ERR_UNSUPPORTED);
    mutated[4] = 0;
    CHECK(n3_node_open(&node, mutated, bundle_len, &n3_standard_plugins) == N3_ERR_UNSUPPORTED);
    mutated[4] = 1;
    mutated[2] = 'C'; /* the magic: damaged */
    CHECK(n3_node_open(&node, mutated, bundle_len, &n3_standard_plugins) == N3_ERR_BUNDLE);
    memcpy(mutated, device_words, device_len);
    mutated[4] = 2;
    CHECK(n3_device_needs(mutated, device_len, &n3_standard_plugins, &needed, NULL) == N3_ERR_UNSUPPORTED);
    while (slot + 1 < SLOTS && heard[0][slot][0] == 0) {
        slot++;
    }
    memcpy(message, heard[0][slot] + 1, heard[0][slot][0]);
    CHECK(n3_message_check(message, heard[0][slot][0], &header) == N3_OK);
    message[4] = 1;
    CHECK(n3_message_check(message, heard[0][slot][0], &header) == N3_ERR_UNSUPPORTED);
}

static void test_damaged_bundles_are_refused_or_run_safely(const uint8_t *original, size_t original_len)
{
    int k, t, opened = 0, refused = 0;
    for (k = 0; k < BUNDLE_MUTATIONS; k++) {
        size_t len = original_len;
        int status;
        memcpy(mutated, original, original_len);
        mutate(mutated, len);
        if (next() % 4 == 0) {
            len = next() % original_len; /* cut short */
        }
        status = n3_node_open(&node, mutated, len, &n3_standard_plugins);
        CHECK(status == N3_OK || is_error(status));
        if (status != N3_OK) {
            refused++;
            continue;
        }
        opened++;
        if (n3_node_start(&node, &state, state_memory, sizeof state_memory) != N3_OK) {
            continue; /* its state does not fit the test's memory */
        }
        for (t = 0; t < 3; t++) {
            const uint8_t *messages[SLOTS];
            size_t lengths[SLOTS], s;
            for (s = 0; s < SLOTS; s++) {
                messages[s] = heard[t][s] + 1;
                lengths[s] = heard[t][s][0];
            }
            status = step(inputs[(k + t) % TICKS], messages, lengths, SLOTS);
            CHECK(status == N3_OK || is_error(status));
        }
    }
    CHECK(refused > 0 && opened > 0); /* the mutations reach both outcomes */
}

static int reader_step(const uint8_t *const *messages, const size_t *lengths, size_t n)
{
    n3_reader_report_t report;
    size_t written = 0;
    return n3_reader_step(&reader, &reader_state, NEXT(&reader_state), messages, lengths, n, out, sizeof out, &written, &report);
}

/* A forged front: its blob changed and its digest recomputed, as anyone can, so the plug-in's own parser and kernels
 * meet it (a digest tells damage apart, not intent; spec/front.md, 1). */
static void forge_front(uint8_t *bytes, size_t len)
{
    const uint8_t *payload;
    size_t payload_len, at, blob_at;

    if (n3_bundle_section(bytes, len, N3_TAG_FRONT, &payload, &payload_len) != N3_OK || payload_len < N3_FRONT_HEADER_BYTES) {
        return;
    }
    at = (size_t)(payload - bytes);
    blob_at = N3_FRONT_HEADER_BYTES + (size_t)N3_FRONT_PORT_BYTES * payload[N3_FRONT_N_PORTS_AT];
    if (blob_at >= payload_len) {
        return;
    }
    mutate(bytes + at + blob_at, payload_len - blob_at);
    n3_sha256(payload + blob_at, payload_len - blob_at, bytes + at + N3_FRONT_DIGEST_AT);
}

static void test_forged_fronts_are_refused_or_run_safely(const uint8_t *original, size_t original_len)
{
    int k, t, opened = 0, refused = 0;
    for (k = 0; k < BUNDLE_MUTATIONS; k++) {
        int status;
        memcpy(mutated, original, original_len);
        forge_front(mutated, original_len);
        status = n3_node_open(&node, mutated, original_len, &n3_standard_plugins);
        CHECK(status == N3_OK || is_error(status));
        if (status != N3_OK) {
            refused++;
            continue;
        }
        opened++;
        if (n3_node_start(&node, &state, state_memory, sizeof state_memory) != N3_OK) {
            continue;
        }
        for (t = 0; t < 3; t++) {
            status = step(inputs[(k + t) % TICKS], NULL, NULL, 0);
            CHECK(status == N3_OK || is_error(status));
        }
    }
    CHECK(opened > 0 && refused > 0); /* both the plug-in's refusals and its kernels were reached */
}

/* A reader that acts (16l): its tick, a target and a side after each tick, taught after the second, then a mute's
 * take-up. Every call may refuse, none may crash or leave a sum unbounded. */
static void act_after(int t, int k)
{
    n3_acting_report_t tick;
    int status = n3_acting_tick(&reader, &reader_state, &acting, &tick);
    CHECK(status == N3_OK);
    CHECK(tick.value >= reader.act.low && tick.value <= reader.act.high);
    status = n3_acting_target(&reader, &reader_state, &acting, &rows,
                              reader.act.low + (int32_t)(next() % (uint32_t)(reader.act.high - reader.act.low + 1)));
    CHECK(status == 0 || status == 1 || is_error(status));
    status = n3_acting_side(&reader, &reader_state, &acting, next() % 2 ? 1 : -1);
    CHECK(status == 0 || status == 1 || is_error(status));
    if (t == 1) {
        status = n3_acting_taught(&reader, &reader_state, &acting, &rows, &natural_work);
        CHECK(status == N3_OK || is_error(status));
    }
    if (t == 2 && reader.receiver.n_senders > 0) {
        n3_sender_t sender;
        CHECK(n3_receiver_sender(&reader.receiver, (uint8_t)(k % reader.receiver.n_senders), &sender) == N3_OK);
        CHECK(n3_reader_mute(&reader, &reader_state, sender.id) == N3_OK);
        status = n3_acting_refit(&reader, &reader_state, &acting, &rows, &natural_work);
        CHECK(status == 0 || status == 1 || is_error(status));
    }
    CHECK(n3_rows_check(&reader, &rows) == N3_OK);
}

/* The statistics of a natural reader, or the rows of one that acts, and the work area for their refit, over the
 * tests' memory: each starts whatever the damaged bundle said, since it opened. */
static void start_statistics(void)
{
    const uint16_t d = (uint16_t)(reader.receiver.n_features + 1u);
    if (reader.learns && reader.kind == N3_LEARN_NATURAL) {
        CHECK(n3_natural_start(&reader, &natural, natural_memory, sizeof natural_memory) == N3_OK);
        CHECK(n3_natural_work_start(&natural_work, d, reader.receiver.n_classes, work_memory,
                                    sizeof work_memory) == N3_OK);
    }
    if (reader.learns && reader.kind == N3_LEARN_ACTS) {
        CHECK(n3_rows_start(&reader, &rows, rows_memory, sizeof rows_memory) == N3_OK);
        CHECK(n3_natural_work_start(&natural_work, d, reader.receiver.n_classes, work_memory,
                                    sizeof work_memory) == N3_OK);
    }
}

/* A reader's corrections too (arithmetic.md, 16e): a press after each tick. */
static void test_damaged_reader_bundles_are_refused_or_run_safely(const uint8_t *original, size_t original_len)
{
    int k, t, opened = 0, refused = 0;
    for (k = 0; k < BUNDLE_MUTATIONS; k++) {
        size_t len = original_len;
        int status;
        memcpy(mutated, original, original_len);
        mutate(mutated, len);
        if (next() % 4 == 0) {
            len = next() % original_len;
        }
        status = n3_reader_open(&reader, mutated, len);
        CHECK(status == N3_OK || is_error(status));
        if (status != N3_OK) {
            refused++;
            continue;
        }
        opened++;
        if (n3_reader_start(&reader, &reader_state, reader_memory, sizeof reader_memory) != N3_OK) {
            continue;
        }
        start_statistics();
        (void)n3_acting_start(&reader, &acting, acting_memory, sizeof acting_memory, NULL);
        for (t = 0; t < 3; t++) {
            const uint8_t *messages[SLOTS];
            size_t lengths[SLOTS], s;
            for (s = 0; s < SLOTS; s++) {
                messages[s] = heard[(k + t) % TICKS][s] + 1;
                lengths[s] = heard[(k + t) % TICKS][s][0];
            }
            CHECK(reader_step(messages, lengths, SLOTS) == N3_OK);
            if (reader.learns && reader.kind == N3_LEARN_ACTS) {
                act_after(t, k);
                continue;
            }
            status = reader.kind == N3_LEARN_NATURAL
                         ? n3_natural_wrong(&reader, &reader_state, &natural, &natural_work)
                         : n3_reader_wrong(&reader, &reader_state);
            CHECK(status == 0 || status == 1 || is_error(status));
        }
    }
    CHECK(refused > 0 && opened > 0);
}

/* A message shaped like a heartbeat (kind 2, a count, about the right length), so that fuzzing reaches its entries. */
static size_t heartbeat_shaped(uint8_t *message)
{
    const uint8_t n = (uint8_t)(next() % (N3_HEARTBEAT_ENTRIES + 2));
    size_t len = N3_HEARTBEAT_BYTES((size_t)n), j;
    if (next() % 4 == 0) {
        len += next() % 3;
        len -= next() % 3;
    }
    for (j = 0; j < len && j < MAX_MESSAGE; j++) {
        message[j] = (uint8_t)next();
    }
    message[5] = N3_KIND_HEARTBEAT;
    message[N3_HEADER_BYTES] = n;
    for (j = 0; j < n; j++) { /* sender types a reader reads cards of; ids among those it listens to */
        message[N3_HEADER_BYTES + 1 + j * N3_ENTRY_BYTES] = (uint8_t)(1 + next() % 24);
        message[N3_HEADER_BYTES + 2 + j * N3_ENTRY_BYTES] = (uint8_t)(1 + next() % 5);
    }
    return len < MAX_MESSAGE ? len : MAX_MESSAGE;
}

static void test_any_message_is_heard_safely(void)
{
    static uint8_t message[MAX_MESSAGE];
    const uint8_t *messages[1] = {message};
    size_t lengths[1];
    uint8_t codes[256];
    n3_header_t header;
    uint16_t version, first;
    uint8_t fragment_count;
    const uint8_t *mean, *spread;
    size_t count;
    int k, status;

    CHECK(n3_node_open(&node, bundle, bundle_len, &n3_standard_plugins) == N3_OK);
    CHECK(n3_node_start(&node, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_reader_open(&reader, resolver_set_bundle, resolver_set_len) == N3_OK);
    CHECK(n3_reader_start(&reader, &reader_state, reader_memory, sizeof reader_memory) == N3_OK);
    for (k = 0; k < MESSAGE_MUTATIONS; k++) {
        const uint8_t *slot = heard[next() % TICKS][next() % SLOTS];
        size_t len = slot[0] ? slot[0] : 1 + next() % SLOT;
        uint8_t entries = 0;
        if (next() % 8 == 0) {
            len = heartbeat_shaped(message);
        } else if (next() % 8 == 0) { /* entirely random bytes, of any length up to a radio frame and beyond */
            size_t j;
            len = next() % MAX_MESSAGE;
            for (j = 0; j < len; j++) {
                message[j] = (uint8_t)next();
            }
        } else {
            memcpy(message, slot + 1, SLOT - 1);
            mutate(message, len);
            if (next() % 4 == 0) {
                len = next() % (len + 1);
            }
        }
        lengths[0] = len;
        status = n3_message_check(message, len, &header);
        CHECK(heard_or_refused(status));
        status = n3_message_codes(message, len, codes, sizeof codes, &count);
        CHECK(status == N3_OK || is_error(status));
        status = n3_calibration_read(message, len, &header, &version, &first, &fragment_count, &mean, &spread);
        CHECK(status == N3_OK || is_error(status));
        status = n3_heartbeat_check(message, len, &header, &entries);
        CHECK(heard_or_refused(status));
        CHECK(status != N3_OK || (entries >= 1 && entries <= N3_HEARTBEAT_ENTRIES && len == N3_HEARTBEAT_BYTES((size_t)entries)));
        status = step(inputs[k % TICKS], messages, lengths, 1);
        CHECK(status == N3_OK);
        CHECK(reader_step(messages, lengths, 1) == N3_OK);
    }
}

static int32_t read_constant(void *context)
{
    (void)context;
    return (int32_t)(next() % 5000) - 400; /* readings beyond the range too: the sampler clamps them */
}

/* Any radio message a firmware could hand over: random bytes, or a frame the device sent itself, damaged in one byte
 * (its sender's id among them, so one can name a sender of another device). */
static void give_any_message(void)
{
    uint8_t message[N3_RADIO_FRAME_BYTES + 8];
    size_t len = next() % sizeof message, k;
    for (k = 0; k < len; k++) {
        message[k] = (uint8_t)next();
    }
    if (len > 5 && next() % 2) {
        message[5] = next() % 2 ? N3_KIND_PORTS : N3_KIND_HEARTBEAT;
    }
    if (device_report.n_frames != 0 && next() % 2) {
        k = next() % device_report.n_frames;
        len = device_report.frame_len[k];
        memcpy(message, device_report.frames[k], len);
        message[next() % len] = (uint8_t)next();
    }
    (void)n3_device_hear(device, message, len);
}

/* Any feedback a firmware could give between two ticks: presses, targets and sides on any source, taught and reference
 * days on any output, at every input or at one, each refused or taken (arithmetic.md, 16h and 16l). */
static void give_any_feedback(const fuzzed_device_t *d)
{
    const int source = (int)(next() % 4u);
    (void)n3_device_press(device, source);
    (void)n3_device_target(device, source, (int32_t)(next() % 2400u) - 1200);
    (void)n3_device_side(device, source, next() & 1 ? 1 : -1);
    if (next() % 4 == 0) {
        (void)n3_device_taught(device, d->outputs[next() & 1]);
    }
    if (next() % 8 == 0) {
        (void)n3_device_reference(device, d->outputs[next() & 1]);
    }
    if (next() % 8 == 0) {
        (void)n3_device_reference_input(device, d->outputs[next() & 1], d->inputs[next() & 1]);
    }
    give_any_message();
}

#define FILL 0x5A
#define MARGIN 64 /* bytes beyond what a device needs that must stay as they were */

/* Whether the block's first `bytes` bytes are still the fill. */
static int block_filled(size_t bytes)
{
    const uint8_t *at = (const uint8_t *)block;
    size_t k;
    for (k = 0; k < bytes; k++) {
        if (at[k] != FILL) {
            return 0;
        }
    }
    return 1;
}

/* A record that says where a call stopped when it refused, within what it was given, and nothing when it did not
 * (16h, 16i). */
static int explains(const n3_refusal_t *refusal, int status, size_t len)
{
    return (refusal->at == N3_AT_NONE) == (status == N3_OK) &&
           (refusal->part == N3_NO_PART || refusal->at == N3_AT_PART || refusal->at == N3_AT_READER) &&
           refusal->offset <= len;
}

/* A damaged device bundle opened, and the layout's contract checked on the way: n3_device_needs and n3_device_open agree,
 * their records too, a block one byte short is refused with nothing written, one exactly as long opens and writes
 * nothing beyond it. Returns the status of the last open, with the device in `device` when it opened. */
static int open_damaged(const uint8_t *data, size_t len)
{
    n3_refusal_t needs = {N3_REFUSAL_SIZES}, opens = {N3_REFUSAL_SIZES};
    size_t need = 0, span;
    const int wanted = n3_device_needs(data, len, &n3_standard_plugins, &need, &needs);
    int status;
    memset(&device_report, 0, sizeof device_report); /* its frames are another device's */
    CHECK(wanted == N3_OK || is_error(wanted));
    CHECK(explains(&needs, wanted, len));
    if (wanted != N3_OK) {
        memset(block, FILL, MARGIN);
        status = n3_device_open(block, sizeof block, data, len, &n3_standard_plugins, &device, &opens);
        CHECK(status == wanted && block_filled(MARGIN)); /* the same refusal, and nothing written */
        CHECK(memcmp(&needs, &opens, sizeof needs) == 0);
        return status;
    }
    if (need > sizeof block) {
        CHECK(n3_device_open(block, sizeof block, data, len, &n3_standard_plugins, &device, NULL) == N3_ERR_BUFFER);
        return N3_ERR_BUFFER;
    }
    span = need + MARGIN < sizeof block ? need + MARGIN : sizeof block;
    memset(block, FILL, span);
    CHECK(n3_device_open(block, need - 1, data, len, &n3_standard_plugins, &device, NULL) == N3_ERR_BUFFER);
    CHECK(block_filled(span)); /* a block one byte short: refused, nothing written */
    status = n3_device_open(block, need, data, len, &n3_standard_plugins, &device, NULL);
    CHECK(status == N3_OK);
    if (span > need) {
        size_t k;
        for (k = need; k < span; k++) {
            CHECK(((const uint8_t *)block)[k] == FILL); /* nothing beyond what needs said */
            if (((const uint8_t *)block)[k] != FILL) {
                break;
            }
        }
    }
    return status;
}

/* Damage anywhere in a device bundle, half the time in its DEVICE section (the first section, where the parser of
 * bundle.md 17 reads), the rest in its parts: refused, or opened (in a block of exactly the length it needs, and
 * refused one byte short) and ticked safely with any feedback. */
static void test_damaged_device_bundles_are_refused_or_run_safely(const fuzzed_device_t *d)
{
    const size_t device_section = 16u + n3_rd32_test(d->bundle + 12u);
    int k, t, opened = 0, refused = 0;
    for (k = 0; k < BUNDLE_MUTATIONS; k++) {
        size_t len = d->len;
        int status;
        memcpy(mutated, d->bundle, d->len);
        if (next() & 1) {
            mutate(mutated, device_section);
        } else {
            mutate(mutated, len);
        }
        if (next() % 8 == 0) {
            len = next() % d->len;
        }
        status = open_damaged(mutated, len);
        CHECK(status == N3_OK || is_error(status));
        if (status != N3_OK) {
            refused++;
            continue;
        }
        opened++;
        (void)n3_device_input(device, d->inputs[0], read_constant, NULL);
        (void)n3_device_input(device, d->inputs[1], read_constant, NULL);
        for (t = 0; t < 3; t++) {
            give_any_feedback(d);
            status = n3_device_tick(device, &device_report, sizeof device_report);
            CHECK(status == N3_OK || is_error(status));
        }
    }
    CHECK(refused > 0 && opened > 0);
}

/* The device opened and wired, taught for a few ticks: presses, targets on its first source, taught at the end. */
static void open_taught(const fuzzed_device_t *d)
{
    int t;
    memset(&device_report, 0, sizeof device_report);
    CHECK(n3_device_open(block, sizeof block, d->bundle, d->len, &n3_standard_plugins, &device, NULL) == N3_OK);
    CHECK(n3_device_input(device, d->inputs[0], read_constant, NULL) == N3_OK);
    CHECK(n3_device_input(device, d->inputs[1], read_constant, NULL) == N3_OK);
    for (t = 0; t < 8; t++) {
        (void)n3_device_press(device, t & 1);
        (void)n3_device_press(device, 2);
        (void)n3_device_target(device, 0, (int32_t)(next() % 1600u) - 800);
        if (t == 6) {
            (void)n3_device_taught(device, d->outputs[0]);
        }
        CHECK(n3_device_tick(device, &device_report, sizeof device_report) == N3_OK);
    }
    CHECK(d != &acting_device || device->acting[0].phase == 1); /* its saved block and rows are an acting reader's */
}

/* Damaged snapshots of both scopes (arithmetic.md, 16i and 16k), as a flash or a link could give them back, half of
 * them resealed so that a good digest hides the damage, and a local one's days alone damaged a third of the time:
 * refused with the device unchanged and its record saying where, or taken whole and ticked safely. */
static void test_damaged_snapshots_are_refused_or_taken_safely(const fuzzed_device_t *d)
{
    static uint8_t snapshot[2][SNAPSHOT_MAX], damaged[SNAPSHOT_MAX];
    uint8_t *before;
    size_t len[2] = {0, 0}, days, need = 0;
    uint8_t scope;
    int k, t, taken[2] = {0, 0}, refused[2] = {0, 0};
    n3_refusal_t refusal = {N3_REFUSAL_SIZES};

    TEST_TAKE(before, TEST_DEVICE_BYTES);
    open_taught(d);
    CHECK(n3_device_needs(d->bundle, d->len, &n3_standard_plugins, &need, NULL) == N3_OK && need <= sizeof block);
    for (scope = N3_SNAPSHOT_COPY; scope <= N3_SNAPSHOT_LOCAL; scope++) {
        CHECK(n3_device_snapshot(device, scope, snapshot[scope], sizeof snapshot[scope], &len[scope]) == N3_OK);
    }
    days = len[N3_SNAPSHOT_LOCAL] - len[N3_SNAPSHOT_COPY]; /* local = copy + days */
    for (k = 0; k < BUNDLE_MUTATIONS; k++) {
        const uint8_t of = (uint8_t)(k & 1);
        const size_t sealed = len[of] - N3_DIGEST_BYTES;
        size_t cut = len[of];
        int status;
        memcpy(damaged, snapshot[of], len[of]);
        if (of == N3_SNAPSHOT_LOCAL && k % 3 == 1) {
            mutate(damaged + sealed - days, days);
        } else {
            mutate(damaged, sealed);
        }
        if (k & 2) {
            n3_sha256(damaged, sealed, damaged + sealed);
        }
        if (next() % 16 == 0) {
            cut = next() % len[of];
        }
        memcpy(before, block, need);
        status = n3_device_load(device, damaged, cut, &refusal);
        CHECK(explains(&refusal, status, cut));
        CHECK(status == N3_OK || status == N3_ERR_BUNDLE || status == N3_ERR_UNSUPPORTED); /* a resealed version */
        if (status != N3_OK) {
            CHECK(memcmp(before, block, need) == 0); /* a refusal changed nothing */
            refused[of]++;
            continue;
        }
        taken[of]++;
        for (t = 0; t < 3; t++) {
            give_any_feedback(d);
            status = n3_device_tick(device, &device_report, sizeof device_report);
            CHECK(status == N3_OK || is_error(status));
        }
    }
    CHECK(refused[0] > 0 && taken[0] > 0 && refused[1] > 0 && taken[1] > 0);
}

/* A bound within [-bound, bound], or [0, bound] for a square's sum. */
static int64_t within(int64_t bound, int square)
{
    const int64_t span = square ? bound + 1 : 2 * bound + 1;
    const int64_t draw = (int64_t)((((uint64_t)next() << 32) | next()) % (uint64_t)span);
    return square ? draw : draw - bound;
}

/* Statistics within the bounds 16i checks, yet the sums of no rows (arithmetic.md, 16f and 16i): written into one
 * device, taken back by another through a snapshot, then refitted at presses, safely (the sanitiser build checks every
 * product). */
static void test_statistics_within_their_bounds_refit_safely(void)
{
    static const char *const names[] = {"light-window", "light-lamp"};
    static uint8_t snapshot[SNAPSHOT_MAX];
    uint64_t *source_block;
    n3_device_t *source = NULL;
    size_t len = 0;
    int k, t, taken = 0;
    TEST_TAKE(source_block, TEST_DEVICE_BYTES / 8);
    CHECK(n3_device_open(source_block, TEST_DEVICE_BYTES, device_bundle, device_len, &n3_standard_plugins,
                         &source, NULL) == N3_OK);
    for (k = 0; k < BUNDLE_MUTATIONS / 10; k++) {
        uint8_t r;
        for (r = 0; r < source->n_readers; r++) {
            n3_natural_t *s;
            uint8_t c;
            uint16_t i, l;
            if (source->reader_hosts[r].kept == N3_DEVICE_NO_SLOT) {
                continue;
            }
            s = &source->natural[source->reader_hosts[r].kept];
            s->counted = (uint8_t)(next() & 1u);
            for (c = 0; c < s->n_classes; c++) {
                const uint32_t n = next() % 4u == 0 ? next() % 0x80000000u : next() % 4u;
                int64_t *sum = s->sum + (size_t)c * s->d, *gram = s->gram + (size_t)c * ((size_t)s->d * (s->d + 1u) / 2u);
                s->count[c] = n;
                for (i = 0; i < s->d; i++) {
                    sum[i] = within(512 * ((int64_t)n + 2), 0);
                    for (l = i; l < s->d; l++) {
                        gram[n3_pair(i, l, s->d)] = within(262144 * ((int64_t)n + 2), i == l);
                    }
                }
            }
        }
        CHECK(n3_device_snapshot(source, k & 1 ? N3_SNAPSHOT_LOCAL : N3_SNAPSHOT_COPY, snapshot, sizeof snapshot,
                                 &len) == N3_OK);
        CHECK(n3_device_open(block, sizeof block, device_bundle, device_len, &n3_standard_plugins, &device, NULL) == N3_OK);
        taken += n3_device_load(device, snapshot, len, NULL) == N3_OK;
        (void)n3_device_input(device, names[0], read_constant, NULL);
        (void)n3_device_input(device, names[1], read_constant, NULL);
        for (t = 0; t < 3; t++) {
            int status;
            (void)n3_device_press(device, t & 1);
            status = n3_device_tick(device, &device_report, sizeof device_report);
            CHECK(status == N3_OK || is_error(status));
        }
    }
    CHECK(taken > 0);
}

int main(int argc, char **argv)
{
    const char *root = argc > 1 ? argv[1] : "../spec/vectors";
    if (argc > 2 && strtoul(argv[2], NULL, 10) != 0) {
        rng = (uint32_t)strtoul(argv[2], NULL, 10);
    }
    bundle_len = load_bundle(root, SET, "node.n3b", bundle_words, sizeof bundle_words);
    resolver_set_len = load_bundle(root, "resolver_v1", "resolver.n3b", resolver_set_words, sizeof resolver_set_words);
    reader_len = load_bundle(root, "reader_v1", "resolver.n3b", reader_words, sizeof reader_words);
    natural_len = load_bundle(root, "natural_v1", "resolver.n3b", natural_words, sizeof natural_words);
    acting_len = load_bundle(root, "act_v1", "resolver.n3b", acting_words, sizeof acting_words);
    load_file(root, SET, "inputs.bin", inputs, sizeof inputs);
    TEST_TAKE(heard, TICKS);
    load_file(root, SET, "heard.bin", heard, TICKS * sizeof *heard);
    state_bundle_len = load_bundle(root, STATE_SET, "node.n3b", state_bundle_words, sizeof state_bundle_words);
    device_len = load_bundle(root, "device_v1", "device.n3b", device_words, sizeof device_words);
    demo_device.len = device_len;
    acting_device.len =
        load_bundle(root, "device_act_v1", "device.n3b", acting_device_words, sizeof acting_device_words);
    test_null_arguments_are_refused_not_followed();
    test_a_state_that_was_never_started_is_refused();
    test_a_state_that_does_not_fit_is_not_started();
    test_a_version_this_runtime_does_not_read_is_unsupported();
    test_damaged_bundles_are_refused_or_run_safely(bundle, bundle_len);
    test_damaged_bundles_are_refused_or_run_safely(state_bundle, state_bundle_len);
    test_forged_fronts_are_refused_or_run_safely(bundle, bundle_len);
    test_forged_fronts_are_refused_or_run_safely(state_bundle, state_bundle_len);
    test_damaged_reader_bundles_are_refused_or_run_safely(resolver_set_bundle, resolver_set_len);
    test_damaged_reader_bundles_are_refused_or_run_safely(reader_bundle, reader_len);
    test_damaged_reader_bundles_are_refused_or_run_safely(natural_bundle, natural_len);
    test_damaged_reader_bundles_are_refused_or_run_safely(acting_bundle, acting_len);
    test_any_message_is_heard_safely();
    test_damaged_device_bundles_are_refused_or_run_safely(&demo_device);
    test_damaged_device_bundles_are_refused_or_run_safely(&acting_device);
    test_damaged_snapshots_are_refused_or_taken_safely(&demo_device);
    test_damaged_snapshots_are_refused_or_taken_safely(&acting_device);
    test_statistics_within_their_bounds_refit_safely();
    return report("test_robust");
}
