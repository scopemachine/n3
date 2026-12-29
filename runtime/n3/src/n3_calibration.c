/* The published calibration, the table derived from it, and the calibration update (spec/arithmetic.md,
 * section 7b; spec/protocol.md, section 6). */
#include "n3_internal.h"

/* round(2^15 * 2^(b / 16)), b = 0..15 */
static const uint16_t pow16[16] = {32768, 34219, 35734, 37316, 38968, 40693, 42495, 44376,
                                   46341, 48393, 50535, 52773, 55109, 57549, 60097, 62757};

/* The largest gain × mean whose offset, -((gain × mean + 8) >> 4), an int16 holds: 32768 × 16 + 7. */
static const uint32_t offset_reach = 524295u;

int n3_calibration_open(n3_calibration_t *calibration, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status = n3_open_section(&c, bundle, len, N3_TAG_CALIBRATION);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || n3_rd16(f) == 0) {
        return N3_ERR_BUNDLE;
    }
    calibration->units = n3_rd16(f);
    calibration->mean = n3_take(&c, calibration->units, 1);
    calibration->spread = n3_take(&c, calibration->units, 4);
    return calibration->mean != NULL && calibration->spread != NULL ? N3_OK : N3_ERR_BUNDLE;
}

void n3_calibration_table(const uint8_t *mean, const uint8_t *spread, uint16_t n, uint16_t *gain, int16_t *offset)
{
    uint16_t j;
    for (j = 0; j < n; j++) {
        const int32_t q = 128 - (int32_t)spread[j];
        const int32_t a = q >= 0 ? q / 16 : -((15 - q) / 16); /* floor(q / 16) */
        const uint32_t p = pow16[q - 16 * a];
        const uint32_t g = a >= 5 ? p << (a - 5) : (p + (1u << (4 - a))) >> (5 - a);
        uint32_t bounded = g < 65535u ? g : 65535u;
        if (mean[j] != 0 && bounded > offset_reach / mean[j]) {
            bounded = offset_reach / mean[j];
        }
        gain[j] = (uint16_t)bounded;
        offset[j] = (int16_t)(-(int32_t)((bounded * mean[j] + 8u) >> 4));
    }
}

uint8_t n3_calibration_fragments(const n3_calibration_t *calibration)
{
    return (uint8_t)((calibration->units + N3_FRAGMENT_UNITS - 1) / N3_FRAGMENT_UNITS);
}

int n3_calibration_build(const n3_calibration_t *calibration, const n3_header_t *header, uint16_t version, uint8_t k,
                         uint8_t *out, size_t out_len, size_t *written)
{
    const uint32_t first = (uint32_t)k * N3_FRAGMENT_UNITS;
    uint32_t count, j;

    if (first >= calibration->units) {
        return N3_ERR_MISSING;
    }
    count = calibration->units - first < N3_FRAGMENT_UNITS ? calibration->units - first : N3_FRAGMENT_UNITS;
    if (out_len < N3_FRAGMENT_HEADER_BYTES + 2u * count) {
        return N3_ERR_BUFFER;
    }
    out[0] = header->sender_id;
    out[1] = header->sender_type;
    out[2] = (uint8_t)(header->sequence & 0xFF);
    out[3] = (uint8_t)(header->sequence >> 8);
    out[4] = 0;
    out[5] = N3_KIND_CALIBRATION;
    out[6] = (uint8_t)(header->trace_id & 0xFF);
    out[7] = (uint8_t)(header->trace_id >> 8);
    out[8] = (uint8_t)(version & 0xFF);
    out[9] = (uint8_t)(version >> 8);
    out[10] = (uint8_t)(first & 0xFF);
    out[11] = (uint8_t)(first >> 8);
    out[12] = (uint8_t)count;
    for (j = 0; j < count; j++) {
        out[N3_FRAGMENT_HEADER_BYTES + j] = calibration->mean[first + j];
        out[N3_FRAGMENT_HEADER_BYTES + count + j] = calibration->spread[first + j];
    }
    *written = N3_FRAGMENT_HEADER_BYTES + 2u * count;
    return N3_OK;
}

int n3_calibration_read(const uint8_t *message, size_t len, n3_header_t *header, uint16_t *version, uint16_t *first,
                        uint8_t *count, const uint8_t **mean, const uint8_t **spread)
{
    if (message == NULL || len < N3_FRAGMENT_HEADER_BYTES || message[5] != N3_KIND_CALIBRATION) {
        return N3_ERR_MESSAGE;
    }
    if (header == NULL || version == NULL || first == NULL || count == NULL || mean == NULL || spread == NULL) {
        return N3_ERR_ARGUMENT;
    }
    *count = message[12];
    if (*count == 0 || *count > N3_FRAGMENT_UNITS || len != N3_FRAGMENT_HEADER_BYTES + 2u * *count ||
        n3_message_check(message, N3_HEADER_BYTES, header) != N3_OK) {
        return N3_ERR_MESSAGE;
    }
    *version = n3_rd16(message + 8);
    *first = n3_rd16(message + 10);
    *mean = message + N3_FRAGMENT_HEADER_BYTES;
    *spread = *mean + *count;
    return N3_OK;
}
