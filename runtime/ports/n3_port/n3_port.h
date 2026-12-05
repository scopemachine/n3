/* n³'s port layer, the part every OS shares (arithmetic.md 16d): the pacemaker's deadlines
 * and missed ticks, the ownership check, and an embedded bundle placed where n³ reads it. Plain C99 like the runtime, with no OS call: an OS's port (n3_freertos)
 * supplies the clock and the waiting. */
#ifndef N3_PORT_H
#define N3_PORT_H

#include <stddef.h>
#include <stdint.h>

/* The pacemaker's deadlines, in the OS's clock units (its ticks; they may wrap). While a tick runs, `wake` is when it
 * started; n3_pace_end moves it to when the next one starts, which the OS's port waits for. */
typedef struct {
    uint32_t wake, period;
    uint32_t ticks;    /* ticks ended */
    uint32_t missed;   /* ticks skipped because one before them overran */
    uint32_t worst_us; /* the longest tick since it was last taken */
} n3_pace_t;

/* Starts the pacemaker at `now` (its first tick starts then), one tick every `period` clock units (> 0). */
void n3_pace_start(n3_pace_t *pace, uint32_t now, uint32_t period);

/* A tick ended at `now`, having taken `took_us`. Returns the ticks to skip: every one that cannot start by its
 * deadline (arithmetic.md 16d: skipped, not queued), and moves `wake` to the start of the next tick after them. The
 * caller tells its Rhythm Machine (n3_rhythm_missed) and then waits until `wake`. */
uint32_t n3_pace_end(n3_pace_t *pace, uint32_t now, uint32_t took_us);

/* The longest tick since the last call, and starts the next measurement. */
uint32_t n3_pace_take_worst(n3_pace_t *pace);

/* The ownership check for debug builds (arithmetic.md 16d: a state has one owner at a time). Ids are the OS's task
 * ids, 0 for nobody. The owner claims a state before other tasks can reach it, and releases it to hand it over; the
 * check is then a comparison at each call, with nothing to race on. */
typedef struct {
    uintptr_t owner;
} n3_owner_t;

void n3_owner_init(n3_owner_t *o);
/* Takes the state for `who`: 1, or 0 when another task owns it (or `who` is 0). */
int n3_owner_claim(n3_owner_t *o, uintptr_t who);
/* Hands the state back, when `who` owns it. */
void n3_owner_release(n3_owner_t *o, uintptr_t who);
/* Whether `who` owns the state: what each call into it checks. */
int n3_owner_is(const n3_owner_t *o, uintptr_t who);

/* A bundle embedded in a firmware image (ESP-IDF's EMBED_FILES, a linker blob), which promises no alignment, placed
 * where n³ reads it in place (n3.h: at a 4-byte aligned address): the bytes themselves when they are aligned, else
 * their copy in `words` (`room` bytes); NULL when they need a copy that does not fit. */
const uint8_t *n3_bundle_aligned(const uint8_t *bytes, size_t len, uint32_t *words, size_t room);

#endif
