/* Robustness (docs/Robustness.md): a caller's mistakes are refused with an error, never a crash, and nothing a radio or
 * a damaged bundle can deliver crashes the runtime or leaves undefined behaviour (the sanitiser build checks that).
 *
 *   test_robust <vectors root> [seed]
 *
 * Fuzzing is deterministic (xorshift32; the seed is fixed unless given), so a failure always reproduces. A longer
 * campaign: build with -DBUNDLE_MUTATIONS=... -DMESSAGE_MUTATIONS=... and run with several seeds.
 */
#include "check.h"
#include "n3.h"

#define SET "node_v1"
#define TICKS 360
#define SLOTS 3
#define SLOT 140
#define INPUT 196
#ifndef BUNDLE_MUTATIONS
#define BUNDLE_MUTATIONS 3000
#endif
#ifndef MESSAGE_MUTATIONS
#define MESSAGE_MUTATIONS 20000
#endif
#define MAX_MESSAGE 300

static uint32_t bundle_words[16384], mutated_words[16384];
static uint8_t inputs[TICKS][INPUT], heard[TICKS][SLOTS][SLOT];
static const uint8_t *bundle = (const uint8_t *)bundle_words;
static uint8_t *mutated = (uint8_t *)mutated_words;
static size_t bundle_len;
static n3_node_t node;
static n3_node_state_t state;
static uint8_t scratch[4096], out[256];
static uint32_t rng = 2463534242u;

static uint32_t next(void)
{
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng;
}

static int is_error(int status)
{
    return status >= N3_ERR_STATE && status <= N3_ERR_BUNDLE;
}

static int step(const uint8_t *input, const uint8_t *const *messages, const size_t *lengths, size_t n)
{
    n3_report_t report;
    size_t written = 0;
    return n3_node_step(&node, &state, input, messages, lengths, n, scratch, sizeof scratch, out, sizeof out, &written,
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

    CHECK(n3_node_open(NULL, bundle, bundle_len) == N3_ERR_ARGUMENT);
    CHECK(n3_node_open(&node, NULL, bundle_len) == N3_ERR_ARGUMENT);
    CHECK(n3_node_open(&node, bundle, bundle_len) == N3_OK);
    n3_node_start(&node, NULL); /* nothing to start: no crash */
    n3_node_start(NULL, &state);
    n3_node_start(&node, &state);
    CHECK(n3_node_step(NULL, &state, inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, NULL, inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, &state, NULL, NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, &state, inputs[0], NULL, NULL, 1, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT); /* one message announced, none given */
    CHECK(n3_node_step(&node, &state, inputs[0], NULL, NULL, 0, NULL, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, &state, inputs[0], NULL, NULL, 0, scratch, sizeof scratch, NULL, sizeof out, &written,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, &state, inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, NULL,
                       &report) == N3_ERR_ARGUMENT);
    CHECK(n3_node_step(&node, &state, inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       NULL) == N3_ERR_ARGUMENT);
    CHECK(state.rhythm.ticks == 0); /* every refusal left the node as it was */
    CHECK(step(inputs[0], messages, lengths, 1) == N3_OK); /* a NULL message in the list is skipped */
    CHECK(n3_node_check_canaries(&node, &state, NULL, sizeof scratch) == N3_ERR_ARGUMENT);
    CHECK(n3_node_check_canaries(NULL, &state, scratch, sizeof scratch) == N3_ERR_ARGUMENT);
    CHECK(n3_node_rollback(&node, NULL) == N3_ERR_ARGUMENT);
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
    CHECK(n3_node_open(&node, bundle, bundle_len) == N3_OK);
    CHECK(n3_node_step(&node, &blank, inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_ERR_STATE);
    CHECK(n3_node_check_canaries(&node, &blank, scratch, sizeof scratch) == N3_ERR_STATE);
    CHECK(n3_node_mute(&node, &blank, 2) == N3_ERR_STATE);
    n3_node_start(&node, &blank);
    CHECK(n3_node_step(&node, &blank, inputs[0], NULL, NULL, 0, scratch, sizeof scratch, out, sizeof out, &written,
                       &report) == N3_OK);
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

static void test_damaged_bundles_are_refused_or_run_safely(void)
{
    int k, t, opened = 0, refused = 0;
    for (k = 0; k < BUNDLE_MUTATIONS; k++) {
        size_t len = bundle_len;
        int status;
        memcpy(mutated, bundle, bundle_len);
        mutate(mutated, len);
        if (next() % 4 == 0) {
            len = next() % bundle_len; /* cut short */
        }
        status = n3_node_open(&node, mutated, len);
        CHECK(status == N3_OK || is_error(status));
        if (status != N3_OK) {
            refused++;
            continue;
        }
        opened++;
        n3_node_start(&node, &state);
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

    CHECK(n3_node_open(&node, bundle, bundle_len) == N3_OK);
    n3_node_start(&node, &state);
    for (k = 0; k < MESSAGE_MUTATIONS; k++) {
        const uint8_t *slot = heard[next() % TICKS][next() % SLOTS];
        size_t len = slot[0] ? slot[0] : 1 + next() % SLOT;
        if (next() % 8 == 0) { /* entirely random bytes, of any length up to a radio frame and beyond */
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
        CHECK(status == N3_OK || status == N3_ERR_MESSAGE);
        status = n3_message_codes(message, len, codes, sizeof codes, &count);
        CHECK(status == N3_OK || is_error(status));
        status = n3_calibration_read(message, len, &header, &version, &first, &fragment_count, &mean, &spread);
        CHECK(status == N3_OK || is_error(status));
        status = step(inputs[k % TICKS], messages, lengths, 1);
        CHECK(status == N3_OK);
    }
}

int main(int argc, char **argv)
{
    const char *root = argc > 1 ? argv[1] : "../spec/vectors";
    if (argc > 2 && strtoul(argv[2], NULL, 10) != 0) {
        rng = (uint32_t)strtoul(argv[2], NULL, 10);
    }
    bundle_len = load_bundle(root, SET, "node.n3b", bundle_words, sizeof bundle_words);
    load_file(root, SET, "inputs.bin", inputs, sizeof inputs);
    load_file(root, SET, "heard.bin", heard, sizeof heard);
    test_null_arguments_are_refused_not_followed();
    test_a_state_that_was_never_started_is_refused();
    test_damaged_bundles_are_refused_or_run_safely();
    test_any_message_is_heard_safely();
    return report("test_robust");
}
