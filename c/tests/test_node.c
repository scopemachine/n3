/* A node's ticks against spec/vectors/node_v1, the alarm rule by hand, and what the node refuses.
 *
 *   test_node <vectors root>
 */
#include "check.h"
#include "n3.h"

#define SET "node_v1"
#define TICKS 360
#define SLOTS 3
#define SLOT 140
#define INPUT 196
#define REPORT 36
#define MUTED_SENDER 2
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

static void test_the_node_reproduces_the_golden_stream(void)
{
    uint8_t scratch[4096], out[SLOT], packed[REPORT];
    const uint8_t *messages[SLOTS];
    size_t lengths[SLOTS], written = 0, n;
    n3_report_t report;
    int t, s;

    CHECK(n3_node_open(&node, bundle, bundle_len) == N3_OK);
    CHECK(node.units == 252 && node.scratch_bytes == 2352 && node.has_shadow && node.has_peers && node.has_canaries);
    n3_node_start(&node, &state);
    CHECK(n3_node_step(&node, &state, inputs[0], messages, lengths, 0, scratch, 100, out, sizeof out, &written, &report) ==
          N3_ERR_BUFFER);
    CHECK(n3_node_step(&node, &state, inputs[0], messages, lengths, 0, scratch, sizeof scratch, out, 20, &written, &report) ==
          N3_ERR_BUFFER);
    CHECK(state.rhythm.ticks == 0); /* a refused tick leaves the node as it was */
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
        CHECK(n3_node_step(&node, &state, inputs[t], messages, lengths, n, scratch, sizeof scratch, out, sizeof out,
                           &written, &report) == N3_OK);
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
    uint16_t sequence = state.rhythm.sequence;
    uint8_t k;

    state.rhythm.silent = 5;
    for (k = 0; k < n3_calibration_fragments(&node.calibration); k++) {
        CHECK(n3_node_publish(&node, &state, k, out, sizeof out, &written) == N3_OK);
        CHECK(n3_calibration_read(out, written, &header, &version, &first, &count, &mean, &spread) == N3_OK);
        CHECK(header.sender_id == node.sender_id && header.sequence == (uint16_t)(sequence + k));
        CHECK(version == node.shadow_version); /* the stream ended on the shadow core */
        n3_calibration_table(mean, spread, count, gain + first, offset + first);
    }
    CHECK(k == 3 && state.rhythm.silent == 0 && state.rhythm.sequence == (uint16_t)(sequence + 3));
    CHECK(memcmp(gain, node.gain, 2u * node.units) == 0 && memcmp(offset, node.offset, 2u * node.units) == 0);
    CHECK(n3_node_publish(&node, &state, 3, out, sizeof out, &written) == N3_ERR_MISSING);
}

static void test_the_rhythm_machine(void)
{
    n3_rhythm_t rhythm;
    int i, due = 0;

    n3_rhythm_start(&rhythm, 3);
    for (i = 0; i < 3; i++) {
        due = (due << 1) | n3_rhythm_stayed_silent(&rhythm);
    }
    CHECK(due == 1); /* due on the third silent tick */
    CHECK(n3_rhythm_transmitted(&rhythm, 0) == 0 && rhythm.silent == 0 && rhythm.messages_sent == 0);
    CHECK(!n3_rhythm_stayed_silent(&rhythm) && !n3_rhythm_stayed_silent(&rhythm));
    CHECK(n3_rhythm_transmitted(&rhythm, 1) == 1 && rhythm.messages_sent == 1); /* a message is proof of life too */
    CHECK(!n3_rhythm_stayed_silent(&rhythm));
    rhythm.sequence = 65535;
    rhythm.ticks = 65535;
    CHECK(n3_rhythm_transmitted(&rhythm, 1) == 65535 && rhythm.sequence == 0);
    CHECK(n3_rhythm_tick(&rhythm) == 65535 && n3_rhythm_tick(&rhythm) == 0 && rhythm.ticks == 65537);
}

static void test_a_bundle_without_a_nodes_parts_is_not_a_node(const char *root)
{
    static uint32_t words[1024];
    n3_node_t other;
    const size_t len = load_bundle(root, "slice_v1", "node.n3b", words, sizeof words); /* a core and ports only */
    CHECK(n3_node_open(&other, (const uint8_t *)words, len) == N3_ERR_MISSING);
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
    test_the_rhythm_machine();
    test_a_bundle_without_a_nodes_parts_is_not_a_node(argv[1]);
    return report("test_node");
}
