/* What n3_freertos needs from its platform beyond FreeRTOS itself; esp_idf.c implements them for ESP-IDF. */
#ifndef N3_FREERTOS_HOOKS_H
#define N3_FREERTOS_HOOKS_H

#include <stdint.h>

/* Microseconds since boot, monotonic (64 bits: no wrap in practice). */
uint64_t n3_hook_clock_us(void);
/* Puts the calling task under the platform's watchdog: it resets the device when the task stops feeding it. Returns
 * 0, or -1 when it cannot. */
int n3_hook_watchdog_add(void);
/* Tells the watchdog the calling task is alive. */
void n3_hook_watchdog_feed(void);

#endif
