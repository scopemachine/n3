/* n3_freertos's hooks on ESP-IDF: esp_timer for the clock, the task watchdog for the watchdog (its timeout is
 * CONFIG_ESP_TASK_WDT_TIMEOUT_S, 5 s by default: many ticks, so a hung tick, not a slow one, resets the device). */
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "n3_freertos_hooks.h"

uint64_t n3_hook_clock_us(void)
{
    return (uint64_t)esp_timer_get_time();
}

int n3_hook_watchdog_add(void)
{
    const esp_err_t status = esp_task_wdt_add(NULL);
    return status == ESP_OK || status == ESP_ERR_INVALID_ARG ? 0 : -1; /* already added: fine */
}

void n3_hook_watchdog_feed(void)
{
    (void)esp_task_wdt_reset();
}
