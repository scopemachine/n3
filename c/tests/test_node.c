/* A node's ticks on a device of its own against spec/vectors/node_v1, the device's Rhythm Machine and the alarm rule by
 * hand, and what the node refuses.
 *
 *   test_node <vectors root>
 */
#include "check.h"
#include "n3.h"
#include "n3_plugins.h"

#define SET "node_v1"
#define TICKS 360
#define SLOTS 4
#define SLOT 140
#define INPUT 196
#define REPORT 36
#define MUTED_SENDER 2
#define DEVICE 40 /* the vectors' device (manifest settings) */
enum { OP_STEP, OP_CANARIES, OP_ROLLBACK, OP_MUTE, OP_RECALIBRATE, OP_UNMUTE };

static uint32_t bundle_words[16384];
static uint8_t inputs[TICKS][INPUT], ops[TICKS], heard[TICKS][SLOTS][SLOT], expected_out[TICKS][SLOT];
static uint8_t expected_report[TICKS][REPORT];
static const uint8_t *bundle = (const uint8_t *)bundle_words;
static size_t bundle_len;
static n3_node_t node;
static n3_node_state_t state;

static void pack_report(const n3_report_t *r, uint8_t *packed)
{
    memset(packed, 0, REPORT);
    packed[0] = r->cls;
    packed[1] = r->confidence;
    packed[2] = r->sent;
    packed[3] = r->valid;
    packed[4] = r->fired;
    memcpy(packed + 8, &r->novelty, 4); /* the tests run on a little-endian machine, as the runtime requires */
    memcpy(packed + 12, &r->peer_deviation, 4);
    memcpy(packed + 16, &r->cross_distance, 4);
    memcpy(packed + 20, r->card, N3_CARD_BYTES);
}

/* The device's part of a tick with one sender: counts what it sent and, when one is due, writes the heartbeat in `out`
 * with its card. */
static void device_tick_ends(n3_rhythm_t *rhythm, uint8_t sender, const uint8_t card[N3_CARD_BYTES], uint8_t *out,
                             size_t out_len, size_t *written)
{
    if (*written != 0) {
        CHECK(n3_rhythm_transmitted(rhythm, sender) == N3_OK);
    }
    if (n3_rhythm_end_tick(rhythm) == 1) {
        CHECK(*written == 0); /* one sender never transmits and beats in the same tick */
        CHECK(n3_rhythm_heartbeat(rhythm, card, out, out_len, written) == N3_OK);
    }
}

static void test_the_node_reproduces_the_golden_stream(void)
{
    static uint8_t scratch[4096]; /* static: the board's 16 KB main task cannot hold the tests' buffers (PSRAM there) */
    uint8_t out[SLOT], packed[REPORT];
    const uint8_t *messages[SLOTS];
    size_t lengths[SLOTS], written = 0, n;
    n3_report_t report;
    n3_rhythm_t rhythm;
    int t, s;

    CHECK(n3_node_open(&node, bundle, bundle_len, &n3_standard_plugins) == N3_OK);
    CHECK(node.units == 252 && node.scratch_bytes == 2352 && node.has_shadow && node.has_peers && node.has_canaries);
    n3_node_start(&node, &state);
    CHECK(n3_rhythm_start(&rhythm, DEVICE, node.heartbeat_ticks, node.period_tenths, &node.sender_id, &node.node_type, 1) ==
          N3_OK);
    CHECK(n3_node_step(&node, &state, inputs[0], messages, lengths, 0, scratch, 100, out, sizeof out, &written, &report) ==
          N3_ERR_BUFFER);
    CHECK(n3_node_step(&node, &state, inputs[0], messages, lengths, 0, scratch, sizeof scratch, out, 20, &written, &report) ==
          N3_ERR_BUFFER);
    CHECK(state.counters.ticks == 0); /* a refused tick leaves the node as it was */
    for (t = 0; t < TICKS; t++) {
        if (ops[t] == OP_CANARIES) {
            CHECK(n3_node_check_canaries(&node, &state, scratch, sizeof scratch) >= 0);
        } else if (ops[t] == OP_ROLLBACK) {
            CHECK(n3_node_rollback(&node, &state) == N3_OK);
        } else if (ops[t] == OP_MUTE) {
            CHECK(n3_node_mute(&node, &state, MUTED_SENDER) == N3_OK);
        } else if (ops[t] == OP_RECALIBRATE) {
            n3_node_recalibrate(&node, &state);
        } else if (ops[t] == OP_UNMUTE) {
            CHECK(n3_node_unmute(&node, &state, MUTED_SENDER) == N3_OK);
        }
        for (n = 0, s = 0; s < SLOTS; s++) {
            if (heard[t][s][0] != 0) {
                messages[n] = heard[t][s] + 1;
                lengths[n++] = heard[t][s][0];
            }
        }
        (void)n3_rhythm_tick(&rhythm);
        CHECK(n3_node_step(&node, &state, inputs[t], messages, lengths, n, scratch, sizeof scratch, out, sizeof out,
                           &written, &report) == N3_OK);
        device_tick_ends(&rhythm, node.sender_id, report.card, out, sizeof out, &written);
        pack_report(&report, packed);
        CHECK(memcmp(packed, expected_report[t], REPORT) == 0);
        CHECK(written == expected_out[t][0] && memcmp(out, expected_out[t] + 1, written) == 0);
    }
    CHECK(n3_node_mute(&node, &state, 77) == N3_ERR_MISSING);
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

static void test_the_node_publishes_its_calibration(void)
{
    uint8_t out[256], count = 0;
    uint16_t version = 0, first = 0, gain[N3_MAX_UNITS];
    int16_t offset[N3_MAX_UNITS];
    const uint8_t *mean, *spread;
    n3_header_t header;
    size_t written = 0;
    uint16_t sequence = state.counters.sequence;
    uint8_t k;

    for (k = 0; k < n3_calibration_fragments(&node.calibration); k++) {
        CHECK(n3_node_publish(&node, &state, k, out, sizeof out, &written) == N3_OK);
        CHECK(n3_calibration_read(out, written, &header, &version, &first, &count, &mean, &spread) == N3_OK);
        CHECK(header.sender_id == node.sender_id && header.sequence == (uint16_t)(sequence + k));
        CHECK(version == node.shadow_version); /* the stream ended on the shadow front */
        n3_calibration_table(mean, spread, count, gain + first, offset + first);
    }
    CHECK(k == 3 && state.counters.sequence == (uint16_t)(sequence + 3));
    CHECK(memcmp(gain, node.gain, 2u * node.units) == 0 && memcmp(offset, node.offset, 2u * node.units) == 0);
    CHECK(n3_node_publish(&node, &state, 3, out, sizeof out, &written) == N3_ERR_MISSING);
}

static void test_a_senders_counters(void)
{
    n3_counters_t counters = {65535, 65535, 0};
    CHECK(n3_counters_tick(&counters) == 65535 && n3_counters_tick(&counters) == 0 && counters.ticks == 65537);
    CHECK(n3_counters_transmitted(&counters, 1) == 65535 && n3_counters_transmitted(&counters, 0) == 0);
    CHECK(n3_counters_transmitted(&counters, 1) == 1 && counters.sent == 2 && counters.sequence == 2);
}

/* As python/tests/test_rhythm.py. */
static void test_the_devices_rhythm_machine(void)
{
    static const uint8_t ids[3] = {1, 3, 21}, types[3] = {N3_NODE_IMAGERY, N3_NODE_IMAGERY, N3_SENDER_RESOLVER};
    uint8_t cards[3][N3_CARD_BYTES], out[N3_HEARTBEAT_BYTES(N3_MAX_HOSTED)], count = 0;
    n3_rhythm_t rhythm;
    n3_header_t header;
    size_t written = 0;
    int k, due = 0, beats[2] = {-1, -1}, n_beats = 0;

    memset(cards, 7, sizeof cards);
    CHECK(n3_rhythm_start(&rhythm, 50, 3, 20, ids, types, 1) == N3_OK);
    for (k = 0; k < 7; k++) { /* one sender: due after 3 silent ticks; a transmission resets the count */
        (void)n3_rhythm_tick(&rhythm);
        if (k == 3) {
            CHECK(n3_rhythm_transmitted(&rhythm, 1) == N3_OK);
        }
        due = (due << 1) | n3_rhythm_end_tick(&rhythm);
        if (due & 1) {
            CHECK(n3_rhythm_heartbeat(&rhythm, cards[0], out, sizeof out, &written) == N3_OK);
        }
    }
    CHECK(due == 0x11 && written == 27);
    CHECK(n3_rhythm_start(&rhythm, 50, 3, 15, ids, types, 3) == N3_OK);
    for (k = 0; k < 8; k++) { /* sender 1 speaks every tick, 3 twice, 21 never: one heartbeat serves them all */
        const uint16_t trace = n3_rhythm_tick(&rhythm);
        CHECK(n3_rhythm_transmitted(&rhythm, 1) == N3_OK);
        if (k < 2) {
            CHECK(n3_rhythm_transmitted(&rhythm, 3) == N3_OK);
        }
        if (n3_rhythm_end_tick(&rhythm) == 1) {
            CHECK(n_beats < 2);
            beats[n_beats++] = trace;
            CHECK(n3_rhythm_heartbeat(&rhythm, cards[0], out, sizeof out, &written) == N3_OK);
        }
    }
    CHECK(n_beats == 2 && beats[0] == 2 && beats[1] == 5 && written == N3_HEARTBEAT_BYTES(3));
    CHECK(n3_heartbeat_check(out, written, &header, &count) == N3_OK && count == 3);
    CHECK(header.sender_id == 50 && header.node_type == N3_SENDER_DEVICE && header.sequence == 1 && header.trace_id == 5);
    CHECK(out[9] == 1 && out[27] == 3 && out[45] == 21 && out[46] == N3_SENDER_RESOLVER);
    CHECK(out[11 + N3_CARD_PERIOD] == 15 && out[11] == 7); /* every card gets the device's period, nothing else changes */
    CHECK(n3_rhythm_transmitted(&rhythm, 9) == N3_ERR_MISSING);
    CHECK(n3_rhythm_heartbeat(&rhythm, cards[0], out, 40, &written) == N3_ERR_BUFFER);
}

static void test_the_rhythm_machine_refuses_what_it_cannot_carry(void)
{
    static const uint8_t ids[14] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14}, types[14] = {1};
    static const uint8_t unordered[2] = {3, 1};
    n3_rhythm_t rhythm;
    CHECK(n3_rhythm_start(&rhythm, 50, 3, 20, ids, types, 14) == N3_ERR_ARGUMENT); /* no frame holds 14 */
    CHECK(n3_rhythm_start(&rhythm, 50, 3, 20, ids, types, 0) == N3_ERR_ARGUMENT);
    CHECK(n3_rhythm_start(&rhythm, 50, 0, 20, ids, types, 1) == N3_ERR_ARGUMENT);
    CHECK(n3_rhythm_start(&rhythm, 50, 3, 20, unordered, types, 2) == N3_ERR_ARGUMENT); /* ascending, no repeats */
    CHECK(n3_rhythm_start(&rhythm, 2, 3, 20, ids, types, 3) == N3_ERR_ARGUMENT);         /* the device's id is taken */
    CHECK(n3_rhythm_start(NULL, 50, 3, 20, ids, types, 1) == N3_ERR_ARGUMENT);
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
    beat[5] = N3_KIND_PORTS;
    CHECK(n3_heartbeat_check(beat, sizeof beat, &header, &count) == N3_ERR_MESSAGE);
    CHECK(n3_heartbeat_check(NULL, 10, &header, &count) == N3_ERR_MESSAGE);
}

static void test_a_bundle_without_a_nodes_parts_is_not_a_node(const char *root)
{
    static uint32_t words[1024];
    n3_node_t other;
    const size_t len = load_bundle(root, "slice_v1", "node.n3b", words, sizeof words); /* a front and ports only */
    CHECK(n3_node_open(&other, (const uint8_t *)words, len, &n3_standard_plugins) == N3_ERR_MISSING);
}

static void test_a_head_reads_a_port_the_front_declares_with_its_units(void)
{
    static uint32_t words[16384];
    static n3_node_t other;
    uint8_t *changed = (uint8_t *)words;
    const uint8_t *head;
    size_t head_len, port_at;

    memcpy(changed, bundle, bundle_len);
    CHECK(n3_bundle_section(changed, bundle_len, N3_TAG_HEAD, &head, &head_len) == N3_OK);
    port_at = (size_t)(head - changed) + 6;
    changed[port_at] = N3_PORT_COLUMNAR; /* the first port by its id: as 0 */
    CHECK(n3_node_open(&other, changed, bundle_len, &n3_standard_plugins) == N3_OK);
    changed[port_at] = N3_PORT_WIDE; /* 36 units, not the head's 216 */
    CHECK(n3_node_open(&other, changed, bundle_len, &n3_standard_plugins) == N3_ERR_BUNDLE);
    changed[port_at] = 7; /* a port the front does not declare */
    CHECK(n3_node_open(&other, changed, bundle_len, &n3_standard_plugins) == N3_ERR_BUNDLE);
}

static void test_a_check_spread_over_ticks_decides_with_its_last_canary(void)
{
    static uint8_t scratch[4096];
    static n3_node_state_t spread; /* static, as above */
    uint8_t out[SLOT];
    size_t written = 0;
    n3_report_t report;
    int t, drift;

    CHECK(n3_node_open(&node, bundle, bundle_len, &n3_standard_plugins) == N3_OK && node.canaries.count == 5);
    n3_node_start(&node, &spread);
    drift = n3_node_check_canaries(&node, &spread, scratch, sizeof scratch); /* the vectors' damaged front: rolls back */
    CHECK(drift > node.canaries.threshold && spread.on_shadow);
    n3_node_start(&node, &spread);
    CHECK(n3_node_canary_budget(&node, &spread, 2) == N3_OK); /* 2, 2, then 1 canary: decides in the third tick */
    for (t = 0; t < 4; t++) {
        CHECK(n3_node_step(&node, &spread, inputs[t], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                           &report) == N3_OK);
        CHECK(spread.on_shadow == (t >= 2));
    }
    CHECK(spread.canary_drift == drift);
    CHECK(n3_node_canary_budget(NULL, &spread, 1) == N3_ERR_ARGUMENT);
}

static void test_the_measurement_adds_up_and_the_decision_needs_the_front_it_measured(void)
{
    static uint8_t scratch[4096];
    static n3_node_state_t fresh, checked; /* about 6 KB each: static, as above */
    uint32_t parts = 0, whole = 0;

    CHECK(n3_node_open(&node, bundle, bundle_len, &n3_standard_plugins) == N3_OK);
    CHECK(n3_canary_measure(&node, 0, 0, 2, scratch, sizeof scratch, &parts) == N3_OK);
    CHECK(n3_canary_measure(&node, 0, 2, 3, scratch, sizeof scratch, &parts) == N3_OK);
    CHECK(n3_canary_measure(&node, 0, 0, 5, scratch, sizeof scratch, &whole) == N3_OK && parts == whole);
    CHECK(n3_canary_measure(&node, 0, 4, 2, scratch, sizeof scratch, &whole) == N3_ERR_ARGUMENT); /* beyond them */
    CHECK(n3_canary_measure(&node, 0, 0, 0, scratch, sizeof scratch, &whole) == N3_ERR_ARGUMENT);
    CHECK(n3_canary_measure(&node, 0, 0, 1, scratch, sizeof scratch, NULL) == N3_ERR_ARGUMENT);
    n3_node_start(&node, &fresh);
    n3_node_start(&node, &checked);
    CHECK(n3_node_decide_canaries(&node, &fresh, 1, parts) == N3_ERR_IGNORED && !fresh.on_shadow); /* another front */
    CHECK(n3_node_decide_canaries(&node, &fresh, 0, parts) ==
          n3_node_check_canaries(&node, &checked, scratch, sizeof scratch));
    CHECK(fresh.on_shadow && checked.on_shadow && !checked.check_due); /* a whole check answers the due one */
}

/* Steps the node `ticks` times on one constant frame of `value` (one byte of it `odd`) from a fresh state; returns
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
    n3_node_start(&node, &state);
    for (t = 0; t < ticks; t++) {
        CHECK(n3_node_step(&node, &state, frame, messages, lengths, 0, scratch, sizeof scratch, out, sizeof out,
                           &written, &report) == N3_OK);
        flags |= (report.card[11] & N3_FLAG_STUCK) ? (1u << t) : 0;
    }
    return flags;
}

static void test_the_stuck_rule_takes_its_ticks_and_leaves_an_input_at_rest_alone(void)
{
    CHECK(n3_node_open(&node, bundle, bundle_len, &n3_standard_plugins) == N3_OK);
    CHECK(node.stuck_ticks == 0 && node.rest_low > node.rest_high); /* node_v1: n3's default rule */
    node.stuck_ticks = 5;
    CHECK(stuck_flags(200, 200, 7) == 0x60); /* stuck from the sixth identical tick */
    node.rest_low = 0;
    node.rest_high = 10;
    CHECK(stuck_flags(3, 3, 30) == 0);       /* constant, but resting */
    CHECK(stuck_flags(3, 11, 7) == 0x60);    /* one byte outside the rest range: not resting */
}

static void test_missed_ticks_count_as_silence_and_advance_the_devices_time(void)
{
    static const uint8_t ids[1] = {1}, types[1] = {N3_NODE_IMAGERY};
    n3_rhythm_t rhythm;
    CHECK(n3_rhythm_start(&rhythm, DEVICE, 3, 20, ids, types, 1) == N3_OK);
    (void)n3_rhythm_tick(&rhythm);
    CHECK(n3_rhythm_transmitted(&rhythm, 1) == N3_OK);
    CHECK(n3_rhythm_end_tick(&rhythm) == 0);
    CHECK(n3_rhythm_missed(&rhythm, 2) == 0 && rhythm.ticks == 3 && rhythm.missed == 2);
    CHECK(n3_rhythm_missed(&rhythm, 1) == 1 && rhythm.ticks == 4 && rhythm.missed == 3); /* 3 silent: a heartbeat */
    CHECK(n3_rhythm_missed(&rhythm, 0) == N3_ERR_ARGUMENT && n3_rhythm_missed(NULL, 1) == N3_ERR_ARGUMENT);
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s <vectors root>\n", argv[0]);
        return 2;
    }
    bundle_len = load_bundle(argv[1], SET, "node.n3b", bundle_words, sizeof bundle_words);
    load_file(argv[1], SET, "inputs.bin", inputs, sizeof inputs);
    load_file(argv[1], SET, "ops.bin", ops, sizeof ops);
    load_file(argv[1], SET, "heard.bin", heard, sizeof heard);
    load_file(argv[1], SET, "out.bin", expected_out, sizeof expected_out);
    load_file(argv[1], SET, "report.bin", expected_report, sizeof expected_report);
    test_the_node_reproduces_the_golden_stream();
    test_the_node_publishes_its_calibration();
    test_the_alarm_rule_by_hand();
    test_a_senders_counters();
    test_the_devices_rhythm_machine();
    test_the_rhythm_machine_refuses_what_it_cannot_carry();
    test_a_malformed_heartbeat_is_rejected();
    test_a_bundle_without_a_nodes_parts_is_not_a_node(argv[1]);
    test_a_head_reads_a_port_the_front_declares_with_its_units();
    test_a_check_spread_over_ticks_decides_with_its_last_canary();
    test_the_measurement_adds_up_and_the_decision_needs_the_front_it_measured();
    test_missed_ticks_count_as_silence_and_advance_the_devices_time();
    test_the_stuck_rule_takes_its_ticks_and_leaves_an_input_at_rest_alone();
    return report("test_node");
}
