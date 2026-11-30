/* A resolver's ticks on a device of its own against the resolver vector sets (spec/vectors/README.md), a reader's
 * learning (arithmetic.md, 16e), and what a resolver refuses.
 *
 *   test_resolver <vectors root> [resolver set ...]     (with no set named, resolver_v1 and reader_v1)
 */
#include "check.h"
#include "n3.h"

#define SET "resolver_v1" /* the tests after the replays use its bundle */
#define SLOT 140
#define REPORT 20
#define MAX_TICKS 600 /* a replayed set's largest sizes */
#define MAX_SLOTS 4
enum { OP_STEP, OP_MUTE = 3, OP_UNMUTE = 5, OP_WRONG = 6 };

static const char *const standard_sets[] = {SET, "reader_v1"};
static uint32_t bundle_words[4096], replay_words[4096];
static uint8_t ops[MAX_TICKS], heard[MAX_TICKS * MAX_SLOTS * SLOT], expected_out[MAX_TICKS * SLOT];
static uint8_t expected_report[MAX_TICKS * REPORT];
static char manifest[4096];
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

static void apply_op(uint8_t op, long muted)
{
    if (op == OP_MUTE) {
        CHECK(n3_resolver_mute(&resolver, &state, (uint8_t)muted) == N3_OK);
    } else if (op == OP_UNMUTE) {
        CHECK(n3_resolver_unmute(&resolver, &state, (uint8_t)muted) == N3_OK);
    } else if (op == OP_WRONG) {
        CHECK(n3_resolver_wrong(&resolver, &state) >= 0);
    }
}

static void test_the_resolver_reproduces_a_golden_stream(const char *root, const char *set)
{
    const uint8_t sender_type = N3_SENDER_RESOLVER;
    const uint8_t *replay = (const uint8_t *)replay_words, *messages[MAX_SLOTS];
    uint8_t out[SLOT], packed[REPORT];
    size_t replay_len, lengths[MAX_SLOTS], written = 0, n, ticks, slots, t, s;
    long muted, device;
    n3_resolver_report_t report;
    n3_rhythm_t rhythm;

    load_manifest(root, set, manifest, sizeof manifest);
    muted = manifest_number(manifest, "mute");
    device = manifest_number(manifest, "device");
    CHECK(muted >= 0 && muted <= 255 && device >= 0 && device <= 255);
    replay_len = load_bundle(root, set, "resolver.n3b", replay_words, sizeof replay_words);
    CHECK(n3_resolver_open(&resolver, replay, replay_len) == N3_OK);
    ticks = load_bundle(root, set, "ops.bin", ops, sizeof ops);
    slots = load_bundle(root, set, "heard.bin", heard, sizeof heard) / (ticks * SLOT);
    CHECK(slots <= MAX_SLOTS);
    CHECK(load_bundle(root, set, "out.bin", expected_out, sizeof expected_out) == ticks * SLOT);
    CHECK(load_bundle(root, set, "report.bin", expected_report, sizeof expected_report) == ticks * REPORT);
    n3_resolver_start(&resolver, &state);
    CHECK(n3_rhythm_start(&rhythm, (uint8_t)device, resolver.heartbeat_ticks, resolver.period_tenths,
                          &resolver.sender_id, &sender_type, 1) == N3_OK);
    CHECK(n3_resolver_step(&resolver, &state, messages, lengths, 0, out, 20, &written, &report) == N3_ERR_BUFFER);
    CHECK(state.counters.ticks == 0); /* a refused tick leaves the resolver as it was */
    for (t = 0; t < ticks; t++) {
        apply_op(ops[t], muted);
        for (n = 0, s = 0; s < slots; s++) {
            const uint8_t *slot = heard + (t * slots + s) * SLOT;
            if (slot[0] != 0) {
                messages[n] = slot + 1;
                lengths[n++] = slot[0];
            }
        }
        (void)n3_rhythm_tick(&rhythm);
        CHECK(n3_resolver_step(&resolver, &state, messages, lengths, n, out, sizeof out, &written, &report) == N3_OK);
        if (written != 0) {
            CHECK(n3_rhythm_transmitted(&rhythm, resolver.sender_id) == N3_OK);
        }
        if (n3_rhythm_end_tick(&rhythm) == 1) {
            CHECK(written == 0);
            CHECK(n3_rhythm_heartbeat(&rhythm, report.card, out, sizeof out, &written) == N3_OK);
        }
        pack_report(&report, packed);
        CHECK(memcmp(packed, expected_report + t * REPORT, REPORT) == 0);
        CHECK(written == expected_out[t * SLOT] && memcmp(out, expected_out + t * SLOT + 1, written) == 0);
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

static void test_a_reader_learns_only_from_its_mistakes(const char *root)
{
    static uint8_t first[MAX_SLOTS * SLOT];
    const uint8_t *reader = (const uint8_t *)replay_words, *messages[MAX_SLOTS];
    size_t len, lengths[MAX_SLOTS], written, n = 0, s;
    uint8_t out[SLOT];
    n3_resolver_report_t report;
    n3_resolver_state_t blank, before;

    CHECK(n3_resolver_open(&resolver, bundle, bundle_len) == N3_OK); /* resolver_v1 does not learn */
    n3_resolver_start(&resolver, &state);
    CHECK(n3_resolver_wrong(&resolver, &state) == N3_ERR_MISSING);
    CHECK(n3_resolver_correct(&resolver, &state, 1) == N3_ERR_MISSING);

    len = load_bundle(root, "reader_v1", "resolver.n3b", replay_words, sizeof replay_words);
    CHECK(n3_resolver_open(&resolver, reader, len) == N3_OK);
    CHECK(resolver.learns && resolver.rebase_shift == 8 && resolver.step == 128);
    memset(&blank, 0, sizeof blank);
    CHECK(n3_resolver_wrong(&resolver, &blank) == N3_ERR_STATE);
    CHECK(n3_resolver_wrong(NULL, &blank) == N3_ERR_ARGUMENT);
    n3_resolver_start(&resolver, &state);
    CHECK(n3_resolver_wrong(&resolver, &state) == 0); /* no decision yet: nothing to correct */

    CHECK(load_bundle(root, "reader_v1", "heard.bin", heard, sizeof heard) % SLOT == 0);
    memcpy(first, heard, 2 * SLOT); /* the set's first tick: the node's message and no heartbeat yet */
    for (s = 0; s < 2; s++) {
        if (first[s * SLOT] != 0) {
            messages[n] = first + s * SLOT + 1;
            lengths[n++] = first[s * SLOT];
        }
    }
    CHECK(n3_resolver_step(&resolver, &state, messages, lengths, n, out, sizeof out, &written, &report) == N3_OK);
    CHECK(report.decision == 0); /* the empty readout reads its first class */
    before = state;
    CHECK(n3_resolver_correct(&resolver, &state, 2) == N3_ERR_ARGUMENT);
    CHECK(n3_resolver_correct(&resolver, &state, 0) == 0);
    CHECK(memcmp(&before, &state, sizeof state) == 0); /* only a mistake changes the readout */
    CHECK(n3_resolver_wrong(&resolver, &state) == 1);
    CHECK(memcmp(before.weights, state.weights, sizeof state.weights) != 0 ||
          memcmp(before.bias, state.bias, sizeof state.bias) != 0);
    CHECK(state.bias[1] > before.bias[1] && state.bias[0] <= before.bias[0]);
}

int main(int argc, char **argv)
{
    int k;
    if (argc < 2) {
        fprintf(stderr, "usage: %s <vectors root> [resolver set ...]\n", argv[0]);
        return 2;
    }
    bundle_len = load_bundle(argv[1], SET, "resolver.n3b", bundle_words, sizeof bundle_words);
    for (k = 0; argc == 2 && k < (int)(sizeof standard_sets / sizeof standard_sets[0]); k++) {
        test_the_resolver_reproduces_a_golden_stream(argv[1], standard_sets[k]);
    }
    for (k = 2; k < argc; k++) {
        test_the_resolver_reproduces_a_golden_stream(argv[1], argv[k]);
    }
    test_a_resolver_refuses_misuse(argv[1]);
    test_a_reader_learns_only_from_its_mistakes(argv[1]);
    return report("test_resolver");
}
