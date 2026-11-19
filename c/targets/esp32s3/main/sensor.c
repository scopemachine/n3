/* Photoresistor characterisation on the smart-lights board (GPIO8, ADC1 channel 7, as its firmware reads it). Every
 * 100 ms (one tick) it prints the board's clock, the reading a node would take, and a burst of BURST readings over
 * about 30 ms: their mean, minimum and maximum show what changes inside a tick (lamp flicker at 100 or 120 Hz). The
 * board's clock lets the host measure its drift. Lines: "n3-sensor:<board us>,<reading>,<mean>,<min>,<max>". */
#include <stdio.h>
#include "esp_adc/adc_oneshot.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define SENSOR_UNIT ADC_UNIT_1
#define SENSOR_CHANNEL ADC_CHANNEL_7 /* GPIO8 */
#define TICK_MS 100
#define BURST 64
#define BURST_GAP_US 400

void app_main(void)
{
    const adc_oneshot_unit_init_cfg_t unit_cfg = {.unit_id = SENSOR_UNIT};
    const adc_oneshot_chan_cfg_t chan_cfg = {.atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT};
    adc_oneshot_unit_handle_t adc;
    if (adc_oneshot_new_unit(&unit_cfg, &adc) != ESP_OK ||
        adc_oneshot_config_channel(adc, SENSOR_CHANNEL, &chan_cfg) != ESP_OK) {
        printf("n3-sensor: cannot set up the ADC\n");
        return;
    }
    TickType_t wake = xTaskGetTickCount();
    for (;;) {
        int reading = 0, sample = 0, lo = 4095, hi = 0;
        long sum = 0;
        const int64_t now = esp_timer_get_time();
        (void)adc_oneshot_read(adc, SENSOR_CHANNEL, &reading);
        for (int i = 0; i < BURST; i++) {
            (void)adc_oneshot_read(adc, SENSOR_CHANNEL, &sample);
            sum += sample;
            lo = sample < lo ? sample : lo;
            hi = sample > hi ? sample : hi;
            esp_rom_delay_us(BURST_GAP_US);
        }
        printf("n3-sensor:%lld,%d,%ld,%d,%d\n", (long long)now, reading, sum / BURST, lo, hi);
        vTaskDelayUntil(&wake, pdMS_TO_TICKS(TICK_MS));
    }
}
