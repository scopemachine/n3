/* The device loop (arithmetic.md, 16h) against device_v1 (spec/vectors/README.md): the demo's device bundle, its
 * readings and presses, every tick and every night; then the wiring, and what the device refuses.
 *
 *   test_device <vectors root>
 */
#include <stdint.h>

#include "check.h"
#include "n3.h"
#include "n3_plugins.h"

#define SET "device_v1"
#define TICKS 1801
#define INPUTS 2
#define OUTPUTS 2
#define FEEDBACK 2
#define NODES 4
#define READERS 2
#define NIGHTS 3
#define SLOT 140
#define NODE_REPORT 32
#define READER_REPORT 20
#define FIELDS 6
#define NOTHING 255

static const char *const input_names[INPUTS] = {"light-window", "light-lamp"};
static const char *const output_names[OUTPUTS] = {"night-light", "reading-light"};
static const char *const feedback_names[FEEDBACK] = {"button-1", "button-2"};

static uint32_t bundle_words[8192];
static const uint8_t *bundle = (const uint8_t *)bundle_words;
static size_t bundle_len;
static int32_t readings[TICKS * INPUTS];
static uint8_t presses[TICKS * FEEDBACK], want_decisions[TICKS * OUTPUTS], want_acted[TICKS * OUTPUTS];
static uint8_t want_nodes[TICKS * NODES * NODE_REPORT], want_readers[TICKS * READERS * READER_REPORT];
static uint8_t want_heartbeat[TICKS * SLOT];
static int32_t want_nights[NIGHTS * NODES * FIELDS];
static n3_device_t device;
static n3_device_kept_t kept;
static n3_device_report_t tick;
static size_t now_tick;
static uint8_t acted[OUTPUTS];

static int32_t read_input(void *context)
{
    return readings[now_tick * INPUTS + (size_t)(uintptr_t)context];
}

static void act(void *context, uint8_t decision)
{
    acted[(uintptr_t)context] = decision;
}

static void pack_node(const n3_report_t *r, uint8_t *packed)
{
    memset(packed, 0, NODE_REPORT);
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

static void check_night(const n3_health_report_t *health, const int32_t *want)
{
    size_t k;
    CHECK(health->n_nodes == NODES);
    for (k = 0; k < NODES; k++) {
        const n3_health_line_t *line = &health->nodes[k];
        const int32_t *w = want + k * FIELDS;
        CHECK(line->worth == w[0] && line->inward == w[1] && line->between == w[2]);
        CHECK(line->baseline == w[3] && line->severity == w[4] && line->flags == w[5]);
    }
}

static void wire(void)
{
    uintptr_t k;
    for (k = 0; k < INPUTS; k++) {
        CHECK(n3_device_input(&device, input_names[k], read_input, (void *)k) == N3_OK);
    }
    for (k = 0; k < OUTPUTS; k++) {
        CHECK(n3_device_output(&device, output_names[k], act, (void *)k) == N3_OK);
    }
}

static void test_the_device_reproduces_the_golden_ticks(const char *root)
{
    uint8_t packed[NODE_REPORT];
    int handles[FEEDBACK];
    size_t night = 0, k;

    load_file(root, SET, "readings.bin", readings, sizeof readings);
    load_file(root, SET, "presses.bin", presses, sizeof presses);
    load_file(root, SET, "decisions.bin", want_decisions, sizeof want_decisions);
    load_file(root, SET, "acted.bin", want_acted, sizeof want_acted);
    load_file(root, SET, "nodes.bin", want_nodes, sizeof want_nodes);
    load_file(root, SET, "readers.bin", want_readers, sizeof want_readers);
    load_file(root, SET, "heartbeat.bin", want_heartbeat, sizeof want_heartbeat);
    load_file(root, SET, "nights.bin", want_nights, sizeof want_nights);
    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_OK);
    wire();
    for (k = 0; k < FEEDBACK; k++) {
        handles[k] = n3_device_feedback(&device, feedback_names[k]);
        CHECK(handles[k] == (int)k);
    }
    for (now_tick = 0; now_tick < TICKS; now_tick++) {
        const uint8_t *beat = want_heartbeat + now_tick * SLOT;
        memset(acted, NOTHING, sizeof acted);
        for (k = 0; k < FEEDBACK; k++) {
            if (presses[now_tick * FEEDBACK + k]) {
                CHECK(n3_device_wrong(&device, handles[k]) == N3_OK);
            }
        }
        CHECK(n3_device_tick(&device, &tick) == N3_OK);
        if (tick.night && night < NIGHTS) {
            check_night(&tick.health, want_nights + night * NODES * FIELDS);
            night++;
        }
        CHECK(memcmp(tick.decisions, want_decisions + now_tick * OUTPUTS, OUTPUTS) == 0);
        CHECK(memcmp(acted, want_acted + now_tick * OUTPUTS, OUTPUTS) == 0);
        for (k = 0; k < NODES; k++) {
            pack_node(&tick.nodes[k], packed);
            CHECK(memcmp(packed, want_nodes + (now_tick * NODES + k) * NODE_REPORT, NODE_REPORT) == 0);
        }
        for (k = 0; k < READERS; k++) {
            pack_reader(&tick.readers[k], packed);
            CHECK(memcmp(packed, want_readers + (now_tick * READERS + k) * READER_REPORT, READER_REPORT) == 0);
        }
        CHECK(tick.heartbeat_len == beat[0]);
        CHECK(tick.heartbeat_len == 0 || memcmp(tick.heartbeat, beat + 1, tick.heartbeat_len) == 0);
    }
    CHECK(night == NIGHTS);
}

static void test_the_wiring_and_what_the_device_refuses(void)
{
    static n3_device_t blank;
    static uint32_t copy_words[8192];
    uint8_t *copy = (uint8_t *)copy_words;

    CHECK(n3_device_open(NULL, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_ERR_ARGUMENT);
    CHECK(n3_device_open(&device, NULL, bundle_len, &n3_standard_plugins, &kept) == N3_ERR_ARGUMENT);
    CHECK(n3_device_open(&device, bundle, bundle_len, NULL, &kept) == N3_ERR_ARGUMENT);
    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, NULL) == N3_ERR_ARGUMENT); /* natural */
    CHECK(n3_device_tick(&device, &tick) == N3_ERR_STATE); /* a refused open leaves nothing to run */
    CHECK(n3_device_tick(&blank, &tick) == N3_ERR_STATE);
    CHECK(n3_device_wrong(&blank, 0) == N3_ERR_STATE);
    memcpy(copy, bundle, bundle_len);
    copy[0] ^= 0xFF;
    CHECK(n3_device_open(&device, copy, bundle_len, &n3_standard_plugins, &kept) == N3_ERR_BUNDLE);

    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_OK);
    CHECK(n3_device_tick(&device, &tick) == N3_ERR_STATE); /* no input wired yet */
    CHECK(n3_device_input(&device, "light-window", read_input, (void *)0) == N3_OK);
    CHECK(n3_device_tick(&device, &tick) == N3_ERR_STATE); /* the lamp's is not */
    CHECK(n3_device_input(&device, "sound", read_input, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_input(&device, "light-window-and-more", read_input, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_input(&device, "light", read_input, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_input(&device, "light-lamp", NULL, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_output(&device, "night", act, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_feedback(&device, "button-3") == N3_ERR_MISSING);
    CHECK(n3_device_feedback(&device, NULL) == N3_ERR_MISSING);
    CHECK(n3_device_wrong(&device, -1) == N3_ERR_ARGUMENT && n3_device_wrong(&device, FEEDBACK) == N3_ERR_ARGUMENT);
    CHECK(n3_device_input(&device, "light-lamp", read_input, (void *)1) == N3_OK);
    now_tick = 0;
    CHECK(n3_device_tick(&device, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_tick(&device, &tick) == N3_OK);       /* outputs need no action wired */
    CHECK(n3_device_missed(&device, 5) >= 0 && device.rhythm.ticks == 6);
    CHECK(n3_device_missed(NULL, 5) == N3_ERR_ARGUMENT);
}

/* arithmetic.md, 16h (decisions 45 and 52): a reset pends with its day weight and is taken at the next tick, before
 * that source's press; a press that was a mistake says so in the report's learnt bits. */
static void test_a_reset_is_taken_at_the_next_tick_and_presses_say_what_changed(void)
{
    static n3_device_t blank;
    int handle;

    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_OK);
    CHECK(n3_device_reset(&blank, 0, 3) == N3_ERR_STATE);
    CHECK(n3_device_reset(&device, -1, 3) == N3_ERR_ARGUMENT);
    CHECK(n3_device_reset(&device, FEEDBACK, 3) == N3_ERR_ARGUMENT);
    CHECK(n3_device_reset(&device, 0, 0) == N3_ERR_ARGUMENT);
    wire();
    handle = n3_device_feedback(&device, feedback_names[0]);
    CHECK(handle == 0);
    CHECK(n3_device_reset(&device, handle, 3) == N3_OK);
    now_tick = 0;
    CHECK(n3_device_tick(&device, &tick) == N3_OK && tick.resets == 1 && tick.presses == 0 && tick.learnt == 0);
    CHECK(n3_device_tick(&device, &tick) == N3_OK && tick.resets == 0);
    CHECK(n3_device_wrong(&device, handle) == N3_OK);
    CHECK(n3_device_tick(&device, &tick) == N3_OK && tick.presses == 1 && tick.learnt == 1); /* it folded a mistake */
    CHECK(n3_device_wrong(&device, handle) == N3_OK);
    CHECK(n3_device_reset(&device, handle, 3) == N3_OK);
    CHECK(n3_device_tick(&device, &tick) == N3_OK && tick.resets == 1 && tick.presses == 1);
}

static int same_readout(const n3_device_t *a, const n3_device_t *b, uint8_t k)
{
    return memcmp(a->reader_states[k].weights, b->reader_states[k].weights, sizeof a->reader_states[k].weights) == 0 &&
           memcmp(a->reader_states[k].bias, b->reader_states[k].bias, sizeof a->reader_states[k].bias) == 0;
}

static void teach(int handle, size_t count)
{
    size_t k;
    for (k = 0; k < count; k++) {
        CHECK(n3_device_wrong(&device, handle) == N3_OK);
        now_tick = k;
        CHECK(n3_device_tick(&device, &tick) == N3_OK);
    }
}

/* arithmetic.md, 16h: a forget pends like a reset and is taken at the next tick, before that source's reset and
 * press: its output's reader goes back to the readout its bundle gave it, and a natural reader's statistics empty. */
static void test_a_forget_goes_back_to_the_bundles_readout(void)
{
    static n3_device_t blank, fresh;
    static n3_device_kept_t fresh_kept;
    uint8_t k;
    int handle;

    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_OK);
    CHECK(n3_device_open(&fresh, bundle, bundle_len, &n3_standard_plugins, &fresh_kept) == N3_OK);
    k = device.output_reader[device.feedback_output[0]];
    CHECK(n3_device_forget(&blank, 0) == N3_ERR_STATE);
    CHECK(n3_device_forget(&device, -1) == N3_ERR_ARGUMENT);
    CHECK(n3_device_forget(&device, FEEDBACK) == N3_ERR_ARGUMENT);
    wire();
    handle = n3_device_feedback(&device, feedback_names[0]);
    teach(handle, 40);
    CHECK(!same_readout(&device, &fresh, k)); /* the presses taught it something */
    CHECK(n3_device_forget(&device, handle) == N3_OK);
    CHECK(n3_device_reset(&device, handle, 3) == N3_OK);
    CHECK(n3_device_tick(&device, &tick) == N3_OK && tick.forgets == 1 && tick.resets == 1 && tick.presses == 0);
    CHECK(same_readout(&device, &fresh, k));
    if (device.reader_kept[k] != 255) {
        CHECK(kept.natural[device.reader_kept[k]].count[0] == 0 && kept.natural[device.reader_kept[k]].count[1] == 0);
    }
    CHECK(n3_device_tick(&device, &tick) == N3_OK && tick.forgets == 0);
}

/* arithmetic.md, 16i: what the readers learnt goes out as bytes and comes back on a device of the same bundle; bytes
 * of another bundle, another version or a cut length are refused and change nothing. */
static void test_what_the_readers_learnt_is_saved_and_restored(void)
{
    static n3_device_t restored, blank;
    static n3_device_kept_t restored_kept;
    static uint8_t saved[N3_DEVICE_SAVE_MAX], bad[N3_DEVICE_SAVE_MAX];
    size_t len = 0, probed = 0, k, differing = 0;

    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_OK);
    wire();
    teach(n3_device_feedback(&device, feedback_names[0]), 40);
    teach(n3_device_feedback(&device, feedback_names[1]), 40);
    CHECK(n3_device_save(&blank, saved, sizeof saved, &len) == N3_ERR_STATE);
    CHECK(n3_device_save(&device, NULL, 0, &probed) == N3_OK && probed > 12);
    CHECK(n3_device_save(&device, saved, probed - 1, &len) == N3_ERR_ARGUMENT);
    CHECK(n3_device_save(&device, saved, sizeof saved, &len) == N3_OK && len == probed);

    CHECK(n3_device_open(&restored, bundle, bundle_len, &n3_standard_plugins, &restored_kept) == N3_OK);
    memcpy(bad, saved, len);
    bad[8] ^= 1u; /* the bundle's fingerprint */
    CHECK(n3_device_restore(&restored, bad, len) == N3_ERR_BUNDLE);
    memcpy(bad, saved, len);
    bad[4] = 99; /* the version */
    CHECK(n3_device_restore(&restored, bad, len) == N3_ERR_BUNDLE);
    CHECK(n3_device_restore(&restored, saved, len - 1) == N3_ERR_BUNDLE);
    CHECK(n3_device_restore(&restored, saved, len + 1) == N3_ERR_BUNDLE);
    for (k = 0; k < device.n_readers; k++) {
        differing += !same_readout(&restored, &device, (uint8_t)k);
    }
    CHECK(differing == device.n_readers); /* a refused restore left the fresh readouts */
    CHECK(n3_device_restore(&restored, saved, len) == N3_OK);
    for (k = 0; k < device.n_readers; k++) {
        CHECK(same_readout(&restored, &device, (uint8_t)k));
        CHECK(memcmp(restored.reader_states[k].mean, device.reader_states[k].mean,
                     sizeof device.reader_states[k].mean) == 0);
    }
}

static void test_a_sampler_clamps_its_readings(void)
{
    static const uint8_t table[4] = {10, 20, 30, 40};
    const n3_sampler_t sampler = {-2, 4, table};
    CHECK(n3_sample(&sampler, -2) == 10 && n3_sample(&sampler, 1) == 40);
    CHECK(n3_sample(&sampler, -100) == 10 && n3_sample(&sampler, 100000) == 40);
    CHECK(n3_sample(NULL, 0) == 0);
    CHECK(n3_sampler_open(NULL, bundle, bundle_len) == N3_ERR_ARGUMENT);
    CHECK(n3_sampler_open(&device.samplers[0], bundle, bundle_len) == N3_ERR_MISSING); /* a device bundle is no node */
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

int main(int argc, char **argv)
{
    const char *root = argc > 1 ? argv[1] : "../spec/vectors";
    bundle_len = load_bundle(root, SET, "device.n3b", bundle_words, sizeof bundle_words);
    test_the_device_reproduces_the_golden_ticks(root);
    test_a_reset_is_taken_at_the_next_tick_and_presses_say_what_changed();
    test_a_forget_goes_back_to_the_bundles_readout();
    test_what_the_readers_learnt_is_saved_and_restored();
    test_the_wiring_and_what_the_device_refuses();
    test_a_sampler_clamps_its_readings();
    test_a_senders_counters_wrap_and_count_its_transmissions();
    return report("test_device");
}
