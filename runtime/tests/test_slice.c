/* The vertical slice against spec/vectors/slice_v1, and the rejections the runtime owes its callers.
 *
 *   test_slice <vectors root>
 */
#include "check.h"
#include "n3.h"
#include "n3_plugins.h"

#define SET "slice_v1"
#define EVENTS 64
#define SENDERS 2
#define INPUT 196
#define COLUMNAR 216
#define WIDE 36
#define MESSAGE 138
#define FEATURES 252
#define CLASSES 10
#define FRAGMENTS 3
#define FRAGMENT_SLOT 250
#define VERSION 1

static uint32_t node_words[2048], receiver_words[2048], copy_words[2049];
static uint64_t round_memory[1024];
static size_t NODE_BYTES, RECEIVER_BYTES;
static uint8_t calibration[SENDERS][FRAGMENTS][FRAGMENT_SLOT];
static uint16_t gain[SENDERS][FEATURES];
static int16_t offset[SENDERS][FEATURES];
static uint8_t inputs[EVENTS][SENDERS][INPUT], present[EVENTS][SENDERS], columnar[EVENTS][SENDERS][COLUMNAR];
static uint8_t messages[EVENTS][SENDERS][MESSAGE], decisions[EVENTS];
static int32_t wide[EVENTS][SENDERS][WIDE], logits[EVENTS][CLASSES];
static int16_t features[EVENTS][FEATURES];
static const uint8_t *node = (const uint8_t *)node_words, *receiver_bundle = (const uint8_t *)receiver_words;
static const uint8_t sender_ids[SENDERS] = {1, 2};

static void load_vectors(const char *root)
{
    NODE_BYTES = load_bundle(root, SET, "node.n3b", node_words, sizeof node_words);
    RECEIVER_BYTES = load_bundle(root, SET, "receiver.n3b", receiver_words, sizeof receiver_words);
    load_file(root, SET, "calibration.bin", calibration, sizeof calibration);
    load_file(root, SET, "gain.bin", gain, sizeof gain);
    load_file(root, SET, "offset.bin", offset, sizeof offset);
    load_file(root, SET, "inputs.bin", inputs, sizeof inputs);
    load_file(root, SET, "present.bin", present, sizeof present);
    load_file(root, SET, "columnar.bin", columnar, sizeof columnar);
    load_file(root, SET, "wide.bin", wide, sizeof wide);
    load_file(root, SET, "messages.bin", messages, sizeof messages);
    load_file(root, SET, "features.bin", features, sizeof features);
    load_file(root, SET, "logits.bin", logits, sizeof logits);
    load_file(root, SET, "decisions.bin", decisions, sizeof decisions);
}

static void test_arithmetic_examples(void)
{
    static const int32_t halves[] = {1, 3, 5, -1, -3, -5}, half_out[] = {1, 2, 3, 0, -1, -2};
    static const int32_t quarters[] = {2, 6, -2, -6}, quarter_out[] = {1, 2, -1, -2};
    size_t i;
    for (i = 0; i < 6; i++) {
        CHECK(n3_mbqm(halves[i], 1 << 30, 0) == half_out[i]);
    }
    for (i = 0; i < 4; i++) {
        CHECK(n3_mbqm(quarters[i], 1 << 30, -1) == quarter_out[i]);
    }
    CHECK(n3_mbqm(100, 1 << 30, 2) == 200);
    CHECK(n3_standardise(3, 300, -500) == 25 && n3_standardise(0, 300, -500) == -31);
    CHECK(n3_standardise(15, 65535, 0) == 511 && n3_standardise(0, 0, -32768) == -511);
}

static void test_the_slice_reproduces_the_golden_vectors(void)
{
    n3_front_t front;
    n3_ports_t ports;
    n3_receiver_t receiver;
    n3_round_t round;
    uint8_t scratch[4096], codes[FEATURES], message[MESSAGE];
    int32_t units[FEATURES], sums[FEATURES], logits_out[CLASSES];
    size_t written = 0;
    int e, s, j, decision, same;

    CHECK(n3_front_open(&front, &n3_standard_plugins, node, NODE_BYTES) == N3_OK);
    CHECK(n3_ports_open(&ports, node, NODE_BYTES) == N3_OK);
    CHECK(n3_receiver_open(&receiver, receiver_bundle, RECEIVER_BYTES) == N3_OK);
    CHECK(front.declared.ports[0].units == COLUMNAR && front.declared.ports[1].units == WIDE && ports.units == FEATURES);
    CHECK(front.declared.scratch_bytes == 2964 && n3_message_size(&ports) == MESSAGE); /* the largest activation map */
    CHECK(receiver.n_features == FEATURES && receiver.n_classes == CLASSES && receiver.n_senders == SENDERS);
    CHECK(n3_front_run(&front, inputs[0][0], scratch, front.declared.scratch_bytes - 1, NULL, NULL, units) == N3_ERR_BUFFER);

    for (e = 0; e < EVENTS; e++) {
        CHECK(n3_receiver_begin(&receiver, &round, sums, round_memory, sizeof round_memory) == N3_OK);
        for (s = 0; s < SENDERS; s++) {
            n3_header_t header;
            header.sender_id = sender_ids[s];
            header.node_type = N3_SENDER_NODE;
            header.sequence = (uint16_t)(65530 + e);
            header.kind = N3_KIND_PORTS;
            header.trace_id = (uint16_t)(e * 257);
            CHECK(n3_front_run(&front, inputs[e][s], scratch, sizeof scratch, NULL, NULL, units) == N3_OK);
            for (j = 0, same = 1; j < COLUMNAR; j++) {
                same &= units[j] == columnar[e][s][j];
            }
            CHECK(same && memcmp(units + COLUMNAR, wide[e][s], sizeof wide[e][s]) == 0);
            CHECK(n3_ports_encode(&ports, units, FEATURES, codes, sizeof codes) == N3_OK);
            CHECK(n3_message_build(&ports, &header, codes, message, sizeof message, &written) == N3_OK);
            CHECK(written == MESSAGE && memcmp(message, messages[e][s], MESSAGE) == 0);
            if (present[e][s]) {
                CHECK(n3_receiver_hear(&receiver, &round, sums, message, written) == N3_OK);
                CHECK(n3_receiver_hear(&receiver, &round, sums, message, written) == N3_ERR_IGNORED); /* a repeat */
            }
        }
        decision = n3_receiver_decide(&receiver, &round, sums, logits_out);
        for (j = 0; j < FEATURES; j++) {
            CHECK(sums[j] == features[e][j]);
        }
        CHECK(memcmp(logits_out, logits[e], sizeof logits_out) == 0);
        CHECK(decision == decisions[e]);
    }
}

static void test_the_calibration_update_reproduces_the_golden_vectors(void)
{
    n3_calibration_t cal;
    n3_receiver_t receiver;
    n3_header_t header, got;
    uint16_t table_gain[FEATURES], version = 0, first = 0;
    int16_t table_offset[FEATURES];
    uint8_t out[FRAGMENT_SLOT], count = 0;
    const uint8_t *mean, *spread;
    size_t written = 0;
    int s, k;

    CHECK(n3_calibration_open(&cal, node, NODE_BYTES) == N3_OK && cal.units == FEATURES);
    CHECK(n3_calibration_fragments(&cal) == FRAGMENTS);
    CHECK(n3_receiver_open(&receiver, receiver_bundle, RECEIVER_BYTES) == N3_OK);
    for (s = 0; s < SENDERS; s++) {
        header.sender_id = sender_ids[s];
        header.node_type = N3_SENDER_NODE;
        header.kind = N3_KIND_PORTS; /* build sets the kind */
        header.trace_id = EVENTS;
        for (k = 0; k < FRAGMENTS; k++) {
            header.sequence = (uint16_t)(65530 + EVENTS + k);
            CHECK(n3_calibration_build(&cal, &header, VERSION, (uint8_t)k, out, sizeof out, &written) == N3_OK);
            CHECK(written == calibration[s][k][0] && memcmp(out, calibration[s][k] + 1, written) == 0);
            CHECK(n3_calibration_read(out, written, &got, &version, &first, &count, &mean, &spread) == N3_OK);
            CHECK(got.sender_id == sender_ids[s] && version == VERSION && first + count <= FEATURES);
            n3_calibration_table(mean, spread, count, table_gain + first, table_offset + first);
        }
        CHECK(memcmp(table_gain, gain[s], sizeof table_gain) == 0 && memcmp(table_offset, offset[s], sizeof table_offset) == 0);
        /* the receiver built from the same calibration holds the same table */
        {
            n3_sender_t sender;
            CHECK(n3_receiver_sender(&receiver, (uint8_t)s, &sender) == N3_OK);
            CHECK(memcmp(sender.gain, table_gain, sizeof table_gain) == 0);
            CHECK(memcmp(sender.offset, table_offset, sizeof table_offset) == 0);
        }
    }
    CHECK(n3_calibration_build(&cal, &header, VERSION, FRAGMENTS, out, sizeof out, &written) == N3_ERR_MISSING);
    CHECK(n3_calibration_build(&cal, &header, VERSION, 0, out, 200, &written) == N3_ERR_BUFFER);
    /* rejections: a cut fragment, a ports message, a count beyond 118 */
    memcpy(out, calibration[0][2] + 1, calibration[0][2][0]);
    CHECK(n3_calibration_read(out, calibration[0][2][0] - 1, &got, &version, &first, &count, &mean, &spread) == N3_ERR_MESSAGE);
    CHECK(n3_calibration_read(messages[0][0], MESSAGE, &got, &version, &first, &count, &mean, &spread) == N3_ERR_MESSAGE);
    out[12] = 119;
    CHECK(n3_calibration_read(out, 13 + 2 * 119, &got, &version, &first, &count, &mean, &spread) == N3_ERR_MESSAGE);
}

static void test_damaged_bundles_are_rejected(void)
{
    n3_front_t front;
    n3_receiver_t receiver;
    uint8_t *copy = (uint8_t *)copy_words;
    const n3_plugins_t *plugins = &n3_standard_plugins;

    memcpy(copy, node, NODE_BYTES);
    CHECK(n3_front_open(&front, plugins, copy, NODE_BYTES) == N3_OK);
    CHECK(n3_receiver_open(&receiver, copy, NODE_BYTES) == N3_ERR_MISSING);
    CHECK(n3_front_open(&front, plugins, copy, NODE_BYTES - 400) == N3_ERR_BUNDLE); /* cut short */
    CHECK(n3_front_open(&front, plugins, copy, 6) == N3_ERR_BUNDLE);
    copy[0] = 'X';
    CHECK(n3_front_open(&front, plugins, copy, NODE_BYTES) == N3_ERR_BUNDLE);
    copy[0] = 'N';
    copy[4] = 2; /* a format version this runtime does not read: unsupported, not damaged (decision 85) */
    CHECK(n3_front_open(&front, plugins, copy, NODE_BYTES) == N3_ERR_UNSUPPORTED);
    copy[4] = 1;
    copy[16 + 92 + 8 + 3] = 13; /* the first layer claims 13 output channels: the blob no longer has its digest */
    CHECK(n3_front_open(&front, plugins, copy, NODE_BYTES) == N3_ERR_BUNDLE);
    memcpy(copy + 1, node, NODE_BYTES);
    CHECK(n3_front_open(&front, plugins, copy + 1, NODE_BYTES) == N3_ERR_UNSUPPORTED); /* not aligned */
}

static void test_malformed_messages_are_rejected(void)
{
    n3_receiver_t receiver;
    n3_round_t round;
    n3_header_t header;
    int32_t sums[FEATURES];
    uint8_t bad[MESSAGE];

    CHECK(n3_receiver_open(&receiver, receiver_bundle, RECEIVER_BYTES) == N3_OK);
    CHECK(n3_receiver_begin(&receiver, &round, sums, round_memory, sizeof round_memory) == N3_OK);
    CHECK(n3_message_check(messages[0][0], MESSAGE, &header) == N3_OK && header.sequence == 65530);
    CHECK(n3_receiver_hear(&receiver, &round, sums, messages[0][0], 5) == N3_ERR_MESSAGE);
    CHECK(n3_receiver_hear(&receiver, &round, sums, messages[0][0], MESSAGE - 1) == N3_ERR_MESSAGE);
    memcpy(bad, messages[0][0], MESSAGE);
    bad[9] = 0; /* a section with no values */
    CHECK(n3_receiver_hear(&receiver, &round, sums, bad, MESSAGE) == N3_ERR_MESSAGE);
    memcpy(bad, messages[0][0], MESSAGE);
    bad[118] = 1; /* the columnar port twice */
    CHECK(n3_receiver_hear(&receiver, &round, sums, bad, MESSAGE) == N3_ERR_MESSAGE);
    memcpy(bad, messages[0][0], MESSAGE);
    bad[5] = 0; /* kind 0 is reserved */
    CHECK(n3_receiver_hear(&receiver, &round, sums, bad, MESSAGE) == N3_ERR_MESSAGE);
    memcpy(bad, messages[0][0], MESSAGE);
    bad[0] = 99; /* nobody this receiver knows */
    CHECK(n3_receiver_hear(&receiver, &round, sums, bad, MESSAGE) == N3_ERR_IGNORED);
    bad[0] = 1;
    bad[5] = N3_KIND_HEARTBEAT;
    CHECK(n3_receiver_hear(&receiver, &round, sums, bad, MESSAGE) == N3_ERR_IGNORED);
    CHECK(n3_receiver_hear(&receiver, &round, sums, messages[0][0], MESSAGE - 20) == N3_ERR_IGNORED); /* too few units */
    {
        uint8_t k;
        for (k = 0; k < 2; k++) {
            CHECK(round.heard[k] == 0); /* nothing above was counted */
        }
    }
}

/* protocol.md, 4: every section with a port id of 1 to 254 holds codes, whatever plug-in declared it; 0 and 255
 * (an extension) are skipped. */
static void test_any_port_id_is_read_and_0_and_255_are_skipped(void)
{
    n3_receiver_t receiver;
    n3_round_t round;
    int32_t as_sent[FEATURES], renamed[FEATURES];
    uint8_t message[MESSAGE + 3], codes[FEATURES], again[FEATURES];
    size_t count = 0, n = 0;

    CHECK(n3_receiver_open(&receiver, receiver_bundle, RECEIVER_BYTES) == N3_OK);
    CHECK(n3_receiver_begin(&receiver, &round, as_sent, round_memory, sizeof round_memory) == N3_OK);
    CHECK(n3_receiver_hear(&receiver, &round, as_sent, messages[0][0], MESSAGE) == N3_OK);
    memcpy(message, messages[0][0], MESSAGE);
    message[8] = 3;
    message[118] = 254;
    message[MESSAGE] = 255; /* an extension section after the ports */
    message[MESSAGE + 1] = 2;
    message[MESSAGE + 2] = 0xAB;
    CHECK(n3_receiver_begin(&receiver, &round, renamed, round_memory, sizeof round_memory) == N3_OK);
    CHECK(n3_receiver_hear(&receiver, &round, renamed, message, sizeof message) == N3_OK);
    CHECK(memcmp(as_sent, renamed, sizeof as_sent) == 0);
    CHECK(n3_message_codes(messages[0][0], MESSAGE, codes, sizeof codes, &count) == N3_OK && count == FEATURES);
    CHECK(n3_message_codes(message, sizeof message, again, sizeof again, &n) == N3_OK && n == FEATURES);
    CHECK(memcmp(codes, again, FEATURES) == 0);
    message[8] = 0; /* skipped: the sender's units then fall short */
    CHECK(n3_receiver_begin(&receiver, &round, renamed, round_memory, sizeof round_memory) == N3_OK);
    CHECK(n3_receiver_hear(&receiver, &round, renamed, message, sizeof message) == N3_ERR_IGNORED);
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s <vectors root>\n", argv[0]);
        return 2;
    }
    load_vectors(argv[1]);
    test_arithmetic_examples();
    test_the_slice_reproduces_the_golden_vectors();
    test_the_calibration_update_reproduces_the_golden_vectors();
    test_damaged_bundles_are_rejected();
    test_malformed_messages_are_rejected();
    test_any_port_id_is_read_and_0_and_255_are_skipped();
    return report("test_slice");
}
