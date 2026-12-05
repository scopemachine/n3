#include "n3_port.h"

#include <string.h>

void n3_pace_start(n3_pace_t *pace, uint32_t now, uint32_t period)
{
    pace->wake = now;
    pace->period = period;
    pace->ticks = pace->missed = pace->worst_us = 0;
}

uint32_t n3_pace_end(n3_pace_t *pace, uint32_t now, uint32_t took_us)
{
    const uint32_t elapsed = now - pace->wake; /* unsigned: right across a wrap of the clock */
    /* The ticks due at wake + k * period (k >= 1) that start before now: they cannot start by their deadline. */
    const uint32_t skipped = elapsed == 0 ? 0 : (elapsed - 1) / pace->period;
    pace->wake += (skipped + 1) * pace->period;
    pace->missed += skipped;
    pace->ticks++;
    pace->worst_us = took_us > pace->worst_us ? took_us : pace->worst_us;
    return skipped;
}

uint32_t n3_pace_take_worst(n3_pace_t *pace)
{
    const uint32_t worst = pace->worst_us;
    pace->worst_us = 0;
    return worst;
}

void n3_owner_init(n3_owner_t *o)
{
    o->owner = 0;
}

int n3_owner_claim(n3_owner_t *o, uintptr_t who)
{
    if (who == 0 || (o->owner != 0 && o->owner != who)) {
        return 0;
    }
    o->owner = who;
    return 1;
}

void n3_owner_release(n3_owner_t *o, uintptr_t who)
{
    if (o->owner == who) {
        o->owner = 0;
    }
}

int n3_owner_is(const n3_owner_t *o, uintptr_t who)
{
    return who != 0 && o->owner == who;
}

const uint8_t *n3_bundle_aligned(const uint8_t *bytes, size_t len, uint32_t *words, size_t room)
{
    if ((uintptr_t)bytes % sizeof(uint32_t) == 0) {
        return bytes;
    }
    if (len > room) {
        return NULL;
    }
    memcpy(words, bytes, len);
    return (const uint8_t *)words;
}
