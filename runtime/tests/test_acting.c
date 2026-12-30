/* A reader that acts (arithmetic.md, 16l) against act_v1 (spec/vectors/README.md), and what it refuses.
 *
 *   test_acting <vectors root>
 */
#include "check.h"
#include "n3.h"

#define SET "act_v1"
#define SLOT 140
#define REPORT 20
#define ACTING 8
#define MAX_TICKS 900
#define MAX_SLOTS 4
enum {
    OP_STEP, OP_MUTE, OP_RECALIBRATE, OP_UNMUTE, OP_WRONG, OP_NIGHT, OP_TARGET, OP_SIDE, OP_TAUGHT, OP_REFERENCE,
    OP_REFERENCE_INPUT
};

static uint32_t bundle_words[4096];
#define HEARD_BYTES (MAX_TICKS * MAX_SLOTS * SLOT)
#define READOUT_VALUES (MAX_TICKS * 257)
static uint8_t *heard;            /* HEARD_BYTES, taken by main */
static int64_t *expected_readout; /* READOUT_VALUES, taken by main */
static uint8_t ops[MAX_TICKS], expected_out[MAX_TICKS * SLOT];
static uint8_t expected_report[MAX_TICKS * REPORT], expected_acting[MAX_TICKS * ACTING];
static int32_t values[MAX_TICKS];
static char manifest[4096];
static const uint8_t *bundle = (const uint8_t *)bundle_words;
static size_t bundle_len;
static n3_reader_t reader;
static n3_reader_state_t state;
static uint64_t state_memory[8192], acting_memory[2048], blank_acting_memory[2048];
static n3_acting_t acting;
static n3_rows_t rows;
static n3_refit_work_t work;
/* The memory of the rows, of a copy to damage, and of the refit's work area, for a reader of 256 features: more than any
 * here has. One of the most a reader takes would not fit a board's test beside the vectors (test_acting_widest.py). */
#define ROWS_WORDS (2 * 257 + (257 * 258 / 2 + 1) / 2)
#define ROWS_BYTES (ROWS_WORDS * sizeof(uint64_t))
static uint64_t *rows_memory, *damaged_memory; /* ROWS_WORDS each, taken by main */
static uint64_t work_memory[4096];

/* A copy of rows in memory of its own, to damage. */
static void copy_rows(n3_rows_t *to, const n3_rows_t *from)
{
    memcpy(damaged_memory, from->sum, n3_rows_bytes(&reader));
    *to = *from;
    to->sum = (int64_t *)damaged_memory;
    to->cross = to->sum + to->d;
    to->gram = (int32_t *)(void *)(to->cross + to->d);
}

static void pack_report(const n3_reader_report_t *r, uint8_t *packed)
{
    packed[0] = r->decision;
    packed[1] = r->role;
    packed[2] = r->used;
    packed[3] = r->sent;
    memcpy(packed + 4, r->card, N3_CARD_BYTES);
}

static void pack_acting(const n3_acting_report_t *a, uint8_t *packed)
{
    const uint32_t v = (uint32_t)a->value;
    packed[0] = (uint8_t)(v & 0xFF);
    packed[1] = (uint8_t)((v >> 8) & 0xFF);
    packed[2] = (uint8_t)((v >> 16) & 0xFF);
    packed[3] = (uint8_t)(v >> 24);
    packed[4] = a->phase;
    packed[5] = a->gate_open;
    packed[6] = a->usable;
    packed[7] = 0;
}

static void apply_op(uint8_t op, int32_t value, long muted)
{
    if (op == OP_MUTE || op == OP_UNMUTE) {
        CHECK((op == OP_MUTE ? n3_reader_mute : n3_reader_unmute)(&reader, &state, (uint8_t)muted) == N3_OK);
        CHECK(n3_acting_refit(&reader, &state, &acting, &rows, &work) >= 0);
    } else if (op == OP_TARGET) {
        CHECK(n3_acting_target(&reader, &state, &acting, &rows, value) >= 0);
    } else if (op == OP_SIDE) {
        CHECK(n3_acting_side(&reader, &state, &acting, value) >= 0);
    } else if (op == OP_TAUGHT) {
        CHECK(n3_acting_taught(&reader, &state, &acting, &rows, &work) == N3_OK);
    } else if (op == OP_REFERENCE) {
        CHECK(n3_acting_reference(&reader, &acting) == N3_OK);
    } else if (op == OP_REFERENCE_INPUT) {
        CHECK(n3_acting_reference_input(&reader, &acting, (uint8_t)value) == N3_OK);
    }
}

/* `aged`: once its running statistics count, the device's ticks jump to a window short of where the count ends. */
static void test_the_reader_reproduces_act_v1(const char *root, int aged)
{
    const uint8_t sender_type = N3_SENDER_READER;
    const uint8_t *messages[MAX_SLOTS];
    uint8_t out[SLOT], packed[REPORT];
    size_t lengths[MAX_SLOTS], written = 0, n, ticks, slots, t, s, features;
    long muted, device;
    n3_reader_report_t report;
    n3_acting_report_t tick;
    n3_rhythm_t rhythm;
    n3_now_t now;
    uint8_t rhythm_memory[N3_RHYTHM_BYTES(1)];

    load_manifest(root, SET, manifest, sizeof manifest);
    muted = manifest_number(manifest, "mute");
    device = manifest_number(manifest, "device");
    CHECK(muted >= 0 && muted <= 255 && device >= 0 && device <= 255);
    bundle_len = load_bundle(root, SET, "resolver.n3b", bundle_words, sizeof bundle_words);
    CHECK(n3_reader_open(&reader, bundle, bundle_len) == N3_OK);
    features = reader.receiver.n_features;
    ticks = load_bundle(root, SET, "ops.bin", ops, sizeof ops);
    CHECK(load_bundle(root, SET, "values.bin", values, sizeof values) == ticks * sizeof(int32_t));
    slots = load_bundle(root, SET, "heard.bin", heard, HEARD_BYTES) / (ticks * SLOT);
    CHECK(slots <= MAX_SLOTS);
    CHECK(load_bundle(root, SET, "out.bin", expected_out, sizeof expected_out) == ticks * SLOT);
    CHECK(load_bundle(root, SET, "report.bin", expected_report, sizeof expected_report) == ticks * REPORT);
    CHECK(load_bundle(root, SET, "acting.bin", expected_acting, sizeof expected_acting) == ticks * ACTING);
    CHECK(load_bundle(root, SET, "readout.bin", expected_readout, READOUT_VALUES * sizeof *expected_readout) ==
          ticks * (features + 1) * sizeof(int64_t));
    CHECK(n3_reader_start(&reader, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_acting_start(&reader, &acting, acting_memory, sizeof acting_memory, NULL) == N3_OK);
    CHECK(n3_rows_bytes(&reader) == (16 * (features + 1) + 4 * (features + 1) * (features + 2) / 2 + 7) / 8 * 8);
    CHECK(n3_rows_start(&reader, &rows, rows_memory, ROWS_BYTES) == N3_OK);
    CHECK(n3_refit_work_start(&work, (uint16_t)(features + 1), reader.receiver.n_classes, work_memory,
                              sizeof work_memory) == N3_OK);
    CHECK(n3_rhythm_start(&rhythm, (uint8_t)device, reader.heartbeat_ticks, reader.period_tenths, &reader.sender_id,
                          &sender_type, 1, 0, rhythm_memory, sizeof rhythm_memory) == N3_OK);
    for (t = 0; t < ticks; t++) {
        const uint32_t window = (uint32_t)1 << reader.rebase_shift;
        if (aged && acting.running == window) {
            acting.running = UINT32_MAX - window + 1;
        }
        apply_op(ops[t], values[t], muted);
        for (n = 0, s = 0; s < slots; s++) {
            const uint8_t *slot = heard + (t * slots + s) * SLOT;
            if (slot[0] != 0) {
                messages[n] = slot + 1;
                lengths[n++] = slot[0];
            }
        }
        CHECK(n3_rhythm_tick(&rhythm, &now) == N3_OK && now.tick == state.counters.ticks);
        CHECK(n3_reader_step(&reader, &state, &now, messages, lengths, n, out, sizeof out, &written, &report) ==
              N3_OK);
        CHECK(n3_acting_tick(&reader, &state, &acting, &now, &tick) == N3_OK);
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
        pack_acting(&tick, packed);
        CHECK(memcmp(packed, expected_acting + t * ACTING, ACTING) == 0);
        for (s = 0; s < features; s++) {
            CHECK(state.weights[s] == expected_readout[t * (features + 1) + s]);
        }
        CHECK(acting.bias == expected_readout[t * (features + 1) + features]);
    }
    CHECK(n3_rows_check(&reader, &rows) == N3_OK);
}

static void test_a_reader_that_acts_refuses_misuse(void)
{
    n3_acting_t blank, before;
    n3_rows_t damaged;
    n3_acting_report_t tick;
    n3_reader_t examples = reader;

    examples.kind = N3_LEARN_EXAMPLES;
    memset(&blank, 0, sizeof blank);
    CHECK(n3_acting_tick(NULL, &state, &acting, NEXT(&state), &tick) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_tick(&reader, &state, NULL, NEXT(&state), &tick) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_tick(&reader, &state, &acting, NULL, &tick) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_tick(&reader, &state, &acting, NEXT(&state), NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_tick(&reader, &state, &blank, NEXT(&state), &tick) == N3_ERR_STATE);
    CHECK(n3_acting_tick(&examples, &state, &acting, NEXT(&state), &tick) == N3_ERR_MISSING);
    CHECK(n3_acting_start(NULL, &blank, blank_acting_memory, sizeof blank_acting_memory, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_start(&reader, NULL, blank_acting_memory, sizeof blank_acting_memory, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_start(&reader, &blank, NULL, sizeof blank_acting_memory, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_start(&reader, &blank, (uint8_t *)blank_acting_memory + 4, sizeof blank_acting_memory - 8, NULL) ==
          N3_ERR_ARGUMENT);
    CHECK(n3_acting_start(&reader, &blank, blank_acting_memory, 1, NULL) == N3_ERR_BUFFER);
    CHECK(n3_acting_start(&examples, &blank, blank_acting_memory, sizeof blank_acting_memory, NULL) ==
          N3_ERR_MISSING);
    before = acting;
    CHECK(n3_acting_target(&reader, &state, &acting, &rows, reader.act.high + 1) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_target(&reader, &state, &acting, NULL, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_side(&reader, &state, &acting, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_side(&reader, &state, &acting, 2) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_taught(&reader, &state, &acting, &rows, &work) == N3_ERR_STATE); /* acting already */
    CHECK(n3_acting_reference(&reader, &blank) == N3_ERR_STATE);
    CHECK(n3_acting_reference_input(&reader, &blank, 0) == N3_ERR_STATE);
    CHECK(n3_acting_reference_input(NULL, &acting, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_reference_input(&reader, NULL, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_reference_input(&reader, &acting, reader.receiver.n_groups) == N3_ERR_ARGUMENT);
    CHECK(memcmp(&before, &acting, sizeof acting) == 0); /* a refused call changes nothing */

    CHECK(n3_acting_start(&reader, &blank, blank_acting_memory, sizeof blank_acting_memory, NULL) == N3_OK);
    CHECK(n3_acting_side(&reader, &state, &blank, 1) == 0);
    CHECK(n3_acting_reference(&reader, &blank) == N3_ERR_STATE);
    CHECK(n3_acting_reference_input(&reader, &blank, 0) == N3_ERR_STATE); /* teaching: no reference yet */
    CHECK(n3_rows_start(&reader, &damaged, damaged_memory, ROWS_BYTES) == N3_OK);
    CHECK(n3_acting_taught(&reader, &state, &blank, &damaged, &work) == N3_ERR_STATE);
    CHECK(blank.phase == N3_PHASE_TEACHING);

    copy_rows(&damaged, &rows);
    CHECK(n3_rows_check(&reader, &damaged) == N3_OK);
    damaged.sum[1] = 600LL * (int64_t)damaged.count;      /* beyond what folds give */
    CHECK(n3_rows_check(&reader, &damaged) == N3_ERR_STATE);
    copy_rows(&damaged, &rows);
    damaged.gram[0] = -1;
    CHECK(n3_rows_check(&reader, &damaged) == N3_ERR_STATE);
    copy_rows(&damaged, &rows);
    damaged.mark ^= 1;
    CHECK(n3_rows_check(&reader, &damaged) == N3_ERR_STATE);
    CHECK(n3_acting_refit(&reader, &state, &acting, &damaged, &work) == N3_ERR_STATE);

    /* memory the rows or the work area cannot live in, and a work area too small or never started */
    CHECK(n3_rows_start(&reader, &damaged, rows_memory, n3_rows_bytes(&reader) - 1) == N3_ERR_BUFFER);
    CHECK(n3_rows_start(&reader, &damaged, (uint8_t *)rows_memory + 4, ROWS_BYTES - 8) == N3_ERR_ARGUMENT);
    CHECK(n3_rows_start(&reader, &damaged, NULL, ROWS_BYTES) == N3_ERR_ARGUMENT);
    CHECK(n3_rows_start(&examples, &damaged, rows_memory, ROWS_BYTES) == N3_ERR_MISSING);
    CHECK(n3_rows_bytes(&examples) == 0 && n3_rows_bytes(NULL) == 0);
    CHECK(n3_refit_work_start(&work, 0, 2, work_memory, sizeof work_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_refit_work_start(&work, N3_ACT_FEATURES + 2, 2, work_memory, sizeof work_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_refit_work_start(&work, N3_ACT_FEATURES + 1, 2, work_memory,
                                            n3_refit_work_bytes(N3_ACT_FEATURES + 1, 2) - 1) ==
          N3_ERR_BUFFER);
    {
        n3_refit_work_t never_started, small;
        memset(&never_started, 0, sizeof never_started);
        CHECK(n3_refit_work_start(&small, 2, 2, work_memory, sizeof work_memory) == N3_OK);
        CHECK(n3_acting_refit(&reader, &state, &acting, &rows, &never_started) == N3_ERR_STATE);
        CHECK(n3_acting_refit(&reader, &state, &acting, &rows, &small) == N3_ERR_STATE); /* its d is more than 2 */
        CHECK(n3_refit_work_start(&work, (uint16_t)(reader.receiver.n_features + 1),
                                        reader.receiver.n_classes, work_memory, sizeof work_memory) == N3_OK);
    }
    CHECK(n3_rows_check(&examples, &rows) == N3_ERR_MISSING);

    CHECK(n3_reader_correct(&reader, &state, 0, 0) == N3_ERR_MISSING);
    CHECK(n3_reader_reset(&reader, &state, 3) == N3_ERR_MISSING);
    CHECK(n3_reader_forget(&reader, &state) == N3_ERR_MISSING);
}

/* 16l, "The step's gains": whole at the start, the firmware's, refused when wrong and then nothing changes. */
static void test_the_steps_gains_start_whole_and_are_refused_when_wrong(void)
{
    n3_acting_t blank;
    n3_reader_t examples = reader;
    uint16_t gains[N3_ACT_FEATURES + 1u], kept[N3_ACT_FEATURES + 1u];
    int16_t delta[N3_ACT_FEATURES];
    int64_t y;
    const uint16_t n = (uint16_t)(reader.receiver.n_features + 1u);
    uint16_t k;

    examples.kind = N3_LEARN_EXAMPLES;
    memset(&blank, 0, sizeof blank);
    CHECK(n3_acting_start(&reader, &blank, blank_acting_memory, sizeof blank_acting_memory, NULL) == N3_OK);
    for (k = 0; k < n; k++) {
        CHECK(blank.gain[k] == 256);
        gains[k] = (uint16_t)(k * 7u % 257u);
    }
    CHECK(n3_acting_gains(&reader, &blank, gains, n) == N3_OK && memcmp(blank.gain, gains, n * sizeof gains[0]) == 0);
    memcpy(kept, gains, n * sizeof gains[0]);
    CHECK(n3_acting_gains(NULL, &blank, gains, n) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_gains(&reader, NULL, gains, n) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_gains(&reader, &blank, NULL, n) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_gains(&reader, &blank, gains, (uint16_t)(n - 1u)) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_gains(&reader, &blank, gains, (uint16_t)(n + 1u)) == N3_ERR_ARGUMENT);
    gains[n - 1u] = 257;
    CHECK(n3_acting_gains(&reader, &blank, gains, n) == N3_ERR_ARGUMENT);
    CHECK(memcmp(blank.gain, kept, n * sizeof kept[0]) == 0); /* a refused call changes nothing */
    CHECK(n3_acting_gains(&examples, &blank, gains, n) == N3_ERR_MISSING);
    blank.mark ^= 1;
    CHECK(n3_acting_gains(&reader, &blank, kept, n) == N3_ERR_STATE);

    CHECK(n3_acting_input(NULL, &state, &acting, &y, delta, reader.receiver.n_features) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_input(&reader, &state, NULL, &y, delta, reader.receiver.n_features) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_input(&reader, &state, &acting, NULL, delta, reader.receiver.n_features) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_input(&reader, &state, &acting, &y, NULL, reader.receiver.n_features) == N3_ERR_ARGUMENT);
    CHECK(n3_acting_input(&reader, &state, &acting, &y, delta, (uint16_t)(reader.receiver.n_features + 1u)) ==
          N3_ERR_ARGUMENT);
    CHECK(n3_acting_input(&examples, &state, &acting, &y, delta, reader.receiver.n_features) == N3_ERR_MISSING);
    CHECK(n3_acting_input(&reader, &state, &acting, &y, delta, reader.receiver.n_features) == (acting.usable ? 1 : 0));
    if (acting.usable) {
        CHECK(memcmp(delta, acting.deviation, reader.receiver.n_features * sizeof delta[0]) == 0);
    }
}

/* `n` targets on an input whose features all read `x`, while teaching. */
static void teach_still(n3_acting_t *teaching, n3_rows_t *kept, int16_t x, uint32_t n)
{
    uint16_t j;
    for (j = 0; j < reader.receiver.n_features; j++) {
        state.input[j] = x;
    }
    while (n-- > 0) {
        CHECK(n3_acting_target(&reader, &state, teaching, kept, reader.act.high) == 1);
    }
}

/* Rows of `n` equal ticks as their count's unit 2^e keeps them: every pair's mean is `product`. */
static void as_if_taught(n3_rows_t *kept, uint32_t n, uint8_t e, int64_t product)
{
    const size_t pairs = (size_t)kept->d * (kept->d + 1u) / 2u;
    size_t k;
    memset(kept->sum, 0, n3_rows_bytes(&reader));
    kept->count = n;
    for (k = 0; k < pairs; k++) {
        kept->gram[k] = (int32_t)(product * n / ((int64_t)1 << e));
    }
}

/* The mean of the last feature's own pair, in 1/1000. */
static int64_t own_pair(const n3_rows_t *kept, uint8_t e)
{
    const size_t last = (size_t)kept->d * (kept->d + 1u) / 2u - 1u;
    return (int64_t)kept->gram[last] * ((int64_t)1 << e) * 1000 / kept->count;
}

/* 16l, "The rows' unit": the unit doubles at 8,000 x 2^e rows; the worst products stay in their type to the last row, and
 * one far below the unit is still counted. */
static void test_the_rows_unit_holds_the_largest_and_the_smallest_products_for_life(void)
{
    n3_acting_t teaching;
    n3_rows_t kept;
    const size_t d = reader.receiver.n_features + 1u, last = d * (d + 1u) / 2u - 1u;
    int32_t before;
    uint8_t e;
    CHECK(n3_acting_start(&reader, &teaching, blank_acting_memory, sizeof blank_acting_memory, NULL) == N3_OK);
    CHECK(n3_rows_start(&reader, &kept, damaged_memory, ROWS_BYTES) == N3_OK);
    teaching.usable = 1;
    for (e = 0; e < 12; e++) {
        const uint32_t full = (uint32_t)8000 << e;
        as_if_taught(&kept, full - 1u, e, 511 * 511);
        teach_still(&teaching, &kept, 511, 1);
        CHECK(kept.count == full && own_pair(&kept, e) >= 511 * 511 * 1000 - 1000 &&
              own_pair(&kept, e) <= 511 * 511 * 1000 + 1000);
        teach_still(&teaching, &kept, -511, 1); /* the row that doubles the unit */
        CHECK(kept.count == full + 1u && own_pair(&kept, (uint8_t)(e + 1u)) >= 511 * 511 * 1000 - 1000 &&
              own_pair(&kept, (uint8_t)(e + 1u)) <= 511 * 511 * 1000 + 1000);
        as_if_taught(&kept, full, e, 1);
        teach_still(&teaching, &kept, 1, 1);
        before = kept.gram[last];
        teach_still(&teaching, &kept, 1, (uint32_t)64 << (e + 1)); /* a product of 1 a row: 64 units of up to 4,096 */
        CHECK(kept.gram[last] - before >= 62 && kept.gram[last] - before <= 66);
    }
    as_if_taught(&kept, ((uint32_t)1 << 24) - 1u, 12, 511 * 511);
    teach_still(&teaching, &kept, 511, 3);
    CHECK(kept.count == (uint32_t)1 << 24); /* the last row it keeps */
    CHECK(own_pair(&kept, 12) >= 511 * 511 * 1000 - 1000 && own_pair(&kept, 12) <= 511 * 511 * 1000 + 1000);
}

/* 16l, "Across restarts": rows are taken at the bound their count gives, and refused one past it. */
static void test_rows_are_bounded_in_their_unit(void)
{
    static const uint8_t units[] = {0, 1, 5, 12};
    n3_rows_t kept;
    size_t k;
    CHECK(n3_rows_start(&reader, &kept, damaged_memory, ROWS_BYTES) == N3_OK);
    for (k = 0; k < sizeof units; k++) {
        const int64_t unit = (int64_t)1 << units[k];
        kept.count = units[k] == 12 ? (uint32_t)1 << 24 : (uint32_t)8000 << units[k]; /* the last count of each unit */
        kept.gram[1] = (int32_t)((511 * 511 + unit - 1) * kept.count / unit);
        CHECK(n3_rows_check(&reader, &kept) == N3_OK);
        kept.gram[1]++;
        CHECK(n3_rows_check(&reader, &kept) == N3_ERR_STATE);
        kept.gram[1] = -(kept.gram[1] - 1);
        CHECK(n3_rows_check(&reader, &kept) == N3_OK);
        kept.gram[1]--;
        CHECK(n3_rows_check(&reader, &kept) == N3_ERR_STATE);
        kept.gram[1] = 0;
    }
}

/* bundle.md, 15 and 18: what a bundle of a reader that acts must hold. */
static void test_a_damaged_act_section_is_refused(void)
{
    static uint32_t copy_words[4096];
    uint8_t *copy = (uint8_t *)copy_words;
    n3_reader_t opened;
    size_t at = 8;
    uint8_t *act = NULL, *learning = NULL;

    memcpy(copy, bundle, bundle_len);
    while (at + 8 <= bundle_len) { /* find the ACT and LEARNING payloads */
        const uint16_t tag = (uint16_t)(copy[at] | copy[at + 1] << 8);
        const uint32_t len = (uint32_t)copy[at + 4] | (uint32_t)copy[at + 5] << 8 | (uint32_t)copy[at + 6] << 16 |
                             (uint32_t)copy[at + 7] << 24;
        if (tag == N3_TAG_ACT) {
            act = copy + at + 8;
        } else if (tag == N3_TAG_LEARNING) {
            learning = copy + at + 8;
        }
        at += 8 + ((len + 3u) & ~3u);
    }
    CHECK(act != NULL && learning != NULL);
    if (act == NULL || learning == NULL) {
        return;
    }
    act[8] = 0xFF, act[9] = 0xFF, act[10] = 0xFF, act[11] = 0x7F; /* safe beyond high */
    CHECK(n3_reader_open(&opened, copy, bundle_len) == N3_ERR_BUNDLE);
    memcpy(copy, bundle, bundle_len);
    learning[0] = 0; /* acts with no gate window */
    CHECK(n3_reader_open(&opened, copy, bundle_len) == N3_ERR_BUNDLE);
    memcpy(copy, bundle, bundle_len);
    learning[1] = N3_LEARN_EXAMPLES; /* an ACT section beside another kind */
    learning[2] = learning[3] = 0;
    CHECK(n3_reader_open(&opened, copy, bundle_len) == N3_ERR_BUNDLE);
    memcpy(copy, bundle, bundle_len);
    learning[1] = 3;
    CHECK(n3_reader_open(&opened, copy, bundle_len) == N3_ERR_BUNDLE);
    CHECK(n3_reader_open(&opened, bundle, bundle_len) == N3_OK);
}

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "usage: %s <vectors root>\n", argv[0]);
        return 2;
    }
    TEST_TAKE(heard, HEARD_BYTES);
    TEST_TAKE(expected_readout, READOUT_VALUES);
    TEST_TAKE(rows_memory, ROWS_WORDS);
    TEST_TAKE(damaged_memory, ROWS_WORDS);
    test_the_reader_reproduces_act_v1(argv[1], 1);
    test_the_reader_reproduces_act_v1(argv[1], 0);
    test_a_reader_that_acts_refuses_misuse();
    test_the_steps_gains_start_whole_and_are_refused_when_wrong();
    test_the_rows_unit_holds_the_largest_and_the_smallest_products_for_life();
    test_rows_are_bounded_in_their_unit();
    test_a_damaged_act_section_is_refused();
    return report("test_acting");
}
