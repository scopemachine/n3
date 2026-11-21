/* A resolver and its tick (spec/arithmetic.md, section 16b; python/n3/resolver.py). */
#include <string.h>

#include "n3_internal.h"

#define STATE_MARK 0x6E33D3C1u /* as for a node: a blank or random state is unlikely to hold it */

int n3_resolver_open(n3_resolver_t *resolver, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status;

    if (resolver == NULL || bundle == NULL) {
        return N3_ERR_ARGUMENT;
    }
    memset(resolver, 0, sizeof *resolver);
    if ((status = n3_receiver_open(&resolver->receiver, bundle, len)) != N3_OK ||
        (status = n3_open_section(&c, bundle, len, N3_TAG_RESOLVER)) != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[2] == 0) {
        return N3_ERR_BUNDLE;
    }
    resolver->sender_id = f[0];
    resolver->task = f[1];
    resolver->heartbeat_ticks = f[2];
    resolver->period_tenths = f[3];
    if (resolver->receiver.n_senders > N3_MAX_KEPT || resolver->receiver.n_classes > N3_MAX_CLASSES ||
        resolver->receiver.n_features > 2 * N3_MAX_UNITS) {
        return N3_ERR_UNSUPPORTED;
    }
    return N3_OK;
}

void n3_resolver_start(const n3_resolver_t *resolver, n3_resolver_state_t *state)
{
    if (resolver == NULL || state == NULL) {
        return;
    }
    memset(state, 0, sizeof *state);
    state->decision = N3_NO_DECISION;
    state->mark = STATE_MARK;
}

static int usable(const n3_resolver_t *resolver, const n3_resolver_state_t *state)
{
    if (resolver == NULL || state == NULL) {
        return N3_ERR_ARGUMENT;
    }
    return state->mark == STATE_MARK ? N3_OK : N3_ERR_STATE;
}

static uint8_t sender_index(const n3_receiver_t *receiver, uint8_t sender_id)
{
    uint8_t i;
    for (i = 0; i < receiver->n_senders && receiver->senders[i].id != sender_id; i++) {
    }
    return i < receiver->n_senders ? i : N3_MAX_SENDERS;
}

static int set_muted(const n3_resolver_t *resolver, n3_resolver_state_t *state, uint8_t sender_id, int muted)
{
    uint8_t index;
    int status = usable(resolver, state);
    if (status != N3_OK) {
        return status;
    }
    index = sender_index(&resolver->receiver, sender_id);
    if (index >= N3_MAX_SENDERS) {
        return N3_ERR_MISSING;
    }
    if (muted) {
        state->muted |= (uint32_t)1 << index;
    } else {
        state->muted &= ~((uint32_t)1 << index);
    }
    return N3_OK;
}

int n3_resolver_mute(const n3_resolver_t *resolver, n3_resolver_state_t *state, uint8_t sender_id)
{
    return set_muted(resolver, state, sender_id, 1);
}

int n3_resolver_unmute(const n3_resolver_t *resolver, n3_resolver_state_t *state, uint8_t sender_id)
{
    return set_muted(resolver, state, sender_id, 0);
}

void n3_resolver_card(const n3_resolver_t *resolver, const n3_resolver_state_t *state, uint8_t card[N3_CARD_BYTES])
{
    uint8_t i;
    if (resolver == NULL || state == NULL || card == NULL) {
        return;
    }
    memset(card, 0, N3_CARD_BYTES);
    card[0] = resolver->task;
    card[1] = state->decision;
    card[2] = state->active ? N3_ROLE_ACTIVE : 0;
    card[3] = state->used;
    for (i = 0; i < 4; i++) {
        card[4 + i] = (uint8_t)((state->counters.ticks >> (8 * i)) & 0xFF);
    }
    card[8] = (uint8_t)(state->counters.sent & 0xFF);
    card[9] = (uint8_t)(state->counters.sent >> 8);
    card[N3_CARD_PERIOD] = resolver->period_tenths;
}

/* --- the tick ---------------------------------------------------------------------------------------------------- */

static int fresh(const n3_resolver_t *resolver, const n3_resolver_state_t *state, uint32_t heard_at)
{
    return heard_at != 0 && state->counters.ticks - heard_at <= 2u * resolver->heartbeat_ticks;
}

/* A resolver of this task, from a decision message or a heartbeat entry: the first N3_MAX_KNOWN_RESOLVERS are kept. */
static void learn_resolver(const n3_resolver_t *resolver, n3_resolver_state_t *state, uint8_t sender_id,
                           const uint8_t *card)
{
    uint8_t k;
    if (card[0] != resolver->task || sender_id == resolver->sender_id) {
        return;
    }
    for (k = 0; k < state->n_known && state->known_id[k] != sender_id; k++) {
    }
    if (k == state->n_known) {
        if (state->n_known >= N3_MAX_KNOWN_RESOLVERS) {
            return;
        }
        state->known_id[state->n_known++] = sender_id;
    }
    state->known_at[k] = state->counters.ticks;
}

static void heard_alive(const n3_resolver_t *resolver, n3_resolver_state_t *state, uint8_t sender_id)
{
    const uint8_t index = sender_index(&resolver->receiver, sender_id);
    if (index < N3_MAX_SENDERS) {
        state->heard_at[index] = state->counters.ticks;
    }
}

/* A decision or a heartbeat: who is alive, and which resolvers of the task there are. */
static void hear_other(const n3_resolver_t *resolver, n3_resolver_state_t *state, const uint8_t *message, size_t len)
{
    uint8_t count = 0, k;
    if (len == N3_DECISION_BYTES && message[5] == N3_KIND_DECISION) {
        heard_alive(resolver, state, message[0]);
        learn_resolver(resolver, state, message[0], message + N3_HEADER_BYTES);
    } else if (n3_heartbeat_check(message, len, NULL, &count) == N3_OK) {
        for (k = 0; k < count; k++) {
            const uint8_t *entry = message + N3_HEADER_BYTES + 1 + (size_t)k * N3_ENTRY_BYTES;
            heard_alive(resolver, state, entry[0]);
            if (entry[1] == N3_SENDER_RESOLVER) {
                learn_resolver(resolver, state, entry[0], entry + 2);
            }
        }
    }
}

/* This tick's messages: the first acceptable ports message per sender is kept (section 12's rule). */
static void hear(const n3_resolver_t *resolver, n3_resolver_state_t *state, const uint8_t *const *heard,
                 const size_t *heard_len, size_t n_heard)
{
    const n3_receiver_t *receiver = &resolver->receiver;
    n3_round_t round;
    size_t i;

    n3_receiver_begin(receiver, &round, state->features);
    round.muted = state->muted;
    for (i = 0; i < n_heard; i++) {
        const uint32_t before = round.heard;
        if (heard[i] == NULL) {
            continue;
        }
        if (n3_receiver_hear(receiver, &round, state->features, heard[i], heard_len[i]) == N3_OK) {
            uint8_t index = 0;
            while (!((round.heard & ~before) & ((uint32_t)1 << index))) {
                index++;
            }
            state->heard_at[index] = state->counters.ticks;
            if (heard_len[i] <= N3_RADIO_FRAME_BYTES) {
                memcpy(state->kept[index], heard[i], heard_len[i]);
                state->kept_len[index] = (uint8_t)heard_len[i];
            }
        } else if (heard_len[i] > N3_HEADER_BYTES) {
            hear_other(resolver, state, heard[i], heard_len[i]);
        }
    }
}

/* The receiver rule over the kept messages of senders neither muted nor expired. */
static void decide(const n3_resolver_t *resolver, n3_resolver_state_t *state)
{
    const n3_receiver_t *receiver = &resolver->receiver;
    int32_t logits[N3_MAX_CLASSES];
    n3_round_t round;
    uint32_t heard;
    uint8_t s;

    n3_receiver_begin(receiver, &round, state->features);
    round.muted = state->muted;
    for (s = 0; s < receiver->n_senders; s++) {
        if (state->kept_len[s] != 0 && fresh(resolver, state, state->heard_at[s])) {
            (void)n3_receiver_hear(receiver, &round, state->features, state->kept[s], state->kept_len[s]);
        }
    }
    for (state->used = 0, heard = round.heard; heard != 0; heard &= heard - 1) {
        state->used++;
    }
    state->decision = state->used != 0 ? (uint8_t)n3_receiver_decide(receiver, &round, state->features, logits)
                                       : N3_NO_DECISION;
}

/* Active unless a known resolver of the task with a lower sender id was heard within 2 x heartbeat ticks. */
static uint8_t is_active(const n3_resolver_t *resolver, const n3_resolver_state_t *state)
{
    uint8_t k;
    for (k = 0; k < state->n_known && k < N3_MAX_KNOWN_RESOLVERS; k++) {
        if (state->known_id[k] < resolver->sender_id && fresh(resolver, state, state->known_at[k])) {
            return 0;
        }
    }
    return 1;
}

int n3_resolver_step(const n3_resolver_t *resolver, n3_resolver_state_t *state, const uint8_t *const *heard,
                     const size_t *heard_len, size_t n_heard, uint8_t *out, size_t out_len, size_t *written,
                     n3_resolver_report_t *report)
{
    uint16_t trace;
    uint8_t active;
    int status = usable(resolver, state);

    if (status != N3_OK && resolver != NULL && state != NULL) {
        return status;
    }
    if (status != N3_OK || out == NULL || written == NULL || report == NULL ||
        (n_heard != 0 && (heard == NULL || heard_len == NULL))) {
        return N3_ERR_ARGUMENT;
    }
    if (out_len < N3_DECISION_BYTES) {
        return N3_ERR_BUFFER;
    }
    trace = n3_counters_tick(&state->counters);
    hear(resolver, state, heard, heard_len, n_heard);
    decide(resolver, state);
    active = is_active(resolver, state);
    *written = 0;
    memset(report, 0, sizeof *report);
    if (active && state->decision != N3_NO_DECISION &&
        (!state->has_announced || state->decision != state->announced || !state->active)) {
        const uint16_t sequence = n3_counters_transmitted(&state->counters, 1);
        state->active = active;
        state->has_announced = 1;
        state->announced = state->decision;
        out[0] = resolver->sender_id;
        out[1] = N3_SENDER_RESOLVER;
        out[2] = (uint8_t)(sequence & 0xFF);
        out[3] = (uint8_t)(sequence >> 8);
        out[4] = 0;
        out[5] = N3_KIND_DECISION;
        out[6] = (uint8_t)(trace & 0xFF);
        out[7] = (uint8_t)(trace >> 8);
        n3_resolver_card(resolver, state, out + N3_HEADER_BYTES);
        *written = N3_DECISION_BYTES;
        report->sent = N3_KIND_DECISION;
    }
    state->active = active;
    report->decision = state->decision;
    report->role = active ? N3_ROLE_ACTIVE : 0;
    report->used = state->used;
    n3_resolver_card(resolver, state, report->card);
    return N3_OK;
}
