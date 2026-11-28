/* Tick timing. The node of spec/vectors/node_v1 runs its 360 golden ticks REPEATS times with its state, scratch, input
 * and heard messages in internal RAM, and every n3_node_step is timed in CPU cycles. Two runs: the bundle memory-mapped
 * from its flash partition (as a deployed node holds it) and the bundle copied to internal RAM. Every tick's output is
 * checked against the golden stream, so a timing is only reported for correct ticks. Lines start with "n3-bench:". */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "esp_cpu.h"
#include "esp_heap_caps.h"
#include "esp_partition.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "golden.h"
#include "n3_plugins.h"

#define REPEATS 30
#define CYCLES_PER_US CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ
#define BUNDLE_SUBTYPE 0x40

static n3_node_t node;
static golden_runner_t runner;
static uint32_t bundle_copy[16384];

static int compare_u32(const void *a, const void *b)
{
    const uint32_t x = *(const uint32_t *)a, y = *(const uint32_t *)b;
    return (x > y) - (x < y);
}

static unsigned long us(uint32_t cycles)
{
    return (unsigned long)(cycles / CYCLES_PER_US);
}

static void run(const char *where, const uint8_t *bundle, size_t len, const golden_t *g, uint32_t *cycles)
{
    const size_t n = GOLDEN_TICKS * REPEATS;
    int correct = 0, worst_tick = 0;
    const esp_cpu_cycle_count_t opened = esp_cpu_get_cycle_count();
    if (n3_node_open(&node, bundle, len, &n3_standard_plugins) != N3_OK) {
        printf("n3-bench: %s: the bundle does not open\n", where);
        return;
    }
    const uint32_t open_cycles = (uint32_t)(esp_cpu_get_cycle_count() - opened);
    for (int r = 0; r < REPEATS; r++) {
        golden_restart(&node, &runner);
        for (int t = 0; t < GOLDEN_TICKS; t++) {
            correct += golden_tick(&node, &runner, g, t, &cycles[r * GOLDEN_TICKS + t]);
            if (cycles[r * GOLDEN_TICKS + t] > cycles[worst_tick]) {
                worst_tick = r * GOLDEN_TICKS + t;
            }
        }
        vTaskDelay(1); /* let the idle task and the console run between repeats */
    }
    const uint32_t worst = cycles[worst_tick];
    qsort(cycles, n, sizeof cycles[0], compare_u32);
    printf("n3-bench: %s: %d of %u ticks correct; open %lu us; step us: min %lu, median %lu, p99 %lu, p99.9 %lu, "
           "max %lu (tick %d of the stream)\n",
           where, correct, (unsigned)n, us(open_cycles), us(cycles[0]), us(cycles[n / 2]), us(cycles[n * 99 / 100]),
           us(cycles[n * 999 / 1000]), us(worst), worst_tick % GOLDEN_TICKS);
}

static void time_canaries(void)
{
    golden_restart(&node, &runner);
    const esp_cpu_cycle_count_t started = esp_cpu_get_cycle_count();
    const int drift = n3_node_check_canaries(&node, &runner.state, runner.scratch, sizeof runner.scratch);
    printf("n3-bench: canary check: %lu us (drift %d)\n", us((uint32_t)(esp_cpu_get_cycle_count() - started)), drift);
}

void app_main(void)
{
    golden_t g;
    const esp_partition_t *part = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, BUNDLE_SUBTYPE, "bundle");
    const void *mapped = NULL;
    esp_partition_mmap_handle_t handle;
    vTaskDelay(pdMS_TO_TICKS(2000));
    printf("n3-bench: start, CPU %d MHz, %d repeats of %d ticks\n", CYCLES_PER_US, REPEATS, GOLDEN_TICKS);
    if (!golden_load(&g) || part == NULL ||
        esp_partition_mmap(part, 0, part->size, ESP_PARTITION_MMAP_DATA, &mapped, &handle) != ESP_OK) {
        printf("n3-bench: cannot load the vectors or map the bundle partition\n");
        return;
    }
    uint32_t *cycles = heap_caps_malloc(GOLDEN_TICKS * REPEATS * sizeof(uint32_t), MALLOC_CAP_SPIRAM);
    if (cycles == NULL || g.bundle_len > sizeof bundle_copy || memcmp(mapped, g.bundle, g.bundle_len) != 0) {
        printf("n3-bench: the bundle partition does not hold node_v1's bundle\n");
        return;
    }
    memcpy(bundle_copy, g.bundle, g.bundle_len);
    printf("n3-bench: node state %u bytes, internal RAM free %u bytes\n", (unsigned)sizeof runner.state,
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL));
    run("bundle in flash", mapped, g.bundle_len, &g, cycles);
    time_canaries();
    run("bundle in RAM", (const uint8_t *)bundle_copy, g.bundle_len, &g, cycles);
    time_canaries();
    printf("n3-bench: done\n");
}
