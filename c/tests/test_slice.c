/* The vertical slice against spec/vectors/slice_v1, and the rejections the runtime owes its callers.
 *
 *   test_slice <vectors root>
 */
#include "check.h"
#include "n3.h"

#define SET "slice_v1"
#define EVENTS 64
#define SENDERS 2
#define INPUT 196
#define COLUMNAR 216
#define WIDE 36
#define MESSAGE 138
#define FEATURES 252
#define CLASSES 10
#define NODE_BYTES 3108
#define RECEIVER_BYTES 4604

static uint32_t node_words[NODE_BYTES / 4 + 1], receiver_words[RECEIVER_BYTES / 4 + 1], copy_words[NODE_BYTES / 4 + 2];
static uint8_t inputs[EVENTS][SENDERS][INPUT], present[EVENTS][SENDERS], columnar[EVENTS][SENDERS][COLUMNAR];
static uint8_t messages[EVENTS][SENDERS][MESSAGE], decisions[EVENTS];
static int32_t wide[EVENTS][SENDERS][WIDE], logits[EVENTS][CLASSES];
static int16_t features[EVENTS][FEATURES];
static const uint8_t *node = (const uint8_t *)node_words, *receiver_bundle = (const uint8_t *)receiver_words;
static const uint8_t sender_ids[SENDERS] = {1, 2};

static void load_vectors(const char *root)
{
    load_file(root, SET, "node.n3b", node_words, NODE_BYTES);
    load_file(root, SET, "receiver.n3b", receiver_words, RECEIVER_BYTES);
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
    n3_core_t core;
    n3_ports_t ports;
    n3_receiver_t receiver;
    n3_round_t round;
    uint8_t scratch[4096], codes[FEATURES], message[MESSAGE];
    int32_t wide_out[WIDE], sums[FEATURES], logits_out[CLASSES];
    const uint8_t *columnar_out = NULL;
    size_t written = 0;
    int e, s, j, decision;

    CHECK(n3_core_open(&core, node, NODE_BYTES, N3_TAG_CORE) == N3_OK);
    CHECK(n3_ports_open(&ports, node, NODE_BYTES) == N3_OK);
    CHECK(n3_receiver_open(&receiver, receiver_bundle, RECEIVER_BYTES) == N3_OK);
    CHECK(core.columnar_units == COLUMNAR && core.wide_units == WIDE && ports.units == FEATURES);
    CHECK(core.scratch_bytes == 2352 && n3_message_size(&ports) == MESSAGE); /* the largest activation map */
    CHECK(receiver.n_features == FEATURES && receiver.n_classes == CLASSES && receiver.n_senders == SENDERS);
    CHECK(n3_core_run(&core, inputs[0][0], scratch, core.scratch_bytes - 1, &columnar_out, wide_out) == N3_ERR_BUFFER);

    for (e = 0; e < EVENTS; e++) {
        n3_receiver_begin(&receiver, &round, sums);
        for (s = 0; s < SENDERS; s++) {
            n3_header_t header;
            header.sender_id = sender_ids[s];
            header.node_type = N3_NODE_IMAGERY;
            header.sequence = (uint16_t)(65530 + e);
            header.confidence = 0;
            header.kind = N3_KIND_PORTS;
            header.trace_id = (uint16_t)(e * 257);
            CHECK(n3_core_run(&core, inputs[e][s], scratch, sizeof scratch, &columnar_out, wide_out) == N3_OK);
            CHECK(memcmp(columnar_out, columnar[e][s], COLUMNAR) == 0);
            CHECK(memcmp(wide_out, wide[e][s], sizeof wide_out) == 0);
            CHECK(n3_ports_encode(&ports, columnar_out, COLUMNAR, wide_out, WIDE, codes, sizeof codes) == N3_OK);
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

static void test_damaged_bundles_are_rejected(void)
{
    n3_core_t core;
    n3_receiver_t receiver;
    uint8_t *copy = (uint8_t *)copy_words;

    memcpy(copy, node, NODE_BYTES);
    CHECK(n3_core_open(&core, copy, NODE_BYTES, N3_TAG_CORE) == N3_OK);
    CHECK(n3_receiver_open(&receiver, copy, NODE_BYTES) == N3_ERR_MISSING);
    CHECK(n3_core_open(&core, copy, NODE_BYTES - 400, N3_TAG_CORE) == N3_ERR_BUNDLE); /* cut short */
    CHECK(n3_core_open(&core, copy, 6, N3_TAG_CORE) == N3_ERR_BUNDLE);
    copy[0] = 'X';
    CHECK(n3_core_open(&core, copy, NODE_BYTES, N3_TAG_CORE) == N3_ERR_BUNDLE);
    copy[0] = 'N';
    copy[4] = 2; /* a format this runtime does not know */
    CHECK(n3_core_open(&core, copy, NODE_BYTES, N3_TAG_CORE) == N3_ERR_BUNDLE);
    copy[4] = 1;
    copy[16 + 8 + 3] = 13; /* the first layer claims 13 output channels: its arrays no longer fit the next layer */
    CHECK(n3_core_open(&core, copy, NODE_BYTES, N3_TAG_CORE) == N3_ERR_BUNDLE);
    memcpy(copy + 1, node, NODE_BYTES);
    CHECK(n3_core_open(&core, copy + 1, NODE_BYTES, N3_TAG_CORE) == N3_ERR_UNSUPPORTED); /* not aligned */
}

static void test_malformed_messages_are_rejected(void)
{
    n3_receiver_t receiver;
    n3_round_t round;
    n3_header_t header;
    int32_t sums[FEATURES];
    uint8_t bad[MESSAGE];

    CHECK(n3_receiver_open(&receiver, receiver_bundle, RECEIVER_BYTES) == N3_OK);
    n3_receiver_begin(&receiver, &round, sums);
    CHECK(n3_message_check(messages[0][0], MESSAGE, &header) == N3_OK && header.sequence == 65530);
    CHECK(n3_receiver_hear(&receiver, &round, sums, messages[0][0], 5) == N3_ERR_MESSAGE);
    CHECK(n3_receiver_hear(&receiver, &round, sums, messages[0][0], MESSAGE - 1) == N3_ERR_MESSAGE);
    memcpy(bad, messages[0][0], MESSAGE);
    bad[9] = 0; /* a section with no values */
    CHECK(n3_receiver_hear(&receiver, &round, sums, bad, MESSAGE) == N3_ERR_MESSAGE);
    memcpy(bad, messages[0][0], MESSAGE);
    bad[118] = N3_PORT_COLUMNAR; /* the columnar port twice */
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
    CHECK(round.heard == 0); /* nothing above was counted */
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
    test_damaged_bundles_are_rejected();
    test_malformed_messages_are_rejected();
    return report("test_slice");
}
