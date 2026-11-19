/* The node's own head: class, probabilities and confidence (spec/arithmetic.md, section 10). */
#include "n3_exp_table.h"
#include "n3_internal.h"

#define STEP_MAX 255u
#define EXP_ONE 65535u

int n3_head_open(n3_head_t *head, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *fields;
    uint8_t k;
    int status = n3_open_section(&c, bundle, len, N3_TAG_HEAD);

    if (status != N3_OK) {
        return status;
    }
    fields = n3_take(&c, 8, 4);
    if (fields == NULL || fields[0] == 0 || fields[1] < 1 || fields[1] > 31 || n3_rd16(fields + 2) == 0) {
        return N3_ERR_BUNDLE;
    }
    if (fields[0] > N3_MAX_CLASSES) {
        return N3_ERR_UNSUPPORTED;
    }
    head->n_classes = fields[0];
    head->prob_shift = fields[1];
    head->units = n3_rd16(fields + 2);
    head->prob_mult = n3_rd16(fields + 4);
    head->bias = (const int32_t *)(const void *)n3_take(&c, 4u * head->n_classes, 4);
    head->weights = (const int8_t *)n3_take(&c, (size_t)head->units * head->n_classes, 4);
    if (head->bias == NULL || head->weights == NULL) {
        return N3_ERR_BUNDLE;
    }
    for (k = 0; k < head->n_classes; k++) { /* section 10: a logit cannot leave int32 */
        if (!n3_bias_fits(head->bias[k], head->units, 255 * 128)) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

int n3_head_read(const n3_head_t *head, const uint8_t *columnar, uint8_t *probabilities, uint8_t *confidence)
{
    int32_t logits[N3_MAX_CLASSES];
    uint16_t e[N3_MAX_CLASSES] = {0}, second = 0;
    uint32_t total = 0;
    uint16_t j;
    uint8_t c, best = 0;

    for (c = 0; c < head->n_classes; c++) {
        logits[c] = head->bias[c];
    }
    for (j = 0; j < head->units; j++) {
        const int8_t *weights = head->weights + (size_t)j * head->n_classes;
        for (c = 0; c < head->n_classes; c++) {
            logits[c] += weights[c] * (int32_t)columnar[j];
        }
    }
    for (c = 1; c < head->n_classes; c++) {
        if (logits[c] > logits[best]) {
            best = c;
        }
    }
    for (c = 0; c < head->n_classes; c++) {
        const uint64_t gap = (uint64_t)((int64_t)logits[best] - logits[c]);
        const uint64_t steps = (gap * head->prob_mult + ((uint64_t)1 << (head->prob_shift - 1))) >> head->prob_shift;
        e[c] = n3_exp_table[steps < STEP_MAX ? steps : STEP_MAX];
        total += e[c];
        if (c != best && e[c] > second) {
            second = e[c];
        }
    }
    for (c = 0; probabilities != NULL && c < head->n_classes; c++) {
        probabilities[c] = (uint8_t)((e[c] * 255u + total / 2u) / total);
    }
    *confidence = (uint8_t)(((EXP_ONE - second) * 255u + total / 2u) / total);
    return best;
}
