/* A device's rewards (bundle.md, 19; critics/reward.md, 2 and 11; arithmetic.md, 16h): what a critic is told of what was
 * sensed, done and felt, told by a critic made for it; and what the device refuses, saying where. On device_act_v1's bundle,
 * whose first output acts, with a reward added to it.
 *
 *   test_device_reward <vectors root>
 */
#include <stddef.h>

#include "check.h"
#include "n3.h"
#include "n3_core.h"
#include "n3_device.h" /* the tests look inside a device; a firmware never does */
#include "n3_internal.h"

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

static uint32_t *plain_words, *words;
static uint8_t *bundle; /* in `words` */
static size_t plain_len, bundle_len, section_at; /* the section's first byte */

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

static void read_and_tick_if_it_opens(size_t len, size_t *opened)
{
    n3_device_t *it;
    n3_device_rewards_t said;
    if (n3_device_open(block, TEST_DEVICE_BYTES, bundle, len, &cores, &it, NULL) != N3_OK) {
        return;
    }
    (*opened)++;
    CHECK(n3_device_input(it, "light-left", read_sensed, (void *)(uintptr_t)0) == N3_OK &&
          n3_device_input(it, "light-right", read_sensed, (void *)(uintptr_t)1) == N3_OK);
    CHECK(n3_device_rewards(it, &said) == N3_OK && (said.n_rewards == 1) == (n3_rd16(bundle + section_at - 8u) == N3_TAG_REWARDS));
    CHECK(n3_device_reward(it, 0, -1) == (said.n_rewards == 1 ? N3_OK : N3_ERR_ARGUMENT)); /* another tag is skipped */
    CHECK(n3_device_tick(it, &tick_report, sizeof tick_report) == N3_OK);
}

/* Every bit of the section wrong in turn, and the bundle cut at each of its bytes, for a project's critic and for n³'s own:
 * the device refuses it or runs, and touches nothing beyond (the sanitised build). */
static void test_a_damaged_section_is_refused_or_runs(void)
{
    static const uint32_t own[] = {(1u << 8) | 1u, 1, 2}; /* declared, act by act */
    size_t which, at, opened = 0, cut_opened = 0;
    int bit;
    for (which = 0; which < 2; which++) {
        with_reward(which == 0 ? "ear" : N3_REWARD, which == 0 ? 3 : N3_REWARD_VERSION, which == 0 ? says_high : own,
                    which == 0 ? 4 : 3);
        read_and_tick_if_it_opens(bundle_len, &opened);
        CHECK(opened > which);
        for (at = section_at - 8u; at < bundle_len; at++) {
            for (bit = 0; bit < 8; bit++) {
                bundle[at] ^= (uint8_t)(1u << bit);
                read_and_tick_if_it_opens(bundle_len, &opened);
                bundle[at] ^= (uint8_t)(1u << bit);
            }
            read_and_tick_if_it_opens(at, &cut_opened);
        }
    }
    CHECK(opened > 2 && cut_opened == 0); /* some of the names' bits change nothing that is checked */
}

static void test_an_output_that_decides_has_no_reward(void)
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
    test_it_is_told_this_ticks_readings_and_what_came_since_the_last();
    test_it_is_told_the_ticks_skipped_just_before();
    test_n3s_own_is_told_of_them_too();
    test_what_a_projects_critic_keeps_fades_once_it_has_judged();
    test_what_is_past_the_most_a_critic_is_told_is_that_most();
    test_counters_that_wrap_tell_the_same();
    test_what_it_says_is_in_the_tick_that_felt_it();
    test_a_call_for_what_the_device_does_not_have_is_refused();
    test_a_reward_no_device_can_judge_is_refused_and_says_where();
    test_an_output_that_decides_has_no_reward();
    test_a_damaged_section_is_refused_or_runs();
    return report("test_device_reward");
}
