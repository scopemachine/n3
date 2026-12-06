/* The Rhythm Machine of a device and a sender's counters (spec/arithmetic.md, section 16c; spec/protocol.md, section 5;
 * python/n3/rhythm.py). */
#include <string.h>

#include "n3_internal.h"

#define SILENT_MAX 255

uint16_t n3_counters_at(n3_counters_t *counters, const n3_now_t *now)
{
    counters->ticks = now->tick + 1u;
    return (uint16_t)(now->tick & 0xFFFF);
}

uint16_t n3_counters_transmitted(n3_counters_t *counters, int counted)
{
    const uint16_t sequence = counters->sequence++;
    if (counted) {
        counters->sent++;
    }
    return sequence;
}

int n3_rhythm_start(n3_rhythm_t *rhythm, uint8_t device_id, uint8_t heartbeat_ticks, uint8_t period_tenths,
                    const uint8_t *ids, const uint8_t *types, size_t count, uint32_t day_ticks)
{
    size_t k;
    if (rhythm == NULL || ids == NULL || types == NULL || count == 0 || count > N3_MAX_HOSTED || heartbeat_ticks == 0) {
        return N3_ERR_ARGUMENT;
    }
    for (k = 0; k < count; k++) {
        if (ids[k] == device_id || (k > 0 && ids[k] <= ids[k - 1])) {
            return N3_ERR_ARGUMENT;
        }
    }
    memset(rhythm, 0, sizeof *rhythm);
    rhythm->device_id = device_id;
    rhythm->heartbeat_ticks = heartbeat_ticks;
    rhythm->period_tenths = period_tenths;
    rhythm->day_ticks = day_ticks;
    rhythm->count = (uint8_t)count;
    memcpy(rhythm->ids, ids, count);
    memcpy(rhythm->types, types, count);
    return N3_OK;
}

int n3_rhythm_tick(n3_rhythm_t *rhythm, n3_now_t *now)
{
    if (rhythm == NULL || now == NULL) {
        return N3_ERR_ARGUMENT;
    }
    now->night = rhythm->day_ticks != 0 && rhythm->day >= rhythm->day_ticks;
    if (now->night) {
        rhythm->day -= rhythm->day_ticks;
        rhythm->nights++;
    }
    now->tick = rhythm->ticks;
    now->day = rhythm->day;
    now->skipped = rhythm->skipped;
    rhythm->trace = (uint16_t)(rhythm->ticks & 0xFFFF);
    rhythm->ticks++;
    rhythm->day++;
    rhythm->skipped = 0;
    return N3_OK;
}

void n3_rhythm_resume(n3_rhythm_t *rhythm, uint32_t day, uint32_t nights)
{
    rhythm->day = day;
    rhythm->nights = nights;
}

int n3_rhythm_transmitted(n3_rhythm_t *rhythm, uint8_t sender_id)
{
    uint8_t k;
    if (rhythm == NULL) {
        return N3_ERR_ARGUMENT;
    }
    for (k = 0; k < rhythm->count && k < N3_MAX_HOSTED; k++) {
        if (rhythm->ids[k] == sender_id) {
            rhythm->spoke[k] = 1;
            return N3_OK;
        }
    }
    return N3_ERR_MISSING;
}

int n3_rhythm_end_tick(n3_rhythm_t *rhythm)
{
    uint8_t k;
    int due = 0;
    if (rhythm == NULL) {
        return N3_ERR_ARGUMENT;
    }
    for (k = 0; k < rhythm->count && k < N3_MAX_HOSTED; k++) {
        if (rhythm->spoke[k]) {
            rhythm->silent[k] = 0;
        } else if (rhythm->silent[k] < SILENT_MAX) {
            rhythm->silent[k]++;
        }
        rhythm->spoke[k] = 0;
        due |= rhythm->silent[k] >= rhythm->heartbeat_ticks;
    }
    return due;
}

int n3_rhythm_missed(n3_rhythm_t *rhythm, uint32_t n)
{
    uint8_t k;
    int due = 0;
    if (rhythm == NULL || n == 0) {
        return N3_ERR_ARGUMENT;
    }
    rhythm->ticks += n; /* both wrap, as the tick counter does */
    rhythm->missed += n;
    rhythm->day += n;
    rhythm->skipped = 1;
    for (k = 0; k < rhythm->count && k < N3_MAX_HOSTED; k++) {
        rhythm->silent[k] = (uint8_t)(n >= (uint32_t)(SILENT_MAX - rhythm->silent[k]) ? SILENT_MAX : rhythm->silent[k] + n);
        due |= rhythm->silent[k] >= rhythm->heartbeat_ticks;
    }
    return due;
}

int n3_rhythm_heartbeat(n3_rhythm_t *rhythm, const uint8_t *cards, uint8_t *out, size_t out_len, size_t *written)
{
    uint8_t k;
    uint8_t *entry;
    if (rhythm == NULL || cards == NULL || out == NULL || written == NULL || rhythm->count > N3_MAX_HOSTED) {
        return N3_ERR_ARGUMENT;
    }
    if (out_len < N3_HEARTBEAT_BYTES((size_t)rhythm->count)) {
        return N3_ERR_BUFFER;
    }
    out[0] = rhythm->device_id;
    out[1] = N3_SENDER_DEVICE;
    out[2] = (uint8_t)(rhythm->sequence & 0xFF);
    out[3] = (uint8_t)(rhythm->sequence >> 8);
    out[4] = 0; /* reserved */
    out[5] = N3_KIND_HEARTBEAT;
    out[6] = (uint8_t)(rhythm->trace & 0xFF);
    out[7] = (uint8_t)(rhythm->trace >> 8);
    out[N3_HEADER_BYTES] = rhythm->count;
    for (k = 0; k < rhythm->count; k++) {
        entry = out + N3_HEADER_BYTES + 1 + (size_t)k * N3_ENTRY_BYTES;
        entry[0] = rhythm->ids[k];
        entry[1] = rhythm->types[k];
        memcpy(entry + 2, cards + (size_t)k * N3_CARD_BYTES, N3_CARD_BYTES);
        entry[2 + N3_CARD_PERIOD] = rhythm->period_tenths; /* every card carries the device's period */
        rhythm->silent[k] = 0;
    }
    rhythm->sequence++;
    *written = N3_HEARTBEAT_BYTES((size_t)rhythm->count);
    return N3_OK;
}

int n3_heartbeat_check(const uint8_t *message, size_t len, n3_header_t *header, uint8_t *count)
{
    size_t a, b, n;
    if (message == NULL || len <= N3_HEADER_BYTES || message[5] != N3_KIND_HEARTBEAT) {
        return N3_ERR_MESSAGE;
    }
    n = message[N3_HEADER_BYTES];
    if (n == 0 || n > N3_MAX_HOSTED || len != N3_HEARTBEAT_BYTES(n)) {
        return N3_ERR_MESSAGE;
    }
    for (a = 0; a < n; a++) {
        for (b = a + 1; b < n; b++) {
            if (message[N3_HEADER_BYTES + 1 + a * N3_ENTRY_BYTES] == message[N3_HEADER_BYTES + 1 + b * N3_ENTRY_BYTES]) {
                return N3_ERR_MESSAGE; /* a sender listed twice */
            }
        }
    }
    if (header != NULL) {
        header->sender_id = message[0];
        header->node_type = message[1];
        header->sequence = n3_rd16(message + 2);
        header->kind = message[5];
        header->trace_id = n3_rd16(message + 6);
    }
    if (count != NULL) {
        *count = (uint8_t)n;
    }
    return N3_OK;
}
