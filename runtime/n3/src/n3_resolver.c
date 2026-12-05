/* A resolver and its tick (spec/arithmetic.md, section 16b; python/n3/resolver.py). */
#include <string.h>

#include "n3_internal.h"

#define STATE_MARK 0x6E33D3C1u /* as for a node: a blank or random state is unlikely to hold it */
#define W_MAX (1L << 22)       /* arithmetic.md, 16e: the weights' bound and the target logit */
#define TARGET (1L << 22)
#define X_BIAS 64
#define D_MIN (4 * 256)
#define X_LIMIT 511
#define START_SCALE 16384 /* 2^14: the fitted readout, scaled up (a multiplication: negative values too) */
#define STEP_FULL 256
#define SHIFT_MAX 16
#define NATURAL_FEATURES 128 /* arithmetic.md, 16f: the most a natural reader reads */

/* LEARNING (bundle.md, 15), when the bundle has it: the readout learns. */
static int open_learning(n3_resolver_t *resolver, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status = n3_open_section(&c, bundle, len, N3_TAG_LEARNING);
    if (status != N3_OK) {
        return status == N3_ERR_MISSING ? N3_OK : status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[0] > SHIFT_MAX || f[1] > N3_LEARN_NATURAL) {
        return N3_ERR_BUNDLE;
    }
    if (f[1] == N3_LEARN_CORRECTIONS ? n3_rd16(f + 2) == 0 || n3_rd16(f + 2) > STEP_FULL
                                     : n3_rd16(f + 2) != 0 || resolver->receiver.n_features > NATURAL_FEATURES) {
        return N3_ERR_BUNDLE;
    }
    resolver->learns = 1;
    resolver->rebase_shift = f[0];
    resolver->kind = f[1];
    resolver->step = n3_rd16(f + 2);
    if (resolver->receiver.n_features > N3_MAX_READER_FEATURES ||
        (uint32_t)resolver->receiver.n_features * resolver->receiver.n_classes > N3_MAX_READER_WEIGHTS ||
        (resolver->kind == N3_LEARN_NATURAL && resolver->receiver.n_classes > N3_MAX_NATURAL_CLASSES)) {
        return N3_ERR_UNSUPPORTED;
    }
    return N3_OK;
}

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
    return open_learning(resolver, bundle, len);
}

static int32_t saturated(int64_t value)
{
    return (int32_t)(value > W_MAX ? W_MAX : value < -W_MAX ? -W_MAX : value);
}

static void starting_readout(const n3_resolver_t *resolver, n3_resolver_state_t *state)
{
    const n3_receiver_t *r = &resolver->receiver; /* the fitted readout, scaled up and saturated (16e) */
    size_t k;
    uint8_t c;
    for (k = 0; k < (size_t)r->n_features * r->n_classes; k++) {
        state->weights[k] = saturated((int64_t)r->weights[k] * START_SCALE);
    }
    for (c = 0; c < r->n_classes; c++) {
        state->bias[c] = saturated((int64_t)r->bias[c] * START_SCALE);
    }
}

void n3_resolver_start(const n3_resolver_t *resolver, n3_resolver_state_t *state)
{
    if (resolver == NULL || state == NULL) {
        return;
    }
    memset(state, 0, sizeof *state);
    state->decision = N3_NO_DECISION;
    state->mark = STATE_MARK;
    if (resolver->learns) {
        starting_readout(resolver, state);
    }
}

static int usable(const n3_resolver_t *resolver, const n3_resolver_state_t *state);

/* --- the reader (arithmetic.md, 16e) ------------------------------------------------------------------------- */

static int64_t rounded_div(int64_t n, int64_t d) /* half away from zero; d > 0 */
{
    return n >= 0 ? (n + d / 2) / d : -((-n + d / 2) / d);
}

/* This tick's input from the features, rebased by running statistics when the bundle says so. */
static void reader_input(const n3_resolver_t *resolver, n3_resolver_state_t *state)
{
    const uint8_t r = resolver->rebase_shift;
    uint16_t j;
    for (j = 0; j < resolver->receiver.n_features; j++) {
        int32_t f = state->features[j], big, deviation;
        int64_t x;
        if (r == 0) {
            state->input[j] = (int16_t)f;
            continue;
        }
        big = f * 256;
        if (!state->rebase_started) {
            state->mean[j] = big;
            state->deviation[j] = 64 * 256;
        }
        state->mean[j] += (big - state->mean[j]) >> r;
        deviation = big > state->mean[j] ? big - state->mean[j] : state->mean[j] - big;
        state->deviation[j] += (deviation - state->deviation[j]) >> r;
        x = (int64_t)(big - state->mean[j]) * 64 / (state->deviation[j] > D_MIN ? state->deviation[j] : D_MIN);
        state->input[j] = (int16_t)(x > X_LIMIT ? X_LIMIT : x < -X_LIMIT ? -X_LIMIT : x);
    }
    state->rebase_started = 1;
}

static void reader_logits(const n3_resolver_t *resolver, const n3_resolver_state_t *state, int64_t *logits)
{
    const uint8_t classes = resolver->receiver.n_classes;
    uint16_t j;
    uint8_t c;
    for (c = 0; c < classes; c++) {
        logits[c] = state->bias[c];
    }
    for (j = 0; j < resolver->receiver.n_features; j++) {
        for (c = 0; c < classes; c++) {
            logits[c] += (int64_t)state->weights[(size_t)j * classes + c] * state->input[j];
        }
    }
}

static uint8_t reader_decide(const n3_resolver_t *resolver, n3_resolver_state_t *state)
{
    int64_t logits[N3_MAX_CLASSES] = {0};
    uint8_t c, best = 0;
    reader_input(resolver, state);
    reader_logits(resolver, state, logits);
    for (c = 1; c < resolver->receiver.n_classes; c++) {
        if (logits[c] > logits[best]) {
            best = c;
        }
    }
    return best;
}

int n3_resolver_correct(const n3_resolver_t *resolver, n3_resolver_state_t *state, uint8_t right)
{
    const int status = usable(resolver, state);
    int64_t logits[N3_MAX_CLASSES] = {0}, sum = (int64_t)X_BIAS * X_BIAS, den;
    uint8_t classes, c;
    uint16_t j;

    if (status != N3_OK) {
        return status;
    }
    if (!resolver->learns || resolver->kind != N3_LEARN_CORRECTIONS) {
        return N3_ERR_MISSING; /* a natural reader is corrected with its statistics: n3_reader_correct */
    }
    classes = resolver->receiver.n_classes;
    if (right >= classes) {
        return N3_ERR_ARGUMENT;
    }
    if (state->decision == N3_NO_DECISION || state->decision == right) {
        return 0;
    }
    reader_logits(resolver, state, logits);
    for (j = 0; j < resolver->receiver.n_features; j++) {
        sum += (int64_t)state->input[j] * state->input[j];
    }
    den = STEP_FULL * sum;
    for (c = 0; c < classes; c++) {
        const int64_t error = (c == right ? TARGET : 0) - logits[c];
        for (j = 0; j < resolver->receiver.n_features; j++) {
            int32_t *w = &state->weights[(size_t)j * classes + c];
            *w = saturated(*w + rounded_div((int64_t)resolver->step * state->input[j] * error, den));
        }
        state->bias[c] = saturated(state->bias[c] + rounded_div((int64_t)resolver->step * X_BIAS * X_BIAS * error, den));
    }
    return 1;
}

int n3_resolver_wrong(const n3_resolver_t *resolver, n3_resolver_state_t *state)
{
    const int status = usable(resolver, state);
    if (status != N3_OK) {
        return status;
    }
    if (!resolver->learns || resolver->kind != N3_LEARN_CORRECTIONS) {
        return N3_ERR_MISSING;
    }
    if (resolver->receiver.n_classes != 2) {
        return N3_ERR_ARGUMENT; /* "wrong" names the right class only for two classes */
    }
    return state->decision == N3_NO_DECISION ? 0 : n3_resolver_correct(resolver, state, (uint8_t)(1 - state->decision));
}

int n3_resolver_reset(const n3_resolver_t *resolver, n3_resolver_state_t *state, uint32_t day)
{
    const int status = usable(resolver, state);
    uint32_t n, k;
    uint8_t c;

    if (status != N3_OK) {
        return status;
    }
    if (!resolver->learns || resolver->kind != N3_LEARN_CORRECTIONS) {
        return N3_ERR_MISSING; /* a natural reader is reset with its statistics: n3_reader_reset */
    }
    if (day == 0) {
        return N3_ERR_ARGUMENT;
    }
    n = (uint32_t)resolver->receiver.n_features * resolver->receiver.n_classes;
    for (k = 0; k < n; k++) {
        state->weights[k] = (int32_t)n3_rdiv(state->weights[k], day);
    }
    for (c = 0; c < resolver->receiver.n_classes; c++) {
        state->bias[c] = (int32_t)n3_rdiv(state->bias[c], day);
    }
    return 1;
}

int n3_resolver_forget(const n3_resolver_t *resolver, n3_resolver_state_t *state)
{
    const int status = usable(resolver, state);
    if (status != N3_OK) {
        return status;
    }
    if (!resolver->learns) {
        return N3_ERR_MISSING;
    }
    starting_readout(resolver, state);
    return 1;
}

int n3_resolver_usable(const n3_resolver_t *resolver, const n3_resolver_state_t *state)
{
    return usable(resolver, state);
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
    if (state->used == 0) {
        state->decision = N3_NO_DECISION;
    } else if (resolver->learns) {
        n3_receiver_means(receiver, &round, state->features);
        state->decision = reader_decide(resolver, state);
    } else {
        state->decision = (uint8_t)n3_receiver_decide(receiver, &round, state->features, logits);
    }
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
