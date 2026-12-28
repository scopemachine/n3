/* The reward critic (spec/critics/reward.md): its calls and refusals (section 9), a tick worked out by hand from
 * section 6, its bounds (8), and its vector sets, each case run from a fresh critic, every tick bit for bit.
 *
 *   test_reward <vectors root> [set ...]      (with no set named, reward_v1)
 */
#include "check.h"
#include "n3.h"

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
    CHECK(n3_reward_step((n3_reward_t *)(void *)memory_a, x, 0, c, d, 0, &out) == N3_ERR_STATE); /* never started */
    critic = started(memory_a, &s);
    for (t = 0; t < 20; t++) {
        CHECK(n3_reward_step(critic, x, (int32_t)(t % 3) - 1, c, d, 0, &out) == N3_OK);
    }
    memcpy(memory_b, memory_a, sizeof memory_a);
    memset(&out, 0x5A, sizeof out);
    untouched = out;
    CHECK(n3_reward_step(NULL, x, 0, c, d, 0, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, 0, c, d, 0, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, NULL, 0, c, d, 0, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, 0, NULL, d, 0, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, 0, c, NULL, 0, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, wide, 0, c, d, 0, &out) == N3_ERR_ARGUMENT);
    wide[0] = -N3_REWARD_READING_MAX - 1;
    CHECK(n3_reward_step(critic, wide, 0, c, d, 0, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, 256, c, d, 0, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, -256, c, d, 0, &out) == N3_ERR_ARGUMENT);
    CHECK(n3_reward_step(critic, x, 0, c, wrong, 0, &out) == N3_ERR_ARGUMENT); /* checked where no act was done too */
    CHECK(memcmp(memory_a, memory_b, sizeof memory_a) == 0 && memcmp(&out, &untouched, sizeof out) == 0);
    ((unsigned char *)memory_a)[0] ^= 1u; /* the mark overwritten */
    CHECK(n3_reward_step(critic, x, 0, c, d, 0, &out) == N3_ERR_STATE);
    memcpy(memory_a, memory_b, sizeof memory_a);
    ((unsigned char *)memory_a)[12] ^= 1u; /* the readings kept beside it */
    CHECK(n3_reward_step(critic, x, 0, c, d, 0, &out) == N3_ERR_STATE);
    memcpy(memory_a, memory_b, sizeof memory_a);
    CHECK(n3_reward_step(critic, edge, 255, c, d, 0, &out) == N3_OK);
    CHECK(n3_reward_step(critic, edge, -255, c, d, 0, &out) == N3_OK);
}

static void test_no_readings_need_no_array(void)
{
    n3_reward_settings_t s = settings_of(0, 1, 1, N3_REWARD_DECLARED);
    n3_reward_t *critic = started(memory_a, &s);
    n3_reward_report_t out;
    uint8_t c = 1;
    int8_t d = 1;
    CHECK(n3_reward_step(critic, NULL, 1, &c, &d, 0, &out) == N3_OK);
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
    CHECK(n3_reward_step(critic, &x, 255, &c, &d, 0, &out) == N3_OK);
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
    CHECK(n3_reward_step(critic, &x, 0, &none, &d, 0, &out) == N3_OK);
    /* the mark is 6,630, a feature of div(6630 * 256 * 64, 65536) = 1,657 at its floor of a byte; the weights are 0, so
     * delta is the reward's part 255 << 19, and so is the verdict; the bias weight takes e * delta >> 10 with
     * e = 2^20, so V = 64 * 255 * 2^29 >> 20 = 255 * 2^15. The warm-up (2^6 ticks) holds the lesson back. */
    CHECK(n3_reward_step(critic, &x, 255, &one, &d, 0, &out) == N3_OK);
    CHECK(out.surprise == 255ll << 19 && out.verdict == 255ll << 19 && out.judged == 1);
    CHECK(out.value == 255ll << 15 && out.side == 0 && out.lessons == 0);
    /* nothing felt: ahead = V and delta = G(V) - V = -V / 2 */
    CHECK(n3_reward_step(critic, &x, 0, &none, &d, 0, &out) == N3_OK);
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
        CHECK(n3_reward_step(critic, NULL, 0, c, d, 0, &out) == N3_OK && out.surprise == 0);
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
        CHECK(n3_reward_step(critic, NULL, 0, &none, &unknown, 0, &out) == N3_OK);
    }
    CHECK(n3_reward_step(critic, NULL, 255, &one, &higher, 0, &out) == N3_OK); /* t = 63 */
    CHECK(out.judged == 1 && out.verdict > 0 && out.side == 0 && out.lessons == 0);

    critic = warmed(memory_a, 1);
    CHECK(n3_reward_step(critic, NULL, 255, &one, &higher, 0, &out) == N3_OK);
    CHECK(out.verdict == 255ll << 19 && out.side == -1 && out.lessons == 1); /* good, lay higher: erred low */
    critic = warmed(memory_a, 1);
    CHECK(n3_reward_step(critic, NULL, 255, &one, &lower, 0, &out) == N3_OK && out.side == 1);
    critic = warmed(memory_a, 1);
    CHECK(n3_reward_step(critic, NULL, -255, &one, &higher, 0, &out) == N3_OK && out.side == 1);
    critic = warmed(memory_a, 1);
    CHECK(n3_reward_step(critic, NULL, 255, &one, &unknown, 0, &out) == N3_OK);
    CHECK(out.judged == 1 && out.side == 0 && out.lessons == 0);
    critic = warmed(memory_a, 1);
    CHECK(n3_reward_step(critic, NULL, 255, &none, &higher, 0, &out) == N3_OK); /* felt, but no act */
    CHECK(out.judged == 0 && out.side == 0 && out.verdict == 0);
}

static void test_two_lessons_go_as_their_sums_sign(void)
{
    n3_reward_t *critic = warmed(memory_a, 2);
    n3_reward_report_t out;
    uint8_t both[2] = {1, 2};
    int8_t agree[2] = {1, 1}, clash[2] = {1, -1};
    CHECK(n3_reward_step(critic, NULL, 255, both, agree, 0, &out) == N3_OK);
    CHECK(out.side == -1 && out.lessons == 2);
    critic = warmed(memory_a, 2);
    CHECK(n3_reward_step(critic, NULL, 255, both, clash, 0, &out) == N3_OK);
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
        CHECK(n3_reward_step(critic, x, x[0] > 128 ? 50 : -50, &c, &d, 0, out) == N3_OK);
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
        CHECK(n3_reward_step(first, x, 10, &one, &d, 0, &a) == N3_OK);
        CHECK(n3_reward_step(second, other, 10, &one, &d, 0, &b) == N3_OK);
        CHECK(a.surprise != b.surprise);
        CHECK(declared ? a.verdict == b.verdict : a.verdict != b.verdict);
    }
}

/* --- after skipped ticks (section 6, "After a gap") ------------------------------------------------------------------- */

#define LONGEST UINT32_MAX /* the longest gap a tick is told of */

/* S = 1: a tick halves what a value is worth. After 255 felt, the value is 255 x 2^15 (by hand, above). */
static void test_what_comes_after_a_gap_is_worth_less_by_the_time_that_passed(void)
{
    static const struct {
        uint32_t skipped;
        int64_t left; /* of the value, in 1/8, as this tick is told of that many */
    } gaps[] = {{0, 4}, {1, 2}, {2, 1}, {LONGEST, 0}};
    size_t k;
    for (k = 0; k < sizeof gaps / sizeof gaps[0]; k++) {
        n3_reward_settings_t s = settings_of(1, 1, 1, N3_REWARD_DECLARED);
        n3_reward_t *critic = started(memory_a, &s);
        n3_reward_report_t out;
        int32_t x = 0;
        uint8_t none = 0;
        int8_t d = 0;
        CHECK(n3_reward_step(critic, &x, 0, &none, &d, 0, &out) == N3_OK);
        CHECK(n3_reward_step(critic, &x, 255, &none, &d, 0, &out) == N3_OK && out.value == 255ll << 15);
        CHECK(n3_reward_step(critic, &x, 0, &none, &d, gaps[k].skipped, &out) == N3_OK);
        CHECK(out.surprise == -(255ll << 12) * (8 - gaps[k].left));
    }
}

static void test_an_act_and_a_good_told_as_a_gap_ends_are_judged_whole(void)
{
    static const uint32_t gaps[] = {0, 1, 100, LONGEST};
    size_t k;
    for (k = 0; k < sizeof gaps / sizeof gaps[0]; k++) {
        n3_reward_t *critic = warmed(memory_a, 1);
        n3_reward_report_t out;
        uint8_t one = 1;
        int8_t higher = 1;
        CHECK(n3_reward_step(critic, NULL, 255, &one, &higher, gaps[k], &out) == N3_OK);
        CHECK(out.verdict == 255ll << 19 && out.side == -1 && out.lessons == 1);
    }
}

/* The verdict on an act nothing was felt for, a while after a gap or a tick at which 255 was felt: less the usual surprise. */
static void test_what_is_felt_as_a_gap_ends_does_not_become_usual(void)
{
    uint32_t skipped;
    for (skipped = 0; skipped < 2; skipped++) {
        n3_reward_t *critic = warmed(memory_a, 1);
        n3_reward_report_t out;
        uint8_t none = 0, one = 1;
        int8_t d = 1;
        CHECK(n3_reward_step(critic, NULL, 255, &none, &d, skipped, &out) == N3_OK);
        CHECK(n3_reward_step(critic, NULL, 0, &one, &d, LONGEST, &out) == N3_OK && out.judged == 1);
        CHECK(skipped ? out.verdict == 0 : out.verdict < 0);
    }
}

/* What the second time an act is done adds to the value, after it was done once, then a tick told of `gap` skipped at which
 * `with_it` was felt, then one at which `after` was. */
static int64_t credit(uint8_t horizon, uint32_t gap, int32_t with_it, int32_t after)
{
    int64_t value[2];
    uint8_t again;
    for (again = 0; again < 2; again++) {
        n3_reward_settings_t s = settings_of(0, 1, horizon, N3_REWARD_DECLARED);
        n3_reward_t *critic = started(memory_a, &s);
        n3_reward_report_t out;
        uint8_t none = 0, one = 1;
        int8_t d = 0;
        CHECK(n3_reward_step(critic, NULL, 0, &none, &d, 0, &out) == N3_OK);
        CHECK(n3_reward_step(critic, NULL, 0, &one, &d, 0, &out) == N3_OK);
        CHECK(n3_reward_step(critic, NULL, with_it, &none, &d, gap, &out) == N3_OK);
        CHECK(n3_reward_step(critic, NULL, after, &none, &d, 0, &out) == N3_OK);
        CHECK(n3_reward_step(critic, NULL, 0, &again, &d, 0, &out) == N3_OK);
        value[again] = out.value;
    }
    return value[1] - value[0];
}

static void test_a_good_is_the_doing_of_what_came_shortly_before_it_and_not_of_what_came_before_a_long_gap(void)
{
    uint8_t horizon;
    for (horizon = 1; horizon <= N3_REWARD_MAX_HORIZON; horizon++) {
        CHECK(credit(horizon, 0, 255, 0) > 0 && credit(horizon, 0, 0, 255) > 0);
        CHECK(credit(horizon, LONGEST, 255, 0) > 0);  /* felt before the gap, told as it ends */
        CHECK(credit(horizon, LONGEST, 0, 255) <= 0); /* felt long after */
    }
}

/* Food eaten is good some ticks later, so the value rises when it is eaten: a critic that has learnt it, on a quiet tick. */
static n3_reward_t *fed(int64_t *quiet)
{
    n3_reward_settings_t s = settings_of(0, 1, 4, N3_REWARD_DECLARED);
    n3_reward_t *critic = started(memory_a, &s);
    n3_reward_report_t out;
    int8_t d = 0;
    int t;
    for (t = 0; t < 6400; t++) {
        const uint8_t eats = (uint8_t)(t % 128 == 100);
        CHECK(n3_reward_step(critic, NULL, t % 128 == 108 ? 100 : 0, &eats, &d, 0, &out) == N3_OK);
    }
    *quiet = out.value;
    return critic;
}

static void test_what_was_done_before_a_long_gap_is_out_of_mind_after_it(void)
{
    static const uint32_t gaps[] = {0, 200};
    size_t k;
    for (k = 0; k < 2; k++) {
        n3_reward_report_t out;
        uint8_t none = 0, one = 1;
        int8_t d = 0;
        int64_t quiet, rise;
        n3_reward_t *critic = fed(&quiet);
        CHECK(n3_reward_step(critic, NULL, 0, &one, &d, 0, &out) == N3_OK);
        rise = out.value - quiet;
        CHECK(rise > 0);
        CHECK(n3_reward_step(critic, NULL, 0, &none, &d, gaps[k], &out) == N3_OK);
        CHECK(gaps[k] == 0 ? out.value - quiet > rise / 2 : out.value - quiet < rise / 10);
    }
}

/* It ate, and what it ate is known to be good: no gap that began after it makes that less so. */
static void test_an_act_told_as_a_gap_ends_is_judged_as_the_act_it_was(void)
{
    static const uint32_t gaps[] = {0, 1, 200, LONGEST};
    int64_t verdict[4], quiet;
    size_t k;
    for (k = 0; k < 4; k++) {
        n3_reward_report_t out;
        uint8_t one = 1;
        int8_t higher = 1;
        CHECK(n3_reward_step(fed(&quiet), NULL, 0, &one, &higher, gaps[k], &out) == N3_OK);
        verdict[k] = out.verdict;
        CHECK(out.side == -1 && verdict[k] > 0 && verdict[k] == verdict[0]);
    }
}

/* Nobody saw the readings move over a gap: the act is not judged by it, whatever is declared or was learnt. */
static void test_a_jump_of_the_readings_over_a_gap_is_no_news_of_the_act(void)
{
    static const uint8_t effects[] = {N3_REWARD_DECLARED, N3_REWARD_LEARNED};
    uint32_t skipped;
    size_t k;
    for (k = 0; k < sizeof effects; k++) {
        for (skipped = 0; skipped < 3; skipped++) {
            n3_reward_settings_t s = settings_of(2, 1, 2, effects[k]);
            n3_reward_t *here = started(memory_a, &s), *elsewhere = (n3_reward_t *)(void *)memory_b;
            n3_reward_report_t a, b;
            int32_t x[2], other[2];
            uint8_t one = 1;
            int8_t d = 1;
            rng = 7;
            live(here, 300, x, &a);
            memcpy(memory_b, memory_a, sizeof memory_a);
            other[0] = x[0] + 200, other[1] = x[1];
            CHECK(n3_reward_step(here, x, 10, &one, &d, skipped, &a) == N3_OK);
            CHECK(n3_reward_step(elsewhere, other, 10, &one, &d, skipped, &b) == N3_OK);
            CHECK(a.surprise != b.surprise); /* the value is of where it is now */
            CHECK(skipped > 0 ? a.verdict == b.verdict && a.side == b.side : a.verdict != b.verdict);
        }
    }
}

/* A learned own effect starts as one declared to be none, and stays so while the act is only ever done just before a gap. */
static void test_no_own_effect_is_learnt_over_a_gap(void)
{
    n3_reward_settings_t none = settings_of(2, 1, 2, N3_REWARD_DECLARED), learned = none;
    n3_reward_t *declares, *learns;
    n3_reward_report_t a, b;
    int32_t x[2];
    int32_t reward;
    uint32_t skipped;
    uint8_t c;
    int8_t d = 1;
    int t, same = 1, differs = 0, seen = 0; /* seen: the times it was done with no gap after it */
    learned.own_effect = N3_REWARD_LEARNED;
    declares = started(memory_a, &none), learns = started(memory_b, &learned);
    rng = 13;
    for (t = 0; t < 2000; t++) {
        const int gaps = t < 1000;
        c = (uint8_t)(draw(0, 7) == 0);
        seen += c && !gaps;
        x[0] = (int32_t)draw(0, 255) / (c ? 4 : 1); /* the act lowers it */
        x[1] = (int32_t)draw(0, 255);
        reward = (int32_t)draw(-3, 3);
        skipped = c && gaps ? 2u : 0u;
        CHECK(n3_reward_step(declares, x, reward, &c, &d, skipped, &a) == N3_OK);
        CHECK(n3_reward_step(learns, x, reward, &c, &d, skipped, &b) == N3_OK);
        same &= seen > 1 || a.verdict == b.verdict; /* the first is judged before anything is learnt of it */
        differs |= a.verdict != b.verdict;
    }
    CHECK(same && differs);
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
        CHECK(n3_reward_step(declared, x, reward, c, d, 0, &a) == N3_OK);
        CHECK(n3_reward_step(learned, x, reward, c, d, 0, &b) == N3_OK);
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
    static const uint32_t gaps[] = {1, 30, LONGEST};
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
                                 draw(0, 3) ? 0u : gaps[draw(0, 2)], &out) == N3_OK);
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
    row = 2u + readings + 2u * acts;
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
        if (n3_reward_step(critic, x, g[0], c, d, (uint32_t)g[row - 1u], &r) != N3_OK || r.side != e[0] || r.judged != e[1] ||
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
    test_what_comes_after_a_gap_is_worth_less_by_the_time_that_passed();
    test_an_act_and_a_good_told_as_a_gap_ends_are_judged_whole();
    test_what_is_felt_as_a_gap_ends_does_not_become_usual();
    test_a_good_is_the_doing_of_what_came_shortly_before_it_and_not_of_what_came_before_a_long_gap();
    test_what_was_done_before_a_long_gap_is_out_of_mind_after_it();
    test_an_act_told_as_a_gap_ends_is_judged_as_the_act_it_was();
    test_a_jump_of_the_readings_over_a_gap_is_no_news_of_the_act();
    test_no_own_effect_is_learnt_over_a_gap();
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
