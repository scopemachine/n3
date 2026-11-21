/* The receiver (spec/arithmetic.md, section 7). */
#include "n3_internal.h"

#define Z_SHIFT 4
#define Z_LIMIT 511
#define SECTION_BYTES 2u

int n3_listener_open(n3_receiver_t *receiver, const uint8_t *bundle, size_t len, uint16_t tag)
{
    n3_cursor_t c;
    const uint8_t *head;
    uint32_t features = 0;
    uint8_t s, g, k;
    int status = n3_open_section(&c, bundle, len, tag);

    if (status != N3_OK) {
        return status;
    }
    head = n3_take(&c, 4, 4);
    if (head == NULL || head[0] == 0 || head[1] == 0) {
        return N3_ERR_BUNDLE;
    }
    if (head[0] > N3_MAX_SENDERS || head[1] > N3_MAX_GROUPS) {
        return N3_ERR_UNSUPPORTED;
    }
    receiver->n_senders = head[0];
    receiver->n_groups = head[1];
    receiver->n_classes = head[2];
    for (g = 0; g < receiver->n_groups; g++) {
        receiver->group_units[g] = 0;
    }
    for (s = 0; s < receiver->n_senders; s++) {
        n3_sender_t *sender = &receiver->senders[s];
        uint8_t other;
        head = n3_take(&c, 4, 2);
        if (head == NULL || head[1] >= receiver->n_groups || n3_rd16(head + 2) == 0) {
            return N3_ERR_BUNDLE;
        }
        sender->id = head[0];
        sender->group = head[1];
        sender->units = n3_rd16(head + 2);
        sender->gain = (const uint16_t *)(const void *)n3_take(&c, 2u * sender->units, 2);
        sender->offset = (const int16_t *)(const void *)n3_take(&c, 2u * sender->units, 4);
        if (sender->gain == NULL || sender->offset == NULL) {
            return N3_ERR_BUNDLE;
        }
        for (other = 0; other < s; other++) {
            if (receiver->senders[other].id == sender->id) {
                return N3_ERR_BUNDLE;
            }
        }
        if (receiver->group_units[sender->group] != 0 && receiver->group_units[sender->group] != sender->units) {
            return N3_ERR_BUNDLE;
        }
        receiver->group_units[sender->group] = sender->units;
    }
    for (g = 0; g < receiver->n_groups; g++) { /* a group may be empty: it has no units */
        receiver->group_start[g] = (uint16_t)features;
        features += receiver->group_units[g];
    }
    if (features > UINT16_MAX) {
        return N3_ERR_UNSUPPORTED;
    }
    receiver->n_features = (uint16_t)features;
    receiver->bias = (const int32_t *)(const void *)n3_take(&c, 4u * receiver->n_classes, 4);
    receiver->weights = (const int8_t *)n3_take(&c, (size_t)features * receiver->n_classes, 4);
    if (receiver->bias == NULL || receiver->weights == NULL) {
        return N3_ERR_BUNDLE;
    }
    for (k = 0; k < receiver->n_classes; k++) { /* section 7: a logit cannot leave int32 */
        if (!n3_bias_fits(receiver->bias[k], (uint32_t)features, 511 * 128)) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

int n3_receiver_open(n3_receiver_t *receiver, const uint8_t *bundle, size_t len)
{
    const int status = n3_listener_open(receiver, bundle, len, N3_TAG_RECEIVER);
    return status == N3_OK && receiver->n_classes == 0 ? N3_ERR_BUNDLE : status;
}

int32_t n3_standardise(uint8_t code, uint16_t gain, int16_t offset)
{
    const int32_t z = ((int32_t)code * gain + offset + (1 << (Z_SHIFT - 1))) >> Z_SHIFT;
    return z > Z_LIMIT ? Z_LIMIT : (z < -Z_LIMIT ? -Z_LIMIT : z);
}

void n3_receiver_begin(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features)
{
    uint16_t j;
    uint8_t g;
    round->heard = 0;
    round->muted = 0;
    for (g = 0; g < N3_MAX_GROUPS; g++) {
        round->present[g] = 0;
    }
    for (j = 0; j < receiver->n_features; j++) {
        features[j] = 0;
    }
}

static const n3_sender_t *find_sender(const n3_receiver_t *receiver, uint8_t id, uint8_t *index)
{
    uint8_t s;
    for (s = 0; s < receiver->n_senders; s++) {
        if (receiver->senders[s].id == id) {
            *index = s;
            return &receiver->senders[s];
        }
    }
    return NULL;
}

/* Walks the columnar and wide-field sections of a checked message. With `into` NULL it only counts the codes;
 * otherwise it adds each code's z to `into`. */
static uint32_t walk_codes(const uint8_t *message, size_t len, const n3_sender_t *sender, int32_t *into)
{
    size_t at = N3_HEADER_BYTES;
    uint32_t n = 0;
    while (at < len) {
        const uint8_t port_id = message[at], units = message[at + 1];
        uint8_t k;
        at += SECTION_BYTES;
        if (port_id == N3_PORT_COLUMNAR || port_id == N3_PORT_WIDE) {
            for (k = 0; into != NULL && k < units; k++) {
                const uint8_t byte = message[at + k / 2];
                const uint8_t code = (k & 1) ? (uint8_t)(byte & 0x0F) : (uint8_t)(byte >> 4);
                into[n + k] += n3_standardise(code, sender->gain[n + k], sender->offset[n + k]);
            }
            n += units;
        }
        at += (units + 1u) / 2u;
    }
    return n;
}

int n3_receiver_hear(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features, const uint8_t *message,
                     size_t len)
{
    n3_header_t header;
    const n3_sender_t *sender;
    uint8_t index = 0;

    if (n3_message_check(message, len, &header) != N3_OK) {
        return N3_ERR_MESSAGE;
    }
    sender = find_sender(receiver, header.sender_id, &index);
    if (header.kind != N3_KIND_PORTS || sender == NULL || ((round->heard | round->muted) & ((uint32_t)1 << index)) ||
        walk_codes(message, len, sender, NULL) != sender->units) {
        return N3_ERR_IGNORED;
    }
    walk_codes(message, len, sender, features + receiver->group_start[sender->group]);
    round->heard |= (uint32_t)1 << index;
    round->present[sender->group]++;
    return N3_OK;
}

/* floor((2 * sum + n) / (2 * n)): the mean, rounding half up. */
static int32_t rounded_mean(int32_t sum, int32_t n)
{
    const int32_t numerator = 2 * sum + n, denominator = 2 * n;
    const int32_t quotient = numerator / denominator;
    return (numerator % denominator != 0 && numerator < 0) ? quotient - 1 : quotient;
}

void n3_receiver_means(const n3_receiver_t *receiver, const n3_round_t *round, int32_t *features)
{
    uint16_t j;
    uint8_t g;
    for (g = 0; g < receiver->n_groups; g++) {
        int32_t *group = features + receiver->group_start[g];
        for (j = 0; j < receiver->group_units[g]; j++) {
            group[j] = round->present[g] ? rounded_mean(group[j], round->present[g]) : 0;
        }
    }
}

int n3_receiver_decide(const n3_receiver_t *receiver, const n3_round_t *round, int32_t *features, int32_t *logits)
{
    uint16_t j;
    uint8_t c, best = 0;

    n3_receiver_means(receiver, round, features);
    for (c = 0; c < receiver->n_classes; c++) {
        logits[c] = receiver->bias[c];
    }
    for (j = 0; j < receiver->n_features; j++) {
        const int8_t *weights = receiver->weights + (size_t)j * receiver->n_classes;
        for (c = 0; c < receiver->n_classes; c++) {
            logits[c] += weights[c] * features[j];
        }
    }
    for (c = 1; c < receiver->n_classes; c++) {
        if (logits[c] > logits[best]) {
            best = c;
        }
    }
    return best;
}
