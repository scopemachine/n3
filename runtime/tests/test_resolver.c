/* A reader's ticks on a device of its own against the reader vector sets (spec/vectors/README.md), a reader's
 * learning (arithmetic.md, 16e and 16f), and what a reader refuses.
 *
 *   test_resolver <vectors root> [reader set ...]     (with no set named, resolver_v1, reader_v1 and reader_examples_v1)
 */
#include "check.h"
#include "n3.h"
#include "n3_internal.h"

#define SET "resolver_v1" /* the tests after the replays use its bundle */
#define SLOT 140
#define REPORT 20
#define MAX_TICKS 600 /* a replayed set's largest sizes */
#define MAX_SLOTS 4
#define READOUT 288 /* the largest readout a replayed set has: features x classes, plus classes */
enum { OP_STEP, OP_MUTE, OP_RECALIBRATE, OP_UNMUTE, OP_WRONG, OP_NIGHT };

static const char *const standard_sets[] = {SET, "reader_v1", "reader_examples_v1"};
static n3_examples_t examples;
static n3_refit_work_t work;
/* The memory of the statistics of a reader of examples and of the refit's work area, at the largest a reader has. */
static uint64_t examples_memory[10240], work_memory[4096];
static int32_t *expected_readout; /* MAX_TICKS * READOUT, taken by main */
static uint32_t bundle_words[4096], replay_words[4096];
#define HEARD_BYTES (MAX_TICKS * MAX_SLOTS * SLOT)
static uint8_t *heard; /* HEARD_BYTES, taken by main */
static uint8_t ops[MAX_TICKS], expected_out[MAX_TICKS * SLOT];
static uint8_t expected_report[MAX_TICKS * REPORT];
static char manifest[4096];
static const uint8_t *bundle = (const uint8_t *)bundle_words;
static size_t bundle_len;
static n3_reader_t reader;
static n3_reader_state_t state;
/* A reader's state memory, at the largest a reader set has. */
static uint64_t state_memory[8192];
static int32_t snap_weights[8192], snap_bias[256];

static void pack_report(const n3_reader_report_t *r, uint8_t *packed)
{
    packed[0] = r->decision;
    packed[1] = r->role;
    packed[2] = r->used;
    packed[3] = r->sent;
    memcpy(packed + 4, r->card, N3_CARD_BYTES);
}

static void apply_op(uint8_t op, long muted)
{
    if (op == OP_MUTE) {
        CHECK(n3_reader_mute(&reader, &state, (uint8_t)muted) == N3_OK);
    } else if (op == OP_UNMUTE) {
        CHECK(n3_reader_unmute(&reader, &state, (uint8_t)muted) == N3_OK);
    } else if (op == OP_WRONG && reader.kind == N3_LEARN_EXAMPLES) {
        CHECK(n3_examples_wrong(&reader, &state, &examples, &work, 0) >= 0);
    } else if (op == OP_WRONG) {
        CHECK(n3_reader_wrong(&reader, &state, 0) >= 0);
    } else if (op == OP_NIGHT) {
        CHECK(n3_examples_night(&reader, &state, &examples, &work) >= 0);
    }
}

/* The statistics and the work area of the reader of examples just opened, empty over the test's memory. */
static void start_examples(const n3_reader_t *r)
{
    CHECK(n3_examples_start(r, &examples, examples_memory, sizeof examples_memory) == N3_OK);
    CHECK(n3_refit_work_start(&work, (uint16_t)(r->receiver.n_features + 1u), r->receiver.n_classes, work_memory,
                              sizeof work_memory) == N3_OK);
}

/* The readout of a reader of examples after the tick against the set's: its weights (features x classes), then its biases. */
static void check_readout(size_t t)
{
    const size_t weights = (size_t)reader.receiver.n_features * reader.receiver.n_classes;
    const int32_t *expected = expected_readout + t * (weights + reader.receiver.n_classes);
    CHECK(memcmp(state.weights, expected, weights * sizeof(int32_t)) == 0);
    CHECK(memcmp(state.bias, expected + weights, reader.receiver.n_classes * sizeof(int32_t)) == 0);
}

static void test_the_reader_reproduces_a_golden_stream(const char *root, const char *set)
{
    const uint8_t sender_type = N3_SENDER_READER;
    const uint8_t *replay = (const uint8_t *)replay_words, *messages[MAX_SLOTS];
    uint8_t out[SLOT], packed[REPORT];
    size_t replay_len, lengths[MAX_SLOTS], written = 0, n, ticks, slots, t, s;
    long muted, device;
    n3_reader_report_t report;
    n3_rhythm_t rhythm;
    uint8_t rhythm_memory[N3_RHYTHM_BYTES(1)];

    load_manifest(root, set, manifest, sizeof manifest);
    muted = manifest_number(manifest, "mute");
    device = manifest_number(manifest, "device");
    CHECK(muted >= 0 && muted <= 255 && device >= 0 && device <= 255);
    replay_len = load_bundle(root, set, "resolver.n3b", replay_words, sizeof replay_words);
    CHECK(n3_reader_open(&reader, replay, replay_len) == N3_OK);
    ticks = load_bundle(root, set, "ops.bin", ops, sizeof ops);
    slots = load_bundle(root, set, "heard.bin", heard, HEARD_BYTES) / (ticks * SLOT);
    CHECK(slots <= MAX_SLOTS);
    CHECK(load_bundle(root, set, "out.bin", expected_out, sizeof expected_out) == ticks * SLOT);
    CHECK(load_bundle(root, set, "report.bin", expected_report, sizeof expected_report) == ticks * REPORT);
    if (reader.kind == N3_LEARN_EXAMPLES) {
        CHECK(load_bundle(root, set, "readout.bin", expected_readout, MAX_TICKS * READOUT * sizeof *expected_readout) ==
              ticks * ((size_t)reader.receiver.n_features + 1) * reader.receiver.n_classes * sizeof(int32_t));
    }
    CHECK(n3_reader_start(&reader, &state, state_memory, sizeof state_memory) == N3_OK);
    if (reader.kind == N3_LEARN_EXAMPLES) {
        start_examples(&reader);
    }
    CHECK(n3_rhythm_start(&rhythm, (uint8_t)device, reader.heartbeat_ticks, reader.period_tenths,
                          &reader.sender_id, &sender_type, 1, 0, rhythm_memory,
                          sizeof rhythm_memory) == N3_OK);
    CHECK(n3_reader_step(&reader, &state, NEXT(&state), messages, lengths, 0, out, 20, &written, &report) == N3_ERR_BUFFER);
    CHECK(state.counters.ticks == 0); /* a refused tick leaves the reader as it was */
    for (t = 0; t < ticks; t++) {
        apply_op(ops[t], muted);
        for (n = 0, s = 0; s < slots; s++) {
            const uint8_t *slot = heard + (t * slots + s) * SLOT;
            if (slot[0] != 0) {
                messages[n] = slot + 1;
                lengths[n++] = slot[0];
            }
        }
        (void)n3_rhythm_tick(&rhythm, &(n3_now_t){0});
        CHECK(n3_reader_step(&reader, &state, NEXT(&state), messages, lengths, n, out, sizeof out, &written, &report) == N3_OK);
        if (written != 0) {
            CHECK(n3_rhythm_transmitted(&rhythm, reader.sender_id) == N3_OK);
        }
        if (n3_rhythm_end_tick(&rhythm) == 1) {
            CHECK(written == 0);
            CHECK(n3_rhythm_heartbeat(&rhythm, report.card, 0, out, sizeof out, &written) == N3_OK);
        }
        pack_report(&report, packed);
        CHECK(memcmp(packed, expected_report + t * REPORT, REPORT) == 0);
        CHECK(written == expected_out[t * SLOT] && memcmp(out, expected_out + t * SLOT + 1, written) == 0);
        if (reader.kind == N3_LEARN_EXAMPLES) {
            check_readout(t);
        }
    }
    CHECK(n3_reader_mute(&reader, &state, 77) == N3_ERR_MISSING);
}

static void test_a_reader_refuses_misuse(const char *root)
{
    static uint32_t words[2048];
    const uint8_t *none[1] = {NULL};
    size_t lengths[1] = {10}, written = 0;
    uint8_t out[64], card[N3_CARD_BYTES];
    n3_reader_state_t blank;
    n3_reader_report_t report;
    n3_reader_t other;
    size_t len;

    CHECK(n3_reader_open(NULL, bundle, bundle_len) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_open(&other, NULL, bundle_len) == N3_ERR_ARGUMENT);
    len = load_bundle(root, "slice_v1", "receiver.n3b", words, sizeof words); /* a receiver without RESOLVER */
    CHECK(n3_reader_open(&other, (const uint8_t *)words, len) == N3_ERR_MISSING);
    CHECK(n3_reader_open(&other, bundle, bundle_len) == N3_OK);
    memset(&blank, 0, sizeof blank);
    CHECK(n3_reader_step(&other, &blank, NEXT(&blank), NULL, NULL, 0, out, sizeof out, &written, &report) == N3_ERR_STATE);
    /* a reader's state is refused when its memory is short, misaligned or missing */
    CHECK(n3_reader_start(NULL, &blank, state_memory, sizeof state_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_start(&other, NULL, state_memory, sizeof state_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_start(&other, &blank, NULL, sizeof state_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_start(&other, &blank, (uint8_t *)state_memory + 4, sizeof state_memory - 8) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_start(&other, &blank, state_memory, 1) == N3_ERR_BUFFER);
    CHECK(n3_reader_mute(&other, &blank, 2) == N3_ERR_STATE);
    CHECK(n3_reader_start(&other, &blank, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_reader_step(&other, &blank, NEXT(&blank), NULL, NULL, 1, out, sizeof out, &written, &report) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_step(&other, &blank, NEXT(&blank), NULL, NULL, 0, NULL, sizeof out, &written, &report) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_step(&other, &blank, NEXT(&blank), NULL, NULL, 0, out, sizeof out, NULL, &report) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_step(&other, &blank, NEXT(&blank), NULL, NULL, 0, out, sizeof out, &written, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_step(NULL, &blank, NEXT(&blank), NULL, NULL, 0, out, sizeof out, &written, &report) == N3_ERR_ARGUMENT);
    CHECK(blank.counters.ticks == 0);
    CHECK(n3_reader_step(&other, &blank, NEXT(&blank), none, lengths, 1, out, sizeof out, &written, &report) == N3_OK);
    CHECK(report.decision == N3_NO_DECISION && report.used == 0 && written == 0); /* nobody heard: nothing to say */
    CHECK(n3_reader_unmute(NULL, &blank, 2) == N3_ERR_ARGUMENT);
    n3_reader_card(&other, NULL, card);
    n3_reader_card(NULL, &blank, card);
}

static void test_a_reader_learns_only_from_its_mistakes(const char *root)
{
    static uint8_t first[MAX_SLOTS * SLOT];
    const uint8_t *reader_bytes = (const uint8_t *)replay_words, *messages[MAX_SLOTS];
    size_t len, lengths[MAX_SLOTS], written, n = 0, s;
    uint8_t out[SLOT];
    n3_reader_report_t report;
    n3_reader_state_t blank;

    CHECK(n3_reader_open(&reader, bundle, bundle_len) == N3_OK); /* resolver_v1 does not learn */
    CHECK(n3_reader_start(&reader, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_reader_wrong(&reader, &state, 0) == N3_ERR_MISSING);
    CHECK(n3_reader_correct(&reader, &state, 1, 0) == N3_ERR_MISSING);

    len = load_bundle(root, "reader_v1", "resolver.n3b", replay_words, sizeof replay_words);
    CHECK(n3_reader_open(&reader, reader_bytes, len) == N3_OK);
    CHECK(reader.learns && reader.rebase_shift == 8 && reader.step == 0);
    memset(&blank, 0, sizeof blank);
    CHECK(n3_reader_wrong(&reader, &blank, 0) == N3_ERR_STATE);
    CHECK(n3_reader_wrong(NULL, &blank, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_start(&reader, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_reader_wrong(&reader, &state, 0) == 0); /* no decision yet: nothing to correct */

    CHECK(load_bundle(root, "reader_v1", "heard.bin", heard, HEARD_BYTES) % SLOT == 0);
    memcpy(first, heard, 2 * SLOT); /* the set's first tick: the view's message and no heartbeat yet */
    for (s = 0; s < 2; s++) {
        if (first[s * SLOT] != 0) {
            messages[n] = first + s * SLOT + 1;
            lengths[n++] = first[s * SLOT];
        }
    }
    CHECK(n3_reader_step(&reader, &state, NEXT(&state), messages, lengths, n, out, sizeof out, &written, &report) == N3_OK);
    CHECK(report.decision == 0); /* the empty readout reads its first class */
    memcpy(snap_weights, state.weights, (size_t)reader.receiver.n_features * reader.receiver.n_classes * sizeof(int32_t));
    memcpy(snap_bias, state.bias, (size_t)reader.receiver.n_classes * sizeof(int32_t));
    CHECK(n3_reader_correct(&reader, &state, 2, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_correct(&reader, &state, 0, 0) == 0);
    CHECK(memcmp(snap_weights, state.weights, (size_t)reader.receiver.n_features * reader.receiver.n_classes * sizeof(int32_t)) == 0 &&
          memcmp(snap_bias, state.bias, (size_t)reader.receiver.n_classes * sizeof(int32_t)) == 0);
    CHECK(state.lessons == 0);
    CHECK(n3_reader_wrong(&reader, &state, 0) == 1 && state.lessons == 1); /* a mistake is a lesson */
    CHECK(memcmp(snap_weights, state.weights, (size_t)reader.receiver.n_features * reader.receiver.n_classes * sizeof(int32_t)) != 0 ||
          memcmp(snap_bias, state.bias, (size_t)reader.receiver.n_classes * sizeof(int32_t)) != 0);
    CHECK(state.bias[1] > snap_bias[1] && state.bias[0] <= snap_bias[0]);
}

/* arithmetic.md, 16e (decision 64): a confirmation takes the confirm step; LEARNING ends with it, the moments and a
 * reserved byte. */
static void test_a_confirmation_takes_the_confirm_step(const char *root)
{
    static uint32_t words[1024];
    static uint8_t first[MAX_SLOTS * SLOT];
    uint8_t *data = (uint8_t *)words, *learning, out[SLOT];
    const uint8_t *messages[MAX_SLOTS];
    size_t len, lengths[MAX_SLOTS], written, n = 0, s;
    n3_reader_report_t report;

    len = load_bundle(root, "reader_v1", "resolver.n3b", words, sizeof words);
    learning = data + len - 8; /* LEARNING is the last section */
    CHECK(learning[4] == 0 && learning[5] == 0 && learning[6] == 0 && learning[7] == 0);
    learning[4] = 64;
    CHECK(n3_reader_open(&reader, data, len) == N3_OK && reader.confirm == 64);
    CHECK(n3_reader_start(&reader, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(load_bundle(root, "reader_v1", "heard.bin", heard, HEARD_BYTES) % SLOT == 0);
    memcpy(first, heard, 2 * SLOT);
    for (s = 0; s < 2; s++) {
        if (first[s * SLOT] != 0) {
            messages[n] = first + s * SLOT + 1;
            lengths[n++] = first[s * SLOT];
        }
    }
    CHECK(n3_reader_step(&reader, &state, NEXT(&state), messages, lengths, n, out, sizeof out, &written, &report) == N3_OK);
    CHECK(report.decision == 0);
    memcpy(snap_bias, state.bias, (size_t)reader.receiver.n_classes * sizeof(int32_t));
    CHECK(n3_reader_correct(&reader, &state, 0, 0) == 1);
    CHECK(state.bias[0] > snap_bias[0] && state.bias[1] == snap_bias[1]); /* toward class 0's target, 1 at its 0 */
    CHECK(state.decision == 0 && state.lessons == 0);

    learning[2] = 1;
    CHECK(n3_reader_open(&reader, data, len) == N3_ERR_BUNDLE); /* a reader of steps sizes its own steps */
    learning[2] = 0;
    learning[4] = 1;
    learning[5] = 1; /* 257 */
    CHECK(n3_reader_open(&reader, data, len) == N3_ERR_BUNDLE);
    learning[4] = 0;
    learning[5] = 1; /* 256: a full step */
    CHECK(n3_reader_open(&reader, data, len) == N3_OK && reader.confirm == 256);
    learning[5] = 0;
    learning[6] = 255;
    CHECK(n3_reader_open(&reader, data, len) == N3_OK && reader.moments == 255);
    learning[7] = 1; /* reserved */
    CHECK(n3_reader_open(&reader, data, len) == N3_ERR_BUNDLE);
}

static void test_a_reader_of_examples_keeps_its_statistics_and_refuses_misuse(const char *root)
{
    static uint32_t words[1024];
    static n3_examples_t blank_examples;
    uint8_t *data = (uint8_t *)words, *learning;
    size_t len;
    n3_reader_t steps;

    len = load_bundle(root, "reader_v1", "resolver.n3b", words, sizeof words);
    CHECK(n3_reader_open(&steps, data, len) == N3_OK && steps.kind == N3_LEARN_STEPS);
    CHECK(n3_reader_start(&steps, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_examples_start(&steps, &examples, examples_memory, sizeof examples_memory) == N3_ERR_MISSING);
    CHECK(n3_examples_bytes(&steps) == 0 && n3_examples_bytes(NULL) == 0);
    CHECK(n3_examples_correct(&steps, &state, &examples, &work, 1, 0) == N3_ERR_MISSING); /* it steps, keeps nothing */
    CHECK(n3_examples_night(&steps, &state, &examples, &work) == N3_ERR_MISSING);

    len = load_bundle(root, "reader_examples_v1", "resolver.n3b", words, sizeof words);
    CHECK(n3_reader_open(&reader, data, len) == N3_OK);
    CHECK(reader.learns && reader.kind == N3_LEARN_EXAMPLES && reader.step == 0 && reader.rebase_shift == 8);
    CHECK(n3_reader_start(&reader, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_reader_wrong(&reader, &state, 0) == N3_ERR_MISSING); /* examples need their statistics */
    CHECK(n3_reader_correct(&reader, &state, 1, 0) == N3_ERR_MISSING);
    memset(&blank_examples, 0, sizeof blank_examples);
    CHECK(n3_examples_wrong(&reader, &state, &blank_examples, &work, 0) == N3_ERR_STATE);
    CHECK(n3_examples_night(&reader, &state, &blank_examples, &work) == N3_ERR_STATE);
    CHECK(n3_examples_wrong(&reader, &state, NULL, &work, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_examples_wrong(&reader, &state, &examples, NULL, 0) == N3_ERR_ARGUMENT);
    start_examples(&reader);
    CHECK(n3_examples_correct(&reader, &state, &examples, &work, 2, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_examples_wrong(&reader, &state, &examples, &work, 0) == 0); /* no decision yet */
    CHECK(n3_examples_night(&reader, &state, &examples, &work) == 0);   /* nothing kept: no refit */
    CHECK(examples.count[0] == 0 && examples.count[1] == 0);
    CHECK(n3_examples_start(NULL, &examples, examples_memory, sizeof examples_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_examples_start(&reader, NULL, examples_memory, sizeof examples_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_examples_start(&reader, &examples, NULL, sizeof examples_memory) == N3_ERR_ARGUMENT);

    /* memory too short or misaligned is refused with nothing written; a work area must serve the statistics' d */
    {
        n3_examples_t other;
        const size_t bytes = n3_examples_bytes(&reader), d = reader.receiver.n_features + 1u;
        CHECK(bytes == (reader.receiver.n_classes * (8u * (d + d * (d + 1u) / 2u) + 4u) + 7u) / 8u * 8u);
        memset(&other, 0x77, sizeof other);
        memset(examples_memory, 0x5A, sizeof examples_memory);
        CHECK(n3_examples_start(&reader, &other, examples_memory, bytes - 1) == N3_ERR_BUFFER);
        CHECK(n3_examples_start(&reader, &other, (uint8_t *)examples_memory + 4, bytes) == N3_ERR_ARGUMENT);
        CHECK(other.mark == 0x77777777u && ((uint8_t *)examples_memory)[0] == 0x5A);
        CHECK(n3_examples_start(&reader, &other, examples_memory, bytes) == N3_OK && other.n_classes == 2 && other.d == d);
        CHECK(((uint8_t *)examples_memory)[bytes] == 0x5A); /* none beyond them */
        CHECK(n3_refit_work_start(&work, 0, 2, work_memory, sizeof work_memory) == N3_ERR_ARGUMENT);
        CHECK(n3_refit_work_start(&work, (uint16_t)d, reader.receiver.n_classes, work_memory,
                                  n3_refit_work_bytes((uint16_t)d, reader.receiver.n_classes) - 1) ==
              N3_ERR_BUFFER);
        CHECK(n3_refit_work_start(&work, (uint16_t)(d - 1u), reader.receiver.n_classes, work_memory,
                                  sizeof work_memory) == N3_OK);
        CHECK(n3_examples_night(&reader, &state, &examples, &work) == N3_ERR_STATE); /* its d is one short */
        start_examples(&reader);
    }

    learning = data + len - 8; /* LEARNING is the last section: shift, kind, step, confirm, reserved */
    CHECK(learning[0] == 8 && learning[1] == N3_LEARN_EXAMPLES);
    learning[1] = 2;
    CHECK(n3_reader_open(&reader, data, len) == N3_ERR_BUNDLE); /* no such kind */
    learning[1] = N3_LEARN_EXAMPLES;
    learning[2] = 1;
    CHECK(n3_reader_open(&reader, data, len) == N3_ERR_BUNDLE); /* examples take no step */
    learning[2] = 0;
    learning[4] = 1;
    CHECK(n3_reader_open(&reader, data, len) == N3_ERR_BUNDLE); /* nor a confirm step (decision 64) */
    learning[4] = 0;
    learning[1] = N3_LEARN_ACTS;
    CHECK(n3_reader_open(&reader, data, len) == N3_ERR_BUNDLE); /* one that acts takes one, and an ACT section */
}

/* arithmetic.md, 16e and 16f (decisions 45 and 52): a reset scales the past to weigh one day of presses; for the
 * reader of steps the readout by rdiv by the day, for the reader of examples the statistics, then counted. */
static void test_a_reset_scales_the_past_to_one_day_of_presses(const char *root)
{
    static uint32_t words[1024];
    const uint8_t *reader_bytes = (const uint8_t *)replay_words, *messages[MAX_SLOTS];
    static uint8_t first[MAX_SLOTS * SLOT];
    size_t len, lengths[MAX_SLOTS], written, n = 0, s, k, sets;
    uint8_t out[SLOT];
    n3_reader_report_t report;
    int32_t after[288];

    len = load_bundle(root, "reader_v1", "resolver.n3b", replay_words, sizeof replay_words);
    CHECK(n3_reader_open(&reader, reader_bytes, len) == N3_OK);
    memset(&state, 0, sizeof state);
    CHECK(n3_reader_reset(&reader, &state, 2) == N3_ERR_STATE);
    CHECK(n3_reader_reset(NULL, &state, 2) == N3_ERR_ARGUMENT);
    CHECK(n3_reader_start(&reader, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_reader_reset(&reader, &state, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_examples_reset(&reader, &state, &examples, &work, 2) == N3_ERR_MISSING); /* it steps, keeps nothing */

    CHECK(load_bundle(root, "reader_v1", "heard.bin", heard, HEARD_BYTES) % SLOT == 0);
    memcpy(first, heard, 2 * SLOT);
    for (s = 0; s < 2; s++) {
        if (first[s * SLOT] != 0) {
            messages[n] = first + s * SLOT + 1;
            lengths[n++] = first[s * SLOT];
        }
    }
    CHECK(n3_reader_step(&reader, &state, NEXT(&state), messages, lengths, n, out, sizeof out, &written, &report) == N3_OK);
    CHECK(n3_reader_wrong(&reader, &state, 0) == 1); /* the readout has moved from even */
    memcpy(snap_weights, state.weights, (size_t)reader.receiver.n_features * reader.receiver.n_classes * sizeof(int32_t));
    memcpy(snap_bias, state.bias, (size_t)reader.receiver.n_classes * sizeof(int32_t));
    state.lessons = 5;
    CHECK(n3_reader_reset(&reader, &state, 2) == 1 && state.lessons == 3); /* rdiv(5, 2) */
    sets = (size_t)reader.receiver.n_features * reader.receiver.n_classes;
    CHECK(state.bias[0] == (snap_bias[0] >= 0 ? (snap_bias[0] + 1) / 2 : -((-snap_bias[0] + 1) / 2)));
    for (k = 0; k < sets; k++) {
        const int32_t w = snap_weights[k];
        after[k] = w >= 0 ? (w + 1) / 2 : -((-w + 1) / 2);
    }
    CHECK(memcmp(state.weights, after, sets * sizeof(int32_t)) == 0);
    CHECK(n3_reader_reset(&reader, &state, 1) == 1);
    CHECK(memcmp(state.weights, after, sets * sizeof(int32_t)) == 0); /* a day of one keeps it */

    len = load_bundle(root, "reader_examples_v1", "resolver.n3b", words, sizeof words);
    CHECK(n3_reader_open(&reader, (const uint8_t *)words, len) == N3_OK);
    CHECK(n3_reader_start(&reader, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_reader_reset(&reader, &state, 2) == N3_ERR_MISSING); /* examples need their statistics */
    start_examples(&reader);
    CHECK(n3_examples_reset(&reader, &state, &examples, &work, 0) == N3_ERR_ARGUMENT);
    CHECK(examples.counted == 0);
    CHECK(n3_examples_reset(&reader, &state, &examples, &work, 4) == 1);
    CHECK(examples.counted == 1); /* from now on every moment weighs one */
}

/* Hard statistics: features at their limits, some constant (their pivots are the ridge alone), some copies. The refit
 * is taken, and its factors stay in bounds: the bias pivot positive, the rest at least P / 2, |L| below 2^25 in Q20
 * (arithmetic.md, 16f). */
static void test_the_refit_factors_stay_within_their_bounds_on_hard_statistics(const char *root)
{
    static uint32_t words[1024];
    static int64_t u[129];
    const size_t len = load_bundle(root, "reader_examples_v1", "resolver.n3b", words, sizeof words);
    uint32_t seed = 5u, row;
    uint16_t d, i, l;
    size_t k;
    int64_t lowest = INT64_MAX, widest = 0;
    CHECK(n3_reader_open(&reader, (const uint8_t *)words, len) == N3_OK);
    CHECK(n3_reader_start(&reader, &state, state_memory, sizeof state_memory) == N3_OK);
    start_examples(&reader);
    d = examples.d;
    CHECK(d >= 4);
    for (row = 0; row < 400; row++) {
        uint8_t c;
        u[0] = 64; /* X_BIAS */
        for (i = 1; i < d; i++) {
            seed = seed * 1103515245u + 12345u;
            u[i] = i % 8 == 1 ? 511 : i % 8 == 3 ? u[i - 1] : ((seed >> 16) & 1 ? 511 : -511);
        }
        seed = seed * 1103515245u + 12345u;
        c = (uint8_t)((seed >> 16) & 1);
        examples.count[c]++;
        for (i = 0; i < d; i++) {
            examples.sum[(size_t)c * d + i] += u[i];
            for (l = i; l < d; l++) {
                examples.gram[(size_t)c * ((size_t)d * (d + 1u) / 2u) + (size_t)i * d - (size_t)i * (i - 1u) / 2u +
                             (l - i)] += u[i] * u[l];
            }
        }
    }
    CHECK(n3_examples_night(&reader, &state, &examples, &work) == 1);
    CHECK(work.pivot[0] > 0);
    for (i = 1; i < d; i++) {
        lowest = work.pivot[i] < lowest ? work.pivot[i] : lowest;
    }
    for (k = 0, i = 0; i < d; i++) { /* L in A's place, below the diagonal */
        for (l = i, k++; l + 1u < d; l++, k++) {
            const int64_t entry = work.a[k] < 0 ? -(int64_t)work.a[k] : work.a[k];
            widest = entry > widest ? entry : widest;
        }
    }
    CHECK(lowest >= 104858 / 2 && widest < 1LL << 25); /* P: 0.1 x 64^2 x 2^8 */
}

/* --- its own device's views, read from memory (arithmetic.md, 16h) --------------------------------------------------- */

static n3_reader_state_t twin_state; /* the twin that reads the view's codes from memory */
static uint64_t twin_memory[2048];
static uint8_t twin_codes[N3_MAX_PORT_UNITS + 1];

/* The codes in twin_codes as those of the one view the reader hears. */
static n3_view_codes_t heard_view(void)
{
    n3_view_codes_t own = {0, reader.receiver.n_features, twin_codes};
    n3_sender_t sender;
    CHECK(n3_receiver_sender(&reader.receiver, 0, &sender) == N3_OK && sender.units == own.units);
    own.sender_id = sender.id;
    return own;
}

static int twin_step(const n3_view_codes_t *own, size_t n_own, const uint8_t *const *messages, const size_t *lengths,
                     size_t n, n3_reader_report_t *report)
{
    uint8_t out[SLOT];
    size_t written;
    return n3_reader_step_own(&reader, &twin_state, NEXT(&twin_state), own, n_own, messages, lengths, n, out, sizeof out,
                              &written, report);
}

/* Reader_v1's stream heard by one reader, its view's codes read from memory by the other, which is given no message of
 * the view: they decide and learn alike on every tick. */
static void test_a_view_read_from_memory_is_as_its_message_of_the_tick(const char *root)
{
    const size_t readout = (size_t)reader.receiver.n_features * reader.receiver.n_classes * sizeof(int32_t);
    const size_t ticks = load_bundle(root, "reader_v1", "ops.bin", ops, sizeof ops);
    const size_t slots = load_bundle(root, "reader_v1", "heard.bin", heard, HEARD_BYTES) / (ticks * SLOT);
    n3_view_codes_t own = heard_view();
    size_t t, s, count = 0, wrong = 0;

    own.codes = NULL; /* until the first message: a view with no good tick yet */
    for (t = 0; t < ticks; t++) {
        const uint8_t *messages[MAX_SLOTS], *others[MAX_SLOTS];
        size_t lengths[MAX_SLOTS], other_lengths[MAX_SLOTS], n = 0, m = 0, written;
        uint8_t out[SLOT];
        n3_reader_report_t report, twin_report;
        if (ops[t] == OP_WRONG) {
            const int took = n3_reader_wrong(&reader, &state, 0);
            CHECK(took >= 0 && n3_reader_wrong(&reader, &twin_state, 0) == took);
            wrong += took == 1;
        }
        for (s = 0; s < slots; s++) {
            const uint8_t *slot = heard + (t * slots + s) * SLOT;
            if (slot[0] == 0) {
                continue;
            }
            messages[n] = slot + 1;
            lengths[n++] = slot[0];
            if (slot[1 + 5] == N3_KIND_PORTS) {
                CHECK(n3_message_codes(slot + 1, slot[0], twin_codes, sizeof twin_codes, &count) == N3_OK);
                CHECK(count == own.units);
                own.codes = twin_codes;
            } else {
                others[m] = slot + 1;
                other_lengths[m++] = slot[0];
            }
        }
        CHECK(n3_reader_step(&reader, &state, NEXT(&state), messages, lengths, n, out, sizeof out, &written, &report) == N3_OK);
        CHECK(twin_step(&own, 1, others, other_lengths, m, &twin_report) == N3_OK);
        CHECK(memcmp(&twin_report, &report, sizeof report) == 0);
        CHECK(memcmp(twin_state.weights, state.weights, readout) == 0 && memcmp(twin_state.input, state.input, own.units * 2u) == 0);
    }
    CHECK(wrong > 5); /* or the two learnt nothing */
}

/* Never expired, left out while muted and read again on the tick the mute is lifted, and never through a message. */
static void test_a_view_read_from_memory_is_neither_stale_nor_expired(void)
{
    const n3_view_codes_t own = heard_view();
    n3_view_codes_t other = own;
    n3_reader_report_t report;
    const uint32_t ticks = twin_state.counters.ticks;
    uint8_t message[SLOT] = {0};
    const uint8_t *messages[1] = {message};
    size_t length = N3_HEADER_BYTES + 2u + (own.units + 1u) / 2u;
    int32_t feature;
    int t;

    for (t = 0; t < 4 * reader.heartbeat_ticks; t++) {
        CHECK(twin_step(&own, 1, NULL, NULL, 0, &report) == N3_OK && report.used == 1);
    }
    CHECK(n3_reader_mute(&reader, &twin_state, own.sender_id) == N3_OK);
    CHECK(twin_step(&own, 1, NULL, NULL, 0, &report) == N3_OK && report.used == 0 && report.decision == N3_NO_DECISION);
    CHECK(n3_reader_unmute(&reader, &twin_state, own.sender_id) == N3_OK);
    CHECK(twin_step(&own, 1, NULL, NULL, 0, &report) == N3_OK && report.used == 1 && report.decision != N3_NO_DECISION);
    feature = twin_state.features[0];
    message[0] = own.sender_id;
    message[1] = N3_SENDER_VIEW;
    message[5] = N3_KIND_PORTS;
    message[N3_HEADER_BYTES] = 1;
    message[N3_HEADER_BYTES + 1] = (uint8_t)own.units;
    memset(message + N3_HEADER_BYTES + 2, twin_codes[0] < 8 ? 0xFF : 0, (own.units + 1u) / 2u);
    CHECK(twin_step(&own, 1, messages, &length, 1, &report) == N3_OK && report.used == 1);
    CHECK(twin_state.features[0] == feature);
    CHECK(twin_step(NULL, 0, messages, &length, 1, &report) == N3_OK && twin_state.features[0] != feature);

    CHECK(n3_reader_start(&reader, &twin_state, twin_memory, sizeof twin_memory) == N3_OK);
    other.codes = NULL; /* no good tick yet */
    CHECK(twin_step(&other, 1, NULL, NULL, 0, &report) == N3_OK && report.used == 0);
    other = own;
    other.units--; /* not what the reader's table says of it */
    CHECK(twin_step(&other, 1, NULL, NULL, 0, &report) == N3_OK && report.used == 0);
    other = own;
    other.sender_id++; /* a view of the device this reader does not hear */
    CHECK(twin_step(&other, 1, NULL, NULL, 0, &report) == N3_OK && report.used == 0);
    CHECK(twin_state.counters.ticks == 3 && ticks > 3);
    CHECK(twin_step(NULL, 1, NULL, NULL, 0, &report) == N3_ERR_ARGUMENT && twin_state.counters.ticks == 3);
}

static void test_a_reader_reads_its_own_devices_views_from_memory(const char *root)
{
    const size_t len = load_bundle(root, "reader_v1", "resolver.n3b", replay_words, sizeof replay_words);
    CHECK(n3_reader_open(&reader, (const uint8_t *)replay_words, len) == N3_OK && reader.receiver.n_senders == 1);
    CHECK(n3_reader_start(&reader, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_reader_start(&reader, &twin_state, twin_memory, sizeof twin_memory) == N3_OK);
    test_a_view_read_from_memory_is_as_its_message_of_the_tick(root);
    test_a_view_read_from_memory_is_neither_stale_nor_expired();
}

/* One sender's codes read from memory and the others' messages heard, in a memory with no frame for the first: as a reader
 * handed the messages of all, that sender's on every tick. Nothing is kept of a message of it, nor written past the end. */
static void check_a_reader_with_no_frame_for(uint8_t index, size_t ticks, size_t slots)
{
    const uint8_t fill = 0xA5;
    uint64_t *const memory = state_memory + 4096; /* the twin's; the state has the first half */
    const size_t half = sizeof state_memory / 2u, whole = n3_reader_state_bytes(&reader);
    uint8_t others_ids[32], last[SLOT];
    n3_view_codes_t own = {0, 0, NULL};
    n3_sender_t sender;
    const size_t silence = 2u * reader.heartbeat_ticks + 2u; /* after the stream: the others expire */
    size_t t, s, k, bytes, last_len = 0, count = 0, all = 0, used = 0;

    CHECK(n3_receiver_sender(&reader.receiver, index, &sender) == N3_OK);
    own.sender_id = sender.id;
    memset(others_ids, 0xFF, sizeof others_ids);
    others_ids[sender.id >> 3] ^= (uint8_t)(1u << (sender.id & 7u));
    bytes = n3_reader_bytes_hearing(&reader, others_ids);
    CHECK(whole <= half && bytes == whole - N3_RADIO_FRAME_BYTES);
    memset(memory, fill, half);
    CHECK(n3_reader_start_hearing(&reader, &twin_state, memory, bytes - 1u, others_ids) == N3_ERR_BUFFER);
    CHECK(*(const uint8_t *)memory == fill);
    CHECK(n3_reader_start_hearing(&reader, &twin_state, memory, bytes, others_ids) == N3_OK);
    CHECK(n3_reader_start(&reader, &state, state_memory, half) == N3_OK);

    for (t = 0; t < ticks + silence; t++) {
        const uint8_t *messages[MAX_SLOTS + 1], *given[MAX_SLOTS];
        size_t lengths[MAX_SLOTS + 1], given_lengths[MAX_SLOTS], n = 1, m = 0, written;
        uint8_t out[SLOT];
        n3_reader_report_t report, twin_report;
        for (s = 0; t < ticks && s < slots; s++) {
            const uint8_t *slot = heard + (t * slots + s) * SLOT;
            if (slot[0] == 0) {
                continue;
            }
            given[m] = messages[n] = slot + 1;
            given_lengths[m++] = lengths[n++] = slot[0];
            if (slot[1] == sender.id && n3_message_codes(slot + 1, slot[0], twin_codes, sizeof twin_codes, &count) == N3_OK &&
                count == sender.units) {
                memcpy(last, slot + 1, slot[0]);
                last_len = slot[0];
                own.units = sender.units;
                own.codes = twin_codes;
            }
        }
        messages[0] = last_len != 0 ? last : NULL; /* first, so that it is the one of its sender that counts */
        lengths[0] = last_len;
        CHECK(n3_reader_step(&reader, &state, NEXT(&state), messages, lengths, n, out, sizeof out, &written, &report) == N3_OK);
        CHECK(twin_step(&own, 1, given, given_lengths, m, &twin_report) == N3_OK);
        CHECK(memcmp(&twin_report, &report, sizeof report) == 0);
        CHECK(memcmp(twin_state.features, state.features, reader.receiver.n_features * sizeof(int32_t)) == 0);
        used = report.used;
        all += used == reader.receiver.n_senders;
    }
    CHECK(all > 0 && used == 1); /* all were read together, and at the end the view alone */
    for (k = bytes; k < half && ((const uint8_t *)memory)[k] == fill; k++) {
    }
    CHECK(k == half);
}

static void test_a_reader_keeps_a_frame_only_for_the_senders_it_hears(const char *root)
{
    const uint8_t nobody[32] = {0};
    const size_t ticks = load_bundle(root, SET, "ops.bin", ops, sizeof ops);
    const size_t slots = load_bundle(root, SET, "heard.bin", heard, HEARD_BYTES) / (ticks * SLOT);
    uint8_t s;

    CHECK(n3_reader_open(&reader, bundle, bundle_len) == N3_OK && reader.receiver.n_senders == 3);
    CHECK(n3_reader_bytes_hearing(&reader, NULL) == n3_reader_state_bytes(&reader));
    CHECK(n3_reader_bytes_hearing(&reader, nobody) == n3_reader_state_bytes(&reader) - 3u * N3_RADIO_FRAME_BYTES);
    CHECK(n3_reader_bytes_hearing(NULL, nobody) == 0);
    for (s = 0; s < reader.receiver.n_senders; s++) {
        check_a_reader_with_no_frame_for(s, ticks, slots);
    }
}

int main(int argc, char **argv)
{
    int k;
    if (argc < 2) {
        fprintf(stderr, "usage: %s <vectors root> [reader set ...]\n", argv[0]);
        return 2;
    }
    TEST_TAKE(heard, HEARD_BYTES);
    TEST_TAKE(expected_readout, MAX_TICKS * READOUT);
    bundle_len = load_bundle(argv[1], SET, "resolver.n3b", bundle_words, sizeof bundle_words);
    for (k = 0; argc == 2 && k < (int)(sizeof standard_sets / sizeof standard_sets[0]); k++) {
        test_the_reader_reproduces_a_golden_stream(argv[1], standard_sets[k]);
    }
    for (k = 2; k < argc; k++) {
        test_the_reader_reproduces_a_golden_stream(argv[1], argv[k]);
    }
    test_a_reader_refuses_misuse(argv[1]);
    test_a_reset_scales_the_past_to_one_day_of_presses(argv[1]);
    test_a_reader_learns_only_from_its_mistakes(argv[1]);
    test_a_confirmation_takes_the_confirm_step(argv[1]);
    test_a_reader_of_examples_keeps_its_statistics_and_refuses_misuse(argv[1]);
    test_a_reader_reads_its_own_devices_views_from_memory(argv[1]);
    test_a_reader_keeps_a_frame_only_for_the_senders_it_hears(argv[1]);
    test_the_refit_factors_stay_within_their_bounds_on_hard_statistics(argv[1]);
    return report("test_resolver");
}
