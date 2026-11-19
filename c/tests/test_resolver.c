/* A resolver's ticks on a device of its own against spec/vectors/resolver_v1, and what it refuses.
 *
 *   test_resolver <vectors root>
 */
#include "check.h"
#include "n3.h"

#define SET "resolver_v1"
#define TICKS 360
#define SLOTS 4
#define SLOT 140
#define REPORT 20
#define MUTED_SENDER 2
#define DEVICE 60 /* the vectors' device (manifest settings) */
enum { OP_STEP, OP_MUTE = 3, OP_UNMUTE = 5 };

static uint32_t bundle_words[4096];
static uint8_t ops[TICKS], heard[TICKS][SLOTS][SLOT], expected_out[TICKS][SLOT], expected_report[TICKS][REPORT];
static const uint8_t *bundle = (const uint8_t *)bundle_words;
static size_t bundle_len;
static n3_resolver_t resolver;
static n3_resolver_state_t state;

static void pack_report(const n3_resolver_report_t *r, uint8_t *packed)
{
    packed[0] = r->decision;
    packed[1] = r->role;
    packed[2] = r->used;
    packed[3] = r->sent;
    memcpy(packed + 4, r->card, N3_CARD_BYTES);
}

static void test_the_resolver_reproduces_the_golden_stream(void)
{
    const uint8_t sender_type = N3_SENDER_RESOLVER;
    uint8_t out[SLOT], packed[REPORT];
    const uint8_t *messages[SLOTS];
    size_t lengths[SLOTS], written = 0, n;
    n3_resolver_report_t report;
    n3_rhythm_t rhythm;
    int t, s;

    CHECK(n3_resolver_open(&resolver, bundle, bundle_len) == N3_OK);
    CHECK(resolver.sender_id == 24 && resolver.task == 1 && resolver.receiver.n_classes == 10);
    n3_resolver_start(&resolver, &state);
    CHECK(n3_rhythm_start(&rhythm, DEVICE, resolver.heartbeat_ticks, resolver.period_tenths, &resolver.sender_id,
                          &sender_type, 1) == N3_OK);
    CHECK(n3_resolver_step(&resolver, &state, messages, lengths, 0, out, 20, &written, &report) == N3_ERR_BUFFER);
    CHECK(state.counters.ticks == 0); /* a refused tick leaves the resolver as it was */
    for (t = 0; t < TICKS; t++) {
        if (ops[t] == OP_MUTE) {
            CHECK(n3_resolver_mute(&resolver, &state, MUTED_SENDER) == N3_OK);
        } else if (ops[t] == OP_UNMUTE) {
            CHECK(n3_resolver_unmute(&resolver, &state, MUTED_SENDER) == N3_OK);
        }
        for (n = 0, s = 0; s < SLOTS; s++) {
            if (heard[t][s][0] != 0) {
                messages[n] = heard[t][s] + 1;
                lengths[n++] = heard[t][s][0];
            }
        }
        (void)n3_rhythm_tick(&rhythm);
        CHECK(n3_resolver_step(&resolver, &state, messages, lengths, n, out, sizeof out, &written, &report) == N3_OK);
        if (written != 0) {
            CHECK(n3_rhythm_transmitted(&rhythm, resolver.sender_id) == N3_OK);
        }
        if (n3_rhythm_end_tick(&rhythm) == 1) {
            CHECK(written == 0);
            CHECK(n3_rhythm_heartbeat(&rhythm, report.card, out, sizeof out, &written) ==
                  N3_OK);
        }
        pack_report(&report, packed);
        CHECK(memcmp(packed, expected_report[t], REPORT) == 0);
        CHECK(written == expected_out[t][0] && memcmp(out, expected_out[t] + 1, written) == 0);
    }
    CHECK(n3_resolver_mute(&resolver, &state, 77) == N3_ERR_MISSING);
}

static void test_a_resolver_refuses_misuse(const char *root)
{
    static uint32_t words[2048];
    const uint8_t *none[1] = {NULL};
    size_t lengths[1] = {10}, written = 0;
    uint8_t out[64], card[N3_CARD_BYTES];
    n3_resolver_state_t blank;
    n3_resolver_report_t report;
    n3_resolver_t other;
    size_t len;

    CHECK(n3_resolver_open(NULL, bundle, bundle_len) == N3_ERR_ARGUMENT);
    CHECK(n3_resolver_open(&other, NULL, bundle_len) == N3_ERR_ARGUMENT);
    len = load_bundle(root, "slice_v1", "receiver.n3b", words, sizeof words); /* a receiver without RESOLVER */
    CHECK(n3_resolver_open(&other, (const uint8_t *)words, len) == N3_ERR_MISSING);
    CHECK(n3_resolver_open(&other, bundle, bundle_len) == N3_OK);
    memset(&blank, 0, sizeof blank);
    CHECK(n3_resolver_step(&other, &blank, NULL, NULL, 0, out, sizeof out, &written, &report) == N3_ERR_STATE);
    CHECK(n3_resolver_mute(&other, &blank, 2) == N3_ERR_STATE);
    n3_resolver_start(&other, &blank);
    CHECK(n3_resolver_step(&other, &blank, NULL, NULL, 1, out, sizeof out, &written, &report) == N3_ERR_ARGUMENT);
    CHECK(n3_resolver_step(&other, &blank, NULL, NULL, 0, NULL, sizeof out, &written, &report) == N3_ERR_ARGUMENT);
    CHECK(n3_resolver_step(&other, &blank, NULL, NULL, 0, out, sizeof out, NULL, &report) == N3_ERR_ARGUMENT);
    CHECK(n3_resolver_step(&other, &blank, NULL, NULL, 0, out, sizeof out, &written, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_resolver_step(NULL, &blank, NULL, NULL, 0, out, sizeof out, &written, &report) == N3_ERR_ARGUMENT);
    CHECK(blank.counters.ticks == 0);
    CHECK(n3_resolver_step(&other, &blank, none, lengths, 1, out, sizeof out, &written, &report) == N3_OK);
    CHECK(report.decision == N3_NO_DECISION && report.used == 0 && written == 0); /* nobody heard: nothing to say */
    CHECK(n3_resolver_unmute(NULL, &blank, 2) == N3_ERR_ARGUMENT);
    n3_resolver_card(&other, NULL, card);
    n3_resolver_card(NULL, &blank, card);
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s <vectors root>\n", argv[0]);
        return 2;
    }
    bundle_len = load_bundle(argv[1], SET, "resolver.n3b", bundle_words, sizeof bundle_words);
    load_file(argv[1], SET, "ops.bin", ops, sizeof ops);
    load_file(argv[1], SET, "heard.bin", heard, sizeof heard);
    load_file(argv[1], SET, "out.bin", expected_out, sizeof expected_out);
    load_file(argv[1], SET, "report.bin", expected_report, sizeof expected_report);
    test_the_resolver_reproduces_the_golden_stream();
    test_a_resolver_refuses_misuse(argv[1]);
    return report("test_resolver");
}
