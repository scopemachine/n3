/* A long soak (hours to days) on the ESP32-S3: two node tasks, one per core, each the owner of its own state
 * (arithmetic.md, section 16d), sharing one bundle memory-mapped from flash, both paced at 100 ms:
 *  - core 0: the golden node, restarted at every pass of node_v1's 360 ticks, every output checked against the stream;
 *  - core 1: a long-lived node, never restarted, on the same inputs in a loop, with a canary budget of 1; every message
 *    it sends must carry its tick count mod 65,536 as trace id, across the wraps (one every 1.8 h).
 * Both are paced by n³'s FreeRTOS port (n3_freertos): a tick that ends past its deadline skips the ticks it overran
 * (firm real time) and counts them, each task feeds the watchdog (a hung tick resets the board: the uptime shows it),
 * and each checks at every tick that it owns its runner (debug builds). A low-priority reporter reads the photoresistor
 * (GPIO8) every second and prints one line a minute; the counters are cumulative, so a gap in the host's log loses only
 * light samples. Lines start with "n3-soak:"; the first names the fields. */
#include <stdio.h>
#include <string.h>
#include "driver/temperature_sensor.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_heap_caps.h"
#include "esp_partition.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "golden.h"
#include "n3_freertos.h"
#include "n3_plugins.h"

#define TICK_MS 100
#define REPORT_SECONDS 60
#define BUNDLE_SUBTYPE 0x40
#define NODE_STACK 8192
#define MAX_ERROR_LINES 20

typedef struct { /* written by its task only; read by the reporter (32-bit values: no torn reads on this chip) */
    volatile uint32_t ticks, passes, errors, missed, wraps, worst_us, minute_worst_us, stack_free;
} task_stats_t;

static n3_node_t node; /* opened once, never changed: both tasks read it */
static golden_t golden;
static golden_runner_t golden_runner, long_runner; /* each owned by its task */
static n3_owner_t golden_owner, long_owner;
static task_stats_t golden_stats, long_stats;
static volatile uint32_t error_lines;

static void report_error(const char *what, uint32_t pass, int t)
{
    if (error_lines++ < MAX_ERROR_LINES) {
        printf("n3-soak: ERROR %s, pass %lu, tick %d\n", what, (unsigned long)pass, t);
    }
}

/* Ends a tick through the pacemaker (which waits for the next one) and counts it; returns the ticks skipped. */
static uint32_t end_tick(task_stats_t *st, n3_pacemaker_t *pm)
{
    const uint32_t skipped = n3_pacemaker_end(pm);
    const uint32_t took = pm->took_us;
    st->worst_us = took > st->worst_us ? took : st->worst_us;
    st->minute_worst_us = took > st->minute_worst_us ? took : st->minute_worst_us;
    st->ticks++;
    st->missed += skipped;
    return skipped;
}

/* A node task's start: owns its runner and is paced at TICK_MS, or reports why not and ends. */
static int start_task(n3_owner_t *owner, n3_pacemaker_t *pm, const char *name)
{
    n3_owner_init(owner);
    if (!n3_owner_claim(owner, n3_task_id()) || n3_pacemaker_start(pm, TICK_MS) != 0) {
        printf("n3-soak: ERROR %s task cannot start its pacemaker\n", name);
        return 0;
    }
    return 1;
}

static void golden_task(void *arg)
{
    (void)arg;
    n3_pacemaker_t pm;
    uint32_t cycles;
    if (!start_task(&golden_owner, &pm, "golden")) {
        vTaskDelete(NULL);
    }
    for (;;) {
        golden_restart(&node, &golden_runner);
        for (int t = 0; t < GOLDEN_TICKS; t++) {
            n3_pacemaker_begin(&pm);
            N3_OWNED(&golden_owner);
            if (!golden_tick(&node, &golden_runner, &golden, t, &cycles)) {
                golden_stats.errors++;
                report_error("golden output differs", golden_stats.passes, t);
            }
            (void)end_tick(&golden_stats, &pm);
        }
        golden_stats.passes++;
        golden_stats.stack_free = uxTaskGetStackHighWaterMark(NULL);
    }
}

static void long_task(void *arg)
{
    golden_runner_t *r = &long_runner;
    n3_pacemaker_t pm;
    n3_report_t report;
    size_t written;
    (void)arg;
    if (!start_task(&long_owner, &pm, "long-lived")) {
        vTaskDelete(NULL);
    }
    golden_restart(&node, r);
    (void)n3_node_canary_budget(&node, &r->state, 1);
    for (uint32_t k = 0;; k++) {
        const int t = (int)(k % GOLDEN_TICKS);
        n3_pacemaker_begin(&pm);
        N3_OWNED(&long_owner);
        const uint32_t before = r->state.counters.ticks;
        golden_feed(r, &golden, t);
        (void)n3_rhythm_tick(&r->rhythm);
        written = 0;
        if (n3_node_step(&node, &r->state, r->input, r->messages, r->lengths, r->n_heard, r->scratch,
                         sizeof r->scratch, r->out, sizeof r->out, &written, &report) != N3_OK) {
            long_stats.errors++;
            report_error("long-lived node refused a tick", long_stats.passes, t);
        } else if (written != 0) {
            const uint16_t trace = (uint16_t)(r->out[6] | (r->out[7] << 8));
            if (trace != (uint16_t)(before & 0xFFFF)) {
                long_stats.errors++;
                report_error("long-lived node's trace id is not its tick count", long_stats.passes, t);
            }
            (void)n3_rhythm_transmitted(&r->rhythm, node.sender_id);
        }
        if ((before & 0xFFFF) == 0xFFFF) {
            long_stats.wraps++;
        }
        if (n3_rhythm_end_tick(&r->rhythm) == 1) {
            (void)n3_rhythm_heartbeat(&r->rhythm, report.card, r->out, sizeof r->out, &written);
        }
        if (t == GOLDEN_TICKS - 1) {
            long_stats.passes++;
            long_stats.stack_free = uxTaskGetStackHighWaterMark(NULL);
        }
        const uint32_t skipped = end_tick(&long_stats, &pm);
        if (skipped != 0) {
            (void)n3_rhythm_missed(&r->rhythm, skipped); /* its device's time and heartbeats stay on time */
        }
    }
}

static void print_task(const task_stats_t *st)
{
    printf(",%lu,%lu,%lu,%lu,%lu,%lu,%lu", (unsigned long)st->ticks, (unsigned long)st->passes,
           (unsigned long)st->errors, (unsigned long)st->missed, (unsigned long)st->minute_worst_us,
           (unsigned long)st->worst_us, (unsigned long)st->stack_free);
}

static void reporter(adc_oneshot_unit_handle_t adc, temperature_sensor_handle_t tsens)
{
    printf("n3-soak:fields uptime_s,golden_ticks,golden_passes,golden_errors,golden_missed,golden_minute_worst_us,"
           "golden_worst_us,golden_stack_free,long_ticks,long_passes,long_errors,long_missed,long_minute_worst_us,"
           "long_worst_us,long_stack_free,long_wraps,internal_heap_min,temp_c10,light_mean,light_min,light_max\n");
    for (;;) {
        int sum = 0, lo = 4095, hi = 0, reading = 0;
        float celsius = 0;
        for (int s = 0; s < REPORT_SECONDS; s++) {
            vTaskDelay(pdMS_TO_TICKS(1000));
            (void)adc_oneshot_read(adc, ADC_CHANNEL_7, &reading);
            sum += reading;
            lo = reading < lo ? reading : lo;
            hi = reading > hi ? reading : hi;
        }
        (void)temperature_sensor_get_celsius(tsens, &celsius);
        printf("n3-soak:%lld", (long long)(esp_timer_get_time() / 1000000));
        print_task(&golden_stats);
        print_task(&long_stats);
        printf(",%lu,%u,%d,%d,%d,%d\n", (unsigned long)long_stats.wraps,
               (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL), (int)(celsius * 10), sum / REPORT_SECONDS,
               lo, hi);
        golden_stats.minute_worst_us = 0; /* a benign race: at worst one tick's time lands in the next minute */
        long_stats.minute_worst_us = 0;
    }
}

void app_main(void)
{
    const esp_partition_t *part = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, BUNDLE_SUBTYPE, "bundle");
    const adc_oneshot_unit_init_cfg_t unit_cfg = {.unit_id = ADC_UNIT_1};
    const adc_oneshot_chan_cfg_t chan_cfg = {.atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT};
    const temperature_sensor_config_t tsens_cfg = TEMPERATURE_SENSOR_CONFIG_DEFAULT(-10, 80);
    temperature_sensor_handle_t tsens;
    adc_oneshot_unit_handle_t adc;
    esp_partition_mmap_handle_t handle;
    const void *mapped = NULL;

    vTaskDelay(pdMS_TO_TICKS(2000));
    printf("n3-soak: start, tick %d ms\n", TICK_MS);
    if (!golden_load(&golden) || part == NULL ||
        esp_partition_mmap(part, 0, part->size, ESP_PARTITION_MMAP_DATA, &mapped, &handle) != ESP_OK ||
        memcmp(mapped, golden.bundle, golden.bundle_len) != 0 ||
        n3_node_open(&node, mapped, golden.bundle_len, &n3_standard_plugins) != N3_OK) {
        printf("n3-soak: cannot load the vectors, map or open the bundle\n");
        return;
    }
    if (adc_oneshot_new_unit(&unit_cfg, &adc) != ESP_OK || adc_oneshot_config_channel(adc, ADC_CHANNEL_7, &chan_cfg) != ESP_OK ||
        temperature_sensor_install(&tsens_cfg, &tsens) != ESP_OK || temperature_sensor_enable(tsens) != ESP_OK) {
        printf("n3-soak: cannot set up the ADC or the temperature sensor\n");
        return;
    }
    if (xTaskCreatePinnedToCore(golden_task, "golden", NODE_STACK, NULL, 5, NULL, 0) != pdPASS ||
        xTaskCreatePinnedToCore(long_task, "long", NODE_STACK, NULL, 5, NULL, 1) != pdPASS) {
        printf("n3-soak: cannot start the node tasks\n");
        return;
    }
    reporter(adc, tsens);
}
