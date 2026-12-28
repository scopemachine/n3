/* Health on the device: the nightly score, the report and the mute (spec/arithmetic.md, section 16g;
 * python/n3e/health.py). Symmetric matrices are kept by their upper triangle; L, below the diagonal, by the same index. */
#include <string.h>

#include "n3_internal.h"

#define HEALTH_MARK 0x6E33EA17u
#define PRUNE 3277 /* 0.05 in Q16 */
#define GROW 6554  /* 0.1 in Q16 */
#define N_MIN 250
#define N_LIMIT (1u << 24)
#define RIDGE 10486 /* R: 0.01 x 64^2 x 2^8 */
#define L_LIMIT (1LL << 28)
#define SOLVE_LIMIT (1LL << 34) /* |z| */
#define W_LIMIT (1LL << 22)     /* |W|, Q16 */
#define W_SUM_LIMIT (1LL << 28) /* one unit's sum of |W|, which bounds the score's products */
#define Z_LIMIT 511
#define RELATIONS 2
#define WORK_MARK 0x6E33E711u
#if N3_HEALTH_WINDOW > 255
#error "a view counts its window's looks in 8 bits"
#endif
#if N3_HEALTH_MAX_OTHERS > 3060
#error "16g bounds health's sums for K <= 3060: work them out again"
#endif

static size_t half_bytes(uint16_t units, uint16_t others_units)
{
    return (size_t)units * 8u * 2 + (size_t)units * units * 8u +
           (size_t)others_units * 8u + (size_t)others_units * units * 8u +
           ((size_t)units * (units + 1u) / 2 + (size_t)others_units * (others_units + 1u) / 2) * 8u;
}
#define ONE 65536
#define ONE_Q (1LL << 20)

/* The sums one r2 reads: x (own: the previous code; others: theirs) against y, of one half. */
typedef struct {
    uint32_t n;
    const int64_t *sy, *sx, *sxx, *sxy;
    int64_t syy;
} sums_t;

static sums_t own_sums(const n3_health_half_t *h)
{
    sums_t s = {h->n, h->sy, h->sp, h->spp, h->spy, h->syy};
    return s;
}

static sums_t others_sums(const n3_health_half_t *h)
{
    sums_t s = {h->n, h->sy, h->so, h->soo, h->soy, h->syy};
    return s;
}

static int64_t mean(int64_t total, uint32_t n)
{
    return n3_rdiv(total * 256, n);
}

static int64_t product(int64_t a, int64_t b) /* of two means, back in 2^-8 */
{
    return n3_rdiv(a * b, 256);
}

static int64_t entry(const int64_t *upper, uint16_t k, uint16_t l, uint16_t d)
{
    return upper[k <= l ? n3_pair(k, l, d) : n3_pair(l, k, d)];
}

/* A view's others (16g) are its mates, the other views of its input, and its relations, the two lowest ids of other
 * inputs: the relations' indices and the units all of them send. */
typedef struct {
    uint8_t n_relations, relations[RELATIONS];
    uint16_t units;
} others_t;

static others_t others_of(uint8_t n_views, const uint8_t *inputs, const uint8_t *units, uint8_t k)
{
    others_t others = {0, {0, 0}, 0};
    uint8_t j;
    for (j = 0; j < n_views; j++) {
        const int mate = j != k && inputs[j] == inputs[k];
        const int relation = inputs[j] != inputs[k] && others.n_relations < RELATIONS;
        if (relation) {
            others.relations[others.n_relations++] = j;
        }
        if (mate || relation) {
            others.units = (uint16_t)(others.units + units[j]);
        }
    }
    return others;
}

int n3_health_check(uint8_t n_views, const uint8_t *senders, const uint8_t *inputs, const uint8_t *units,
                    uint32_t day_ticks, uint32_t commissioning_nights, uint8_t mute)
{
    uint8_t k;
    if (senders == NULL || inputs == NULL || units == NULL || n_views == 0 || day_ticks < 2 ||
        mute > N3_HEALTH_MUTE_DAY) {
        return N3_ERR_ARGUMENT;
    }
    if (commissioning_nights > N3_MAX_NIGHTS) {
        return N3_ERR_UNSUPPORTED;
    }
    for (k = 0; k < n_views; k++) {
        if (units[k] == 0 || (k > 0 && senders[k] <= senders[k - 1u])) {
            return N3_ERR_ARGUMENT;
        }
    }
    for (k = 0; k < n_views; k++) {
        if (others_of(n_views, inputs, units, k).units > N3_HEALTH_MAX_OTHERS) {
            return N3_ERR_UNSUPPORTED;
        }
    }
    return N3_OK;
}

static size_t round8(size_t bytes)
{
    return (bytes + 7u) & ~(size_t)7u;
}

/* `bytes` and `more`, SIZE_MAX once no memory holds them. */
static size_t plus(size_t bytes, size_t more)
{
    return more > SIZE_MAX - bytes ? SIZE_MAX : bytes + more;
}

/* What follows the views: their commissioning worths, the night's and the window's report lines. */
static size_t table_bytes(uint8_t n_views, uint32_t commissioning_nights)
{
    return round8((size_t)n_views * (4u * commissioning_nights + sizeof(n3_health_line_t) +
                                     sizeof(n3_health_window_line_t)));
}

/* Health's memory: the views and their tables, every view's halves at its units and its others' units, then with a
 * day mute each view's window of two halves, and a scratch for one tick's others. */
size_t n3_health_bytes(uint8_t n_views, const uint8_t *inputs, const uint8_t *units, uint32_t commissioning_nights,
                       uint8_t mute)
{
    size_t bytes;
    uint16_t max_others = 0;
    uint8_t k;
    if (inputs == NULL || units == NULL || n_views == 0 || commissioning_nights > N3_MAX_NIGHTS ||
        mute > N3_HEALTH_MUTE_DAY) {
        return 0;
    }
    bytes = (size_t)n_views * sizeof(n3_health_view_t) + table_bytes(n_views, commissioning_nights);
    for (k = 0; k < n_views; k++) { /* each view's halves (their structs live in the view) and its previous codes */
        const uint16_t others = others_of(n_views, inputs, units, k).units;
        const size_t half = units[k] == 0 || others > N3_HEALTH_MAX_OTHERS ? 0 : half_bytes(units[k], others);
        if (half == 0) {
            return 0;
        }
        bytes = plus(bytes, round8(2u * half + 2u * units[k])); /* the next half starts on an 8-byte boundary */
        if (mute == N3_HEALTH_MUTE_DAY) {
            bytes = plus(bytes, 2u * sizeof(n3_health_half_t) + 2u * half);
        }
        if (others > max_others) {
            max_others = others;
        }
    }
    bytes = plus(bytes, round8((size_t)max_others * sizeof(int16_t)));
    return bytes;
}

/* One half's arrays into `half`, at its units and others' units, its data from `at` onwards. */
static uint8_t *half_place(n3_health_half_t *half, uint8_t *at, uint16_t units, uint16_t others_units)
{
    at = (uint8_t *)(((uintptr_t)at + 7u) & ~(uintptr_t)7u);
    half->sy = (int64_t *)(void *)at;
    at += (size_t)units * 8u;
    half->sp = (int64_t *)(void *)at;
    at += (size_t)units * 8u;
    half->spp = (int64_t *)(void *)at;
    at += (size_t)units * (units + 1u) / 2 * 8u;
    half->spy = (int64_t *)(void *)at;
    at += (size_t)units * units * 8u;
    half->so = (int64_t *)(void *)at;
    at += (size_t)others_units * 8u;
    half->soo = (int64_t *)(void *)at;
    at += (size_t)others_units * (others_units + 1u) / 2 * 8u;
    half->soy = (int64_t *)(void *)at;
    at += (size_t)others_units * units * 8u;
    return at;
}

int n3_health_start(n3_health_t *health, void *memory, size_t bytes, uint8_t n_views, const uint8_t *senders,
                    const uint8_t *inputs, const uint8_t *units, uint32_t day_ticks, uint32_t commissioning_nights,
                    uint8_t mute)
{
    int32_t *worths;
    uint8_t *at, k;
    size_t need;
    int status;
    if (health == NULL || memory == NULL || !n3_aligned8(memory)) {
        return N3_ERR_ARGUMENT;
    }
    status = n3_health_check(n_views, senders, inputs, units, day_ticks, commissioning_nights, mute);
    if (status != N3_OK) {
        return status;
    }
    need = n3_health_bytes(n_views, inputs, units, commissioning_nights, mute);
    if (bytes < need) {
        return N3_ERR_BUFFER;
    }
    memset(memory, 0, need);
    memset(health, 0, sizeof *health);
    health->views = memory;
    worths = (int32_t *)(void *)(health->views + n_views);
    health->lines = (n3_health_line_t *)(void *)(worths + (size_t)n_views * commissioning_nights);
    health->window_lines = (n3_health_window_line_t *)(void *)(health->lines + n_views);
    at = (uint8_t *)(void *)(health->window_lines + n_views);
    for (k = 0; k < n_views; k++) {
        n3_health_view_t *view = &health->views[k];
        const others_t others = others_of(n_views, inputs, units, k);
        view->sender = senders[k];
        view->input = inputs[k];
        view->units = units[k];
        view->n_relations = others.n_relations;
        memcpy(view->relations, others.relations, sizeof view->relations);
        view->others_units = others.units;
        view->commissioned = worths + (size_t)k * commissioning_nights;
        at = half_place(&view->half[0], at, units[k], others.units);
        at = half_place(&view->half[1], at, units[k], others.units);
        view->prev = (int16_t *)(void *)at;
        at += (size_t)units[k] * sizeof(int16_t);
    }
    health->window = NULL;
    if (mute == N3_HEALTH_MUTE_DAY) {
        at = (uint8_t *)(((uintptr_t)at + 7u) & ~(uintptr_t)7u);
        health->window = (n3_health_half_t *)(void *)at;
        at += (size_t)n_views * 2u * sizeof(n3_health_half_t);
        for (k = 0; k < n_views; k++) {
            at = half_place(&health->window[(size_t)k * 2u], at, units[k], health->views[k].others_units);
            at = half_place(&health->window[(size_t)k * 2u + 1u], at, units[k], health->views[k].others_units);
        }
    }
    health->x = (int16_t *)(void *)at;
    health->n_views = n_views;
    health->day_ticks = day_ticks;
    health->commissioning = commissioning_nights;
    health->mute = mute;
    health->mark = HEALTH_MARK;
    return N3_OK;
}

int n3_health_sizes(uint8_t n_views, const uint8_t *inputs, const uint8_t *units, uint16_t *max_units,
                    uint16_t *max_others)
{
    uint8_t k;
    *max_units = *max_others = 0;
    for (k = 0; k < n_views; k++) {
        const uint16_t others = others_of(n_views, inputs, units, k).units;
        if (units[k] > *max_units) {
            *max_units = units[k];
        }
        if (others > *max_others) {
            *max_others = others;
        }
    }
    return N3_OK;
}

size_t n3_health_work_bytes_at(uint16_t max_units, uint16_t max_others, uint8_t n_views)
{
    /* the algebra runs over the larger of the units and the others' units */
    const uint16_t largest = max_units > max_others ? max_units : max_others;
    return ((size_t)largest * (largest + 1u) / 2 * 8u) + (size_t)largest * 8u * 4 +
           (size_t)max_units * 8u * 3 + (size_t)largest * max_units * 8u +
           ((size_t)largest * (largest + 1u) / 2 + 4u * N3_MAX_NIGHTS) * 4u + (size_t)n_views * 5u + 64u;
}

size_t n3_health_work_bytes(const n3_health_t *health)
{
    uint16_t max_units = 0, max_others = 0;
    uint8_t k;
    if (health == NULL || health->mark != HEALTH_MARK) {
        return 0;
    }
    for (k = 0; k < health->n_views; k++) {
        if (health->views[k].units > max_units) {
            max_units = health->views[k].units;
        }
        if (health->views[k].others_units > max_others) {
            max_others = health->views[k].others_units;
        }
    }
    return n3_health_work_bytes_at(max_units, max_others, health->n_views);
}

int n3_health_work_start(n3_health_work_t *work, const n3_health_t *health, void *memory, size_t bytes)
{
    uint16_t max_units = 0, max_others = 0;
    uint8_t *at, k;
    const size_t need = n3_health_work_bytes(health);
    if (work == NULL || health == NULL || memory == NULL || !n3_aligned8(memory)) {
        return N3_ERR_ARGUMENT;
    }
    if (health->mark != HEALTH_MARK) {
        return N3_ERR_STATE;
    }
    if (bytes < need) {
        return N3_ERR_BUFFER;
    }
    for (k = 0; k < health->n_views; k++) {
        if (health->views[k].units > max_units) {
            max_units = health->views[k].units;
        }
        if (health->views[k].others_units > max_others) {
            max_others = health->views[k].others_units;
        }
    }
    memset(memory, 0, need);
    memset(work, 0, sizeof *work);
    work->mark = WORK_MARK;
    work->n_views = health->n_views;
    work->max_units = max_units;
    work->max_others = max_others;
    {
        const uint16_t largest = max_units > max_others ? max_units : max_others;
        at = memory;
        work->a = (int64_t *)(void *)at;
        at += (size_t)largest * (largest + 1u) / 2 * 8u;
        work->pivot = (int64_t *)(void *)at;
        at += (size_t)largest * 8u;
        work->v = (int64_t *)(void *)at;
        at += (size_t)largest * 8u;
        work->mx = (int64_t *)(void *)at;
        at += (size_t)largest * 8u;
        work->ex = (int64_t *)(void *)at;
        at += (size_t)largest * 8u;
        work->my = (int64_t *)(void *)at;
        at += (size_t)max_units * 8u;
        work->ey = (int64_t *)(void *)at;
        at += (size_t)max_units * 8u;
        work->v_units = (int64_t *)(void *)at;
        at += (size_t)max_units * 8u;
        work->w = (int64_t *)(void *)at;
        at += (size_t)largest * max_units * 8u;
        work->l = (int32_t *)(void *)at;
        at += ((size_t)largest * (largest + 1u) / 2 + N3_MAX_NIGHTS) * 4u;
    }
    work->sorted = (int32_t *)(void *)at;
    at += (size_t)N3_MAX_NIGHTS * 4u;
    work->worth = (int32_t *)(void *)at;
    at += (size_t)health->n_views * 4u;
    work->damaged = at;
    return N3_OK;
}

static int usable(const n3_health_t *health)
{
    if (health == NULL) {
        return N3_ERR_ARGUMENT;
    }
    return health->mark == HEALTH_MARK && health->n_views > 0 ? N3_OK : N3_ERR_STATE;
}

static int work_usable(const n3_health_work_t *work)
{
    if (work == NULL) {
        return N3_ERR_ARGUMENT;
    }
    return work->mark == WORK_MARK ? N3_OK : N3_ERR_STATE;
}

/* A half starts again empty: its arrays lie in one run (half_place). */
static void empty_half(const n3_health_view_t *view, n3_health_half_t *half)
{
    memset(half->sy, 0, half_bytes(view->units, view->others_units));
    half->n = 0;
    half->syy = 0;
}

/* View k's window starts again empty. */
static void empty_window(n3_health_t *health, uint8_t k)
{
    n3_health_view_t *view = &health->views[k];
    if (health->window != NULL) {
        empty_half(view, &health->window[(size_t)k * 2u]);
        empty_half(view, &health->window[(size_t)k * 2u + 1u]);
    }
    view->window_count = 0;
}

/* View k's day starts: nothing seen, and no window before (16g). */
static void start_day(n3_health_t *health, uint8_t k)
{
    n3_health_view_t *view = &health->views[k];
    empty_half(view, &view->half[0]);
    empty_half(view, &view->half[1]);
    view->has_prev = 0;
    view->named_before = 0;
    empty_window(health, k);
}

static int is_relation(const n3_health_view_t *view, uint8_t other)
{
    uint8_t r;
    for (r = 0; r < view->n_relations; r++) {
        if (view->relations[r] == other) {
            return 1;
        }
    }
    return 0;
}

static void add(const n3_health_t *health, n3_health_view_t *view, n3_health_half_t *half,
                const int16_t *const *codes, uint8_t k)
{
    const int16_t *y = codes[k];
    int16_t *x = health->x;
    uint16_t i, l, u, at = 0;
    uint8_t o;
    if (half->n >= N_LIMIT) {
        return;
    }
    half->n++;
    for (u = 0; u < view->units; u++) {
        half->sy[u] += y[u];
        half->syy += (int64_t)y[u] * y[u];
    }
    for (i = 0; i < view->units; i++) {
        half->sp[i] += view->prev[i];
        for (l = i; l < view->units; l++) {
            half->spp[n3_pair(i, l, view->units)] += (int64_t)view->prev[i] * view->prev[l];
        }
        for (u = 0; u < view->units; u++) {
            half->spy[(size_t)i * view->units + u] += (int64_t)view->prev[i] * y[u];
        }
    }
    for (o = 0; o < health->n_views; o++) { /* in sender-id order */
        const n3_health_view_t *other = &health->views[o];
        if (o != k && (other->input == view->input || is_relation(view, o))) {
            memcpy(x + at, codes[o], other->units * sizeof(int16_t));
            at = (uint16_t)(at + other->units);
        }
    }
    for (i = 0; i < view->others_units; i++) {
        half->so[i] += x[i];
        for (l = i; l < view->others_units; l++) {
            half->soo[n3_pair(i, l, view->others_units)] += (int64_t)x[i] * x[l];
        }
        for (u = 0; u < view->units; u++) {
            half->soy[(size_t)i * view->units + u] += (int64_t)x[i] * y[u];
        }
    }
}

/* View k's look at `now`, into its day's half and its window's. */
static void count_look(n3_health_t *health, const int16_t *const *codes, uint8_t k, const n3_now_t *now)
{
    n3_health_view_t *view = &health->views[k];
    add(health, view, &view->half[(uint64_t)now->day * 2u < health->day_ticks ? 0 : 1], codes, k);
    if (health->window != NULL) {
        const size_t half = view->window_count < N3_HEALTH_WINDOW_HALF ? 0u : 1u;
        add(health, view, &health->window[(size_t)k * 2u + half], codes, k);
        view->window_count++;
    }
}

int n3_health_observe(n3_health_t *health, const int16_t *const *codes, const n3_now_t *const *nows)
{
    const int status = usable(health);
    uint8_t k;
    uint16_t u;
    if (status != N3_OK || codes == NULL || nows == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    for (k = 0; k < health->n_views; k++) { /* refused before anything changes */
        if (codes[k] == NULL) {
            return N3_ERR_ARGUMENT;
        }
        for (u = 0; u < health->views[k].units; u++) {
            if (codes[k][u] > Z_LIMIT || codes[k][u] < -Z_LIMIT) {
                return N3_ERR_ARGUMENT;
            }
        }
    }
    for (k = 0; k < health->n_views; k++) {
        n3_health_view_t *view = &health->views[k];
        if (nows[k] == NULL) {
            continue;
        }
        if (view->has_prev && !nows[k]->skipped) {
            count_look(health, codes, k, nows[k]);
        }
        memcpy(view->prev, codes[k], view->units * sizeof(int16_t));
        view->has_prev = 1;
    }
    return N3_OK;
}

static int reaches(int64_t value, int64_t limit)
{
    return value >= limit || value <= -limit;
}

/* A = L D L^T over d unknowns; 0 when a pivot falls below R / 2 or a factor reaches its limit. */
static int factor(uint16_t d, n3_health_work_t *work)
{
    uint16_t i, j, k;
    for (j = 0; j < d; j++) {
        int64_t acc = work->a[n3_pair(j, j, d)];
        for (k = 0; k < j; k++) {
            work->v[k] = n3_rdiv((int64_t)work->l[n3_pair(k, j, d)] * work->pivot[k], ONE_Q);
            acc -= n3_rdiv((int64_t)work->l[n3_pair(k, j, d)] * work->v[k], ONE_Q);
        }
        work->pivot[j] = acc;
        if (acc < RIDGE / 2) {
            return 0;
        }
        for (i = (uint16_t)(j + 1u); i < d; i++) {
            int64_t e = work->a[n3_pair(j, i, d)];
            for (k = 0; k < j; k++) {
                e -= n3_rdiv((int64_t)work->l[n3_pair(k, i, d)] * work->v[k], ONE_Q);
            }
            e = n3_rdiv(e * ONE_Q, work->pivot[j]);
            if (reaches(e, L_LIMIT)) {
                return 0;
            }
            work->l[n3_pair(j, i, d)] = (int32_t)e;
        }
    }
    return 1;
}

/* The fit half's ridge: W (Q16, d x units) into work->w; 0 when the factorisation or the solve is refused. */
static int fit(const sums_t *f, uint16_t d, uint16_t units, n3_health_work_t *work)
{
    uint16_t i, k, l, u;
    for (k = 0; k < d; k++) {
        work->mx[k] = mean(f->sx[k], f->n);
    }
    for (k = 0; k < d; k++) {
        for (l = k; l < d; l++) {
            work->a[n3_pair(k, l, d)] = mean(f->sxx[n3_pair(k, l, d)], f->n) - product(work->mx[k], work->mx[l]);
        }
        work->a[n3_pair(k, k, d)] += RIDGE;
    }
    if (!factor(d, work)) {
        return 0;
    }
    for (u = 0; u < units; u++) {
        int64_t w_sum = 0;
        for (i = 0; i < d; i++) {
            int64_t z = (mean(f->sxy[(size_t)i * units + u], f->n) - product(work->mx[i], work->my[u])) * 64;
            for (k = 0; k < i; k++) {
                z -= n3_rdiv((int64_t)work->l[n3_pair(k, i, d)] * work->w[(size_t)k * units + u], ONE_Q);
            }
            if (reaches(z, SOLVE_LIMIT)) {
                return 0;
            }
            work->w[(size_t)i * units + u] = z;
        }
        for (i = 0; i < d; i++) {
            work->w[(size_t)i * units + u] = n3_rdiv(work->w[(size_t)i * units + u] * 1024, work->pivot[i]);
        }
        for (i = d; i-- > 0;) {
            for (k = (uint16_t)(i + 1u); k < d; k++) {
                work->w[(size_t)i * units + u] -=
                    n3_rdiv((int64_t)work->l[n3_pair(i, k, d)] * work->w[(size_t)k * units + u], ONE_Q);
            }
            {
                const int64_t w = work->w[(size_t)i * units + u];
                if (reaches(w, W_LIMIT)) {
                    return 0;
                }
                w_sum += w < 0 ? -w : w;
            }
        }
        if (w_sum >= W_SUM_LIMIT) {
            return 0;
        }
    }
    return 1;
}

/* R² of y from x (Q16), fitted on one half's sums and scored on the other's; both halves hold N_MIN ticks. */
static int32_t r2(const sums_t *f, const sums_t *s, uint16_t d, uint16_t units, n3_health_work_t *work)
{
    const int64_t eyy = mean(s->syy, s->n);
    int64_t total = eyy, y_about_fit = eyy, residual;
    uint16_t k, l, u;
    for (u = 0; u < units; u++) {
        work->ey[u] = mean(s->sy[u], s->n);
        work->my[u] = mean(f->sy[u], f->n);
        total -= product(work->ey[u], work->ey[u]);
        y_about_fit += -2 * product(work->my[u], work->ey[u]) + product(work->my[u], work->my[u]);
    }
    if (total <= 0 || d == 0 || !fit(f, d, units, work)) {
        return 0;
    }
    for (k = 0; k < d; k++) {
        work->ex[k] = mean(s->sx[k], s->n);
    }
    residual = y_about_fit;
    for (k = 0; k < d; k++) {
        int64_t *v = work->v_units;
        for (u = 0; u < units; u++) {
            v[u] = 0;
        }
        for (l = 0; l < d; l++) {
            const int64_t h = mean(entry(s->sxx, k, l, d), s->n) - product(work->mx[k], work->ex[l]) -
                              product(work->mx[l], work->ex[k]) + product(work->mx[k], work->mx[l]);
            for (u = 0; u < units; u++) {
                v[u] += n3_rdiv(h * work->w[(size_t)l * units + u], ONE);
            }
        }
        for (u = 0; u < units; u++) {
            const int64_t w = work->w[(size_t)k * units + u];
            const int64_t j = mean(s->sxy[(size_t)k * units + u], s->n) - product(work->mx[k], work->ey[u]) -
                              product(work->my[u], work->ex[k]) + product(work->mx[k], work->my[u]);
            residual += -2 * n3_rdiv(w * j, ONE) + n3_rdiv(w * v[u], ONE);
        }
    }
    /* 2^16 - rdiv(residual x 2^16, total), clamped: only a residual between 0 and total is scaled */
    if (residual >= total) {
        return 0;
    }
    return (int32_t)(residual <= 0 ? ONE : ONE - n3_rdiv(residual * ONE, total));
}

static void score_halves(const n3_health_view_t *view, const n3_health_half_t *f, const n3_health_half_t *s,
                         n3_health_work_t *work, n3_health_line_t *line)
{
    sums_t fit_own, score_own, fit_others, score_others;
    line->worth = line->inward = line->between = N3_HEALTH_NONE;
    fit_own = own_sums(f);
    score_own = own_sums(s);
    fit_others = others_sums(f);
    score_others = others_sums(s);
    line->inward = r2(&fit_own, &score_own, view->units, view->units, work);
    line->between = view->others_units ? r2(&fit_others, &score_others, view->others_units, view->units, work) : 0;
    line->worth = (int32_t)n3_rdiv((int64_t)line->inward * (ONE - line->between), ONE);
}

static void score(const n3_health_view_t *view, n3_health_work_t *work, n3_health_line_t *line)
{
    const n3_health_half_t *f = &view->half[0], *s = &view->half[1];
    line->worth = line->inward = line->between = N3_HEALTH_NONE;
    if (f->n < N_MIN || s->n < N_MIN) {
        return;
    }
    score_halves(view, f, s, work, line);
}

static int first_of_input(const n3_health_t *health, uint8_t k)
{
    uint8_t j;
    for (j = 0; j < k; j++) {
        if (health->views[j].input == health->views[k].input) {
            return 0;
        }
    }
    return 1;
}

/* Each input with two or more damaged views is named; where the device mutes, its views are muted unless nobody
 * would be heard. */
static void mute(n3_health_t *health, const n3_health_work_t *work)
{
    uint8_t k, j;
    const int mutes = health->mute != N3_HEALTH_MUTE_NONE;
    for (k = 0; k < health->n_views; k++) {
        const uint8_t input = health->views[k].input;
        uint8_t damaged = 0, heard_after = 0;
        if (!first_of_input(health, k)) {
            continue;
        }
        for (j = 0; j < health->n_views; j++) {
            damaged = (uint8_t)(damaged + (health->views[j].input == input && work->damaged[j]));
            heard_after |= health->views[j].input != input && !health->views[j].muted;
        }
        if (damaged < 2) {
            continue;
        }
        for (j = 0; j < health->n_views; j++) {
            if (health->views[j].input != input) {
                continue;
            }
            health->lines[j].flags |= N3_HEALTH_NAMED;
            if (mutes && heard_after && !health->views[j].muted) {
                health->views[j].muted = 1;
                health->lines[j].flags |= N3_HEALTH_MUTED_TONIGHT;
            }
        }
    }
}

static void reinstate(n3_health_t *health)
{
    uint8_t k;
    for (k = 0; k < health->n_views; k++) {
        n3_health_view_t *view = &health->views[k];
        n3_health_line_t *line = &health->lines[k];
        int good;
        if (!view->muted || (line->flags & N3_HEALTH_MUTED_TONIGHT)) {
            continue;
        }
        good = line->worth > 0 && line->inward >= PRUNE &&
               (view->has_baseline ? 2 * (int64_t)line->worth >= view->baseline : line->worth >= GROW);
        view->good_nights = good ? (uint8_t)(view->good_nights + 1u) : 0;
        if (view->good_nights >= 2) {
            view->good_nights = 0;
            view->muted = 0;
            line->flags |= N3_HEALTH_UNMUTED_TONIGHT;
        }
    }
}

static int32_t lower_median(const int32_t *values, uint8_t n, n3_health_work_t *work)
{
    int32_t *sorted = work->sorted;
    uint8_t i, j;
    for (i = 0; i < n; i++) {
        const int32_t v = values[i];
        for (j = i; j > 0 && sorted[j - 1u] > v; j--) {
            sorted[j] = sorted[j - 1u];
        }
        sorted[j] = v;
    }
    return sorted[(n - 1u) / 2u];
}

/* What the night keeps: each scored worth, the commissioning's record and, on its last night, the baseline. */
static void remember(n3_health_t *health, n3_health_work_t *work)
{
    const int commissioning = health->nights < health->commissioning;
    uint8_t k;
    for (k = 0; k < health->n_views; k++) {
        n3_health_view_t *view = &health->views[k];
        const int32_t worth = health->lines[k].worth;
        if (worth != N3_HEALTH_NONE) {
            view->last_worth = worth;
            view->has_last = 1;
            if (commissioning) {
                view->commissioned[view->n_commissioned++] = worth;
            }
        }
        if (commissioning && health->nights + 1u == health->commissioning && view->n_commissioned > 0) {
            view->baseline = lower_median(view->commissioned, view->n_commissioned, work);
            view->has_baseline = 1;
        }
    }
}

int n3_health_night(n3_health_t *health, n3_health_work_t *work, n3_health_report_t *report)
{
    const int status = usable(health);
    uint8_t k;
    if (status != N3_OK || report == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    if (work_usable(work) != N3_OK) {
        return work_usable(work);
    }
    memset(health->lines, 0, (size_t)health->n_views * sizeof *health->lines);
    memset(report, 0, sizeof *report);
    report->n_views = health->n_views;
    report->views = health->lines;
    for (k = 0; k < health->n_views; k++) {
        const n3_health_view_t *view = &health->views[k];
        n3_health_line_t *line = &health->lines[k];
        int scored, low_twice, flagged;
        score(view, work, line);
        scored = line->worth != N3_HEALTH_NONE;
        low_twice = scored && line->worth < PRUNE && view->has_last && view->last_worth < PRUNE;
        flagged = !view->muted && scored && (line->worth == 0 || low_twice);
        line->sender = view->sender;
        line->input = view->input;
        work->damaged[k] = (uint8_t)(flagged && line->inward < PRUNE);
        line->flags = (uint8_t)((flagged ? N3_HEALTH_FLAGGED : 0) | (work->damaged[k] ? N3_HEALTH_DAMAGED : 0));
    }
    mute(health, work);
    reinstate(health);
    remember(health, work);
    for (k = 0; k < health->n_views; k++) {
        n3_health_view_t *view = &health->views[k];
        n3_health_line_t *line = &health->lines[k];
        line->flags |= view->muted ? N3_HEALTH_MUTED : 0;
        line->baseline = view->has_baseline ? view->baseline : N3_HEALTH_NONE;
        line->severity = N3_HEALTH_NONE;
        if (view->has_baseline && line->worth != N3_HEALTH_NONE) {
            const int64_t fall = view->baseline == 0 ? 0 : n3_rdiv((int64_t)(view->baseline - line->worth) * 256,
                                                                    view->baseline);
            line->severity = (int32_t)(fall < 0 ? 0 : fall > 255 ? 255 : fall);
        }
        start_day(health, k);
    }
    health->nights += health->nights < UINT32_MAX;
    return N3_OK;
}

/* The views of one input look together, so their windows close together. */
static int window_closed(const n3_health_t *health, uint8_t k)
{
    return health->window != NULL && health->views[k].window_count == N3_HEALTH_WINDOW;
}

/* The inputs whose window closed into `lines`, in ascending number, nothing said of them yet; returns how many. */
static uint8_t closed_inputs(const n3_health_t *health, n3_health_window_line_t *lines)
{
    uint8_t n = 0, k, i;
    for (k = 0; k < health->n_views; k++) {
        const uint8_t input = health->views[k].input;
        if (!window_closed(health, k)) {
            continue;
        }
        i = 0;
        while (i < n && lines[i].input < input) {
            i++;
        }
        if (i == n || lines[i].input != input) {
            memmove(&lines[i + 1u], &lines[i], (size_t)(n - i) * sizeof *lines);
            lines[i].input = input;
            lines[i].flags = 0;
            n++;
        }
    }
    return n;
}

/* Whether the window before named the input too; this one's name is kept for the next. */
static int named_again(n3_health_t *health, uint8_t input, int named)
{
    int before = 0;
    uint8_t k;
    for (k = 0; k < health->n_views; k++) {
        if (health->views[k].input == input) {
            before |= health->views[k].named_before;
            health->views[k].named_before = (uint8_t)named;
        }
    }
    return named && before;
}

/* Two or more of the input's views not muted scored a worth of 0 on the window. */
static int named_in_window(const n3_health_t *health, const int32_t *worth, uint8_t input)
{
    uint8_t zeros = 0, j;
    for (j = 0; j < health->n_views; j++) {
        zeros = (uint8_t)(zeros + (health->views[j].input == input && !health->views[j].muted && worth[j] == 0));
    }
    return zeros >= 2;
}

/* The input's views muted, unless no other input's view would be heard; 1 when muted. */
static int mute_input(n3_health_t *health, uint8_t input)
{
    uint8_t j, heard_after = 0;
    for (j = 0; j < health->n_views; j++) {
        heard_after = (uint8_t)(heard_after || (health->views[j].input != input && !health->views[j].muted));
    }
    for (j = 0; heard_after && j < health->n_views; j++) {
        health->views[j].muted = (uint8_t)(health->views[j].muted || health->views[j].input == input);
    }
    return heard_after;
}

int n3_health_window(n3_health_t *health, n3_health_work_t *work, n3_health_window_t *report)
{
    const int status = usable(health);
    n3_health_window_line_t *lines;
    int32_t *worth;
    uint8_t k, i, closed;
    if (status != N3_OK || report == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    if (work_usable(work) != N3_OK) {
        return work_usable(work);
    }
    lines = health->window_lines;
    closed = closed_inputs(health, lines);
    if (closed == 0) {
        return 0;
    }
    worth = work->worth;
    for (k = 0; k < health->n_views; k++) {
        n3_health_line_t line;
        worth[k] = N3_HEALTH_NONE;
        if (window_closed(health, k) && !health->views[k].muted) {
            score_halves(&health->views[k], &health->window[(size_t)k * 2u], &health->window[(size_t)k * 2u + 1u],
                         work, &line);
            worth[k] = line.worth;
        }
    }
    memset(report, 0, sizeof *report);
    report->n_inputs = closed;
    report->inputs = lines;
    for (i = 0; i < report->n_inputs; i++) { /* every input named before any is muted: the names are this window's */
        lines[i].flags = named_in_window(health, worth, lines[i].input) ? N3_HEALTH_WINDOW_NAMED : 0;
    }
    for (i = 0; i < report->n_inputs; i++) {
        if (named_again(health, lines[i].input, lines[i].flags != 0) && mute_input(health, lines[i].input)) {
            lines[i].flags |= N3_HEALTH_WINDOW_MUTED;
        }
    }
    for (k = 0; k < health->n_views; k++) {
        if (window_closed(health, k)) {
            empty_window(health, k);
        }
    }
    return 1;
}

/* --- the record of its nights, kept across restarts (arithmetic.md, 16k) ----------------------------------------- */

#define RECORD_WORTHS 16u

static int32_t record_word(const uint8_t *at)
{
    return (int32_t)n3_rd32(at);
}

static void put_word(uint8_t *at, int32_t value)
{
    const uint32_t bits = (uint32_t)value;
    at[0] = (uint8_t)(bits & 0xFFu);
    at[1] = (uint8_t)((bits >> 8) & 0xFFu);
    at[2] = (uint8_t)((bits >> 16) & 0xFFu);
    at[3] = (uint8_t)(bits >> 24);
}

static int worth_valid(int32_t worth, uint8_t known)
{
    return known ? worth >= 0 && worth <= ONE : worth == 0;
}

void n3_health_record(const n3_health_t *health, uint8_t *out)
{
    const size_t stride = N3_DEVICE_DAYS_VIEW(health->commissioning);
    uint8_t k, i;
    for (k = 0; k < health->n_views; k++) {
        const n3_health_view_t *view = &health->views[k];
        uint8_t *at = out + (size_t)k * stride;
        memset(at, 0, stride);
        at[0] = view->muted;
        at[1] = view->good_nights;
        at[2] = view->has_last;
        at[3] = view->has_baseline;
        at[4] = view->n_commissioned;
        put_word(at + 8, view->last_worth);
        put_word(at + 12, view->baseline);
        for (i = 0; i < view->n_commissioned; i++) {
            put_word(at + RECORD_WORTHS + 4u * i, view->commissioned[i]);
        }
    }
}

int n3_health_record_valid(const n3_health_t *health, const uint8_t *in, uint32_t nights)
{
    const size_t stride = N3_DEVICE_DAYS_VIEW(health->commissioning);
    uint8_t k;
    uint32_t i;
    for (k = 0; k < health->n_views; k++) {
        const uint8_t *at = in + (size_t)k * stride;
        const uint8_t muted = at[0], good = at[1], has_last = at[2], has_baseline = at[3], recorded = at[4];
        if (muted > 1 || good > 1 || has_last > 1 || has_baseline > 1 || (good && !muted) || at[5] || at[6] || at[7] ||
            recorded > health->commissioning || recorded > nights ||
            (has_baseline && (nights < health->commissioning || recorded == 0)) ||
            !worth_valid(record_word(at + 8), has_last) || !worth_valid(record_word(at + 12), has_baseline)) {
            return 0;
        }
        for (i = 0; i < health->commissioning; i++) {
            if (!worth_valid(record_word(at + RECORD_WORTHS + 4u * i), i < recorded)) {
                return 0;
            }
        }
    }
    return 1;
}

void n3_health_take_record(n3_health_t *health, const uint8_t *in, uint32_t nights)
{
    const size_t stride = N3_DEVICE_DAYS_VIEW(health->commissioning);
    uint8_t k, i;
    for (k = 0; k < health->n_views; k++) {
        n3_health_view_t *view = &health->views[k];
        const uint8_t *at = in + (size_t)k * stride;
        view->muted = at[0];
        view->good_nights = at[1];
        view->has_last = at[2];
        view->has_baseline = at[3];
        view->n_commissioned = at[4];
        view->last_worth = record_word(at + 8);
        view->baseline = record_word(at + 12);
        memset(view->commissioned, 0, 4u * health->commissioning);
        for (i = 0; i < view->n_commissioned; i++) {
            view->commissioned[i] = record_word(at + RECORD_WORTHS + 4u * i);
        }
        start_day(health, k);
    }
    health->nights = nights;
}
