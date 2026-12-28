/* A device's rewards (bundle.md, 19; critics/reward.md, 2 and 11; arithmetic.md, 16h): what a critic is told of what was
 * sensed, done and felt, told by a critic made for it; and what the device refuses, saying where. On device_act_v1's bundle,
 * whose first output acts, with a reward added to it; and a reward for an output that decides (arithmetic.md, 16n), on
 * device_label_v1's second.
 *
 *   test_device_reward <vectors root>
 */
#include <stddef.h>

#include "check.h"
#include "n3.h"
#include "n3_core.h"
#include "n3_device.h" /* the tests look inside a device; a firmware never does */
#include "n3_internal.h"
#include "n3_outcome.h"

#define SET "device_act_v1"
#define WORDS 8192u
#define NEAR 0
#define FAR 1

/* --- a critic made for the tests, written by hand as `n3 build` writes one -------------------------------------------- */

typedef struct {
    int32_t says; /* a setting: which way the output erred, whenever something was felt */
    n3_kept_u32s_t ticks;
} ear_t;

static n3_told_t told;
static int32_t reads[2];
static uint8_t done[2];
static int8_t toward[2];
static uint32_t heard;
static uint32_t left; /* of what it kept, as this tick finds it */

static int ear_judge(const void *own, const n3_told_t *now)
{
    const ear_t *ear = (const ear_t *)own;
    uint8_t k;
    told = *now;
    for (k = 0; k < 2; k++) {
        reads[k] = now->reads[k], done[k] = now->done[k], toward[k] = now->toward[k];
    }
    left = ear->ticks.at[0];
    heard = ++ear->ticks.at[0];
    return now->felt != 0 ? (int)ear->says : 0;
}

static const char *ear_refusal(const void *own, const n3_told_t *now)
{
    (void)own;
    return now->n_reads == 2 && now->n_acts == 2 ? NULL : "it hears two readings and two acts";
}

static const n3_core_member_t ear_settings[] = {{"says", (uint16_t)offsetof(ear_t, says), N3_CORE_NUMBER, N3_CORE_I32},
                                                {NULL, 0, 0, 0}};
static const n3_core_member_t ear_keeps[] = {{"ticks", (uint16_t)offsetof(ear_t, ticks), N3_CORE_KEPT, N3_CORE_U32},
                                             {NULL, 0, 0, 0}};
static const n3_critic_t ear = {"ear", 3, sizeof(ear_t), ear_judge, ear_refusal, ear_settings, ear_keeps};
static const n3_critic_t *const critics[] = {&ear};
static const n3_cores_t cores = {NULL, 0, critics, 1};

/* --- device_act_v1's bundle with a REWARDS section ------------------------------------------------------------------- */

static uint32_t *plain_words, *deciding_words, *words;
static uint8_t *bundle; /* in `words` */
static size_t plain_len, deciding_len, bundle_len, section_at; /* the section's first byte */

static uint8_t *put(uint8_t *at, const void *bytes, size_t n)
{
    memcpy(at, bytes, n);
    return at + n;
}

static uint8_t *put_name(uint8_t *at, const char *name)
{
    memset(at, 0, N3_DEVICE_NAME_BYTES);
    memcpy(at, name, strlen(name));
    return at + N3_DEVICE_NAME_BYTES;
}

/* One reward, `bumper`, of the first output: it reads the second input and the first, for acts near and far. */
static void with_reward(const char *critic, uint8_t version, const uint32_t *settings, size_t n)
{
    static const uint8_t count[4] = {1, 0, 0, 0}, reading[4] = {1, 0, 0, 0};
    const uint8_t head[12] = {version, 0, 0, 2, 2, 0, 0, 0, (uint8_t)(4u * n), 0, 0, 0};
    uint8_t *at = put(bundle, plain_words, plain_len), *section = at;
    at = put(at + 8, count, 4);
    at = put_name(put_name(at, "bumper"), critic);
    at = put(put(at, head, sizeof head), reading, 4);
    at = put(put_name(put_name(at, "near"), "far"), settings, 4u * n);
    memset(section, 0, 8);
    section[0] = N3_TAG_REWARDS;
    section[4] = (uint8_t)(at - section - 8), section[5] = (uint8_t)((at - section - 8) >> 8);
    bundle[6]++; /* the sections it holds */
    section_at = (size_t)(section - bundle) + 8u;
    bundle_len = (size_t)(at - bundle);
}

static const uint32_t says_high[] = {2, 1, 0, 1}; /* the format; it keeps one number, from 0; says */

static uint64_t *block; /* TEST_DEVICE_BYTES */
static n3_device_t *device;
static n3_device_report_t tick_report;
static int32_t sensed[2];

static int32_t read_sensed(void *context)
{
    return sensed[(uintptr_t)context];
}

static void open_here(const n3_cores_t *with)
{
    CHECK(n3_device_open(block, TEST_DEVICE_BYTES, bundle, bundle_len, with, &device, NULL) == N3_OK);
    CHECK(n3_device_input(device, "light-left", read_sensed, (void *)(uintptr_t)0) == N3_OK &&
          n3_device_input(device, "light-right", read_sensed, (void *)(uintptr_t)1) == N3_OK);
}

static void open_with_ear(void)
{
    with_reward("ear", 3, says_high, 4);
    open_here(&cores);
    CHECK(n3_device_act_index(device, "near") == NEAR && n3_device_act_index(device, "far") == FAR &&
          n3_device_reward_index(device, "bumper") == 0);
}

static void tick(void)
{
    CHECK(n3_device_tick(device, &tick_report, sizeof tick_report) == N3_OK);
}

/* --- what a critic is told ------------------------------------------------------------------------------------------- */

static void test_it_is_told_this_ticks_readings_and_what_came_since_the_last(void)
{
    open_with_ear();
    sensed[0] = 11, sensed[1] = 22;
    CHECK(n3_device_did(device, FAR, -1) == N3_OK && n3_device_did(device, FAR, -1) == N3_OK &&
          n3_device_did(device, NEAR, 1) == N3_OK && n3_device_did(device, NEAR, -1) == N3_OK &&
          n3_device_reward(device, 0, 3) == N3_OK && n3_device_reward(device, 0, -5) == N3_OK);
    tick();
    CHECK(told.n_reads == 2 && told.n_acts == 2 && reads[0] == 22 && reads[1] == 11); /* in the reward's order */
    CHECK(done[NEAR] == 2 && toward[NEAR] == 0 && done[FAR] == 2 && toward[FAR] == -1 && told.felt == -2);
    sensed[1] = -7;
    tick();
    CHECK(heard == 2 && reads[0] == -7 && done[NEAR] == 0 && done[FAR] == 0 && toward[FAR] == 0 && told.felt == 0);
}

/* The ticks skipped just before a tick are told on that tick, however many times they were said. */
static void test_it_is_told_the_ticks_skipped_just_before(void)
{
    open_with_ear();
    CHECK(n3_device_missed(device, 5) >= N3_OK && n3_device_missed(device, 2) >= N3_OK);
    tick();
    CHECK(told.skipped == 7);
    tick();
    CHECK(told.skipped == 0);
    CHECK(n3_device_missed(device, UINT32_MAX) >= N3_OK && n3_device_missed(device, 9) >= N3_OK);
    tick();
    CHECK(told.skipped == UINT32_MAX);
}

/* n³'s own, on a device: two that lived the same, one through a gap, say other things of the tick after it. */
static void test_n3s_own_is_told_of_them_too(void)
{
    static const uint32_t stated[] = {(1u << 8) | 2u, 0, 0}; /* horizon 2, declared: no act changes a reading */
    int64_t surprise[2];
    uint32_t skipped;
    int t;
    with_reward(N3_REWARD, N3_REWARD_VERSION, stated, 3);
    for (skipped = 0; skipped < 2; skipped++) {
        n3_device_rewards_t said;
        open_here(&n3_cores);
        for (t = 0; t < 40; t++) {
            sensed[0] = t % 7, sensed[1] = t % 5;
            CHECK(n3_device_reward(device, 0, 20) == N3_OK);
            tick();
        }
        CHECK(skipped == 0 || n3_device_missed(device, 1000) >= N3_OK);
        tick();
        CHECK(n3_device_rewards(device, &said) == N3_OK);
        surprise[skipped] = said.rewards[0].surprise;
    }
    CHECK(surprise[0] != surprise[1] && surprise[1] < 0); /* nothing felt, and all of the good expected was long ago */
}

/* What it keeps fades as its settings say, after it has judged the tick that tells of the gap. */
static void test_what_a_projects_critic_keeps_fades_once_it_has_judged(void)
{
    static const uint32_t halves[] = {2, 1, 2, 0x80000000u, 1}; /* one number, from 0, that fades to a half a tick; says */
    int t;
    with_reward("ear", 3, halves, 5);
    open_here(&cores);
    for (t = 0; t < 8; t++) {
        tick();
    }
    CHECK(left == 7 && heard == 8);
    CHECK(n3_device_missed(device, 2) >= N3_OK);
    tick();
    CHECK(left == 8 && heard == 9); /* what it was told of came before the gap */
    tick();
    CHECK(left == 2);               /* 9 / 2 / 2 */
    tick();
    CHECK(left == 3);               /* and with no gap nothing fades */
}

static void test_what_is_past_the_most_a_critic_is_told_is_that_most(void)
{
    uint32_t k;
    open_with_ear();
    sensed[0] = INT32_MIN, sensed[1] = N3_REWARD_READING_MAX + 1;
    for (k = 0; k < 70000u; k++) { /* more than half a word counts */
        CHECK(n3_device_did(device, NEAR, 1) == N3_OK && n3_device_did(device, FAR, -1) == N3_OK);
    }
    CHECK(n3_device_reward(device, 0, -255) == N3_OK && n3_device_reward(device, 0, -1) == N3_OK);
    tick();
    CHECK(reads[0] == N3_REWARD_READING_MAX && reads[1] == -N3_REWARD_READING_MAX);
    CHECK(done[NEAR] == 255 && toward[NEAR] == 1 && done[FAR] == 255 && toward[FAR] == -1 && told.felt == -255);
    CHECK(n3_device_did(device, NEAR, 0) == N3_OK);
    tick();
    CHECK(done[NEAR] == 1 && toward[NEAR] == 0 && told.felt == 0);
}

static void test_counters_that_wrap_tell_the_same(void)
{
    open_with_ear();
    device->acts[NEAR].done.given = device->acts[NEAR].done.taken = UINT32_MAX;
    device->rewards[0].felt.given = device->rewards[0].felt.taken = 3u;
    CHECK(n3_device_did(device, NEAR, 1) == N3_OK && n3_device_did(device, NEAR, 1) == N3_OK &&
          n3_device_reward(device, 0, -9) == N3_OK);
    tick();
    CHECK(done[NEAR] == 2 && toward[NEAR] == 1 && told.felt == -9);
}

/* What it says is told, and moves nothing while the output is still being taught. */
static void test_what_it_says_is_in_the_tick_that_felt_it(void)
{
    n3_device_rewards_t said;
    n3_device_acting_report_t acting;
    open_with_ear();
    tick();
    CHECK(n3_device_rewards(device, &said) == N3_OK && said.n_rewards == 1 && said.rewards[0].side == 0 &&
          said.rewards[0].judged == 0);
    CHECK(n3_device_reward(device, 0, 1) == N3_OK);
    tick();
    CHECK(said.rewards[0].side == 1 && said.rewards[0].judged == 1);
    CHECK(n3_device_acting(device, &acting) == N3_OK && acting.outputs[0] == N3_OUTPUT_ACTS);
}

/* --- what is refused --------------------------------------------------------------------------------------------------- */

static void test_a_call_for_what_the_device_does_not_have_is_refused(void)
{
    n3_device_rewards_t said;
    open_with_ear();
    CHECK(n3_device_act_index(device, "bumper") == N3_ERR_MISSING && n3_device_reward_index(device, "near") == N3_ERR_MISSING);
    CHECK(n3_device_act_index(NULL, "near") < 0 && n3_device_act_index(device, NULL) < 0);
    CHECK(n3_device_did(device, 2, 0) == N3_ERR_ARGUMENT && n3_device_did(device, -1, 0) == N3_ERR_ARGUMENT &&
          n3_device_did(device, NEAR, 2) == N3_ERR_ARGUMENT && n3_device_did(NULL, NEAR, 1) < 0);
    CHECK(n3_device_reward(device, 1, 1) == N3_ERR_ARGUMENT && n3_device_reward(device, 0, 256) == N3_ERR_ARGUMENT &&
          n3_device_reward(device, 0, INT32_MIN) == N3_ERR_ARGUMENT);
    CHECK(n3_device_rewards(device, NULL) == N3_ERR_ARGUMENT && n3_device_rewards(NULL, &said) < 0);
    tick();
    CHECK(done[NEAR] == 0 && done[FAR] == 0 && told.felt == 0); /* a refused call changes nothing */
}

static int refused_at(const n3_cores_t *own, int status, size_t offset)
{
    n3_refusal_t refusal = {N3_REFUSAL_SIZES};
    size_t bytes;
    return n3_device_needs(bundle, bundle_len, own, &bytes, &refusal) == status && refusal.at == N3_AT_REWARD &&
           refusal.part == 0 && refusal.offset == offset;
}

/* The section's bytes, each spoiled in turn, on a bundle that opens. */
static void test_a_reward_no_device_can_judge_is_refused_and_says_where(void)
{
    static const struct {
        size_t at;
        uint8_t byte;
    } spoiled[] = {
        {4, 0},             /* a reward without a name */
        {4 + 66, 2},        /* an output the device does not have */
        {4 + 68, 0},        /* no act */
        {4 + 69, 1},        /* a reserved byte */
        {4 + 72, 15},       /* settings of no whole word */
        {4 + 76, 2},        /* an input the device does not have */
        {4 + 77, 1},        /* one input twice */
        {4 + 78, 1},        /* past the readings, where the bytes are 0 */
        {4 + 80 + 64, 9},   /* the critic's settings: another format */
    };
    size_t k;
    static const uint32_t one_act[] = {(1u << 8) | 3u, 1}; /* n³'s own, declared for one act of two */
    with_reward("ear", 3, says_high, 4);
    for (k = 0; k < sizeof spoiled / sizeof spoiled[0]; k++) {
        const uint8_t kept = bundle[section_at + spoiled[k].at];
        bundle[section_at + spoiled[k].at] = spoiled[k].byte;
        CHECK(refused_at(&cores, N3_ERR_BUNDLE, section_at + 4u));
        bundle[section_at + spoiled[k].at] = kept;
    }
    memcpy(bundle + section_at + 4 + 80 + 32, "near", 4); /* one act twice */
    CHECK(refused_at(&cores, N3_ERR_BUNDLE, section_at + 4u));
    with_reward("ear", 4, says_high, 4); /* other C than this device's */
    CHECK(refused_at(&cores, N3_ERR_UNSUPPORTED, section_at + 4u));
    with_reward("ear", 3, says_high, 4);
    CHECK(refused_at(&n3_cores, N3_ERR_UNSUPPORTED, section_at + 4u)); /* n³ has none but its own */
    with_reward(N3_REWARD, N3_REWARD_VERSION, one_act, 2);
    CHECK(refused_at(&n3_cores, N3_ERR_BUNDLE, section_at + 4u));
}

/* --- an output that decides (arithmetic.md, 16n) ---------------------------------------------------------------------- */

#define DECIDING "device_label_v1" /* its night-light: off or on, by steps; button-1 says "wrong", button-on says on */
#define NIGHT_LIGHT 1
#define LIGHT_WEIGHTS (17u * 2u) /* 16 features and what always weighs, a value a class */
#define L 6u

static int wrong_button, on_button;

/* device_label_v1 with an outcome for `output`: the window, then how much the words of its two buttons weigh. */
static void with_outcome(uint8_t output, uint16_t version, const uint32_t *settings, size_t n)
{
    const uint8_t count[4] = {1, 0, 0, 0};
    const uint8_t head[12] = {(uint8_t)version, (uint8_t)(version >> 8), output, 0, 0, 0, 0, 0, (uint8_t)(4u * n), 0, 0, 0};
    uint8_t *at = put(bundle, deciding_words, deciding_len), *section = at;
    at = put_name(put_name(put(at + 8, count, 4), "comfort"), N3_OUTCOME);
    at = put(put(at, head, sizeof head), settings, 4u * n);
    memset(section, 0, 8);
    section[0] = N3_TAG_REWARDS;
    section[4] = (uint8_t)(at - section - 8);
    bundle[6]++;
    section_at = (size_t)(section - bundle) + 8u;
    bundle_len = (size_t)(at - bundle);
}

/* Its reader also learns from presses that confirm, which one with a reward does not (16n): that step, in deciding_words. */
static uint8_t *confirm_step(void)
{
    const uint8_t *part, *learning;
    size_t len;
    uint8_t k;
    for (k = 0; n3_bundle_section((const uint8_t *)deciding_words, deciding_len, (uint16_t)(N3_TAG_PART + k), &part, &len) == N3_OK; k++) {
        if (n3_bundle_section(part, len, N3_TAG_LEARNING, &learning, &len) == N3_OK && learning[1] == N3_LEARN_STEPS) {
            return (uint8_t *)deciding_words + (learning - (const uint8_t *)deciding_words) + 4;
        }
    }
    CHECK(0);
    return NULL;
}

static const uint32_t in_six_ticks[] = {L, 40, 5};

static void open_deciding(void)
{
    CHECK(n3_device_open(block, TEST_DEVICE_BYTES, bundle, bundle_len, &n3_cores, &device, NULL) == N3_OK);
    CHECK(n3_device_input(device, "light-window", read_sensed, (void *)(uintptr_t)0) == N3_OK &&
          n3_device_input(device, "light-lamp", read_sensed, (void *)(uintptr_t)1) == N3_OK);
    wrong_button = n3_device_feedback(device, "button-1");
    on_button = n3_device_feedback(device, "button-on");
    CHECK(wrong_button >= 0 && on_button >= 0 && n3_device_reward_index(device, "comfort") == 0);
}

static uint8_t decided(void)
{
    return tick_report.decisions[NIGHT_LIGHT];
}

/* Its sensors rest at one level, or show a scene. */
static void shows(int scene)
{
    sensed[0] = scene ? 3600 : 700, sensed[1] = scene ? 200 : 1000;
}

/* A device that was never told or felt anything decides as one without the reward: it starts from the same readout. */
static void test_before_it_felt_anything_a_reward_changes_nothing(void)
{
    static uint8_t plain[200];
    int with, t;
    for (with = 0; with < 2; with++) {
        if (with) {
            with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
        } else {
            memcpy(bundle, deciding_words, deciding_len);
            bundle_len = deciding_len;
        }
        CHECK(n3_device_open(block, TEST_DEVICE_BYTES, bundle, bundle_len, &n3_cores, &device, NULL) == N3_OK);
        CHECK(n3_device_input(device, "light-window", read_sensed, (void *)(uintptr_t)0) == N3_OK &&
              n3_device_input(device, "light-lamp", read_sensed, (void *)(uintptr_t)1) == N3_OK);
        for (t = 0; t < 200; t++) {
            sensed[0] = (t * 370) % 4096, sensed[1] = (t * 110) % 4096;
            CHECK(!with || n3_device_done(device, NIGHT_LIGHT, N3_NO_DECISION) == N3_OK);
            tick();
            CHECK(with ? decided() == plain[t] : 1);
            plain[t] = decided();
        }
    }
}

/* Whenever the scene comes it has the light as it chose for L ticks: off feels bad there, on feels good. */
static void lives_scenes(int scenes, int32_t off, int32_t on)
{
    int k, t;
    for (k = 0; k < scenes; k++) {
        uint8_t chosen;
        shows(1);
        tick();
        tick();
        chosen = decided();
        for (t = 0; t < (int)L + 2; t++) {
            shows(0);
            CHECK(t == 0 || n3_device_done(device, NIGHT_LIGHT, N3_NO_DECISION) == N3_OK);
            CHECK(t != 3 || n3_device_reward(device, 0, chosen ? on : off) == N3_OK);
            tick();
        }
        for (t = 0; t < 20; t++) {
            tick();
        }
    }
    shows(1);
    tick();
    tick();
}

/* It starts out with the light on there, by a lead of some twenty: what it feels outweighs that. */
static void test_it_comes_to_choose_what_feels_better_and_turns_when_that_does(void)
{
    with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
    open_deciding();
    lives_scenes(0, 0, 0);
    CHECK(decided() == 1);
    lives_scenes(40, 40, -40);
    CHECK(decided() == 0);
    lives_scenes(40, -40, 40);
    CHECK(decided() == 1);
}

/* What is felt before a tick, however often it is told, reaches the moments cut at 255 a tick. */
static void test_what_is_felt_reaches_the_moment_judged_and_is_told(void)
{
    n3_seen_reward_t seen;
    n3_device_rewards_t said;
    n3_device_acting_report_t acting;
    uint32_t t;
    with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
    open_deciding();
    CHECK(n3_device_seen_reward(device, 0, &seen) == N3_OK && seen.judged == 0 && seen.chosen == N3_NO_DECISION);
    shows(1);
    tick();
    CHECK(n3_device_reward(device, 0, 200) == N3_OK && n3_device_reward(device, 0, 200) == N3_OK);
    for (t = 1; t < L; t++) {
        tick();
        CHECK(n3_device_seen_reward(device, 0, &seen) == N3_OK && seen.judged == 0);
        CHECK(n3_device_done(device, NIGHT_LIGHT, N3_NO_DECISION) == N3_OK);
    }
    CHECK(n3_device_reward(device, 0, -5) == N3_OK);
    tick();
    CHECK(n3_device_seen_reward(device, 0, &seen) == N3_OK && seen.judged == 1 && seen.felt == 250 && seen.ago == L);
    CHECK(seen.after > seen.before);
    CHECK(n3_device_rewards(device, &said) == N3_OK && said.rewards[0].judged == 1 && said.rewards[0].side == 0);
    CHECK(n3_device_acting(device, &acting) == N3_OK && acting.outputs[NIGHT_LIGHT] == N3_OUTPUT_JUDGED);
    tick();
    CHECK(n3_device_seen_reward(device, 0, &seen) == N3_OK && seen.judged == 0 && seen.felt == 0);
}

/* "On" from its button weighs 5 and "wrong" from the other 40, against a scene where on costs 20. */
static void test_a_press_counts_as_its_source_weighs(void)
{
    with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
    open_deciding();
    lives_scenes(80, 0, -20);
    CHECK(decided() == 0 && n3_device_press(device, on_button) == N3_OK);
    tick();
    CHECK((tick_report.feedback[on_button] & N3_TOOK_LEARNT) && decided() == 0);
    CHECK(n3_device_press(device, wrong_button) == N3_OK);
    tick();
    CHECK((tick_report.feedback[wrong_button] & N3_TOOK_LEARNT) && decided() == 1);
}

/* The scene stays until its features no longer move. */
static void holds_scene(void)
{
    int t;
    shows(1);
    for (t = 0; t < 400; t++) {
        tick();
    }
}

static int64_t sum_of(const int64_t *weighed, uint8_t c)
{
    int64_t sum = 0;
    size_t j;
    for (j = c; j < LIGHT_WEIGHTS; j += 2u) {
        sum += weighed[j];
    }
    return sum;
}

/* What a watcher sees adds up: to the decision, to what was said, and to what the class judged was thought to be worth. */
static void test_what_is_seen_of_it_adds_up(void)
{
    static int64_t weighed[LIGHT_WEIGHTS], said[LIGHT_WEIGHTS], room[2u * LIGHT_WEIGHTS];
    n3_seen_output_t output;
    n3_seen_reward_t seen;
    n3_seen_word_t word;
    uint32_t t, judged = 0;
    with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
    open_deciding();
    CHECK(n3_device_watch_reward(device, 0, room, 2u * LIGHT_WEIGHTS) == N3_OK);
    for (t = 0; t < 300; t++) {
        shows(t % 30u < 3u);
        CHECK(n3_device_reward(device, 0, t % 30u == 5u ? -30 : 0) == N3_OK);
        tick();
        CHECK(n3_device_seen_output(device, NIGHT_LIGHT, &output, weighed, LIGHT_WEIGHTS) == N3_OK &&
              n3_device_seen_output_said(device, NIGHT_LIGHT, said, LIGHT_WEIGHTS) == N3_OK);
        CHECK(decided() == (sum_of(weighed, 1) > sum_of(weighed, 0)) && output.decided == decided());
        CHECK(sum_of(said, 0) == 0 && sum_of(said, 1) == 0); /* nobody said anything */
        CHECK(n3_device_seen_reward(device, 0, &seen) == N3_OK);
        if (seen.judged > 0) {
            judged++;
            CHECK(sum_of(room, seen.chosen) == seen.before && sum_of(room + LIGHT_WEIGHTS, seen.chosen) == seen.after);
        }
    }
    CHECK(judged > 20 && n3_device_watch_reward(device, 0, NULL, 0) == N3_OK);
    holds_scene();
    CHECK(n3_device_press(device, wrong_button) == N3_OK);
    tick();
    CHECK(n3_device_seen_output_said(device, NIGHT_LIGHT, said, LIGHT_WEIGHTS) == N3_OK);
    CHECK(n3_device_seen_word(device, (uint8_t)wrong_button, &word) == N3_OK && word.named == 1 - word.was);
    CHECK(sum_of(said, word.named) - sum_of(said, word.was) == 40LL * N3_OUTCOME_ONE);
}

/* The scene it ran from never hurt: told so, staying stops being feared, in one word of the world's instead of never. */
static void test_what_would_have_come_reaches_the_choice_it_is_about(void)
{
    static int64_t weighed[LIGHT_WEIGHTS];
    n3_seen_output_t output;
    int64_t feared;
    with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
    open_deciding();
    lives_scenes(40, -40, 0);
    holds_scene();
    CHECK(decided() == 1);
    CHECK(n3_device_seen_output(device, NIGHT_LIGHT, &output, weighed, LIGHT_WEIGHTS) == N3_OK);
    feared = sum_of(weighed, 0);
    CHECK(feared < 0 && n3_device_done(device, NIGHT_LIGHT, 1) == N3_OK);
    tick();
    CHECK(n3_device_done(device, NIGHT_LIGHT, N3_NO_DECISION) == N3_OK && n3_device_would(device, NIGHT_LIGHT, 0, 0) == N3_OK);
    tick();
    CHECK(n3_device_seen_output(device, NIGHT_LIGHT, &output, weighed, LIGHT_WEIGHTS) == N3_OK);
    CHECK(sum_of(weighed, 0) > feared * 51 / 100 && sum_of(weighed, 0) < feared * 49 / 100);
}

/* The largest a would carries, on either side of nothing, arrives whole. */
static void test_what_would_have_come_arrives_whole(void)
{
    static const int32_t amounts[] = {-N3_OUTCOME_MAX, -1, 0, 1, N3_OUTCOME_MAX};
    size_t k;
    for (k = 0; k < sizeof amounts / sizeof amounts[0]; k++) {
        static int64_t weighed[LIGHT_WEIGHTS];
        n3_seen_output_t output;
        int t;
        with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
        open_deciding();
        for (t = 0; t < 40; t++) { /* it halves what is left each time */
            shows(1);
            tick();
            CHECK(n3_device_done(device, NIGHT_LIGHT, 0) == N3_OK);
            tick();
            CHECK(n3_device_done(device, NIGHT_LIGHT, N3_NO_DECISION) == N3_OK &&
                  n3_device_would(device, NIGHT_LIGHT, 1, amounts[k]) == N3_OK);
            tick();
        }
        CHECK(n3_device_seen_output(device, NIGHT_LIGHT, &output, weighed, LIGHT_WEIGHTS) == N3_OK);
        CHECK(sum_of(weighed, 1) / 256 == (int64_t)amounts[k] * N3_OUTCOME_ONE / 256);
    }
}

/* What it felt and was told goes to another device and gives the same decisions, and the same again after more living. */
static void test_a_snapshot_carries_what_it_is_worth_and_the_usual(void)
{
    static uint8_t kept[16384], again[16384];
    size_t bytes, k;
    with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
    open_deciding();
    lives_scenes(30, -20, 5);
    CHECK(n3_device_press(device, wrong_button) == N3_OK);
    tick();
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_COPY, kept, sizeof kept, &bytes) == N3_OK);
    open_deciding();
    CHECK(n3_device_load(device, kept, bytes, NULL) == N3_OK);
    CHECK(n3_device_snapshot(device, N3_SNAPSHOT_COPY, again, sizeof again, &bytes) == N3_OK && memcmp(kept, again, bytes) == 0);
    for (k = 0; k < bytes; k++) { /* no byte of it can be wrong */
        kept[k] ^= 0x40u;
        CHECK(n3_device_load(device, kept, bytes, NULL) != N3_OK);
        kept[k] ^= 0x40u;
    }
}

static void test_calls_about_a_reward_an_output_does_not_have_are_refused(void)
{
    n3_seen_reward_t seen;
    int64_t room[4];
    with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
    open_deciding();
    CHECK(n3_device_done(device, 0, 0) == N3_ERR_ARGUMENT && n3_device_done(device, 2, 0) == N3_ERR_ARGUMENT &&
          n3_device_done(device, -1, 0) == N3_ERR_ARGUMENT && n3_device_done(device, NIGHT_LIGHT, 2) == N3_ERR_ARGUMENT &&
          n3_device_done(NULL, NIGHT_LIGHT, 0) < 0);
    CHECK(n3_device_would(device, 0, 0, 1) == N3_ERR_ARGUMENT && n3_device_would(device, NIGHT_LIGHT, 2, 1) == N3_ERR_ARGUMENT &&
          n3_device_would(device, NIGHT_LIGHT, 0, N3_OUTCOME_MAX + 1) == N3_ERR_ARGUMENT &&
          n3_device_would(device, NIGHT_LIGHT, 0, INT32_MIN) == N3_ERR_ARGUMENT && n3_device_would(NULL, NIGHT_LIGHT, 0, 0) < 0);
    CHECK(n3_device_seen_reward(device, 1, &seen) == N3_ERR_ARGUMENT && n3_device_seen_reward(device, 0, NULL) == N3_ERR_ARGUMENT);
    CHECK(n3_device_seen_output_said(device, 0, room, 4) == N3_ERR_ARGUMENT &&
          n3_device_seen_output_said(device, NIGHT_LIGHT, room, 4) == N3_ERR_ARGUMENT);
    CHECK(n3_device_watch_reward(device, 0, room, 4) == N3_ERR_ARGUMENT && n3_device_watch_reward(device, 0, room, 0) == N3_ERR_ARGUMENT);
    open_with_ear();
    CHECK(n3_device_seen_reward(device, 0, &seen) == N3_ERR_ARGUMENT && n3_device_watch_reward(device, 0, NULL, 0) == N3_ERR_ARGUMENT &&
          n3_device_done(device, 1, 0) == N3_ERR_ARGUMENT);
}

static void test_an_outcome_that_does_not_fit_its_output_is_refused(void)
{
    static const struct {
        uint32_t settings[4];
        size_t n;
        int opens;
    } stated[] = {
        {{1, 1, 1}, 3, 1},     {{N3_OUTCOME_WINDOW_MAX, N3_OUTCOME_MAX, N3_OUTCOME_MAX}, 3, 1},
        {{0, 1, 1}, 3, 0},     {{N3_OUTCOME_WINDOW_MAX + 1u, 1, 1}, 3, 0},
        {{6, 0, 1}, 3, 0},     {{6, 1, N3_OUTCOME_MAX + 1u}, 3, 0},
        {{6, 1}, 2, 0},        {{6, 1, 1, 1}, 4, 0}, /* a weight a source of its output, no fewer and no more */
        {{6}, 0, 0},
    };
    n3_refusal_t refusal = {N3_REFUSAL_SIZES};
    size_t k, bytes;
    for (k = 0; k < sizeof stated / sizeof stated[0]; k++) {
        with_outcome(NIGHT_LIGHT, 1, stated[k].settings, stated[k].n);
        CHECK(stated[k].opens ? n3_device_needs(bundle, bundle_len, &n3_cores, &bytes, NULL) == N3_OK
                              : refused_at(&n3_cores, N3_ERR_BUNDLE, section_at + 4u));
    }
    with_outcome(NIGHT_LIGHT, 2, in_six_ticks, 3); /* another rule than this runtime's */
    CHECK(refused_at(&n3_cores, N3_ERR_UNSUPPORTED, section_at + 4u));
    *confirm_step() = 64;
    with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
    CHECK(n3_device_needs(bundle, bundle_len, &n3_cores, &bytes, &refusal) == N3_ERR_BUNDLE && refusal.at == N3_AT_WIRING);
    *confirm_step() = 0;
    with_outcome(0, 1, (const uint32_t[]){6, 1, 1, 1}, 4); /* on a reader of examples, which learns otherwise */
    CHECK(n3_device_needs(bundle, bundle_len, &n3_cores, &bytes, &refusal) == N3_ERR_BUNDLE && refusal.at == N3_AT_WIRING);
    with_reward(N3_OUTCOME, 1, in_six_ticks, 1); /* an output that acts, and acts told of */
    CHECK(refused_at(&n3_cores, N3_ERR_BUNDLE, section_at + 4u));
}

static void read_and_tick_if_it_opens(const char *const *inputs, size_t len, size_t *opened)
{
    n3_device_t *it;
    n3_device_rewards_t said;
    if (n3_device_open(block, TEST_DEVICE_BYTES, bundle, len, &cores, &it, NULL) != N3_OK) {
        return;
    }
    (*opened)++;
    CHECK(n3_device_input(it, inputs[0], read_sensed, (void *)(uintptr_t)0) == N3_OK &&
          n3_device_input(it, inputs[1], read_sensed, (void *)(uintptr_t)1) == N3_OK);
    CHECK(n3_device_rewards(it, &said) == N3_OK && (said.n_rewards == 1) == (n3_rd16(bundle + section_at - 8u) == N3_TAG_REWARDS));
    CHECK(n3_device_reward(it, 0, -1) == (said.n_rewards == 1 ? N3_OK : N3_ERR_ARGUMENT)); /* another tag is skipped */
    CHECK(n3_device_tick(it, &tick_report, sizeof tick_report) == N3_OK);
}

/* Every bit of the section wrong in turn, and the bundle cut at each of its bytes, for a project's critic, n³'s own and an outcome:
 * the device refuses it or runs, and touches nothing beyond (the sanitised build). */
static void test_a_damaged_section_is_refused_or_runs(void)
{
    static const uint32_t own[] = {(1u << 8) | 1u, 1, 2}; /* declared, act by act */
    static const char *const lights[2][2] = {{"light-left", "light-right"}, {"light-window", "light-lamp"}};
    size_t which, at, opened = 0, cut_opened = 0;
    int bit;
    for (which = 0; which < 3; which++) {
        const char *const *inputs = lights[which == 2];
        if (which == 2) {
            with_outcome(NIGHT_LIGHT, 1, in_six_ticks, 3);
        } else {
            with_reward(which == 0 ? "ear" : N3_REWARD, which == 0 ? 3 : N3_REWARD_VERSION, which == 0 ? says_high : own,
                        which == 0 ? 4 : 3);
        }
        read_and_tick_if_it_opens(inputs, bundle_len, &opened);
        CHECK(opened > which);
        for (at = section_at - 8u; at < bundle_len; at++) {
            for (bit = 0; bit < 8; bit++) {
                bundle[at] ^= (uint8_t)(1u << bit);
                read_and_tick_if_it_opens(inputs, bundle_len, &opened);
                bundle[at] ^= (uint8_t)(1u << bit);
            }
            read_and_tick_if_it_opens(inputs, at, &cut_opened);
        }
    }
    CHECK(opened > 2 && cut_opened == 0); /* some of the names' bits change nothing that is checked */
}

static void test_an_output_that_decides_has_no_critic(void)
{
    n3_refusal_t refusal = {N3_REFUSAL_SIZES};
    size_t bytes;
    with_reward("ear", 3, says_high, 4);
    bundle[section_at + 4 + 66] = 1;
    CHECK(n3_device_needs(bundle, bundle_len, &cores, &bytes, &refusal) == N3_ERR_BUNDLE && refusal.at == N3_AT_WIRING);
}

int main(int argc, char **argv)
{
    TEST_TAKE(plain_words, WORDS);
    TEST_TAKE(words, WORDS);
    TEST_TAKE(block, TEST_DEVICE_BYTES / 8u);
    bundle = (uint8_t *)words;
    plain_len = load_bundle(argc > 1 ? argv[1] : "../spec/vectors", SET, "device.n3b", plain_words, 4u * WORDS);
    CHECK(plain_len % 4u == 0 && plain_len + 256u < 4u * WORDS);
    TEST_TAKE(deciding_words, WORDS);
    deciding_len = load_bundle(argc > 1 ? argv[1] : "../spec/vectors", DECIDING, "device.n3b", deciding_words, 4u * WORDS);
    CHECK(deciding_len % 4u == 0 && deciding_len + 256u < 4u * WORDS && *confirm_step() == 64);
    *confirm_step() = 0;
    test_it_is_told_this_ticks_readings_and_what_came_since_the_last();
    test_it_is_told_the_ticks_skipped_just_before();
    test_n3s_own_is_told_of_them_too();
    test_what_a_projects_critic_keeps_fades_once_it_has_judged();
    test_what_is_past_the_most_a_critic_is_told_is_that_most();
    test_counters_that_wrap_tell_the_same();
    test_what_it_says_is_in_the_tick_that_felt_it();
    test_a_call_for_what_the_device_does_not_have_is_refused();
    test_a_reward_no_device_can_judge_is_refused_and_says_where();
    test_an_output_that_decides_has_no_critic();
    test_before_it_felt_anything_a_reward_changes_nothing();
    test_it_comes_to_choose_what_feels_better_and_turns_when_that_does();
    test_what_is_felt_reaches_the_moment_judged_and_is_told();
    test_a_press_counts_as_its_source_weighs();
    test_what_is_seen_of_it_adds_up();
    test_what_would_have_come_reaches_the_choice_it_is_about();
    test_what_would_have_come_arrives_whole();
    test_a_snapshot_carries_what_it_is_worth_and_the_usual();
    test_calls_about_a_reward_an_output_does_not_have_are_refused();
    test_an_outcome_that_does_not_fit_its_output_is_refused();
    test_a_damaged_section_is_refused_or_runs();
    return report("test_device_reward");
}
