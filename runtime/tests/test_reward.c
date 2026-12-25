/* The reward critic (spec/critics/reward.md): its calls and refusals (section 9), a tick worked out by hand from
 * section 6, its bounds (8), and its vector sets, each case run from a fresh critic, every tick bit for bit.
 *
 *   test_reward <vectors root> [set ...]      (with no set named, reward_v1)
 */
#include "check.h"
#include "n3_reward.h"

#define STATE_BYTES 2048
static uint64_t memory_a[STATE_BYTES / 8], memory_b[STATE_BYTES / 8];

static n3_reward_settings_t settings_of(uint8_t readings, uint8_t acts, uint8_t horizon, uint8_t own_effect)
{
    n3_reward_settings_t s;
    memset(&s, 0, sizeof s);
    s.readings = readings;
    s.acts = acts;
    s.horizon = horizon;
    s.own_effect = own_effect;
    return s;
}

static uint32_t every_reading(uint8_t readings)
{
    return readings == 0 ? 0u : (uint32_t)((1ull << readings) - 1u);
}

static n3_reward_t *started(uint64_t *memory, const n3_reward_settings_t *s)
{
    n3_reward_t *critic = NULL;
    CHECK(n3_reward_start(memory, STATE_BYTES, s, &critic) == N3_OK);
    return critic;
}

/* Deterministic numbers for the streams below (xorshift64). */
static uint64_t rng = 88172645463325252ull;
static int64_t draw(int64_t lo, int64_t hi)
{
    rng ^= rng << 13;
    rng ^= rng >> 7;
    rng ^= rng << 17;
    return lo + (int64_t)(rng % (uint64_t)(hi - lo + 1));
}

static void test_the_state_is_sized_by_the_settings(void)
{
    n3_reward_settings_t s = settings_of(4, 2, 7, N3_REWARD_DECLARED);
    size_t bytes = 0;
    CHECK(n3_reward_bytes(&s, &bytes) == N3_OK && bytes == 272); /* series 10's creature, section 5 */
    s.own_effect = N3_REWARD_LEARNED;
    CHECK(n3_reward_bytes(&s, &bytes) == N3_OK && bytes == 304);
    s = settings_of(0, 1, 1, N3_REWARD_DECLARED);
    CHECK(n3_reward_bytes(&s, &bytes) == N3_OK && bytes == 104);
    s = settings_of(30, 1, 12, N3_REWARD_LEARNED);
    CHECK(n3_reward_bytes(&s, &bytes) == N3_OK && bytes == 1184 && bytes <= STATE_BYTES);
}

static void test_settings_out_of_range_are_refused(void)
{
    size_t bytes = 7;
    n3_reward_settings_t s = settings_of(4, 2, 7, N3_REWARD_DECLARED);
    CHECK(n3_reward_bytes(NULL, &bytes) == N3_ERR_ARGUMENT && bytes == 7);
    CHECK(n3_reward_bytes(&s, NULL) == N3_ERR_ARGUMENT);
    s.acts = 0;
    CHECK(n3_reward_bytes(&s, &bytes) == N3_ERR_UNSUPPORTED);
    s = settings_of(30, 2, 7, N3_REWARD_DECLARED); /* 32 inputs */
    CHECK(n3_reward_bytes(&s, &bytes) == N3_ERR_UNSUPPORTED);
    s = settings_of(4, 2, 0, N3_REWARD_DECLARED);
    CHECK(n3_reward_bytes(&s, &bytes) == N3_ERR_UNSUPPORTED);
    s.horizon = 13;
    CHECK(n3_reward_bytes(&s, &bytes) == N3_ERR_UNSUPPORTED);
    s = settings_of(4, 2, 7, 0); /* unstated, never defaulted */
    CHECK(n3_reward_bytes(&s, &bytes) == N3_ERR_UNSUPPORTED);
    s.own_effect = 3;
    CHECK(n3_reward_bytes(&s, &bytes) == N3_ERR_UNSUPPORTED);
    s = settings_of(4, 2, 7, N3_REWARD_DECLARED);
    s.declared[1] = 1u << 4; /* reading 4 of 4 */
    CHECK(n3_reward_bytes(&s, &bytes) == N3_ERR_UNSUPPORTED);
    s.declared[1] = 0;
    s.declared[2] = 1; /* an act beyond K */
    CHECK(n3_reward_bytes(&s, &bytes) == N3_ERR_UNSUPPORTED);
    s = settings_of(4, 2, 7, N3_REWARD_LEARNED);
    s.declared[0] = 1; /* a declared list for a learned own effect */
    CHECK(n3_reward_bytes(&s, &bytes) == N3_ERR_UNSUPPORTED);
    CHECK(bytes == 7);
    s = settings_of(30, 1, 12, N3_REWARD_DECLARED);
    s.declared[0] = every_reading(30);
    CHECK(n3_reward_bytes(&s, &bytes) == N3_OK);
}

static void test_a_refused_start_writes_nothing(void)
{
    n3_reward_settings_t s = settings_of(4, 2, 7, N3_REWARD_DECLARED), bad = settings_of(4, 0, 7, N3_REWARD_DECLARED);
    n3_reward_t *critic = (n3_reward_t *)(void *)memory_b;
    unsigned char *odd = (unsigned char *)memory_a + 4;
    memset(memory_a, 0xA5, sizeof memory_a);
    memcpy(memory_b, memory_a, sizeof memory_a);
    CHECK(n3_reward_start(NULL, STATE_BYTES, &s, &critic) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_start(memory_a, STATE_BYTES, NULL, &critic) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_start(memory_a, STATE_BYTES, &s, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_start(odd, STATE_BYTES - 8, &s, &critic) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_start(memory_a, STATE_BYTES, &bad, &critic) == N3_ERR_UNSUPPORTED);
    CHECK(n3_reward_start(memory_a, 271, &s, &critic) == N3_ERR_BUFFER);
    CHECK(memcmp(memory_a, memory_b, sizeof memory_a) == 0 && critic == (n3_reward_t *)(void *)memory_b);
    CHECK(n3_reward_start(memory_a, 272, &s, &critic) == N3_OK && critic == (n3_reward_t *)(void *)memory_a);
}

static void test_a_refused_step_changes_nothing(void)
{
    n3_reward_settings_t s = settings_of(2, 2, 3, N3_REWARD_LEARNED);
    n3_reward_t *critic;
    n3_reward_report_t out, untouched;
    int32_t x[2] = {10, -20}, wide[2] = {N3_REWARD_READING_MAX + 1, 0}, edge[2] = {N3_REWARD_READING_MAX,
                                                                                    -N3_REWARD_READING_MAX};
    uint8_t c[2] = {1, 0};
    int8_t d[2] = {1, -1}, wrong[2] = {0, 2};
    int t;

    memset(memory_a, 0, sizeof memory_a);
    CHECK(n3_reward_step((n3_reward_t *)(void *)memory_a, x, 0, c, d, &out) == N3_ERR_STATE); /* never started */
    critic = started(memory_a, &s);
    for (t = 0; t < 20; t++) {
        CHECK(n3_reward_step(critic, x, (int32_t)(t % 3) - 1, c, d, &out) == N3_OK);
    }
    memcpy(memory_b, memory_a, sizeof memory_a);
    memset(&out, 0x5A, sizeof out);
    untouched = out;
    CHECK(n3_reward_step(NULL, x, 0, c, d, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, 0, c, d, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, NULL, 0, c, d, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, 0, NULL, d, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, 0, c, NULL, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, wide, 0, c, d, &out) == N3_ERR_ARGUMENT);
    wide[0] = -N3_REWARD_READING_MAX - 1;
    CHECK(n3_reward_step(critic, wide, 0, c, d, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, 256, c, d, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, -256, c, d, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, 0, c, wrong, &out) == N3_ERR_ARGUMENT); /* checked where no act was done too */
    CHECK(memcmp(memory_a, memory_b, sizeof memory_a) == 0 && memcmp(&out, &untouched, sizeof out) == 0);
    ((unsigned char *)memory_a)[0] ^= 1u; /* the mark overwritten */
    CHECK(n3_reward_step(critic, x, 0, c, d, &out) == N3_ERR_STATE);
    memcpy(memory_a, memory_b, sizeof memory_a);
    ((unsigned char *)memory_a)[12] ^= 1u; /* the readings kept beside it */
    CHECK(n3_reward_step(critic, x, 0, c, d, &out) == N3_ERR_STATE);
    memcpy(memory_a, memory_b, sizeof memory_a);
    CHECK(n3_reward_step(critic, edge, 255, c, d, &out) == N3_OK);
    CHECK(n3_reward_step(critic, edge, -255, c, d, &out) == N3_OK);
}

static void test_no_readings_need_no_array(void)
{
    n3_reward_settings_t s = settings_of(0, 1, 1, N3_REWARD_DECLARED);
    n3_reward_t *critic = started(memory_a, &s);
    n3_reward_report_t out;
    uint8_t c = 1;
    int8_t d = 1;
    CHECK(n3_reward_step(critic, NULL, 1, &c, &d, &out) == N3_OK);
}

static void test_the_first_tick_starts_the_value_and_judges_nothing(void)
{
    n3_reward_settings_t s = settings_of(1, 1, 1, N3_REWARD_DECLARED);
    n3_reward_t *critic;
    n3_reward_report_t out;
    int32_t x = 1000;
    uint8_t c = 3;
    int8_t d = 1;
    s.declared[0] = 1;
    critic = started(memory_a, &s);
    CHECK(n3_reward_step(critic, &x, 255, &c, &d, &out) == N3_OK);
    CHECK(out.side == 0 && out.judged == 0 && out.lessons == 0);
    CHECK(out.verdict == 0 && out.surprise == 0 && out.value == 0);
}

/* S = 1: γ = 1/2, η = 1/16, centring over 16 ticks. A quiet tick, then a meal felt at 255 (section 6, by hand). */
static void test_a_meal_after_a_quiet_tick_by_hand(void)
{
    n3_reward_settings_t s = settings_of(1, 1, 1, N3_REWARD_DECLARED);
    n3_reward_t *critic;
    n3_reward_report_t out;
    int32_t x = 0;
    uint8_t none = 0, one = 1;
    int8_t d = 1;
    s.declared[0] = 1;
    critic = started(memory_a, &s);
    CHECK(n3_reward_step(critic, &x, 0, &none, &d, &out) == N3_OK);
    /* the mark is 6,630, a feature of div(6630 * 256 * 64, 65536) = 1,657 at its floor of a byte; the weights are 0, so
     * delta is the reward's part 255 << 19, and so is the verdict; the bias weight takes e * delta >> 10 with
     * e = 2^20, so V = 64 * 255 * 2^29 >> 20 = 255 * 2^15. The warm-up (2^6 ticks) holds the lesson back. */
    CHECK(n3_reward_step(critic, &x, 255, &one, &d, &out) == N3_OK);
    CHECK(out.surprise == 255ll << 19 && out.verdict == 255ll << 19 && out.judged == 1);
    CHECK(out.value == 255ll << 15 && out.side == 0 && out.lessons == 0);
    /* nothing felt: ahead = V and delta = G(V) - V = -V / 2 */
    CHECK(n3_reward_step(critic, &x, 0, &none, &d, &out) == N3_OK);
    CHECK(out.surprise == -(255ll << 14) && out.judged == 0 && out.verdict == 0);
}

/* After 2^H quiet ticks (S = 1, H = 6) the weights are 0, so a meal's verdict is its reward's part. */
static n3_reward_t *warmed(uint64_t *memory, uint8_t acts)
{
    n3_reward_settings_t s = settings_of(0, acts, 1, N3_REWARD_DECLARED);
    n3_reward_t *critic = started(memory, &s);
    n3_reward_report_t out;
    uint8_t c[2] = {0, 0};
    int8_t d[2] = {0, 0};
    int t;
    for (t = 0; t < 64; t++) {
        CHECK(n3_reward_step(critic, NULL, 0, c, d, &out) == N3_OK && out.surprise == 0);
    }
    return critic;
}

static void test_lessons_wait_for_the_warm_up_and_follow_the_direction(void)
{
    n3_reward_settings_t s = settings_of(0, 1, 1, N3_REWARD_DECLARED);
    n3_reward_t *critic = started(memory_a, &s);
    n3_reward_report_t out;
    uint8_t none = 0, one = 1;
    int8_t higher = 1, lower = -1, unknown = 0;
    int t;
    for (t = 0; t < 63; t++) {
        CHECK(n3_reward_step(critic, NULL, 0, &none, &unknown, &out) == N3_OK);
    }
    CHECK(n3_reward_step(critic, NULL, 255, &one, &higher, &out) == N3_OK); /* t = 63 */
    CHECK(out.judged == 1 && out.verdict > 0 && out.side == 0 && out.lessons == 0);

    critic = warmed(memory_a, 1);
    CHECK(n3_reward_step(critic, NULL, 255, &one, &higher, &out) == N3_OK);
    CHECK(out.verdict == 255ll << 19 && out.side == -1 && out.lessons == 1); /* good, lay higher: erred low */
    critic = warmed(memory_a, 1);
    CHECK(n3_reward_step(critic, NULL, 255, &one, &lower, &out) == N3_OK && out.side == 1);
    critic = warmed(memory_a, 1);
    CHECK(n3_reward_step(critic, NULL, -255, &one, &higher, &out) == N3_OK && out.side == 1);
    critic = warmed(memory_a, 1);
    CHECK(n3_reward_step(critic, NULL, 255, &one, &unknown, &out) == N3_OK);
    CHECK(out.judged == 1 && out.side == 0 && out.lessons == 0);
    critic = warmed(memory_a, 1);
    CHECK(n3_reward_step(critic, NULL, 255, &none, &higher, &out) == N3_OK); /* felt, but no act */
    CHECK(out.judged == 0 && out.side == 0 && out.verdict == 0);
}

static void test_two_lessons_go_as_their_sums_sign(void)
{
    n3_reward_t *critic = warmed(memory_a, 2);
    n3_reward_report_t out;
    uint8_t both[2] = {1, 2};
    int8_t agree[2] = {1, 1}, clash[2] = {1, -1};
    CHECK(n3_reward_step(critic, NULL, 255, both, agree, &out) == N3_OK);
    CHECK(out.side == -1 && out.lessons == 2);
    critic = warmed(memory_a, 2);
    CHECK(n3_reward_step(critic, NULL, 255, both, clash, &out) == N3_OK);
    CHECK(out.side == 0 && out.lessons == 2);
}

/* A stream where reading 0 foretells the reward, so its weight is not 0 by tick 300. */
static void live(n3_reward_t *critic, int ticks, int32_t *x, n3_reward_report_t *out)
{
    uint8_t c = 0;
    int8_t d = 1;
    int t;
    for (t = 0; t < ticks; t++) {
        x[0] = (int32_t)draw(0, 255);
        x[1] = (int32_t)draw(0, 255);
        c = (uint8_t)(draw(0, 9) == 0);
        CHECK(n3_reward_step(critic, x, x[0] > 128 ? 50 : -50, &c, &d, out) == N3_OK);
    }
}

static void test_a_declared_reading_leaves_the_verdict_alone(void)
{
    uint8_t one = 1;
    int8_t d = 1;
    int32_t x[2], other[2];
    n3_reward_report_t a, b;
    int declared;
    for (declared = 0; declared < 2; declared++) {
        n3_reward_settings_t s = settings_of(2, 1, 2, N3_REWARD_DECLARED);
        n3_reward_t *first, *second;
        s.declared[0] = declared ? 1u : 0u;
        rng = 7;
        first = started(memory_a, &s);
        live(first, 300, x, &a);
        memcpy(memory_b, memory_a, sizeof memory_a);
        second = (n3_reward_t *)(void *)memory_b;
        other[0] = x[0] + 200;
        other[1] = x[1];
        CHECK(n3_reward_step(first, x, 10, &one, &d, &a) == N3_OK);
        CHECK(n3_reward_step(second, other, 10, &one, &d, &b) == N3_OK);
        CHECK(a.surprise != b.surprise);
        CHECK(declared ? a.verdict == b.verdict : a.verdict != b.verdict);
    }
}

static void test_the_own_effect_changes_only_the_verdict(void)
{
    n3_reward_settings_t d_settings = settings_of(2, 2, 2, N3_REWARD_DECLARED), l_settings = d_settings;
    n3_reward_t *declared, *learned;
    n3_reward_report_t a, b;
    int32_t x[2];
    uint8_t c[2];
    int8_t d[2];
    int32_t reward;
    int t, same = 1, verdicts_differ = 0, first_alone = 1;
    l_settings.own_effect = N3_REWARD_LEARNED;
    declared = started(memory_a, &d_settings); /* declares nothing: a learned effect starts there */
    learned = started(memory_b, &l_settings);
    rng = 11;
    for (t = 0; t < 2000; t++) {
        x[0] = (int32_t)draw(0, 255);
        x[1] = (int32_t)draw(0, 255);
        c[0] = (uint8_t)(t == 400 ? 1 : draw(0, 7) == 0);
        c[1] = (uint8_t)(t == 400 ? 1 : draw(0, 7) == 0);
        if (c[0] || c[1]) {
            x[c[0] ? 0 : 1] /= 4; /* an act lowers its reading */
        }
        d[0] = (int8_t)draw(-1, 1);
        d[1] = (int8_t)draw(-1, 1);
        reward = (int32_t)draw(-3, 3);
        CHECK(n3_reward_step(declared, x, reward, c, d, &a) == N3_OK);
        CHECK(n3_reward_step(learned, x, reward, c, d, &b) == N3_OK);
        same &= a.surprise == b.surprise && a.value == b.value;
        if (t >= 1 && c[0] + c[1] == 1 && first_alone) { /* before an act's first time alone, it predicts nothing */
            CHECK(a.verdict == b.verdict);
            first_alone = 0;
        }
        verdicts_differ |= a.verdict != b.verdict;
    }
    CHECK(same && verdicts_differ);
}

static void test_inputs_at_their_bounds_stay_within_every_bound(void)
{
    static const uint8_t shapes[][4] = {{30, 1, 12, N3_REWARD_DECLARED}, {30, 1, 1, N3_REWARD_LEARNED},
                                        {1, 30, 1, N3_REWARD_LEARNED},   {15, 16, 6, N3_REWARD_DECLARED},
                                        {0, 31, 3, N3_REWARD_DECLARED},  {30, 1, 12, N3_REWARD_LEARNED}};
    int32_t x[30];
    uint8_t c[31];
    int8_t d[31];
    size_t k;
    for (k = 0; k < sizeof shapes / sizeof shapes[0]; k++) {
        n3_reward_settings_t s = settings_of(shapes[k][0], shapes[k][1], shapes[k][2], shapes[k][3]);
        n3_reward_t *critic;
        n3_reward_report_t out;
        int t, i, within = 1;
        if (s.own_effect == N3_REWARD_DECLARED) {
            for (i = 0; i < s.acts; i++) {
                s.declared[i] = every_reading(s.readings) & (uint32_t)draw(0, 0x3FFFFFFF);
            }
        }
        critic = started(memory_a, &s);
        for (t = 0; t < 6000; t++) {
            const int wild = (t / 500) % 2;
            for (i = 0; i < s.readings; i++) {
                x[i] = wild ? (draw(0, 1) ? N3_REWARD_READING_MAX : -N3_REWARD_READING_MAX)
                            : (int32_t)draw(-N3_REWARD_READING_MAX, N3_REWARD_READING_MAX);
            }
            for (i = 0; i < s.acts; i++) {
                c[i] = (uint8_t)(wild ? 255 * draw(0, 1) : draw(0, 3) == 0);
                d[i] = (int8_t)draw(-1, 1);
            }
            CHECK(n3_reward_step(critic, x, wild ? (draw(0, 1) ? 255 : -255) : (int32_t)draw(-255, 255), c, d,
                                 &out) == N3_OK);
            within &= out.value <= (1ll << 33) && out.value >= -(1ll << 33);
            within &= out.surprise < (1ll << 35) && out.surprise > -(1ll << 35);
            within &= out.side >= -1 && out.side <= 1 && out.lessons <= s.acts;
        }
        CHECK(within);
    }
}


#define GIVEN_WORDS 65536
#define REPORT_WORDS 32768
#define REPORT_FIELDS 6
static int32_t settings_words[4 + N3_REWARD_MAX_INPUTS];
static int32_t *given;    /* GIVEN_WORDS, taken by main */
static int64_t *expected; /* REPORT_WORDS */
static uint64_t vector_state[2048 / 8];
static char manifest[8192];

/* One case: its settings, its ticks run from a fresh critic, every report compared. */
static void run_case(const char *root, const char *set, const char *name)
{
    char file[96];
    n3_reward_settings_t s;
    n3_reward_t *critic = NULL;
    n3_reward_report_t r;
    size_t words, readings, acts, row, ticks, t, k, wrong = 0;
    int32_t x[N3_REWARD_MAX_INPUTS];
    uint8_t c[N3_REWARD_MAX_INPUTS];
    int8_t d[N3_REWARD_MAX_INPUTS];

    snprintf(file, sizeof file, "%s.settings.bin", name);
    words = load_bundle(root, set, file, settings_words, sizeof settings_words) / 4;
    memset(&s, 0, sizeof s);
    s.readings = (uint8_t)settings_words[0];
    s.acts = (uint8_t)settings_words[1];
    s.horizon = (uint8_t)settings_words[2];
    s.own_effect = (uint8_t)settings_words[3];
    CHECK(words == 4u + s.acts && s.acts <= N3_REWARD_MAX_INPUTS);
    for (k = 0; k < s.acts && k + 4 < words; k++) {
        s.declared[k] = (uint32_t)settings_words[4 + k];
    }
    CHECK(n3_reward_start(vector_state, sizeof vector_state, &s, &critic) == N3_OK);
    readings = s.readings;
    acts = s.acts;
    row = 1u + readings + 2u * acts;
    snprintf(file, sizeof file, "%s.given.bin", name);
    ticks = load_bundle(root, set, file, given, GIVEN_WORDS * sizeof *given) / 4 / row;
    snprintf(file, sizeof file, "%s.reports.bin", name);
    CHECK(load_bundle(root, set, file, expected, REPORT_WORDS * sizeof *expected) == ticks * REPORT_FIELDS * 8 &&
          ticks > 0);
    for (t = 0; t < ticks && critic != NULL; t++) {
        const int32_t *g = given + t * row;
        const int64_t *e = expected + t * REPORT_FIELDS;
        for (k = 0; k < readings; k++) {
            x[k] = g[1u + k];
        }
        for (k = 0; k < acts; k++) {
            c[k] = (uint8_t)g[1u + readings + k];
            d[k] = (int8_t)g[1u + readings + acts + k];
        }
        if (n3_reward_step(critic, x, g[0], c, d, &r) != N3_OK || r.side != e[0] || r.judged != e[1] ||
            r.lessons != e[2] || r.verdict != e[3] || r.surprise != e[4] || r.value != e[5]) {
            if (wrong++ == 0) {
                fprintf(stderr, "%s/%s: tick %lu differs from the vectors\n", set, name, (unsigned long)t);
            }
        }
    }
    CHECK(wrong == 0);
}

/* A set is known by its folder: its manifest's settings name the cases (spec/vectors/README.md, reward_v1). */
static void test_a_reward_set_holds(const char *root, const char *set)
{
    char name[64];
    const char *at;
    int cases = 0;
    load_manifest(root, set, manifest, sizeof manifest);
    CHECK(strstr(manifest, "\"kind\": \"reward\"") != NULL);
    at = manifest_value(manifest, "cases");
    while (at != NULL && (at = manifest_text(at, "name", name, sizeof name)) != NULL) {
        run_case(root, set, name);
        cases++;
    }
    CHECK(cases > 0);
}

int main(int argc, char **argv)
{
    int k;
    if (argc < 2) {
        fprintf(stderr, "usage: %s <vectors root> [set ...]\n", argv[0]);
        return 2;
    }
    test_the_state_is_sized_by_the_settings();
    test_settings_out_of_range_are_refused();
    test_a_refused_start_writes_nothing();
    test_a_refused_step_changes_nothing();
    test_no_readings_need_no_array();
    test_the_first_tick_starts_the_value_and_judges_nothing();
    test_a_meal_after_a_quiet_tick_by_hand();
    test_lessons_wait_for_the_warm_up_and_follow_the_direction();
    test_two_lessons_go_as_their_sums_sign();
    test_a_declared_reading_leaves_the_verdict_alone();
    test_the_own_effect_changes_only_the_verdict();
    test_inputs_at_their_bounds_stay_within_every_bound();
    TEST_TAKE(given, GIVEN_WORDS);
    TEST_TAKE(expected, REPORT_WORDS);
    if (argc == 2) {
        test_a_reward_set_holds(argv[1], "reward_v1");
    }
    for (k = 2; k < argc; k++) {
        test_a_reward_set_holds(argv[1], argv[k]);
    }
    return report("test_reward");
}
