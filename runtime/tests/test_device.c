/* The device loop (arithmetic.md, 16h) against device_v1, device_time_v1, device_label_v1 and device_act_v1
 * (spec/vectors/README.md): the demo's device bundle, its readings and presses, every tick and every night, and its
 * days across a restart; presses that name their class; an output that acts, through a restart and a copy; then the
 * wiring, and what the device refuses.
 *
 *   test_device <vectors root>
 */
#include <stdint.h>
#include <string.h>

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
#define DAY 600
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

/* The device opened with kept bytes that were never its own: its natural readers start empty. */
static int open_fresh(void)
{
    memset(&kept, 0, sizeof kept);
    return n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept);
}

static int32_t read_input(void *context)
{
    return readings[now_tick * INPUTS + (size_t)(uintptr_t)context];
}

static void act(void *context, int32_t decision)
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

static void wire_device(n3_device_t *d)
{
    uintptr_t k;
    for (k = 0; k < INPUTS; k++) {
        CHECK(n3_device_input(d, input_names[k], read_input, (void *)k) == N3_OK);
    }
    for (k = 0; k < OUTPUTS; k++) {
        CHECK(n3_device_output(d, output_names[k], act, (void *)k) == N3_OK);
    }
}

static void wire(void)
{
    wire_device(&device);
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
    CHECK(open_fresh() == N3_OK);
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
                CHECK(n3_device_press(&device, handles[k]) == N3_OK);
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
    CHECK(n3_device_press(&blank, 0) == N3_ERR_STATE);
    memcpy(copy, bundle, bundle_len);
    copy[0] ^= 0xFF;
    CHECK(n3_device_open(&device, copy, bundle_len, &n3_standard_plugins, &kept) == N3_ERR_BUNDLE);

    CHECK(open_fresh() == N3_OK);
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
    CHECK(n3_device_press(&device, -1) == N3_ERR_ARGUMENT && n3_device_press(&device, FEEDBACK) == N3_ERR_ARGUMENT);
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

    CHECK(open_fresh() == N3_OK);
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
    CHECK(n3_device_press(&device, handle) == N3_OK);
    CHECK(n3_device_tick(&device, &tick) == N3_OK && tick.presses == 1 && tick.learnt == 1); /* it folded a mistake */
    CHECK(n3_device_press(&device, handle) == N3_OK);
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
        CHECK(n3_device_press(&device, handle) == N3_OK);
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

    CHECK(open_fresh() == N3_OK);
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

    CHECK(open_fresh() == N3_OK);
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

static int kept_alike(const n3_device_kept_t *a, const n3_device_kept_t *b, uint8_t natural)
{
    const n3_natural_t *x = &a->natural[natural], *y = &b->natural[natural];
    return x->counted == y->counted && memcmp(x->count, y->count, sizeof x->count) == 0 &&
           memcmp(x->sum, y->sum, sizeof x->sum) == 0 && memcmp(x->gram, y->gram, sizeof x->gram) == 0;
}

/* arithmetic.md 16i, "A snapshot" (decision 67): written on a call, taken back whole on another unit of the bundle,
 * refused with nothing changed when any byte is damaged or cut. */
static void test_what_a_device_learnt_travels_as_a_snapshot(void)
{
    static n3_device_t copy, blank;
    static n3_device_kept_t copy_kept;
    static uint8_t snapshot[N3_DEVICE_SNAPSHOT_MAX], again[N3_DEVICE_SNAPSHOT_MAX], bad[N3_DEVICE_SNAPSHOT_MAX];
    size_t len = 0, probed = 0, again_len = 0, at;
    uint8_t k;

    CHECK(open_fresh() == N3_OK);
    wire();
    teach(n3_device_feedback(&device, feedback_names[0]), 40);
    teach(n3_device_feedback(&device, feedback_names[1]), 40);
    CHECK(n3_device_snapshot(&blank, snapshot, sizeof snapshot, &len) == N3_ERR_STATE);
    CHECK(n3_device_snapshot(&device, snapshot, sizeof snapshot, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_snapshot(&device, NULL, 0, &probed) == N3_OK && probed > N3_DEVICE_SNAPSHOT_HEAD);
    CHECK(probed <= N3_DEVICE_SNAPSHOT_MAX);
    CHECK(n3_device_snapshot(&device, snapshot, probed - 1, &len) == N3_ERR_ARGUMENT);
    CHECK(n3_device_snapshot(&device, snapshot, sizeof snapshot, &len) == N3_OK && len == probed);
    CHECK(memcmp(snapshot, "n3sn", 4) == 0 && snapshot[4] == 1);

    memset(&copy_kept, 0, sizeof copy_kept);
    CHECK(n3_device_open(&copy, bundle, bundle_len, &n3_standard_plugins, &copy_kept) == N3_OK);
    CHECK(n3_device_load(&blank, snapshot, len) == N3_ERR_STATE);
    CHECK(n3_device_load(&copy, NULL, len) == N3_ERR_ARGUMENT);
    for (at = 0; at < len; at += 1 + at / 3) {
        memcpy(bad, snapshot, len);
        bad[at] ^= 0x40u;
        CHECK(n3_device_load(&copy, bad, len) == N3_ERR_BUNDLE);
    }
    CHECK(n3_device_load(&copy, snapshot, len - 1) == N3_ERR_BUNDLE);
    CHECK(n3_device_load(&copy, snapshot, len + 1) == N3_ERR_BUNDLE);
    CHECK(n3_device_load(&copy, snapshot, N3_DEVICE_SNAPSHOT_HEAD) == N3_ERR_BUNDLE);
    for (k = 0; k < device.n_readers; k++) {
        CHECK(!same_readout(&copy, &device, k)); /* every refusal left the fresh unit as it was */
    }
    CHECK(!kept_alike(&copy_kept, &kept, 0) && !kept_alike(&copy_kept, &kept, 1));

    CHECK(n3_device_load(&copy, snapshot, len) == N3_OK);
    for (k = 0; k < device.n_readers; k++) {
        CHECK(same_readout(&copy, &device, k));
    }
    CHECK(kept_alike(&copy_kept, &kept, 0) && kept_alike(&copy_kept, &kept, 1));
    CHECK(n3_device_snapshot(&copy, again, sizeof again, &again_len) == N3_OK);
    CHECK(again_len == len && memcmp(again, snapshot, len) == 0);
}

/* arithmetic.md, 16i (decision 61): opened again on the kept bytes it left, a device takes its natural readers'
 * statistics back; kept bytes of another bundle, or a reader's statistics beyond what folds and resets give, start
 * that reader empty. */
static void test_kept_statistics_come_back_after_a_restart(void)
{
    static n3_device_kept_t taught, other;
    n3_natural_t *first = &kept.natural[0], *second = &kept.natural[1];
    uint16_t d;

    CHECK(open_fresh() == N3_OK && device.resumed == 0);
    d = first->d;
    wire();
    teach(n3_device_feedback(&device, feedback_names[0]), 40);
    teach(n3_device_feedback(&device, feedback_names[1]), 40);
    CHECK(first->count[0] + first->count[1] > 0 && second->count[0] + second->count[1] > 0);
    memcpy(&taught, &kept, sizeof kept);
    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_OK);
    CHECK(device.resumed == 3 && memcmp(&kept, &taught, N3_DEVICE_KEPT_BYTES) == 0);
    CHECK(kept.size == N3_DEVICE_KEPT_BYTES);

    kept.fingerprint[0] ^= 1u; /* another bundle's */
    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_OK && device.resumed == 0);
    CHECK(first->count[0] == 0 && second->count[0] == 0 && kept.fingerprint[0] == taught.fingerprint[0]);
    memcpy(&kept, &taught, sizeof kept);
    kept.size = 0; /* a layout of another build */
    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_OK && device.resumed == 0);

#define ONE_EMPTIED(edit)                                                                                              \
    do {                                                                                                               \
        memcpy(&kept, &taught, sizeof kept);                                                                           \
        edit;                                                                                                          \
        CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_OK);                      \
        CHECK(device.resumed == 2 && first->count[0] == 0 && first->count[1] == 0);                                     \
        CHECK(memcmp(second, &taught.natural[1], sizeof *second) == 0);                                                \
    } while (0)
    ONE_EMPTIED(first->mark ^= 1u);
    ONE_EMPTIED(first->counted = 2);
    ONE_EMPTIED(first->d = (uint16_t)(d + 1u));
    ONE_EMPTIED(first->count[0] = 0x80000000u); /* beyond N_MAX */
    ONE_EMPTIED(first->sum[0][1] = 512 * ((int64_t)first->count[0] + 2) + 1);
    ONE_EMPTIED(first->gram[1][2] = -(262144 * ((int64_t)first->count[1] + 2) + 1));
    ONE_EMPTIED(first->gram[0][0] = -1); /* a square's sum below 0 */
#undef ONE_EMPTIED

    memcpy(&kept, &taught, sizeof kept); /* at the bounds: taken back */
    first->sum[0][1] = -512 * ((int64_t)first->count[0] + 2);
    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) == N3_OK && device.resumed == 3);
    memset(&other, 0, sizeof other);
    CHECK(n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &other) == N3_OK && device.resumed == 0);
    CHECK(other.mark != 0 && memcmp(other.fingerprint, taught.fingerprint, N3_DEVICE_FINGERPRINT) == 0);
}

/* device_time_v1 (spec/vectors/README.md): device_v1's device lived on with saves, skipped ticks and a restart that
 * opens it afresh and takes the last saved back (arithmetic.md, 16j and 16k). */
#define TIME_SET "device_time_v1"
#define TIME_TICKS 3600
#define TIME_NIGHTS 6
#define TIME_SAVES 5
#define DAYS_BYTES (N3_DEVICE_DAYS_HEAD + NODES * N3_DEVICE_DAYS_NODE(2))

static int32_t time_readings[TIME_TICKS * INPUTS];
static uint8_t time_presses[TIME_TICKS * FEEDBACK], saves[TIME_TICKS], restarts[TIME_TICKS];
static uint32_t skipped[TIME_TICKS];
static uint8_t want_time_decisions[TIME_TICKS * OUTPUTS], want_time_acted[TIME_TICKS * OUTPUTS];
static uint8_t want_time_readers[TIME_TICKS * READERS * READER_REPORT], want_days[TIME_SAVES * DAYS_BYTES];
static int32_t want_time_nights[TIME_NIGHTS * NODES * FIELDS];

static int32_t read_time_input(void *context)
{
    return time_readings[now_tick * INPUTS + (size_t)(uintptr_t)context];
}

/* Opened afresh, or again on the kept bytes it left (a restart). */
static void open_wired_for_time(int restart)
{
    uintptr_t k;
    CHECK((restart ? n3_device_open(&device, bundle, bundle_len, &n3_standard_plugins, &kept) : open_fresh()) == N3_OK);
    for (k = 0; k < INPUTS; k++) {
        CHECK(n3_device_input(&device, input_names[k], read_time_input, (void *)k) == N3_OK);
    }
    for (k = 0; k < OUTPUTS; k++) {
        CHECK(n3_device_output(&device, output_names[k], act, (void *)k) == N3_OK);
    }
}

static void test_the_device_reproduces_its_days_across_a_restart(const char *root)
{
    static uint8_t learnt[N3_DEVICE_SAVE_MAX], days[N3_DEVICE_DAYS_MAX];
    uint8_t packed[READER_REPORT];
    size_t night = 0, save = 0, learnt_len = 0, days_len = 0, k;

    load_file(root, TIME_SET, "readings.bin", time_readings, sizeof time_readings);
    load_file(root, TIME_SET, "presses.bin", time_presses, sizeof time_presses);
    load_file(root, TIME_SET, "saves.bin", saves, sizeof saves);
    load_file(root, TIME_SET, "restarts.bin", restarts, sizeof restarts);
    load_file(root, TIME_SET, "skipped.bin", skipped, sizeof skipped);
    load_file(root, TIME_SET, "decisions.bin", want_time_decisions, sizeof want_time_decisions);
    load_file(root, TIME_SET, "acted.bin", want_time_acted, sizeof want_time_acted);
    load_file(root, TIME_SET, "readers.bin", want_time_readers, sizeof want_time_readers);
    load_file(root, TIME_SET, "nights.bin", want_time_nights, sizeof want_time_nights);
    load_file(root, TIME_SET, "days.bin", want_days, sizeof want_days);
    open_wired_for_time(0);
    for (now_tick = 0; now_tick < TIME_TICKS; now_tick++) {
        memset(acted, NOTHING, sizeof acted);
        if (saves[now_tick] && save < TIME_SAVES) {
            CHECK(n3_device_save(&device, learnt, sizeof learnt, &learnt_len) == N3_OK);
            CHECK(n3_device_save_days(&device, days, sizeof days, &days_len) == N3_OK && days_len == DAYS_BYTES);
            CHECK(memcmp(days, want_days + save * DAYS_BYTES, DAYS_BYTES) == 0);
            save++;
        }
        if (restarts[now_tick]) {
            open_wired_for_time(1);
            CHECK(device.resumed == 3); /* both natural readers took their statistics back */
            CHECK(n3_device_restore(&device, learnt, learnt_len) == N3_OK);
            CHECK(n3_device_restore_days(&device, days, days_len) == N3_OK);
        }
        if (skipped[now_tick]) {
            CHECK(n3_device_missed(&device, skipped[now_tick]) >= 0);
        }
        for (k = 0; k < FEEDBACK; k++) {
            if (time_presses[now_tick * FEEDBACK + k]) {
                CHECK(n3_device_press(&device, (int)k) == N3_OK);
            }
        }
        CHECK(n3_device_tick(&device, &tick) == N3_OK);
        if (tick.night && night < TIME_NIGHTS) {
            check_night(&tick.health, want_time_nights + night * NODES * FIELDS);
            night++;
        }
        CHECK(memcmp(tick.decisions, want_time_decisions + now_tick * OUTPUTS, OUTPUTS) == 0);
        CHECK(memcmp(acted, want_time_acted + now_tick * OUTPUTS, OUTPUTS) == 0);
        for (k = 0; k < READERS; k++) {
            pack_reader(&tick.readers[k], packed);
            CHECK(memcmp(packed, want_time_readers + (now_tick * READERS + k) * READER_REPORT, READER_REPORT) == 0);
        }
    }
    CHECK(night == TIME_NIGHTS && save == TIME_SAVES);
}

/* The device opened afresh, lived through device_v1's first `ticks` ticks with its presses. */
static void live(size_t ticks)
{
    size_t k;
    CHECK(open_fresh() == N3_OK);
    wire();
    for (now_tick = 0; now_tick < ticks; now_tick++) {
        for (k = 0; k < FEEDBACK; k++) {
            if (presses[now_tick * FEEDBACK + k]) {
                CHECK(n3_device_press(&device, (int)k) == N3_OK);
            }
        }
        CHECK(n3_device_tick(&device, &tick) == N3_OK);
    }
}

static int same_health_record(const n3_health_node_t *a, const n3_health_node_t *b)
{
    return a->muted == b->muted && a->good_nights == b->good_nights && a->has_last == b->has_last &&
           a->last_worth == b->last_worth && a->has_baseline == b->has_baseline && a->baseline == b->baseline &&
           a->n_commissioned == b->n_commissioned &&
           memcmp(a->commissioned, b->commissioned, sizeof a->commissioned) == 0;
}

static void put32(uint8_t *at, uint32_t value)
{
    memcpy(at, &value, 4u);
}

/* arithmetic.md, 16k: the place in the day, the nights run and health's record go out as bytes and come back on a
 * device of the same bundle, re-muting in its readers the nodes health had muted; the day's sums start empty. */
static void test_the_days_come_back_after_a_restart(void)
{
    static n3_device_t restored, blank;
    static n3_device_kept_t restored_kept;
    static uint8_t saved[N3_DEVICE_DAYS_MAX];
    size_t len = 0, probed = 0, k, ticks;
    uint8_t muted = 0;

    live(TICKS); /* the third night has just muted the lamp's two nodes */
    CHECK(n3_device_save_days(&blank, saved, sizeof saved, &len) == N3_ERR_STATE);
    CHECK(n3_device_save_days(&device, saved, sizeof saved, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_save_days(&device, NULL, 0, &probed) == N3_OK);
    CHECK(probed == N3_DEVICE_DAYS_HEAD + NODES * N3_DEVICE_DAYS_NODE(2)); /* two nights of commissioning */
    CHECK(n3_device_save_days(&device, saved, probed - 1, &len) == N3_ERR_ARGUMENT);
    CHECK(n3_device_save_days(&device, saved, sizeof saved, &len) == N3_OK && len == probed);
    CHECK(memcmp(saved, "n3kd", 4) == 0 && saved[4] == 1 && saved[5] == NODES && saved[6] == 2 && saved[7] == 0);
    CHECK(memcmp(saved + 8, device.fingerprint, N3_DEVICE_FINGERPRINT) == 0);
    CHECK(device.rhythm.day == 1 && device.rhythm.nights == NIGHTS);
    for (k = 0; k < NODES; k++) {
        muted = (uint8_t)(muted + saved[N3_DEVICE_DAYS_HEAD + k * N3_DEVICE_DAYS_NODE(2)]);
    }
    CHECK(muted == 2);

    CHECK(n3_device_open(&restored, bundle, bundle_len, &n3_standard_plugins, &restored_kept) == N3_OK);
    CHECK(n3_device_restore_days(&blank, saved, len) == N3_ERR_STATE);
    CHECK(n3_device_restore_days(&restored, NULL, len) == N3_ERR_ARGUMENT);
    CHECK(n3_device_restore_days(&restored, saved, len) == N3_OK);
    CHECK(restored.rhythm.day == device.rhythm.day && restored.rhythm.nights == NIGHTS);
    CHECK(restored.rhythm.ticks == 0); /* a new life */
    wire_device(&restored);
    CHECK(restored.health.nights == NIGHTS && restored.health.has_prev == 0);
    for (k = 0; k < NODES; k++) {
        CHECK(same_health_record(&restored.health.nodes[k], &device.health.nodes[k]));
        CHECK(restored.health.nodes[k].half[0].n == 0 && restored.health.nodes[k].half[1].n == 0);
    }
    for (k = 0; k < READERS; k++) {
        CHECK(restored.reader_states[k].muted == device.reader_states[k].muted && device.reader_states[k].muted != 0);
    }

    /* Both now live the same ticks: the next night falls on the same tick, with the baseline the commissioning set. */
    for (now_tick = 0, ticks = 0; now_tick < DAY; now_tick++) {
        n3_device_report_t other;
        CHECK(n3_device_tick(&device, &tick) == N3_OK && n3_device_tick(&restored, &other) == N3_OK);
        CHECK(tick.night == other.night);
        if (other.night) {
            ticks = now_tick;
            for (k = 0; k < NODES; k++) {
                CHECK(other.health.nodes[k].baseline == tick.health.nodes[k].baseline);
                CHECK(other.health.nodes[k].baseline != N3_HEALTH_NONE);
            }
        }
    }
    CHECK(ticks == DAY - 1);

    /* Taken back on a device that lived: it becomes what the bytes say, its readers unmuted. */
    CHECK(n3_device_open(&restored, bundle, bundle_len, &n3_standard_plugins, &restored_kept) == N3_OK);
    CHECK(n3_device_save_days(&restored, saved, sizeof saved, &len) == N3_OK);
    CHECK(n3_device_restore_days(&device, saved, len) == N3_OK);
    CHECK(device.rhythm.day == 0 && device.rhythm.nights == 0 && device.health.nights == 0);
    for (k = 0; k < READERS; k++) {
        CHECK(device.reader_states[k].muted == 0);
    }
}

/* arithmetic.md, 16k: bytes of another bundle, version or shape, or with a field 16g cannot give, are refused and
 * change nothing; a place of a day or more is kept, its night run at the next tick. */
static void test_days_that_cannot_be_the_devices_are_refused(void)
{
    static n3_device_t restored;
    static n3_device_kept_t restored_kept;
    static uint8_t saved[N3_DEVICE_DAYS_MAX], bad[N3_DEVICE_DAYS_MAX];
    /* offsets of the head, then within the first node (a window node, not muted) and the third (a muted lamp node) */
    static const size_t head[] = {0, 4, 5, 6, 7, 8, 11};
    const size_t first = N3_DEVICE_DAYS_HEAD, third = N3_DEVICE_DAYS_HEAD + 2 * N3_DEVICE_DAYS_NODE(2);
    size_t len = 0, k;
    uint32_t day;

    live(TICKS);
    CHECK(n3_device_save_days(&device, saved, sizeof saved, &len) == N3_OK);
    CHECK(n3_device_open(&restored, bundle, bundle_len, &n3_standard_plugins, &restored_kept) == N3_OK);
    CHECK(n3_device_restore_days(&restored, saved, len - 1) == N3_ERR_BUNDLE);
    CHECK(n3_device_restore_days(&restored, saved, len + 1) == N3_ERR_BUNDLE);
    for (k = 0; k < sizeof head / sizeof head[0]; k++) {
        memcpy(bad, saved, len);
        bad[head[k]] ^= 0x40u;
        CHECK(n3_device_restore_days(&restored, bad, len) == N3_ERR_BUNDLE);
    }
#define REFUSED(edit)                                                                                                  \
    do {                                                                                                               \
        memcpy(bad, saved, len);                                                                                       \
        edit;                                                                                                          \
        CHECK(n3_device_restore_days(&restored, bad, len) == N3_ERR_BUNDLE);                                           \
    } while (0)
    REFUSED(bad[first] = 2);                                  /* a mark neither 0 nor 1 */
    REFUSED(bad[first + 1] = 1);                              /* good nights on a node not muted */
    REFUSED(bad[third + 1] = 2);                              /* two good nights reinstate: never kept */
    REFUSED(bad[first + 2] = 0);                              /* a last worth not known, yet given */
    REFUSED(bad[first + 3] = 0);                              /* a baseline not known, yet given */
    REFUSED(bad[first + 4] = 3);                              /* more worths recorded than nights of commissioning */
    REFUSED(bad[first + 5] = 1);                              /* reserved */
    REFUSED(put32(bad + first + 8, 65537u));                  /* a last worth beyond 2^16 */
    REFUSED(put32(bad + first + 12, 0xFFFFFFFFu));            /* a baseline below 0 */
    REFUSED(put32(bad + first + 16, 70000u));                 /* a recorded worth beyond 2^16 */
    REFUSED(bad[first + 4] = 1);                              /* a worth past those recorded */
    REFUSED(put32(bad + 16, 1u));                             /* two worths recorded and a baseline after one night */
#undef REFUSED
    CHECK(restored.rhythm.day == 0 && restored.health.nights == 0 && restored.reader_states[0].muted == 0);

    memcpy(bad, saved, len); /* a gap of skipped ticks not followed by a tick yet */
    day = 2u * DAY + 5u;
    put32(bad + 12, day);
    CHECK(n3_device_restore_days(&restored, bad, len) == N3_OK && restored.rhythm.day == day);
    wire_device(&restored);
    now_tick = 0;
    CHECK(n3_device_tick(&restored, &tick) == N3_OK && tick.night == 1 && restored.rhythm.nights == NIGHTS + 1);
    CHECK(n3_device_tick(&restored, &tick) == N3_OK && tick.night == 1 && restored.rhythm.day == 7);
}

/* --- device_label_v1: sources that name their class (decision 63) ------------------------------------------------- */

#define LABEL_SET "device_label_v1"
#define LABEL_TICKS 1201
#define LABEL_FEEDBACK 5

static const char *const label_outputs[OUTPUTS] = {"scene", "night-light"};
static uint32_t label_words[4096];
static size_t label_len;
static int32_t label_readings[LABEL_TICKS * INPUTS];
static uint8_t label_presses[LABEL_TICKS * LABEL_FEEDBACK];
static uint8_t want_label_decisions[LABEL_TICKS * OUTPUTS], want_label_acted[LABEL_TICKS * OUTPUTS];

static int32_t read_label_input(void *context)
{
    return label_readings[now_tick * INPUTS + (size_t)(uintptr_t)context];
}

static int open_label(const uint8_t *data)
{
    memset(&kept, 0, sizeof kept);
    return n3_device_open(&device, data, label_len, &n3_standard_plugins, &kept);
}

static void test_presses_that_name_their_class_reproduce_the_golden_ticks(const char *root)
{
    uintptr_t k;
    label_len = load_bundle(root, LABEL_SET, "device.n3b", label_words, sizeof label_words);
    load_file(root, LABEL_SET, "readings.bin", label_readings, sizeof label_readings);
    load_file(root, LABEL_SET, "presses.bin", label_presses, sizeof label_presses);
    load_file(root, LABEL_SET, "decisions.bin", want_label_decisions, sizeof want_label_decisions);
    load_file(root, LABEL_SET, "acted.bin", want_label_acted, sizeof want_label_acted);
    CHECK(open_label((const uint8_t *)label_words) == N3_OK);
    for (k = 0; k < INPUTS; k++) {
        CHECK(n3_device_input(&device, input_names[k], read_label_input, (void *)k) == N3_OK);
    }
    for (k = 0; k < OUTPUTS; k++) {
        CHECK(n3_device_output(&device, label_outputs[k], act, (void *)k) == N3_OK);
    }
    for (now_tick = 0; now_tick < LABEL_TICKS; now_tick++) {
        memset(acted, NOTHING, sizeof acted);
        for (k = 0; k < LABEL_FEEDBACK; k++) {
            if (label_presses[now_tick * LABEL_FEEDBACK + k]) {
                CHECK(n3_device_press(&device, (int)k) == N3_OK);
            }
        }
        CHECK(n3_device_tick(&device, &tick) == N3_OK);
        CHECK(memcmp(tick.decisions, want_label_decisions + now_tick * OUTPUTS, OUTPUTS) == 0);
        CHECK(memcmp(acted, want_label_acted + now_tick * OUTPUTS, OUTPUTS) == 0);
    }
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
    static uint32_t copy[sizeof label_words / 4];
    uint8_t *data = (uint8_t *)copy;
    const size_t dark = named_at((const uint8_t *)label_words, label_len, "button-dark");
    const size_t wrong = named_at((const uint8_t *)label_words, label_len, "button-1");

    CHECK(dark != 0 && ((const uint8_t *)label_words)[dark] == 1); /* class 0, as c + 1 */
    CHECK(wrong != 0 && ((const uint8_t *)label_words)[wrong] == 0);
    memcpy(copy, label_words, sizeof copy);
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

/* --- device_act_v1: an output that acts on the device loop (arithmetic.md, 16h, 16i and 16l) ---------------------- */

#define ACT_SET "device_act_v1"
#define ACT_TICKS 2820
#define ACT_FEEDBACK 3
#define ACT_NIGHTS 4
#define ACT_SAVES 3
#define ACT_SAVED 812
#define ACT_SNAPSHOT 11888
#define ACT_DAYS (N3_DEVICE_DAYS_HEAD + NODES * N3_DEVICE_DAYS_NODE(2))
#define ACT_TAKEN 8      /* presses, learnt, resets, forgets, targets, sides, taught, referenced */
#define ACT_REPORT 8     /* the value (int32), the phase, the gate open, the tick usable, a zero byte */
#define CALL_TAUGHT 1    /* calls.bin, per output */
#define CALL_REFERENCE 2
#define RESTART_COPY 2   /* restarts.bin: 1 the unit's own kept bytes, 2 another unit, from the last snapshot */
#define NOT_ACTED INT32_MIN

static const char *const act_inputs[INPUTS] = {"light-left", "light-right"};
static const char *const act_outputs[OUTPUTS] = {"steer", "night-light"};
static const char *const act_sources[ACT_FEEDBACK] = {"hand", "line", "button-1"};
static const uint8_t act_kinds[ACT_FEEDBACK] = {N3_FEEDBACK_TARGET, N3_FEEDBACK_SIDE, N3_FEEDBACK_PRESS};
static uint32_t act_words[8192];
static size_t act_len;
static int32_t act_readings[ACT_TICKS * INPUTS], act_values[ACT_TICKS * ACT_FEEDBACK];
static uint8_t act_presses[ACT_TICKS * ACT_FEEDBACK], act_calls[ACT_TICKS * OUTPUTS];
static uint8_t act_saves[ACT_TICKS], act_restarts[ACT_TICKS];
static uint8_t want_act_decisions[ACT_TICKS * OUTPUTS], want_act_reports[ACT_TICKS * OUTPUTS * ACT_REPORT];
static int32_t want_act_acted[ACT_TICKS * OUTPUTS], want_act_nights[ACT_NIGHTS * NODES * FIELDS];
static uint16_t want_act_taken[ACT_TICKS * ACT_TAKEN];
static uint8_t want_act_readers[ACT_TICKS * READERS * READER_REPORT];
static uint8_t want_act_saved[ACT_SAVES * ACT_SAVED], want_act_snapshots[ACT_SAVES * ACT_SNAPSHOT];
static uint8_t want_act_days[ACT_SAVES * ACT_DAYS];
static int32_t values_acted[OUTPUTS];

static int32_t read_act_input(void *context)
{
    return act_readings[now_tick * INPUTS + (size_t)(uintptr_t)context];
}

static void act_value(void *context, int32_t value)
{
    values_acted[(uintptr_t)context] = value;
}

/* Opened on the kept bytes it left (a restart) or on bytes never its own (a new unit), and wired. */
static void open_acting(int restart)
{
    uintptr_t k;
    if (!restart) {
        memset(&kept, 0, sizeof kept);
    }
    CHECK(n3_device_open(&device, (const uint8_t *)act_words, act_len, &n3_standard_plugins, &kept) == N3_OK);
    for (k = 0; k < INPUTS; k++) {
        CHECK(n3_device_input(&device, act_inputs[k], read_act_input, (void *)k) == N3_OK);
    }
    for (k = 0; k < OUTPUTS; k++) {
        CHECK(n3_device_output(&device, act_outputs[k], act_value, (void *)k) == N3_OK);
    }
    for (k = 0; k < ACT_FEEDBACK; k++) {
        CHECK(n3_device_feedback(&device, act_sources[k]) == (int)k);
    }
}

static void pack_acting(const n3_acting_report_t *r, uint8_t *packed)
{
    memset(packed, 0, ACT_REPORT);
    memcpy(packed, &r->value, 4);
    packed[4] = r->phase;
    packed[5] = r->gate_open;
    packed[6] = r->usable;
}

static void give_feedback(size_t t)
{
    size_t k;
    for (k = 0; k < ACT_FEEDBACK; k++) {
        const int32_t value = act_values[t * ACT_FEEDBACK + k];
        if (!act_presses[t * ACT_FEEDBACK + k]) {
            continue;
        }
        if (act_kinds[k] == N3_FEEDBACK_TARGET) {
            CHECK(n3_device_target(&device, (int)k, value) == N3_OK);
        } else if (act_kinds[k] == N3_FEEDBACK_SIDE) {
            CHECK(n3_device_side(&device, (int)k, value) == N3_OK);
        } else {
            CHECK(n3_device_press(&device, (int)k) == N3_OK);
        }
    }
    for (k = 0; k < OUTPUTS; k++) {
        if (act_calls[t * OUTPUTS + k] & CALL_TAUGHT) {
            CHECK(n3_device_taught(&device, act_outputs[k]) == N3_OK);
        }
        if (act_calls[t * OUTPUTS + k] & CALL_REFERENCE) {
            CHECK(n3_device_reference(&device, act_outputs[k]) == N3_OK);
        }
    }
}

static void check_acting_tick(size_t t)
{
    const uint16_t taken[ACT_TAKEN] = {tick.presses, tick.learnt,  tick.resets, tick.forgets,
                                       tick.targets, tick.sides,   tick.taught, tick.referenced};
    uint8_t packed[READER_REPORT];
    size_t k;
    CHECK(memcmp(tick.decisions, want_act_decisions + t * OUTPUTS, OUTPUTS) == 0);
    CHECK(memcmp(values_acted, want_act_acted + t * OUTPUTS, sizeof values_acted) == 0);
    CHECK(memcmp(taken, want_act_taken + t * ACT_TAKEN, sizeof taken) == 0);
    for (k = 0; k < OUTPUTS; k++) {
        pack_acting(&tick.acting[k], packed);
        CHECK(memcmp(packed, want_act_reports + (t * OUTPUTS + k) * ACT_REPORT, ACT_REPORT) == 0);
    }
    for (k = 0; k < READERS; k++) {
        pack_reader(&tick.readers[k], packed);
        CHECK(memcmp(packed, want_act_readers + (t * READERS + k) * READER_REPORT, READER_REPORT) == 0);
    }
}

static void test_an_output_that_acts_reproduces_the_golden_ticks(const char *root)
{
    static uint8_t learnt[N3_DEVICE_SAVE_MAX], days[N3_DEVICE_DAYS_MAX], snapshot[N3_DEVICE_SNAPSHOT_MAX];
    size_t night = 0, save = 0, learnt_len = 0, days_len = 0, snapshot_len = 0;

    act_len = load_bundle(root, ACT_SET, "device.n3b", act_words, sizeof act_words);
    load_file(root, ACT_SET, "readings.bin", act_readings, sizeof act_readings);
    load_file(root, ACT_SET, "presses.bin", act_presses, sizeof act_presses);
    load_file(root, ACT_SET, "values.bin", act_values, sizeof act_values);
    load_file(root, ACT_SET, "calls.bin", act_calls, sizeof act_calls);
    load_file(root, ACT_SET, "saves.bin", act_saves, sizeof act_saves);
    load_file(root, ACT_SET, "restarts.bin", act_restarts, sizeof act_restarts);
    load_file(root, ACT_SET, "decisions.bin", want_act_decisions, sizeof want_act_decisions);
    load_file(root, ACT_SET, "acted.bin", want_act_acted, sizeof want_act_acted);
    load_file(root, ACT_SET, "taken.bin", want_act_taken, sizeof want_act_taken);
    load_file(root, ACT_SET, "acting.bin", want_act_reports, sizeof want_act_reports);
    load_file(root, ACT_SET, "readers.bin", want_act_readers, sizeof want_act_readers);
    load_file(root, ACT_SET, "nights.bin", want_act_nights, sizeof want_act_nights);
    load_file(root, ACT_SET, "saved.bin", want_act_saved, sizeof want_act_saved);
    load_file(root, ACT_SET, "snapshots.bin", want_act_snapshots, sizeof want_act_snapshots);
    load_file(root, ACT_SET, "days.bin", want_act_days, sizeof want_act_days);
    open_acting(0);
    for (now_tick = 0; now_tick < ACT_TICKS; now_tick++) {
        size_t k;
        for (k = 0; k < OUTPUTS; k++) {
            values_acted[k] = NOT_ACTED;
        }
        if (act_saves[now_tick] && save < ACT_SAVES) {
            CHECK(n3_device_save(&device, learnt, sizeof learnt, &learnt_len) == N3_OK && learnt_len == ACT_SAVED);
            CHECK(n3_device_save_days(&device, days, sizeof days, &days_len) == N3_OK && days_len == ACT_DAYS);
            CHECK(n3_device_snapshot(&device, snapshot, sizeof snapshot, &snapshot_len) == N3_OK);
            CHECK(snapshot_len == ACT_SNAPSHOT);
            CHECK(memcmp(learnt, want_act_saved + save * ACT_SAVED, ACT_SAVED) == 0);
            CHECK(memcmp(days, want_act_days + save * ACT_DAYS, ACT_DAYS) == 0);
            CHECK(memcmp(snapshot, want_act_snapshots + save * ACT_SNAPSHOT, ACT_SNAPSHOT) == 0);
            save++;
        }
        if (act_restarts[now_tick] == RESTART_COPY) {
            open_acting(0);
            CHECK(device.resumed == 0); /* another unit: nothing of its own to take back */
            CHECK(n3_device_load(&device, snapshot, snapshot_len) == N3_OK);
        } else if (act_restarts[now_tick]) {
            open_acting(1);
            CHECK(device.resumed == 3); /* the natural reader's statistics and the acting reader's rows */
            CHECK(n3_device_restore(&device, learnt, learnt_len) == N3_OK);
            CHECK(n3_device_restore_days(&device, days, days_len) == N3_OK);
        }
        give_feedback(now_tick);
        CHECK(n3_device_tick(&device, &tick) == N3_OK);
        if (tick.night && night < ACT_NIGHTS) {
            check_night(&tick.health, want_act_nights + night * NODES * FIELDS);
            night++;
        }
        check_acting_tick(now_tick);
    }
    CHECK(night == ACT_NIGHTS && save == ACT_SAVES);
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
    test_what_a_device_learnt_travels_as_a_snapshot();
    test_kept_statistics_come_back_after_a_restart();
    test_the_device_reproduces_its_days_across_a_restart(root);
    test_the_days_come_back_after_a_restart();
    test_days_that_cannot_be_the_devices_are_refused();
    test_the_wiring_and_what_the_device_refuses();
    test_a_sampler_clamps_its_readings();
    test_a_senders_counters_wrap_and_count_its_transmissions();
    test_presses_that_name_their_class_reproduce_the_golden_ticks(root);
    test_a_press_names_only_a_class_its_reader_has();
    test_an_output_that_acts_reproduces_the_golden_ticks(root);
    return report("test_device");
}
