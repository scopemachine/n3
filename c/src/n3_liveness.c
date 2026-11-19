/* Liveness: phi accrual on each sender's learnt rhythm, grouped by link (spec/arithmetic.md, section 15). */
#include "n3_internal.h"

#define FACTOR_Q8 1957u /* 3.32 * ln 10 * 256 */
#define WINDOW 100
#define MIN_HISTORY 10
#define QUIET_PERIODS 3u
#define HORIZON_MS 120000u
#define GAP_CAP (((uint32_t)1 << 27) - 1)

void n3_liveness_init(n3_liveness_t *senders, size_t count, const uint8_t *links)
{
    size_t i;
    for (i = 0; i < count; i++) {
        senders[i].last = senders[i].mean = 0;
        senders[i].period_ms = 0;
        senders[i].gaps = senders[i].heard = 0;
        senders[i].link = links[i];
    }
}

void n3_liveness_expect(n3_liveness_t *senders, size_t count, uint16_t period_ms)
{
    size_t i;
    if (senders == NULL) {
        return;
    }
    for (i = 0; i < count; i++) {
        if (senders[i].period_ms == 0) { /* a card already heard keeps its period */
            senders[i].period_ms = period_ms;
        }
    }
}

void n3_liveness_heard(n3_liveness_t *sender, uint32_t now, uint8_t period_tenths)
{
    if (sender->heard) {
        const uint32_t elapsed = now - sender->last; /* wraps as the clock does */
        const int64_t delta = 16 * (int64_t)(elapsed < GAP_CAP ? elapsed : GAP_CAP) - sender->mean;
        if (sender->gaps < WINDOW) {
            sender->gaps++;
        }
        sender->mean = (uint32_t)(sender->mean + delta / sender->gaps);
    }
    sender->heard = 1;
    sender->last = now;
    if (period_tenths != 0) {
        sender->period_ms = (uint16_t)(100u * period_tenths);
    }
}

int n3_liveness_suspected(const n3_liveness_t *sender, uint32_t now)
{
    const uint32_t base = sender->gaps >= MIN_HISTORY ? sender->mean : 16u * sender->period_ms;
    const uint32_t elapsed = now - sender->last;
    const int within_quiet_limit = sender->period_ms != 0 && elapsed <= QUIET_PERIODS * (uint32_t)sender->period_ms;
    return sender->heard && base > 0 && (uint64_t)elapsed * 4096u > (uint64_t)FACTOR_Q8 * base && !within_quiet_limit;
}

/* Silent beyond 3 heartbeat periods; while no period is known, suspected on its own rhythm. */
static int quiet(const n3_liveness_t *sender, uint32_t now)
{
    if (sender->period_ms != 0) {
        return now - sender->last > QUIET_PERIODS * sender->period_ms;
    }
    return n3_liveness_suspected(sender, now);
}

int n3_liveness_link_alarm(const n3_liveness_t *senders, size_t count, size_t index, uint32_t now)
{
    uint32_t recent = 0, quiet_count = 0;
    size_t i;

    if (!n3_liveness_suspected(&senders[index], now)) {
        return 0;
    }
    for (i = 0; i < count; i++) {
        const n3_liveness_t *other = &senders[i];
        const uint32_t elapsed = now - other->last;
        if (i == index || other->link != senders[index].link || !other->heard || elapsed > HORIZON_MS) {
            continue;
        }
        recent++;
        quiet_count += (uint32_t)quiet(other, now);
    }
    return recent > 0 && 2u * quiet_count >= recent;
}
