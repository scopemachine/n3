/* The alarm rule (spec/arithmetic.md, section 13). */
#include <string.h>

#include "n3_internal.h"

#define VALUE_MAX 65535u

static uint64_t isqrt64(uint64_t value)
{
    uint64_t root = 0, bit = (uint64_t)1 << 62;
    while (bit > value) {
        bit >>= 2;
    }
    while (bit != 0) {
        if (value >= root + bit) {
            value -= root + bit;
            root = (root >> 1) + bit;
        } else {
            root >>= 1;
        }
        bit >>= 2;
    }
    return root;
}

void n3_alarm_rebase(n3_alarm_t *alarm, const n3_alarm_params_t *params, int level)
{
    memset(alarm, 0, sizeof *alarm);
    alarm->armed = 1;
    if (level >= 0 && level < params->n_levels) {
        alarm->usual = params->levels[2 * level];
        alarm->threshold = params->levels[2 * level + 1];
        alarm->calibrated = 1;
    }
}

static void finish_calibration(n3_alarm_t *alarm, const n3_alarm_params_t *params)
{
    const uint64_t usual = alarm->s1 / alarm->seen;
    alarm->usual = (uint32_t)usual;
    alarm->threshold = (uint32_t)(usual + params->k_sd * isqrt64(alarm->s2 / alarm->seen - usual * usual));
    alarm->calibrated = 1;
}

int n3_alarm_update(n3_alarm_t *alarm, const n3_alarm_params_t *params, uint32_t score)
{
    const uint64_t scaled =
        params->shift ? ((uint64_t)score + ((uint64_t)1 << (params->shift - 1))) >> params->shift : score;
    const uint16_t value = (uint16_t)(scaled < VALUE_MAX ? scaled : VALUE_MAX);
    int above;

    if (alarm->count == params->window) {
        alarm->sum -= alarm->values[alarm->next];
    } else {
        alarm->count++;
    }
    alarm->values[alarm->next] = value;
    alarm->sum += value;
    alarm->next = (uint8_t)((alarm->next + 1) % params->window);
    alarm->run = alarm->sum * params->window / alarm->count;
    if (!alarm->calibrated) {
        alarm->s1 += alarm->run;
        alarm->s2 += (uint64_t)alarm->run * alarm->run;
        alarm->seen++;
        if (alarm->seen >= params->calibrate) {
            finish_calibration(alarm, params);
        }
        return 0;
    }
    above = alarm->run > alarm->threshold;
    alarm->streak = above ? (uint16_t)(alarm->streak < UINT16_MAX ? alarm->streak + 1 : UINT16_MAX) : 0;
    if (!above) {
        alarm->armed = 1;
    }
    if (alarm->armed && alarm->streak >= params->hold) {
        alarm->armed = 0;
        return 1;
    }
    return 0;
}

int n3_alarm_active(const n3_alarm_t *alarm) { return alarm->calibrated && !alarm->armed; }

uint8_t n3_alarm_health(const n3_alarm_t *alarm)
{
    uint32_t ratio;
    if (!alarm->calibrated || alarm->usual == 0) {
        return 0;
    }
    ratio = (alarm->run * 32u + alarm->usual / 2u) / alarm->usual;
    return (uint8_t)(ratio < 255u ? ratio : 255u);
}
