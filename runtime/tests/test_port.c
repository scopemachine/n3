/* The port layer's logic, without an OS (arithmetic.md 16d): the pacemaker's deadlines and
 * missed ticks on a fake clock, the ownership check, and an embedded bundle placed where n³ reads it.
 *
 *   test_port <vectors root>     (the root is not used: every test here makes its own data)
 */
#include <string.h>

#include "check.h"
#include "n3_port.h"

#define PERIOD 10u

/* The start of the next tick after `pace` ended a tick: where the OS's port wakes the task. */
static uint32_t next_start(const n3_pace_t *pace)
{
    return pace->wake;
}

static void test_a_tick_on_time_skips_nothing(void)
{
    n3_pace_t pace;
    n3_pace_start(&pace, 0, PERIOD);
    CHECK(n3_pace_end(&pace, 4, 4000) == 0);
    CHECK(next_start(&pace) == 10 && pace.ticks == 1 && pace.missed == 0 && pace.worst_us == 4000);
}

static void test_a_tick_ending_at_the_next_deadline_lets_the_next_one_start(void)
{
    n3_pace_t pace;
    n3_pace_start(&pace, 0, PERIOD);
    CHECK(n3_pace_end(&pace, 10, 10000) == 0); /* it can still start by its deadline */
    CHECK(next_start(&pace) == 10);
}

static void test_an_overrun_skips_every_tick_that_cannot_start_by_its_deadline(void)
{
    n3_pace_t pace;
    n3_pace_start(&pace, 0, PERIOD);
    CHECK(n3_pace_end(&pace, 13, 13000) == 1); /* the tick due at 10 is skipped, not queued */
    CHECK(next_start(&pace) == 20 && pace.missed == 1);
    CHECK(n3_pace_end(&pace, 55, 35000) == 3); /* 30, 40, 50 */
    CHECK(next_start(&pace) == 60 && pace.missed == 4 && pace.ticks == 2 && pace.worst_us == 35000);
}

static void test_the_clock_may_wrap(void)
{
    n3_pace_t pace;
    n3_pace_start(&pace, 0xFFFFFFF0u, PERIOD);
    CHECK(n3_pace_end(&pace, 0x00000005u, 21000) == 2); /* 21 units later: the ticks due at -6 and +4 */
    CHECK(next_start(&pace) == 0x0000000Eu);
}

static void test_the_worst_tick_is_kept_until_read_and_reset(void)
{
    n3_pace_t pace;
    n3_pace_start(&pace, 0, PERIOD);
    (void)n3_pace_end(&pace, 3, 3000);
    (void)n3_pace_end(&pace, 17, 7000);
    (void)n3_pace_end(&pace, 22, 2000);
    CHECK(n3_pace_take_worst(&pace) == 7000 && pace.worst_us == 0 && pace.ticks == 3);
}

static void test_a_state_has_one_owner_at_a_time(void)
{
    n3_owner_t owner;
    n3_owner_init(&owner);
    CHECK(n3_owner_is(&owner, 7) == 0);  /* nobody owns it yet: a call now is a mistake too */
    CHECK(n3_owner_claim(&owner, 7) == 1);
    CHECK(n3_owner_is(&owner, 7) == 1 && n3_owner_is(&owner, 8) == 0);
    CHECK(n3_owner_claim(&owner, 8) == 0); /* another task cannot take it while it is owned */
    n3_owner_release(&owner, 7);
    CHECK(n3_owner_claim(&owner, 8) == 1 && n3_owner_is(&owner, 8) == 1); /* ownership moved between calls */
    n3_owner_release(&owner, 7);           /* only the owner releases */
    CHECK(n3_owner_is(&owner, 8) == 1);
    CHECK(n3_owner_claim(&owner, 0) == 0); /* 0 is nobody */
}

/* A firmware image's bundle, at an aligned address and one byte past it. */
static uint32_t image[5];
static const uint8_t BUNDLE[8] = {1, 2, 3, 4, 5, 6, 7, 8};

static void test_an_aligned_bundle_is_read_where_it_is(void)
{
    uint32_t words[2] = {0, 0};
    memcpy(image, BUNDLE, sizeof BUNDLE);
    CHECK(n3_bundle_aligned((const uint8_t *)image, sizeof BUNDLE, words, sizeof words) == (const uint8_t *)image);
    CHECK(words[0] == 0 && words[1] == 0); /* nothing copied */
}

static void test_a_misaligned_bundle_is_copied_to_aligned_room(void)
{
    uint32_t words[2] = {0, 0};
    const uint8_t *bytes = (const uint8_t *)image + 1;
    memcpy((uint8_t *)image + 1, BUNDLE, sizeof BUNDLE);
    CHECK(n3_bundle_aligned(bytes, sizeof BUNDLE, words, sizeof words) == (const uint8_t *)words);
    CHECK(memcmp(words, BUNDLE, sizeof BUNDLE) == 0);
}

static void test_a_misaligned_bundle_larger_than_its_room_is_refused(void)
{
    uint32_t words[1] = {0};
    CHECK(n3_bundle_aligned((const uint8_t *)image + 1, sizeof BUNDLE, words, sizeof words) == NULL);
    CHECK(words[0] == 0);
}

int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    test_a_tick_on_time_skips_nothing();
    test_a_tick_ending_at_the_next_deadline_lets_the_next_one_start();
    test_an_overrun_skips_every_tick_that_cannot_start_by_its_deadline();
    test_the_clock_may_wrap();
    test_the_worst_tick_is_kept_until_read_and_reset();
    test_a_state_has_one_owner_at_a_time();
    test_an_aligned_bundle_is_read_where_it_is();
    test_a_misaligned_bundle_is_copied_to_aligned_room();
    test_a_misaligned_bundle_larger_than_its_room_is_refused();
    return report("test_port");
}
