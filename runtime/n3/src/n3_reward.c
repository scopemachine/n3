/* The reward critic n3 ships: spec/critics/reward.md, sections 4 to 9. Every product's bound is section 8's. */
#include <string.h>

#include "n3_internal.h"

#define STATE_MARK 0x6E33EE01u
#define UNIT 64
#define PHI_MAX 32768
#define U_MAX 2097151
#define KEEP 230
#define MARK_STEP 6630
#define F_READ 256
#define F_MARK 65536
#define V_MAX (1ll << 33)
#define W_MAX (1ll << 42)
#define E_MAX (1ll << 26)
#define O_MAX (1ll << 17)
#define F_MAX (1ll << 32)

struct n3_reward {
    uint32_t mark;
    uint32_t t;
    uint32_t bytes;
    uint8_t readings, acts, horizon, own_effect;
    int64_t habit;        /* b: the surprise's mean x 2^H */
    int64_t value;        /* V */
    int64_t value_before; /* V° */
    int64_t step;         /* alpha, in 2^-48 */
};
typedef char n3_reward_header_is_48_bytes[sizeof(struct n3_reward) == 48 ? 1 : -1];

typedef struct {
    size_t mean, square, weight, trace, last, marks, own, own_means, total;
} layout_t;

/* Section 5, in this order after the header: int64 means, squares and weights; int32 traces, last features and marks;
 * per act a declared list or a learned count; learned, per act and reading a mean change. */
static layout_t layout_of(unsigned readings, unsigned acts, unsigned own_effect)
{
    const size_t n = readings + acts, d = n + 1u;
    layout_t l;
    l.mean = sizeof(struct n3_reward);
    l.square = l.mean + 8u * n;
    l.weight = l.square + 8u * n;
    l.trace = l.weight + 8u * d;
    l.last = l.trace + 4u * d;
    l.marks = l.last + 4u * d;
    l.own = l.marks + 4u * acts;
    l.own_means = l.own + 4u * acts;
    l.total = l.own_means + (own_effect == N3_REWARD_LEARNED ? 4u * acts * readings : 0u);
    l.total = (l.total + 7u) & ~(size_t)7u;
    return l;
}

static uint32_t reading_bits(unsigned readings)
{
    return readings == 0 ? 0u : (uint32_t)((1ull << readings) - 1u);
}

static int sizes_ok(unsigned readings, unsigned acts, unsigned horizon, unsigned own_effect)
{
    return acts >= 1 && readings + acts <= N3_REWARD_MAX_INPUTS && horizon >= 1 && horizon <= N3_REWARD_MAX_HORIZON &&
           (own_effect == N3_REWARD_DECLARED || own_effect == N3_REWARD_LEARNED);
}

static int settings_ok(const n3_reward_settings_t *s)
{
    unsigned k;
    if (!sizes_ok(s->readings, s->acts, s->horizon, s->own_effect)) {
        return 0;
    }
    for (k = 0; k < N3_REWARD_MAX_INPUTS; k++) {
        const uint32_t allowed = k < s->acts && s->own_effect == N3_REWARD_DECLARED ? reading_bits(s->readings) : 0u;
        if ((s->declared[k] & ~allowed) != 0) {
            return 0;
        }
    }
    return 1;
}

static int usable(const n3_reward_t *c)
{
    return c->mark == STATE_MARK && sizes_ok(c->readings, c->acts, c->horizon, c->own_effect) &&
           c->bytes == layout_of(c->readings, c->acts, c->own_effect).total;
}

static int64_t rsh(int64_t x, unsigned n)
{
    return (x + (1ll << (n - 1u))) >> n;
}

static int64_t clamp(int64_t x, int64_t lo, int64_t hi)
{
    return x < lo ? lo : x > hi ? hi : x;
}

static int64_t sign(int64_t x)
{
    return (x > 0) - (x < 0);
}

/* gamma x, with gamma = 1 - 2^-S */
static int64_t discounted(int64_t x, unsigned horizon)
{
    return x - rsh(x, horizon);
}

static unsigned char *at(n3_reward_t *c, size_t offset)
{
    return (unsigned char *)c + offset;
}

int n3_reward_bytes(const n3_reward_settings_t *settings, size_t *bytes)
{
    if (settings == NULL || bytes == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!settings_ok(settings)) {
        return N3_ERR_UNSUPPORTED;
    }
    *bytes = layout_of(settings->readings, settings->acts, settings->own_effect).total;
    return N3_OK;
}

int n3_reward_start(void *memory, size_t bytes, const n3_reward_settings_t *settings, n3_reward_t **critic)
{
    layout_t l;
    n3_reward_t *c;
    if (memory == NULL || settings == NULL || critic == NULL || (uintptr_t)memory % 8u != 0) {
        return N3_ERR_ARGUMENT;
    }
    if (!settings_ok(settings)) {
        return N3_ERR_UNSUPPORTED;
    }
    l = layout_of(settings->readings, settings->acts, settings->own_effect);
    if (bytes < l.total) {
        return N3_ERR_BUFFER;
    }
    memset(memory, 0, l.total);
    c = (n3_reward_t *)memory;
    c->bytes = (uint32_t)l.total;
    c->readings = settings->readings;
    c->acts = settings->acts;
    c->horizon = settings->horizon;
    c->own_effect = settings->own_effect;
    if (settings->own_effect == N3_REWARD_DECLARED) {
        memcpy(at(c, l.own), settings->declared, 4u * settings->acts);
    }
    c->mark = STATE_MARK;
    *critic = c;
    return N3_OK;
}

static int arguments_ok(const n3_reward_t *c, const int32_t *x, int32_t reward, const uint8_t *acts, const int8_t *s)
{
    unsigned i;
    if ((x == NULL && c->readings > 0) || acts == NULL || s == NULL) {
        return 0;
    }
    if (reward > N3_REWARD_REWARD_MAX || reward < -N3_REWARD_REWARD_MAX) {
        return 0;
    }
    for (i = 0; i < c->readings; i++) {
        if (x[i] > N3_REWARD_READING_MAX || x[i] < -N3_REWARD_READING_MAX) {
            return 0;
        }
    }
    for (i = 0; i < c->acts; i++) {
        if (s[i] < -1 || s[i] > 1) {
            return 0;
        }
    }
    return 1;
}

/* gamma lambda = gamma^2, in 2^-16: what a trace keeps a tick (section 6, step 8) */
static int64_t trace_kept(unsigned horizon)
{
    const int64_t keep = (1ll << horizon) - 1;
    return n3_rdiv(keep * keep * 65536, 1ll << (2u * horizon));
}

/* Section 6, step 1: the marks. */
static void raise_marks(n3_reward_t *c, const layout_t *l, const uint8_t *acts)
{
    int32_t *marks = (int32_t *)(void *)at(c, l->marks);
    unsigned k;
    for (k = 0; k < c->acts; k++) {
        marks[k] = (int32_t)clamp((((int64_t)marks[k] * KEEP) >> 8) + (int64_t)MARK_STEP * acts[k], 0, U_MAX);
    }
}

/* Step 2, for one input: centred and scaled by its statistics up to the last tick, */
static int64_t feature(n3_reward_t *c, const layout_t *l, unsigned i, int64_t u)
{
    const int64_t mean = ((const int64_t *)(void *)at(c, l->mean))[i] >> (c->horizon + 3u);
    const int64_t spread = (int64_t)n3_isqrt((uint64_t)((const int64_t *)(void *)at(c, l->square))[i]);
    const int64_t floor = i < c->readings ? F_READ : F_MARK;
    return clamp((u * 256 - mean) * UNIT / (spread > floor ? spread : floor), -PHI_MAX, PHI_MAX);
}

/* which then take it. */
static void take(n3_reward_t *c, const layout_t *l, unsigned i, int64_t u)
{
    const unsigned centring = c->horizon + 3u;
    int64_t *mean = (int64_t *)(void *)at(c, l->mean) + i, *square = (int64_t *)(void *)at(c, l->square) + i;
    int64_t moved;
    *mean += u * 256 - (*mean >> centring);
    moved = u * 256 - (*mean >> centring);
    *square += (moved * moved - *square) >> centring;
}

static void features(n3_reward_t *c, const layout_t *l, const int32_t *x, int64_t *phi)
{
    const unsigned n = (unsigned)c->readings + c->acts;
    const int32_t *marks = (const int32_t *)(void *)at(c, l->marks);
    unsigned i;
    for (i = 0; i < n; i++) {
        const int64_t u = i < c->readings ? x[i] : marks[i - c->readings];
        if (c->t == 0) {
            ((int64_t *)(void *)at(c, l->mean))[i] = u * 256 * (1ll << (c->horizon + 3u));
        }
        phi[i] = feature(c, l, i, u);
        take(c, l, i, u);
    }
    phi[n] = UNIT;
}

static int64_t value_of(n3_reward_t *c, const layout_t *l, const int64_t *phi)
{
    const unsigned d = (unsigned)c->readings + c->acts + 1u;
    const int64_t *w = (const int64_t *)(void *)at(c, l->weight);
    int64_t dot = 0;
    unsigned j;
    for (j = 0; j < d; j++) {
        dot += phi[j] * w[j];
    }
    return clamp(rsh(dot, 20), -V_MAX, V_MAX);
}

/* See: a tick's features kept, with their value and the step they take (section 6, step 3). */
static void see(n3_reward_t *c, const layout_t *l, const int64_t *phi)
{
    const unsigned d = (unsigned)c->readings + c->acts + 1u;
    int32_t *last = (int32_t *)(void *)at(c, l->last);
    int64_t sum = 0;
    unsigned j;
    for (j = 0; j < d; j++) {
        sum += phi[j] * phi[j];
        last[j] = (int32_t)phi[j];
    }
    c->step = n3_rdiv(1ll << (45u - c->horizon), sum);
    c->value = value_of(c, l, phi);
}

static int64_t own_change(const n3_reward_t *c, const layout_t *l, const uint8_t *acts, unsigned i, int64_t change)
{
    const unsigned char *base = (const unsigned char *)c;
    unsigned k;
    if (c->own_effect == N3_REWARD_DECLARED) {
        const uint32_t *declared = (const uint32_t *)(const void *)(base + l->own);
        for (k = 0; k < c->acts; k++) {
            if (acts[k] > 0 && ((declared[k] >> i) & 1u) != 0) {
                return change;
            }
        }
        return 0;
    } else {
        const int32_t *means = (const int32_t *)(const void *)(base + l->own_means);
        int64_t usual = 0;
        for (k = 0; k < c->acts; k++) {
            usual += (int64_t)acts[k] * means[k * c->readings + i];
        }
        return clamp(usual, -O_MAX, O_MAX);
    }
}

/* Step 5: the verdict, read with the weights as they are, before the value learns from delta; `n_seen`: the readings whose
 * change tells of the acts, all of them or, after a gap, none. */
static int64_t verdict_of(n3_reward_t *c, const layout_t *l, const uint8_t *acts, unsigned n_seen, const int64_t *phi,
                          int64_t felt)
{
    const int64_t *w = (const int64_t *)(void *)at(c, l->weight);
    const int32_t *last = (const int32_t *)(void *)at(c, l->last);
    int64_t parts = 0;
    unsigned i;
    for (i = 0; i < c->acts; i++) {
        const unsigned j = c->readings + i;
        parts += rsh(w[j] * (phi[j] - last[j]), 20);
    }
    for (i = 0; i < n_seen; i++) {
        const int64_t change = phi[i] - last[i];
        parts += rsh(w[i] * (change - own_change(c, l, acts, i, change)), 20);
    }
    return felt + discounted(parts, c->horizon) - (c->habit >> (c->horizon + 5u));
}

/* Step 6: what the verdict teaches, once the warm-up is over. */
static void lessons_of(const n3_reward_t *c, const uint8_t *acts, const int8_t *s, n3_reward_report_t *report)
{
    int64_t sum = 0;
    unsigned k;
    for (k = 0; k < c->acts && c->t >= (1u << (c->horizon + 5u)); k++) {
        const int64_t lesson = acts[k] > 0 ? -sign(report->verdict) * s[k] : 0;
        report->lessons = (uint8_t)(report->lessons + (lesson != 0));
        sum += lesson;
    }
    report->side = (int8_t)sign(sum);
}

/* Step 7: a lone act's mean change of each reading, step 1/n. */
static void learn_own_effect(n3_reward_t *c, const layout_t *l, const uint8_t *acts, const int64_t *phi)
{
    uint32_t *count = (uint32_t *)(void *)at(c, l->own);
    int32_t *means = (int32_t *)(void *)at(c, l->own_means);
    const int32_t *last = (const int32_t *)(void *)at(c, l->last);
    unsigned k, i, done = 0, which = 0;
    for (k = 0; k < c->acts; k++) {
        done += acts[k];
        which = acts[k] > 0 ? k : which;
    }
    if (done != 1) {
        return;
    }
    count[which] += count[which] < UINT32_MAX;
    for (i = 0; i < c->readings; i++) {
        int32_t *m = &means[which * c->readings + i];
        *m = (int32_t)(*m + n3_rdiv(phi[i] - last[i] - *m, (int64_t)count[which]));
    }
}

/* Step 8: true online TD(lambda), lambda = gamma, on the last tick's features. */
static void learn_value(n3_reward_t *c, const layout_t *l, int64_t delta, int64_t ahead)
{
    const unsigned d = (unsigned)c->readings + c->acts + 1u;
    const int64_t decay = trace_kept(c->horizon), moved = c->value - c->value_before;
    int64_t *w = (int64_t *)(void *)at(c, l->weight);
    int32_t *e = (int32_t *)(void *)at(c, l->trace);
    const int32_t *last = (const int32_t *)(void *)at(c, l->last);
    int64_t seen = 0, room;
    unsigned j;
    for (j = 0; j < d; j++) {
        e[j] = (int32_t)rsh((int64_t)e[j] * decay, 16);
        seen += (int64_t)last[j] * e[j];
    }
    room = clamp((1ll << 30) - seen, -F_MAX, F_MAX);
    for (j = 0; j < d; j++) {
        const int64_t step = rsh(c->step * last[j], 18);
        e[j] = (int32_t)clamp(e[j] + rsh(step * room, 30), -E_MAX, E_MAX);
        w[j] = clamp(w[j] + rsh(e[j] * (delta + moved) - step * moved, 10), -W_MAX, W_MAX);
    }
    c->value_before = ahead;
}

static void fade(int32_t *echo, unsigned n, uint32_t share, uint32_t skipped)
{
    const uint64_t left = n3_share_over(share, skipped);
    unsigned j;
    for (j = 0; j < n; j++) {
        echo[j] = (int32_t)n3_faded_signed(echo[j], left);
    }
}

/* What the time of a gap leaves of what comes after it: gamma, over the ticks skipped. */
static int64_t discounted_over(int64_t x, unsigned horizon, uint32_t skipped)
{
    const uint32_t gamma = 0u - (1u << (32u - horizon)); /* 2^32 - 2^(32 - S) */
    return n3_faded_signed(x, n3_share_over(gamma, skipped));
}

static int any_done(const n3_reward_t *c, const uint8_t *acts)
{
    unsigned k;
    for (k = 0; k < c->acts; k++) {
        if (acts[k] > 0) {
            return 1;
        }
    }
    return 0;
}

/* Section 6, "After a gap": what was done is judged on the marks alone, which then fade before this tick is seen. */
static void judge_before_a_gap(n3_reward_t *c, const layout_t *l, const uint8_t *acts, int64_t felt, uint32_t skipped,
                               int64_t *phi, n3_reward_report_t *report)
{
    int32_t *marks = (int32_t *)(void *)at(c, l->marks);
    if (any_done(c, acts)) {
        unsigned k;
        for (k = 0; k < c->acts; k++) {
            phi[c->readings + k] = feature(c, l, c->readings + k, marks[k]);
        }
        report->judged = 1;
        report->verdict = verdict_of(c, l, acts, 0, phi, felt);
    }
    fade(marks, c->acts, (uint32_t)KEEP << 24, skipped);
}

int n3_reward_step(n3_reward_t *critic, const int32_t *x, int32_t reward, const uint8_t *c, const int8_t *s,
                   uint32_t skipped, n3_reward_report_t *report)
{
    int64_t phi[N3_REWARD_MAX_INPUTS + 1], ahead, felt, delta;
    layout_t l;
    unsigned horizon;
    if (critic == NULL || report == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!usable(critic)) {
        return N3_ERR_STATE;
    }
    if (!arguments_ok(critic, x, reward, c, s)) {
        return N3_ERR_ARGUMENT;
    }
    l = layout_of(critic->readings, critic->acts, critic->own_effect);
    horizon = critic->horizon;
    felt = (int64_t)reward * (1ll << (20u - horizon));
    memset(report, 0, sizeof *report);
    raise_marks(critic, &l, c);
    if (critic->t == 0) {
        features(critic, &l, x, phi);
        see(critic, &l, phi);
        report->value = critic->value;
        critic->t = 1;
        return N3_OK;
    }
    if (skipped > 0) {
        judge_before_a_gap(critic, &l, c, felt, skipped, phi, report);
        features(critic, &l, x, phi);
    } else {
        features(critic, &l, x, phi);
        if (any_done(critic, c)) {
            report->judged = 1;
            report->verdict = verdict_of(critic, &l, c, critic->readings, phi, felt);
            if (critic->own_effect == N3_REWARD_LEARNED) {
                learn_own_effect(critic, &l, c, phi);
            }
        }
    }
    lessons_of(critic, c, s, report);
    ahead = value_of(critic, &l, phi);
    delta = felt + discounted_over(discounted(ahead, horizon), horizon, skipped) - critic->value;
    learn_value(critic, &l, delta, ahead);
    see(critic, &l, phi);
    if (skipped > 0) {
        fade((int32_t *)(void *)at(critic, l.trace), (unsigned)critic->readings + critic->acts + 1u,
             (uint32_t)trace_kept(horizon) << 16, skipped);
    } else {
        critic->habit += delta - (critic->habit >> (horizon + 5u));
    }
    critic->t += critic->t < UINT32_MAX;
    report->surprise = delta;
    report->value = critic->value;
    return N3_OK;
}
