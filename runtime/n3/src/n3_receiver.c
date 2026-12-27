/* The receiver (spec/arithmetic.md, section 7). Senders are read from the bundle section in place: the
 * section holds each sender's header and its gain and offset tables in turn, so the sender at an index is
 * found by walking down to it (every walk bounded by the section's own counts, section 7's checks). */
#include <string.h>

#include "n3_internal.h"

#define Z_SHIFT 4
#define Z_LIMIT 511
#define SECTION_BYTES 2u

/* A walk down the section's senders, in order. */
typedef struct {
    n3_cursor_t c;
    uint8_t left, n_groups;
} walk_t;

static void walk_begin(const n3_receiver_t *receiver, walk_t *w)
{
    w->c.data = receiver->section;
    w->c.len = receiver->section_len;
    w->c.at = 4;
    w->left = receiver->n_senders;
    w->n_groups = receiver->n_groups;
}

/* The next sender, its gain and offset tables read in place; N3_ERR_BUNDLE past the last or on a damaged section. */
static int walk_next(walk_t *w, n3_sender_t *sender)
{
    const uint8_t *head;
    if (w->left == 0) {
        return N3_ERR_BUNDLE;
    }
    w->left--;
    head = n3_take(&w->c, SECTION_BYTES + 2u, 2);
    if (head == NULL || head[1] >= w->n_groups || n3_rd16(head + 2) == 0) {
        return N3_ERR_BUNDLE;
    }
    sender->id = head[0];
    sender->group = head[1];
    sender->units = n3_rd16(head + 2);
    sender->gain = (const uint16_t *)(const void *)n3_take(&w->c, 2u * sender->units, 2);
    sender->offset = (const int16_t *)(const void *)n3_take(&w->c, 2u * sender->units, 4);
    return sender->gain != NULL && sender->offset != NULL ? N3_OK : N3_ERR_BUNDLE;
}

static int sender_at(const n3_receiver_t *receiver, uint8_t index, n3_sender_t *sender)
{
    walk_t w;
    uint32_t s;
    walk_begin(receiver, &w);
    for (s = 0; s <= index; s++) {
        if (walk_next(&w, sender) != N3_OK) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

int n3_receiver_sender(const n3_receiver_t *receiver, uint8_t index, n3_sender_t *sender)
{
    if (receiver == NULL || sender == NULL || index >= receiver->n_senders) {
        return N3_ERR_ARGUMENT;
    }
    return sender_at(receiver, index, sender);
}

static int seen(const uint8_t *bits, uint8_t index)
{
    return (bits[index >> 3] >> (index & 7u)) & 1u;
}

static void mark(uint8_t *bits, uint8_t index)
{
    bits[index >> 3] = (uint8_t)(bits[index >> 3] | (1u << (index & 7u)));
}

/* In one walk: the units of group `group` (0 for an empty one) and where it starts among the features, the units
 * of the groups before it (each group's senders have alike units: open refuses a section where they differ). */
static int group_layout(const n3_receiver_t *receiver, uint8_t group, uint16_t *units, uint16_t *start)
{
    uint8_t counted[32] = {0};
    uint32_t before = 0, s;
    n3_sender_t sender;
    walk_t w;
    walk_begin(receiver, &w);
    *units = 0;
    for (s = 0; s < receiver->n_senders; s++) {
        if (walk_next(&w, &sender) != N3_OK) {
            return N3_ERR_BUNDLE;
        }
        if (sender.group == group) {
            *units = sender.units;
        } else if (sender.group < group && !seen(counted, sender.group)) {
            mark(counted, sender.group);
            before += sender.units;
        }
    }
    *start = (uint16_t)before;
    return N3_OK;
}

static int group_units_scan(const n3_receiver_t *receiver, uint8_t group, uint16_t *units)
{
    uint16_t start;
    return group_layout(receiver, group, units, &start);
}

int n3_receiver_group_units(const n3_receiver_t *receiver, uint8_t group, uint16_t *units)
{
    if (receiver == NULL || units == NULL || group >= receiver->n_groups) {
        return N3_ERR_ARGUMENT;
    }
    return group_units_scan(receiver, group, units);
}

int n3_receiver_group_start(const n3_receiver_t *receiver, uint8_t group, uint16_t *start)
{
    uint16_t units;
    if (receiver == NULL || start == NULL || group >= receiver->n_groups) {
        return N3_ERR_ARGUMENT;
    }
    return group_layout(receiver, group, &units, start);
}

/* Each sender's id once, and the senders of a group with alike units; the features (every group's units) and the
 * cursor past the last sender's tables, where the bias and readout follow. */
static int check_senders(const n3_receiver_t *receiver, uint32_t *features, n3_cursor_t *tail)
{
    uint8_t ids[32] = {0}, groups[32] = {0};
    uint32_t s;
    n3_sender_t sender;
    walk_t w;
    walk_begin(receiver, &w);
    *features = 0;
    for (s = 0; s < receiver->n_senders; s++) {
        uint16_t units;
        if (walk_next(&w, &sender) != N3_OK || seen(ids, sender.id)) {
            return N3_ERR_BUNDLE;
        }
        mark(ids, sender.id);
        if (seen(groups, sender.group)) {
            if (group_units_scan(receiver, sender.group, &units) != N3_OK || units != sender.units) {
                return N3_ERR_BUNDLE;
            }
        } else {
            mark(groups, sender.group);
            *features += sender.units;
        }
    }
    *tail = w.c;
    return N3_OK;
}

int n3_listener_open(n3_receiver_t *receiver, const uint8_t *bundle, size_t len, uint16_t tag)
{
    n3_cursor_t c;
    const uint8_t *head;
    uint32_t features = 0;
    int status = n3_open_section(&c, bundle, len, tag);

    if (status != N3_OK) {
        return status;
    }
    head = n3_take(&c, 4, 4);
    if (head == NULL || head[0] == 0 || head[1] == 0) {
        return N3_ERR_BUNDLE;
    }
    memset(receiver, 0, sizeof *receiver);
    receiver->n_senders = head[0];
    receiver->n_groups = head[1];
    receiver->n_classes = head[2];
    receiver->section = c.data;
    receiver->section_len = c.len;
    {
        n3_cursor_t tail;
        const uint8_t *bias, *weights;
        uint8_t k;
        if (check_senders(receiver, &features, &tail) != N3_OK) {
            return N3_ERR_BUNDLE;
        }
        if (features > UINT16_MAX) {
            return N3_ERR_UNSUPPORTED;
        }
        receiver->n_features = (uint16_t)features;
        bias = n3_take(&tail, 4u * receiver->n_classes, 4);
        weights = n3_take(&tail, (size_t)features * receiver->n_classes, 4);
        if (bias == NULL || weights == NULL) {
            return N3_ERR_BUNDLE;
        }
        for (k = 0; k < receiver->n_classes; k++) { /* section 7: a logit cannot leave int32 */
            if (!n3_bias_fits(((const int32_t *)(const void *)bias)[k], (uint32_t)features, 511 * 128)) {
                return N3_ERR_BUNDLE;
            }
        }
        receiver->bias = (const int32_t *)(const void *)bias;
        receiver->weights = (const int8_t *)weights;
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

size_t n3_round_bytes(const n3_receiver_t *receiver)
{
    if (receiver == NULL || receiver->n_senders == 0) {
        return 0;
    }
    return ((size_t)(receiver->n_senders + 7u) / 8u + receiver->n_groups + 7u) & ~(size_t)7u;
}

int n3_receiver_begin(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features, void *memory,
                      size_t bytes)
{
    uint16_t j;
    if (receiver == NULL || round == NULL || features == NULL || memory == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!n3_aligned8(memory)) {
        return N3_ERR_ARGUMENT;
    }
    if (bytes < n3_round_bytes(receiver)) {
        return N3_ERR_BUFFER;
    }
    round->heard = memory;
    round->present = round->heard + (receiver->n_senders + 7u) / 8u;
    round->muted = NULL;
    memset(round->heard, 0, (receiver->n_senders + 7u) / 8u);
    memset(round->present, 0, receiver->n_groups);
    for (j = 0; j < receiver->n_features; j++) {
        features[j] = 0;
    }
    return N3_OK;
}

static int bit(const uint8_t *bits, uint8_t index)
{
    return bits == NULL ? 0 : (bits[index >> 3] >> (index & 7u)) & 1u;
}

/* 1 when the receiver has a sender with this id, read into `out` with its index; 0 otherwise. */
static int find_sender(const n3_receiver_t *receiver, uint8_t id, n3_sender_t *out, uint8_t *index)
{
    uint32_t s;
    walk_t w;
    walk_begin(receiver, &w);
    for (s = 0; s < receiver->n_senders; s++) {
        if (walk_next(&w, out) != N3_OK) {
            return 0;
        }
        if (out->id == id) {
            *index = (uint8_t)s;
            return 1;
        }
    }
    return 0;
}

/* Walks the columnar and wide-field sections of a checked message. With `into` NULL it only counts the codes
 * (no sender needed); otherwise it adds each code's z to `into`. */
static uint32_t walk_codes(const uint8_t *message, size_t len, const n3_sender_t *sender, int32_t *into)
{
    size_t at = N3_HEADER_BYTES;
    uint32_t n = 0;
    while (at < len) {
        const uint8_t port_id = message[at], units = message[at + 1];
        uint8_t k;
        at += SECTION_BYTES;
        if (n3_is_port(port_id)) {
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

/* The sender `id` counted into the round, with where its group's features start: N3_ERR_IGNORED for one the receiver does
 * not have with `units` units, and for one already in the round or muted. */
static int join_round(const n3_receiver_t *receiver, n3_round_t *round, uint8_t id, uint32_t units, n3_sender_t *sender,
                      uint16_t *start)
{
    uint8_t index = 0;
    if (!find_sender(receiver, id, sender, &index) || bit(round->heard, index) || bit(round->muted, index) ||
        units != sender->units) {
        return N3_ERR_IGNORED;
    }
    if (n3_receiver_group_start(receiver, sender->group, start) != N3_OK) {
        return N3_ERR_BUNDLE;
    }
    mark(round->heard, index);
    round->present[sender->group]++;
    return N3_OK;
}

int n3_receiver_hear(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features, const uint8_t *message,
                     size_t len)
{
    n3_header_t header;
    n3_sender_t sender;
    uint16_t start;
    int status;

    if (n3_message_check(message, len, &header) != N3_OK) {
        return N3_ERR_MESSAGE;
    }
    if (header.kind != N3_KIND_PORTS) {
        return N3_ERR_IGNORED;
    }
    status = join_round(receiver, round, header.sender_id, walk_codes(message, len, NULL, NULL), &sender, &start);
    if (status == N3_OK) {
        walk_codes(message, len, &sender, features + start);
    }
    return status;
}

int n3_receiver_read(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features, const n3_node_codes_t *own)
{
    n3_sender_t sender;
    uint16_t start, j;
    const int status = own->codes == NULL ? N3_ERR_IGNORED
                                          : join_round(receiver, round, own->sender_id, own->units, &sender, &start);
    for (j = 0; status == N3_OK && j < own->units; j++) {
        features[start + j] += n3_standardise(own->codes[j], sender.gain[j], sender.offset[j]);
    }
    return status;
}

/* floor((2 * sum + n) / (2 * n)): the mean, rounding half up. */
static int32_t rounded_mean(int32_t sum, int32_t n)
{
    const int32_t numerator = 2 * sum + n, denominator = 2 * n;
    const int32_t quotient = numerator / denominator;
    return (numerator % denominator != 0 && numerator < 0) ? quotient - 1 : quotient;
}

int n3_receiver_means(const n3_receiver_t *receiver, const n3_round_t *round, int32_t *features)
{
    uint16_t j;
    uint8_t g;
    if (receiver == NULL || round == NULL || features == NULL || round->heard == NULL || round->present == NULL) {
        return N3_ERR_ARGUMENT;
    }
    for (g = 0; g < receiver->n_groups; g++) {
        uint16_t units_g, start;
        if (group_layout(receiver, g, &units_g, &start) != N3_OK) {
            return N3_ERR_BUNDLE;
        }
        for (j = 0; j < units_g; j++) {
            features[start + j] = round->present[g] ? rounded_mean(features[start + j], round->present[g]) : 0;
        }
    }
    return N3_OK;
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
