/* Novelty and the cross-modal projection (spec/arithmetic.md, section 12). */
#include "n3_internal.h"

#define RESIDUAL_LIMIT 2047
#define PROJECTED_LIMIT 8191

uint32_t n3_novelty(const n3_novelty_t *novelty, const int16_t *z)
{
    int32_t along[N3_MAX_DIMS];
    uint32_t energy = 0;
    uint16_t j;
    uint8_t k;

    for (k = 0; k < novelty->dims; k++) {
        const int8_t *direction = novelty->basis + (size_t)k * novelty->units;
        int32_t acc = 0;
        for (j = 0; j < novelty->units; j++) {
            acc += (z[j] - novelty->mean[j]) * direction[j];
        }
        along[k] = (acc + 64) >> 7;
    }
    for (j = 0; j < novelty->units; j++) {
        int32_t usual = 0, residual;
        for (k = 0; k < novelty->dims; k++) {
            usual += along[k] * novelty->basis[(size_t)k * novelty->units + j];
        }
        residual = z[j] - novelty->mean[j] - ((usual + 64) >> 7);
        residual = residual > RESIDUAL_LIMIT ? RESIDUAL_LIMIT : (residual < -RESIDUAL_LIMIT ? -RESIDUAL_LIMIT : residual);
        energy += (uint32_t)(residual * residual);
    }
    return energy;
}

void n3_project(const n3_projection_t *projection, const int16_t *z, int32_t *projected)
{
    uint16_t j;
    uint8_t k;

    for (k = 0; k < projection->dims; k++) {
        projected[k] = 0;
    }
    for (j = 0; j < projection->units; j++) {
        const int8_t *row = projection->matrix + (size_t)j * projection->dims;
        const int32_t centred = z[j] - projection->mean[j];
        for (k = 0; k < projection->dims; k++) {
            projected[k] += centred * row[k];
        }
    }
    for (k = 0; k < projection->dims; k++) {
        const int32_t v = n3_mbqm(projected[k], projection->mult, projection->shift);
        projected[k] = v > PROJECTED_LIMIT ? PROJECTED_LIMIT : (v < -PROJECTED_LIMIT ? -PROJECTED_LIMIT : v);
    }
}
