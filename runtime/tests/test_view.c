/* A view's ticks on a device of its own against the view vector sets (spec/vectors/README.md), the device's Rhythm
 * Machine and the alarm rule by hand, a front that keeps a state (front.md, 6), and what the view refuses.
 *
 *   test_view <vectors root> [view set ...]     (with no set named, view_v1 and view_state_v1)
 */
#include "check.h"
#include "n3.h"
#include "n3_internal.h"
#include "probe_core.h"

#define SET "view_v1" /* the tests after the replays use its bundle and inputs */
#define STATE_SET "view_state_v1"
#define TICKS 360
#define SLOT 140
#define INPUT 196
#define REPORT 32
#define MAX_TICKS 360 /* a replayed set's largest sizes */
#define MAX_SLOTS 4
#define MAX_INPUT 196
#define DEVICE 40 /* view_v1's device (its manifest's settings) */
enum { OP_STEP, OP_MUTE, OP_RECALIBRATE, OP_UNMUTE };

static const char *const standard_sets[] = {SET, STATE_SET};
static uint32_t bundle_words[16384], replay_words[16384], state_bundle_words[1024];
static uint8_t inputs[TICKS][INPUT];
#define HEARD_BYTES (MAX_TICKS * MAX_SLOTS * SLOT)
static uint8_t *heard; /* HEARD_BYTES, taken by main */
static uint8_t given[MAX_TICKS * MAX_INPUT], ops[MAX_TICKS];
static uint8_t expected_out[MAX_TICKS * SLOT], expected_report[MAX_TICKS * REPORT];
static char manifest[4096];
static const uint8_t *bundle = (const uint8_t *)bundle_words, *state_bundle = (const uint8_t *)state_bundle_words;
static size_t bundle_len, state_bundle_len;
static n3_view_t view;
static n3_view_state_t state;
/* A view's state memory, at the largest a view set has: units, listened senders and the front's state. */
static uint64_t state_memory[8192], twin_memory[8192];

static void pack_report(const n3_report_t *r, uint8_t *packed)
{
    memset(packed, 0, REPORT);
    packed[0] = r->sent;
    packed[1] = r->valid;
    packed[2] = r->fired;
    memcpy(packed + 4, &r->novelty, 4); /* the tests run on a little-endian machine, as the runtime requires */
    memcpy(packed + 8, &r->peer_deviation, 4);
    memcpy(packed + 12, &r->cross_distance, 4);
    memcpy(packed + 16, r->card, N3_CARD_BYTES);
}

/* The device's part of a tick with one sender: counts what it sent and, when one is due, writes the heartbeat in `out`
 * with its card. */
static uint8_t rhythm_memory[N3_RHYTHM_BYTES(N3_MAX_HOSTED)];

static void device_tick_ends(n3_rhythm_t *rhythm, uint8_t sender, const uint8_t card[N3_CARD_BYTES], uint8_t *out,
                             size_t out_len, size_t *written)
{
    if (*written != 0) {
        CHECK(n3_rhythm_transmitted(rhythm, sender) == N3_OK);
    }
    if (n3_rhythm_end_tick(rhythm) == 1) {
        CHECK(*written == 0); /* one sender never transmits and beats in the same tick */
        CHECK(n3_rhythm_heartbeat(rhythm, card, 0, out, out_len, written) == N3_OK);
    }
}

/* One tick, whole or in its three calls (sense, listen, finish), as a device that runs several views does it. */
static int tick(int phased, const uint8_t *input, const uint8_t *const *messages, const size_t *lengths, size_t n,
                uint8_t *scratch, size_t scratch_len, uint8_t *out, size_t out_len, size_t *written, n3_report_t *report)
{
    int status;
    if (!phased) {
        return n3_view_step(&view, &state, NEXT(&state), input, messages, lengths, n, scratch, scratch_len, out, out_len, written,
                            report);
    }
    status = n3_view_sense(&view, &state, NEXT(&state), input, scratch, scratch_len, out, out_len, written, report);
    if (status == N3_OK) {
        status = n3_view_listen(&view, &state, messages, lengths, n, report);
    }
    return status == N3_OK ? n3_view_finish(&view, &state, report) : status;
}

/* One set: its sizes from its files and the front its bundle declares, its settings from its manifest. */
static void test_the_view_reproduces_a_golden_stream(const char *root, const char *set, int phased)
{
    static uint8_t scratch[4096]; /* static: the board's 16 KB main task cannot hold the tests' buffers (PSRAM there) */
    const uint8_t *replay = (const uint8_t *)replay_words, *messages[MAX_SLOTS];
    uint8_t out[SLOT], packed[REPORT];
    size_t replay_len, lengths[MAX_SLOTS], written = 0, n, input_bytes, ticks, slots, t, s;
    long muted, device;
    n3_report_t report;
    n3_rhythm_t rhythm;

    load_manifest(root, set, manifest, sizeof manifest);
    muted = manifest_number(manifest, "mute");
    device = manifest_number(manifest, "device");
    CHECK(muted >= 0 && muted <= 255 && device >= 0 && device <= 255);
    replay_len = load_bundle(root, set, "view.n3b", replay_words, sizeof replay_words);
    CHECK(n3_view_open(&view, replay, replay_len, &n3_cores) == N3_OK);
    CHECK(view.scratch_bytes <= sizeof scratch);
    input_bytes = (size_t)view.front.declared.in_h * view.front.declared.in_w * view.front.declared.in_c;
    ticks = load_bundle(root, set, "ops.bin", ops, sizeof ops);
    slots = load_bundle(root, set, "heard.bin", heard, HEARD_BYTES) / (ticks * SLOT);
    CHECK(input_bytes <= MAX_INPUT && slots <= MAX_SLOTS);
    CHECK(load_bundle(root, set, "inputs.bin", given, sizeof given) == ticks * input_bytes);
    CHECK(load_bundle(root, set, "out.bin", expected_out, sizeof expected_out) == ticks * SLOT);
    CHECK(load_bundle(root, set, "report.bin", expected_report, sizeof expected_report) == ticks * REPORT);
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_rhythm_start(&rhythm, (uint8_t)device, view.heartbeat_ticks, view.period_tenths, &view.sender_id,
                          &view.sender_type, 1, 0, rhythm_memory, sizeof rhythm_memory) == N3_OK);
    CHECK(view.scratch_bytes == 0 || n3_view_step(&view, &state, NEXT(&state), given, messages, lengths, 0, scratch,
                                                  view.scratch_bytes - 1, out, sizeof out, &written,
                                                  &report) == N3_ERR_BUFFER);
    CHECK(n3_view_step(&view, &state, NEXT(&state), given, messages, lengths, 0, scratch, sizeof scratch, out,
                       n3_message_size(&view.ports) - 1, &written, &report) == N3_ERR_BUFFER);
    CHECK(state.counters.ticks == 0); /* a refused tick leaves the view as it was */
    for (t = 0; t < ticks; t++) {
        if (ops[t] == OP_MUTE) {
            CHECK(n3_view_mute(&view, &state, (uint8_t)muted) == N3_OK);
        } else if (ops[t] == OP_RECALIBRATE) {
            n3_view_recalibrate(&view, &state);
        } else if (ops[t] == OP_UNMUTE) {
            CHECK(n3_view_unmute(&view, &state, (uint8_t)muted) == N3_OK);
        }
        for (n = 0, s = 0; s < slots; s++) {
            const uint8_t *slot = heard + (t * slots + s) * SLOT;
            if (slot[0] != 0) {
                messages[n] = slot + 1;
                lengths[n++] = slot[0];
            }
        }
        (void)n3_rhythm_tick(&rhythm, &(n3_now_t){0});
        CHECK(tick(phased, given + t * input_bytes, messages, lengths, n, scratch, sizeof scratch, out, sizeof out,
                   &written, &report) == N3_OK);
        device_tick_ends(&rhythm, view.sender_id, report.card, out, sizeof out, &written);
        pack_report(&report, packed);
        CHECK(memcmp(packed, expected_report + t * REPORT, REPORT) == 0);
        CHECK(written == expected_out[t * SLOT] && memcmp(out, expected_out + t * SLOT + 1, written) == 0);
    }
}

/* What the readers of the view's own device read of it (arithmetic.md, 16h): nothing before its first good tick, then its
 * codes as its last good tick left them, whatever the send policy did with them. */
static void test_a_views_codes_are_read_where_its_last_good_tick_left_them(const char *root)
{
    static uint8_t scratch[4096];
    uint8_t out[SLOT], sent[SLOT];
    size_t t, ticks, n, written = 0, silent = 0;
    n3_view_codes_t codes, before;
    n3_view_state_t unstarted;
    n3_report_t report;

    CHECK(n3_view_open(&view, state_bundle, state_bundle_len, &n3_cores) == N3_OK && view.change_threshold > 0);
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    memset(&unstarted, 0, sizeof unstarted);
    memset(&codes, 0xA5, sizeof codes);
    before = codes;
    CHECK(n3_view_codes(&view, &unstarted, &codes) == N3_ERR_STATE && n3_view_codes(NULL, &state, &codes) == N3_ERR_ARGUMENT);
    CHECK(n3_view_codes(&view, NULL, &codes) == N3_ERR_ARGUMENT && n3_view_codes(&view, &state, NULL) == N3_ERR_ARGUMENT);
    CHECK(memcmp(&codes, &before, sizeof codes) == 0); /* a refused call changes nothing */
    CHECK(n3_view_codes(&view, &state, &codes) == N3_OK && codes.codes == NULL && codes.units == view.units);
    ticks = load_bundle(root, STATE_SET, "inputs.bin", given, sizeof given);
    for (t = 0; t < ticks; t++) {
        CHECK(n3_view_step(&view, &state, NEXT(&state), given + t, NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out,
                           &written, &report) == N3_OK);
        CHECK(n3_view_codes(&view, &state, &codes) == N3_OK && codes.codes != NULL);
        CHECK(codes.sender_id == view.sender_id && codes.units == view.units);
        silent += written == 0;
        if (written != 0) {
            CHECK(n3_message_codes(out, written, sent, sizeof sent, &n) == N3_OK && n == codes.units);
            CHECK(memcmp(codes.codes, sent, n) == 0);
        }
        for (n = 0; n < codes.units; n++) {
            CHECK(state.z[n] == n3_standardise(codes.codes[n], state.gain[n], state.offset[n]));
        }
    }
    CHECK(silent > 0); /* or the stream shows nothing the messages do not */
    memcpy(sent, codes.codes, codes.units);
    CHECK(n3_view_step(&view, &state, NEXT(&state), given, NULL, NULL, 0, scratch, view.scratch_bytes - 1, out, sizeof out,
                       &written, &report) == N3_ERR_BUFFER);
    CHECK(n3_view_codes(&view, &state, &codes) == N3_OK && memcmp(codes.codes, sent, codes.units) == 0);
}

/* The three calls in order, each refused out of it with nothing changed; a refused sense leaves no tick open. */
static void test_a_tick_in_three_calls_is_refused_out_of_order(void)
{
    static uint8_t scratch[4096];
    uint8_t out[SLOT];
    size_t written = 0;
    n3_report_t report;
    uint32_t ticks;

    CHECK(n3_view_open(&view, bundle, bundle_len, &n3_cores) == N3_OK);
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_view_listen(&view, &state, NULL, NULL, 0, &report) == N3_ERR_STATE);
    CHECK(n3_view_finish(&view, &state, &report) == N3_ERR_STATE);
    CHECK(n3_view_sense(&view, &state, NEXT(&state), inputs[0], scratch, view.scratch_bytes - 1, out, sizeof out, &written,
                        &report) == N3_ERR_BUFFER);
    CHECK(n3_view_listen(&view, &state, NULL, NULL, 0, &report) == N3_ERR_STATE);
    CHECK(n3_view_sense(&view, &state, NEXT(&state), inputs[0], scratch, sizeof scratch, out, sizeof out, &written, &report) == N3_OK);
    ticks = state.counters.ticks;
    CHECK(n3_view_sense(&view, &state, NEXT(&state), inputs[1], scratch, sizeof scratch, out, sizeof out, &written, &report) ==
          N3_ERR_STATE);
    CHECK(n3_view_step(&view, &state, NEXT(&state), inputs[1], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_STATE);
    CHECK(state.counters.ticks == ticks);
    CHECK(n3_view_listen(&view, &state, NULL, NULL, 1, &report) == N3_ERR_ARGUMENT);
    CHECK(n3_view_listen(&view, &state, NULL, NULL, 0, &report) == N3_OK);
    CHECK(n3_view_finish(&view, NULL, &report) == N3_ERR_ARGUMENT);
    CHECK(n3_view_finish(&view, &state, &report) == N3_OK);
    CHECK(n3_view_finish(&view, &state, &report) == N3_ERR_STATE);
    CHECK(n3_view_step(&view, &state, NEXT(&state), inputs[1], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_OK);
}

static void test_the_alarm_rule_by_hand(void)
{
    static const uint32_t levels[] = {40, 44, 80, 90};
    n3_alarm_params_t params = {0, 4, 3, 2, 0, 6, NULL};
    n3_alarm_t alarm;
    int i, fired = 0;

    n3_alarm_rebase(&alarm, &params, -1);
    for (i = 0; i < 6; i++) {
        CHECK(n3_alarm_update(&alarm, &params, 10) == 0);
    }
    CHECK(alarm.calibrated && alarm.usual == 40 && alarm.threshold == 40 && n3_alarm_health(&alarm) == 32);
    for (i = 0; i < 6; i++) {
        fired = (fired << 1) | n3_alarm_update(&alarm, &params, 20);
    }
    CHECK(fired == 0x08 && n3_alarm_active(&alarm) && n3_alarm_health(&alarm) == 64); /* the third value above, once */
    for (i = 0; i < 4; i++) {
        CHECK(n3_alarm_update(&alarm, &params, 10) == 0);
    }
    CHECK(!n3_alarm_active(&alarm));
    params.levels = levels;
    params.n_levels = 2;
    n3_alarm_rebase(&alarm, &params, 1);
    CHECK(alarm.calibrated && alarm.usual == 80 && alarm.threshold == 90 && alarm.run == 0);
    n3_alarm_rebase(&alarm, &params, 2); /* no such level: calibrate again */
    CHECK(!alarm.calibrated);
    params.shift = 4;
    params.window = params.hold = 1;
    params.calibrate = 1;
    n3_alarm_rebase(&alarm, &params, -1);
    (void)n3_alarm_update(&alarm, &params, 40);
    CHECK(alarm.usual == 3);
    (void)n3_alarm_update(&alarm, &params, 0xFFFFFFFFu);
    CHECK(alarm.run == 65535);
}

static void test_the_view_publishes_its_calibration(void)
{
    uint8_t out[256], count = 0;
    static uint16_t gain[N3_MAX_UNITS]; /* static: the board's task stack is 16 KB */
    uint16_t version = 0, first = 0;
    static int16_t offset[N3_MAX_UNITS];
    const uint8_t *mean, *spread;
    n3_header_t header;
    size_t written = 0;
    uint16_t sequence;
    uint8_t k;

    CHECK(n3_view_open(&view, bundle, bundle_len, &n3_cores) == N3_OK);
    CHECK(view.units == 252 && view.scratch_bytes == 2964 && view.has_peers);
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_view_mute(&view, &state, 77) == N3_ERR_MISSING);
    sequence = state.counters.sequence;
    for (k = 0; k < n3_calibration_fragments(&view.calibration); k++) {
        CHECK(n3_view_publish(&view, &state, k, out, sizeof out, &written) == N3_OK);
        CHECK(n3_calibration_read(out, written, &header, &version, &first, &count, &mean, &spread) == N3_OK);
        CHECK(header.sender_id == view.sender_id && header.sequence == (uint16_t)(sequence + k));
        CHECK(version == view.front_version);
        n3_calibration_table(mean, spread, count, gain + first, offset + first);
    }
    CHECK(k == 3 && state.counters.sequence == (uint16_t)(sequence + 3));
    CHECK(memcmp(gain, state.gain, 2u * view.units) == 0 && memcmp(offset, state.offset, 2u * view.units) == 0);
    CHECK(n3_view_publish(&view, &state, 3, out, sizeof out, &written) == N3_ERR_MISSING);
}

static void test_a_senders_counters(void)
{
    n3_counters_t counters = {65535, 65535, 0};
    n3_now_t at = {65535, 0, 0, 0};
    CHECK(n3_counters_at(&counters, &at) == 65535);
    at.tick = 65536;
    CHECK(n3_counters_at(&counters, &at) == 0 && counters.ticks == 65537);
    CHECK(n3_counters_transmitted(&counters, 1) == 65535 && n3_counters_transmitted(&counters, 0) == 0);
    CHECK(n3_counters_transmitted(&counters, 1) == 1 && counters.sent == 2 && counters.sequence == 2);
}

/* As python/tests/test_rhythm.py. */
static void test_the_devices_rhythm_machine(void)
{
    static const uint8_t ids[3] = {1, 3, 21}, types[3] = {N3_SENDER_VIEW, N3_SENDER_VIEW, N3_SENDER_READER};
    uint8_t cards[3][N3_CARD_BYTES], out[N3_HEARTBEAT_BYTES(3)], count = 0;
    n3_rhythm_t rhythm;
    n3_header_t header;
    size_t written = 0;
    int k, due = 0, beats[2] = {-1, -1}, n_beats = 0;

    memset(cards, 7, sizeof cards);
    CHECK(n3_rhythm_start(&rhythm, 50, 3, 20, ids, types, 1, 0, rhythm_memory, sizeof rhythm_memory) == N3_OK);
    for (k = 0; k < 7; k++) { /* one sender: due after 3 silent ticks; a transmission resets the count */
        (void)n3_rhythm_tick(&rhythm, &(n3_now_t){0});
        if (k == 3) {
            CHECK(n3_rhythm_transmitted(&rhythm, 1) == N3_OK);
        }
        due = (due << 1) | n3_rhythm_end_tick(&rhythm);
        if (due & 1) {
            CHECK(n3_rhythm_heartbeat(&rhythm, cards[0], 0, out, sizeof out, &written) == N3_OK);
        }
    }
    CHECK(due == 0x11 && written == 27);
    CHECK(n3_rhythm_start(&rhythm, 50, 3, 15, ids, types, 3, 0, rhythm_memory, sizeof rhythm_memory) == N3_OK);
    for (k = 0; k < 8; k++) { /* sender 1 speaks every tick, 3 twice, 21 never: one heartbeat serves them all */
        const uint16_t trace = (n3_rhythm_tick(&rhythm, &(n3_now_t){0}), rhythm.trace);
        CHECK(n3_rhythm_transmitted(&rhythm, 1) == N3_OK);
        if (k < 2) {
            CHECK(n3_rhythm_transmitted(&rhythm, 3) == N3_OK);
        }
        if (n3_rhythm_end_tick(&rhythm) == 1) {
            CHECK(n_beats < 2);
            beats[n_beats++] = trace;
            CHECK(n3_rhythm_heartbeat(&rhythm, cards[0], 0, out, sizeof out, &written) == N3_OK);
        }
    }
    CHECK(n_beats == 2 && beats[0] == 2 && beats[1] == 5 && written == N3_HEARTBEAT_BYTES(3));
    CHECK(n3_heartbeat_check(out, written, &header, &count) == N3_OK && count == 3);
    CHECK(header.sender_id == 50 && header.sender_type == N3_SENDER_DEVICE && header.sequence == 1 && header.trace_id == 5);
    CHECK(out[9] == 1 && out[27] == 3 && out[45] == 21 && out[46] == N3_SENDER_READER);
    CHECK(out[11 + N3_CARD_PERIOD] == 15 && out[11] == 7); /* every card gets the device's period, nothing else changes */
    CHECK(n3_rhythm_transmitted(&rhythm, 9) == N3_ERR_MISSING);
    CHECK(n3_rhythm_heartbeat(&rhythm, cards[0], 0, out, 40, &written) == N3_ERR_BUFFER);
}

static void test_the_rhythm_machine_refuses_what_it_cannot_carry(void)
{
    static const uint8_t ids[3] = {1, 2, 3}, types[3] = {1};
    static const uint8_t unordered[2] = {3, 1};
    static uint8_t many[N3_MAX_HOSTED + 1];
    n3_rhythm_t rhythm;
#define START(device, ticks, hosted, count) \
    n3_rhythm_start(&rhythm, device, ticks, 20, hosted, types, count, 0, rhythm_memory, sizeof rhythm_memory)
    CHECK(START(50, 3, many, N3_MAX_HOSTED + 1) == N3_ERR_ARGUMENT); /* no sender id left */
    CHECK(START(50, 3, ids, 0) == N3_ERR_ARGUMENT);
    CHECK(START(50, 0, ids, 1) == N3_ERR_ARGUMENT);
    CHECK(START(50, 3, unordered, 2) == N3_ERR_ARGUMENT); /* ascending, no repeats */
    CHECK(START(2, 3, ids, 3) == N3_ERR_ARGUMENT);        /* the device's id is taken */
#undef START
    CHECK(n3_rhythm_start(NULL, 50, 3, 20, ids, types, 1, 0, rhythm_memory, sizeof rhythm_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_rhythm_start(&rhythm, 50, 3, 20, ids, types, 3, 0, NULL, sizeof rhythm_memory) == N3_ERR_ARGUMENT);
    CHECK(n3_rhythm_start(&rhythm, 50, 3, 20, ids, types, 3, 0, rhythm_memory, N3_RHYTHM_BYTES(3) - 1) ==
          N3_ERR_BUFFER);
}

/* A heartbeat of more senders than a frame lists goes in as many frames as they need: one sequence number, one trace
 * id, every sender once, in order. */
static void test_a_heartbeat_of_thirty_senders_takes_three_frames(void)
{
    static const uint8_t listed[3] = {13, 13, 4};
    uint8_t ids[30], types[30], cards[30 * N3_CARD_BYTES], out[N3_HEARTBEAT_BYTES(N3_HEARTBEAT_ENTRIES)], count = 0;
    n3_rhythm_t rhythm;
    n3_header_t header;
    size_t written = 0;
    uint16_t beat;
    uint8_t frame, k, sender = 0;
    for (k = 0; k < 30; k++) {
        ids[k] = (uint8_t)(k + 1);
        types[k] = N3_SENDER_VIEW;
    }
    memset(cards, 7, sizeof cards);
    CHECK(n3_rhythm_start(&rhythm, 50, 1, 20, ids, types, 30, 0, rhythm_memory, sizeof rhythm_memory) == N3_OK);
    CHECK(n3_rhythm_frames(&rhythm) == 3 && n3_rhythm_frames(NULL) == 0);
    for (beat = 0; beat < 2; beat++) {
        (void)n3_rhythm_tick(&rhythm, &(n3_now_t){0});
        CHECK(n3_rhythm_end_tick(&rhythm) == 1);
        for (frame = 0, sender = 0; frame < 3; frame++) {
            CHECK(n3_rhythm_heartbeat(&rhythm, cards, frame, out, sizeof out, &written) == N3_OK);
            CHECK(n3_heartbeat_check(out, written, &header, &count) == N3_OK && count == listed[frame]);
            CHECK(header.sequence == beat && header.trace_id == beat);
            for (k = 0; k < count; k++) {
                CHECK(out[N3_HEADER_BYTES + 1 + k * N3_ENTRY_BYTES] == ++sender);
            }
        }
        CHECK(sender == 30);
    }
    CHECK(n3_rhythm_heartbeat(&rhythm, cards, 3, out, sizeof out, &written) == N3_ERR_ARGUMENT);
}

static void test_a_malformed_heartbeat_is_rejected(void)
{
    uint8_t beat[N3_HEARTBEAT_BYTES(2)] = {50, N3_SENDER_DEVICE, 0, 0, 0, N3_KIND_HEARTBEAT, 0, 0, 2};
    n3_header_t header;
    uint8_t count = 0;
    beat[9] = 1;
    beat[27] = 2;
    CHECK(n3_heartbeat_check(beat, sizeof beat, &header, &count) == N3_OK && count == 2);
    CHECK(n3_heartbeat_check(beat, sizeof beat - 1, &header, &count) == N3_ERR_MESSAGE);
    beat[27] = 1; /* a sender twice */
    CHECK(n3_heartbeat_check(beat, sizeof beat, &header, &count) == N3_ERR_MESSAGE);
    beat[27] = 2;
    beat[8] = 0;
    CHECK(n3_heartbeat_check(beat, N3_HEARTBEAT_BYTES(0), &header, &count) == N3_ERR_MESSAGE);
    beat[8] = 2;
    beat[4] = 1; /* a protocol version this runtime does not read (decision 85) */
    CHECK(n3_heartbeat_check(beat, sizeof beat, &header, &count) == N3_ERR_UNSUPPORTED);
    beat[4] = 0;
    beat[5] = N3_KIND_PORTS;
    CHECK(n3_heartbeat_check(beat, sizeof beat, &header, &count) == N3_ERR_MESSAGE);
    CHECK(n3_heartbeat_check(NULL, 10, &header, &count) == N3_ERR_MESSAGE);
}

static void test_a_bundle_without_a_views_parts_is_not_a_view(const char *root)
{
    static uint32_t words[1024];
    n3_view_t other;
    const size_t len = load_bundle(root, "slice_v1", "view.n3b", words, sizeof words); /* a front and ports only */
    CHECK(n3_view_open(&other, (const uint8_t *)words, len, &n3_cores) == N3_ERR_MISSING);
}

/* Steps the view `ticks` times on one constant frame of `value` (one byte of it `odd`) from a fresh state; returns
 * the stuck flags as bits, tick 0 lowest. */
static uint32_t stuck_flags(uint8_t value, uint8_t odd, int ticks)
{
    static uint8_t frame[INPUT];
    static uint8_t scratch[4096];
    uint8_t out[SLOT];
    const uint8_t *messages[1] = {NULL};
    size_t lengths[1] = {0}, written = 0;
    n3_report_t report;
    uint32_t flags = 0;
    int t;
    memset(frame, value, sizeof frame);
    frame[0] = odd;
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    for (t = 0; t < ticks; t++) {
        CHECK(n3_view_step(&view, &state, NEXT(&state), frame, messages, lengths, 0, scratch, sizeof scratch, out, sizeof out,
                           &written, &report) == N3_OK);
        flags |= (report.card[11] & N3_FLAG_STUCK) ? (1u << t) : 0;
    }
    return flags;
}

static void test_the_stuck_rule_takes_its_ticks_and_leaves_an_input_at_rest_alone(void)
{
    CHECK(n3_view_open(&view, bundle, bundle_len, &n3_cores) == N3_OK);
    CHECK(view.stuck_ticks == 0 && view.rest_low > view.rest_high); /* view_v1: n3's default rule */
    view.stuck_ticks = 5;
    CHECK(stuck_flags(200, 200, 7) == 0x60); /* stuck from the sixth identical tick */
    view.rest_low = 0;
    view.rest_high = 10;
    CHECK(stuck_flags(3, 3, 30) == 0);       /* constant, but resting */
    CHECK(stuck_flags(3, 11, 7) == 0x60);    /* one byte outside the rest range: not resting */
}

static void test_missed_ticks_count_as_silence_and_advance_the_devices_time(void)
{
    static const uint8_t ids[1] = {1}, types[1] = {N3_SENDER_VIEW};
    n3_rhythm_t rhythm;
    CHECK(n3_rhythm_start(&rhythm, DEVICE, 3, 20, ids, types, 1, 0, rhythm_memory, sizeof rhythm_memory) == N3_OK);
    (void)n3_rhythm_tick(&rhythm, &(n3_now_t){0});
    CHECK(n3_rhythm_transmitted(&rhythm, 1) == N3_OK);
    CHECK(n3_rhythm_end_tick(&rhythm) == 0);
    CHECK(n3_rhythm_missed(&rhythm, 2) == 0 && rhythm.ticks == 3 && rhythm.missed == 2);
    CHECK(n3_rhythm_missed(&rhythm, 1) == 1 && rhythm.ticks == 4 && rhythm.missed == 3); /* 3 silent: a heartbeat */
    CHECK(n3_rhythm_missed(&rhythm, 0) == N3_ERR_ARGUMENT && n3_rhythm_missed(NULL, 1) == N3_ERR_ARGUMENT);
}

/* arithmetic.md, 16j: the Rhythm Machine hands every tick its now; a gap is counted, and the night it passed over is
 * due at the next tick. */
static void test_the_rhythm_hands_every_tick_its_now(void)
{
    static const uint8_t ids[1] = {1}, types[1] = {N3_SENDER_VIEW};
    n3_rhythm_t rhythm;
    n3_now_t now;
    uint32_t k;
    CHECK(n3_rhythm_start(&rhythm, DEVICE, 3, 20, ids, types, 1, 4, rhythm_memory, sizeof rhythm_memory) == N3_OK);
    for (k = 0; k < 4; k++) {
        CHECK(n3_rhythm_tick(&rhythm, &now) == N3_OK && now.tick == k && now.day == k && !now.night && !now.skipped);
    }
    CHECK(n3_rhythm_tick(&rhythm, &now) == N3_OK && now.tick == 4 && now.day == 0 && now.night && rhythm.nights == 1);
    CHECK(n3_rhythm_missed(&rhythm, 5) >= 0);
    CHECK(n3_rhythm_tick(&rhythm, &now) == N3_OK && now.tick == 10 && now.skipped == 5 && now.night && now.day == 2);
    CHECK(n3_rhythm_tick(&rhythm, &now) == N3_OK && now.tick == 11 && !now.skipped && !now.night && now.day == 3);
    CHECK(rhythm.nights == 2 && n3_rhythm_tick(NULL, &now) == N3_ERR_ARGUMENT && n3_rhythm_tick(&rhythm, NULL) == N3_ERR_ARGUMENT);

    CHECK(n3_rhythm_start(&rhythm, DEVICE, 3, 20, ids, types, 1, 0, rhythm_memory, sizeof rhythm_memory) ==
          N3_OK); /* no day: no night */
    CHECK(n3_rhythm_missed(&rhythm, 100) >= 0 && n3_rhythm_tick(&rhythm, &now) == N3_OK && !now.night && now.tick == 100);
}

/* arithmetic.md, 16j: a tick, `skipped` of them before it: whether a look falls on it, and the skipped its views are told. */
static int looks(n3_look_t *look, uint32_t *t, uint32_t skipped, uint32_t *told)
{
    n3_now_t now = {0, 0, 0, 0}, own;
    int will, does;
    *t += skipped + 1u;
    now.tick = *t, now.day = 3, now.night = 1, now.skipped = skipped;
    will = n3_look_due(look, skipped);
    does = n3_look(look, &now, &own);
    CHECK(will == does && (!does || (own.tick == *t && own.day == 3 && own.night == 1)));
    *told = does ? own.skipped : 0;
    return does;
}

static void test_a_sense_is_looked_at_when_it_has_something_new(void)
{
    static const uint32_t gaps[] = {0, 1, 2, 5, 6, 9, 10, 4000000000u, UINT32_MAX};
    /* of 4 ticks each, to the nearest, a half counted: what the gap was, beyond the look's own four */
    static const uint32_t its_own[] = {0, 0, 1, 1, 2, 2, 3, 1000000000u, 1073741824u};
    n3_look_t every_tick = {1, 0, 0}, look = {4, 0, 0};
    uint32_t t = UINT32_MAX, told, k, j;
    for (k = 0; k < 9; k++) { /* at the device's own pace, the device's own now */
        CHECK(looks(&every_tick, &t, gaps[k], &told) && told == gaps[k]);
    }
    CHECK(looks(&look, &t, 0, &told) && told == 0);
    for (k = 0; k < 9; k++) { /* three ticks without, then the fourth, across the counter's wrap */
        for (j = 1; j < 4; j++) {
            CHECK(!looks(&look, &t, 0, &told));
        }
        CHECK(looks(&look, &t, gaps[k], &told));
        CHECK(told == its_own[k]);
    }
    CHECK(!looks(&look, &t, 2, &told) && looks(&look, &t, 0, &told) && told == 0); /* a gap within: none was missed */
    CHECK(!looks(&look, &t, 0, &told) && looks(&look, &t, 3, &told) && told == 0); /* late by one, and then four on again */
    CHECK(!looks(&look, &t, 2, &told) && looks(&look, &t, 0, &told));
}

/* --- a graph front that keeps a state (front.md, 6) -------------------------------------------------------------- */

static n3_view_t twin;
static n3_view_state_t twin_state;
static const uint8_t light[12] = {40, 41, 39, 200, 202, 199, 201, 60, 58, 61, 120, 121};

static int light_tick(const n3_view_t *n, n3_view_state_t *s, uint8_t value, n3_report_t *report)
{
    static uint8_t scratch[256], out[SLOT];
    size_t written;
    memset(report, 0, sizeof *report);
    return n3_view_step(n, s, NEXT(s), &value, NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written, report);
}

static int probe_tick_at(const n3_view_t *n, n3_view_state_t *s, const n3_now_t *now, int t, n3_report_t *report)
{
    static uint8_t scratch[4096], out[SLOT];
    size_t written;
    memset(report, 0, sizeof *report);
    return n3_view_step(n, s, now, inputs[t], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written, report);
}

static int probe_tick(const n3_view_t *n, n3_view_state_t *s, int t, n3_report_t *report)
{
    return probe_tick_at(n, s, NEXT(s), t, report);
}

/* Two views run the core that counts its ticks; one of them has a tick that fails, which it must not count. */
static void test_a_stateful_view_keeps_its_fronts_state_only_from_steps_that_pass(void)
{
    uint8_t *probed;
    size_t len;
    n3_report_t report, twin_report;
    int t, same = 1;

    TEST_TAKE(probed, bundle_len + 1024);
    len = probe_view(probed, bundle, bundle_len);
    probe_adds = 0;
    CHECK(n3_view_open(&view, probed, len, &probe_cores) == N3_OK && n3_view_open(&twin, probed, len, &probe_cores) == N3_OK);
    CHECK(view.scratch_bytes == PROBE_STATE + view.front.declared.scratch_bytes); /* the state after the step, then its own */
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_view_start(&twin, &twin_state, twin_memory, sizeof twin_memory) == N3_OK);
    for (t = 0; t < 6; t++) {
        CHECK(probe_tick(&view, &state, t, &report) == N3_OK && probe_tick(&twin, &twin_state, t, &twin_report) == N3_OK);
    }
    CHECK(n3_rd32(state.front_state) == 6);
    probe_adds = -256;
    CHECK(probe_tick(&view, &state, 6, &report) == N3_ERR_FRONT);
    CHECK(n3_rd32(state.front_state) == 6); /* the state after a failed step is not kept */
    probe_adds = 0;
    for (t = 6; t < 12; t++) {
        CHECK(probe_tick(&view, &state, t, &report) == N3_OK && probe_tick(&twin, &twin_state, t, &twin_report) == N3_OK);
        same &= report.sent == twin_report.sent && report.novelty == twin_report.novelty;
    }
    CHECK(same && n3_rd32(state.front_state) == 12 && n3_rd32(twin_state.front_state) == 12);
    CHECK(probe_tick_at(&view, &state, &(n3_now_t){14, 0, 0, 2}, 12, &report) == N3_OK);
    CHECK(n3_rd32(state.front_state) == 12 / 4 + 1); /* two ticks were skipped, and it halves on each (16j) */
}

static void test_a_front_starts_fresh_when_the_view_starts(void)
{
    uint8_t fresh[4096];
    n3_report_t report;
    int t;

    CHECK(n3_view_open(&view, state_bundle, state_bundle_len, &n3_cores) == N3_OK);
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(n3_front_start(&view.front, fresh, sizeof fresh) == N3_OK);
    CHECK(memcmp(state.front_state, fresh, 24) == 0);
    for (t = 0; t < 12; t++) {
        CHECK(light_tick(&view, &state, light[t], &report) == N3_OK);
    }
    CHECK(memcmp(state.front_state, fresh, 24) != 0);
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    CHECK(memcmp(state.front_state, fresh, 24) == 0);
}

/* protocol.md, 1 and 5: the header's byte 4, the view card's bytes 2, 3 and 10 and its flags 3 and 4 are 0. */
static void test_a_views_reserved_bytes_are_0(void)
{
    static uint8_t scratch[4096], out[SLOT];
    size_t written = 0;
    n3_report_t report;
    int t, zero = 1;

    CHECK(n3_view_open(&view, bundle, bundle_len, &n3_cores) == N3_OK);
    CHECK(n3_view_start(&view, &state, state_memory, sizeof state_memory) == N3_OK);
    for (t = 0; t < 40; t++) {
        CHECK(n3_view_step(&view, &state, NEXT(&state), inputs[t], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                           &report) == N3_OK);
        zero &= (written == 0 || out[4] == 0) && report.card[2] == 0 && report.card[3] == 0 && report.card[10] == 0;
        zero &= (report.card[11] & 0x18) == 0;
    }
    CHECK(zero);
}

int main(int argc, char **argv)
{
    int k;
    if (argc < 2) {
        fprintf(stderr, "usage: %s <vectors root> [view set ...]\n", argv[0]);
        return 2;
    }
    TEST_TAKE(heard, HEARD_BYTES);
    bundle_len = load_bundle(argv[1], SET, "view.n3b", bundle_words, sizeof bundle_words);
    state_bundle_len = load_bundle(argv[1], STATE_SET, "view.n3b", state_bundle_words, sizeof state_bundle_words);
    load_file(argv[1], SET, "inputs.bin", inputs, sizeof inputs);
    for (k = 0; argc == 2 && k < (int)(sizeof standard_sets / sizeof standard_sets[0]); k++) {
        test_the_view_reproduces_a_golden_stream(argv[1], standard_sets[k], 0);
        test_the_view_reproduces_a_golden_stream(argv[1], standard_sets[k], 1);
    }
    for (k = 2; k < argc; k++) {
        test_the_view_reproduces_a_golden_stream(argv[1], argv[k], 0);
        test_the_view_reproduces_a_golden_stream(argv[1], argv[k], 1);
    }
    test_a_tick_in_three_calls_is_refused_out_of_order();
    test_a_views_codes_are_read_where_its_last_good_tick_left_them(argv[1]);
    test_the_view_publishes_its_calibration();
    test_the_alarm_rule_by_hand();
    test_a_senders_counters();
    test_the_devices_rhythm_machine();
    test_the_rhythm_machine_refuses_what_it_cannot_carry();
    test_a_heartbeat_of_thirty_senders_takes_three_frames();
    test_a_malformed_heartbeat_is_rejected();
    test_a_bundle_without_a_views_parts_is_not_a_view(argv[1]);
    test_missed_ticks_count_as_silence_and_advance_the_devices_time();
    test_the_rhythm_hands_every_tick_its_now();
    test_a_sense_is_looked_at_when_it_has_something_new();
    test_the_stuck_rule_takes_its_ticks_and_leaves_an_input_at_rest_alone();
    test_a_stateful_view_keeps_its_fronts_state_only_from_steps_that_pass();
    test_a_front_starts_fresh_when_the_view_starts();
    test_a_views_reserved_bytes_are_0();
    return report("test_view");
}
