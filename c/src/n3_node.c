/* A node and its tick (spec/arithmetic.md, sections 9, 11, 14 and 16). */
#include <string.h>

#include "n3_internal.h"

#define Z_LIMIT 511

/* --- opening -------------------------------------------------------------------------------------------- */

static int open_policy(n3_node_t *node, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status = n3_open_section(&c, bundle, len, N3_TAG_POLICY);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 12, 4);
    if (f == NULL || f[2] == 0) {
        return N3_ERR_BUNDLE;
    }
    node->sender_id = f[0];
    node->node_type = f[1];
    node->heartbeat_ticks = f[2];
    node->period_tenths = f[3];
    node->change_threshold = n3_rd32(f + 4);
    node->core_version = n3_rd16(f + 8);
    node->shadow_version = n3_rd16(f + 10);
    return N3_OK;
}

/* Means lie within the range of z, so differences from them cannot overflow the sums that follow. */
static int means_in_range(const int16_t *mean, uint16_t units)
{
    uint16_t j;
    for (j = 0; mean != NULL && j < units; j++) {
        if (mean[j] < -Z_LIMIT || mean[j] > Z_LIMIT) {
            return 0;
        }
    }
    return mean != NULL;
}

static int open_novelty(n3_novelty_t *novelty, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status = n3_open_section(&c, bundle, len, N3_TAG_NOVELTY);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[0] == 0) {
        return N3_ERR_BUNDLE;
    }
    if (f[0] > N3_MAX_DIMS) {
        return N3_ERR_UNSUPPORTED;
    }
    novelty->dims = f[0];
    novelty->units = n3_rd16(f + 2);
    novelty->mean = (const int16_t *)(const void *)n3_take(&c, 2u * novelty->units, 4);
    novelty->basis = (const int8_t *)n3_take(&c, (size_t)novelty->dims * novelty->units, 4);
    return means_in_range(novelty->mean, novelty->units) && novelty->basis != NULL ? N3_OK : N3_ERR_BUNDLE;
}

static int open_projection(n3_projection_t *projection, n3_cursor_t *c)
{
    const uint8_t *f = n3_take(c, 8, 4);
    if (f == NULL || f[0] == 0) {
        return N3_ERR_BUNDLE;
    }
    projection->dims = f[0];
    projection->shift = (int8_t)f[1];
    projection->units = n3_rd16(f + 2);
    projection->mult = (int32_t)n3_rd32(f + 4);
    /* 252 x 1022 x 127 < 2^25: a left shift of up to 6 keeps the product within int32. */
    if (projection->dims > N3_MAX_DIMS || projection->units > N3_MAX_UNITS || projection->shift > 6) {
        return N3_ERR_UNSUPPORTED;
    }
    projection->mean = (const int16_t *)(const void *)n3_take(c, 2u * projection->units, 4);
    projection->matrix = (const int8_t *)n3_take(c, (size_t)projection->units * projection->dims, 4);
    return means_in_range(projection->mean, projection->units) && projection->matrix != NULL &&
                   projection->mult >= 0 && projection->shift >= -31
               ? N3_OK
               : N3_ERR_BUNDLE;
}

static int open_projections(n3_node_t *node, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status = n3_open_section(&c, bundle, len, N3_TAG_PROJECTIONS);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[0] != 2) {
        return N3_ERR_BUNDLE;
    }
    status = open_projection(&node->own, &c);
    return status != N3_OK ? status : open_projection(&node->partner, &c);
}

static int open_alarms(n3_node_t *node, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    uint8_t i;
    int status = n3_open_section(&c, bundle, len, N3_TAG_ALARMS);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[0] != 3) {
        return N3_ERR_BUNDLE;
    }
    for (i = 0; i < 3; i++) {
        n3_alarm_params_t *p = &node->alarms[i];
        f = n3_take(&c, 8, 4);
        if (f == NULL || f[0] > 31 || f[1] == 0 || f[1] > N3_MAX_WINDOW || f[2] == 0 || n3_rd16(f + 4) == 0) {
            return N3_ERR_BUNDLE;
        }
        p->shift = f[0];
        p->window = f[1];
        p->hold = f[2];
        p->k_sd = f[3];
        p->calibrate = n3_rd16(f + 4);
        p->n_levels = f[6];
        p->levels = (const uint32_t *)(const void *)n3_take(&c, 8u * p->n_levels, 4);
        if (p->levels == NULL) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

static int open_canaries(n3_node_t *node, const uint8_t *bundle, size_t len)
{
    n3_canaries_t *canaries = &node->canaries;
    n3_cursor_t c;
    const uint8_t *f;
    int status = n3_open_section(&c, bundle, len, N3_TAG_CANARIES);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[0] == 0 || f[1] != node->head.n_classes) {
        return N3_ERR_BUNDLE;
    }
    canaries->count = f[0];
    canaries->n_classes = f[1];
    canaries->threshold = f[2];
    canaries->input_bytes = (uint32_t)node->core.in_h * node->core.in_w * node->core.in_c;
    canaries->inputs = n3_take(&c, (size_t)canaries->count * canaries->input_bytes, 4);
    canaries->recorded = n3_take(&c, (size_t)canaries->count * canaries->n_classes, 4);
    return canaries->inputs != NULL && canaries->recorded != NULL ? N3_OK : N3_ERR_BUNDLE;
}

/* An optional section: sets *has and turns "missing" into success. */
static int optional(int status, uint8_t *has)
{
    *has = status == N3_OK;
    return status == N3_ERR_MISSING ? N3_OK : status;
}

static int same_shape(const n3_core_t *a, const n3_core_t *b)
{
    return a->in_h == b->in_h && a->in_w == b->in_w && a->in_c == b->in_c && a->columnar_units == b->columnar_units &&
           a->wide_units == b->wide_units;
}

static int parts_fit_together(const n3_node_t *node)
{
    const n3_receiver_t *peers = &node->peers;
    if (node->ports.units != node->units || node->novelty.units != node->units ||
        node->head.units != node->core.columnar_units ||
        node->core.columnar_units + node->core.wide_units != node->units) {
        return 0;
    }
    if (node->has_shadow && !same_shape(&node->core, &node->shadow)) {
        return 0;
    }
    if (node->has_peers && (peers->n_groups > 2 || (peers->group_units[0] != 0 && peers->group_units[0] != node->units))) {
        return 0;
    }
    if (node->has_projections &&
        (!node->has_peers || peers->n_groups != 2 || node->partner.units != peers->group_units[1] ||
         node->own.units != node->units || node->own.dims != node->partner.dims)) {
        return 0;
    }
    return 1;
}

int n3_node_open(n3_node_t *node, const uint8_t *bundle, size_t len)
{
    int status;

    memset(node, 0, sizeof *node);
    if ((status = n3_core_open(&node->core, bundle, len, N3_TAG_CORE)) != N3_OK ||
        (status = n3_ports_open(&node->ports, bundle, len)) != N3_OK ||
        (status = n3_head_open(&node->head, bundle, len)) != N3_OK ||
        (status = open_policy(node, bundle, len)) != N3_OK ||
        (status = n3_calibration_open(&node->calibration, bundle, len)) != N3_OK ||
        (status = open_novelty(&node->novelty, bundle, len)) != N3_OK ||
        (status = open_alarms(node, bundle, len)) != N3_OK ||
        (status = optional(n3_core_open(&node->shadow, bundle, len, N3_TAG_SHADOW), &node->has_shadow)) != N3_OK ||
        (status = optional(n3_listener_open(&node->peers, bundle, len, N3_TAG_PEERS), &node->has_peers)) != N3_OK ||
        (status = optional(open_projections(node, bundle, len), &node->has_projections)) != N3_OK ||
        (status = optional(open_canaries(node, bundle, len), &node->has_canaries)) != N3_OK) {
        return status;
    }
    node->units = node->calibration.units;
    if (node->units > N3_MAX_UNITS || node->core.wide_units > N3_MAX_WIDE ||
        (node->has_peers && node->peers.n_features > 2 * N3_MAX_UNITS)) {
        return N3_ERR_UNSUPPORTED;
    }
    if (!parts_fit_together(node)) {
        return N3_ERR_BUNDLE;
    }
    n3_calibration_table(node->calibration.mean, node->calibration.spread, node->units, node->gain, node->offset);
    node->scratch_bytes = node->core.scratch_bytes;
    if (node->has_shadow && node->shadow.scratch_bytes > node->scratch_bytes) {
        node->scratch_bytes = node->shadow.scratch_bytes;
    }
    return N3_OK;
}

void n3_node_start(const n3_node_t *node, n3_node_state_t *state)
{
    uint8_t i;
    memset(state, 0, sizeof *state);
    n3_rhythm_start(&state->rhythm, node->heartbeat_ticks);
    for (i = 0; i < 3; i++) {
        n3_alarm_rebase(&state->alarms[i], &node->alarms[i], node->alarms[i].n_levels ? 0 : -1);
    }
}

/* --- maintenance -------------------------------------------------------------------------------------------- */

static const n3_core_t *active_core(const n3_node_t *node, const n3_node_state_t *state)
{
    return state->on_shadow ? &node->shadow : &node->core;
}

int n3_node_rollback(const n3_node_t *node, n3_node_state_t *state)
{
    if (!node->has_shadow) {
        return N3_ERR_MISSING;
    }
    state->on_shadow = 1;
    return N3_OK;
}

int n3_node_check_canaries(const n3_node_t *node, n3_node_state_t *state, uint8_t *scratch, size_t scratch_len)
{
    const n3_canaries_t *canaries = &node->canaries;
    uint8_t now[N3_MAX_CLASSES], confidence;
    int32_t wide[N3_MAX_WIDE];
    const uint8_t *columnar;
    uint32_t distance = 0, drift;
    uint8_t i, c;

    if (!node->has_canaries) {
        return N3_ERR_MISSING;
    }
    for (i = 0; i < canaries->count; i++) {
        const uint8_t *recorded = canaries->recorded + (size_t)i * canaries->n_classes;
        const int status = n3_core_run(active_core(node, state), canaries->inputs + (size_t)i * canaries->input_bytes,
                                       scratch, scratch_len, &columnar, wide);
        if (status != N3_OK) {
            return status;
        }
        (void)n3_head_read(&node->head, columnar, now, &confidence);
        for (c = 0; c < canaries->n_classes; c++) {
            distance += (uint32_t)(now[c] > recorded[c] ? now[c] - recorded[c] : recorded[c] - now[c]);
        }
    }
    drift = (distance + canaries->count) / (2u * canaries->count);
    state->canary_drift = (uint8_t)(drift < 255u ? drift : 255u);
    state->canary_alarm = state->canary_drift > canaries->threshold;
    return state->canary_drift;
}

int n3_node_mute(const n3_node_t *node, n3_node_state_t *state, uint8_t sender_id)
{
    const n3_receiver_t *peers = &node->peers;
    uint8_t s, index = 0, found = 0, rank = 0, out = 0;

    for (s = 0; node->has_peers && s < peers->n_senders; s++) {
        if (peers->senders[s].id == sender_id) {
            index = s;
            found = 1;
        }
    }
    if (!found) {
        return N3_ERR_MISSING;
    }
    if (state->muted & ((uint32_t)1 << index)) {
        return N3_OK;
    }
    state->muted |= (uint32_t)1 << index;
    if (peers->senders[index].group != 0) {
        return N3_OK;
    }
    for (s = 0; s < peers->n_senders; s++) { /* its place among the peers of the node's kind, and how many are out */
        if (peers->senders[s].group == 0) {
            rank = (uint8_t)(rank + (s <= index));
            out = (uint8_t)(out + ((state->muted >> s) & 1u));
        }
    }
    n3_alarm_rebase(&state->alarms[N3_ALARM_PEER], &node->alarms[N3_ALARM_PEER], out == 1 ? rank : -1);
    return N3_OK;
}

int n3_node_publish(const n3_node_t *node, n3_node_state_t *state, uint8_t k, uint8_t *out, size_t out_len,
                    size_t *written)
{
    n3_header_t header;
    int status;

    header.sender_id = node->sender_id;
    header.node_type = node->node_type;
    header.sequence = state->rhythm.sequence;
    header.confidence = 0;
    header.kind = N3_KIND_CALIBRATION;
    header.trace_id = (uint16_t)(state->rhythm.ticks & 0xFFFF);
    status = n3_calibration_build(&node->calibration, &header, state->on_shadow ? node->shadow_version : node->core_version,
                                  k, out, out_len, written);
    if (status == N3_OK) {
        (void)n3_rhythm_transmitted(&state->rhythm, 0);
    }
    return status;
}

/* --- the tick ---------------------------------------------------------------------------------------------------- */

void n3_node_card(const n3_node_t *node, const n3_node_state_t *state, uint8_t card[N3_CARD_BYTES])
{
    const uint16_t version = state->on_shadow ? node->shadow_version : node->core_version;
    const n3_alarm_t *alarms = state->alarms;
    uint8_t i;

    card[0] = (uint8_t)(version & 0xFF);
    card[1] = (uint8_t)(version >> 8);
    card[2] = (uint8_t)(node->shadow_version & 0xFF);
    card[3] = (uint8_t)(node->shadow_version >> 8);
    for (i = 0; i < 4; i++) {
        card[4 + i] = (uint8_t)((state->rhythm.ticks >> (8 * i)) & 0xFF);
    }
    card[8] = (uint8_t)(state->rhythm.messages_sent & 0xFF);
    card[9] = (uint8_t)(state->rhythm.messages_sent >> 8);
    card[10] = state->canary_drift;
    card[11] = (uint8_t)((n3_alarm_active(&alarms[N3_ALARM_NOVELTY]) ? N3_FLAG_NOVELTY : 0) |
                         (n3_alarm_active(&alarms[N3_ALARM_PEER]) ? N3_FLAG_PEER : 0) |
                         (n3_alarm_active(&alarms[N3_ALARM_CROSS]) ? N3_FLAG_CROSS : 0) |
                         (state->canary_alarm ? N3_FLAG_CANARY : 0) | (state->on_shadow ? N3_FLAG_SHADOW : 0) |
                         (alarms[N3_ALARM_NOVELTY].calibrated ? 0 : N3_FLAG_CALIBRATING));
    card[12] = node->period_tenths;
    for (i = 0; i < 3; i++) {
        card[13 + i] = n3_alarm_health(&alarms[i]);
    }
}

static void update_alarm(const n3_node_t *node, n3_node_state_t *state, int which, uint32_t score, n3_report_t *report)
{
    if (n3_alarm_update(&state->alarms[which], &node->alarms[which], score)) {
        report->fired |= (uint8_t)(1u << which);
    }
}

/* Step 5: the messages heard this tick, then peer deviation and cross-modal distance where they have a value. */
static void listen(const n3_node_t *node, n3_node_state_t *state, const uint8_t *const *heard, const size_t *heard_len,
                   size_t n_heard, n3_report_t *report)
{
    const n3_receiver_t *peers = &node->peers;
    n3_round_t round;
    size_t i;
    uint16_t j;
    uint8_t k;

    n3_receiver_begin(peers, &round, state->features);
    round.muted = state->muted;
    for (i = 0; i < n_heard; i++) {
        (void)n3_receiver_hear(peers, &round, state->features, heard[i], heard_len[i]); /* what is unusable is skipped */
    }
    n3_receiver_means(peers, &round, state->features);
    if (peers->group_units[0] != 0 && round.present[0] != 0) {
        uint32_t deviation = 0;
        for (j = 0; j < node->units; j++) {
            const int32_t diff = state->z[j] - state->features[j];
            deviation += (uint32_t)(diff * diff);
        }
        report->peer_deviation = deviation;
        report->valid |= N3_VALID_PEER;
        update_alarm(node, state, N3_ALARM_PEER, deviation, report);
    }
    if (node->has_projections && round.present[1] != 0) {
        int32_t own[N3_MAX_DIMS], partner[N3_MAX_DIMS];
        uint32_t distance = 0;
        for (j = 0; j < node->partner.units; j++) {
            state->partner_z[j] = (int16_t)state->features[peers->group_start[1] + j];
        }
        n3_project(&node->own, state->z, own);
        n3_project(&node->partner, state->partner_z, partner);
        for (k = 0; k < node->own.dims; k++) {
            const int32_t diff = own[k] - partner[k];
            distance += (uint32_t)(diff * diff);
        }
        report->cross_distance = distance;
        report->valid |= N3_VALID_CROSS;
        update_alarm(node, state, N3_ALARM_CROSS, distance, report);
    }
}

static uint32_t squared_change(const n3_node_t *node, const n3_node_state_t *state)
{
    uint32_t change = 0;
    uint16_t j;
    for (j = 0; j < node->units; j++) {
        const int32_t diff = state->z[j] - state->z_sent[j];
        change += (uint32_t)(diff * diff);
    }
    return change;
}

/* Step 6: a ports message on change or surprise, a heartbeat when the Rhythm Machine says one is due, or nothing. */
static int transmit(const n3_node_t *node, n3_node_state_t *state, uint16_t trace, uint8_t *out, size_t out_len,
                    size_t *written, n3_report_t *report)
{
    n3_header_t header;

    header.sender_id = node->sender_id;
    header.node_type = node->node_type;
    header.confidence = report->confidence;
    header.trace_id = trace;
    *written = 0;
    report->sent = 0;
    if (!state->started || squared_change(node, state) > node->change_threshold || report->cls != state->class_sent) {
        header.kind = N3_KIND_PORTS;
        header.sequence = n3_rhythm_transmitted(&state->rhythm, 1);
        memcpy(state->z_sent, state->z, sizeof state->z_sent);
        state->class_sent = report->cls;
        state->started = 1;
        report->sent = N3_KIND_PORTS;
        return n3_message_build(&node->ports, &header, state->codes, out, out_len, written);
    }
    if (n3_rhythm_stayed_silent(&state->rhythm)) {
        n3_ports_t none;
        none.n_ports = 0;
        none.units = 0;
        header.kind = N3_KIND_HEARTBEAT;
        header.sequence = n3_rhythm_transmitted(&state->rhythm, 0);
        report->sent = N3_KIND_HEARTBEAT;
        (void)n3_message_build(&none, &header, NULL, out, out_len, written); /* the header alone */
        n3_node_card(node, state, out + N3_HEADER_BYTES);
        *written = N3_HEARTBEAT_BYTES;
    }
    return N3_OK;
}

int n3_node_step(const n3_node_t *node, n3_node_state_t *state, const uint8_t *input, const uint8_t *const *heard,
                 const size_t *heard_len, size_t n_heard, uint8_t *scratch, size_t scratch_len, uint8_t *out,
                 size_t out_len, size_t *written, n3_report_t *report)
{
    const n3_core_t *core = active_core(node, state);
    const uint8_t *columnar;
    uint16_t trace;
    int32_t wide[N3_MAX_WIDE];
    uint16_t j;
    int status;

    if (scratch_len < node->scratch_bytes || out_len < n3_message_size(&node->ports) || out_len < N3_HEARTBEAT_BYTES) {
        return N3_ERR_BUFFER;
    }
    status = n3_core_run(core, input, scratch, scratch_len, &columnar, wide);
    if (status == N3_OK) {
        status = n3_ports_encode(&node->ports, columnar, core->columnar_units, wide, core->wide_units, state->codes,
                                 sizeof state->codes);
    }
    if (status != N3_OK) {
        return status;
    }
    trace = n3_rhythm_tick(&state->rhythm);
    for (j = 0; j < node->units; j++) {
        state->z[j] = (int16_t)n3_standardise(state->codes[j], node->gain[j], node->offset[j]);
    }
    memset(report, 0, sizeof *report);
    report->cls = (uint8_t)n3_head_read(&node->head, columnar, NULL, &report->confidence);
    report->novelty = n3_novelty(&node->novelty, state->z);
    update_alarm(node, state, N3_ALARM_NOVELTY, report->novelty, report);
    if (node->has_peers) {
        listen(node, state, heard, heard_len, n_heard, report);
    }
    status = transmit(node, state, trace, out, out_len, written, report);
    n3_node_card(node, state, report->card);
    return status;
}
