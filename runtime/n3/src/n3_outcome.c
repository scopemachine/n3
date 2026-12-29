/* What each class of an output that decides is worth, learnt from a reward (arithmetic.md, 16n). */
#include <string.h>

#include "n3_outcome.h"

#define RATE 26   /* the share of its error a judged moment removes, in 1/256 */
#define TOLD 128  /* the same, for what another class would have brought */
#define WHOLE 256 /* a word is taken at once */
#define Q_STEP 32 /* how far the usual moves a tick, in 1/256 of an input's unit */
#define Q_UNIT 256
#define Q_LIMIT (511L * Q_UNIT)
#define X_BIAS 64
#define PASSING 4 /* a moment is passing when it stands out this many times less */
#define START_SCALE 16384 /* 2^14, as 16e's */

static int64_t clamped(int64_t value, int64_t most)
{
    return value > most ? most : value < -most ? -most : value;
}

int n3_outcome_fits(const n3_reader_t *reader)
{
    return reader->learns && reader->kind == N3_LEARN_STEPS && reader->rebase_shift == 0 && reader->confirm == 0 &&
           reader->receiver.n_classes >= 2 && reader->receiver.n_features <= N3_OUTCOME_FEATURES;
}

static size_t weights_of(const n3_reader_t *reader)
{
    return (size_t)reader->receiver.n_features * reader->receiver.n_classes;
}

size_t n3_outcome_bytes(const n3_reader_t *reader)
{
    const size_t features = reader->receiver.n_features;
    return 8u * reader->receiver.n_classes + 4u * (weights_of(reader) + features) + 2u * N3_OUTCOME_OPEN * features;
}

void n3_outcome_start(const n3_reader_t *reader, n3_reader_state_t *state, n3_outcome_t *outcome, void *memory, uint32_t window)
{
    const size_t features = reader->receiver.n_features;
    int16_t *inputs;
    uint8_t k;
    memset(outcome, 0, sizeof *outcome);
    memset(memory, 0, n3_outcome_bytes(reader));
    outcome->window = window;
    outcome->bias = memory;
    outcome->weights = (int32_t *)(void *)(outcome->bias + reader->receiver.n_classes);
    outcome->usual = outcome->weights + weights_of(reader);
    inputs = (int16_t *)(void *)(outcome->usual + features);
    for (k = 0; k < N3_OUTCOME_OPEN; k++) {
        outcome->open[k].input = inputs + k * features;
    }
    state->outcome = outcome;
    (void)n3_reader_forget(reader, state);
}

void n3_outcome_forget(const n3_reader_t *reader, n3_outcome_t *outcome)
{
    const n3_receiver_t *r = &reader->receiver;
    size_t k;
    uint8_t c;
    for (k = 0; k < weights_of(reader); k++) {
        outcome->weights[k] = (int32_t)r->weights[k] * START_SCALE;
    }
    for (c = 0; c < r->n_classes; c++) {
        outcome->bias[c] = clamped((int64_t)r->bias[c] * START_SCALE, N3_OUTCOME_B_MAX);
    }
    outcome->held = 0;
}

void n3_outcome_add(const n3_reader_t *reader, const n3_outcome_t *outcome, const int16_t *input, int64_t *logits)
{
    const uint8_t classes = reader->receiver.n_classes;
    uint16_t j;
    uint8_t c;
    for (c = 0; c < classes; c++) {
        logits[c] += outcome->bias[c];
    }
    for (j = 0; j < reader->receiver.n_features; j++) {
        for (c = 0; c < classes; c++) {
            logits[c] += (int64_t)outcome->weights[(size_t)j * classes + c] * input[j];
        }
    }
}

static int64_t worth_of(const n3_reader_t *reader, const n3_outcome_t *outcome, const int16_t *input, uint8_t c)
{
    int64_t sum = outcome->bias[c];
    uint16_t j;
    for (j = 0; j < reader->receiver.n_features; j++) {
        sum += (int64_t)outcome->weights[(size_t)j * reader->receiver.n_classes + c] * input[j];
    }
    return sum;
}

/* --- the usual, and how far a moment stands out from it ------------------------------------------------------------- */

static int32_t from_usual(const n3_outcome_t *outcome, const int16_t *input, uint16_t j)
{
    return (int32_t)(input[j] - n3_rdiv(outcome->usual[j], Q_UNIT));
}

static uint32_t stands_out(const n3_reader_t *reader, const n3_outcome_t *outcome, const int16_t *input)
{
    uint32_t size = X_BIAS * X_BIAS; /* below 2^29 at its features */
    uint16_t j;
    for (j = 0; j < reader->receiver.n_features; j++) {
        const int32_t far = from_usual(outcome, input, j);
        size += (uint32_t)(far * far);
    }
    return size;
}

static void move_usual(const n3_reader_t *reader, n3_outcome_t *outcome, const int16_t *input)
{
    uint16_t j;
    for (j = 0; j < reader->receiver.n_features; j++) {
        const int32_t now = input[j] * Q_UNIT;
        outcome->usual[j] = outcome->started ? outcome->usual[j] + (int32_t)clamped(now - outcome->usual[j], Q_STEP) : now;
    }
    outcome->started = 1;
}

/* What class c gives at an input, moved by `step` in 1/256 of e: its weights by how far each feature is from the usual, and its
 * bias by what is left, so what is always there takes almost none. Returns the bias. */
static int64_t move(const n3_reader_t *reader, const n3_outcome_t *outcome, int32_t *weights, int64_t bias, const int16_t *input,
                    uint8_t c, int64_t e, int64_t step)
{
    const int64_t whole = (int64_t)WHOLE * stands_out(reader, outcome, input);
    int64_t left = n3_rdiv(step * e, WHOLE);
    uint16_t j;
    for (j = 0; j < reader->receiver.n_features; j++) {
        int32_t *w = &weights[(size_t)j * reader->receiver.n_classes + c];
        const int64_t moved = clamped(*w + n3_rdiv(step * from_usual(outcome, input, j) * e, whole), N3_OUTCOME_W_MAX);
        left -= (moved - *w) * input[j];
        *w = (int32_t)moved;
    }
    return bias + left;
}

static void move_worth(const n3_reader_t *reader, n3_outcome_t *outcome, const int16_t *input, uint8_t c, int64_t e, int64_t step)
{
    outcome->bias[c] = clamped(move(reader, outcome, outcome->weights, outcome->bias[c], input, c, e, step), N3_OUTCOME_B_MAX);
}

/* --- the moments that wait for what follows them -------------------------------------------------------------------- */

static n3_open_moment_t *open_at(n3_outcome_t *outcome, uint8_t age) /* 0 the newest */
{
    return &outcome->open[(outcome->first + outcome->held - 1u - age) % N3_OUTCOME_OPEN];
}

static void drop_oldest(n3_outcome_t *outcome)
{
    outcome->first = (uint8_t)((outcome->first + 1u) % N3_OUTCOME_OPEN);
    outcome->held--;
}

/* The one before the newest goes, so that what waits longer reaches the end of its window. */
static void make_room(n3_outcome_t *outcome)
{
    n3_open_moment_t *newest = open_at(outcome, 0), *let_go = open_at(outcome, 1);
    const n3_open_moment_t freed = *let_go; /* each place owns its input's memory: they change places, whole */
    *let_go = *newest;
    *newest = freed;
    outcome->held--;
}

static void begin(const n3_reader_t *reader, n3_open_moment_t *moment, const int16_t *input, uint32_t size)
{
    memcpy(moment->input, input, reader->receiver.n_features * sizeof *input);
    moment->size = size;
    moment->felt = 0;
    moment->ticks = 0;
}

/* A choice that was done: one that goes on is one moment, where it stood out most; another opens its own. */
static void chose(const n3_reader_t *reader, n3_outcome_t *outcome, const int16_t *input, uint8_t c)
{
    const uint32_t size = stands_out(reader, outcome, input);
    n3_open_moment_t *newest = open_at(outcome, 0);
    if (outcome->held > 0 && !newest->carried_out) {
        if (newest->chosen == c) {
            if (size > newest->size && !newest->passing) {
                begin(reader, newest, input, size);
            } else if (size < newest->size / PASSING) {
                newest->passing = 1;
            }
            return;
        }
        outcome->held--; /* it changed its mind: what follows is the new choice's */
    }
    if (outcome->held == N3_OUTCOME_OPEN) {
        make_room(outcome);
    }
    outcome->held++;
    newest = open_at(outcome, 0);
    begin(reader, newest, input, size);
    newest->chosen = c;
    newest->carried_out = newest->passing = 0;
}

void n3_outcome_lived(const n3_reader_t *reader, const n3_reader_state_t *state, const uint8_t *done, int32_t felt, uint32_t skipped)
{
    n3_outcome_t *outcome = state->outcome;
    uint8_t k;
    if (done != NULL && *done == N3_NO_DECISION) {
        if (outcome->held > 0) {
            open_at(outcome, 0)->carried_out = 1;
        }
    } else if (state->decision != N3_NO_DECISION) {
        move_usual(reader, outcome, state->input);
        chose(reader, outcome, state->input, done != NULL ? *done : state->decision);
    }
    for (k = 0; k < outcome->held; k++) {
        n3_open_moment_t *moment = open_at(outcome, k);
        const uint64_t ticks = (uint64_t)moment->ticks + skipped + 1u;
        moment->felt += felt;
        moment->ticks = ticks > UINT32_MAX ? UINT32_MAX : (uint32_t)ticks;
    }
}

int n3_outcome_would(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t instead, int32_t amount)
{
    n3_outcome_t *outcome = state->outcome;
    uint8_t k;
    for (k = 0; k < outcome->held; k++) {
        const n3_open_moment_t *moment = open_at(outcome, k);
        if (moment->carried_out) {
            const int64_t e = clamped(amount, N3_OUTCOME_MAX) * N3_OUTCOME_ONE - worth_of(reader, outcome, moment->input, instead);
            move_worth(reader, outcome, moment->input, instead, e, TOLD);
            return 1;
        }
    }
    return 0;
}

const n3_open_moment_t *n3_outcome_due(n3_outcome_t *outcome)
{
    const n3_open_moment_t *oldest = &outcome->open[outcome->first];
    if (outcome->held == 0 || oldest->ticks < outcome->window) {
        return NULL;
    }
    drop_oldest(outcome); /* what it holds stands until the next tick opens one */
    return oldest;
}

void n3_outcome_judge(const n3_reader_t *reader, n3_reader_state_t *state, const n3_open_moment_t *moment, n3_seen_reward_t *seen)
{
    n3_outcome_t *outcome = state->outcome;
    const uint8_t c = moment->chosen;
    seen->ago = moment->ticks;
    seen->felt = moment->felt;
    seen->chosen = c;
    seen->judged++;
    seen->before = worth_of(reader, outcome, moment->input, c);
    move_worth(reader, outcome, moment->input, c, clamped(moment->felt, N3_OUTCOME_MAX) * N3_OUTCOME_ONE - seen->before, RATE);
    seen->after = worth_of(reader, outcome, moment->input, c);
}

/* --- what a person says ------------------------------------------------------------------------------------------------ */

static void move_said(const n3_reader_t *reader, n3_reader_state_t *state, const int16_t *input, uint8_t c, int64_t e)
{
    const int64_t bias = move(reader, state->outcome, state->weights, state->bias[c], input, c, e, WHOLE);
    state->bias[c] = (int32_t)clamped(bias, INT32_MAX);
}

static int64_t larger(int64_t a, int64_t b)
{
    return a > b ? a : b;
}

static int64_t smaller(int64_t a, int64_t b)
{
    return a < b ? a : b;
}

/* How far a class is behind the best of the others at a moment: in what was said, in what each is worth, in both. */
typedef struct {
    int64_t said, worth, logit;
    int decided; /* it is the one the readout decides */
} n3_behind_t;

static n3_behind_t behind_others(const n3_reader_t *reader, const n3_outcome_t *outcome, const int16_t *input, const int64_t *said,
                                 uint8_t right)
{
    const int64_t own = worth_of(reader, outcome, input, right);
    n3_behind_t behind = {INT64_MIN, INT64_MIN, INT64_MIN, 1};
    uint8_t c;
    for (c = 0; c < reader->receiver.n_classes; c++) {
        if (c != right) {
            const int64_t in_said = said[c] - said[right], in_worth = worth_of(reader, outcome, input, c) - own;
            behind.said = larger(behind.said, in_said);
            behind.worth = larger(behind.worth, in_worth);
            behind.logit = larger(behind.logit, in_said + in_worth);
            behind.decided = behind.decided && in_said + in_worth < (right < c); /* a tie is the lowest class's */
        }
    }
    return behind;
}

/* How far what was said comes to lead: by its source's whole weight when nothing was said against it there; else a share of the
 * way with those before it, never less than turns the answer, nor more than that weight. */
static int64_t lead_of(n3_reader_state_t *state, const n3_behind_t *behind, int64_t weight)
{
    const int64_t whole_way = weight + behind->logit;
    int64_t turns, step;
    if (behind->said <= 0) {
        return weight;
    }
    state->lessons += state->lessons < UINT32_MAX;
    turns = WHOLE * behind->logit / whole_way + 2;
    step = smaller(larger(n3_rdiv(WHOLE, (int64_t)state->lessons + 1), turns), WHOLE);
    return smaller(n3_rdiv(step * whole_way, WHOLE) - behind->logit + behind->worth, weight);
}

int n3_outcome_told(const n3_reader_t *reader, n3_reader_state_t *state, const n3_moment_t *moment, uint8_t right, uint16_t units)
{
    const uint8_t classes = reader->receiver.n_classes;
    int64_t *said = state->logits, lead, miss, top, mean = 0;
    n3_behind_t behind;
    uint8_t c;
    if (moment->decision == N3_NO_DECISION) {
        return 0;
    }
    n3_reader_said(reader, state, moment->input, said);
    behind = behind_others(reader, state->outcome, moment->input, said, right);
    if (behind.decided) {
        return 0;
    }
    lead = lead_of(state, &behind, (int64_t)units * N3_OUTCOME_ONE);
    miss = lead + behind.said;
    if (miss <= 0) {
        return 0;
    }
    top = said[right] + miss / 2;
    for (c = 0; c < classes; c++) {
        mean += c == right ? top : smaller(said[c], top - lead);
    }
    mean = n3_rdiv(mean, classes); /* taken off all, it changes no difference, and keeps them from sinking together */
    for (c = 0; c < classes; c++) {
        move_said(reader, state, moment->input, c, (c == right ? top : smaller(said[c], top - lead)) - mean - said[c]);
    }
    return 1;
}

/* --- its part of a snapshot (arithmetic.md, 16i) ---------------------------------------------------------------------- */

size_t n3_outcome_snapshot_bytes(const n3_reader_t *reader)
{
    return 4u * weights_of(reader) + 8u * reader->receiver.n_classes + 4u * reader->receiver.n_features + 4u;
}

static uint8_t *put(uint8_t *at, const void *field, size_t bytes)
{
    memcpy(at, field, bytes);
    return at + bytes;
}

static const uint8_t *take(const uint8_t *at, void *field, size_t bytes)
{
    memcpy(field, at, bytes);
    return at + bytes;
}

uint8_t *n3_outcome_put(const n3_reader_t *reader, const n3_outcome_t *outcome, uint8_t *out)
{
    out = put(out, outcome->weights, 4u * weights_of(reader));
    out = put(out, outcome->bias, 8u * (size_t)reader->receiver.n_classes);
    out = put(out, outcome->usual, 4u * (size_t)reader->receiver.n_features);
    memset(out, 0, 4);
    out[0] = outcome->started;
    return out + 4;
}

int n3_outcome_valid(const n3_reader_t *reader, const uint8_t *in)
{
    size_t k;
    for (k = 0; k < weights_of(reader); k++, in += 4) {
        if (clamped((int32_t)n3_rd32(in), N3_OUTCOME_W_MAX) != (int32_t)n3_rd32(in)) {
            return N3_ERR_BUNDLE;
        }
    }
    for (k = 0; k < reader->receiver.n_classes; k++) {
        int64_t bias;
        in = take(in, &bias, 8);
        if (clamped(bias, N3_OUTCOME_B_MAX) != bias) {
            return N3_ERR_BUNDLE;
        }
    }
    for (k = 0; k < reader->receiver.n_features; k++, in += 4) {
        if (clamped((int32_t)n3_rd32(in), Q_LIMIT) != (int32_t)n3_rd32(in)) {
            return N3_ERR_BUNDLE;
        }
    }
    return in[0] <= 1 && in[1] == 0 && in[2] == 0 && in[3] == 0 ? N3_OK : N3_ERR_BUNDLE;
}

void n3_outcome_take(const n3_reader_t *reader, n3_outcome_t *outcome, const uint8_t *in)
{
    in = take(in, outcome->weights, 4u * weights_of(reader));
    in = take(in, outcome->bias, 8u * (size_t)reader->receiver.n_classes);
    in = take(in, outcome->usual, 4u * (size_t)reader->receiver.n_features);
    outcome->started = in[0];
    outcome->held = 0;
}
