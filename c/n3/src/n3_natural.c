/* Natural: a reader's readout refitted from the statistics it keeps (spec/arithmetic.md, section 16f;
 * python/n3/reader.py). Matrices are kept by their upper triangle; L, below the diagonal, by the same index. */
#include <string.h>

#include "n3_internal.h"

#define NATURAL_MARK 0x6E33A7B5u
#define X_BIAS 64
#define W_MAX (1L << 22)
#define B_MAX 2147483647LL
#define RIDGE 104858 /* P: 0.1 x 64^2 x 2^8 */
#define Q 20
#define ONE_Q (1LL << Q)
#define L_LIMIT (1LL << 25)
#define N_MAX 2147483647u

static int64_t rdiv(int64_t n, int64_t d) /* half away from zero; d > 0 */
{
    return n >= 0 ? (n + d / 2) / d : -((-n + d / 2) / d);
}

static size_t pair(uint16_t i, uint16_t l, uint16_t d) /* entry (i, l), i <= l, of a d x d upper triangle */
{
    return (size_t)i * d - (size_t)i * (i - 1u) / 2u + (size_t)(l - i);
}

static size_t pairs(uint16_t d)
{
    return (size_t)d * (d + 1u) / 2u;
}

void n3_natural_start(const n3_resolver_t *resolver, n3_natural_t *natural)
{
    if (resolver == NULL || natural == NULL || !resolver->learns || resolver->kind != N3_LEARN_NATURAL) {
        return;
    }
    memset(natural, 0, sizeof *natural);
    natural->mark = NATURAL_MARK;
    natural->n_classes = resolver->receiver.n_classes;
    natural->d = (uint16_t)(resolver->receiver.n_features + 1u);
}

/* Arguments, then the reader's kind, then the statistics: the checks every entry point makes, in this order. */
static int checked(const n3_resolver_t *resolver, const n3_resolver_state_t *state, const n3_natural_t *natural,
                   const n3_natural_work_t *work)
{
    const int status = n3_resolver_usable(resolver, state);
    if (status != N3_OK) {
        return status;
    }
    if (natural == NULL || work == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!resolver->learns || resolver->kind != N3_LEARN_NATURAL) {
        return N3_ERR_MISSING;
    }
    if (natural->mark != NATURAL_MARK || natural->n_classes != resolver->receiver.n_classes ||
        natural->d != resolver->receiver.n_features + 1u) {
        return N3_ERR_STATE;
    }
    return N3_OK;
}

static int64_t row_entry(const n3_resolver_state_t *state, uint16_t i)
{
    return i == 0 ? X_BIAS : state->input[i - 1u];
}

static void fold(const n3_resolver_state_t *state, n3_natural_t *natural, uint8_t k)
{
    const uint16_t d = natural->d;
    uint16_t i, l;
    if (natural->count[k] >= N_MAX) {
        return;
    }
    natural->count[k]++;
    for (i = 0; i < d; i++) {
        const int64_t ui = row_entry(state, i);
        natural->sum[k][i] += ui;
        for (l = i; l < d; l++) {
            natural->gram[k][pair(i, l, d)] += ui * row_entry(state, l);
        }
    }
}

/* Which row entries are heard (decision 38): the bias, and the features of groups with a sender not muted. */
static void heard(const n3_resolver_t *resolver, const n3_resolver_state_t *state, n3_natural_work_t *work)
{
    const n3_receiver_t *r = &resolver->receiver;
    uint8_t g, s;
    uint16_t u;
    memset(work->heard, 0, sizeof work->heard);
    work->heard[0] = 1;
    for (s = 0; s < r->n_senders; s++) {
        if (!(state->muted & ((uint32_t)1 << s))) {
            g = r->senders[s].group;
            for (u = 0; u < r->group_units[g]; u++) {
                work->heard[1u + r->group_start[g] + u] = 1;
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
        work->share[c] = rdiv(work->share[c] * 65536, total);
    }
    for (k = 0; k < pairs(d); k++) {
        int64_t acc = 0;
        for (c = 0; c < natural->n_classes; c++) {
            if (natural->count[c] != 0) {
                acc += work->share[c] * rdiv(natural->gram[c][k] * 256, natural->count[c]);
            }
        }
        work->a[k] = rdiv(acc, 65536);
    }
    for (i = 1; i < d; i++) {
        uint16_t l;
        work->a[pair(i, i, d)] += RIDGE;
        if (!work->heard[i]) {
            for (l = 0; l < d; l++) {
                work->a[l < i ? pair(l, i, d) : pair(i, l, d)] = 0;
            }
            work->a[pair(i, i, d)] = RIDGE;
        }
    }
    return 1;
}

/* Step 3: A = L D L^T, the bias first; 0 when a pivot or a factor leaves its bound. */
static int factor(uint16_t d, n3_natural_work_t *work)
{
    uint16_t i, j, k;
    for (j = 0; j < d; j++) {
        int64_t acc = work->a[pair(j, j, d)];
        for (k = 0; k < j; k++) {
            work->v[k] = rdiv((int64_t)work->l[pair(k, j, d)] * work->pivot[k], ONE_Q);
            acc -= rdiv((int64_t)work->l[pair(k, j, d)] * work->v[k], ONE_Q);
        }
        work->pivot[j] = acc;
        if (acc < (j == 0 ? 1 : RIDGE / 2)) {
            return 0;
        }
        for (i = (uint16_t)(j + 1u); i < d; i++) {
            int64_t entry = work->a[pair(j, i, d)];
            for (k = 0; k < j; k++) {
                entry -= rdiv((int64_t)work->l[pair(k, i, d)] * work->v[k], ONE_Q);
            }
            entry = rdiv(entry * ONE_Q, work->pivot[j]);
            if (entry >= L_LIMIT || entry <= -L_LIMIT) {
                return 0;
            }
            work->l[pair(j, i, d)] = (int32_t)entry;
        }
    }
    return 1;
}

/* Step 4 for class c, into work->w. */
static void solve(const n3_natural_t *natural, n3_natural_work_t *work, uint8_t c)
{
    const uint16_t d = natural->d;
    const uint32_t n = natural->count[c];
    uint16_t i, k;
    for (i = 0; i < d; i++) {
        int64_t z = n == 0 || !work->heard[i] ? 0
                                               : rdiv(work->share[c] * rdiv(natural->sum[c][i] * 256, n), 65536) * 4096;
        for (k = 0; k < i; k++) {
            z -= rdiv((int64_t)work->l[pair(k, i, d)] * work->z[k], ONE_Q);
        }
        work->z[i] = z;
        work->w[i] = rdiv(z * 1024, work->pivot[i]);
    }
    for (i = d; i-- > 0;) {
        for (k = (uint16_t)(i + 1u); k < d; k++) {
            work->w[i] -= rdiv((int64_t)work->l[pair(i, k, d)] * work->w[k], ONE_Q);
        }
    }
}

/* Steps 1 to 5 over what is heard; the readout is taken only when every bound held. 1 when refitted. */
static int refit(const n3_resolver_t *resolver, n3_resolver_state_t *state, const n3_natural_t *natural,
                 n3_natural_work_t *work)
{
    const uint16_t d = natural->d;
    const uint8_t classes = natural->n_classes;
    uint16_t j;
    uint8_t c;
    heard(resolver, state, work);
    if (!system(natural, work) || !factor(d, work)) {
        return 0;
    }
    for (c = 0; c < classes; c++) {
        solve(natural, work, c);
        if (work->w[0] * X_BIAS > B_MAX || work->w[0] * X_BIAS < -B_MAX) {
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

int n3_reader_correct(const n3_resolver_t *resolver, n3_resolver_state_t *state, n3_natural_t *natural,
                      n3_natural_work_t *work, uint8_t right)
{
    const int status = checked(resolver, state, natural, work);
    if (status != N3_OK) {
        return status;
    }
    if (right >= resolver->receiver.n_classes) {
        return N3_ERR_ARGUMENT;
    }
    if (state->decision == N3_NO_DECISION || state->decision == right) {
        return 0;
    }
    fold(state, natural, right);
    (void)refit(resolver, state, natural, work);
    return 1;
}

int n3_reader_wrong(const n3_resolver_t *resolver, n3_resolver_state_t *state, n3_natural_t *natural,
                    n3_natural_work_t *work)
{
    const int status = checked(resolver, state, natural, work);
    if (status != N3_OK) {
        return status;
    }
    if (resolver->receiver.n_classes != 2) {
        return N3_ERR_ARGUMENT; /* "wrong" names the right class only for two classes */
    }
    return state->decision == N3_NO_DECISION ? 0
                                              : n3_reader_correct(resolver, state, natural, work,
                                                                  (uint8_t)(1 - state->decision));
}

int n3_reader_night(const n3_resolver_t *resolver, n3_resolver_state_t *state, const n3_natural_t *natural,
                    n3_natural_work_t *work)
{
    const int status = checked(resolver, state, natural, work);
    return status != N3_OK ? status : refit(resolver, state, natural, work);
}
