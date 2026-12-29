/* Runs the C runtime's host tests on the board, against the golden vectors in the "vectors" partition, and prints
 * one result line per test, with the least free stack of this task so far, and a summary (lines start with
 * "n3-conformance:" so a host script can parse them). */
#include <stdio.h>
#include "esp_pthread.h"
#include "esp_spiffs.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define VECTORS_ROOT "/v"

int test_acting_main(int argc, char **argv);
int test_device_main(int argc, char **argv);
int test_device_reward_main(int argc, char **argv);
int test_front_main(int argc, char **argv);
int test_handoff_main(int argc, char **argv);
int test_health_main(int argc, char **argv);
int test_liveness_main(int argc, char **argv);
int test_view_main(int argc, char **argv);
int test_ops_main(int argc, char **argv);
int test_port_main(int argc, char **argv);
int test_resolver_main(int argc, char **argv);
int test_robust_main(int argc, char **argv);
int test_slice_main(int argc, char **argv);
int test_outcome_main(int argc, char **argv);

typedef struct {
    char name[20];
    int (*run)(int argc, char **argv);
} conformance_test_t;

static conformance_test_t tests[] = {
    {"test_front", test_front_main},       {"test_liveness", test_liveness_main}, {"test_view", test_view_main},
    {"test_ops", test_ops_main},           {"test_resolver", test_resolver_main}, {"test_acting", test_acting_main},
    {"test_robust", test_robust_main},     {"test_slice", test_slice_main},       {"test_port", test_port_main},
    {"test_health", test_health_main},     {"test_device", test_device_main},     {"test_handoff", test_handoff_main},
    {"test_device_reward", test_device_reward_main}, {"test_outcome", test_outcome_main},
};
#define N_TESTS (sizeof tests / sizeof tests[0])

static char vectors_root[] = VECTORS_ROOT;

static bool mount_vectors(void)
{
    const esp_vfs_spiffs_conf_t conf = {
        .base_path = VECTORS_ROOT, .partition_label = "vectors", .max_files = 4, .format_if_mount_failed = false};
    esp_err_t err = esp_vfs_spiffs_register(&conf);
    if (err != ESP_OK) {
        printf("n3-conformance: cannot mount the vectors partition (%s)\n", esp_err_to_name(err));
        return false;
    }
    return true;
}

/* A test's second thread runs on the other core, beside this task: a pthread defaults to a higher priority and to
 * either core, and one that waits for this task on its core would never let it run. */
static void threads_on_the_other_core(void)
{
    esp_pthread_cfg_t cfg = esp_pthread_get_default_config();
    cfg.pin_to_core = 1 - xPortGetCoreID();
    ESP_ERROR_CHECK(esp_pthread_set_cfg(&cfg));
}

static int run_test(conformance_test_t *test)
{
    char *argv[] = {test->name, vectors_root, NULL};
    int64_t started = esp_timer_get_time();
    int failed = test->run(2, argv);
    int64_t elapsed_ms = (esp_timer_get_time() - started) / 1000;
    printf("n3-conformance: %s %s in %lld ms, stack free at least %u bytes\n", test->name,
           failed == 0 ? "PASS" : "FAIL", (long long)elapsed_ms, (unsigned)uxTaskGetStackHighWaterMark(NULL));
    vTaskDelay(1); /* let the console drain between tests */
    return failed == 0;
}

void app_main(void)
{
    size_t passed = 0;
    vTaskDelay(pdMS_TO_TICKS(2000)); /* time for the host to open the port after a reset */
    printf("n3-conformance: start\n");
    threads_on_the_other_core();
    if (mount_vectors()) {
        for (size_t i = 0; i < N_TESTS; i++) {
            passed += (size_t)run_test(&tests[i]);
        }
    }
    printf("n3-conformance: done, %u of %u passed\n", (unsigned)passed, (unsigned)N_TESTS);
    for (;;) {
        vTaskDelay(portMAX_DELAY);
    }
}
