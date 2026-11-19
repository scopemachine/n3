#include "golden.h"

#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include "esp_cpu.h"
#include "esp_heap_caps.h"
#include "esp_spiffs.h"

#define MUTED_SENDER 2
#define DEVICE 40 /* the vectors' device (manifest settings) */
enum { OP_STEP, OP_CANARIES, OP_ROLLBACK, OP_MUTE, OP_RECALIBRATE, OP_UNMUTE };

static uint8_t *load(const char *path, size_t *size)
{
    struct stat st;
    uint8_t *data = NULL;
    FILE *f = NULL;
    if (stat(path, &st) != 0 || st.st_size <= 0 || (*size != 0 && (size_t)st.st_size != *size) ||
        (data = heap_caps_malloc((size_t)st.st_size, MALLOC_CAP_SPIRAM)) == NULL || (f = fopen(path, "rb")) == NULL ||
        fread(data, 1, (size_t)st.st_size, f) != (size_t)st.st_size) {
        printf("golden: cannot load %s\n", path);
        if (f != NULL) {
            fclose(f);
        }
        heap_caps_free(data);
        return NULL;
    }
    fclose(f);
    *size = (size_t)st.st_size;
    return data;
}

bool golden_load(golden_t *g)
{
    const esp_vfs_spiffs_conf_t conf = {.base_path = "/v", .partition_label = "vectors", .max_files = 2};
    size_t inputs = GOLDEN_TICKS * GOLDEN_INPUT, ops = GOLDEN_TICKS, heard = GOLDEN_TICKS * GOLDEN_SLOTS * GOLDEN_SLOT,
           out = GOLDEN_TICKS * GOLDEN_SLOT;
    g->bundle_len = 0;
    if (esp_vfs_spiffs_register(&conf) != ESP_OK) {
        printf("golden: cannot mount the vectors partition\n");
        return false;
    }
    g->inputs = load("/v/node_v1/inputs.bin", &inputs);
    g->ops = load("/v/node_v1/ops.bin", &ops);
    g->heard = load("/v/node_v1/heard.bin", &heard);
    g->out = load("/v/node_v1/out.bin", &out);
    g->bundle = load("/v/node_v1/node.n3b", &g->bundle_len); /* in PSRAM: callers map or copy their own */
    return g->inputs != NULL && g->ops != NULL && g->heard != NULL && g->out != NULL && g->bundle != NULL;
}

void golden_restart(const n3_node_t *node, golden_runner_t *r)
{
    n3_node_start(node, &r->state);
    (void)n3_rhythm_start(&r->rhythm, DEVICE, node->heartbeat_ticks, node->period_tenths, &node->sender_id,
                          &node->node_type, 1);
}

void golden_feed(golden_runner_t *r, const golden_t *g, int t)
{
    memcpy(r->input, g->inputs + (size_t)t * GOLDEN_INPUT, GOLDEN_INPUT);
    memcpy(r->heard, g->heard + (size_t)t * GOLDEN_SLOTS * GOLDEN_SLOT, sizeof r->heard);
    r->n_heard = 0;
    for (int s = 0; s < GOLDEN_SLOTS; s++) {
        if (r->heard[s][0] != 0) {
            r->messages[r->n_heard] = r->heard[s] + 1;
            r->lengths[r->n_heard++] = r->heard[s][0];
        }
    }
}

static void apply_op(const n3_node_t *node, golden_runner_t *r, uint8_t op)
{
    if (op == OP_CANARIES) {
        (void)n3_node_check_canaries(node, &r->state, r->scratch, sizeof r->scratch);
    } else if (op == OP_ROLLBACK) {
        (void)n3_node_rollback(node, &r->state);
    } else if (op == OP_MUTE) {
        (void)n3_node_mute(node, &r->state, MUTED_SENDER);
    } else if (op == OP_RECALIBRATE) {
        n3_node_recalibrate(node, &r->state);
    } else if (op == OP_UNMUTE) {
        (void)n3_node_unmute(node, &r->state, MUTED_SENDER);
    }
}

int golden_tick(const n3_node_t *node, golden_runner_t *r, const golden_t *g, int t, uint32_t *cycles)
{
    const uint8_t *expected = g->out + (size_t)t * GOLDEN_SLOT;
    size_t written = 0;
    n3_report_t report;
    golden_feed(r, g, t);
    apply_op(node, r, g->ops[t]);
    (void)n3_rhythm_tick(&r->rhythm);
    const esp_cpu_cycle_count_t started = esp_cpu_get_cycle_count();
    const int rc = n3_node_step(node, &r->state, r->input, r->messages, r->lengths, r->n_heard, r->scratch,
                                sizeof r->scratch, r->out, sizeof r->out, &written, &report);
    *cycles = (uint32_t)(esp_cpu_get_cycle_count() - started);
    if (written != 0) {
        (void)n3_rhythm_transmitted(&r->rhythm, node->sender_id);
    }
    if (n3_rhythm_end_tick(&r->rhythm) == 1) {
        (void)n3_rhythm_heartbeat(&r->rhythm, report.card, r->out, sizeof r->out, &written);
    }
    return rc == N3_OK && written == expected[0] && memcmp(r->out, expected + 1, written) == 0;
}
