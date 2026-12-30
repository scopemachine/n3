/* A reader that acts (spec/arithmetic.md, section 16l): teaching, then a value every tick from its readout, rebased only
 * behind the gate; targets kept as rows while teaching and taken at once while acting, sides along a trace; refits at
 * taught and at a take-up. */
#include <string.h>

#include "n3_internal.h"

#define ACTING_MARK 0x6E33AC75u
#define ROWS_MARK 0x6E33A0B5u
#define V 256                       /* the readout's fraction */
#define W_MAX (1LL << 24)
#define B_MAX (1LL << 40)
#define X_BIAS 64
#define X_LIMIT 511
#define RIDGE 1049                  /* P_A: 0.001 x 64^2 x 2^8 */
#define N_ROWS (1u << 24)           /* N_A */
#define UNIT_ROWS 8000u             /* R: the rows a unit of 1 holds */
#define GOLDEN 2654435761u          /* 2^32 over the golden ratio */
#define BAR 154                     /* 0.6 of the reference's deviation, in 1/256 */
#define S_MIN (4 * 256)
#define TRACE 230
#define STEP_FULL 256
#define Q 20                        /* the fraction of L */
#define ONE_Q (1LL << Q)
#define L_LIMIT (1LL << 28)
#define SOLVE_LIMIT (1LL << 34)
#define VALUE_ROW (511LL * 32768)   /* a row's entry times a target is below it */
#define S_ROW 511LL

static int64_t clamp64(int64_t v, int64_t lo, int64_t hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}

static int acts(const n3_reader_t *reader)
{
    return reader->learns && reader->kind == N3_LEARN_ACTS;
}

/* Arguments, the reader's kind, the states' marks: the checks every entry point makes, in this order. */
static int checked(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_acting_t *acting)
{
    const int status = n3_reader_usable(reader, state);
    if (status != N3_OK) {
        return status;
    }
    if (acting == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!acts(reader)) {
        return N3_ERR_MISSING;
    }
    return acting->mark == ACTING_MARK ? N3_OK : N3_ERR_STATE;
}

static int rows_ours(const n3_reader_t *reader, const n3_rows_t *rows)
{
    return rows->mark == ROWS_MARK && rows->d == reader->receiver.n_features + 1u;
}

size_t n3_acting_bytes(const n3_reader_t *reader)
{
    const uint16_t features = reader != NULL ? reader->receiver.n_features : 0;
    if (reader == NULL || !acts(reader) || features == 0) {
        return 0;
    }
    return (size_t)reader->receiver.n_groups + (size_t)features * 4u * 7u + (size_t)features * 8u * 4u +
           (size_t)features * 2u + (size_t)(features + 1u) * 2u + 64u;
}

int n3_acting_start(const n3_reader_t *reader, n3_acting_t *acting, void *memory, size_t bytes,
                    const uint8_t *group_input)
{
    const uint16_t features = reader != NULL ? reader->receiver.n_features : 0;
    uint8_t *at, g;
    uint16_t j;
    const size_t need = n3_acting_bytes(reader);
    if (reader == NULL || acting == NULL || memory == NULL || !n3_aligned8(memory)) {
        return N3_ERR_ARGUMENT;
    }
    if (!acts(reader)) {
        return N3_ERR_MISSING;
    }
    if (bytes < need) {
        return N3_ERR_BUFFER;
    }
    memset(memory, 0, need);
    memset(acting, 0, sizeof *acting);
    acting->mark = ACTING_MARK;
    acting->phase = N3_PHASE_TEACHING;
    acting->value = reader->act.safe;
    acting->group_input = memory;
    at = acting->group_input + reader->receiver.n_groups;
    at = (uint8_t *)(((uintptr_t)at + 3u) & ~(uintptr_t)3u);
    acting->weights_fit = (int32_t *)(void *)at;
    at += (size_t)features * sizeof(int32_t);
    acting->mean = (int32_t *)(void *)at;
    at += (size_t)features * sizeof(int32_t);
    at = (uint8_t *)(((uintptr_t)at + 7u) & ~(uintptr_t)7u);
    acting->mean_accumulator = (int64_t *)(void *)at;
    at += (size_t)features * sizeof(int64_t);
    acting->square = (int64_t *)(void *)at;
    at += (size_t)features * sizeof(int64_t);
    acting->reference_mean = (int32_t *)(void *)at;
    at += (size_t)features * sizeof(int32_t);
    acting->reference_deviation = (int32_t *)(void *)at;
    at += (size_t)features * sizeof(int32_t);
    acting->own_mean = (int32_t *)(void *)at;
    at += (size_t)features * sizeof(int32_t);
    acting->own_deviation = (int32_t *)(void *)at;
    at += (size_t)features * sizeof(int32_t);
    at = (uint8_t *)(((uintptr_t)at + 7u) & ~(uintptr_t)7u);
    acting->sum_f = (int64_t *)(void *)at;
    at += (size_t)features * sizeof(int64_t);
    acting->sum_ff = (int64_t *)(void *)at;
    at += (size_t)features * sizeof(int64_t);
    acting->trace = (int32_t *)(void *)at;
    at += (size_t)features * sizeof(int32_t);
    acting->deviation = (int16_t *)(void *)at;
    at += (size_t)features * sizeof(int16_t);
    acting->gain = (uint16_t *)(void *)at;
    for (j = 0; j <= features; j++) {
        acting->gain[j] = STEP_FULL;
    }
    for (g = 0; g < reader->receiver.n_groups; g++) {
        acting->group_input[g] = group_input != NULL ? group_input[g] : g;
    }
    return N3_OK;
}

static size_t triangle(uint16_t d)
{
    return (size_t)d * (d + 1u) / 2u;
}

/* E: G of `count` rows is kept in units of 2^E (16l, "The rows' unit"). */
static uint8_t rows_unit(uint32_t count)
{
    uint8_t e = 0;
    while (count > UNIT_ROWS << e) { /* count is at most N_ROWS, so e is at most 12 */
        e++;
    }
    return e;
}

size_t n3_rows_bytes(const n3_reader_t *reader)
{
    const size_t d = reader != NULL ? reader->receiver.n_features + 1u : 0;
    return reader == NULL || !acts(reader) || d > N3_ACT_FEATURES + 1u
               ? 0
               : (16u * d + 4u * triangle((uint16_t)d) + 7u) & ~(size_t)7u;
}

void n3_rows_clear(const n3_reader_t *reader, n3_rows_t *rows)
{
    memset(rows->sum, 0, n3_rows_bytes(reader));
    rows->count = 0;
}

int n3_rows_start(const n3_reader_t *reader, n3_rows_t *rows, void *memory, size_t bytes)
{
    size_t need;
    if (reader == NULL || rows == NULL || memory == NULL || !n3_aligned8(memory)) {
        return N3_ERR_ARGUMENT;
    }
    if (!acts(reader)) {
        return N3_ERR_MISSING;
    }
    need = n3_rows_bytes(reader);
    if (need == 0) {
        return N3_ERR_UNSUPPORTED;
    }
    if (bytes < need) {
        return N3_ERR_BUFFER;
    }
    memset(memory, 0, need);
    memset(rows, 0, sizeof *rows);
    rows->mark = ROWS_MARK;
    rows->d = (uint16_t)(reader->receiver.n_features + 1u);
    rows->sum = memory;
    rows->cross = rows->sum + rows->d;
    rows->gram = (int32_t *)(void *)(rows->cross + rows->d);
    return N3_OK;
}

static int64_t entry(const uint8_t *at, size_t k)
{
    int64_t v;
    memcpy(&v, at + 8u * k, 8u);
    return v;
}

/* 16l's bounds on rows, read through bytes: the kept rows and a snapshot's lie alike. */
static int rows_within(uint32_t count, const uint8_t *sum, const uint8_t *cross, const uint8_t *gram, uint16_t d)
{
    const int64_t n = count;
    int64_t unit, most;
    uint16_t i, l;
    if (count > N_ROWS || d > N3_ACT_FEATURES + 1u) {
        return 0;
    }
    unit = (int64_t)1 << rows_unit(count);
    most = (S_ROW * S_ROW + unit - 1) * n;
    for (i = 0; i < d; i++) {
        const int64_t s = entry(sum, i), x = entry(cross, i);
        if (s > S_ROW * n || s < -S_ROW * n || x > VALUE_ROW * n || x < -VALUE_ROW * n) {
            return 0;
        }
        for (l = i; l < d; l++) {
            int32_t g;
            memcpy(&g, gram + 4u * n3_pair(i, l, d), 4u);
            if (g * unit > most || g * unit < (i == l ? 0 : -most)) {
                return 0;
            }
        }
    }
    return 1;
}

int n3_rows_check(const n3_reader_t *reader, const n3_rows_t *rows)
{
    if (reader == NULL || rows == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!acts(reader)) {
        return N3_ERR_MISSING;
    }
    if (!rows_ours(reader, rows) || !rows_within(rows->count, (const uint8_t *)rows->sum,
                                                 (const uint8_t *)rows->cross, (const uint8_t *)rows->gram, rows->d)) {
        return N3_ERR_STATE;
    }
    return N3_OK;
}

/* --- a snapshot's rows (16i): d, 2 bytes 0, the count, s, the cross and G's upper triangle ------------------------ */

size_t n3_rows_snapshot_bytes(const n3_reader_t *reader)
{
    const uint16_t d = (uint16_t)(reader->receiver.n_features + 1u);
    return 8u + 16u * d + 4u * triangle(d);
}

uint8_t *n3_rows_put(const n3_rows_t *rows, uint8_t *out)
{
    memcpy(out, &rows->d, 2u);
    out[2] = 0;
    out[3] = 0;
    memcpy(out + 4, &rows->count, 4u);
    memcpy(out + 8, rows->sum, 8u * rows->d);
    memcpy(out + 8 + 8u * rows->d, rows->cross, 8u * rows->d);
    memcpy(out + 8 + 16u * rows->d, rows->gram, 4u * triangle(rows->d));
    return out + 8 + 16u * rows->d + 4u * triangle(rows->d);
}

int n3_rows_valid(const n3_reader_t *reader, const uint8_t *in)
{
    const uint16_t d = n3_rd16(in);
    uint32_t count;
    memcpy(&count, in + 4, 4u);
    if (!acts(reader) || d != reader->receiver.n_features + 1u || in[2] != 0 || in[3] != 0 ||
        !rows_within(count, in + 8, in + 8 + 8u * d, in + 8 + 16u * d, d)) {
        return N3_ERR_BUNDLE;
    }
    return N3_OK;
}

void n3_rows_take(const n3_reader_t *reader, n3_rows_t *rows, const uint8_t *in)
{
    n3_rows_clear(reader, rows);
    memcpy(&rows->count, in + 4, 4u);
    memcpy(rows->sum, in + 8, 8u * rows->d);
    memcpy(rows->cross, in + 8 + 8u * rows->d, 8u * rows->d);
    memcpy(rows->gram, in + 8 + 16u * rows->d, 4u * triangle(rows->d));
}

/* --- the tick ---------------------------------------------------------------------------------------------------- */

static void empty_sums(const n3_reader_t *reader, n3_acting_t *acting)
{
    memset(acting->sum_f, 0, (size_t)reader->receiver.n_features * sizeof(int64_t));
    memset(acting->sum_ff, 0, (size_t)reader->receiver.n_features * sizeof(int64_t));
    acting->reference_ticks = 0;
}

/* Feature j's mean and deviation, in 1/256, over the `k` ticks summed. */
static void statistics_of(const n3_acting_t *acting, uint16_t j, int64_t k, int32_t *mean_of, int32_t *deviation_of)
{
    const int64_t mean = n3_rdiv(acting->sum_f[j] * 256, k);
    const int64_t variance = n3_rdiv(acting->sum_ff[j] * 65536, k) - mean * mean;
    mean_of[j] = (int32_t)mean;
    deviation_of[j] = (int32_t)n3_isqrt((uint64_t)(variance > 0 ? variance : 0));
}

/* The mean and deviation, in 1/256, of the features summed since the sums were emptied; 0, taking none, with no tick.
 * The sums are emptied. */
static uint8_t take_statistics(const n3_reader_t *reader, n3_acting_t *acting, int32_t *mean_of, int32_t *deviation_of)
{
    const int64_t k = acting->reference_ticks;
    uint16_t j;
    for (j = 0; k > 0 && j < reader->receiver.n_features; j++) {
        statistics_of(acting, j, k, mean_of, deviation_of);
    }
    empty_sums(reader, acting);
    return k > 0;
}

uint8_t n3_acting_first_group(const n3_acting_t *acting, uint8_t g)
{
    uint8_t h = 0;
    while (acting->group_input[h] != acting->group_input[g]) {
        h++;
    }
    return h;
}

/* Group g's features, [*start, *start + *units), when it hears the input a look at one input looks at; else 0. */
static int looked_at(const n3_reader_t *reader, const n3_acting_t *acting, uint8_t g, uint16_t *start, uint16_t *units)
{
    if (acting->look_input == 0 ||
        acting->group_input[g] != acting->group_input[acting->look_input - 1u]) {
        return 0;
    }
    (void)n3_receiver_group_units(&reader->receiver, g, units);
    (void)n3_receiver_group_start(&reader->receiver, g, start);
    return 1;
}

/* A look at one input: its features take what it saw, when it saw a usable tick, as the unit's own (16l). */
static void take_input_statistics(const n3_reader_t *reader, n3_acting_t *acting)
{
    const int64_t k = acting->reference_ticks;
    uint8_t g;
    for (g = 0; k > 0 && g < reader->receiver.n_groups; g++) {
        uint16_t start = 0, units = 0, u;
        if (!looked_at(reader, acting, g, &start, &units)) {
            continue;
        }
        for (u = 0; u < units; u++) {
            statistics_of(acting, (uint16_t)(start + u), k, acting->own_mean, acting->own_deviation);
        }
    }
    empty_sums(reader, acting);
}

/* What a look saw is the unit's own, unless there is no teaching's reference to read it against. */
static void end_look(const n3_reader_t *reader, n3_acting_t *acting)
{
    acting->looking = 0;
    if (acting->look_input != 0) {
        take_input_statistics(reader, acting);
        acting->look_input = 0;
    } else if (acting->reference_set) {
        acting->own_set = take_statistics(reader, acting, acting->own_mean, acting->own_deviation);
    } else {
        acting->reference_set = take_statistics(reader, acting, acting->reference_mean, acting->reference_deviation);
    }
}

/* Every input heard has its features moved from the unit's usual, its own reference's or else the teaching's, by more
 * than BAR on average (16l, "The gate"). */
static uint8_t gate(const n3_reader_t *reader, const n3_acting_t *acting)
{
    const n3_receiver_t *r = &reader->receiver;
    const int32_t *const usual = acting->own_set ? acting->own_mean : acting->reference_mean;
    const int32_t *const spread = acting->own_set ? acting->own_deviation : acting->reference_deviation;
    uint8_t g, h, any = 0;
    for (g = 0; g < r->n_groups; g++) {
        int64_t moved = 0, features = 0;
        if (n3_acting_first_group(acting, g) != g) {
            continue; /* this input was counted with its first group */
        }
        for (h = g; h < r->n_groups; h++) {
            uint16_t u;
            if (acting->group_input[h] != acting->group_input[g]) {
                continue;
            }
            uint16_t units_h = 0, start_h = 0;
            (void)n3_receiver_group_units(r, h, &units_h);
            (void)n3_receiver_group_start(r, h, &start_h);
            for (u = 0; u < units_h; u++) {
                const uint16_t j = (uint16_t)(start_h + u);
                const int64_t away = acting->mean[j] - usual[j];
                const int64_t s = spread[j] > S_MIN ? spread[j] : S_MIN;
                moved += (away < 0 ? -away : away) * 256 / s;
                features++;
            }
        }
        if (features == 0) {
            continue;
        }
        if (moved <= (int64_t)BAR * features) {
            return 0;
        }
        any = 1;
    }
    return any;
}

/* The teaching mean in whole z (16l, "Its deviation"): the reference's mean, or 0 while it is not set. */
static int64_t teaching_mean(const n3_acting_t *acting, uint16_t j)
{
    return acting->reference_set ? n3_rdiv(acting->reference_mean[j], 256) : 0;
}

/* A feature `away` from a usual value of spread `spread` (both in 1/256), put on the teaching's scale. */
static int64_t as_taught(const n3_acting_t *acting, uint16_t j, int64_t away, int64_t spread)
{
    return n3_rdiv(acting->reference_mean[j] + away * acting->reference_deviation[j] / spread, 256);
}

/* A feature of this unit as the teaching's would have read it, from what this one saw when it looked. One that hardly
 * moved in either has no spread to scale by, and is only shifted. */
static int64_t as_the_taught_unit(const n3_acting_t *acting, uint16_t j, int64_t big)
{
    const int64_t away = big - acting->own_mean[j];
    if (acting->own_deviation[j] < S_MIN || acting->reference_deviation[j] < S_MIN) {
        return n3_rdiv(acting->reference_mean[j] + away, 256);
    }
    return as_taught(acting, j, away, acting->own_deviation[j]);
}

static void input(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting)
{
    const uint8_t r = reader->rebase_shift;
    const uint32_t every = r > 3 ? (uint32_t)1 << (r - 3) : 1;
    uint16_t j;
    for (j = 0; j < reader->receiver.n_features; j++) {
        const int32_t big = state->features[j] * 256;
        int64_t away;
        if (acting->running == 0) {
            acting->mean_accumulator[j] = (int64_t)big * ((int64_t)1 << r);
            acting->square[j] = 0;
        }
        acting->mean_accumulator[j] += big - (acting->mean_accumulator[j] >> r);
        acting->mean[j] = (int32_t)(acting->mean_accumulator[j] >> r);
        away = (int64_t)big - acting->mean[j];
        acting->square[j] += (away * away - acting->square[j]) >> r;
    }
    /* past its end the count goes on from half way, a multiple of every `every`: the gate keeps its beat for life */
    acting->running = acting->running < UINT32_MAX ? acting->running + 1 : (uint32_t)1 << 31;
    if (!acting->reference_set || acting->looking) {
        acting->gate_open = 0;
    } else if (acting->running >= ((uint32_t)1 << r) && acting->running % every == 0) {
        acting->gate_open = gate(reader, acting);
    }
    {
        const uint8_t *present = n3_reader_present(reader, state);
        uint8_t g;
        for (g = 0; g < reader->receiver.n_groups; g++) {
            uint16_t units_g = 0, start_g = 0, u;
            const int heard = present[g] != 0; /* else its features read 0 */
            (void)n3_receiver_group_units(&reader->receiver, g, &units_g);
            (void)n3_receiver_group_start(&reader->receiver, g, &start_g);
            for (u = 0; u < units_g; u++) {
                int64_t x;
                j = (uint16_t)(start_g + u);
                x = state->features[j];
                if (acting->gate_open) {
                    const int64_t sd = (int64_t)n3_isqrt((uint64_t)acting->square[j]);
                    const int64_t big = (int64_t)state->features[j] * 256;
                    x = as_taught(acting, j, big - acting->mean[j], sd > S_MIN ? sd : S_MIN);
                } else if (acting->own_set) {
                    x = as_the_taught_unit(acting, j, (int64_t)state->features[j] * 256);
                }
                state->input[j] = (int16_t)clamp64(x, -X_LIMIT, X_LIMIT);
                acting->deviation[j] =
                    (int16_t)(heard ? state->input[j] - teaching_mean(acting, j) : 0);
            }
        }
    }
}

static int64_t readout(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_acting_t *acting)
{
    int64_t y = acting->bias;
    uint16_t j;
    for (j = 0; j < reader->receiver.n_features; j++) {
        y += (int64_t)state->weights[j] * state->input[j];
    }
    return y;
}

/* Over ticks that did not run, the trace fades as over ticks that brought nothing (16j). */
static void fade_trace(const n3_reader_t *reader, n3_acting_t *acting, uint32_t skipped)
{
    const uint64_t share = n3_share_over((uint32_t)TRACE << 24, skipped);
    uint16_t j;
    for (j = 0; j < reader->receiver.n_features; j++) {
        acting->trace[j] = (int32_t)n3_faded_signed(acting->trace[j], share);
    }
}

int n3_acting_tick(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, const n3_now_t *now,
                   n3_acting_report_t *report)
{
    const n3_act_spec_t *a;
    const int status = checked(reader, state, acting);
    int64_t asked;
    uint16_t j;
    int look_ended;

    if (status != N3_OK) {
        return status;
    }
    if (now == NULL || report == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (now->skipped != 0) {
        fade_trace(reader, acting, now->skipped);
    }
    a = &reader->act;
    acting->usable = state->decision != N3_NO_DECISION;
    if (acting->usable) {
        input(reader, state, acting);
        if ((acting->phase == N3_PHASE_TEACHING || acting->looking) && acting->reference_ticks < N_ROWS) {
            for (j = 0; j < reader->receiver.n_features; j++) {
                acting->sum_f[j] += state->features[j];
                acting->sum_ff[j] += (int64_t)state->features[j] * state->features[j];
            }
            acting->reference_ticks++;
        }
    }
    look_ended = 0;
    if (acting->looking && --acting->look_left == 0) {
        look_ended = 1;
        end_look(reader, acting);
    }
    if (acting->phase == N3_PHASE_TEACHING) {
        asked = acting->has_target ? acting->target : a->safe;
    } else if (acting->usable) {
        asked = clamp64(n3_rdiv(readout(reader, state, acting), V), a->low, a->high);
    } else {
        asked = a->safe;
    }
    if (a->slew > 0) {
        asked = clamp64(asked, (int64_t)acting->value - a->slew, (int64_t)acting->value + a->slew);
    }
    acting->value = (int32_t)asked;
    if (acting->phase == N3_PHASE_ACTING && acting->usable) {
        for (j = 0; j < reader->receiver.n_features; j++) {
            acting->trace[j] = (int32_t)(n3_rdiv((int64_t)acting->trace[j] * TRACE, 256) + acting->deviation[j]);
        }
    }
    if (look_ended) { /* the trace starts at 0 when a look ends (16l) */
        memset(acting->trace, 0, (size_t)reader->receiver.n_features * sizeof(int32_t));
    }
    report->value = acting->value;
    report->phase = acting->phase;
    report->gate_open = acting->gate_open;
    report->usable = acting->usable;
    return N3_OK;
}

/* --- feedback ------------------------------------------------------------------------------------------------------ */

static int64_t row_entry(const n3_reader_state_t *state, uint16_t i)
{
    return i == 0 ? X_BIAS : state->input[i - 1u];
}

/* The step an input takes, in 1/256: the reader's step at the input's gain; input 0 is the bias, then the features
 * (16l, "The step's gains"). */
static int64_t step_of(const n3_reader_t *reader, const n3_acting_t *acting, uint16_t input)
{
    return n3_rdiv((int64_t)reader->step * acting->gain[input], STEP_FULL);
}

/* A row more, its products rounded into the unit its count gives (16l, "The rows' unit"). */
static void keep_row(const n3_reader_state_t *state, n3_rows_t *rows, int32_t target)
{
    const uint8_t e = rows_unit(rows->count + 1u);
    const uint32_t offset = e == 0 ? 0 : ((rows->count + 1u) * GOLDEN) >> (32u - e);
    int32_t *pair = rows->gram;
    uint16_t i, l;
    size_t k;
    if (e != rows_unit(rows->count)) {
        for (k = 0; k < triangle(rows->d); k++) {
            rows->gram[k] = (int32_t)n3_rdiv(rows->gram[k], 2);
        }
    }
    rows->count++;
    for (i = 0; i < rows->d; i++) {
        const int32_t ui = (int32_t)row_entry(state, i);
        rows->sum[i] += ui;
        rows->cross[i] += (int64_t)ui * target;
        for (l = i; l < rows->d; l++) {
            *pair++ += (ui * (int32_t)row_entry(state, l) + (int32_t)offset) >> e;
        }
    }
}

int n3_acting_target(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, n3_rows_t *rows,
                     int32_t target)
{
    const int status = checked(reader, state, acting);
    const uint16_t features = reader != NULL ? reader->receiver.n_features : 0;
    int64_t sum = (int64_t)X_BIAS * X_BIAS, den, error;
    uint16_t i;

    if (status != N3_OK) {
        return status;
    }
    if (rows == NULL || target < reader->act.low || target > reader->act.high) {
        return N3_ERR_ARGUMENT;
    }
    if (!rows_ours(reader, rows)) {
        return N3_ERR_STATE;
    }
    acting->target = target;
    acting->has_target = 1;
    if (!acting->usable) {
        return 0;
    }
    if (acting->phase == N3_PHASE_TEACHING && rows->count < N_ROWS) {
        keep_row(state, rows, target);
    }
    if (acting->phase == N3_PHASE_ACTING) {
        int64_t give_back = 0;
        for (i = 0; i < features; i++) {
            sum += (int64_t)acting->deviation[i] * acting->deviation[i];
        }
        den = STEP_FULL * sum;
        error = (int64_t)target * V - readout(reader, state, acting);
        for (i = 0; i < features; i++) {
            const int32_t before_w = state->weights[i];
            state->weights[i] = (int32_t)clamp64(
                before_w + n3_rdiv(step_of(reader, acting, (uint16_t)(i + 1u)) * acting->deviation[i] * error, den),
                -W_MAX, W_MAX);
            give_back += (int64_t)(state->weights[i] - before_w) * teaching_mean(acting, i);
        }
        acting->bias = clamp64(acting->bias - give_back +
                                   n3_rdiv(step_of(reader, acting, 0) * X_BIAS * X_BIAS * error, den),
                               -B_MAX, B_MAX);
    }
    return 1;
}

int n3_acting_gains(const n3_reader_t *reader, n3_acting_t *acting, const uint16_t *gains, uint16_t n)
{
    uint16_t j;
    if (reader == NULL || acting == NULL || gains == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!acts(reader)) {
        return N3_ERR_MISSING;
    }
    if (acting->mark != ACTING_MARK) {
        return N3_ERR_STATE;
    }
    if (n != reader->receiver.n_features + 1u) {
        return N3_ERR_ARGUMENT;
    }
    for (j = 0; j < n; j++) {
        if (gains[j] > STEP_FULL) {
            return N3_ERR_ARGUMENT;
        }
    }
    memcpy(acting->gain, gains, (size_t)n * sizeof(uint16_t));
    return N3_OK;
}

int n3_acting_input(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_acting_t *acting,
                    int64_t *readout_out, int16_t *deviation, uint16_t n)
{
    const int status = checked(reader, state, acting);
    if (status != N3_OK) {
        return status;
    }
    if (readout_out == NULL || deviation == NULL || n != reader->receiver.n_features) {
        return N3_ERR_ARGUMENT;
    }
    if (!acting->usable) {
        return 0;
    }
    *readout_out = readout(reader, state, acting);
    memcpy(deviation, acting->deviation, (size_t)n * sizeof(int16_t));
    return 1;
}

int n3_acting_side(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, int side)
{
    const int status = checked(reader, state, acting);
    int64_t sum = (int64_t)X_BIAS * X_BIAS, error;
    uint16_t j;

    if (status != N3_OK) {
        return status;
    }
    if (side != 1 && side != -1) {
        return N3_ERR_ARGUMENT;
    }
    if (reader->act.side_step == 0) {
        return N3_ERR_MISSING;
    }
    if (acting->phase == N3_PHASE_TEACHING) {
        return 0;
    }
    for (j = 0; j < reader->receiver.n_features; j++) {
        sum += (int64_t)acting->trace[j] * acting->trace[j];
    }
    error = -(int64_t)side * reader->act.side_step * V;
    {
        int64_t give_back = 0;
        for (j = 0; j < reader->receiver.n_features; j++) {
            const int32_t before_w = state->weights[j];
            state->weights[j] = (int32_t)clamp64(before_w + n3_rdiv(acting->trace[j] * error, sum), -W_MAX, W_MAX);
            give_back += (int64_t)(state->weights[j] - before_w) * teaching_mean(acting, j);
        }
        acting->bias = clamp64(acting->bias - give_back + n3_rdiv((int64_t)X_BIAS * X_BIAS * error, sum), -B_MAX,
                               B_MAX);
    }
    return 1;
}

/* --- the refit ----------------------------------------------------------------------------------------------------- */

/* The ridge on the target from the rows, over what is heard, into work->w; 0 when no rows or a bound did not hold. */
static int solve(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_rows_t *rows,
                 n3_refit_work_t *work)
{
    const uint16_t d = rows->d;
    const int64_t n = rows->count, unit = (int64_t)1 << rows_unit(rows->count);
    size_t k;
    uint16_t i, l;
    if (n == 0) {
        return 0;
    }
    n3_heard_rows(reader, state, work);
    for (k = 0; k < triangle(d); k++) {
        work->a[k] = (int32_t)n3_rdiv(rows->gram[k] * unit * 256, n);
    }
    for (i = 1; i < d; i++) {
        work->a[n3_pair(i, i, d)] += RIDGE;
        if (!work->heard[i]) {
            for (l = 0; l < d; l++) {
                work->a[l < i ? n3_pair(l, i, d) : n3_pair(i, l, d)] = 0;
            }
            work->a[n3_pair(i, i, d)] = RIDGE;
        }
    }
    if (!n3_ldl(d, work, RIDGE, L_LIMIT)) {
        return 0;
    }
    for (i = 0; i < d; i++) {
        int64_t z = work->heard[i] ? n3_rdiv(rows->cross[i] * 256, n) : 0;
        for (k = 0; k < i; k++) {
            z -= n3_rdiv((int64_t)work->a[n3_pair((uint16_t)k, i, d)] * work->z[k], ONE_Q);
        }
        if (z >= SOLVE_LIMIT || z <= -SOLVE_LIMIT) {
            return 0;
        }
        work->z[i] = z;
        work->w[i] = n3_rdiv(z * 256, work->pivot[i]);
    }
    for (i = d; i-- > 0;) {
        int64_t whole = 0, rest = 0; /* the sum's parts above and below 2^20: it can pass 2^63 itself */
        for (l = (uint16_t)(i + 1u); l < d; l++) {
            const int64_t product = (int64_t)work->a[n3_pair(i, l, d)] * work->w[l];
            whole += product >> Q;
            rest += product & (ONE_Q - 1);
        }
        work->w[i] -= whole + ((rest + ONE_Q / 2) >> Q);
        if (work->w[i] >= SOLVE_LIMIT || work->w[i] <= -SOLVE_LIMIT) {
            return 0;
        }
    }
    return 1;
}

/* The refit taken: W and B as refitted, keeping what was learnt at once since the last refit when `carry`. */
static int refit(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, const n3_rows_t *rows,
                 n3_refit_work_t *work, int carry)
{
    const uint16_t features = reader->receiver.n_features;
    int64_t fitted_bias;
    uint16_t j;
    if (!solve(reader, state, rows, work)) {
        return 0;
    }
    fitted_bias = work->w[0] * X_BIAS;
    if (fitted_bias > B_MAX || fitted_bias < -B_MAX) {
        return 0;
    }
    for (j = 0; j < features; j++) {
        const int32_t fitted = (int32_t)clamp64(work->w[j + 1u], -W_MAX, W_MAX);
        state->weights[j] = carry && work->heard[j + 1u]
                                ? (int32_t)clamp64((int64_t)fitted + state->weights[j] - acting->weights_fit[j],
                                                   -W_MAX, W_MAX)
                                : fitted;
        acting->weights_fit[j] = fitted;
    }
    acting->bias = carry ? clamp64(fitted_bias + acting->bias - acting->bias_fit, -B_MAX, B_MAX) : fitted_bias;
    acting->bias_fit = fitted_bias;
    return 1;
}

int n3_acting_taught(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, const n3_rows_t *rows,
                     n3_refit_work_t *work)
{
    const int status = checked(reader, state, acting);
    if (status != N3_OK) {
        return status;
    }
    if (rows == NULL || work == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (acting->phase != N3_PHASE_TEACHING || !rows_ours(reader, rows) || !n3_work_serves(work, rows->d) ||
        rows->count == 0 || !refit(reader, state, acting, rows, work, 0)) {
        return N3_ERR_STATE;
    }
    if (take_statistics(reader, acting, acting->reference_mean, acting->reference_deviation)) {
        acting->reference_set = 1;
    }
    acting->phase = N3_PHASE_ACTING;
    acting->gate_open = 0;
    memset(acting->trace, 0, (size_t)reader->receiver.n_features * sizeof(int32_t));
    return N3_OK;
}

/* A look of a quarter of the gate's window, at every input (0) or at one (16l); the gate closed meanwhile. */
static void begin_look(const n3_reader_t *reader, n3_acting_t *acting, uint8_t look_input)
{
    acting->looking = 1;
    acting->look_input = look_input;
    acting->look_left = reader->rebase_shift > 2 ? (uint32_t)1 << (reader->rebase_shift - 2) : 1u;
    acting->gate_open = 0;
    empty_sums(reader, acting);
}

int n3_acting_reference(const n3_reader_t *reader, n3_acting_t *acting)
{
    if (reader == NULL || acting == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!acts(reader)) {
        return N3_ERR_MISSING;
    }
    if (acting->mark != ACTING_MARK || acting->phase != N3_PHASE_ACTING) {
        return N3_ERR_STATE;
    }
    acting->own_set = 0;
    begin_look(reader, acting, 0);
    return N3_OK;
}

int n3_acting_reference_input(const n3_reader_t *reader, n3_acting_t *acting, uint8_t group)
{
    const size_t bytes = reader != NULL ? (size_t)reader->receiver.n_features * sizeof(int32_t) : 0;
    uint8_t g;
    if (reader == NULL || acting == NULL || group >= reader->receiver.n_groups) {
        return N3_ERR_ARGUMENT;
    }
    if (!acts(reader)) {
        return N3_ERR_MISSING;
    }
    if (acting->mark != ACTING_MARK || acting->phase != N3_PHASE_ACTING || !acting->reference_set) {
        return N3_ERR_STATE;
    }
    if (!acting->own_set) {
        memcpy(acting->own_mean, acting->reference_mean, bytes);
        memcpy(acting->own_deviation, acting->reference_deviation, bytes);
        acting->own_set = 1;
    }
    begin_look(reader, acting, (uint8_t)(n3_acting_first_group(acting, group) + 1u));
    for (g = 0; g < reader->receiver.n_groups; g++) {
        uint16_t start = 0, units = 0;
        if (looked_at(reader, acting, g, &start, &units)) {
            memcpy(acting->own_mean + start, acting->reference_mean + start, (size_t)units * sizeof(int32_t));
            memcpy(acting->own_deviation + start, acting->reference_deviation + start, (size_t)units * sizeof(int32_t));
        }
    }
    return N3_OK;
}

int n3_acting_refit(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, const n3_rows_t *rows,
                    n3_refit_work_t *work)
{
    const int status = checked(reader, state, acting);
    if (status != N3_OK) {
        return status;
    }
    if (rows == NULL || work == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!rows_ours(reader, rows) || !n3_work_serves(work, rows->d)) {
        return N3_ERR_STATE;
    }
    if (acting->phase != N3_PHASE_ACTING) {
        return 0; /* teaching: the refit comes at taught */
    }
    return refit(reader, state, acting, rows, work, 1);
}
