/* A node's sampler for a scalar input (bundle.md, 16; arithmetic.md, 16h): a reading to the front's input byte. */
#include "n3_internal.h"

#define SAMPLER_HEAD_BYTES 8u
#define SAMPLES_MAX 65536u

/* The FRONT header's input shape (bundle.md, 2): height, width and channels. */
#define FRONT_SHAPE_AT 60u

int n3_sampler_open(n3_sampler_t *sampler, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *head, *table, *front;
    size_t front_len;
    uint32_t count;
    int status;

    if (sampler == NULL || bundle == NULL) {
        return N3_ERR_ARGUMENT;
    }
    status = n3_open_section(&c, bundle, len, N3_TAG_SAMPLER);
    if (status != N3_OK) {
        return status;
    }
    head = n3_take(&c, SAMPLER_HEAD_BYTES, 4);
    if (head == NULL) {
        return N3_ERR_BUNDLE;
    }
    count = n3_rd32(head + 4);
    if (count < 1 || count > SAMPLES_MAX || c.len != SAMPLER_HEAD_BYTES + (count + 3u) / 4u * 4u) {
        return N3_ERR_BUNDLE;
    }
    table = n3_take(&c, count, 4);
    if (n3_bundle_section(bundle, len, N3_TAG_FRONT, &front, &front_len) == N3_OK &&
        (front_len < N3_FRONT_HEADER_BYTES || n3_rd16(front + FRONT_SHAPE_AT) != 1 ||
         n3_rd16(front + FRONT_SHAPE_AT + 2) != 1 || n3_rd16(front + FRONT_SHAPE_AT + 4) != 1)) {
        return N3_ERR_BUNDLE;
    }
    sampler->low = (int32_t)n3_rd32(head);
    sampler->count = count;
    sampler->table = table;
    return N3_OK;
}

uint8_t n3_sample(const n3_sampler_t *sampler, int32_t reading)
{
    int64_t at;
    if (sampler == NULL || sampler->table == NULL || sampler->count == 0) {
        return 0;
    }
    at = (int64_t)reading - sampler->low;
    if (at < 0) {
        at = 0;
    } else if (at >= (int64_t)sampler->count) {
        at = (int64_t)sampler->count - 1;
    }
    return sampler->table[at];
}
