/* Natural: a reader's readout refitted from the statistics it keeps (spec/arithmetic.md, section 16f;
 * python/n3e/reader.py). Matrices are kept by their upper triangle; L, below the diagonal, by the same index. */
#include <string.h>

#include "n3_internal.h"

#define NATURAL_MARK 0x6E33A7B5u
#define WORK_MARK 0x6E33C0DEu
#define X_BIAS 64
#define W_MAX (1L << 22)
#define B_MAX 2147483647LL
#define RIDGE 104858 /* P: 0.1 x 64^2 x 2^8 */
#define Q 20
#define ONE_Q (1LL << Q)
#define L_LIMIT (1LL << 25)
#define N_MAX 2147483647u
#define SOLVE_LIMIT (1LL << 36) /* |z| and |w|: real rows stay far below; damaged sums within bounds may not */
#define S_ROW (1LL << 9)        /* a row's entry is below it, and its products below S_ROW^2 */


static size_t pairs(uint16_t d)
{
    return (size_t)d * (d + 1u) / 2u;
}

static size_t round8(size_t n)
{
    return (n + 7u) & ~(size_t)7u;
}

static int natural_reader(const n3_reader_t *reader)
{
    return reader->learns && reader->kind == N3_LEARN_NATURAL;
}

static int64_t *sum_of(const n3_natural_t *natural, uint8_t c)
{
    return natural->sum + (size_t)c * natural->d;
}

static int64_t *gram_of(const n3_natural_t *natural, uint8_t c)
{
    return natural->gram + (size_t)c * pairs(natural->d);
}

size_t n3_natural_bytes(const n3_reader_t *reader)
{
    const size_t d = reader != NULL ? reader->receiver.n_features + 1u : 0;
    if (reader == NULL || !natural_reader(reader) || d > N3_NATURAL_FEATURES + 1u || reader->receiver.n_classes == 0) {
        return 0;
    }
    return round8(reader->receiver.n_classes * (8u * (d + pairs((uint16_t)d)) + 4u));
}

void n3_natural_clear(const n3_reader_t *reader, n3_natural_t *natural)
{
    const uint8_t c = reader->receiver.n_classes;
    memset(natural->sum, 0, c * 8u * ((size_t)natural->d + pairs(natural->d)));
    memset(natural->count, 0, c * 4u);
    natural->counted = 0;
}

int n3_natural_start(const n3_reader_t *reader, n3_natural_t *natural, void *memory, size_t bytes)
{
    size_t need;
    if (reader == NULL || natural == NULL || memory == NULL || !n3_aligned8(memory)) {
        return N3_ERR_ARGUMENT;
    }
    if (!natural_reader(reader)) {
        return N3_ERR_MISSING;
    }
    need = n3_natural_bytes(reader);
    if (need == 0) {
        return N3_ERR_UNSUPPORTED;
    }
    if (bytes < need) {
        return N3_ERR_BUFFER;
    }
    memset(memory, 0, need);
    memset(natural, 0, sizeof *natural);
    natural->mark = NATURAL_MARK;
    natural->n_classes = reader->receiver.n_classes;
    natural->d = (uint16_t)(reader->receiver.n_features + 1u);
    natural->sum = memory;
    natural->gram = natural->sum + (size_t)natural->n_classes * natural->d;
    natural->count = (uint32_t *)(void *)(natural->gram + (size_t)natural->n_classes * pairs(natural->d));
    return N3_OK;
}

size_t n3_natural_work_bytes(uint16_t d, uint8_t classes)
{
    if (d == 0 || d > N3_ACT_FEATURES + 1u || classes == 0) {
        return 0;
    }
    return round8(8u * (pairs(d) + 4u * d) + 4u * pairs(d) + d + 8u * classes + 4u * (size_t)d * classes +
                  4u * classes + 24u); /* room for the alignments inside */
}

int n3_natural_work_start(n3_natural_work_t *work, uint16_t d, uint8_t classes, void *memory, size_t bytes)
{
    const size_t need = n3_natural_work_bytes(d, classes);
    if (work == NULL || memory == NULL || !n3_aligned8(memory) || need == 0) {
        return N3_ERR_ARGUMENT;
    }
    if (bytes < need) {
        return N3_ERR_BUFFER;
    }
    memset(memory, 0, need);
    memset(work, 0, sizeof *work);
    work->mark = WORK_MARK;
    work->d = d;
    work->classes = classes;
    work->a = memory;
    work->pivot = work->a + pairs(d);
    work->v = work->pivot + d;
    work->z = work->v + d;
    work->w = work->z + d;
    work->l = (int32_t *)(void *)(work->w + d);
    work->heard = (uint8_t *)(work->l + pairs(d));
    work->share = (int64_t *)(void *)(((uintptr_t)(work->heard + d) + 7u) & ~(uintptr_t)7u);
    work->weights = (int32_t *)(void *)(work->share + classes);
    work->bias = work->weights + (size_t)d * classes;
    return N3_OK;
}

int n3_work_serves(const n3_natural_work_t *work, uint16_t d)
{
    return work->mark == WORK_MARK && work->d >= d;
}

static int64_t entry(const uint8_t *at, size_t k)
{
    int64_t v;
    memcpy(&v, at + 8u * k, 8u);
    return v;
}

/* 16f's bounds on one class's statistics, read through bytes: the kept statistics and a snapshot's lie alike. */
static int class_within(uint32_t count, const uint8_t *sum, const uint8_t *gram, uint16_t d)
{
    const int64_t rows = (int64_t)count + 2; /* two rows of margin for a reset's rounding */
    uint16_t i, l;
    if (count > N_MAX) {
        return 0;
    }
    for (i = 0; i < d; i++) {
        const int64_t s = entry(sum, i);
        if (s > S_ROW * rows || s < -S_ROW * rows) {
            return 0;
        }
        for (l = i; l < d; l++) {
            const int64_t g = entry(gram, n3_pair(i, l, d));
            if (g > S_ROW * S_ROW * rows || g < (i == l ? 0 : -S_ROW * S_ROW * rows)) {
                return 0;
            }
        }
    }
    return 1;
}

static int shape_ours(const n3_reader_t *reader, uint8_t counted, uint8_t n_classes, uint16_t d)
{
    return n_classes == reader->receiver.n_classes && d == reader->receiver.n_features + 1u && counted <= 1 &&
           d <= N3_NATURAL_FEATURES + 1u;
}

int n3_natural_check(const n3_reader_t *reader, const n3_natural_t *natural)
{
    uint8_t c;
    if (reader == NULL || natural == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!natural_reader(reader)) {
        return N3_ERR_MISSING;
    }
    if (natural->mark != NATURAL_MARK || !shape_ours(reader, natural->counted, natural->n_classes, natural->d)) {
        return N3_ERR_STATE;
    }
    for (c = 0; c < natural->n_classes; c++) {
        if (!class_within(natural->count[c], (const uint8_t *)sum_of(natural, c), (const uint8_t *)gram_of(natural, c),
                          natural->d)) {
            return N3_ERR_STATE;
        }
    }
    return N3_OK;
}

/* --- a snapshot's statistics (16i): counted, classes, d, then per class n, s and G's upper triangle ------------- */

static size_t class_bytes(uint16_t d)
{
    return 4u + 8u * (d + pairs(d));
}

size_t n3_natural_snapshot_bytes(const n3_reader_t *reader)
{
    return 4u + reader->receiver.n_classes * class_bytes((uint16_t)(reader->receiver.n_features + 1u));
}

uint8_t *n3_natural_put(const n3_natural_t *natural, uint8_t *out)
{
    uint8_t c;
    out[0] = natural->counted;
    out[1] = natural->n_classes;
    memcpy(out + 2, &natural->d, 2u);
    out += 4;
    for (c = 0; c < natural->n_classes; c++) {
        memcpy(out, &natural->count[c], 4u);
        memcpy(out + 4, sum_of(natural, c), 8u * natural->d);
        memcpy(out + 4 + 8u * natural->d, gram_of(natural, c), 8u * pairs(natural->d));
        out += class_bytes(natural->d);
    }
    return out;
}

int n3_natural_valid(const n3_reader_t *reader, const uint8_t *in)
{
    const uint16_t d = n3_rd16(in + 2);
    uint8_t c;
    if (!natural_reader(reader) || !shape_ours(reader, in[0], in[1], d)) {
        return N3_ERR_BUNDLE;
    }
    for (c = 0, in += 4; c < reader->receiver.n_classes; c++, in += class_bytes(d)) {
        uint32_t count;
        memcpy(&count, in, 4u);
        if (!class_within(count, in + 4, in + 4 + 8u * d, d)) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

void n3_natural_take(const n3_reader_t *reader, n3_natural_t *natural, const uint8_t *in)
{
    uint8_t c;
    n3_natural_clear(reader, natural);
    natural->counted = in[0];
    for (c = 0, in += 4; c < natural->n_classes; c++, in += class_bytes(natural->d)) {
        memcpy(&natural->count[c], in, 4u);
        memcpy(sum_of(natural, c), in + 4, 8u * natural->d);
        memcpy(gram_of(natural, c), in + 4 + 8u * natural->d, 8u * pairs(natural->d));
    }
}

/* Arguments, then the reader's kind, then the statistics: the checks every entry point makes, in this order. */
static int checked(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_natural_t *natural,
                   const n3_natural_work_t *work)
{
    const int status = n3_reader_usable(reader, state);
    if (status != N3_OK) {
        return status;
    }
    if (natural == NULL || work == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!reader->learns || reader->kind != N3_LEARN_NATURAL) {
        return N3_ERR_MISSING;
    }
    if (natural->mark != NATURAL_MARK || natural->n_classes != reader->receiver.n_classes ||
        natural->d != reader->receiver.n_features + 1u || !n3_work_serves(work, natural->d)) {
        return N3_ERR_STATE;
    }
    return N3_OK;
}

static int64_t row_entry(const int16_t *input, uint16_t i)
{
    return i == 0 ? X_BIAS : input[i - 1u];
}

static void fold(const int16_t *input, n3_natural_t *natural, uint8_t k)
{
    const uint16_t d = natural->d;
    int64_t *sum = sum_of(natural, k), *gram = gram_of(natural, k);
    uint16_t i, l;
    if (natural->count[k] >= N_MAX) {
        return;
    }
    natural->count[k]++;
    for (i = 0; i < d; i++) {
        const int64_t ui = row_entry(input, i);
        sum[i] += ui;
        for (l = i; l < d; l++) {
            gram[n3_pair(i, l, d)] += ui * row_entry(input, l);
        }
    }
}

/* Which row entries are heard (decision 38): the bias, and the features of groups with a sender not muted. */
void n3_heard_rows(const n3_reader_t *reader, const n3_reader_state_t *state, n3_natural_work_t *work)
{
    const n3_receiver_t *r = &reader->receiver;
    uint8_t g, s;
    uint16_t u;
    memset(work->heard, 0, work->d);
    work->heard[0] = 1;
    for (s = 0; s < r->n_senders; s++) {
        if (!((state->muted[s >> 3] >> (s & 7u)) & 1u)) {
            n3_sender_t sender;
            uint16_t units_g, start;
            if (n3_receiver_sender(r, s, &sender) != N3_OK) {
                continue;
            }
            g = sender.group;
            if (n3_receiver_group_units(r, g, &units_g) != N3_OK ||
                n3_receiver_group_start(r, g, &start) != N3_OK) {
                continue;
            }
            for (u = 0; u < units_g; u++) {
                work->heard[1u + start + u] = 1;
            }
        }
    }
}

/* Steps 1 and 2: the shares and A, a feature not heard left with P alone; 0 when no class has rows. */
static int system(const n3_natural_t *natural, n3_natural_work_t *work)
{
    const uint16_t d = natural->d;
    int64_t total = 0;
    size_t k;
    uint16_t i;
    uint8_t c;
    for (c = 0; c < natural->n_classes; c++) {
        work->share[c] = natural->count[c] == 0 ? 0 : natural->counted ? (int64_t)natural->count[c] : 1;
        total += work->share[c];
    }
    if (total == 0) {
        return 0;
    }
    for (c = 0; c < natural->n_classes; c++) {
        work->share[c] = n3_rdiv(work->share[c] * 65536, total);
    }
    for (k = 0; k < pairs(d); k++) {
        int64_t acc = 0;
        for (c = 0; c < natural->n_classes; c++) {
            if (natural->count[c] != 0) {
                acc += work->share[c] * n3_rdiv(gram_of(natural, c)[k] * 256, natural->count[c]);
            }
        }
        work->a[k] = n3_rdiv(acc, 65536);
    }
    for (i = 1; i < d; i++) {
        uint16_t l;
        work->a[n3_pair(i, i, d)] += RIDGE;
        if (!work->heard[i]) {
            for (l = 0; l < d; l++) {
                work->a[l < i ? n3_pair(l, i, d) : n3_pair(i, l, d)] = 0;
            }
            work->a[n3_pair(i, i, d)] = RIDGE;
        }
    }
    return 1;
}

/* Step 3: A = L D L^T, the bias first; 0 when a pivot falls below ridge / 2 (the bias's below 1) or a factor reaches
 * l_limit. Shared with the reader that acts (16l), at its own ridge and bound. */
int n3_ldl(uint16_t d, n3_natural_work_t *work, int64_t ridge, int64_t l_limit)
{
    uint16_t i, j, k;
    for (j = 0; j < d; j++) {
        int64_t acc = work->a[n3_pair(j, j, d)];
        for (k = 0; k < j; k++) {
            work->v[k] = n3_rdiv((int64_t)work->l[n3_pair(k, j, d)] * work->pivot[k], ONE_Q);
            acc -= n3_rdiv((int64_t)work->l[n3_pair(k, j, d)] * work->v[k], ONE_Q);
        }
        work->pivot[j] = acc;
        if (acc < (j == 0 ? 1 : ridge / 2)) {
            return 0;
        }
        for (i = (uint16_t)(j + 1u); i < d; i++) {
            int64_t entry = work->a[n3_pair(j, i, d)];
            for (k = 0; k < j; k++) {
                entry -= n3_rdiv((int64_t)work->l[n3_pair(k, i, d)] * work->v[k], ONE_Q);
            }
            entry = n3_rdiv(entry * ONE_Q, work->pivot[j]);
            if (entry >= l_limit || entry <= -l_limit) {
                return 0;
            }
            work->l[n3_pair(j, i, d)] = (int32_t)entry;
        }
    }
    return 1;
}

/* Step 4 for class c, into work->w; 0 when a z or a w reaches SOLVE_LIMIT. */
static int solve(const n3_natural_t *natural, n3_natural_work_t *work, uint8_t c)
{
    const uint16_t d = natural->d;
    const uint32_t n = natural->count[c];
    uint16_t i, k;
    for (i = 0; i < d; i++) {
        int64_t z = n == 0 || !work->heard[i] ? 0
                                               : n3_rdiv(work->share[c] * n3_rdiv(sum_of(natural, c)[i] * 256, n), 65536) * 4096;
        for (k = 0; k < i; k++) {
            z -= n3_rdiv((int64_t)work->l[n3_pair(k, i, d)] * work->z[k], ONE_Q);
        }
        if (z >= SOLVE_LIMIT || z <= -SOLVE_LIMIT) {
            return 0;
        }
        work->z[i] = z;
        work->w[i] = n3_rdiv(z * 1024, work->pivot[i]);
    }
    for (i = d; i-- > 0;) {
        for (k = (uint16_t)(i + 1u); k < d; k++) {
            work->w[i] -= n3_rdiv((int64_t)work->l[n3_pair(i, k, d)] * work->w[k], ONE_Q);
        }
        if (work->w[i] >= SOLVE_LIMIT || work->w[i] <= -SOLVE_LIMIT) {
            return 0;
        }
    }
    return 1;
}

/* Steps 1 to 5 over what is heard; the readout is taken only when every bound held. 1 when refitted. */
static int refit(const n3_reader_t *reader, n3_reader_state_t *state, const n3_natural_t *natural,
                 n3_natural_work_t *work)
{
    const uint16_t d = natural->d;
    const uint8_t classes = natural->n_classes;
    uint16_t j;
    uint8_t c;
    n3_heard_rows(reader, state, work);
    if (!system(natural, work) || !n3_ldl(d, work, RIDGE, L_LIMIT)) {
        return 0;
    }
    for (c = 0; c < classes; c++) {
        if (!solve(natural, work, c) || work->w[0] * X_BIAS > B_MAX || work->w[0] * X_BIAS < -B_MAX) {
            return 0;
        }
        work->bias[c] = (int32_t)(work->w[0] * X_BIAS);
        for (j = 1; j < d; j++) {
            const int64_t w = work->w[j];
            work->weights[(size_t)(j - 1u) * classes + c] = (int32_t)(w > W_MAX ? W_MAX : w < -W_MAX ? -W_MAX : w);
        }
    }
    memcpy(state->weights, work->weights, (size_t)(d - 1u) * classes * sizeof(int32_t));
    memcpy(state->bias, work->bias, classes * sizeof(int32_t));
    return 1;
}

static int fold_and_refit(const n3_reader_t *reader, n3_reader_state_t *state, n3_natural_t *natural, n3_natural_work_t *work,
                          n3_moment_t moment, uint8_t right)
{
    if (moment.decision == N3_NO_DECISION || moment.decision == right) {
        return 0;
    }
    fold(moment.input, natural, right);
    (void)refit(reader, state, natural, work);
    return 1;
}

int n3_natural_correct(const n3_reader_t *reader, n3_reader_state_t *state, n3_natural_t *natural,
                      n3_natural_work_t *work, uint8_t right, uint8_t late)
{
    const int status = checked(reader, state, natural, work);
    if (status != N3_OK) {
        return status;
    }
    if (right >= reader->receiver.n_classes || late > reader->moments) {
        return N3_ERR_ARGUMENT;
    }
    return fold_and_refit(reader, state, natural, work, n3_reader_moment(reader, state, late), right);
}

int n3_natural_wrong(const n3_reader_t *reader, n3_reader_state_t *state, n3_natural_t *natural,
                    n3_natural_work_t *work, uint8_t late)
{
    const int status = checked(reader, state, natural, work);
    n3_moment_t moment;
    if (status != N3_OK) {
        return status;
    }
    if (reader->receiver.n_classes != 2 || late > reader->moments) {
        return N3_ERR_ARGUMENT; /* "wrong" names the right class only for two classes */
    }
    moment = n3_reader_moment(reader, state, late);
    return moment.decision == N3_NO_DECISION
               ? 0
               : fold_and_refit(reader, state, natural, work, moment, (uint8_t)(1 - moment.decision));
}

int n3_natural_night(const n3_reader_t *reader, n3_reader_state_t *state, const n3_natural_t *natural,
                    n3_natural_work_t *work)
{
    const int status = checked(reader, state, natural, work);
    return status != N3_OK ? status : refit(reader, state, natural, work);
}

int n3_natural_reset(const n3_reader_t *reader, n3_reader_state_t *state, n3_natural_t *natural,
                    n3_natural_work_t *work, uint32_t day)
{
    const int status = checked(reader, state, natural, work);
    size_t pairs;
    uint8_t c;
    uint16_t k;

    if (status != N3_OK) {
        return status;
    }
    if (day == 0) {
        return N3_ERR_ARGUMENT;
    }
    pairs = (size_t)natural->d * (natural->d + 1u) / 2u;
    for (c = 0; c < natural->n_classes; c++) {
        int64_t *sum = sum_of(natural, c), *gram = gram_of(natural, c);
        natural->count[c] = (uint32_t)n3_rdiv(natural->count[c], day);
        for (k = 0; k < natural->d; k++) {
            sum[k] = n3_rdiv(sum[k], day);
        }
        for (k = 0; k < pairs; k++) {
            gram[k] = n3_rdiv(gram[k], day);
        }
    }
    natural->counted = 1;
    (void)refit(reader, state, natural, work);
    return 1;
}
