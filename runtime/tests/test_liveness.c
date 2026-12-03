/* Liveness against spec/vectors/liveness_v1, and the suspicion threshold by hand.
 *
 *   test_liveness <vectors root>
 */
#include "check.h"
#include "n3.h"

#define SET "liveness_v1"
#define EVENTS 384
#define SENDERS 4
#define NO_SENDER 255

static uint8_t events[EVENTS][8], expected[EVENTS][2];
static const uint8_t links[SENDERS] = {0, 0, 0, 1};

static void test_liveness_reproduces_the_golden_trace(void)
{
    n3_liveness_t senders[SENDERS];
    int e, i;

    n3_liveness_init(senders, SENDERS, links);
    for (e = 0; e < EVENTS; e++) {
        const uint32_t now = (uint32_t)events[e][0] | ((uint32_t)events[e][1] << 8) | ((uint32_t)events[e][2] << 16) |
                             ((uint32_t)events[e][3] << 24);
        uint8_t suspected = 0, link = 0;
        if (events[e][4] != NO_SENDER) {
            n3_liveness_heard(&senders[events[e][4]], now, events[e][5]);
        }
        for (i = 0; i < SENDERS; i++) {
            suspected |= (uint8_t)(n3_liveness_suspected(&senders[i], now) << i);
            link |= (uint8_t)(n3_liveness_link_alarm(senders, SENDERS, (size_t)i, now) << i);
        }
        CHECK(suspected == expected[e][0] && link == expected[e][1]);
    }
}

static void test_the_threshold_by_hand(void)
{
    n3_liveness_t sender;
    const uint8_t link = 0;
    uint32_t now = 0xFFFFF000u; /* the clock wraps during the beats */
    int i;

    n3_liveness_init(&sender, 1, &link);
    CHECK(!n3_liveness_suspected(&sender, 123456));        /* never heard */
    n3_liveness_heard(&sender, now, 0);
    CHECK(!n3_liveness_suspected(&sender, now + 1000000)); /* no rhythm known yet */
    for (i = 0; i < 10; i++) {
        now += 2000;
        n3_liveness_heard(&sender, now, 0);
    }
    CHECK(sender.mean == 32000 && sender.gaps == 10);
    CHECK(!n3_liveness_suspected(&sender, now + 15289) && n3_liveness_suspected(&sender, now + 15290));
    n3_liveness_init(&sender, 1, &link);
    n3_liveness_heard(&sender, 0, 20); /* one heartbeat: its card's period stands in */
    CHECK(!n3_liveness_suspected(&sender, 15289) && n3_liveness_suspected(&sender, 15290));
    n3_liveness_heard(&sender, 100, 0);
    n3_liveness_heard(&sender, 300, 0);
    n3_liveness_heard(&sender, 350, 0); /* gaps 100, 200, 50: 1600, 2400, then 2400 - 533 */
    CHECK(sender.mean == 1867);
}

static uint32_t beat(n3_liveness_t *sender, int beats, uint32_t start, uint32_t period, uint8_t card)
{
    int k;
    for (k = 0; k < beats; k++) {
        n3_liveness_heard(sender, start + (uint32_t)k * period, card);
    }
    return start + (uint32_t)(beats - 1) * period;
}

/* A neighbour that sends on change and has sent no heartbeat yet votes "quiet" only once it is suspected itself. */
static void test_the_quiet_vote_by_hand(void)
{
    n3_liveness_t senders[3];
    const uint8_t same_link[3] = {0, 0, 0};
    const uint32_t now = 40000;
    uint32_t last;

    n3_liveness_init(senders, 3, same_link);
    beat(&senders[0], 12, 0, 2000, 20); /* dies after 22 s */
    beat(&senders[1], 21, 0, 2000, 20); /* keeps beating */
    last = beat(&senders[2], 11, now - 1900 - 6000, 600, 0); /* ports only: mean gap 600 ms, no card */
    CHECK(last == now - 1900 && n3_liveness_suspected(&senders[0], now));
    CHECK(!n3_liveness_link_alarm(senders, 3, 0, now)); /* 1.9 s > 3 x 600 ms, yet within its rhythm */
    CHECK(!n3_liveness_suspected(&senders[2], last + 4586) && !n3_liveness_link_alarm(senders, 3, 0, last + 4586));
    CHECK(n3_liveness_suspected(&senders[2], last + 4587) && n3_liveness_link_alarm(senders, 3, 0, last + 4587));
}

/* A sender that sends on change may stay quiet for a heartbeat period, and one heartbeat may be lost: a silence within 3
 * periods is never evidence, however busy its rhythm was. */
static void test_a_silence_within_the_quiet_limit_is_never_evidence(void)
{
    n3_liveness_t sender;
    const uint8_t link = 0;
    uint32_t last;

    n3_liveness_init(&sender, 1, &link);
    n3_liveness_heard(&sender, 0, 20);         /* a heartbeat: period 2 s */
    last = beat(&sender, 20, 100, 100, 0);     /* then ports messages every 100 ms */
    CHECK(!n3_liveness_suspected(&sender, last + 5000));
    CHECK(!n3_liveness_suspected(&sender, last + 6000) && n3_liveness_suspected(&sender, last + 6001));
}

/* Until its first card, a sender is expected at the period the listener expects (its own, by default). */
static void test_until_its_first_card_a_sender_is_expected_at_the_listeners_period(void)
{
    n3_liveness_t sender;
    const uint8_t link = 0;
    uint32_t last;

    n3_liveness_init(&sender, 1, &link);
    n3_liveness_expect(&sender, 1, 2000);
    last = beat(&sender, 20, 0, 100, 0); /* ports messages only, every 100 ms */
    CHECK(!n3_liveness_suspected(&sender, last + 6000) && n3_liveness_suspected(&sender, last + 6001));
    n3_liveness_heard(&sender, last + 100, 40); /* its card: 4 s replaces the expected period */
    CHECK(!n3_liveness_suspected(&sender, last + 100 + 12000) && n3_liveness_suspected(&sender, last + 100 + 12001));
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s <vectors root>\n", argv[0]);
        return 2;
    }
    load_file(argv[1], SET, "events.bin", events, sizeof events);
    load_file(argv[1], SET, "state.bin", expected, sizeof expected);
    test_liveness_reproduces_the_golden_trace();
    test_the_threshold_by_hand();
    test_the_quiet_vote_by_hand();
    test_a_silence_within_the_quiet_limit_is_never_evidence();
    test_until_its_first_card_a_sender_is_expected_at_the_listeners_period();
    return report("test_liveness");
}
