#include "n3_freertos.h"

#include "n3_freertos_hooks.h"

_Static_assert(sizeof(TickType_t) == sizeof(uint32_t), "n3_pace_t counts FreeRTOS ticks in 32 bits");

int n3_pacemaker_start(n3_pacemaker_t *pm, uint32_t tick_ms)
{
    if (tick_ms == 0 || ((uint64_t)tick_ms * configTICK_RATE_HZ) % 1000 != 0) {
        return -1;
    }
    n3_pace_start(&pm->pace, (uint32_t)xTaskGetTickCount(), (uint32_t)pdMS_TO_TICKS(tick_ms));
    pm->started_us = n3_hook_clock_us();
    pm->took_us = 0;
    return n3_hook_watchdog_add();
}

void n3_pacemaker_begin(n3_pacemaker_t *pm)
{
    pm->started_us = n3_hook_clock_us();
}

uint32_t n3_pacemaker_end(n3_pacemaker_t *pm)
{
    const uint64_t took = n3_hook_clock_us() - pm->started_us;
    uint32_t skipped;
    TickType_t from;
    pm->took_us = took > UINT32_MAX ? UINT32_MAX : (uint32_t)took;
    n3_hook_watchdog_feed();
    skipped = n3_pace_end(&pm->pace, (uint32_t)xTaskGetTickCount(), pm->took_us);
    /* Wait until pace.wake; xTaskDelayUntil wakes at from + period, returns at once if that has passed, and is right
     * across a wrap of the tick count. */
    from = (TickType_t)(pm->pace.wake - pm->pace.period);
    (void)xTaskDelayUntil(&from, (TickType_t)pm->pace.period);
    return skipped;
}

uint32_t n3_clock_ms(void)
{
    return (uint32_t)(n3_hook_clock_us() / 1000);
}

uintptr_t n3_task_id(void)
{
    return (uintptr_t)xTaskGetCurrentTaskHandle();
}

int n3_device_run(n3_device_t *device, n3_after_tick_t after, void *context)
{
    n3_pacemaker_t pacemaker;
    n3_device_report_t report;
    const uint32_t tick_us = n3_device_tick_us(device);
    if (tick_us == 0 || tick_us % 1000u != 0 || n3_pacemaker_start(&pacemaker, tick_us / 1000u) != 0) {
        return -1;
    }
    for (;;) {
        uint32_t skipped;
        int status;
        n3_pacemaker_begin(&pacemaker);
        status = n3_device_tick(device, &report, sizeof report);
        if (after != NULL) {
            after(context, &report, status);
        }
        skipped = n3_pacemaker_end(&pacemaker);
        if (skipped != 0) {
            (void)n3_device_missed(device, skipped);
        }
    }
}
