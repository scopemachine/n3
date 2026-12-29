/* A reader and its tick (spec/arithmetic.md, section 16b; python/n3e/reader.py). */
#include <string.h>

#include "n3_internal.h"
#include "n3_outcome.h"

#define STATE_MARK 0x6E33D3C1u /* as for a view: a blank or random state is unlikely to hold it */
#define W_MAX (1L << 22)       /* arithmetic.md, 16e: the weights' bound and the target logit */
#define TARGET (1L << 22)
#define X_BIAS 64
#define D_MIN (4 * 256)
#define X_LIMIT 511
#define START_SCALE 16384 /* 2^14: the fitted readout, scaled up (a multiplication: negative values too) */
#define STEP_FULL 256
#define SHIFT_MAX 16
#define VALUE_MAX 32767      /* bundle.md, 18: an acting output's values */

/* ACT (bundle.md, 18): only beside LEARNING's kind acts, one class and an empty readout (16l). */
static int open_act(n3_reader_t *reader, const uint8_t *bundle, size_t len)
{
    const n3_receiver_t *r = &reader->receiver;
    n3_act_spec_t *a = &reader->act;
    n3_cursor_t c;
    const uint8_t *f;
    size_t k;
    const int status = n3_open_section(&c, bundle, len, N3_TAG_ACT);
    const int acts = reader->learns && reader->kind == N3_LEARN_ACTS;
    if (status != N3_OK) {
        return status == N3_ERR_MISSING ? (acts ? N3_ERR_BUNDLE : N3_OK) : status;
    }
    f = n3_take(&c, 20, 4);
    if (!acts || f == NULL || c.at != c.len || r->n_classes != 1 || r->n_features > N3_ACT_FEATURES) {
        return N3_ERR_BUNDLE;
    }
    a->low = (int32_t)n3_rd32(f);
    a->high = (int32_t)n3_rd32(f + 4);
    a->safe = (int32_t)n3_rd32(f + 8);
    a->slew = n3_rd32(f + 12);
    a->side_step = n3_rd32(f + 16);
    if (a->low < -VALUE_MAX || a->high > VALUE_MAX || a->low >= a->high || a->safe < a->low || a->safe > a->high ||
        a->slew > (uint32_t)(a->high - a->low) || a->side_step > (uint32_t)(a->high - a->low)) {
        return N3_ERR_BUNDLE;
    }
    for (k = 0; k < r->n_features; k++) {
        if (r->weights[k] != 0) {
            return N3_ERR_BUNDLE;
        }
    }
    return r->bias[0] != 0 ? N3_ERR_BUNDLE : N3_OK;
}

/* LEARNING (bundle.md, 15), when the bundle has it: the readout learns. */
static int open_learning(n3_reader_t *reader, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status = n3_open_section(&c, bundle, len, N3_TAG_LEARNING);
    if (status != N3_OK) {
        return status == N3_ERR_MISSING ? N3_OK : status;
    }
    f = n3_take(&c, 8, 4);
    if (f == NULL || f[0] > SHIFT_MAX || f[1] > N3_LEARN_ACTS || (f[1] == N3_LEARN_ACTS && f[6] != 0) || f[7] != 0) {
        return N3_ERR_BUNDLE;
    }
    if (f[1] == N3_LEARN_STEPS
            ? n3_rd16(f + 2) != 0 || n3_rd16(f + 4) > STEP_FULL ||
                  reader->receiver.n_features > N3_STEPS_FEATURES
        : f[1] == N3_LEARN_EXAMPLES
            ? n3_rd16(f + 2) != 0 || n3_rd16(f + 4) != 0 || reader->receiver.n_features > N3_EXAMPLES_FEATURES
            : f[0] == 0 || n3_rd16(f + 2) == 0 || n3_rd16(f + 2) > STEP_FULL || n3_rd16(f + 4) != 0) {
        return N3_ERR_BUNDLE;
    }
    reader->learns = 1;
    reader->rebase_shift = f[0];
    reader->kind = f[1];
    reader->step = n3_rd16(f + 2);
    reader->confirm = n3_rd16(f + 4);
    reader->moments = f[6];
    return N3_OK;
}

int n3_reader_open(n3_reader_t *reader, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status;

    if (reader == NULL || bundle == NULL) {
        return N3_ERR_ARGUMENT;
    }
    memset(reader, 0, sizeof *reader);
    if ((status = n3_receiver_open(&reader->receiver, bundle, len)) != N3_OK ||
        (status = n3_open_section(&c, bundle, len, N3_TAG_RESOLVER)) != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[2] == 0) {
        return N3_ERR_BUNDLE;
    }
    reader->sender_id = f[0];
    reader->task = f[1];
    reader->heartbeat_ticks = f[2];
    reader->period_tenths = f[3];
    return (status = open_learning(reader, bundle, len)) != N3_OK ? status : open_act(reader, bundle, len);
}

static int32_t saturated(int64_t value)
{
    return (int32_t)(value > W_MAX ? W_MAX : value < -W_MAX ? -W_MAX : value);
}

/* The bundle's readout, scaled up and saturated; it counts as one lesson, unless it is empty (16e). With a reward it is what
 * each class is worth that starts from it, and nothing was said yet (16n). */
static void starting_readout(const n3_reader_t *reader, n3_reader_state_t *state)
{
    const n3_receiver_t *r = &reader->receiver;
    size_t k;
    uint8_t c;
    state->lessons = 0;
    if (state->outcome != NULL) {
        memset(state->weights, 0, (size_t)r->n_features * r->n_classes * sizeof *state->weights);
        memset(state->bias, 0, r->n_classes * sizeof *state->bias);
        n3_outcome_forget(reader, state->outcome);
        return;
    }
    for (k = 0; k < (size_t)r->n_features * r->n_classes; k++) {
        state->weights[k] = saturated((int64_t)r->weights[k] * START_SCALE);
        state->lessons |= r->weights[k] != 0;
    }
    for (c = 0; c < r->n_classes; c++) {
        state->bias[c] = saturated((int64_t)r->bias[c] * START_SCALE);
        state->lessons |= r->bias[c] != 0;
    }
}

/* In kept_len, a sender whose view is read from memory: it has no frame in `kept`, which the others' fill in order. */
#define FROM_MEMORY 255u

static int is_heard(const n3_receiver_t *receiver, uint8_t index, const uint8_t *heard)
{
    n3_sender_t sender;
    return heard == NULL || n3_receiver_sender(receiver, index, &sender) != N3_OK ||
           ((heard[sender.id >> 3] >> (sender.id & 7u)) & 1u);
}

static uint8_t count_heard(const n3_receiver_t *receiver, const uint8_t *heard)
{
    uint8_t s, n = 0;
    for (s = 0; s < receiver->n_senders; s++) {
        n = (uint8_t)(n + is_heard(receiver, s, heard));
    }
    return n;
}

/* 16e's input runs on running statistics: a reader that learns by steps or from examples, with a shift. */
static int rebases(const n3_reader_t *reader)
{
    return reader->learns && reader->kind != N3_LEARN_ACTS && reader->rebase_shift != 0;
}

size_t n3_reader_state_bytes(const n3_reader_t *reader)
{
    return n3_reader_bytes_hearing(reader, NULL);
}

size_t n3_reader_bytes_hearing(const n3_reader_t *reader, const uint8_t *heard)
{
    const n3_receiver_t *r;
    uint64_t bytes;
    if (reader == NULL) {
        return 0;
    }
    r = &reader->receiver;
    bytes = ((uint64_t)r->n_senders + 7u) / 8u + (uint64_t)count_heard(r, heard) * N3_RADIO_FRAME_BYTES + r->n_senders +
            4ull * r->n_senders + 4ull * r->n_features + 4ull * r->n_features * r->n_classes + 4ull * r->n_classes +
            8ull * r->n_features + 2ull * r->n_features + 8ull * r->n_classes + 4ull * r->n_classes +
            (rebases(reader) ? 16ull * r->n_features : 0u) + reader->moments * (8ull + 2ull * r->n_features) +
            n3_round_bytes(r) + 64u;
    return bytes > SIZE_MAX ? 0 : (size_t)bytes;
}

int n3_reader_start(const n3_reader_t *reader, n3_reader_state_t *state, void *memory, size_t bytes)
{
    return n3_reader_start_hearing(reader, state, memory, bytes, NULL);
}

int n3_reader_start_hearing(const n3_reader_t *reader, n3_reader_state_t *state, void *memory, size_t bytes,
                            const uint8_t *heard)
{
    const n3_receiver_t *r;
    uint8_t *at, s;
    const size_t need = n3_reader_bytes_hearing(reader, heard);
    if (reader == NULL || state == NULL || memory == NULL || !n3_aligned8(memory)) {
        return N3_ERR_ARGUMENT;
    }
    if (bytes < need) {
        return N3_ERR_BUFFER;
    }
    r = &reader->receiver;
    memset(memory, 0, need);
    memset(state, 0, sizeof *state);
    at = memory;
    state->muted = at;
    at += (r->n_senders + 7u) / 8u;
    state->kept = at;
    at += (size_t)count_heard(r, heard) * N3_RADIO_FRAME_BYTES;
    state->kept_len = at;
    at += r->n_senders;
    for (s = 0; s < r->n_senders; s++) {
        state->kept_len[s] = is_heard(r, s, heard) ? 0u : FROM_MEMORY;
    }
    at = (uint8_t *)(((uintptr_t)at + 3u) & ~(uintptr_t)3u);
    state->heard_at = (uint32_t *)(void *)at;
    at += (size_t)r->n_senders * sizeof(uint32_t);
    state->features = (int32_t *)(void *)at;
    at += (size_t)r->n_features * sizeof(int32_t);
    state->weights = (int32_t *)(void *)at;
    at += (size_t)r->n_features * r->n_classes * sizeof(int32_t);
    state->bias = (int32_t *)(void *)at;
    at += (size_t)r->n_classes * sizeof(int32_t);
    state->mean = (int32_t *)(void *)at;
    at += (size_t)r->n_features * sizeof(int32_t);
    state->deviation = (int32_t *)(void *)at;
    at += (size_t)r->n_features * sizeof(int32_t);
    state->input = (int16_t *)(void *)at;
    at += (size_t)r->n_features * sizeof(int16_t);
    at = (uint8_t *)(((uintptr_t)at + 7u) & ~(uintptr_t)7u);
    state->logits = (int64_t *)(void *)at;
    at += (size_t)r->n_classes * sizeof(int64_t);
    state->logits32 = (int32_t *)(void *)at;
    at += (size_t)r->n_classes * sizeof(int32_t);
    state->moment_at = (uint32_t *)(void *)at;
    at += (size_t)reader->moments * sizeof(uint32_t);
    state->moment_size = (uint32_t *)(void *)at;
    at += (size_t)reader->moments * sizeof(uint32_t);
    state->moment_input = (int16_t *)(void *)at;
    at += (size_t)reader->moments * r->n_features * sizeof(int16_t);
    at = (uint8_t *)(((uintptr_t)at + 7u) & ~(uintptr_t)7u);
    if (rebases(reader)) {
        state->mean_accumulator = (int64_t *)(void *)at;
        at += (size_t)r->n_features * sizeof(int64_t);
        state->deviation_accumulator = (int64_t *)(void *)at;
        at += (size_t)r->n_features * sizeof(int64_t);
    }
    state->round = at;
    state->decision = N3_NO_DECISION;
    state->mark = STATE_MARK;
    if (reader->learns) {
        starting_readout(reader, state);
    }
    return N3_OK;
}

static int usable(const n3_reader_t *reader, const n3_reader_state_t *state);

/* --- the reader (arithmetic.md, 16e) ------------------------------------------------------------------------- */

static int64_t rounded_div(int64_t n, int64_t d) /* half away from zero; d > 0 */
{
    return n >= 0 ? (n + d / 2) / d : -((-n + d / 2) / d);
}

void n3_reader_take_means(const n3_reader_t *reader, n3_reader_state_t *state)
{
    const int64_t unit = (int64_t)1 << reader->rebase_shift;
    uint16_t j;
    if (!rebases(reader)) {
        return;
    }
    for (j = 0; j < reader->receiver.n_features; j++) {
        state->mean_accumulator[j] = state->mean[j] * unit;
        state->deviation_accumulator[j] = state->deviation[j] * unit;
    }
}

/* This tick's input from the features, rebased by running statistics when the bundle says so. */
static void reader_input(const n3_reader_t *reader, n3_reader_state_t *state)
{
    const uint8_t r = reader->rebase_shift;
    uint16_t j;
    for (j = 0; j < reader->receiver.n_features; j++) {
        int32_t f = state->features[j], big, deviation;
        int64_t x;
        if (r == 0) {
            state->input[j] = (int16_t)f;
            continue;
        }
        big = f * 256;
        if (!state->rebase_started) {
            state->mean_accumulator[j] = (int64_t)big * ((int64_t)1 << r);
            state->deviation_accumulator[j] = (int64_t)(64 * 256) << r;
        }
        state->mean_accumulator[j] += big - (state->mean_accumulator[j] >> r);
        state->mean[j] = (int32_t)(state->mean_accumulator[j] >> r);
        deviation = big > state->mean[j] ? big - state->mean[j] : state->mean[j] - big;
        state->deviation_accumulator[j] += deviation - (state->deviation_accumulator[j] >> r);
        state->deviation[j] = (int32_t)(state->deviation_accumulator[j] >> r);
        x = (int64_t)(big - state->mean[j]) * 64 / (state->deviation[j] > D_MIN ? state->deviation[j] : D_MIN);
        state->input[j] = (int16_t)(x > X_LIMIT ? X_LIMIT : x < -X_LIMIT ? -X_LIMIT : x);
    }
    state->rebase_started = 1;
}

void n3_reader_said(const n3_reader_t *reader, const n3_reader_state_t *state, const int16_t *input, int64_t *logits)
{
    const uint8_t classes = reader->receiver.n_classes;
    uint16_t j;
    uint8_t c;
    for (c = 0; c < classes; c++) {
        logits[c] = state->bias[c];
    }
    for (j = 0; j < reader->receiver.n_features; j++) {
        for (c = 0; c < classes; c++) {
            logits[c] += (int64_t)state->weights[(size_t)j * classes + c] * input[j];
        }
    }
}

/* What it decides by at an input: its readout and, with a reward, what each class is worth there (16n). */
static void reader_logits(const n3_reader_t *reader, const n3_reader_state_t *state, const int16_t *input, int64_t *logits)
{
    n3_reader_said(reader, state, input, logits);
    if (state->outcome != NULL) {
        n3_outcome_add(reader, state->outcome, input, logits);
    }
}

/* The lowest class with the largest logit at an input, `but` left out (N3_NO_DECISION: none is). */
static uint8_t best_at(const n3_reader_t *reader, const n3_reader_state_t *state, const int16_t *input, uint8_t but)
{
    int64_t *logits = state->logits;
    uint8_t c, best = but == 0 ? 1 : 0;
    reader_logits(reader, state, input, logits);
    for (c = (uint8_t)(best + 1u); c < reader->receiver.n_classes; c++) {
        if (c != but && logits[c] > logits[best]) {
            best = c;
        }
    }
    return best;
}

uint8_t n3_reader_decides(const n3_reader_t *reader, const n3_reader_state_t *state, const int16_t *input)
{
    return best_at(reader, state, input, N3_NO_DECISION);
}

uint8_t n3_reader_instead(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_moment_t *moment)
{
    return moment->decision == N3_NO_DECISION ? N3_NO_DECISION : best_at(reader, state, moment->input, moment->decision);
}

/* S (16e), how far an input lies from the usual: at least X_BIAS squared, and below 2^30. */
static uint32_t size_of(const n3_reader_t *reader, const int16_t *input)
{
    uint32_t size = X_BIAS * X_BIAS;
    uint16_t j;
    for (j = 0; j < reader->receiver.n_features; j++) {
        size += (uint32_t)((int32_t)input[j] * input[j]);
    }
    return size;
}

/* The tick just decided, in the place of the oldest moment. */
static void keep_moment(const n3_reader_t *reader, n3_reader_state_t *state)
{
    const uint8_t k = state->next_moment;
    const size_t features = reader->receiver.n_features;
    state->moment_at[k] = state->counters.ticks;
    state->moment_size[k] = state->decision == N3_NO_DECISION ? 0 : size_of(reader, state->input);
    memcpy(state->moment_input + k * features, state->input, features * sizeof *state->input);
    state->next_moment = (uint8_t)(k + 1u == reader->moments ? 0 : k + 1u);
}

n3_moment_t n3_reader_moment(const n3_reader_t *reader, const n3_reader_state_t *state, uint8_t late)
{
    n3_moment_t moment = {state->input, state->decision, 0};
    uint32_t largest = 0, its_age = 0;
    uint8_t k;
    if (late == 0) {
        return moment;
    }
    for (k = 0; k < reader->moments; k++) {
        const uint32_t size = state->moment_size[k], age = state->counters.ticks - state->moment_at[k];
        if (age < late && (size > largest || (size != 0 && size == largest && age < its_age))) {
            largest = size;
            its_age = age;
            moment.input = state->moment_input + (size_t)k * reader->receiver.n_features;
            moment.ago = (uint8_t)age; /* below `late` */
        }
    }
    moment.decision = largest == 0 ? N3_NO_DECISION : n3_reader_decides(reader, state, moment.input);
    return moment;
}

/* How far `right` is from being decided: 0 when the readout decides it already. */
static int64_t gap_to(const int64_t *logits, uint8_t classes, uint8_t right)
{
    int64_t gap = 0;
    uint8_t c;
    for (c = 0; c < classes; c++) {
        if (c != right && logits[c] - logits[right] > gap) {
            gap = logits[c] - logits[right];
        }
    }
    return gap;
}

/* Whether the starting readout uses input j. */
static int idea_uses(const n3_receiver_t *r, uint16_t j)
{
    uint8_t c;
    for (c = 0; c < r->n_classes; c++) {
        if (r->weights[(size_t)j * r->n_classes + c] != 0) {
            return 1;
        }
    }
    return 0;
}

/* F (16e), the part of S on the inputs a starting readout leaves out: 0 when it is empty. Its bias is never left out: a border at
 * the usual has a bias of 0. */
static int64_t left_out(const n3_reader_t *reader, const int16_t *input)
{
    const n3_receiver_t *r = &reader->receiver;
    int64_t out = 0;
    int idea = 0;
    uint16_t j;
    uint8_t c;
    for (c = 0; c < r->n_classes; c++) {
        idea |= r->bias[c] != 0;
    }
    for (j = 0; j < r->n_features; j++) {
        if (idea_uses(r, j)) {
            idea = 1;
        } else {
            out += (int32_t)input[j] * input[j];
        }
    }
    return idea ? out : 0;
}

/* 16e's step: the lesson's share among those so far, one over their number, or over its root when rebased, and never less than
 * what turns the answer. `whole`: 256, and more where inputs the starting readout leaves out have one lesson fewer. */
static int64_t lesson_step(const n3_reader_t *reader, uint32_t lessons, int64_t whole, int64_t gap)
{
    const int64_t share = rebases(reader) ? (int64_t)n3_isqrt((uint32_t)(STEP_FULL * whole / lessons))
                                          : rounded_div(whole, lessons);
    const int64_t turns = STEP_FULL * gap / (TARGET + gap) + 2;
    const int64_t step = share > turns ? share : turns;
    return step < STEP_FULL ? step : STEP_FULL;
}

/* 16e's correction, or confirmation: the readout at the moment's input moved toward class `right`. */
static int take_step(const n3_reader_t *reader, n3_reader_state_t *state, n3_moment_t moment, uint8_t right)
{
    const uint8_t classes = reader->receiver.n_classes;
    const int mistake = moment.decision != right;
    const int64_t size = size_of(reader, moment.input);
    int64_t *logits = state->logits, den = STEP_FULL * size, step = reader->confirm, used, out = 0;
    uint8_t c;
    uint16_t j;
    if (moment.decision == N3_NO_DECISION || (!mistake && step == 0)) {
        return 0;
    }
    reader_logits(reader, state, moment.input, logits);
    if (mistake) {
        state->lessons += state->lessons < UINT32_MAX;
        out = state->lessons > 1 ? left_out(reader, moment.input) : 0;
        step = lesson_step(reader, state->lessons, STEP_FULL + (out > 0 ? rounded_div(STEP_FULL * out, (state->lessons - 1) * size) : 0),
                           gap_to(logits, classes, right));
    }
    used = step;
    if (out > 0) {
        used = rounded_div(step * (state->lessons - 1), state->lessons);
        den = rounded_div(STEP_FULL * (step * out + used * (size - out)), step);
    }
    for (c = 0; c < classes; c++) {
        const int64_t error = (c == right ? TARGET : 0) - logits[c];
        for (j = 0; j < reader->receiver.n_features; j++) {
            int32_t *w = &state->weights[(size_t)j * classes + c];
            const int64_t its = used == step || idea_uses(&reader->receiver, j) ? used : step;
            *w = saturated(*w + rounded_div(its * moment.input[j] * error, den));
        }
        state->bias[c] = saturated(state->bias[c] + rounded_div(used * X_BIAS * X_BIAS * error, den));
    }
    return 1;
}

static int corrects(const n3_reader_t *reader, const n3_reader_state_t *state)
{
    const int status = usable(reader, state);
    if (status != N3_OK) {
        return status;
    }
    /* a reader of examples is corrected with its statistics: n3_examples_correct */
    return reader->learns && reader->kind == N3_LEARN_STEPS ? N3_OK : N3_ERR_MISSING;
}

int n3_reader_correct(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t right, uint8_t late)
{
    const int status = corrects(reader, state);
    if (status != N3_OK) {
        return status;
    }
    if (right >= reader->receiver.n_classes || late > reader->moments) {
        return N3_ERR_ARGUMENT;
    }
    return take_step(reader, state, n3_reader_moment(reader, state, late), right);
}

int n3_reader_wrong(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t late)
{
    const int status = corrects(reader, state);
    n3_moment_t moment;
    if (status != N3_OK) {
        return status;
    }
    if (reader->receiver.n_classes != 2 || late > reader->moments) {
        return N3_ERR_ARGUMENT; /* "wrong" names the right class only for two classes */
    }
    moment = n3_reader_moment(reader, state, late);
    return moment.decision == N3_NO_DECISION ? 0 : take_step(reader, state, moment, (uint8_t)(1 - moment.decision));
}

int n3_reader_reset(const n3_reader_t *reader, n3_reader_state_t *state, uint32_t day)
{
    const int status = usable(reader, state);
    uint32_t n, k;
    uint8_t c;

    if (status != N3_OK) {
        return status;
    }
    if (!reader->learns || reader->kind != N3_LEARN_STEPS) {
        return N3_ERR_MISSING; /* a reader of examples is reset with its statistics: n3_examples_reset */
    }
    if (day == 0) {
        return N3_ERR_ARGUMENT;
    }
    n = (uint32_t)reader->receiver.n_features * reader->receiver.n_classes;
    for (k = 0; k < n; k++) {
        state->weights[k] = (int32_t)n3_rdiv(state->weights[k], day);
    }
    for (c = 0; c < reader->receiver.n_classes; c++) {
        state->bias[c] = (int32_t)n3_rdiv(state->bias[c], day);
    }
    state->lessons = (uint32_t)n3_rdiv(state->lessons, day);
    return 1;
}

int n3_reader_forget(const n3_reader_t *reader, n3_reader_state_t *state)
{
    const int status = usable(reader, state);
    if (status != N3_OK) {
        return status;
    }
    if (!reader->learns || reader->kind == N3_LEARN_ACTS) {
        return N3_ERR_MISSING; /* a reader that acts refuses a forget (16l) */
    }
    starting_readout(reader, state);
    return 1;
}

int n3_reader_usable(const n3_reader_t *reader, const n3_reader_state_t *state)
{
    return usable(reader, state);
}

static int usable(const n3_reader_t *reader, const n3_reader_state_t *state)
{
    if (reader == NULL || state == NULL) {
        return N3_ERR_ARGUMENT;
    }
    return state->mark == STATE_MARK ? N3_OK : N3_ERR_STATE;
}

static uint8_t sender_index(const n3_receiver_t *receiver, uint8_t sender_id)
{
    uint8_t i;
    for (i = 0; i < receiver->n_senders; i++) {
        n3_sender_t sender;
        if (n3_receiver_sender(receiver, i, &sender) != N3_OK || sender.id == sender_id) {
            return i;
        }
    }
    return 255;
}

static int set_muted(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t sender_id, int muted)
{
    uint8_t index;
    int status = usable(reader, state);
    if (status != N3_OK) {
        return status;
    }
    index = sender_index(&reader->receiver, sender_id);
    if (index >= reader->receiver.n_senders) {
        return N3_ERR_MISSING;
    }
    state->muted[index >> 3] = (uint8_t)(state->muted[index >> 3] & ~(1u << (index & 7u)));
    if (muted) {
        state->muted[index >> 3] = (uint8_t)(state->muted[index >> 3] | (1u << (index & 7u)));
    }
    return N3_OK;
}

int n3_reader_mute(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t sender_id)
{
    return set_muted(reader, state, sender_id, 1);
}

int n3_reader_unmute(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t sender_id)
{
    return set_muted(reader, state, sender_id, 0);
}

void n3_reader_card(const n3_reader_t *reader, const n3_reader_state_t *state, uint8_t card[N3_CARD_BYTES])
{
    uint8_t i;
    if (reader == NULL || state == NULL || card == NULL) {
        return;
    }
    memset(card, 0, N3_CARD_BYTES);
    card[0] = reader->task;
    card[1] = state->decision;
    card[2] = state->active ? N3_ROLE_ACTIVE : 0;
    card[3] = state->used;
    for (i = 0; i < 4; i++) {
        card[4 + i] = (uint8_t)((state->counters.ticks >> (8 * i)) & 0xFF);
    }
    card[8] = (uint8_t)(state->counters.sent & 0xFF);
    card[9] = (uint8_t)(state->counters.sent >> 8);
    card[N3_CARD_PERIOD] = reader->period_tenths;
}

/* --- the tick ---------------------------------------------------------------------------------------------------- */

/* A sender last heard at `heard_at` has not expired (16b: heard within twice the heartbeat's ticks). */
static int fresh(const n3_reader_t *reader, const n3_reader_state_t *state, uint32_t heard_at)
{
    return state->counters.ticks - heard_at <= 2u * reader->heartbeat_ticks;
}

/* A reader of this task, from a decision message or a heartbeat entry: the first N3_MAX_KNOWN_READERS are kept. */
static void learn_reader(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t sender_id,
                           const uint8_t *card)
{
    uint8_t k;
    if (card[0] != reader->task || sender_id == reader->sender_id) {
        return;
    }
    for (k = 0; k < state->n_known && state->known_id[k] != sender_id; k++) {
    }
    if (k == state->n_known) {
        if (state->n_known >= N3_MAX_KNOWN_READERS) {
            return;
        }
        state->known_id[state->n_known++] = sender_id;
    }
    state->known_at[k] = state->counters.ticks;
}

static void heard_alive(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t sender_id)
{
    const uint8_t index = sender_index(&reader->receiver, sender_id);
    if (index < reader->receiver.n_senders) {
        state->heard_at[index] = state->counters.ticks;
    }
}

/* A decision or a heartbeat: who is alive, and which readers of the task there are. */
static void hear_other(const n3_reader_t *reader, n3_reader_state_t *state, const uint8_t *message, size_t len)
{
    uint8_t count = 0, k;
    if (len == N3_DECISION_BYTES && message[4] <= N3_PROTOCOL_VERSION && message[5] == N3_KIND_DECISION) {
        heard_alive(reader, state, message[0]);
        learn_reader(reader, state, message[0], message + N3_HEADER_BYTES);
    } else if (n3_heartbeat_check(message, len, NULL, &count) == N3_OK) {
        for (k = 0; k < count; k++) {
            const uint8_t *entry = message + N3_HEADER_BYTES + 1 + (size_t)k * N3_ENTRY_BYTES;
            heard_alive(reader, state, entry[0]);
            if (entry[1] == N3_SENDER_READER) {
                learn_reader(reader, state, entry[0], entry + 2);
            }
        }
    }
}

static void keep(n3_reader_state_t *state, uint8_t index, const uint8_t *message, size_t len)
{
    uint8_t *frame = state->kept;
    uint8_t s;
    if (len > N3_RADIO_FRAME_BYTES || state->kept_len[index] == FROM_MEMORY) {
        return;
    }
    for (s = 0; s < index; s++) {
        frame += state->kept_len[s] == FROM_MEMORY ? 0 : N3_RADIO_FRAME_BYTES;
    }
    memcpy(frame, message, len);
    state->kept_len[index] = (uint8_t)len;
}

/* This tick's messages: the first acceptable ports message per sender is kept (section 12's rule). */
static void hear(const n3_reader_t *reader, n3_reader_state_t *state, const uint8_t *const *heard,
                 const size_t *heard_len, size_t n_heard)
{
    const n3_receiver_t *receiver = &reader->receiver;
    n3_round_t round;
    size_t i;

    (void)n3_receiver_begin(receiver, &round, state->features, state->round, n3_round_bytes(receiver));
    round.muted = state->muted;
    for (i = 0; i < n_heard; i++) {
        n3_header_t header;
        uint8_t index = 255;
        if (heard[i] == NULL) {
            continue;
        }
        if (n3_receiver_hear(receiver, &round, state->features, heard[i], heard_len[i]) == N3_OK) {
            if (n3_message_check(heard[i], heard_len[i], &header) == N3_OK) {
                index = sender_index(receiver, header.sender_id);
            }
            if (index < receiver->n_senders) {
                state->heard_at[index] = state->counters.ticks;
                keep(state, index, heard[i], heard_len[i]);
            }
        } else if (heard_len[i] > N3_HEADER_BYTES) {
            hear_other(reader, state, heard[i], heard_len[i]);
        }
    }
}

/* The receiver rule over the codes of the device's own views, then over the kept messages of senders neither muted nor
 * expired: a view read from memory is not read again from a message. */
static void decide(const n3_reader_t *reader, n3_reader_state_t *state, const n3_view_codes_t *own, size_t n_own)
{
    const n3_receiver_t *receiver = &reader->receiver;
    const uint8_t *frame = state->kept;
    n3_round_t round;
    size_t k;
    uint8_t s;

    (void)n3_receiver_begin(receiver, &round, state->features, state->round, n3_round_bytes(receiver));
    round.muted = state->muted;
    for (k = 0; k < n_own; k++) {
        (void)n3_receiver_read(receiver, &round, state->features, &own[k]);
    }
    for (s = 0; s < receiver->n_senders; s++) {
        if (state->kept_len[s] == FROM_MEMORY) {
            continue;
        }
        if (state->kept_len[s] != 0 && fresh(reader, state, state->heard_at[s])) {
            (void)n3_receiver_hear(receiver, &round, state->features, frame, state->kept_len[s]);
        }
        frame += N3_RADIO_FRAME_BYTES;
    }
    state->used = 0;
    for (s = 0; s < receiver->n_senders; s++) {
        state->used = (uint8_t)(state->used + ((round.heard[s >> 3] >> (s & 7u)) & 1u));
    }
    if (state->used == 0) {
        state->decision = N3_NO_DECISION;
    } else if (reader->learns && reader->kind == N3_LEARN_ACTS) {
        (void)n3_receiver_means(receiver, &round, state->features);
        state->decision = 0; /* its value is 16l's: n3_acting_tick */
    } else if (reader->learns) {
        (void)n3_receiver_means(receiver, &round, state->features);
        reader_input(reader, state);
        state->decision = n3_reader_decides(reader, state, state->input);
    } else {
        state->decision = (uint8_t)n3_receiver_decide(receiver, &round, state->features, state->logits32);
    }
}

/* Active unless a known reader of the task with a lower sender id was heard within 2 x heartbeat ticks. */
static uint8_t is_active(const n3_reader_t *reader, const n3_reader_state_t *state)
{
    uint8_t k;
    for (k = 0; k < state->n_known && k < N3_MAX_KNOWN_READERS; k++) {
        if (state->known_id[k] < reader->sender_id && fresh(reader, state, state->known_at[k])) {
            return 0;
        }
    }
    return 1;
}

const uint8_t *n3_reader_present(const n3_reader_t *reader, const n3_reader_state_t *state)
{
    return state->round + (reader->receiver.n_senders + 7u) / 8u; /* n3_receiver_begin's layout, as decide left it */
}

int n3_reader_step(const n3_reader_t *reader, n3_reader_state_t *state, const n3_now_t *now, const uint8_t *const *heard,
                     const size_t *heard_len, size_t n_heard, uint8_t *out, size_t out_len, size_t *written,
                     n3_reader_report_t *report)
{
    return n3_reader_step_own(reader, state, now, NULL, 0, heard, heard_len, n_heard, out, out_len, written, report);
}

int n3_reader_step_own(const n3_reader_t *reader, n3_reader_state_t *state, const n3_now_t *now,
                       const n3_view_codes_t *own, size_t n_own, const uint8_t *const *heard, const size_t *heard_len,
                       size_t n_heard, uint8_t *out, size_t out_len, size_t *written, n3_reader_report_t *report)
{
    uint16_t trace;
    uint8_t active;
    int status = usable(reader, state);

    if (status != N3_OK && reader != NULL && state != NULL) {
        return status;
    }
    if (status != N3_OK || now == NULL || out == NULL || written == NULL || report == NULL ||
        (n_own != 0 && own == NULL) || (n_heard != 0 && (heard == NULL || heard_len == NULL))) {
        return N3_ERR_ARGUMENT;
    }
    if (out_len < N3_DECISION_BYTES) {
        return N3_ERR_BUFFER;
    }
    trace = n3_counters_at(&state->counters, now);
    hear(reader, state, heard, heard_len, n_heard);
    decide(reader, state, own, n_own);
    if (reader->moments != 0) {
        keep_moment(reader, state);
    }
    active = is_active(reader, state);
    *written = 0;
    memset(report, 0, sizeof *report);
    if (active && state->decision != N3_NO_DECISION &&
        (!state->has_announced || state->decision != state->announced || !state->active)) {
        const uint16_t sequence = n3_counters_transmitted(&state->counters, 1);
        state->active = active;
        state->has_announced = 1;
        state->announced = state->decision;
        out[0] = reader->sender_id;
        out[1] = N3_SENDER_READER;
        out[2] = (uint8_t)(sequence & 0xFF);
        out[3] = (uint8_t)(sequence >> 8);
        out[4] = 0;
        out[5] = N3_KIND_DECISION;
        out[6] = (uint8_t)(trace & 0xFF);
        out[7] = (uint8_t)(trace >> 8);
        n3_reader_card(reader, state, out + N3_HEADER_BYTES);
        *written = N3_DECISION_BYTES;
        report->sent = N3_KIND_DECISION;
    }
    state->active = active;
    report->decision = state->decision;
    report->role = active ? N3_ROLE_ACTIVE : 0;
    report->used = state->used;
    n3_reader_card(reader, state, report->card);
    return N3_OK;
}
