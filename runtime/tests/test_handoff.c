/* Feedback from another thread while a device ticks (arithmetic.md, 16d). The handoff alone, under calls given as
 * fast as they come: each value taken whole with its call's count and newer than the last taken, none of the last
 * lost, the counts wrapping; and what adds up taken once, none of it lost. Then every kind of call device_act_v1 takes, each given at a random moment of a tick,
 * taken by one tick at most, never before the call nor after the first tick that starts once it returns; a press, a
 * forget and a reset by exactly one, as the report shows. Built under ThreadSanitizer too, which fails on any race.
 *
 *   test_handoff <vectors root>
 */
#define _POSIX_C_SOURCE 200809L /* threads */
#include <pthread.h>
#include <sched.h>
#include <stdint.h>

#include "check.h"
#include "n3.h"
#include "n3_handoff.h"

#define CALLS 200000u
#define SET "device_act_v1"
#define SET_TICKS 2820 /* its readings, read round */
#define INPUTS 2
#define GIVES_EACH 60
#define AHEAD 8u /* the ticks the ticking thread may run past the one the giving thread waits for */
#define MAX_TICKS (KINDS * GIVES_EACH * (AHEAD + 2u) + AHEAD + 2u) /* each give waits AHEAD + 2 ticks at most */
#define BUNDLE_WORDS 8192

/* --- the handoff alone ------------------------------------------------------------------------------------------ */

static n3_handoff_t handoff;
static uint32_t calls_done, first_taken; /* shared, through atomics alone */

/* Halfway the giving thread waits for the first take, so that the threads overlap however they are scheduled (one
 * CPU, a busy runner): what it gives after needs a take of its own. */
static void wait_halfway(uint32_t i)
{
    while (i == CALLS / 2u && __atomic_load_n(&first_taken, __ATOMIC_ACQUIRE) == 0) {
        sched_yield();
    }
}

static uint32_t count_take(uint32_t takes, uint32_t got)
{
    if (got != 0 && takes == 0) {
        __atomic_store_n(&first_taken, 1u, __ATOMIC_RELEASE);
    }
    return takes + got;
}

static void *give_values(void *unused)
{
    uint32_t i;
    (void)unused;
    for (i = 1; i <= CALLS; i++) {
        wait_halfway(i);
        n3_handoff_give_value(&handoff, (int32_t)i);
    }
    __atomic_store_n(&calls_done, 1u, __ATOMIC_RELEASE);
    return NULL;
}

static void *give_calls_fast(void *unused)
{
    uint32_t i;
    (void)unused;
    for (i = 0; i < CALLS; i++) {
        wait_halfway(i);
        n3_handoff_give_call(&handoff);
    }
    __atomic_store_n(&calls_done, 1u, __ATOMIC_RELEASE);
    return NULL;
}

/* Value i is the i-th call's, whose count is 2i: a value taken with another count was torn from its call. */
static uint32_t take_in_order(int32_t *last)
{
    int32_t value;
    if (!n3_handoff_take_value(&handoff, &value)) {
        return 0;
    }
    if (value <= *last || handoff.taken != 2u * (uint32_t)value) {
        *last = INT32_MAX;
        return 1;
    }
    *last = value;
    return 1;
}

static void test_values_are_taken_whole_in_order_and_the_last_kept(void)
{
    pthread_t other;
    int32_t last = 0;
    uint32_t takes = 0;
    memset(&handoff, 0, sizeof handoff);
    __atomic_store_n(&calls_done, 0u, __ATOMIC_RELAXED);
    __atomic_store_n(&first_taken, 0u, __ATOMIC_RELAXED);
    CHECK(pthread_create(&other, NULL, give_values, NULL) == 0);
    while (__atomic_load_n(&calls_done, __ATOMIC_ACQUIRE) == 0 && last != INT32_MAX) {
        takes = count_take(takes, take_in_order(&last));
    }
    CHECK(pthread_join(other, NULL) == 0);
    takes += take_in_order(&last);
    CHECK(last == (int32_t)CALLS && takes > 1);
}

static void test_calls_are_counted_once_a_take_and_the_last_kept(void)
{
    pthread_t other;
    uint32_t takes = 0;
    memset(&handoff, 0, sizeof handoff);
    __atomic_store_n(&calls_done, 0u, __ATOMIC_RELAXED);
    __atomic_store_n(&first_taken, 0u, __ATOMIC_RELAXED);
    CHECK(pthread_create(&other, NULL, give_calls_fast, NULL) == 0);
    while (__atomic_load_n(&calls_done, __ATOMIC_ACQUIRE) == 0) {
        takes = count_take(takes, (uint32_t)n3_handoff_take_call(&handoff));
    }
    CHECK(pthread_join(other, NULL) == 0);
    takes += (uint32_t)n3_handoff_take_call(&handoff);
    CHECK(handoff.taken == CALLS && takes > 1 && takes <= CALLS && !n3_handoff_take_call(&handoff));
}

static void test_counts_wrap_and_a_call_caught_half_given_waits(void)
{
    int32_t value = 0;
    memset(&handoff, 0, sizeof handoff);
    handoff.given = handoff.taken = UINT32_MAX - 1u;
    n3_handoff_give_value(&handoff, -7);
    CHECK(handoff.given == 0 && n3_handoff_take_value(&handoff, &value) && value == -7);
    CHECK(!n3_handoff_take_value(&handoff, &value));
    handoff.given = 1u; /* a caller between its two stores */
    CHECK(!n3_handoff_take_value(&handoff, &value) && handoff.taken == 0);
    n3_handoff_give_value(&handoff, 5); /* and one that broke off there: the next call evens the count */
    CHECK(handoff.given == 2u && n3_handoff_take_value(&handoff, &value) && value == 5);
    handoff.given = handoff.taken = UINT32_MAX;
    n3_handoff_give_call(&handoff);
    CHECK(handoff.given == 0 && n3_handoff_take_call(&handoff) && !n3_handoff_take_call(&handoff));
}

static n3_tally_t tally;

/* As a device's `did` gives them: no more than CAP between two takes, which the giving thread sees by reading `taken`. */
#define CAP 255u
static void *add_fast(void *unused)
{
    uint32_t i;
    (void)unused;
    for (i = 1; i <= CALLS; i++) {
        wait_halfway(i);
        while (n3_tally_since(&tally) >= CAP) {
            sched_yield();
        }
        n3_tally_add(&tally, 1u);
    }
    __atomic_store_n(&calls_done, 1u, __ATOMIC_RELEASE);
    return NULL;
}

static void test_what_is_added_is_taken_once_and_none_of_it_lost(void)
{
    pthread_t other;
    uint32_t sum = 0, most = 0;
    tally.given = tally.taken = UINT32_MAX - CALLS / 2u; /* it wraps on the way */
    __atomic_store_n(&calls_done, 0u, __ATOMIC_RELAXED);
    __atomic_store_n(&first_taken, 0u, __ATOMIC_RELAXED);
    CHECK(pthread_create(&other, NULL, add_fast, NULL) == 0);
    while (__atomic_load_n(&calls_done, __ATOMIC_ACQUIRE) == 0) {
        const uint32_t got = n3_tally_take(&tally);
        most = got > most ? got : most;
        sum += got;
        (void)count_take(0, got != 0);
    }
    CHECK(pthread_join(other, NULL) == 0);
    CHECK(sum + n3_tally_take(&tally) == CALLS && most > 0 && most <= CAP && n3_tally_take(&tally) == 0);
}

/* --- a device's calls from another thread ----------------------------------------------------------------------- */

enum { PRESS, FORGET, RESET, TARGET, SIDE, TAUGHT, REFERENCE, KINDS };

typedef struct {
    uint32_t first, last; /* the ticks that may take it */
    int status;
    uint8_t kind;
} give_t;

static uint32_t *bundle_words;
static int32_t *readings;
static uint8_t *took; /* per tick, a bit per kind of call it took */
static give_t gives[KINDS * GIVES_EACH];
static n3_device_t *device;
static int button, hand, line, steer;
static size_t now_tick;
static uint32_t ticks_done, giving_done, wanted; /* shared, through atomics alone */

static int32_t read_light(void *context)
{
    return readings[(now_tick % SET_TICKS) * INPUTS + (size_t)(uintptr_t)context];
}

/* A read that writes: with the ticking thread's count, also one, it orders each call between the ticks around it. */
static uint32_t ticks_now(void)
{
    return __atomic_fetch_add(&ticks_done, 0u, __ATOMIC_SEQ_CST);
}

static int give(uint8_t kind, uint32_t i)
{
    switch (kind) {
    case PRESS:
        return n3_device_press(device, button);
    case FORGET:
        return n3_device_forget(device, button);
    case RESET:
        return n3_device_reset(device, button, 1u + i % 5u);
    case TARGET:
        return n3_device_target(device, hand, (int32_t)(i * 37u % 2001u) - 1000);
    case SIDE:
        return n3_device_side(device, line, (i & 1u) != 0 ? 1 : -1);
    case TAUGHT:
        return n3_device_taught(device, "steer");
    default:
        return n3_device_reference(device, "steer");
    }
}

/* The other thread: each call after a random wait, the next once two ticks have finished since it returned. */
static void *give_calls(void *unused)
{
    uint32_t i, seed = 1u;
    (void)unused;
    for (i = 0; i < KINDS * GIVES_EACH; i++) {
        give_t *g = &gives[i];
        volatile uint32_t wait;
        g->kind = (uint8_t)(i % KINDS);
        g->first = ticks_now() + 1u;
        g->status = give(g->kind, i / KINDS);
        g->last = ticks_now() + 2u;
        __atomic_store_n(&wanted, g->last, __ATOMIC_RELEASE);
        while (ticks_now() < g->last) {
            sched_yield();
        }
        seed = seed * 1103515245u + 12345u;
        for (wait = seed >> 20; wait > 0; wait--) {
        }
    }
    __atomic_store_n(&giving_done, 1u, __ATOMIC_RELEASE);
    return NULL;
}

static uint8_t bit(int set, int kind)
{
    return (uint8_t)(set != 0 ? 1u << kind : 0u);
}

static uint8_t taken_at(const n3_device_report_t *tick, const n3_device_acting_report_t *acting)
{
    const uint8_t press = tick->feedback[button], output = acting->outputs[steer];
    return (uint8_t)(bit(press & N3_TOOK_PRESS, PRESS) | bit(press & N3_TOOK_FORGET, FORGET) |
                     bit(press & N3_TOOK_RESET, RESET) | bit(acting->feedback[hand] & N3_TOOK_TARGET, TARGET) |
                     bit(acting->feedback[line] & N3_TOOK_SIDE, SIDE) | bit(output & N3_OUTPUT_TAUGHT, TAUGHT) |
                     bit(output & N3_OUTPUT_REFERENCED, REFERENCE));
}

static void open_act_device(const char *root)
{
    const size_t len = load_bundle(root, SET, "device.n3b", bundle_words, BUNDLE_WORDS * sizeof *bundle_words);
    size_t bytes = 0, k;
    uint64_t *block;
    CHECK(n3_device_needs((const uint8_t *)bundle_words, len, &n3_cores, &bytes, NULL) == N3_OK);
    TEST_TAKE(block, (bytes + 7u) / 8u);
    CHECK(n3_device_open(block, bytes, (const uint8_t *)bundle_words, len, &n3_cores, &device, NULL) == N3_OK);
    for (k = 0; k < INPUTS; k++) {
        CHECK(n3_device_input(device, k == 0 ? "light-left" : "light-right", read_light, (void *)k) == N3_OK);
    }
    button = n3_device_feedback(device, "button-1");
    hand = n3_device_feedback(device, "hand");
    line = n3_device_feedback(device, "line");
    steer = n3_device_output_index(device, "steer");
    CHECK(button >= 0 && hand >= 0 && line >= 0 && steer >= 0);
}

/* Each call taken by one tick of its bounds at most, none taken outside them: a press, a forget and a reset always; a
 * target, a side, a taught and a reference when the reader that acts takes them up, each kind here at least once. */
static void check_each_call_taken_once(uint32_t ticks)
{
    uint32_t i, t, inside[KINDS] = {0}, all[KINDS] = {0};
    int k;
    for (i = 0; i < KINDS * GIVES_EACH; i++) {
        const give_t *g = &gives[i];
        uint32_t takes = 0;
        CHECK(g->status == N3_OK && g->last <= ticks);
        for (t = g->first; t <= g->last && t <= ticks; t++) {
            takes += (took[t] >> g->kind) & 1u;
        }
        CHECK(g->kind <= RESET ? takes == 1 : takes <= 1);
        inside[g->kind] += takes;
    }
    for (t = 1; t <= ticks; t++) {
        for (k = 0; k < KINDS; k++) {
            all[k] += (took[t] >> k) & 1u;
        }
    }
    for (k = 0; k < KINDS; k++) {
        CHECK(all[k] == inside[k] && all[k] > 0);
    }
}

static void test_calls_from_another_thread_are_taken_once(const char *root)
{
    n3_device_report_t tick;
    n3_device_acting_report_t acting;
    pthread_t other;
    uint32_t t = 0;
    open_act_device(root);
    __atomic_store_n(&ticks_done, 0u, __ATOMIC_RELAXED);
    __atomic_store_n(&giving_done, 0u, __ATOMIC_RELAXED);
    __atomic_store_n(&wanted, 0u, __ATOMIC_RELAXED);
    CHECK(pthread_create(&other, NULL, give_calls, NULL) == 0);
    while (__atomic_load_n(&giving_done, __ATOMIC_ACQUIRE) == 0) {
        if (t >= __atomic_load_n(&wanted, __ATOMIC_ACQUIRE) + AHEAD) {
            sched_yield(); /* far enough past the tick the giving thread waits for: its turn, however scheduled */
            continue;
        }
        now_tick = t;
        CHECK(n3_device_tick(device, &tick, sizeof tick) == N3_OK);
        CHECK(n3_device_acting(device, &acting) == N3_OK);
        if (++t < MAX_TICKS) {
            took[t] = taken_at(&tick, &acting);
        }
        (void)__atomic_fetch_add(&ticks_done, 1u, __ATOMIC_SEQ_CST);
    }
    CHECK(pthread_join(other, NULL) == 0 && t < MAX_TICKS);
    check_each_call_taken_once(t < MAX_TICKS ? t : MAX_TICKS - 1u);
}

int main(int argc, char **argv)
{
    const char *root = argc > 1 ? argv[1] : "../spec/vectors";
    TEST_TAKE(bundle_words, BUNDLE_WORDS);
    TEST_TAKE(readings, SET_TICKS * INPUTS);
    TEST_TAKE(took, MAX_TICKS);
    load_file(root, SET, "readings.bin", readings, SET_TICKS * INPUTS * sizeof *readings);
    test_values_are_taken_whole_in_order_and_the_last_kept();
    test_calls_are_counted_once_a_take_and_the_last_kept();
    test_counts_wrap_and_a_call_caught_half_given_waits();
    test_what_is_added_is_taken_once_and_none_of_it_lost();
    test_calls_from_another_thread_are_taken_once(root);
    return report("test_handoff");
}
