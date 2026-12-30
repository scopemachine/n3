/* The device loop (arithmetic.md, 16h) against the sets of the kind `device` (spec/vectors/README.md): each set's
 * bundle, readings, presses and calls, every tick and every night, the snapshots at each save, restarts from the last
 * local snapshot and a copy on another unit; then what a snapshot of either scope holds and refuses (16i, 16k), the
 * wiring, and what the device refuses; and the block a device lives in (deployment.md, "A device's block"): what a
 * bundle needs, a block too short or misaligned refused with nothing written, a longer one fine, and the guards of a
 * sanitised build.
 *
 *   test_device <vectors root>
 */
#ifdef N3_DEVICE_GUARDS
#define _POSIX_C_SOURCE 200809L /* fork, for the test that a damaged guard stops a call */
#endif
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#ifdef N3_DEVICE_GUARDS
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>
#endif

#include "check.h"
#include "n3.h"
#include "n3_device.h" /* the tests look inside a device; a firmware never does */
#include "n3_internal.h"

#define SET "device_v1"
#define TICKS 1801
#define INPUTS 2
#define OUTPUTS 2
#define FEEDBACK 2
#define VIEWS 4
#define READERS 2
#define NIGHTS 3
#define DAY 600
#define SLOT 140
#define VIEW_REPORT 32
#define READER_REPORT 20
#define FIELDS 6
#define TAKEN 8     /* presses, learnt, resets, forgets, targets, sides, taught, referenced */
#define ACT_REPORT 8 /* the value (int32), the phase, the gate open, the tick usable, a zero byte */
#define MAX_TICKS 3600
#define MAX_FELT 1201 /* the ticks of the biggest set with a reward */
#define MAX_SOURCES 5
#define MAX_NIGHTS 6
#define MAX_SAVES 5
#define MAX_SNAPSHOT 20236
#define MAX_FRAMES (601u * 192u) /* the frames of the biggest set that has any */
#define SNAPSHOT_MAX 32768 /* room for any snapshot of these sets */
#define COMMISSIONING 2    /* nights of commissioning, device_v1's */
#define CALL_TAUGHT 1 /* calls.bin, per output */
#define CALL_REFERENCE 2
#define RESTART_OWN 1 /* restarts.bin: the last local snapshot taken back, or the last copy on another unit */
#define RESTART_COPY 2
#define NOT_ACTED INT32_MIN
#define DAYS_BYTES (N3_DEVICE_DAYS_HEAD + VIEWS * N3_DEVICE_DAYS_VIEW(COMMISSIONING))

static const char *const input_names[INPUTS] = {"light-window", "light-lamp"};
static const char *const output_names[OUTPUTS] = {"night-light", "reading-light"};
static const char *const feedback_names[FEEDBACK] = {"button-1", "button-2"};

static uint32_t bundle_words[8192];
static const uint8_t *bundle = (const uint8_t *)bundle_words;
static size_t bundle_len;
static uint8_t presses[TICKS * FEEDBACK];

/* A device and the block it lives in. */
typedef struct {
    N3_DEVICE_BLOCK(block, TEST_DEVICE_BYTES);
    n3_device_t *device;
} unit_t;

static unit_t unit;       /* the device under test */
static unit_t spare;      /* the second one of a test that needs it: a block is too large to have one a test */
static n3_device_t *device; /* the one that opened last in `unit` */
static n3_device_report_t tick;
static n3_device_acting_report_t tick_acting;
static n3_health_report_t tick_health;
static n3_health_window_t tick_window;
static int tick_window_closed;
static size_t now_tick, frame_stride, reading_stride = INPUTS;
static int32_t acted[OUTPUTS];

static int open_on(unit_t *u, const uint8_t *data)
{
    return n3_device_open(u->block, sizeof u->block, data, bundle_len, &n3_cores, &u->device, NULL);
}

static int open_fresh(void)
{
    const int status = open_on(&unit, bundle);
    device = status == N3_OK ? unit.device : device;
    return status;
}

/* --- a set of the kind `device`, replayed ------------------------------------------------------------------------- */

/* What a set holds, as the tests know it (spec/vectors/README.md). A set leaves out the rows of some outputs: their
 * files are empty, and a replay does not compare them. */
typedef struct {
    const char *name;
    size_t ticks, n_inputs, n_outputs, feedback, nights, saves, local, copy, views, views_total, readers,
        windows; /* views: 0 when the set leaves out their reports */
    int has_acting;
    const char *inputs[INPUTS], *outputs[OUTPUTS], *sources[MAX_SOURCES];
    uint8_t kinds[MAX_SOURCES];
    size_t frame; /* a tick's bytes of all its frame inputs */
    size_t rewards; /* of outputs that decide (16n) */
} set_t;

static const set_t device_v1 = {SET, TICKS, INPUTS, OUTPUTS, FEEDBACK, NIGHTS, 0, 0, 0, VIEWS, VIEWS, READERS, 0, 1,
                                {"light-window", "light-lamp"}, {"night-light", "reading-light"},
                                {"button-1", "button-2"}, {N3_FEEDBACK_PRESS, N3_FEEDBACK_PRESS}, 0, 0};
static const set_t device_time_v1 = {"device_time_v1", 3600, INPUTS, OUTPUTS, FEEDBACK, 6, 5, 20236, 20128, 0, VIEWS,
                                     READERS, 0, 0, {"light-window", "light-lamp"},
                                     {"night-light", "reading-light"}, {"button-1", "button-2"},
                                     {N3_FEEDBACK_PRESS, N3_FEEDBACK_PRESS}, 0, 0};
static const set_t device_label_v1 = {"device_label_v1", 1201, INPUTS, OUTPUTS, 5, 0, 0, 0, 0, 2, 2, READERS, 0, 1,
                                      {"light-window", "light-lamp"}, {"scene", "night-light"},
                                      {"button-dark", "button-dim", "button-bright", "button-1", "button-on"},
                                      {N3_FEEDBACK_PRESS, N3_FEEDBACK_PRESS, N3_FEEDBACK_PRESS, N3_FEEDBACK_PRESS,
                                       N3_FEEDBACK_PRESS}, 0, 0};
static const set_t device_act_v1 = {"device_act_v1", 2820, INPUTS, OUTPUTS, 3, 4, 3, 11496, 11256, 0, VIEWS, READERS, 0, 1,
                                    {"light-left", "light-right"}, {"steer", "night-light"},
                                    {"hand", "line", "button-1"},
                                    {N3_FEEDBACK_TARGET, N3_FEEDBACK_SIDE, N3_FEEDBACK_PRESS}, 0, 0};
static const set_t device_day_v1 = {"device_day_v1", 1801, INPUTS, OUTPUTS, FEEDBACK, 3, 0, 0, 0, 0, VIEWS, READERS, 6, 0,
                                    {"light-window", "light-lamp"}, {"night-light", "reading-light"},
                                    {"button-1", "button-2"}, {N3_FEEDBACK_PRESS, N3_FEEDBACK_PRESS}, 0, 0};
/* The lamp's sensor looked at on one tick in two (arithmetic.md, 16j). */
static const set_t device_pace_v1 = {"device_pace_v1", 2401, INPUTS, OUTPUTS, FEEDBACK, 1, 0, 0, 0, 0, VIEWS, READERS, 13, 0,
                                     {"light-window", "light-lamp"}, {"night-light", "reading-light"},
                                     {"button-1", "button-2"}, {N3_FEEDBACK_PRESS, N3_FEEDBACK_PRESS}, 0, 0};
static const set_t device_frame_v1 = {"device_frame_v1", 601, INPUTS, 1, 1, 0, 0, 0, 0, 0, 3, 1, 0, 1,
                                      {"camera", "light"}, {"scene"}, {"button-1"}, {N3_FEEDBACK_PRESS}, 192, 0};
/* A view of 512 units, which no radio frame carries, beside a small one (decision 93). */
static const set_t device_large_v1 = {"device_large_v1", 121, INPUTS, 1, 1, 0, 0, 0, 0, 0, 2, 1, 0, 0,
                                      {"camera", "light"}, {"side"}, {"button-1"}, {N3_FEEDBACK_PRESS}, 128, 0};

/* An output that decides and learns from what is felt after (16n), through a restart and a copy. */
static const set_t device_outcome_v1 = {"device_outcome_v1", 1201, 1, 1, 2, 0, 3, 396, 384, 0, 1, 1, 0, 0,
                                        {"light-window"}, {"lamp"}, {"button-off", "button-full"},
                                        {N3_FEEDBACK_PRESS, N3_FEEDBACK_PRESS}, 0, 1};

/* Every file of the biggest set, so one buffer set serves all; taken by take_set_buffers(). */
static int32_t *given_readings, *given_values, *given_felt, *given_would;
static uint32_t *given_skipped;
static uint8_t *given_frames, *given_presses, *given_calls, *given_saves, *given_restarts, *given_done;
static uint8_t *want_decisions, *want_acting, *want_views, *want_readers, *want_heartbeat;
static int32_t *want_acted, *want_nights;
static uint16_t *want_taken;
static uint8_t *want_local, *want_copy;
static uint8_t last_local[MAX_SNAPSHOT], last_copy[MAX_SNAPSHOT];
static uint8_t want_windows[16 * 6]; /* windows rows, 4 + INPUTS bytes each */

static void take_set_buffers(void)
{
    TEST_TAKE(given_readings, MAX_TICKS * INPUTS);
    TEST_TAKE(given_values, MAX_TICKS * MAX_SOURCES);
    TEST_TAKE(given_skipped, MAX_TICKS);
    TEST_TAKE(given_frames, MAX_FRAMES);
    TEST_TAKE(given_presses, MAX_TICKS * MAX_SOURCES);
    TEST_TAKE(given_calls, MAX_TICKS * OUTPUTS);
    TEST_TAKE(given_saves, MAX_TICKS);
    TEST_TAKE(given_restarts, MAX_TICKS);
    TEST_TAKE(given_felt, MAX_FELT);
    TEST_TAKE(given_done, MAX_FELT * OUTPUTS);
    TEST_TAKE(given_would, MAX_FELT * OUTPUTS * 2);
    TEST_TAKE(want_decisions, MAX_TICKS * OUTPUTS);
    TEST_TAKE(want_acting, MAX_TICKS * OUTPUTS * ACT_REPORT);
    TEST_TAKE(want_views, MAX_TICKS * VIEWS * VIEW_REPORT);
    TEST_TAKE(want_readers, MAX_TICKS * READERS * READER_REPORT);
    TEST_TAKE(want_heartbeat, MAX_TICKS * SLOT);
    TEST_TAKE(want_acted, MAX_TICKS * OUTPUTS);
    TEST_TAKE(want_nights, MAX_NIGHTS * VIEWS * FIELDS);
    TEST_TAKE(want_taken, MAX_TICKS * TAKEN);
    TEST_TAKE(want_local, MAX_SAVES * MAX_SNAPSHOT);
    TEST_TAKE(want_copy, MAX_SAVES * MAX_SNAPSHOT);
}

static int32_t read_given(void *context)
{
    return given_readings[now_tick * reading_stride + (size_t)(uintptr_t)context];
}

/* A frame input's fill: this tick's bytes for it, at its offset in the concatenated frames. */
static void fill_given(void *context, uint8_t *frame, size_t bytes)
{
    memcpy(frame, given_frames + now_tick * frame_stride + (size_t)(uintptr_t)context, bytes);
}

static void act(void *context, int32_t value)
{
    acted[(uintptr_t)context] = value;
}

static void pack_view(const n3_report_t *r, uint8_t *packed)
{
    memset(packed, 0, VIEW_REPORT);
    packed[0] = r->sent;
    packed[1] = r->valid;
    packed[2] = r->fired;
    memcpy(packed + 4, &r->novelty, 4); /* the tests run on a little-endian machine, as the runtime requires */
    memcpy(packed + 8, &r->peer_deviation, 4);
    memcpy(packed + 12, &r->cross_distance, 4);
    memcpy(packed + 16, r->card, N3_CARD_BYTES);
}

static void pack_reader(const n3_reader_report_t *r, uint8_t *packed)
{
    packed[0] = r->decision;
    packed[1] = r->role;
    packed[2] = r->used;
    packed[3] = r->sent;
    memcpy(packed + 4, r->card, N3_CARD_BYTES);
}

static void pack_acting(const n3_acting_report_t *r, uint8_t *packed)
{
    memset(packed, 0, ACT_REPORT);
    memcpy(packed, &r->value, 4);
    packed[4] = r->phase;
    packed[5] = r->gate_open;
    packed[6] = r->usable;
}

static void check_night(const n3_health_report_t *health, const int32_t *want, size_t views)
{
    size_t k;
    CHECK(health->n_views == views);
    for (k = 0; k < views; k++) {
        const n3_health_line_t *line = &health->views[k];
        const int32_t *w = want + k * FIELDS;
        CHECK(line->worth == w[0] && line->inward == w[1] && line->between == w[2]);
        CHECK(line->baseline == w[3] && line->severity == w[4] && line->flags == w[5]);
    }
}

static int have_file(const char *root, const char *set, const char *name)
{
    char path[512];
    FILE *f;
    snprintf(path, sizeof path, "%s/%s/%s", root, set, name);
    f = fopen(path, "rb");
    if (f != NULL) {
        fclose(f);
    }
    return f != NULL;
}

/* A given array of the set, or zeros when the set leaves it out (an absent array means none). */
static void load_optional(const char *root, const set_t *s, const char *name, void *into, size_t size)
{
    if (have_file(root, s->name, name)) {
        load_file(root, s->name, name, into, size);
    } else {
        memset(into, 0, size);
    }
}

static void load_set(const char *root, const set_t *s)
{
    const size_t t = s->ticks;
    bundle_len = load_bundle(root, s->name, "device.n3b", bundle_words, sizeof bundle_words);
    load_file(root, s->name, "readings.bin", given_readings, t * s->n_inputs * 4);
    CHECK(t * s->frame <= MAX_FRAMES);
    frame_stride = s->frame;
    reading_stride = s->n_inputs;
    load_optional(root, s, "frames.bin", given_frames, t * s->frame);
    load_file(root, s->name, "presses.bin", given_presses, t * s->feedback);
    load_optional(root, s, "values.bin", given_values, t * s->feedback * 4);
    load_optional(root, s, "calls.bin", given_calls, t * s->n_outputs);
    load_optional(root, s, "saves.bin", given_saves, t);
    load_optional(root, s, "restarts.bin", given_restarts, t);
    load_optional(root, s, "skipped.bin", given_skipped, t * 4);
    CHECK(s->rewards == 0 || t <= MAX_FELT);
    load_optional(root, s, "felt.bin", given_felt, t * s->rewards * 4);
    load_optional(root, s, "done.bin", given_done, s->rewards ? t * s->n_outputs : 0);
    load_optional(root, s, "would.bin", given_would, s->rewards ? t * s->n_outputs * 2 * 4 : 0);
    load_file(root, s->name, "decisions.bin", want_decisions, t * s->n_outputs);
    load_file(root, s->name, "acted.bin", want_acted, t * s->n_outputs * 4);
    load_file(root, s->name, "taken.bin", want_taken, t * TAKEN * 2);
    load_file(root, s->name, "acting.bin", want_acting, s->has_acting ? t * s->n_outputs * ACT_REPORT : 0);
    load_file(root, s->name, "views.bin", want_views, t * s->views * VIEW_REPORT);
    load_file(root, s->name, "readers.bin", want_readers, t * s->readers * READER_REPORT);
    load_file(root, s->name, "heartbeat.bin", want_heartbeat, s->views ? t * SLOT : 0);
    load_file(root, s->name, "nights.bin", want_nights, s->nights * s->views_total * FIELDS * 4);
    load_file(root, s->name, "local.bin", want_local, s->saves * s->local);
    load_file(root, s->name, "copy.bin", want_copy, s->saves * s->copy);
    load_file(root, s->name, "windows.bin", want_windows, s->windows * (4u + s->n_inputs));
}

/* Opened afresh and wired by the names of the set (a new unit, or a restarted one). */
static void open_wired(const set_t *s)
{
    uintptr_t k;
    size_t at;
    CHECK(open_fresh() == N3_OK);
    at = 0;
    for (k = 0; k < s->n_inputs; k++) {
        uint16_t shape[3];
        const int kind = n3_device_input_shape(device, (uint8_t)k, shape);
        CHECK(kind >= 0);
        if (kind == 1) {
            CHECK(n3_device_frame(device, s->inputs[k], fill_given, (void *)at) == N3_OK);
            at += (size_t)shape[0] * shape[1] * shape[2];
        } else {
            CHECK(n3_device_input(device, s->inputs[k], read_given, (void *)k) == N3_OK);
        }
    }
    for (k = 0; k < s->n_outputs; k++) {
        CHECK(n3_device_output(device, s->outputs[k], act, (void *)k) == N3_OK);
    }
    for (k = 0; k < s->feedback; k++) {
        CHECK(n3_device_feedback(device, s->sources[k]) == (int)k);
    }
}

static void give_feedback(const set_t *s, size_t t)
{
    size_t k;
    for (k = 0; k < s->feedback; k++) {
        const int32_t value = given_values[t * s->feedback + k];
        if (!given_presses[t * s->feedback + k]) {
            continue;
        }
        if (s->kinds[k] == N3_FEEDBACK_TARGET) {
            CHECK(n3_device_target(device, (int)k, value) == N3_OK);
        } else if (s->kinds[k] == N3_FEEDBACK_SIDE) {
            CHECK(n3_device_side(device, (int)k, value) == N3_OK);
        } else {
            CHECK(n3_device_press(device, (int)k) == N3_OK);
        }
    }
    for (k = 0; k < s->n_outputs; k++) {
        if (given_calls[t * s->n_outputs + k] & CALL_TAUGHT) {
            CHECK(n3_device_taught(device, s->outputs[k]) == N3_OK);
        }
        if (given_calls[t * s->n_outputs + k] & CALL_REFERENCE) {
            CHECK(n3_device_reference(device, s->outputs[k]) == N3_OK);
        }
    }
}

/* done.bin: 0 where nothing is said, 255 where nothing was done, else the class done, plus 1; would.bin: 0 or a class plus 1, and
 * what it would have brought. */
static void give_outcomes(const set_t *s, size_t t)
{
    size_t k;
    for (k = 0; s->rewards != 0 && k < s->n_outputs; k++) {
        const uint8_t done = given_done[t * s->n_outputs + k];
        const int32_t *would = given_would + (t * s->n_outputs + k) * 2;
        if (done != 0) {
            CHECK(n3_device_done(device, (int)k, done == N3_NO_DECISION ? done : (uint8_t)(done - 1)) == N3_OK);
        }
        if (would[0] != 0) {
            CHECK(n3_device_would(device, (int)k, (uint8_t)(would[0] - 1), would[1]) == N3_OK);
        }
    }
    for (k = 0; k < s->rewards; k++) {
        CHECK(n3_device_reward(device, (int)k, given_felt[t * s->rewards + k]) == N3_OK);
    }
}

/* The report's bytes per source and per output as the vectors keep them: a bit per source or output. */
static uint16_t sources(const uint8_t *taken, uint8_t bit)
{
    uint16_t bits = 0;
    uint8_t f;
    for (f = 0; f < tick.n_feedback; f++) {
        bits = (uint16_t)(bits | ((taken[f] & bit) != 0 ? 1u << f : 0u));
    }
    return bits;
}

static uint16_t outputs(uint8_t bit)
{
    uint16_t bits = 0;
    uint8_t o;
    for (o = 0; o < tick.n_outputs; o++) {
        bits = (uint16_t)(bits | ((tick_acting.outputs[o] & bit) != 0 ? 1u << o : 0u));
    }
    return bits;
}

#define PRESSES sources(tick.feedback, N3_TOOK_PRESS)
#define LEARNT sources(tick.feedback, N3_TOOK_LEARNT)
#define RESETS sources(tick.feedback, N3_TOOK_RESET)
#define FORGETS sources(tick.feedback, N3_TOOK_FORGET)

/* What the device's tick counter was moved by in this life (0 but in an aged replay, and from a restart on): what
 * carries the tick, a frame's trace id and a card's uptime (protocol.md, sections 2 and 5), is the set's moved by it,
 * the rest is the set's. */
static uint32_t age;
#define CARD_UPTIME 4

static void aged_u32(uint8_t *at)
{
    uint32_t v;
    memcpy(&v, at, 4);
    v += age;
    memcpy(at, &v, 4);
}

static void aged_u16(uint8_t *at)
{
    uint16_t v;
    memcpy(&v, at, 2);
    v = (uint16_t)(v + age);
    memcpy(at, &v, 2);
}

static void check_tick(const set_t *s, size_t t)
{
    const uint16_t taken[TAKEN] = {PRESSES, LEARNT, RESETS, FORGETS,
                                   sources(tick_acting.feedback, N3_TOOK_TARGET),
                                   sources(tick_acting.feedback, N3_TOOK_SIDE),
                                   outputs(N3_OUTPUT_TAUGHT), outputs(N3_OUTPUT_REFERENCED)};
    uint8_t packed[VIEW_REPORT], want[SLOT];
    size_t k;
    CHECK(memcmp(tick.decisions, want_decisions + t * s->n_outputs, s->n_outputs) == 0);
    CHECK(memcmp(acted, want_acted + t * s->n_outputs, s->n_outputs * sizeof acted[0]) == 0);
    CHECK(memcmp(taken, want_taken + t * TAKEN, sizeof taken) == 0);
    for (k = 0; s->has_acting && k < s->n_outputs; k++) {
        pack_acting(&tick_acting.acting[k], packed);
        CHECK(memcmp(packed, want_acting + (t * s->n_outputs + k) * ACT_REPORT, ACT_REPORT) == 0);
    }
    for (k = 0; k < s->views; k++) {
        pack_view(&tick.views[k], packed);
        memcpy(want, want_views + (t * s->views + k) * VIEW_REPORT, VIEW_REPORT);
        aged_u32(want + 16 + CARD_UPTIME);
        CHECK(memcmp(packed, want, VIEW_REPORT) == 0);
    }
    for (k = 0; k < s->readers; k++) {
        pack_reader(&tick.readers[k], packed);
        memcpy(want, want_readers + (t * s->readers + k) * READER_REPORT, READER_REPORT);
        aged_u32(want + 4 + CARD_UPTIME);
        CHECK(memcmp(packed, want, READER_REPORT) == 0);
    }
    if (s->views) {
        const uint8_t *beat = want_heartbeat + t * SLOT;
        const size_t beat_len = tick.n_beats != 0 ? tick.frame_len[tick.n_frames - 1] : 0;
        CHECK(tick.n_beats <= 1 && beat_len == beat[0]);
        if (beat_len != 0 && beat_len < SLOT) {
            size_t at;
            memcpy(want, beat + 1, beat_len);
            aged_u16(want + 6);
            for (at = N3_HEADER_BYTES + 1; at + N3_ENTRY_BYTES <= beat_len; at += N3_ENTRY_BYTES) {
                aged_u32(want + at + 2 + CARD_UPTIME);
            }
            CHECK(memcmp(tick.frames[tick.n_frames - 1], want, beat_len) == 0);
        }
    }
}

/* A row holds every input's flags; the report, the inputs whose window closed: the others' are 0. */
static void check_window(size_t t, size_t *window)
{
    uint8_t k, reported[INPUTS] = {0};
    const uint8_t *row = want_windows + *window * (4u + INPUTS);
    const uint32_t event = (uint32_t)row[0] | ((uint32_t)row[1] << 8) | ((uint32_t)row[2] << 16) |
                           ((uint32_t)row[3] << 24);
    CHECK(event == t);
    CHECK(tick_window.n_inputs >= 1 && tick_window.n_inputs <= INPUTS);
    for (k = 0; k < tick_window.n_inputs && k < INPUTS; k++) {
        const uint8_t input = tick_window.inputs[k].input;
        CHECK(input < INPUTS && tick_window.inputs[k].flags == row[4u + input % INPUTS]);
        reported[input % INPUTS] = 1;
    }
    for (k = 0; k < INPUTS; k++) {
        CHECK(reported[k] || row[4u + k] == 0);
    }
    (*window)++;
}

/* The ticks before the set's first restart, which opens a new life from tick 0. */
static size_t ticks_before_restart(const set_t *s)
{
    size_t t = 0;
    while (t < s->ticks && !given_restarts[t]) {
        t++;
    }
    return t;
}

/* Before each tick, in this order: a save, a restart, skipped ticks, the feedback sources, then the calls. When
 * `wrap_quarters` is not 0, the device's tick counter starts so that it wraps that many quarters of the way to the
 * first restart: a device's age changes nothing it does (arithmetic.md, 16j). */
static void replay(const char *root, const set_t *s, unsigned wrap_quarters)
{
    size_t night = 0, save = 0, local_len = 0, copy_len = 0, t;
    size_t window = 0;
    load_set(root, s);
    open_wired(s);
    age = 0;
    if (wrap_quarters != 0) {
        const size_t wrap_at = ticks_before_restart(s) * wrap_quarters / 4u;
        CHECK(wrap_at > 0);
        age = 0u - (uint32_t)wrap_at;
        device->rhythm.ticks = age;
    }
    for (t = 0; t < s->ticks; t++) {
        size_t k;
        now_tick = t;
        for (k = 0; k < s->n_outputs; k++) {
            acted[k] = NOT_ACTED;
        }
        if (given_saves[t] && save < s->saves) {
            CHECK(n3_device_snapshot(device, N3_SNAPSHOT_LOCAL, last_local, sizeof last_local, &local_len) == N3_OK);
            CHECK(n3_device_snapshot(device, N3_SNAPSHOT_COPY, last_copy, sizeof last_copy, &copy_len) == N3_OK);
            CHECK(local_len == s->local && copy_len == s->copy);
            CHECK(memcmp(last_local, want_local + save * s->local, s->local) == 0);
            CHECK(memcmp(last_copy, want_copy + save * s->copy, s->copy) == 0);
            save++;
        }
        if (given_restarts[t]) {
            open_wired(s);
            age = 0;
            CHECK(given_restarts[t] == RESTART_COPY ? n3_device_load(device, last_copy, copy_len, NULL) == N3_OK
                                                    : n3_device_load(device, last_local, local_len, NULL) == N3_OK);
        }
        if (given_skipped[t]) {
            CHECK(n3_device_missed(device, given_skipped[t]) >= 0);
        }
        give_feedback(s, t);
        give_outcomes(s, t);
        CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK);
        CHECK(n3_device_acting(device, &tick_acting) == N3_OK);
        CHECK(n3_device_health(device, &tick_health) == N3_OK);
        tick_window_closed = n3_device_window(device, &tick_window);
        if (tick.night && night < s->nights) {
            check_night(&tick_health, want_nights + night * s->views_total * FIELDS, s->views_total);
            night++;
        }
        if (tick_window_closed) {
            CHECK(window < s->windows);
            if (window < s->windows) {
                check_window(t, &window);
            }
        }
        check_tick(s, t);
    }
    CHECK(night == s->nights && save == s->saves && window == s->windows);
}

/* --- the wiring, what the device refuses, a reset and a forget ---------------------------------------------------- */

static void wire_inputs(n3_device_t *d)
{
    uintptr_t k;
    for (k = 0; k < INPUTS; k++) {
        CHECK(n3_device_input(d, input_names[k], read_given, (void *)k) == N3_OK);
    }
}

static void wire(void)
{
    wire_inputs(device);
}

static void test_the_wiring_and_what_the_device_refuses(void)
{
    static n3_device_t blank;
    static uint32_t copy_words[8192];
    uint8_t *copy = (uint8_t *)copy_words;
    n3_device_t *none = NULL;

    CHECK(n3_device_open(NULL, sizeof unit.block, bundle, bundle_len, &n3_cores, &none, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_open(unit.block, sizeof unit.block, NULL, bundle_len, &n3_cores, &none, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_open(unit.block, sizeof unit.block, bundle, bundle_len, NULL, &none, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_open(unit.block, sizeof unit.block, bundle, bundle_len, &n3_cores, NULL, NULL) ==
          N3_ERR_ARGUMENT);
    CHECK(n3_device_tick(&blank, &tick, sizeof tick) == N3_ERR_STATE);
    CHECK(n3_device_press(&blank, 0) == N3_ERR_STATE);
    CHECK(n3_device_tick(NULL, &tick, sizeof tick) == N3_ERR_ARGUMENT);
    memcpy(copy, bundle, bundle_len);
    copy[0] ^= 0xFF;
    CHECK(open_on(&unit, copy) == N3_ERR_BUNDLE && none == NULL);
    CHECK(n3_device_tick(none, &tick, sizeof tick) == N3_ERR_ARGUMENT); /* a refused open leaves nothing to run */

    CHECK(open_fresh() == N3_OK);
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_ERR_STATE); /* no input wired yet */
    CHECK(n3_device_input(device, "light-window", read_given, (void *)0) == N3_OK);
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_ERR_STATE); /* the lamp's is not */
    CHECK(n3_device_input(device, "sound", read_given, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_input(device, "light-window-and-more", read_given, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_input(device, "light", read_given, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_input(device, "light-lamp", NULL, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_output(device, "night", act, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_feedback(device, "button-3") == N3_ERR_MISSING);
    CHECK(n3_device_feedback(device, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_press(device, -1) == N3_ERR_ARGUMENT && n3_device_press(device, FEEDBACK) == N3_ERR_ARGUMENT);
    CHECK(n3_device_input(device, "light-lamp", read_given, (void *)1) == N3_OK);
    now_tick = 0;
    CHECK(n3_device_tick(device, NULL, sizeof tick) == N3_ERR_ARGUMENT);
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK); /* outputs need no action wired */
    CHECK(n3_device_missed(device, 5) >= 0 && device->rhythm.ticks == 6);
    CHECK(n3_device_missed(NULL, 5) == N3_ERR_ARGUMENT);
    CHECK(n3_device_reference_input(NULL, "reading-light", "light-lamp") == N3_ERR_ARGUMENT);
    CHECK(n3_device_reference_input(device, NULL, "light-lamp") == N3_ERR_ARGUMENT);
    CHECK(n3_device_reference_input(device, "reading-light", NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_reference_input(device, "reading-light", "light-lamp") == N3_ERR_ARGUMENT); /* it decides */
    CHECK(n3_device_reference_input(device, "no-such", "light-lamp") == N3_ERR_MISSING);
}

/* The bundle `data` refused with `status` by n3_device_needs and by n3_device_open, each record stopped at `at`, `part`
 * and `offset` (16h). */
static int refused_at(const uint8_t *data, int status, uint8_t at, uint8_t part, size_t offset)
{
    n3_refusal_t needs = {N3_REFUSAL_SIZES}, opens = {N3_REFUSAL_SIZES};
    n3_device_t *none = NULL;
    size_t bytes = 0;
    return n3_device_needs(data, bundle_len, &n3_cores, &bytes, &needs) == status &&
           n3_device_open(unit.block, sizeof unit.block, data, bundle_len, &n3_cores, &none, &opens) ==
               status &&
           needs.at == at && needs.part == part && needs.offset == offset && memcmp(&needs, &opens, sizeof needs) == 0;
}

/* A refused bundle says where it stopped (16h): what was checked, the part and the byte where that starts, in a record
 * sized as compiled; a bundle that opens, nothing. */
static void test_a_refused_bundle_says_where_it_stopped(void)
{
    static uint32_t copy_words[8192];
    uint8_t *copy = (uint8_t *)copy_words;
    struct {
        n3_refusal_t refusal;
        uint8_t later[4]; /* what a later release may add */
    } wide;
    const uint8_t *section = NULL;
    size_t section_len = 0, device_at, part_at, row_of[READERS], bytes = 0;
    n3_refusal_t refusal = {N3_REFUSAL_SIZES}, short_record;
    n3_device_t *none = NULL;
    int k;

    memset(&wide, 0xFF, sizeof wide);
    wide.refusal.refusal_bytes = sizeof wide;
    CHECK(n3_device_needs(bundle, bundle_len, &n3_cores, &bytes, &wide.refusal) == N3_OK);
    CHECK(wide.refusal.refusal_bytes == sizeof wide && wide.refusal.at == N3_AT_NONE &&
          wide.refusal.part == N3_NO_PART && wide.refusal.offset == 0 && wide.later[0] == 0 && wide.later[3] == 0);
    memset(&short_record, 0xAB, sizeof short_record);
    short_record.refusal_bytes = sizeof short_record - 1;
    CHECK(n3_device_needs(bundle, bundle_len, &n3_cores, &bytes, &short_record) == N3_ERR_ARGUMENT &&
          short_record.at == 0xAB);
    CHECK(refused_at(NULL, N3_ERR_ARGUMENT, N3_AT_CALL, N3_NO_PART, 0));
    CHECK(n3_device_open(unit.block, bytes - 1, bundle, bundle_len, &n3_cores, &none, &refusal) ==
              N3_ERR_BUFFER &&
          refusal.at == N3_AT_CALL && none == NULL);

    memcpy(copy, bundle, bundle_len);
    copy[0] ^= 0xFF;
    CHECK(refused_at(copy, N3_ERR_BUNDLE, N3_AT_HEAD, N3_NO_PART, 0));
    memcpy(copy, bundle, bundle_len);
    copy[4] = 2; /* a format version this runtime does not read */
    CHECK(refused_at(copy, N3_ERR_UNSUPPORTED, N3_AT_HEAD, N3_NO_PART, 0));
    CHECK(n3_bundle_section(bundle, bundle_len, N3_TAG_DEVICE, &section, &section_len) == N3_OK);
    device_at = (size_t)(section - bundle);
    memcpy(copy, bundle, bundle_len);
    copy[device_at + 7] = 1; /* the DEVICE section's head: a byte that is 0 */
    CHECK(refused_at(copy, N3_ERR_BUNDLE, N3_AT_DEVICE, N3_NO_PART, device_at));
    CHECK(n3_bundle_section(bundle, bundle_len, N3_TAG_PART + 1, &section, &section_len) == N3_OK);
    part_at = (size_t)(section - bundle);
    memcpy(copy, bundle, bundle_len);
    copy[part_at] ^= 0xFF; /* the second part's own magic */
    CHECK(refused_at(copy, N3_ERR_BUNDLE, N3_AT_PART, 1, part_at));
    CHECK(open_fresh() == N3_OK);
    for (k = 0; k < READERS; k++) {
        row_of[k] = device_at + 16u + 4u * device->reader_hosts[k].part; /* bundle.md, 17: the head, then the rows */
    }
    memcpy(copy, bundle, bundle_len);
    copy[row_of[1] + 2] = copy[row_of[0] + 2]; /* both readers decide one output, and none the other */
    CHECK(refused_at(copy, N3_ERR_BUNDLE, N3_AT_WIRING, N3_NO_PART, device_at));
    CHECK(n3_device_open(unit.block, sizeof unit.block, bundle, bundle_len, &n3_cores, &unit.device,
                         &refusal) == N3_OK &&
          refusal.at == N3_AT_NONE && refusal.part == N3_NO_PART && refusal.offset == 0);
    device = unit.device;
}

/* A binding finds what it needs by asking, since it reads nothing inside the device: an input's or output's place, the
 * tick the bundle was built for, and in the report which outputs act. */
static void test_a_device_answers_what_a_binding_asks(void)
{
    uint8_t k;
    CHECK(open_fresh() == N3_OK);
    for (k = 0; k < INPUTS; k++) {
        CHECK(n3_device_input_index(device, input_names[k]) == k);
    }
    for (k = 0; k < OUTPUTS; k++) {
        CHECK(n3_device_output_index(device, output_names[k]) == k);
    }
    CHECK(n3_device_input_index(device, "sound") == N3_ERR_MISSING && n3_device_input_index(device, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_output_index(device, "night") == N3_ERR_MISSING);
    CHECK(n3_device_input_index(NULL, input_names[0]) == N3_ERR_ARGUMENT);
    CHECK(n3_device_tick_us(device) == device->tick_us && device->tick_us > 0 && n3_device_tick_us(NULL) == 0);
    wire();
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK);
    CHECK(n3_device_acting(device, &tick_acting) == N3_OK && tick_acting.outputs[0] == 0);
}

/* arithmetic.md, 16h (decisions 45 and 52): a reset pends with its day weight and is taken at the next tick, before
 * that source's press; a press that was a mistake says so in the report's learnt bits. */
static void test_a_reset_is_taken_at_the_next_tick_and_presses_say_what_changed(void)
{
    static n3_device_t blank;
    int handle;

    CHECK(open_fresh() == N3_OK);
    CHECK(n3_device_reset(&blank, 0, 3) == N3_ERR_STATE);
    CHECK(n3_device_reset(device, -1, 3) == N3_ERR_ARGUMENT);
    CHECK(n3_device_reset(device, FEEDBACK, 3) == N3_ERR_ARGUMENT);
    CHECK(n3_device_reset(device, 0, 0) == N3_ERR_ARGUMENT);
    wire();
    handle = n3_device_feedback(device, feedback_names[0]);
    CHECK(handle == 0);
    CHECK(n3_device_reset(device, handle, 3) == N3_OK);
    now_tick = 0;
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK && RESETS == 1 && PRESSES == 0 && LEARNT == 0);
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK && RESETS == 0);
    CHECK(n3_device_press(device, handle) == N3_OK);
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK && PRESSES == 1 && LEARNT == 1); /* it folded a mistake */
    CHECK(n3_device_press(device, handle) == N3_OK);
    CHECK(n3_device_reset(device, handle, 3) == N3_OK);
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK && RESETS == 1 && PRESSES == 1);
}

static int same_muted(const n3_device_t *a, const n3_device_t *b, uint8_t k)
{
    const size_t muted = (size_t)(a->readers[k].receiver.n_senders + 7u) / 8u;
    return memcmp(a->reader_states[k].muted, b->reader_states[k].muted, muted) == 0;
}

static int any_muted(const n3_device_t *d, uint8_t k)
{
    const size_t muted = (size_t)(d->readers[k].receiver.n_senders + 7u) / 8u;
    size_t b;
    for (b = 0; b < muted; b++) {
        if (d->reader_states[k].muted[b] != 0) {
            return 1;
        }
    }
    return 0;
}

static int none_muted(const n3_device_t *d, uint8_t k)
{
    return !any_muted(d, k);
}

static int same_readout(const n3_device_t *a, const n3_device_t *b, uint8_t k)
{
    const size_t weights = (size_t)a->readers[k].receiver.n_features * a->readers[k].receiver.n_classes *
                           sizeof(int32_t);
    return memcmp(a->reader_states[k].weights, b->reader_states[k].weights, weights) == 0 &&
           memcmp(a->reader_states[k].bias, b->reader_states[k].bias,
                  (size_t)a->readers[k].receiver.n_classes * sizeof(int32_t)) == 0;
}

/* The statistics of the `kept`-th reader of examples of two devices, every byte of them. */
static int same_statistics(const n3_device_t *a, const n3_device_t *b, uint8_t kept)
{
    const n3_examples_t *x = &a->examples[kept], *y = &b->examples[kept];
    uint8_t k;
    for (k = 0; k < a->n_readers && a->reader_hosts[k].kept != kept; k++) {
    }
    return k < a->n_readers && x->counted == y->counted && x->d == y->d &&
           memcmp(x->sum, y->sum, n3_examples_bytes(&a->readers[k])) == 0;
}

static void teach(int handle, size_t count)
{
    size_t k;
    for (k = 0; k < count; k++) {
        CHECK(n3_device_press(device, handle) == N3_OK);
        now_tick = k;
        CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK);
    }
}

/* A device opens with every reader as its bundle gives it and its statistics empty (arithmetic.md, 16i); a forget
 * (16h) pends like a reset and is taken at the next tick, before that source's reset and press: its output's reader
 * goes back to the readout its bundle gave it, and the statistics of a reader of examples empty. */
static void test_a_device_opens_empty_and_a_forget_goes_back_to_the_bundles_readout(void)
{
    static n3_device_t blank;
    unit_t *const other = &spare;
    n3_device_t *fresh;
    uint8_t k;
    int handle;

    CHECK(open_fresh() == N3_OK && open_on(other, bundle) == N3_OK);
    fresh = other->device;
    for (k = 0; k < READERS; k++) {
        CHECK(device->reader_hosts[k].kept == 255 ||
              (device->examples[device->reader_hosts[k].kept].count[0] == 0 &&
               device->examples[device->reader_hosts[k].kept].count[1] == 0 && device->examples[device->reader_hosts[k].kept].mark != 0));
    }
    k = device->outputs[device->feedback[0].output].reader;
    CHECK(n3_device_forget(&blank, 0) == N3_ERR_STATE);
    CHECK(n3_device_forget(device, -1) == N3_ERR_ARGUMENT);
    CHECK(n3_device_forget(device, FEEDBACK) == N3_ERR_ARGUMENT);
    wire();
    handle = n3_device_feedback(device, feedback_names[0]);
    teach(handle, 40);
    CHECK(!same_readout(device, fresh, k)); /* the presses taught it something */
    CHECK(n3_device_forget(device, handle) == N3_OK);
    CHECK(n3_device_reset(device, handle, 3) == N3_OK);
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK && FORGETS == 1 && RESETS == 1 && PRESSES == 0);
    CHECK(same_readout(device, fresh, k));
    if (device->reader_hosts[k].kept != 255) {
        CHECK(device->examples[device->reader_hosts[k].kept].count[0] == 0 &&
              device->examples[device->reader_hosts[k].kept].count[1] == 0);
    }
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK && FORGETS == 0);
}

/* --- a snapshot (arithmetic.md, 16i and 16k; decisions 67 and 69) ------------------------------------------------- */

static void put32(uint8_t *at, uint32_t value)
{
    memcpy(at, &value, 4u);
}

/* The digest of a snapshot recomputed after an edit, as a damaged one that a good digest hides. */
static void reseal(uint8_t *data, size_t len)
{
    n3_sha256(data, len - N3_DIGEST_BYTES, data + len - N3_DIGEST_BYTES);
}

/* The device in `u` opened afresh, lived through device_v1's first `ticks` ticks with its presses; the one under test. */
static void live_on(unit_t *u, size_t ticks)
{
    size_t k;
    CHECK(open_on(u, bundle) == N3_OK);
    device = u->device;
    wire();
    for (now_tick = 0; now_tick < ticks; now_tick++) {
        for (k = 0; k < FEEDBACK; k++) {
            if (presses[now_tick * FEEDBACK + k]) {
                CHECK(n3_device_press(device, (int)k) == N3_OK);
            }
        }
        CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK);
    }
}

static void live(size_t ticks)
{
    live_on(&unit, ticks);
}

static int same_health_record(const n3_health_view_t *a, const n3_health_view_t *b)
{
    return a->muted == b->muted && a->good_nights == b->good_nights && a->has_last == b->has_last &&
           a->last_worth == b->last_worth && a->has_baseline == b->has_baseline && a->baseline == b->baseline &&
           a->n_commissioned == b->n_commissioned &&
           memcmp(a->commissioned, b->commissioned, 4u * COMMISSIONING) == 0;
}

/* Both scopes are laid out as 16i says, probed, written and refused when the length is short or the scope another. */
static void test_a_snapshot_is_laid_out_as_16i_says(void)
{
    static n3_device_t blank;
    static uint8_t local[SNAPSHOT_MAX], copy[SNAPSHOT_MAX];
    size_t local_len = 0, copy_len = 0, probed = 0, sealed;
    uint8_t digest[N3_DIGEST_BYTES];

    live(TICKS);
    CHECK(n3_device_snapshot(&blank, N3_SNAPSHOT_LOCAL, local, sizeof local, &local_len) == N3_ERR_STATE);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_LOCAL, local, sizeof local, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_snapshot(device, 2, local, sizeof local, &probed) == N3_ERR_ARGUMENT); /* another scope */
    CHECK(n3_device_snapshot(device, 255, NULL, 0, &probed) == N3_ERR_ARGUMENT);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_LOCAL, NULL, 0, &probed) == N3_OK);
    CHECK(probed > N3_DEVICE_SNAPSHOT_HEAD && probed <= sizeof local);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_LOCAL, local, probed - 1, &local_len) == N3_ERR_ARGUMENT);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_LOCAL, local, sizeof local, &local_len) == N3_OK && local_len == probed);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_COPY, NULL, 0, &probed) == N3_OK);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_COPY, copy, probed - 1, &copy_len) == N3_ERR_ARGUMENT);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_COPY, copy, sizeof copy, &copy_len) == N3_OK && copy_len == probed);
    CHECK(local_len == copy_len + DAYS_BYTES); /* local is the copy and the days */

    CHECK(memcmp(local, "n3sn", 4) == 0 && local[4] == 2 && local[5] == N3_SNAPSHOT_LOCAL);
    CHECK(memcmp(copy, "n3sn", 4) == 0 && copy[4] == 2 && copy[5] == N3_SNAPSHOT_COPY);
    CHECK(local[6] == READERS && local[7] == VIEWS && copy[6] == READERS && copy[7] == VIEWS);
    CHECK(memcmp(local + 8, device->fingerprint, N3_DEVICE_FINGERPRINT) == 0);
    CHECK(n3_rd32(local + 12) == local_len - N3_DIGEST_BYTES && n3_rd32(copy + 12) == copy_len - N3_DIGEST_BYTES);
    sealed = copy_len - N3_DIGEST_BYTES; /* the readers' sections are the same bytes in both, the digest apart */
    CHECK(memcmp(local + N3_DEVICE_SNAPSHOT_HEAD, copy + N3_DEVICE_SNAPSHOT_HEAD, sealed - N3_DEVICE_SNAPSHOT_HEAD) == 0);
    n3_sha256(local, local_len - N3_DIGEST_BYTES, digest);
    CHECK(memcmp(digest, local + local_len - N3_DIGEST_BYTES, N3_DIGEST_BYTES) == 0);
    n3_sha256(copy, sealed, digest);
    CHECK(memcmp(digest, copy + sealed, N3_DIGEST_BYTES) == 0);
    /* the days, as 16k lays them out: the nights of commissioning, the place in the day, the nights run */
    CHECK(local[sealed] == 2 && memcmp(local + sealed + 1, "\0\0\0", 3) == 0);
    CHECK(n3_rd32(local + sealed + 4) == device->rhythm.day && n3_rd32(local + sealed + 8) == device->rhythm.nights);
}

/* The block a unit lives in, kept to see that a refused call left it as it was. */
static uint8_t kept_block[TEST_DEVICE_BYTES];

static void keep(const unit_t *u)
{
    memcpy(kept_block, u->block, sizeof u->block);
}

static int unchanged(const unit_t *u)
{
    return memcmp(kept_block, u->block, sizeof u->block) == 0;
}

/* The snapshot `data` refused by `d` with `status`, stopped at `at` (16i). */
static int load_refused_at(n3_device_t *d, const uint8_t *data, size_t len, int status, uint8_t at)
{
    n3_refusal_t refusal = {N3_REFUSAL_SIZES};
    return n3_device_load(d, data, len, &refusal) == status && refusal.at == at;
}

/* Taken back whole on another unit of the bundle, either scope; any damaged or cut byte is refused with the device
 * unchanged. */
static void test_what_a_device_learnt_travels_as_a_snapshot(void)
{
    static n3_device_t blank;
    unit_t *const other = &spare;
    static uint8_t data[2][SNAPSHOT_MAX], bad[SNAPSHOT_MAX], again[SNAPSHOT_MAX];
    n3_device_t *source;
    size_t len[2] = {0, 0}, again_len = 0, at;
    uint8_t scope, k;

    live(TICKS);
    teach(n3_device_feedback(device, feedback_names[0]), 40);
    teach(n3_device_feedback(device, feedback_names[1]), 40);
    source = device;
    for (scope = N3_SNAPSHOT_COPY; scope <= N3_SNAPSHOT_LOCAL; scope++) {
        CHECK(n3_device_snapshot(source, scope, data[scope], sizeof data[scope], &len[scope]) == N3_OK);
    }
    CHECK(open_on(other, bundle) == N3_OK);
    CHECK(n3_device_load(&blank, data[0], len[0], NULL) == N3_ERR_STATE);
    CHECK(n3_device_load(other->device, NULL, len[0], NULL) == N3_ERR_ARGUMENT);
    keep(other);
    for (scope = N3_SNAPSHOT_COPY; scope <= N3_SNAPSHOT_LOCAL; scope++) {
        for (at = 0; at < len[scope]; at += 1 + at / 3) {
            memcpy(bad, data[scope], len[scope]);
            bad[at] ^= 0x40u;
            CHECK(n3_device_load(other->device, bad, len[scope], NULL) == N3_ERR_BUNDLE);
        }
        CHECK(n3_device_load(other->device, data[scope], len[scope] - 1, NULL) == N3_ERR_BUNDLE);
        CHECK(n3_device_load(other->device, data[scope], len[scope] + 1, NULL) == N3_ERR_BUNDLE);
        CHECK(n3_device_load(other->device, data[scope], N3_DEVICE_SNAPSHOT_HEAD, NULL) == N3_ERR_BUNDLE);
        CHECK(n3_device_load(other->device, data[scope], 0, NULL) == N3_ERR_BUNDLE);
        CHECK(unchanged(other)); /* every refusal left the fresh unit as it was */
    }
    for (k = 0; k < READERS; k++) {
        CHECK(!same_readout(other->device, source, k));
    }
    CHECK(!same_statistics(other->device, source, 0) && !same_statistics(other->device, source, 1));

    for (scope = N3_SNAPSHOT_COPY; scope <= N3_SNAPSHOT_LOCAL; scope++) {
        CHECK(open_on(other, bundle) == N3_OK);
        CHECK(n3_device_load(other->device, data[scope], len[scope], NULL) == N3_OK);
        for (k = 0; k < READERS; k++) {
            CHECK(same_readout(other->device, source, k));
        }
        CHECK(same_statistics(other->device, source, 0) && same_statistics(other->device, source, 1));
        CHECK(n3_device_snapshot(other->device, scope, again, sizeof again, &again_len) == N3_OK);
        CHECK(again_len == len[scope] && memcmp(again, data[scope], len[scope]) == 0);
    }
}

/* A copy leaves the unit's own alone: it sets the readers and no days; a local snapshot sets the days too. */
static void test_a_copy_leaves_the_units_own_days_and_a_local_snapshot_sets_them(void)
{
    unit_t *const lived_unit = &spare;
    static uint8_t local[SNAPSHOT_MAX], copy[SNAPSHOT_MAX];
    size_t local_len = 0, copy_len = 0, k;
    n3_device_t *lived, *young;

    live_on(lived_unit, TICKS);
    lived = lived_unit->device;
    CHECK(n3_device_snapshot(lived, N3_SNAPSHOT_LOCAL, local, sizeof local, &local_len) == N3_OK);
    CHECK(n3_device_snapshot(lived, N3_SNAPSHOT_COPY, copy, sizeof copy, &copy_len) == N3_OK);
    live(200); /* a unit that lived less: its days are its own */
    young = device;
    CHECK(young->rhythm.nights == 0 && young->rhythm.day == 200);
    CHECK(n3_device_load(young, copy, copy_len, NULL) == N3_OK);
    CHECK(young->rhythm.nights == 0 && young->rhythm.day == 200 && young->health.nights == 0);
    for (k = 0; k < READERS; k++) {
        CHECK(same_readout(young, lived, (uint8_t)k) && none_muted(young, (uint8_t)k));
    }
    CHECK(n3_device_load(young, local, local_len, NULL) == N3_OK);
    CHECK(young->rhythm.nights == NIGHTS && young->rhythm.day == lived->rhythm.day && young->health.nights == NIGHTS);
    for (k = 0; k < READERS; k++) {
        CHECK(same_muted(young, lived, (uint8_t)k) && any_muted(lived, (uint8_t)k));
    }
}

/* Behind a good digest every field is still checked (16i): the head, a readout's rebasing and weights, the shape of a
 * reader's statistics; each refusal changes nothing. */
static void test_behind_a_good_digest_every_field_is_still_checked(void)
{
    unit_t *const fresh = &spare;
    static uint8_t data[SNAPSHOT_MAX], bad[SNAPSHOT_MAX];
    size_t len = 0, flag, statistics, features, classes;
    uint8_t scope;

    live(TICKS);
    CHECK(open_on(fresh, bundle) == N3_OK);
    keep(fresh);
    features = device->readers[0].receiver.n_features;
    classes = device->readers[0].receiver.n_classes;
    for (scope = N3_SNAPSHOT_COPY; scope <= N3_SNAPSHOT_LOCAL; scope++) {
        CHECK(n3_device_snapshot(device, scope, data, sizeof data, &len) == N3_OK);
        flag = N3_DEVICE_SNAPSHOT_HEAD + 4u * (features * classes + classes + 2u * features); /* rebasing started */
        statistics = flag + 4u;                                                              /* counted, classes, d */
#define REFUSED_AS(edit, status, at)                                                                                   \
    do {                                                                                                               \
        memcpy(bad, data, len);                                                                                        \
        edit;                                                                                                          \
        reseal(bad, len);                                                                                              \
        CHECK(load_refused_at(fresh->device, bad, len, (status), (at)));                                               \
    } while (0)
#define REFUSED(edit, at) REFUSED_AS(edit, N3_ERR_BUNDLE, at)
        REFUSED_AS(bad[4] = 1, N3_ERR_UNSUPPORTED, N3_AT_VERSION); /* a version this runtime does not read */
        REFUSED_AS(bad[4] = 3, N3_ERR_UNSUPPORTED, N3_AT_VERSION);
        memcpy(bad, data, len);
        bad[4] = 3; /* the same, not resealed: damage comes first */
        CHECK(load_refused_at(fresh->device, bad, len, N3_ERR_BUNDLE, N3_AT_SEAL));
        REFUSED(bad[5] = 2, N3_AT_SHAPE);                                     /* a scope that is neither */
        REFUSED(bad[5] = (uint8_t)(1 - scope), N3_AT_SHAPE);                  /* the other scope: its length is not */
        REFUSED(bad[6] = READERS + 1, N3_AT_SHAPE);                           /* the readers */
        REFUSED(bad[7] = 0, N3_AT_SHAPE);                                     /* health's views */
        REFUSED(bad[8] ^= 1u, N3_AT_FINGERPRINT);                            /* the bundle's fingerprint */
        REFUSED(put32(bad + 12, (uint32_t)len), N3_AT_SEAL);               /* the length it states */
        REFUSED(bad[flag] = 2, N3_AT_READER);                                 /* rebasing started: 0 or 1 */
        REFUSED(bad[flag + 1] = 1, N3_AT_READER);                             /* the zeros after it */
        REFUSED(put32(bad + N3_DEVICE_SNAPSHOT_HEAD, (uint32_t)(1 << 23)), N3_AT_READER); /* a weight beyond W_MAX */
        REFUSED(put32(bad + flag - 4u * features, 0x7FFFFFFFu), N3_AT_READER); /* a deviation beyond its bound */
        REFUSED(put32(bad + flag - 8u * features, 0x7FFFFFFFu), N3_AT_READER); /* a mean beyond the range of z */
        REFUSED(bad[statistics + 1] = (uint8_t)(classes + 1u), N3_AT_READER);  /* the classes of a reader of examples */
        REFUSED(bad[statistics + 2] ^= 1u, N3_AT_READER);                      /* its d */
#undef REFUSED
#undef REFUSED_AS
        CHECK(unchanged(fresh));
    }
}

/* A refused snapshot says where it stopped (16i): what was checked, the reader's part and the byte where that starts,
 * with the device unchanged; a snapshot taken, nothing. */
static void test_a_refused_snapshot_says_where_it_stopped(void)
{
    unit_t *const fresh = &spare;
    static n3_device_t blank;
    static uint8_t data[SNAPSHOT_MAX], bad[SNAPSHOT_MAX];
    n3_refusal_t refusal = {N3_REFUSAL_SIZES}, short_record;
    size_t len = 0;

    live(TICKS);
    CHECK(open_on(fresh, bundle) == N3_OK);
    keep(fresh);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_COPY, data, sizeof data, &len) == N3_OK);
    memset(&short_record, 0xAB, sizeof short_record);
    short_record.refusal_bytes = sizeof short_record - 1;
    CHECK(n3_device_load(fresh->device, data, len, &short_record) == N3_ERR_ARGUMENT && short_record.at == 0xAB);
    CHECK(n3_device_load(NULL, data, len, &refusal) == N3_ERR_ARGUMENT && refusal.at == N3_AT_CALL);
    CHECK(n3_device_load(&blank, data, len, &refusal) == N3_ERR_STATE && refusal.at == N3_AT_CALL);
    CHECK(n3_device_load(fresh->device, NULL, len, &refusal) == N3_ERR_ARGUMENT && refusal.at == N3_AT_CALL);
    memcpy(bad, data, len);
    bad[len - 1] ^= 1u; /* the digest */
    CHECK(n3_device_load(fresh->device, bad, len, &refusal) == N3_ERR_BUNDLE && refusal.at == N3_AT_SEAL &&
          refusal.offset == 0 && refusal.part == N3_NO_PART);
    bad[len - 1] ^= 1u;
    bad[4] = 3;
    reseal(bad, len);
    CHECK(n3_device_load(fresh->device, bad, len, &refusal) == N3_ERR_UNSUPPORTED && refusal.at == N3_AT_VERSION &&
          refusal.offset == 4);
    memcpy(bad, data, len);
    bad[8] ^= 1u;
    bad[5] = 2; /* another bundle's is said first */
    reseal(bad, len);
    CHECK(n3_device_load(fresh->device, bad, len, &refusal) == N3_ERR_BUNDLE && refusal.at == N3_AT_FINGERPRINT &&
          refusal.offset == 8);
    memcpy(bad, data, len);
    bad[5] = 2;
    reseal(bad, len);
    CHECK(n3_device_load(fresh->device, bad, len, &refusal) == N3_ERR_BUNDLE && refusal.at == N3_AT_SHAPE &&
          refusal.offset == 5);
    memcpy(bad, data, len);
    put32(bad + N3_DEVICE_SNAPSHOT_HEAD, (uint32_t)(1 << 23)); /* the first reader's first weight */
    reseal(bad, len);
    CHECK(n3_device_load(fresh->device, bad, len, &refusal) == N3_ERR_BUNDLE && refusal.at == N3_AT_READER &&
          refusal.part == fresh->device->reader_hosts[0].part && refusal.offset == N3_DEVICE_SNAPSHOT_HEAD);
    CHECK(unchanged(fresh));
    CHECK(n3_device_load(fresh->device, data, len, &refusal) == N3_OK && refusal.at == N3_AT_NONE &&
          refusal.part == N3_NO_PART && refusal.offset == 0);
}

/* Statistics beyond what folds and resets give, behind a good digest: refused; at the bounds: taken (16i). */
static void test_statistics_beyond_their_bounds_are_refused_and_at_them_taken(void)
{
    unit_t *const target = &spare;
    static uint8_t data[SNAPSHOT_MAX], kept_memory[SNAPSHOT_MAX];
    size_t len = 0;
    n3_device_t *source;
    n3_examples_t *first, kept;

    live(TICKS);
    source = device;
    first = &source->examples[0];
    CHECK(open_on(target, bundle) == N3_OK);
    keep(target);
    kept = *first;
    memcpy(kept_memory, first->sum, n3_examples_bytes(&source->readers[0]));
#define ONE_REFUSED(edit)                                                                                              \
    do {                                                                                                               \
        edit;                                                                                                          \
        CHECK(n3_device_snapshot(source, N3_SNAPSHOT_COPY, data, sizeof data, &len) == N3_OK);                         \
        CHECK(n3_device_load(target->device, data, len, NULL) == N3_ERR_BUNDLE);                                             \
        CHECK(unchanged(target));                                                                                      \
        *first = kept;                                                                                                 \
        memcpy(first->sum, kept_memory, n3_examples_bytes(&source->readers[0]));                                        \
    } while (0)
    {
        const size_t pairs = (size_t)first->d * (first->d + 1u) / 2u;
        ONE_REFUSED(first->counted = 2);
        ONE_REFUSED(first->count[0] = 0x80000000u); /* beyond N_MAX */
        ONE_REFUSED(first->sum[1] = 512 * ((int64_t)first->count[0] + 2) + 1);
        ONE_REFUSED(first->gram[pairs + 2] = -(262144 * ((int64_t)first->count[1] + 2) + 1));
        ONE_REFUSED(first->gram[0] = -1); /* a square's sum below 0 */
        first->sum[1] = -512 * ((int64_t)first->count[0] + 2); /* at the bound: taken back */
        CHECK(n3_device_snapshot(source, N3_SNAPSHOT_COPY, data, sizeof data, &len) == N3_OK);
        CHECK(n3_device_load(target->device, data, len, NULL) == N3_OK && target->device->examples[0].sum[1] == first->sum[1]);
    }
#undef ONE_REFUSED
}

/* arithmetic.md, 16k: the place in the day, the nights run and health's record go out in a local snapshot and come
 * back on a device of the same bundle, re-muting in its readers the views health had muted; the day's sums start
 * empty. */
static void test_the_days_come_back_after_a_restart(void)
{
    static n3_device_t blank;
    unit_t *const restored_unit = &spare;
    static uint8_t saved[SNAPSHOT_MAX], copy[SNAPSHOT_MAX];
    size_t len = 0, copy_len = 0, k, ticks, days;
    uint8_t muted = 0;
    n3_device_t *restored;

    live(TICKS); /* the third night has just muted the lamp's two views */
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_LOCAL, saved, sizeof saved, &len) == N3_OK);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_COPY, copy, sizeof copy, &copy_len) == N3_OK);
    CHECK(device->rhythm.day == 1 && device->rhythm.nights == NIGHTS);
    days = len - copy_len; /* two nights of commissioning */
    CHECK(days == DAYS_BYTES);
    for (k = 0; k < VIEWS; k++) {
        muted = (uint8_t)(muted + saved[len - N3_DIGEST_BYTES - days + N3_DEVICE_DAYS_HEAD +
                                        k * N3_DEVICE_DAYS_VIEW(COMMISSIONING)]);
    }
    CHECK(muted == 2);

    CHECK(open_on(restored_unit, bundle) == N3_OK);
    restored = restored_unit->device;
    CHECK(n3_device_load(restored, saved, len, NULL) == N3_OK);
    CHECK(restored->rhythm.day == device->rhythm.day && restored->rhythm.nights == NIGHTS);
    CHECK(restored->rhythm.ticks == 0); /* a new life */
    wire_inputs(restored);
    CHECK(restored->health.nights == NIGHTS && restored->health.views[0].has_prev == 0);
    for (k = 0; k < VIEWS; k++) {
        CHECK(same_health_record(&restored->health.views[k], &device->health.views[k]));
        CHECK(restored->health.views[k].half[0].n == 0 && restored->health.views[k].half[1].n == 0);
    }
    for (k = 0; k < READERS; k++) {
        CHECK(same_muted(restored, device, (uint8_t)k) && any_muted(device, (uint8_t)k));
    }

    /* Both now live the same ticks: the next night falls on the same tick, with the baseline the commissioning set. */
    for (now_tick = 0, ticks = 0; now_tick < DAY; now_tick++) {
        n3_device_report_t other;
        CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK && n3_device_tick(restored, &other, sizeof other) == N3_OK);
        CHECK(tick.night == other.night);
        if (other.night) {
            ticks = now_tick;
            n3_health_report_t other_health;
            CHECK(n3_device_health(restored, &other_health) == N3_OK && n3_device_health(device, &tick_health) == N3_OK);
            for (k = 0; k < VIEWS; k++) {
                CHECK(other_health.views[k].baseline == tick_health.views[k].baseline);
                CHECK(other_health.views[k].baseline != N3_HEALTH_NONE);
            }
        }
    }
    CHECK(ticks == DAY - 1);

    /* Taken back on a device that lived: it becomes what the bytes say, its readers unmuted. */
    CHECK(open_on(restored_unit, bundle) == N3_OK);
    restored = restored_unit->device;
    CHECK(n3_device_snapshot(restored, N3_SNAPSHOT_LOCAL, saved, sizeof saved, &len) == N3_OK);
    CHECK(n3_device_load(device, saved, len, NULL) == N3_OK);
    CHECK(device->rhythm.day == 0 && device->rhythm.nights == 0 && device->health.nights == 0);
    for (k = 0; k < READERS; k++) {
        CHECK(none_muted(device, (uint8_t)k));
    }
    CHECK(n3_device_load(&blank, saved, len, NULL) == N3_ERR_STATE);
}

/* arithmetic.md, 16k: a local snapshot whose days health cannot give is refused behind a good digest, and changes
 * nothing; a place of a day or more is kept, its night run at the next tick. */
static void test_days_that_cannot_be_the_devices_are_refused(void)
{
    unit_t *const restored_unit = &spare;
    static uint8_t saved[SNAPSHOT_MAX], bad[SNAPSHOT_MAX];
    size_t len = 0, base, first, third;
    uint32_t day;
    n3_device_t *restored;

    live(TICKS);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_LOCAL, saved, sizeof saved, &len) == N3_OK);
    base = len - N3_DIGEST_BYTES - DAYS_BYTES; /* the days start here; the first view (a window view, not muted) */
    first = base + N3_DEVICE_DAYS_HEAD;        /* and the third (a muted lamp view) */
    third = first + 2 * N3_DEVICE_DAYS_VIEW(COMMISSIONING);
    CHECK(open_on(restored_unit, bundle) == N3_OK);
    restored = restored_unit->device;
    keep(restored_unit);
#define REFUSED(edit)                                                                                                  \
    do {                                                                                                               \
        memcpy(bad, saved, len);                                                                                       \
        edit;                                                                                                          \
        reseal(bad, len);                                                                                              \
        CHECK(load_refused_at(restored, bad, len, N3_ERR_BUNDLE, N3_AT_DAYS));                                         \
    } while (0)
    REFUSED(bad[base] = 3);                                    /* nights of commissioning that are not the device's */
    REFUSED(bad[base + 1] = 1);                                /* the zeros after it */
    REFUSED(bad[first] = 2);                                   /* a mark neither 0 nor 1 */
    REFUSED(bad[first + 1] = 1);                               /* good nights on a view not muted */
    REFUSED(bad[third + 1] = 2);                               /* two good nights reinstate: never kept */
    REFUSED(bad[first + 2] = 0);                               /* a last worth not known, yet given */
    REFUSED(bad[first + 3] = 0);                               /* a baseline not known, yet given */
    REFUSED(bad[first + 4] = 3);                               /* more worths recorded than nights of commissioning */
    REFUSED(bad[first + 5] = 1);                               /* reserved */
    REFUSED(put32(bad + first + 8, 65537u));                   /* a last worth beyond 2^16 */
    REFUSED(put32(bad + first + 12, 0xFFFFFFFFu));             /* a baseline below 0 */
    REFUSED(put32(bad + first + 16, 70000u));                  /* a recorded worth beyond 2^16 */
    REFUSED(bad[first + 4] = 1);                               /* a worth past those recorded */
    REFUSED(put32(bad + base + 8, 1u));                        /* two worths recorded and a baseline after one night */
#undef REFUSED
    CHECK(unchanged(restored_unit));

    memcpy(bad, saved, len); /* a gap of skipped ticks not followed by a tick yet */
    day = 2u * DAY + 5u;
    put32(bad + base + 4, day);
    reseal(bad, len);
    CHECK(n3_device_load(restored, bad, len, NULL) == N3_OK && restored->rhythm.day == day);
    wire_inputs(restored);
    now_tick = 0;
    CHECK(n3_device_tick(restored, &tick, sizeof tick) == N3_OK && tick.night == 1 && restored->rhythm.nights == NIGHTS + 1);
    CHECK(n3_device_tick(restored, &tick, sizeof tick) == N3_OK && tick.night == 1 && restored->rhythm.day == 7);
}

/* --- device_label_v1: sources that name their class (decision 63) ------------------------------------------------- */

static int open_label(const uint8_t *data)
{
    return open_on(&unit, data);
}

/* Where a feedback source's entry says what its press names (bundle.md, 17): the byte after its output's index. */
static size_t named_at(const uint8_t *data, size_t len, const char *name)
{
    const size_t n = strlen(name);
    size_t at;
    for (at = 0; at + N3_DEVICE_NAME_BYTES + 1 < len; at++) {
        if (memcmp(data + at, name, n) == 0 && data[at + n] == 0) {
            return at + N3_DEVICE_NAME_BYTES + 1;
        }
    }
    return 0;
}

static void test_a_press_names_only_a_class_its_reader_has(void)
{
    static uint32_t copy[sizeof bundle_words / 4];
    uint8_t *data = (uint8_t *)copy;
    const size_t dark = named_at(bundle, bundle_len, "button-dark");
    const size_t wrong = named_at(bundle, bundle_len, "button-1");

    CHECK(dark != 0 && bundle[dark] == 1); /* class 0, as c + 1 */
    CHECK(wrong != 0 && bundle[wrong] == 0);
    memcpy(copy, bundle_words, sizeof copy);
    data[dark] = 0; /* "wrong" to an output of three classes */
    CHECK(open_label(data) == N3_ERR_BUNDLE);
    data[dark] = 4; /* a fourth class */
    CHECK(open_label(data) == N3_ERR_BUNDLE);
    data[dark] = 3;
    CHECK(open_label(data) == N3_OK);
    data[wrong] = 3; /* a third class of night-light's two */
    CHECK(open_label(data) == N3_ERR_BUNDLE);
    data[wrong] = 2;
    CHECK(open_label(data) == N3_OK);
}

/* bundle.md, 17: no source is later than its reader keeps moments for; device_label_v1's readers keep none. */
static void test_a_source_is_no_later_than_its_reader_keeps(void)
{
    static uint32_t copy[sizeof bundle_words / 4];
    uint8_t *late = (uint8_t *)copy + named_at(bundle, bundle_len, "button-1") + 2;
    memcpy(copy, bundle_words, sizeof copy);
    CHECK(late[-1] == N3_FEEDBACK_PRESS && *late == 0);
    CHECK(open_label((uint8_t *)copy) == N3_OK);
    *late = 1;
    CHECK(open_label((uint8_t *)copy) == N3_ERR_BUNDLE);
}

static void test_a_sampler_clamps_its_readings(void)
{
    static const uint8_t table[4] = {10, 20, 30, 40};
    const n3_sampler_t sampler = {-2, 4, table};
    n3_sampler_t opened;
    CHECK(n3_sample(&sampler, -2) == 10 && n3_sample(&sampler, 1) == 40);
    CHECK(n3_sample(&sampler, -100) == 10 && n3_sample(&sampler, 100000) == 40);
    CHECK(n3_sample(NULL, 0) == 0);
    CHECK(n3_sampler_open(NULL, bundle, bundle_len) == N3_ERR_ARGUMENT);
    CHECK(n3_sampler_open(&opened, bundle, bundle_len) == N3_ERR_MISSING); /* a device bundle is no view */
}

/* A sender's counters: trace ids wrap at 16 bits while its ticks count on; every message takes a sequence number, only
 * counted ones add to its card's count (protocol.md, section 5). */
static void test_a_senders_counters_wrap_and_count_its_transmissions(void)
{
    n3_counters_t counters = {65535u, 65535u, 0u};
    n3_now_t at = {65535u, 0u, 0u, 0u};
    CHECK(n3_counters_at(&counters, &at) == 65535u);
    at.tick = 65536u;
    CHECK(n3_counters_at(&counters, &at) == 0u && counters.ticks == 65537u);
    CHECK(n3_counters_transmitted(&counters, 1) == 65535u);
    CHECK(n3_counters_transmitted(&counters, 0) == 0u);
    CHECK(n3_counters_transmitted(&counters, 1) == 1u);
    CHECK(counters.sent == 2u && counters.sequence == 2u);
}

/* --- the block a device lives in (deployment.md, "A device's block"; decision 68) -------------------------------- */

#define FILL 0x5A

/* arithmetic.md, 16h: each reader's memory has a radio frame for a sender of another device, none for a view of its own. */
static void check_room_for_what_is_heard(const n3_device_t *d, size_t heard)
{
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        const size_t own = d->readers[k].receiver.n_senders - heard;
        CHECK(own > 0);
        CHECK(d->reader_hosts[k].state_bytes == n3_reader_state_bytes(&d->readers[k]) - own * N3_RADIO_FRAME_BYTES);
    }
}

/* What a bundle needs is what open takes: a block one byte short is refused with nothing written, a misaligned one is
 * refused, one exactly as long opens and writes no byte beyond it, and a longer one is fine. */
static void test_a_device_lives_in_the_block_its_bundle_needs(void)
{
    unit_t *const block = &spare;
    static uint32_t damaged_words[8192];
    uint8_t *damaged = (uint8_t *)damaged_words, *bytes = (uint8_t *)block->block;
    n3_device_t *opened = NULL;
    size_t need = 0, k;

    CHECK(n3_device_needs(NULL, bundle_len, &n3_cores, &need, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_needs(bundle, bundle_len, NULL, &need, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_needs(bundle, bundle_len, &n3_cores, NULL, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_needs(bundle, bundle_len, &n3_cores, &need, NULL) == N3_OK);
    CHECK(need >= sizeof(struct n3_device) && need % 8 == 0 && need < sizeof block->block);

    memset(block->block, FILL, sizeof block->block);
    CHECK(n3_device_open(block->block, need - 1, bundle, bundle_len, &n3_cores, &opened, NULL) == N3_ERR_BUFFER);
    CHECK(n3_device_open(block->block, 0, bundle, bundle_len, &n3_cores, &opened, NULL) == N3_ERR_BUFFER);
    CHECK(n3_device_open(bytes + 1, need, bundle, bundle_len, &n3_cores, &opened, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_open(bytes + 4, need, bundle, bundle_len, &n3_cores, &opened, NULL) == N3_ERR_ARGUMENT);
    CHECK(opened == NULL);
    for (k = 0; k < sizeof block->block; k++) {
        CHECK(bytes[k] == FILL); /* none of the refusals wrote anything */
        if (bytes[k] != FILL) {
            break;
        }
    }

    CHECK(n3_device_open(block->block, need, bundle, bundle_len, &n3_cores, &opened, NULL) == N3_OK);
    CHECK(opened == (n3_device_t *)(void *)block->block);
    check_room_for_what_is_heard(opened, 0);
    for (k = need; k < sizeof block->block; k++) {
        CHECK(bytes[k] == FILL); /* nothing beyond what needs said */
        if (bytes[k] != FILL) {
            break;
        }
    }
    wire_inputs(opened);
    now_tick = 0;
    CHECK(n3_device_tick(opened, &tick, sizeof tick) == N3_OK);

    memset(block->block, FILL, sizeof block->block);
    CHECK(n3_device_open(block->block, sizeof block->block, bundle, bundle_len, &n3_cores, &opened, NULL) == N3_OK);
    CHECK(opened->mark == N3_DEVICE_MARK);

    memcpy(damaged, bundle, bundle_len);
    damaged[0] ^= 0xFF;
    need = 77;
    CHECK(n3_device_needs(damaged, bundle_len, &n3_cores, &need, NULL) == N3_ERR_BUNDLE && need == 77);
    memset(block->block, FILL, sizeof block->block);
    CHECK(n3_device_open(block->block, sizeof block->block, damaged, bundle_len, &n3_cores, &opened, NULL) ==
          N3_ERR_BUNDLE);
    CHECK(bytes[0] == FILL && bytes[sizeof block->block - 1] == FILL);
}

/* `bundle` without the parts of the lamp's views (the third and fourth), into `out`: its readers still name them, as a
 * reader names a view of another device. The new length. */
static size_t without_the_lamps_views(uint8_t *out)
{
    const uint16_t sections = n3_rd16(bundle + 6);
    size_t at = 8, end = 8;
    uint16_t s, kept = 0, part = 0;
    memcpy(out, bundle, 8);
    for (s = 0; s < sections; s++) {
        const uint16_t tag = n3_rd16(bundle + at);
        const size_t whole = 8u + ((n3_rd32(bundle + at + 4) + 3u) & ~3u);
        const int is_part = tag >= N3_TAG_PART;
        const uint16_t k = (uint16_t)(tag - N3_TAG_PART);
        if (!is_part || (k != 2 && k != 3)) {
            memcpy(out + end, bundle + at, whole);
            if (is_part) {
                out[end] = (uint8_t)(N3_TAG_PART + part++);
            }
            if (tag == N3_TAG_DEVICE) {
                uint8_t *payload = out + end + 8;
                const size_t parts = payload[1], rows = 16u + 2u * 4u; /* the head, then the two rows before them */
                payload[1] = (uint8_t)(parts - 2u);
                memmove(payload + rows, payload + rows + 2u * 4u, whole - 8u - rows - 2u * 4u);
                put32(out + end + 4, n3_rd32(bundle + at + 4) - 8u);
                end -= 8u;
            }
            end += whole;
            kept++;
        }
        at += whole;
    }
    out[6] = (uint8_t)kept;
    return end;
}

typedef struct {
    uint8_t bytes[N3_RADIO_FRAME_BYTES + 1];
    size_t len;
} message_t;

/* The first message `sender` sends in the whole device's first ticks; the device's id gives its heartbeat. */
static message_t first_sent(uint8_t sender)
{
    message_t m;
    uint16_t k;
    memset(&m, 0, sizeof m);
    live_on(&unit, 0);
    for (now_tick = 0; now_tick < 200 && m.len == 0; now_tick++) {
        CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK);
        for (k = 0; k < tick.n_frames && m.len == 0; k++) {
            if (tick.frames[k][0] == sender) {
                m.len = tick.frame_len[k];
                memcpy(m.bytes, tick.frames[k], m.len);
            }
        }
    }
    CHECK(m.len != 0);
    return m;
}

static int hear(const message_t *m)
{
    return n3_device_hear(spare.device, m->bytes, m->len);
}

/* The senders the first reader of the device in `spare` used, one tick on. */
static int used_after_a_tick(void)
{
    CHECK(n3_device_tick(spare.device, &tick, sizeof tick) == N3_OK);
    now_tick++;
    return tick.readers[0].used;
}

/* arithmetic.md, 16h: radio messages another device sent, heard at the next tick and kept as any sender's. */
static void test_a_device_hears_what_another_device_sent(void)
{
    static uint32_t words[sizeof bundle_words / 4];
    static n3_device_t blank;
    uint8_t *data = (uint8_t *)words;
    const size_t len = without_the_lamps_views(data);
    const message_t own = first_sent(2), quick = first_sent(4), slow = first_sent(5), beat = first_sent(1);
    message_t newer = quick;
    size_t silent;

    CHECK(n3_device_open(spare.block, sizeof spare.block, data, len, &n3_cores, &spare.device, NULL) == N3_OK);
    wire_inputs(spare.device);
    CHECK(spare.device->n_remote == 2 && spare.device->n_views == 2);
    check_room_for_what_is_heard(spare.device, 2);

    CHECK(n3_device_hear(NULL, quick.bytes, quick.len) == N3_ERR_ARGUMENT);
    CHECK(n3_device_hear(spare.device, NULL, quick.len) == N3_ERR_ARGUMENT);
    CHECK(n3_device_hear(&blank, quick.bytes, quick.len) == N3_ERR_STATE);
    CHECK(n3_device_hear(spare.device, quick.bytes, 5) == N3_ERR_MESSAGE);
    CHECK(n3_device_hear(spare.device, quick.bytes, N3_RADIO_FRAME_BYTES + 1u) == N3_ERR_MESSAGE);
    newer.bytes[4] = 1; /* a protocol version this runtime does not read (decision 85) */
    CHECK(hear(&newer) == N3_ERR_UNSUPPORTED);
    CHECK(hear(&own) == N3_ERR_IGNORED); /* a view it hosts */

    now_tick = 0;
    CHECK(used_after_a_tick() == 2);
    CHECK(hear(&quick) == N3_OK && hear(&slow) == N3_OK);
    CHECK(used_after_a_tick() == 4);
    for (silent = 0; silent < 200 && used_after_a_tick() == 4; silent++) {
    }
    CHECK(silent < 200 && tick.readers[0].used == 2); /* the other device fell silent */
    CHECK(hear(&beat) == N3_OK);                      /* its heartbeat: both are alive, their codes kept */
    CHECK(used_after_a_tick() == 4);
}

/* A device is laid out from its own bundle: the sets' devices need what their parts are, not a common size. */
static size_t need_v1;

static size_t needs_now(void)
{
    size_t need = 0;
    CHECK(n3_device_needs(bundle, bundle_len, &n3_cores, &need, NULL) == N3_OK);
    return need;
}

#ifdef N3_DEVICE_GUARDS
/* A guard damaged in one byte stops the next call of any kind with abort(), in a build that places guards: each guard,
 * its first byte and its last, in a child process. */
static int call_after_damage(unit_t *u, size_t at)
{
    const pid_t child = fork();
    int status = 0;
    if (child == 0) {
        ((uint8_t *)u->block)[at] ^= 0xFF;
        (void)n3_device_feedback(u->device, "button-1");
        _exit(0);
    }
    return waitpid(child, &status, 0) == child && WIFSIGNALED(status) && WTERMSIG(status) == SIGABRT;
}

static void test_a_damaged_guard_stops_the_next_call(void)
{
    unit_t *const guarded = &spare;
    size_t k, last = 0, need = needs_now();
    CHECK(open_on(guarded, bundle) == N3_OK);
    CHECK(guarded->device->n_guards >= 8); /* a guard after the device, each array, each reader's statistics and the rest */
    for (k = 0; k < guarded->device->n_guards; k++) {
        const size_t at = guarded->device->guard_at[k];
        size_t b;
        for (b = 0; b < N3_GUARD_BYTES; b++) {
            CHECK(((uint8_t *)guarded->block)[at + b] == N3_GUARD_BYTE);
        }
        CHECK(call_after_damage(guarded, at) && call_after_damage(guarded, at + N3_GUARD_BYTES - 1));
        CHECK(k == 0 || at >= last + N3_GUARD_BYTES); /* in order, none touching the one before */
        last = at;
    }
    CHECK(last + N3_GUARD_BYTES == need); /* a guard after the last region, counted in what needs says */
    CHECK(n3_device_feedback(guarded->device, "button-1") == 0); /* undamaged: the call returns */
}
#endif

/* The day mute grows the block by each view's two halves over the night (arithmetic.md, 16g). */
static void test_a_day_bundle_needs_more_than_night_by_each_views_two_halves(const char *root)
{
    static uint32_t day_words[8192];
    const uint8_t *day_bundle = (const uint8_t *)day_words;
    size_t day_len, need_night = 0, need_day = 0;
    day_len = load_bundle(root, "device_day_v1", "device.n3b", day_words, sizeof day_words);
    CHECK(n3_device_needs(bundle, bundle_len, &n3_cores, &need_night, NULL) == N3_OK);
    CHECK(n3_device_needs(day_bundle, day_len, &n3_cores, &need_day, NULL) == N3_OK);
    CHECK(need_day > need_night);
}

/* The DEVICE section's mute (bundle.md, 17): above two, or without health, is refused as any other refusal there. */
static void test_a_mute_is_refused_above_two_and_without_health(void)
{
    static uint32_t copy[sizeof bundle_words / 4];
    uint8_t *data = (uint8_t *)copy;
    const uint8_t *head;
    size_t head_len;
    CHECK(n3_bundle_section(bundle, bundle_len, (uint16_t)N3_TAG_DEVICE, &head, &head_len) == N3_OK);
    {
        const size_t at = (size_t)(head - bundle);
        unit_t *const m = &spare;
        memcpy(copy, bundle_words, sizeof copy);
        CHECK(data[at + 6] == N3_HEALTH_MUTE_NIGHT && data[at + 7] == 0);
        CHECK(open_on(m, data) == N3_OK && m->device->mute == N3_HEALTH_MUTE_NIGHT);
        data[at + 6] = N3_HEALTH_MUTE_DAY + 1;
        CHECK(open_on(m, data) == N3_ERR_BUNDLE);
        data[at + 6] = N3_HEALTH_MUTE_DAY;
        CHECK(open_on(m, data) == N3_OK); /* within the day behaves at night as at night in this stage */
        data[at + 5] = 0;
        CHECK(open_on(m, data) == N3_ERR_BUNDLE);
        data[at + 5] = 2;
        data[at + 7] = 1;
        CHECK(open_on(m, data) == N3_ERR_BUNDLE);
    }
}

/* A frame input through the device (arithmetic.md, 16h; decision 71): its shape by the query, the wiring that
 * refuses the wrong kind, and the block it grows by the frame's bytes rounded as the layout rounds. */
static void test_a_frame_is_asked_by_index_and_wired_by_kind(const char *root)
{
    unit_t *const frame_unit = &spare;
    static uint32_t frame_words[8192];
    size_t frame_len = load_bundle(root, "device_frame_v1", "device.n3b", frame_words, sizeof frame_words);
    n3_device_t *frame_device, *opened = NULL;
    uint16_t shape[3];
    size_t need_frame = 0, need_check = 0;
    CHECK(n3_device_needs((const uint8_t *)frame_words, frame_len, &n3_cores, &need_frame, NULL) == N3_OK);
    CHECK(n3_device_needs(bundle, bundle_len, &n3_cores, &need_check, NULL) == N3_OK);
    CHECK(need_frame >= 192u && need_frame % 8u == 0);
    CHECK(n3_device_open(frame_unit->block, sizeof frame_unit->block, (const uint8_t *)frame_words, frame_len,
                         &n3_cores, &opened, NULL) == N3_OK);
    frame_device = opened;
    CHECK(n3_device_input_shape(frame_device, 0, shape) == 1 && shape[0] == 8 && shape[1] == 8 && shape[2] == 3);
    CHECK(n3_device_input_shape(frame_device, 1, shape) == 0 && shape[0] == 1 && shape[1] == 1 && shape[2] == 1);
    CHECK(n3_device_input_shape(frame_device, 2, shape) == N3_ERR_ARGUMENT);
    CHECK(n3_device_input_shape(frame_device, 0, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_input_shape(NULL, 0, shape) == N3_ERR_ARGUMENT);
    CHECK(n3_device_frame(frame_device, "light", fill_given, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_input(frame_device, "camera", read_given, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_frame(frame_device, "sound", fill_given, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_frame(frame_device, "camera", NULL, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_tick(frame_device, &tick, sizeof tick) == N3_ERR_STATE);
}

/* On device_large_v1's device as its replay leaves it (arithmetic.md, 11): the view of 512 units sends nothing, and each
 * heartbeat carries its card. */
static void test_a_view_no_frame_carries_is_on_the_radio_by_its_card_alone(void)
{
    const uint8_t id = device->views[0].sender_id;
    size_t f;
    int t, cards = 0;
    CHECK(device->views[0].units == 512 && !device->views[0].fits_frame && device->views[1].fits_frame);
    for (t = 0; t < 2 * device->rhythm.heartbeat_ticks + 2; t++) {
        CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK && tick.views[0].sent == 0);
        for (f = 0; f < tick.n_frames; f++) {
            CHECK(tick.frames[f][0] != id);
            if (tick.frames[f][5] == N3_KIND_HEARTBEAT) {
                CHECK(tick.frames[f][9] == id && memcmp(tick.frames[f] + 11, tick.views[0].card, N3_CARD_BYTES) == 0);
                cards++;
            }
        }
    }
    CHECK(cards >= 2 && device->view_states[0].counters.sequence == 0 && device->view_states[0].counters.sent == 0);
}

/* A short report size is refused with nothing changed and no tick taken (16h, decision 75); a larger one gets
 * every known field and zeros beyond. The experimental reads give the last tick's acting, health and window. */
static void test_a_short_report_is_refused_and_the_experimental_parts_are_read_after_the_tick(void)
{
    static uint8_t wide[sizeof tick + 16];
    n3_device_acting_report_t acting;
    n3_health_report_t health;
    n3_health_window_t window;
    int handle;
    CHECK(open_fresh() == N3_OK);
    wire();
    now_tick = 0;
    handle = n3_device_feedback(device, feedback_names[0]);
    CHECK(handle == 0 && n3_device_press(device, handle) == N3_OK);
    CHECK(n3_device_tick(device, &tick, sizeof tick - 1) == N3_ERR_ARGUMENT);
    CHECK(n3_device_tick(device, &tick, 0) == N3_ERR_ARGUMENT);
    CHECK(device->rhythm.ticks == 0); /* no tick was taken, and the press still pends */
    memset(wide, 0xFF, sizeof wide);
    CHECK(n3_device_tick(device, (n3_device_report_t *)wide, sizeof wide) == N3_OK);
    CHECK(((n3_device_report_t *)wide)->feedback[0] == N3_TOOK_PRESS && device->rhythm.ticks == 1);
    CHECK(wide[sizeof tick] == 0 && wide[sizeof wide - 1] == 0); /* zeros beyond the known fields */
    CHECK(n3_device_acting(device, &acting) == N3_OK && acting.outputs[0] == 0 && acting.feedback[0] == 0);
    CHECK(n3_device_health(device, &health) == N3_OK && health.n_views == 0);
    CHECK(n3_device_window(device, &window) == 0 && window.n_inputs == 0);
    CHECK(n3_device_acting(device, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_health(NULL, &health) == N3_ERR_ARGUMENT);
    CHECK(n3_device_window(device, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK && PRESSES == 0);
}

static uint32_t asked[INPUTS];

static int32_t count_asked(void *context)
{
    return (int32_t)++asked[(uintptr_t)context];
}

/* 16j, on device_pace_v1's device: the window's sensor asked every tick, the lamp's on one in two, each said beforehand; between two
 * looks the reading stands, its views run nothing, and a watcher is told so. */
static void test_a_device_says_which_inputs_its_next_tick_reads(void)
{
    n3_seen_view_t seen;
    uint32_t t, k;
    CHECK(open_fresh() == N3_OK);
    CHECK(n3_device_will_read(device, INPUTS) == N3_ERR_ARGUMENT && n3_device_will_read(NULL, 0) == N3_ERR_ARGUMENT);
    for (k = 0; k < INPUTS; k++) {
        CHECK(n3_device_input(device, device_pace_v1.inputs[k], count_asked, (void *)(uintptr_t)k) == N3_OK);
        asked[k] = 0;
    }
    for (t = 0; t < 9; t++) {
        const uint32_t looks = t / 2 + 1;
        CHECK(n3_device_will_read(device, 0) == 1 && n3_device_will_read(device, 1) == (t % 2 == 0));
        CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK);
        CHECK(asked[0] == t + 1 && asked[1] == looks && tick.readings[1] == (int32_t)looks);
        CHECK(n3_device_seen_view(device, 0, &seen) == N3_OK && seen.looked == 1);
        CHECK(n3_device_seen_view(device, 2, &seen) == N3_OK && seen.looked == (t % 2 == 0));
        CHECK(t % 2 == 0 || (tick.view_status[2] == N3_OK && tick.sent_len[2] == 0));
    }
    CHECK(n3_device_will_read(device, 1) == 0);
    CHECK(n3_device_missed(device, 1) >= 0 && n3_device_will_read(device, 1) == 1); /* a look fell due while it slept */
}

/* 16m, on device_v1's: the lent room is written by the press of its own source alone, no further than its length, with what the
 * moment weighed before and after; nothing is written once it is taken back. */
static void test_what_a_word_changed_goes_to_the_room_lent_for_it(void)
{
    enum { MOST = 512 };
    static int64_t room[MOST + 2], decided[MOST], untouched[MOST + 2];
    n3_seen_output_t output;
    size_t n, k;
    memset(untouched, 0x5A, sizeof untouched);
    memcpy(room, untouched, sizeof room);
    CHECK(open_fresh() == N3_OK);
    wire();
    now_tick = 0;
    CHECK(n3_device_seen_output(device, 0, &output, NULL, 0) == N3_OK);
    n = ((size_t)output.n_features + 1u) * output.n_columns;
    CHECK(2 * n <= MOST);
    CHECK(n3_device_watch_word(NULL, 0, room + 1, 2 * n) == N3_ERR_ARGUMENT);
    CHECK(n3_device_watch_word(device, FEEDBACK, room + 1, 2 * n) == N3_ERR_ARGUMENT);
    CHECK(n3_device_watch_word(device, 0, room + 1, n) == N3_ERR_ARGUMENT); /* before and after, not one of them */
    CHECK(n3_device_watch_word(device, 0, NULL, 2 * n) == N3_ERR_ARGUMENT);
    CHECK(n3_device_watch_word(device, 0, room + 1, 2 * n) == N3_OK);
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK);
    CHECK(n3_device_seen_output(device, 0, &output, decided, n) == N3_OK);
    CHECK(n3_device_press(device, 1) == N3_OK); /* the other output's */
    CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK && memcmp(room, untouched, sizeof room) == 0);
    CHECK(n3_device_seen_output(device, 0, &output, decided, n) == N3_OK);
    CHECK(n3_device_press(device, 0) == N3_OK && n3_device_tick(device, &tick, sizeof tick) == N3_OK);
    CHECK(tick.feedback[0] == (N3_TOOK_PRESS | N3_TOOK_LEARNT));
    CHECK(memcmp(room + 1, decided, n * sizeof *room) == 0 && memcmp(room + 1 + n, decided, n * sizeof *room) != 0);
    CHECK(room[0] == untouched[0] && memcmp(room + 1 + 2 * n, untouched, (MOST + 1 - 2 * n) * sizeof *room) == 0);
    CHECK(n3_device_watch_word(device, 0, NULL, 0) == N3_OK);
    memcpy(room, untouched, sizeof room);
    CHECK(n3_device_press(device, 0) == N3_OK && n3_device_tick(device, &tick, sizeof tick) == N3_OK);
    CHECK(memcmp(room, untouched, sizeof room) == 0);
    CHECK(open_fresh() == N3_OK && n3_device_watch_word(device, 0, room + 1, 2 * n) == N3_OK);
    wire();
    CHECK(n3_device_press(device, 0) == N3_OK && n3_device_tick(device, &tick, sizeof tick) == N3_OK);
    for (k = 1; k <= 2 * n; k++) {
        CHECK(room[k] == 0); /* before the first tick there is no moment to be about */
    }
}

/* Every set again, its tick counter wrapping a quarter, half and three quarters of the way to its first restart: the
 * nights, the looks, the gate, the liveness of what is heard and the health all live as they did from 0. */
static void test_every_set_lives_across_the_tick_counters_wrap_as_from_0(const char *root)
{
    const set_t *const sets[] = {&device_v1, &device_time_v1, &device_label_v1,
                                 &device_day_v1, &device_pace_v1, &device_act_v1, &device_frame_v1, &device_large_v1,
                                 &device_outcome_v1};
    size_t k;
    unsigned quarters;
    for (k = 0; k < sizeof sets / sizeof sets[0]; k++) {
        for (quarters = 1; quarters <= 3; quarters++) {
            replay(root, sets[k], quarters);
        }
    }
}

int main(int argc, char **argv)
{
    const char *root = argc > 1 ? argv[1] : "../spec/vectors";
    take_set_buffers();
    load_file(root, SET, "presses.bin", presses, sizeof presses);
    replay(root, &device_v1, 0); /* leaves its bundle and readings for the tests that follow */
    need_v1 = needs_now();
    test_a_reset_is_taken_at_the_next_tick_and_presses_say_what_changed();
    test_a_device_opens_empty_and_a_forget_goes_back_to_the_bundles_readout();
    test_a_snapshot_is_laid_out_as_16i_says();
    test_what_a_device_learnt_travels_as_a_snapshot();
    test_a_copy_leaves_the_units_own_days_and_a_local_snapshot_sets_them();
    test_behind_a_good_digest_every_field_is_still_checked();
    test_a_refused_snapshot_says_where_it_stopped();
    test_statistics_beyond_their_bounds_are_refused_and_at_them_taken();
    test_the_days_come_back_after_a_restart();
    test_days_that_cannot_be_the_devices_are_refused();
    test_the_wiring_and_what_the_device_refuses();
    test_a_refused_bundle_says_where_it_stopped();
    test_a_device_answers_what_a_binding_asks();
    test_a_sampler_clamps_its_readings();
    test_a_senders_counters_wrap_and_count_its_transmissions();
    test_a_day_bundle_needs_more_than_night_by_each_views_two_halves(root);
    test_a_mute_is_refused_above_two_and_without_health();
    test_a_device_lives_in_the_block_its_bundle_needs();
    test_a_short_report_is_refused_and_the_experimental_parts_are_read_after_the_tick();
    test_what_a_word_changed_goes_to_the_room_lent_for_it();
    test_a_device_hears_what_another_device_sent();
#ifdef N3_DEVICE_GUARDS
    test_a_damaged_guard_stops_the_next_call();
#endif
    replay(root, &device_time_v1, 0);
    replay(root, &device_label_v1, 0);
    test_a_press_names_only_a_class_its_reader_has();
    test_a_source_is_no_later_than_its_reader_keeps();
    CHECK(needs_now() < need_v1); /* two views and no health: a smaller device */
    replay(root, &device_day_v1, 0);
    replay(root, &device_pace_v1, 0);
    test_a_device_says_which_inputs_its_next_tick_reads();
    replay(root, &device_act_v1, 0);
    CHECK(needs_now() != need_v1);
    replay(root, &device_outcome_v1, 0);
    replay(root, &device_frame_v1, 0);
    replay(root, &device_large_v1, 0);
    test_a_view_no_frame_carries_is_on_the_radio_by_its_card_alone();
    test_a_frame_is_asked_by_index_and_wired_by_kind(root);
    test_every_set_lives_across_the_tick_counters_wrap_as_from_0(root);
    return report("test_device");
}
