/* Health on the device (arithmetic.md, 16g) against health_v1 (spec/vectors/README.md), and what it refuses.
 *
 *   test_health <vectors root>
 */
#include "check.h"
#include "n3.h"

#define SET "health_v1"
#define EVENTS 4508
#define VIEWS 4
#define UNITS 8
#define NIGHTS 8
#define FIELDS 6
#define OP_NIGHT 5

static n3_health_t health;
static n3_health_work_t work;
/* Health's memory and work area for up to VIEWS views of UNITS units, any mute and any nights of commissioning; more
 * units take the heap (large_health_t). */
static uint64_t health_memory[16384], work_memory[2048];
static uint8_t ops[EVENTS];
static int16_t codes[EVENTS * VIEWS * UNITS];
static int32_t expected[NIGHTS * VIEWS * FIELDS];
static char manifest[8192];

/* The set's views: [[sender, input, units], ...] after "views", as numbers in order. */
static void read_views(uint8_t *senders, uint8_t *inputs, uint8_t *units)
{
    const char *at = manifest_value(manifest, "views");
    long values[VIEWS * 3];
    char *end;
    int k = 0;
    CHECK(at != NULL);
    while (at != NULL && k < VIEWS * 3) {
        at += strcspn(at, "0123456789");
        values[k++] = strtol(at, &end, 10);
        at = end;
    }
    for (k = 0; k < VIEWS; k++) {
        senders[k] = (uint8_t)values[3 * k];
        inputs[k] = (uint8_t)values[3 * k + 1];
        units[k] = (uint8_t)values[3 * k + 2];
    }
}

static void check_line(const n3_health_line_t *line, const int32_t *want)
{
    CHECK(line->worth == want[0] && line->inward == want[1] && line->between == want[2]);
    CHECK(line->baseline == want[3] && line->severity == want[4] && line->flags == want[5]);
}

/* The tests' device time: a tick an observation, the day from the last night (arithmetic.md, 16j). */
static n3_now_t day_at;

static int start_health(n3_health_t *h, uint8_t n_views, const uint8_t *senders, const uint8_t *inputs, const uint8_t *units,
                 uint32_t day_ticks, uint32_t commissioning_nights)
{
    int status;
    memset(&day_at, 0, sizeof day_at);
    status = n3_health_start(h, health_memory, sizeof health_memory, n_views, senders, inputs, units, day_ticks,
                             commissioning_nights, N3_HEALTH_MUTE_NIGHT);
    if (status == N3_OK) {
        status = n3_health_work_start(&work, h, work_memory, sizeof work_memory);
    }
    return status;
}

/* A tick on which every view looks, at one now. */
static int observe_at(n3_health_t *h, const int16_t *const *rows, const n3_now_t *now)
{
    const n3_now_t *nows[N3_MAX_HOSTED];
    size_t k;
    for (k = 0; k < N3_MAX_HOSTED; k++) {
        nows[k] = now;
    }
    return n3_health_observe(h, rows, nows);
}

static int observe_tick(n3_health_t *h, const int16_t *const *rows)
{
    const int status = observe_at(h, rows, &day_at);
    day_at.tick += status == N3_OK;
    day_at.day += status == N3_OK;
    return status;
}

static int run_night(n3_health_t *h, n3_health_work_t *w, n3_health_report_t *report)
{
    day_at.day = 0;
    return n3_health_night(h, w, report);
}

static void test_health_reproduces_the_golden_nights(const char *root)
{
    uint8_t senders[VIEWS], inputs[VIEWS], units[VIEWS];
    const int16_t *row[VIEWS];
    n3_health_report_t report;
    size_t e, night = 0, k;

    load_manifest(root, SET, manifest, sizeof manifest);
    load_file(root, SET, "ops.bin", ops, sizeof ops);
    load_file(root, SET, "codes.bin", codes, sizeof codes);
    load_file(root, SET, "report.bin", expected, sizeof expected);
    read_views(senders, inputs, units);
    memset(&day_at, 0, sizeof day_at);
    CHECK(n3_health_start(&health, health_memory, sizeof health_memory, VIEWS, senders, inputs, units,
                          (uint32_t)manifest_number(manifest, "day_ticks"),
                          (uint32_t)manifest_number(manifest, "commissioning_nights"),
                          (uint8_t)manifest_number(manifest, "mute")) == N3_OK);
    CHECK(n3_health_work_start(&work, &health, work_memory, sizeof work_memory) == N3_OK);
    for (e = 0; e < EVENTS; e++) {
        if (ops[e] == OP_NIGHT) {
            CHECK(run_night(&health, &work, &report) == N3_OK && report.n_views == VIEWS);
            for (k = 0; k < VIEWS && night < NIGHTS; k++) {
                CHECK(report.views[k].sender == senders[k] && report.views[k].input == inputs[k]);
                check_line(&report.views[k], expected + (night * VIEWS + k) * FIELDS);
            }
            night++;
            continue;
        }
        for (k = 0; k < VIEWS; k++) {
            row[k] = codes + (e * VIEWS + k) * UNITS;
        }
        CHECK(observe_tick(&health, row) == N3_OK);
    }
    CHECK(night == NIGHTS);
}

static void test_health_refuses_misuse(void)
{
    static n3_health_t blank;
    const uint8_t senders[] = {4, 5, 6, 7, 8}, inputs[] = {0, 0, 1, 1, 2}, units[] = {8, 8, 8, 8, 8};
    const uint8_t many[] = {9, 9, 9};
    const uint8_t backwards[] = {5, 4, 6}, empty[] = {8, 0, 8};
    int16_t zeros[UNITS] = {0}, beyond[UNITS] = {0};
    const int16_t *row[] = {zeros, zeros, zeros}, *bad[] = {zeros, beyond, zeros}, *missing[] = {zeros, NULL, zeros};
    n3_health_report_t report;

    CHECK(start_health(NULL, 3, senders, inputs, units, 600, 1) == N3_ERR_ARGUMENT);
    CHECK(start_health(&health, 3, NULL, inputs, units, 600, 1) == N3_ERR_ARGUMENT);
    CHECK(start_health(&health, 0, senders, inputs, units, 600, 1) == N3_ERR_ARGUMENT);
    CHECK(start_health(&health, 3, backwards, inputs, units, 600, 1) == N3_ERR_ARGUMENT);
    CHECK(start_health(&health, 3, senders, inputs, empty, 600, 1) == N3_ERR_ARGUMENT);
    CHECK(start_health(&health, 3, senders, inputs, units, 1, 1) == N3_ERR_ARGUMENT);
    CHECK(start_health(&health, 3, senders, inputs, many, 600, 1) == N3_OK); /* units beyond the old cap fit */
    CHECK(start_health(&health, 3, senders, inputs, units, 600, N3_MAX_NIGHTS + 1) == N3_ERR_UNSUPPORTED);

    memset(&blank, 0, sizeof blank);
    CHECK(observe_tick(&blank, row) == N3_ERR_STATE);
    CHECK(run_night(&blank, &work, &report) == N3_ERR_STATE);

    CHECK(start_health(&health, 3, senders, inputs, units, 600, 1) == N3_OK);
    CHECK(observe_tick(NULL, row) == N3_ERR_ARGUMENT && observe_tick(&health, NULL) == N3_ERR_ARGUMENT);
    CHECK(observe_tick(&health, missing) == N3_ERR_ARGUMENT);
    beyond[3] = 512;
    CHECK(observe_tick(&health, bad) == N3_ERR_ARGUMENT && health.views[0].has_prev == 0);
    beyond[3] = -512;
    CHECK(observe_tick(&health, bad) == N3_ERR_ARGUMENT && health.views[0].has_prev == 0);
    CHECK(run_night(&health, NULL, &report) == N3_ERR_ARGUMENT);
    CHECK(run_night(&health, &work, NULL) == N3_ERR_ARGUMENT);

    CHECK(observe_tick(&health, row) == N3_OK);
    CHECK(run_night(&health, &work, &report) == N3_OK); /* too short a day: nobody scored, nothing changed */
    CHECK(report.views[0].worth == N3_HEALTH_NONE && report.views[0].flags == 0);
}

/* Health lives in the memory it is given, sized to its views and its nights of commissioning: short or misaligned memory
 * is refused with nothing written, exactly enough works, and every night of the format fits. */
static void test_health_lives_in_the_memory_it_is_given(void)
{
    const uint8_t senders[] = {4, 5, 6}, inputs[] = {0, 0, 1}, units[] = {8, 8, 8};
    static n3_health_t other;
    static uint64_t memory[sizeof health_memory / 8];
    const size_t bytes = n3_health_bytes(3, inputs, units, 2, N3_HEALTH_MUTE_NIGHT);
    const size_t day_bytes = n3_health_bytes(3, inputs, units, 2, N3_HEALTH_MUTE_DAY);
    size_t k;

    CHECK(bytes > 3 * sizeof(n3_health_view_t) && bytes % 8 == 0);
    CHECK(day_bytes > bytes);
    CHECK(n3_health_bytes(0, inputs, units, 2, 0) == 0 && n3_health_bytes(3, inputs, units, 256, 0) == 0);
    CHECK(n3_health_bytes(3, inputs, units, 255, N3_HEALTH_MUTE_NIGHT) > bytes);
    CHECK(n3_health_bytes(3, inputs, units, 2, N3_HEALTH_MUTE_DAY + 1) == 0);
    memset(memory, 0x5A, sizeof memory);
    memset(&other, 0x77, sizeof other);
    CHECK(n3_health_start(&other, memory, bytes - 1, 3, senders, inputs, units, 600, 2, N3_HEALTH_MUTE_NIGHT) == N3_ERR_BUFFER);
    CHECK(n3_health_start(&other, (uint8_t *)memory + 4, bytes, 3, senders, inputs, units, 600, 2, N3_HEALTH_MUTE_NIGHT) == N3_ERR_ARGUMENT);
    CHECK(n3_health_start(&other, NULL, bytes, 3, senders, inputs, units, 600, 2, N3_HEALTH_MUTE_NIGHT) == N3_ERR_ARGUMENT);
    CHECK(n3_health_start(&other, memory, bytes, 3, senders, inputs, units, 600, 2, N3_HEALTH_MUTE_DAY + 1) == N3_ERR_ARGUMENT);
    CHECK(other.mark == 0x77777777u && ((uint8_t *)memory)[0] == 0x5A && ((uint8_t *)memory)[bytes - 1] == 0x5A);
    CHECK(n3_health_start(&other, memory, bytes, 3, senders, inputs, units, 600, 2, N3_HEALTH_MUTE_NIGHT) == N3_OK);
    for (k = bytes; k < sizeof memory; k++) {
        CHECK(((uint8_t *)memory)[k] == 0x5A); /* nothing beyond what it said */
        if (((uint8_t *)memory)[k] != 0x5A) {
            break;
        }
    }
    CHECK(other.views[0].commissioned != other.views[1].commissioned &&
          other.views[1].commissioned == other.views[0].commissioned + 2);
    CHECK(start_health(&health, 3, senders, inputs, units, 600, N3_MAX_NIGHTS) == N3_OK); /* the format's nights fit */
}

/* 16g: what bounds health is what one view reads from its others, not how many views there are. Memory no target
 * holds saturates, so no block is taken for it. */
static void test_health_bounds_what_a_view_reads_not_the_views(void)
{
    static uint8_t senders[N3_MAX_HOSTED], inputs[N3_MAX_HOSTED], units[N3_MAX_HOSTED];
    size_t bytes;
    int k;
    for (k = 0; k < N3_MAX_HOSTED; k++) {
        senders[k] = (uint8_t)(k + 1);
        inputs[k] = (uint8_t)(k / 11); /* 10 mates and 2 relations: 3,060 units for a view of 255 */
        units[k] = 255;
    }
    bytes = n3_health_bytes(N3_MAX_HOSTED, inputs, units, 1, N3_HEALTH_MUTE_DAY);
    CHECK(bytes >= UINT32_MAX); /* SIZE_MAX where size_t is 32 bits */
    CHECK(n3_health_start(&health, health_memory, sizeof health_memory, N3_MAX_HOSTED, senders, inputs, units, 600, 1,
                          N3_HEALTH_MUTE_DAY) == N3_ERR_BUFFER);
    for (k = 0; k < 14; k++) {
        inputs[k] = 0;
    }
    CHECK(n3_health_bytes(13, inputs, units, 1, N3_HEALTH_MUTE_NIGHT) > 0);  /* 12 mates: 3,060 */
    CHECK(n3_health_bytes(14, inputs, units, 1, N3_HEALTH_MUTE_NIGHT) == 0); /* 13 mates: 3,315 */
    CHECK(n3_health_start(&health, health_memory, sizeof health_memory, 14, senders, inputs, units, 600, 1,
                          N3_HEALTH_MUTE_NIGHT) == N3_ERR_UNSUPPORTED);
}

/* 16j: the halves follow the place in the day, and a tick after skipped ones pairs with nothing. */
static void test_health_reads_the_place_in_the_day_and_skips_the_gap(void)
{
    const uint8_t senders[] = {4, 5, 6}, inputs[] = {0, 0, 1}, units[] = {8, 8, 8};
    int16_t zeros[UNITS] = {0};
    const int16_t *row[] = {zeros, zeros, zeros};
    n3_now_t now = {0, 0, 0, 0};

    CHECK(start_health(&health, 3, senders, inputs, units, 600, 1) == N3_OK);
    CHECK(observe_at(&health, row, &now) == N3_OK && health.views[0].half[0].n == 0); /* nothing before it */
    now.tick = now.day = 1;
    CHECK(observe_at(&health, row, &now) == N3_OK && health.views[0].half[0].n == 1);
    now.tick = 2;
    now.day = 300; /* the device's day says where the tick is, whatever health saw */
    CHECK(observe_at(&health, row, &now) == N3_OK && health.views[0].half[1].n == 1);
    now.tick = 9;
    now.day = 307;
    now.skipped = 1;
    CHECK(observe_at(&health, row, &now) == N3_OK && health.views[0].half[1].n == 1);
    now.tick = 10;
    now.day = 308;
    now.skipped = 0;
    CHECK(observe_at(&health, row, &now) == N3_OK && health.views[0].half[1].n == 2);
    CHECK(n3_health_observe(&health, row, NULL) == N3_ERR_ARGUMENT);
}

/* 16g and 16j: a view looked at one tick in four is paired with its look before, beside others as they stand then; its window
 * closes after 250 of its own looks, and is reported alone. */
static void test_health_follows_each_senses_own_looks(void)
{
    const uint8_t senders[] = {4, 5, 6, 7}, inputs[] = {0, 0, 1, 1}, units[] = {1, 1, 1, 1};
    int16_t quick = 0, slow = 0;
    const int16_t *row[] = {&quick, &quick, &slow, &slow};
    n3_now_t now = {0, 0, 0, 0};
    const n3_now_t *nows[] = {&now, &now, &now, &now};
    n3_health_window_t window;
    uint32_t t, quick_closed = 0, slow_closed = 0;
    int k;

    CHECK(n3_health_start(&health, health_memory, sizeof health_memory, 4, senders, inputs, units, 100000, 1,
                          N3_HEALTH_MUTE_DAY) == N3_OK);
    CHECK(n3_health_work_start(&work, &health, work_memory, sizeof work_memory) == N3_OK);
    for (t = 0; t <= 1000; t++) {
        const int looks = t % 4 == 0;
        now.tick = now.day = t;
        quick = (int16_t)(t % 7);
        slow = looks ? (int16_t)(t / 4 % 2 ? 9 : -9) : slow; /* it turns over at every look */
        nows[2] = nows[3] = looks ? &now : NULL;
        CHECK(n3_health_observe(&health, row, nows) == N3_OK);
        if (n3_health_window(&health, &work, &window) == 1) {
            for (k = 0; k < window.n_inputs; k++) {
                quick_closed += window.inputs[k].input == 0;
                slow_closed += window.inputs[k].input == 1;
            }
            CHECK(t % 250 == 0 && window.n_inputs == (t == 1000 ? 2 : 1)); /* each input's own 250 looks */
        }
    }
    CHECK(quick_closed == 4 && slow_closed == 1);
    CHECK(health.views[0].half[0].n == 1000 && health.views[2].half[0].n == 250);
    CHECK(health.views[2].half[0].spy[0] == -81 * 250); /* never paired with itself, which would add */
    CHECK(health.views[2].half[0].soy[2] == 81 * 250);  /* after its two relations its mate, on the same looks */
}

/* Codes at the clamp, flipping at random, and mates that copy each other: the sums and the solve at their bounds (the
 * sanitised build catches any overflow). Every value stays in range and the copies leave nothing between them. */
static void test_health_holds_its_bounds_on_extreme_codes(void)
{
    const uint8_t senders[] = {1, 2, 3, 4}, inputs[] = {0, 0, 1, 1}, units[] = {8, 8, 8, 8};
    static int16_t z[VIEWS][UNITS];
    const int16_t *row[] = {z[0], z[1], z[2], z[3]};
    n3_health_report_t report;
    uint32_t seed = 12345u, t;
    int night, k, u;
    CHECK(start_health(&health, VIEWS, senders, inputs, units, 600, 1) == N3_OK);
    for (night = 0; night < 3; night++) {
        for (t = 0; t < 600; t++) {
            for (u = 0; u < UNITS; u++) {
                seed = seed * 1103515245u + 12345u;
                z[0][u] = z[1][u] = (seed >> 16) & 1 ? 511 : -511;          /* view 2 copies view 1 */
                z[2][u] = (int16_t)((int32_t)((seed >> 8) % 1023u) - 511);
                z[3][u] = night == 2 ? 511 : z[2][u];                       /* view 4 copies view 3, then sticks */
            }
            CHECK(observe_tick(&health, row) == N3_OK);
        }
        CHECK(run_night(&health, &work, &report) == N3_OK);
        for (k = 0; k < VIEWS; k++) {
            const n3_health_line_t *line = &report.views[k];
            CHECK(line->worth >= 0 && line->worth <= 65536 && line->inward >= 0 && line->inward <= 65536);
            CHECK(line->between >= 0 && line->between <= 65536);
        }
        CHECK(report.views[0].between > 60000 && report.views[0].worth < 4000); /* its copy says it all */
    }
    CHECK(report.views[3].worth == 0 && (report.views[3].flags & N3_HEALTH_FLAGGED));
}

/* The sums stay exact at the codes' extremes; a half at 2^24 rows counts no more (arithmetic.md, 16g). */
static void test_health_sums_stay_exact_and_stop_at_their_limit(void)
{
    const uint8_t sender[] = {1}, input[] = {0}, units[] = {2};
    int16_t first[] = {511, -511}, second[] = {-511, 511}, one[] = {1, 1};
    const int16_t *row[1];
    const n3_health_half_t *half = &health.views[0].half[0];
    const int64_t s = 511 * 511;
    CHECK(start_health(&health, 1, sender, input, units, 600, 1) == N3_OK);
    row[0] = first;
    CHECK(observe_tick(&health, row) == N3_OK); /* the first tick has no previous code: nothing summed */
    row[0] = second;
    CHECK(observe_tick(&health, row) == N3_OK);
    CHECK(half->n == 1 && half->sy[0] == -511 && half->sy[1] == 511 && half->syy == 2 * s);
    CHECK(half->sp[0] == 511 && half->sp[1] == -511);
    CHECK(half->spp[0] == s && half->spp[1] == -s && half->spp[2] == s);
    CHECK(half->spy[0] == -s && half->spy[1] == s && half->spy[2] == s && half->spy[3] == -s);

    health.views[0].half[0].n = 1u << 24;
    row[0] = one;
    CHECK(observe_tick(&health, row) == N3_OK);
    CHECK(half->n == 1u << 24 && half->sy[0] == -511 && half->sp[0] == 511 && half->syy == 2 * s);
    CHECK(health.views[0].prev[0] == 1); /* the code is still remembered for the next tick */
}

/* Health on the heap, for more units than the buffers above hold. */
typedef struct {
    n3_health_t health;
    n3_health_work_t work;
    size_t held;
} large_health_t;

static int start_large_health(large_health_t *h, uint8_t n_views, const uint8_t *inputs, const uint8_t *units)
{
    static const uint8_t senders[] = {1, 2, 3};
    const size_t bytes = n3_health_bytes(n_views, inputs, units, 1, N3_HEALTH_MUTE_NIGHT);
    size_t work_bytes;
    memset(&day_at, 0, sizeof day_at);
    h->held = test_held();
    if (n3_health_start(&h->health, test_take(bytes), bytes, n_views, senders, inputs, units, 600, 1,
                        N3_HEALTH_MUTE_NIGHT) != N3_OK) {
        return 0;
    }
    work_bytes = n3_health_work_bytes(&h->health);
    return n3_health_work_start(&h->work, &h->health, test_take(work_bytes), work_bytes) == N3_OK;
}

static void free_large_health(const large_health_t *h)
{
    test_release(h->held);
}

/* Its others are as many units as they send (16g): views 2 and 3, of other inputs, copy view 1 over 256 units. */
static void test_health_counts_every_unit_of_its_others(void)
{
    const uint8_t inputs[] = {0, 1, 2}, units[] = {8, 128, 128};
    static int16_t own[8], copies[128];
    const int16_t *row[] = {own, copies, copies};
    large_health_t h;
    n3_health_report_t report;
    const int started = start_large_health(&h, 3, inputs, units);
    uint32_t seed = 1u, t;
    int u;
    CHECK(started);
    for (t = 0; started && t < 600; t++) {
        for (u = 0; u < 8; u++) {
            seed = seed * 1103515245u + 12345u;
            own[u] = (seed >> 16) & 1 ? 511 : -511;
        }
        for (u = 0; u < 128; u++) {
            copies[u] = own[u % 8];
        }
        CHECK(observe_tick(&h.health, row) == N3_OK);
    }
    if (started) {
        CHECK(h.health.views[0].others_units == 256);
        CHECK(run_night(&h.health, &h.work, &report) == N3_OK);
        CHECK(report.views[0].between > 60000);
    }
    free_large_health(&h);
}

/* The fit half holds x one step either side of 0 and the score half holds it at the clamp: the prediction misses by
 * hundreds of full scales, so between is 0, with nothing leaving int64 (the sanitised build catches it). */
static void test_health_scores_zero_when_the_score_half_leaves_its_fit(void)
{
    const uint8_t inputs[] = {0, 1}, units[] = {64, 64};
    static int16_t y[64], x[64];
    const int16_t *row[] = {y, x};
    large_health_t h;
    n3_health_report_t report;
    const int started = start_large_health(&h, 2, inputs, units);
    int t, u;
    CHECK(started);
    for (t = 0; started && t < 600; t++) {
        const int side = (t / 2) % 2 ? 1 : -1;
        for (u = 0; u < 64; u++) {
            x[u] = (int16_t)(t < 300 ? side : 511);
            y[u] = (int16_t)(t < 300 ? side * 511 : t % 2);
        }
        CHECK(observe_tick(&h.health, row) == N3_OK);
    }
    if (started) {
        CHECK(run_night(&h.health, &h.work, &report) == N3_OK);
        CHECK(report.views[0].between == 0);
    }
    free_large_health(&h);
}

/* Planted sums, of no rows: view 1 (one unit) is scored from view 2's units, and over 256 rows a sum is its own mean
 * in 2^-8. */
#define PLANTED_ROWS 256
#define PLANTED_R 10486 /* 16g's R: with a still x, W = cross / R */

static int start_planted(large_health_t *h, uint8_t units)
{
    const uint8_t inputs[] = {0, 1}, sizes[] = {1, units};
    if (!start_large_health(h, 2, inputs, sizes)) {
        return 0;
    }
    h->health.views[0].half[0].n = h->health.views[0].half[1].n = PLANTED_ROWS;
    h->health.views[0].half[1].syy = PLANTED_ROWS * (int64_t)(511 * 511);
    return 1;
}

static int32_t night_between(large_health_t *h)
{
    n3_health_report_t report;
    CHECK(run_night(&h->health, &h->work, &report) == N3_OK);
    return report.views[0].between;
}

/* x still, and every unit of it meeting y by `fit` in the fit half and by `scored` in the score half. */
static int32_t still_between(uint8_t units, int64_t fit, int64_t scored)
{
    large_health_t h;
    int32_t between = N3_HEALTH_NONE;
    uint16_t k;
    if (start_planted(&h, units)) {
        for (k = 0; k < units; k++) {
            h.health.views[0].half[0].soy[k] = fit;
            h.health.views[0].half[1].soy[k] = scored;
        }
        between = night_between(&h);
    }
    free_large_health(&h);
    return between;
}

/* A fit half whose factor has L = -50 under the diagonal, so the forward solve grows 50-fold a step. */
static int32_t chained_between(void)
{
    const int64_t pivot = 1 << 14, l = 50;
    const uint16_t units = 8;
    large_health_t h;
    int32_t between = N3_HEALTH_NONE;
    uint16_t k, at = 0;
    if (start_planted(&h, (uint8_t)units)) {
        n3_health_half_t *fit = &h.health.views[0].half[0];
        for (k = 0; k < units; k++) {
            fit->soo[at] = pivot * (k ? 1 + l * l : 1) - PLANTED_R;
            if (k + 1u < units) {
                fit->soo[at + 1u] = -l * pivot;
            }
            at = (uint16_t)(at + units - k);
        }
        fit->soy[0] = PLANTED_ROWS * (int64_t)(511 * 511);
        between = night_between(&h);
    }
    free_large_health(&h);
    return between;
}

/* Sums no rows give are refused the solve, not followed out of int64 (16g's limits on z, W and a unit's |W|). */
static void test_health_refuses_a_solve_beyond_its_limits(void)
{
    CHECK(still_between(8, 25 * PLANTED_R, 25000) > 0);
    CHECK(still_between(8, 100 * PLANTED_R, 25000) == 0); /* |W| of 100, beyond 64 */
    CHECK(still_between(128, 25 * PLANTED_R, 2600) > 0);
    CHECK(still_between(128, 40 * PLANTED_R, 2600) == 0); /* a unit's |W| summing to 5120, beyond 4096 */
    CHECK(chained_between() == 0);                        /* |z| beyond 2^34 */
}

/* A mute of none still names an input with two damaged views, and mutes none of them (arithmetic.md, 16g). */
static void test_a_mute_of_none_names_a_dead_sensor_and_mutes_nothing(void)
{
    const uint8_t senders[] = {1, 2, 3}, inputs[] = {0, 0, 1}, units[] = {2, 2, 2};
    int16_t stuck[] = {99, 99}, moving[2];
    const int16_t *row[3] = {stuck, stuck, moving};
    n3_health_report_t report;
    int t;
    moving[0] = moving[1] = 0;
    memset(&day_at, 0, sizeof day_at);
    CHECK(n3_health_start(&health, health_memory, sizeof health_memory, 3, senders, inputs, units, 600, 1,
                          N3_HEALTH_MUTE_NONE) == N3_OK);
    CHECK(n3_health_work_start(&work, &health, work_memory, sizeof work_memory) == N3_OK);
    CHECK(health.mute == N3_HEALTH_MUTE_NONE);
    for (t = 0; t < 600; t++) {
        moving[0] = (int16_t)(t % 2 ? 200 : -200);
        moving[1] = (int16_t)(t % 3 ? 100 : -100);
        CHECK(observe_tick(&health, row) == N3_OK);
    }
    CHECK(run_night(&health, &work, &report) == N3_OK);
    CHECK((report.views[0].flags & N3_HEALTH_NAMED) && (report.views[1].flags & N3_HEALTH_NAMED));
    CHECK(!(report.views[0].flags & N3_HEALTH_MUTED_TONIGHT) && !(report.views[1].flags & N3_HEALTH_MUTED_TONIGHT));
    CHECK(!health.views[0].muted && !health.views[1].muted && !health.views[2].muted);
}

#define DAY_SET "health_day_v1"
#define DAY_EVENTS 4004
#define DAY_NIGHTS 4
#define DAY_WINDOWS 12

static uint8_t day_ops[DAY_EVENTS];
static int16_t day_codes[DAY_EVENTS * VIEWS * UNITS];
static int32_t day_expected[DAY_NIGHTS * VIEWS * FIELDS];
static uint8_t day_windows[DAY_WINDOWS * 6];
static char day_manifest[8192];

static void test_health_day_windows(const char *root)
{
    uint8_t senders[VIEWS], inputs[VIEWS], units[VIEWS];
    const int16_t *row[VIEWS];
    n3_health_report_t report;
    n3_health_window_t window;
    size_t e, night = 0, k, w = 0;

    load_manifest(root, DAY_SET, day_manifest, sizeof day_manifest);
    load_file(root, DAY_SET, "ops.bin", day_ops, sizeof day_ops);
    load_file(root, DAY_SET, "codes.bin", day_codes, sizeof day_codes);
    load_file(root, DAY_SET, "report.bin", day_expected, sizeof day_expected);
    load_file(root, DAY_SET, "windows.bin", day_windows, sizeof day_windows);
    {
        const char *at = manifest_value(day_manifest, "views");
        long values[VIEWS * 3];
        char *end;
        int j = 0;
        while (at != NULL && j < VIEWS * 3) {
            at += strcspn(at, "0123456789");
            values[j++] = strtol(at, &end, 10);
            at = end;
        }
        for (k = 0; k < VIEWS; k++) {
            senders[k] = (uint8_t)values[3 * k];
            inputs[k] = (uint8_t)values[3 * k + 1];
            units[k] = (uint8_t)values[3 * k + 2];
        }
    }
    memset(&day_at, 0, sizeof day_at);
    CHECK(n3_health_start(&health, health_memory, sizeof health_memory, VIEWS, senders, inputs, units,
                          (uint32_t)manifest_number(day_manifest, "day_ticks"),
                          (uint32_t)manifest_number(day_manifest, "commissioning_nights"),
                          (uint8_t)manifest_number(day_manifest, "mute")) == N3_OK);
    CHECK(n3_health_work_start(&work, &health, work_memory, sizeof work_memory) == N3_OK);
    for (e = 0; e < DAY_EVENTS; e++) {
        if (day_ops[e] == OP_NIGHT) {
            CHECK(run_night(&health, &work, &report) == N3_OK && report.n_views == VIEWS);
            for (k = 0; k < VIEWS && night < DAY_NIGHTS; k++) {
                CHECK(report.views[k].sender == senders[k] && report.views[k].input == inputs[k]);
                check_line(&report.views[k], day_expected + (night * VIEWS + k) * FIELDS);
            }
            night++;
            continue;
        }
        for (k = 0; k < VIEWS; k++) {
            row[k] = day_codes + (e * VIEWS + k) * UNITS;
        }
        CHECK(observe_tick(&health, row) == N3_OK);
        {
            const int closed = n3_health_window(&health, &work, &window);
            if (closed == 1) {
                const uint8_t *want = day_windows + w * 6;
                const uint32_t event = (uint32_t)want[0] | ((uint32_t)want[1] << 8) | ((uint32_t)want[2] << 16) |
                                       ((uint32_t)want[3] << 24);
                CHECK(event == e);
                CHECK(window.n_inputs == 2);
                for (k = 0; k < window.n_inputs; k++) {
                    CHECK(window.inputs[k].flags == want[4u + k]);
                }
                w++;
            } else {
                CHECK(closed == 0);
            }
        }
    }
    CHECK(night == DAY_NIGHTS && w == DAY_WINDOWS);
}

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "usage: %s <vectors root>\n", argv[0]);
        return 2;
    }
    test_health_reproduces_the_golden_nights(argv[1]);
    test_health_day_windows(argv[1]);
    test_health_refuses_misuse();
    test_health_bounds_what_a_view_reads_not_the_views();
    test_health_lives_in_the_memory_it_is_given();
    test_health_reads_the_place_in_the_day_and_skips_the_gap();
    test_health_follows_each_senses_own_looks();
    test_health_holds_its_bounds_on_extreme_codes();
    test_health_sums_stay_exact_and_stop_at_their_limit();
    test_health_counts_every_unit_of_its_others();
    test_health_scores_zero_when_the_score_half_leaves_its_fit();
    test_health_refuses_a_solve_beyond_its_limits();
    test_a_mute_of_none_names_a_dead_sensor_and_mutes_nothing();
    return report("test_health");
}
