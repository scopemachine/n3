/* n3_reward: spec/critics/reward.md, sections 4 to 9. Every product's bound is section 8's. */
#include "n3_reward.h"

#include <string.h>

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

static int64_t rdiv(int64_t n, int64_t d)
{
    return n >= 0 ? (n + d / 2) / d : -((-n + d / 2) / d);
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

static int64_t isqrt(int64_t value)
{
    uint64_t n = (uint64_t)value, root = 0, bit = 1ull << 62;
    while (bit > n) {
        bit >>= 2;
    }
    while (bit != 0) {
        if (n >= root + bit) {
            n -= root + bit;
            root = (root >> 1) + bit;
        } else {
            root >>= 1;
        }
        bit >>= 2;
    }
    return (int64_t)root;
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

/* Section 6, step 1: the marks; step 2: each input centred and scaled by its statistics up to the last tick. */
static void features(n3_reward_t *c, const layout_t *l, const int32_t *x, const uint8_t *acts, int64_t *phi)
{
    const unsigned centring = c->horizon + 3u, n = (unsigned)c->readings + c->acts;
    int64_t *mean = (int64_t *)(void *)at(c, l->mean), *square = (int64_t *)(void *)at(c, l->square);
    int32_t *marks = (int32_t *)(void *)at(c, l->marks);
    unsigned i;
    for (i = 0; i < c->acts; i++) {
        marks[i] = (int32_t)clamp((((int64_t)marks[i] * KEEP) >> 8) + (int64_t)MARK_STEP * acts[i], 0, U_MAX);
    }
    for (i = 0; i < n; i++) {
        const int reading = i < c->readings;
        const int64_t u = reading ? x[i] : marks[i - c->readings], floor = reading ? F_READ : F_MARK, big = u * 256;
        int64_t spread, moved;
        if (c->t == 0) {
            mean[i] = big * (1ll << centring);
            square[i] = 0;
        }
        spread = isqrt(square[i]);
        phi[i] = clamp((big - (mean[i] >> centring)) * UNIT / (spread > floor ? spread : floor), -PHI_MAX, PHI_MAX);
        mean[i] += big - (mean[i] >> centring);
        moved = big - (mean[i] >> centring);
        square[i] += (moved * moved - square[i]) >> centring;
    }
    phi[n] = UNIT;
}

/* See: a tick's features kept, with their value and the step they take (section 6, step 3). */
static void see(n3_reward_t *c, const layout_t *l, const int64_t *phi)
{
    const unsigned d = (unsigned)c->readings + c->acts + 1u;
    const int64_t *w = (const int64_t *)(void *)at(c, l->weight);
    int32_t *last = (int32_t *)(void *)at(c, l->last);
    int64_t sum = 0, dot = 0;
    unsigned j;
    for (j = 0; j < d; j++) {
        sum += phi[j] * phi[j];
        dot += phi[j] * w[j];
        last[j] = (int32_t)phi[j];
    }
    c->step = rdiv(1ll << (45u - c->horizon), sum);
    c->value = clamp(rsh(dot, 20), -V_MAX, V_MAX);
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

/* Step 5: the verdict, read with the weights as they are, before the value learns from delta. */
static int64_t verdict_of(n3_reward_t *c, const layout_t *l, const uint8_t *acts, const int64_t *phi, int64_t felt)
{
    const int64_t *w = (const int64_t *)(void *)at(c, l->weight);
    const int32_t *last = (const int32_t *)(void *)at(c, l->last);
    int64_t parts = 0;
    unsigned i;
    for (i = 0; i < c->acts; i++) {
        const unsigned j = c->readings + i;
        parts += rsh(w[j] * (phi[j] - last[j]), 20);
    }
    for (i = 0; i < c->readings; i++) {
        const int64_t change = phi[i] - last[i];
        parts += rsh(w[i] * (change - own_change(c, l, acts, i, change)), 20);
    }
    return felt + discounted(parts, c->horizon) - (c->habit >> (c->horizon + 5u));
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
        *m = (int32_t)(*m + rdiv(phi[i] - last[i] - *m, (int64_t)count[which]));
    }
}

/* Step 8: true online TD(lambda), lambda = gamma, on the last tick's features. */
static void learn_value(n3_reward_t *c, const layout_t *l, int64_t delta, int64_t ahead)
{
    const unsigned d = (unsigned)c->readings + c->acts + 1u, s = c->horizon;
    const int64_t keep = (1ll << s) - 1, decay = rdiv(keep * keep * 65536, 1ll << (2u * s));
    const int64_t moved = c->value - c->value_before;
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

int n3_reward_step(n3_reward_t *critic, const int32_t *x, int32_t reward, const uint8_t *c, const int8_t *s,
                   n3_reward_report_t *report)
{
    int64_t phi[N3_REWARD_MAX_INPUTS + 1], dot = 0, ahead, felt, delta, lesson_sum = 0;
    const int64_t *w;
    layout_t l;
    unsigned j, k, d, acted = 0, horizon;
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
    d = (unsigned)critic->readings + critic->acts + 1u;
    memset(report, 0, sizeof *report);
    features(critic, &l, x, c, phi);
    if (critic->t == 0) {
        see(critic, &l, phi);
        report->value = critic->value;
        critic->t = 1;
        return N3_OK;
    }
    w = (const int64_t *)(void *)at(critic, l.weight);
    for (j = 0; j < d; j++) {
        dot += phi[j] * w[j];
    }
    ahead = clamp(rsh(dot, 20), -V_MAX, V_MAX);
    felt = (int64_t)reward * (1ll << (20u - horizon));
    delta = felt + discounted(ahead, horizon) - critic->value;
    for (k = 0; k < critic->acts; k++) {
        acted |= c[k] > 0;
    }
    if (acted) {
        report->judged = 1;
        report->verdict = verdict_of(critic, &l, c, phi, felt);
        for (k = 0; k < critic->acts && critic->t >= (1u << (horizon + 5u)); k++) {
            const int64_t lesson = c[k] > 0 ? -sign(report->verdict) * s[k] : 0;
            report->lessons = (uint8_t)(report->lessons + (lesson != 0));
            lesson_sum += lesson;
        }
        report->side = (int8_t)sign(lesson_sum);
        if (critic->own_effect == N3_REWARD_LEARNED) {
            learn_own_effect(critic, &l, c, phi);
        }
    }
    learn_value(critic, &l, delta, ahead);
    see(critic, &l, phi);
    critic->habit += delta - (critic->habit >> (horizon + 5u));
    critic->t += critic->t < UINT32_MAX;
    report->surprise = delta;
    report->value = critic->value;
    return N3_OK;
}
