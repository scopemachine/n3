/* n³'s port for FreeRTOS (arithmetic.md 16d): a pacemaker for each task that ticks, a clock
 * for liveness, and the ownership check in debug builds. The runtime never calls the OS; the application's tick task
 * calls this around its n3 calls. */
#ifndef N3_FREERTOS_H
#define N3_FREERTOS_H

#include <stdint.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "n3.h"
#include "n3_port.h"

/* One per task that ticks, owned by it. */
typedef struct {
    n3_pace_t pace;      /* deadlines in FreeRTOS ticks */
    uint64_t started_us; /* when the tick under way started */
    uint32_t took_us;    /* how long the last tick took */
} n3_pacemaker_t;

/* In the task that ticks, before its first tick: one tick every `tick_ms` (a whole number of FreeRTOS ticks), the
 * first now; the task goes under the watchdog. Returns 0, or -1 (the tick is not a whole number of FreeRTOS ticks,
 * or the watchdog refused the task). */
int n3_pacemaker_start(n3_pacemaker_t *pm, uint32_t tick_ms);

/* At the start of each tick. */
void n3_pacemaker_begin(n3_pacemaker_t *pm);

/* At the end of each tick: measures it, feeds the watchdog and waits for the next tick that can start by its deadline.
 * Returns the ticks skipped, for the device's Rhythm Machine (n3_rhythm_missed). */
uint32_t n3_pacemaker_end(n3_pacemaker_t *pm);

/* What a firmware sees after each tick of n3_device_run: the tick's report and status (a log, a radio). */
typedef void (*n3_after_tick_t)(void *context, const n3_device_report_t *report, int status);

/* A device's loop on the calling task, forever (arithmetic.md, 16h): one n3_device_tick every tick of its bundle, the
 * ticks the pacemaker skips told to the device, `after` (unless NULL) called after each tick. Returns -1 only when it
 * cannot start: no device, a tick that is not a whole number of milliseconds, or the pacemaker refused. */
int n3_device_run(n3_device_t *device, n3_after_tick_t after, void *context);

/* Milliseconds since boot, for liveness (wraps after 49 days, as liveness expects of a 32-bit clock). */
uint32_t n3_clock_ms(void);

/* The calling task's id for the ownership check (n3_owner_claim, n3_owner_is). */
uintptr_t n3_task_id(void);

/* In debug builds (NDEBUG not defined), stops the device when the calling task does not own the state; else nothing. */
#ifndef NDEBUG
#include <assert.h>
#define N3_OWNED(owner) assert(n3_owner_is((owner), n3_task_id()))
#else
#define N3_OWNED(owner) ((void)(owner))
#endif

#endif
