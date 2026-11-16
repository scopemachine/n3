/* The Rhythm Machine (spec/arithmetic.md, sections 11 and 16; python/n3/rhythm.py). */
#include "n3_internal.h"

void n3_rhythm_start(n3_rhythm_t *rhythm, uint8_t heartbeat_ticks)
{
    rhythm->ticks = 0;
    rhythm->sequence = rhythm->messages_sent = 0;
    rhythm->silent = 0;
    rhythm->heartbeat_ticks = heartbeat_ticks;
}

uint16_t n3_rhythm_tick(n3_rhythm_t *rhythm)
{
    const uint16_t trace = (uint16_t)(rhythm->ticks & 0xFFFF);
    rhythm->ticks++;
    return trace;
}

uint16_t n3_rhythm_transmitted(n3_rhythm_t *rhythm, int ports_message)
{
    const uint16_t sequence = rhythm->sequence++;
    rhythm->silent = 0; /* any transmission is proof of life */
    if (ports_message) {
        rhythm->messages_sent++;
    }
    return sequence;
}

int n3_rhythm_stayed_silent(n3_rhythm_t *rhythm)
{
    if (++rhythm->silent < rhythm->heartbeat_ticks) {
        return 0;
    }
    return 1;
}
