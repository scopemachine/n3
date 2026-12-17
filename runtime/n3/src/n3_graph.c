/* The front plug-in `graph`, version 2 (spec/ops.md): a front as a list of n³'s operations (OpsV1, OpsV2). The blob
 * states what the rules derive (each value's shape, range, storage, offsets); open checks every field against its
 * own derivation, so a step runs from the blob alone. Values and the state are read and written byte by byte. */
#include "n3_internal.h"

#define HEADER 12u
#define RECORD 32u
#define MAX_PORTS_OF_GRAPH 4u
#define SIDE_MAX 65535u
#define SHIFT_MAX 30u
#define STARTED 4u
#define PORT_UNITS_TOP 65535u

enum { SCALE = 1, SUB, ABSDIFF, POSITIVE, CONCAT, LEAKY, CONV2D, MAXPOOL2, SUM_SPACE, AVGPOOL2, DELAY, RESAMPLE };
enum { U8, I8, U16, I16, I32, STORAGES };

typedef struct {
    const uint8_t *blob;
    uint16_t n_ops;
    uint8_t n_ports;
    uint16_t in_h, in_w, in_c;
    size_t ports_at;
    uint32_t state_bytes;
} graph_t;

typedef char graph_fits_a_front[sizeof(graph_t) <= N3_FRONT_PARAMS_BYTES ? 1 : -1];

/* One operation's record (section 4), or the input as value 0. */
typedef struct {
    uint8_t code, n_in, storage;
    uint16_t h, w, c;
    uint32_t attr_len;
    uint32_t offset, state_at;
    uint64_t size;
    int64_t lo, hi;
    const uint8_t *inputs, *attrs, *next;
} op_t;

static uint32_t padded(uint32_t n)
{
    return (n + 3u) & ~3u;
}

static const uint8_t width[STORAGES] = {1, 1, 2, 2, 4};

static int storage_of(int64_t lo, int64_t hi)
{
    if (lo >= 0 && hi <= 255) {
        return U8;
    }
    if (lo >= -128 && hi <= 127) {
        return I8;
    }
    if (lo >= 0 && hi <= 65535) {
        return U16;
    }
    return lo >= -32768 && hi <= 32767 ? I16 : I32;
}

static int fits(int64_t v)
{
    return v >= INT32_MIN && v <= INT32_MAX;
}

static int32_t load(const uint8_t *base, uint8_t storage, uint32_t i)
{
    switch (storage) {
    case U8: return base[i];
    case I8: return (int8_t)base[i];
    case U16: return n3_rd16(base + 2u * i);
    case I16: return (int16_t)n3_rd16(base + 2u * i);
    default: return (int32_t)n3_rd32(base + 4u * i);
    }
}

static void store(uint8_t *base, uint8_t storage, uint32_t i, int32_t value)
{
    const uint32_t v = (uint32_t)value;
    uint8_t *p = base + (uint32_t)width[storage] * i;
    p[0] = (uint8_t)v;
    if (width[storage] > 1) {
        p[1] = (uint8_t)(v >> 8);
    }
    if (width[storage] > 2) {
        p[2] = (uint8_t)(v >> 16);
        p[3] = (uint8_t)(v >> 24);
    }
}

/* The record at `at`, if the blob holds it whole up to `end`, with its inputs' and attributes' padding zero. */
static int read_record(const uint8_t *at, const uint8_t *end, op_t *op)
{
    uint32_t i, inputs_len;
    if ((size_t)(end - at) < RECORD) {
        return 0;
    }
    op->code = at[0];
    op->n_in = at[1];
    op->storage = at[2];
    if (at[3] != 0 || n3_rd16(at + 10) != 0) {
        return 0;
    }
    op->h = n3_rd16(at + 4);
    op->w = n3_rd16(at + 6);
    op->c = n3_rd16(at + 8);
    op->attr_len = n3_rd32(at + 12);
    op->offset = n3_rd32(at + 16);
    op->state_at = n3_rd32(at + 20);
    op->lo = (int32_t)n3_rd32(at + 24);
    op->hi = (int32_t)n3_rd32(at + 28);
    op->size = (uint64_t)op->h * op->w * op->c;
    op->inputs = at + RECORD;
    inputs_len = padded((uint32_t)op->n_in * 2u);
    if ((size_t)(end - op->inputs) < inputs_len || (op->attr_len & 3u) != 0 ||
        (size_t)(end - op->inputs) - inputs_len < op->attr_len) {
        return 0;
    }
    for (i = (uint32_t)op->n_in * 2u; i < inputs_len; i++) {
        if (op->inputs[i] != 0) {
            return 0;
        }
    }
    op->attrs = op->inputs + inputs_len;
    op->next = op->attrs + op->attr_len;
    return 1;
}

static void input_value(const graph_t *g, const uint8_t *input, op_t *op)
{
    op->code = 0;
    op->h = g->in_h;
    op->w = g->in_w;
    op->c = g->in_c;
    op->size = (uint64_t)g->in_h * g->in_w * g->in_c;
    op->storage = U8;
    op->lo = 0;
    op->hi = 255;
    op->attrs = input; /* the input's elements, for a step */
}

/* Value `number`: 0 the input, else operation `number`'s record (already checked whole at open). */
/* Value `number`, whole: 0 the input, else operation `number`'s record. Open checked every record of a bundle it
 * accepted, so a step that meets a truncated one fails instead of walking past the blob. */
static int value_of(const graph_t *g, uint16_t number, op_t *op)
{
    const uint8_t *at = g->blob + HEADER, *end = g->blob + g->ports_at;
    uint32_t k;
    if (number == 0) {
        input_value(g, NULL, op);
        return 1;
    }
    for (k = 1; k <= number; k++) {
        if (!read_record(at, end, op)) {
            return 0;
        }
        at = op->next;
    }
    return 1;
}

/* --- opening: each record against its rule (spec/ops.md, 5 and 7) ------------------------------------------------ */

typedef struct {
    uint16_t h, w, c;
    int64_t lo, hi;
    uint64_t cost;
    uint64_t state; /* int32 elements */
} derived_t;

static int conv2d_attrs_fit(const op_t *op, const op_t *in, derived_t *d)
{
    const uint8_t *a = op->attrs;
    const uint32_t kh = a[0], kw = a[1], co = a[2], ci = in->c;
    const uint32_t taps = kh * kw * ci;          /* below 2^32 at the largest kernel and input */
    const uint64_t n_weights = (uint64_t)co * taps; /* co times that need not be */
    const uint8_t *multiplier = a + 4, *bias = multiplier + 4u * co, *shift = bias + 4u * co;
    const uint8_t *weights = shift + padded(co);
    const int64_t largest = in->lo < 0 && -in->lo > in->hi ? -in->lo : in->hi;
    uint32_t c, t;

    if (op->attr_len < 4u || kh % 2u == 0 || kw % 2u == 0 || co == 0 || a[3] != 0 || n_weights > op->attr_len ||
        op->attr_len != 4u + 8u * co + padded(co) + padded((uint32_t)n_weights)) {
        return 0;
    }
    for (t = co; t < padded(co); t++) {
        if (shift[t] != 0) {
            return 0;
        }
    }
    for (t = co * taps; t < padded(co * taps); t++) {
        if (weights[t] != 0) {
            return 0;
        }
    }
    for (c = 0; c < co; c++) {
        const int32_t m = (int32_t)n3_rd32(multiplier + 4u * c), b = (int32_t)n3_rd32(bias + 4u * c);
        const int8_t s = (int8_t)shift[c];
        int64_t acc = b < 0 ? -(int64_t)b : (int64_t)b;
        for (t = 0; t < taps; t++) {
            const int8_t w = (int8_t)weights[c * taps + t];
            acc += (int64_t)(w < 0 ? -w : w) * largest;
        }
        if (m < 0 || s < -31 || s > 30 || acc > INT32_MAX || (s > 0 && acc > ((int64_t)INT32_MAX >> s))) {
            return 0;
        }
    }
    d->h = in->h;
    d->w = in->w;
    d->c = (uint16_t)co;
    d->lo = 0;
    d->hi = 255;
    d->cost = (uint64_t)in->h * in->w * co * taps;
    return 1;
}

static int resample_attrs_fit(const op_t *op, const op_t *in, derived_t *d)
{
    const uint8_t *a = op->attrs;
    uint32_t rh, rw, rc, i, k;
    uint32_t shift;
    uint64_t e, expected, ek, w_end, tail;
    int64_t lo = 0, hi = 0;
    const uint8_t *index, *weight;

    if (op->attr_len < 12u) {
        return 0;
    }
    rh = n3_rd16(a);
    rw = n3_rd16(a + 2);
    rc = n3_rd16(a + 4);
    shift = a[6];
    if (a[7] != 0 || shift > SHIFT_MAX || rh == 0 || rw == 0 || rc == 0) {
        return 0;
    }
    k = n3_rd32(a + 8);
    if (k == 0) {
        return 0;
    }
    e = (uint64_t)rh * rw * rc;
    if (e == 0 || e > (uint64_t)(op->attr_len / 6u) + 1u) {
        return 0;
    }
    ek = e * k;
    if (ek / e != k) {
        return 0;
    }
    expected = 12ull + 4ull * ek + (2ull * ek + 3ull) / 4ull * 4ull;
    if (expected != op->attr_len) {
        return 0;
    }
    index = a + 12;
    weight = index + 4ull * ek;
    w_end = 2ull * ek;
    tail = (w_end + 3ull) / 4ull * 4ull - w_end;
    for (i = 0; i < tail; i++) {
        if (weight[w_end + i] != 0) {
            return 0;
        }
    }
    d->h = (uint16_t)rh;
    d->w = (uint16_t)rw;
    d->c = (uint16_t)rc;
    d->cost = ek;
    {
        uint64_t ei;
        int64_t r = shift ? ((int64_t)1 << (shift - 1)) : 0;
        int64_t biggest = in->lo < 0 && -in->lo > in->hi ? -in->lo : in->hi;
        if (biggest < 0) {
            biggest = -biggest;
        }
        for (ei = 0; ei < e; ei++) {
            int64_t low = 0, high = 0;
            uint32_t kk;
            int64_t acc_bound = 0;
            for (kk = 0; kk < k; kk++) {
                uint64_t at = ei * k + kk;
                uint32_t ix = n3_rd32(index + 4u * at);
                int16_t w = (int16_t)n3_rd16(weight + 2u * at);
                int64_t wl, wh;
                if ((uint64_t)ix >= in->size) {
                    return 0;
                }
                wl = w >= 0 ? (int64_t)w * in->lo : (int64_t)w * in->hi;
                wh = w >= 0 ? (int64_t)w * in->hi : (int64_t)w * in->lo;
                low += wl;
                high += wh;
                acc_bound += (int64_t)(w < 0 ? -w : w) * biggest;
                if (acc_bound > INT32_MAX) { /* it bounds |low| and |high|, and stops them short of int64's end */
                    return 0;
                }
            }
            if (!fits(acc_bound + r)) {
                return 0;
            }
            {
                int64_t clo = (low + r) >> shift;
                int64_t chi = (high + r) >> shift;
                if (ei == 0 || clo < lo) {
                    lo = clo;
                }
                if (ei == 0 || chi > hi) {
                    hi = chi;
                }
            }
        }
    }
    d->lo = lo;
    d->hi = hi;
    return fits(lo) && fits(hi);
}

/* The rule's shape, range, cost and state for `op` on inputs `in`; 0 for what the rules refuse. */
static int derive(const op_t *op, const op_t *in, derived_t *d)
{
    const uint8_t *a = op->attrs;
    uint32_t k;
    uint64_t total = 0;

    d->h = in[0].h;
    d->w = in[0].w;
    d->c = in[0].c;
    d->cost = in[0].size;
    d->state = 0;
    switch (op->code) {
    case SCALE:
        if (op->n_in != 1 || op->attr_len != 4 || a[0] > SHIFT_MAX || a[1] || a[2] || a[3]) {
            return 0;
        }
        d->lo = in[0].lo * ((int64_t)1 << a[0]);
        d->hi = in[0].hi * ((int64_t)1 << a[0]);
        return fits(d->lo) && fits(d->hi);
    case SUB:
    case ABSDIFF:
        if (op->n_in != 2 || op->attr_len != 0 || in[0].h != in[1].h || in[0].w != in[1].w || in[0].c != in[1].c) {
            return 0;
        }
        d->lo = op->code == SUB ? in[0].lo - in[1].hi : 0;
        d->hi = op->code == SUB ? in[0].hi - in[1].lo
                                : (in[0].hi - in[1].lo > in[1].hi - in[0].lo ? in[0].hi - in[1].lo : in[1].hi - in[0].lo);
        return fits(in[0].lo - in[1].hi) && fits(in[0].hi - in[1].lo) && fits(in[1].lo - in[0].hi) &&
               fits(in[1].hi - in[0].lo);
    case POSITIVE:
        if (op->n_in != 1 || op->attr_len != 0) {
            return 0;
        }
        d->lo = in[0].lo > 0 ? in[0].lo : 0;
        d->hi = in[0].hi > 0 ? in[0].hi : 0;
        return 1;
    case CONCAT:
        if (op->n_in < 2 || op->attr_len != 0) {
            return 0;
        }
        d->lo = in[0].lo;
        d->hi = in[0].hi;
        for (k = 0; k < op->n_in; k++) {
            total += in[k].size;
            if (total > SIDE_MAX) {
                return 0;
            }
            d->lo = in[k].lo < d->lo ? in[k].lo : d->lo;
            d->hi = in[k].hi > d->hi ? in[k].hi : d->hi;
        }
        d->h = d->w = 1;
        d->c = (uint16_t)total;
        d->cost = total;
        return total <= SIDE_MAX;
    case LEAKY:
        if (op->n_in != 1 || op->attr_len != 4 || a[0] > SHIFT_MAX || a[1] > 1 || a[2] || a[3]) {
            return 0;
        }
        d->lo = a[1] == 0 || in[0].lo < 0 ? in[0].lo : 0;
        d->hi = a[1] == 0 || in[0].hi > 0 ? in[0].hi : 0;
        d->state = in[0].size;
        return fits(in[0].lo - d->hi) && fits(in[0].hi - d->lo) && fits(d->lo * ((int64_t)1 << a[0]))
               && fits(((int64_t)d->hi + 1) * ((int64_t)1 << a[0]) - 1);
    case CONV2D:
        return op->n_in == 1 && conv2d_attrs_fit(op, &in[0], d);
    case MAXPOOL2:
        if (op->n_in != 1 || op->attr_len != 0 || in[0].h < 2 || in[0].w < 2) {
            return 0;
        }
        d->h = (uint16_t)(in[0].h / 2u);
        d->w = (uint16_t)(in[0].w / 2u);
        d->lo = in[0].lo;
        d->hi = in[0].hi;
        return 1;
    case AVGPOOL2:
        if (op->n_in != 1 || op->attr_len != 0 || in[0].h < 2 || in[0].w < 2) {
            return 0;
        }
        d->h = (uint16_t)(in[0].h / 2u);
        d->w = (uint16_t)(in[0].w / 2u);
        d->lo = in[0].lo;
        d->hi = in[0].hi;
        return fits(4 * in[0].lo + 2) && fits(4 * in[0].hi + 2);
    case DELAY:
        if (op->n_in != 1 || op->attr_len != 0) {
            return 0;
        }
        d->lo = in[0].lo;
        d->hi = in[0].hi;
        d->state = in[0].size;
        return 1;
    case RESAMPLE:
        return op->n_in == 1 && resample_attrs_fit(op, &in[0], d);
    case SUM_SPACE:
        if (op->n_in != 1 || op->attr_len != 0) {
            return 0;
        }
        d->h = d->w = 1;
        d->lo = (int64_t)in[0].h * in[0].w * in[0].lo;
        d->hi = (int64_t)in[0].h * in[0].w * in[0].hi;
        return fits(d->lo) && fits(d->hi);
    default:
        return 0;
    }
}

/* The inputs of `op`, at most 255, looked up by number; their ranges are int32, so at most 2^31 apart. */
static int check_record(const graph_t *g, const op_t *op, uint16_t number, uint32_t state_at, derived_t *d)
{
    op_t in[2];
    uint32_t k;

    for (k = 0; k < op->n_in; k++) {
        if (n3_rd16(op->inputs + 2u * k) >= number) {
            return 0;
        }
    }
    if (op->code == CONCAT) { /* any number of inputs: derive pairwise from a running hull */
        op_t hull, next;
        derived_t part;
        uint64_t total;
        if (op->n_in < 2 || op->attr_len != 0) {
            return 0;
        }
        if (!value_of(g, n3_rd16(op->inputs), &hull)) {
            return 0;
        }
        total = hull.size;
        for (k = 1; k < op->n_in; k++) {
            if (!value_of(g, n3_rd16(op->inputs + 2u * k), &next)) {
                return 0;
            }
            total += next.size;
            if (total > SIDE_MAX) {
                return 0;
            }
            hull.lo = next.lo < hull.lo ? next.lo : hull.lo;
            hull.hi = next.hi > hull.hi ? next.hi : hull.hi;
        }
        part.h = part.w = 1;
        part.c = (uint16_t)total;
        part.lo = hull.lo;
        part.hi = hull.hi;
        part.cost = total;
        part.state = 0;
        if (total > SIDE_MAX) {
            return 0;
        }
        *d = part;
    } else {
        if (op->n_in == 0 || op->n_in > 2) {
            return 0;
        }
        for (k = 0; k < op->n_in; k++) {
            if (!value_of(g, n3_rd16(op->inputs + 2u * k), &in[k])) {
                return 0;
            }
        }
        if (!derive(op, in, d)) {
            return 0;
        }
    }
    return op->h == d->h && op->w == d->w && op->c == d->c && op->lo == d->lo && op->hi == d->hi &&
           op->storage == storage_of(d->lo, d->hi) && (op->offset & 3u) == 0 &&
           op->state_at == (d->state ? state_at : 0u);
}

static int overlap(const op_t *a, const op_t *b)
{
    const uint64_t a_end = a->offset + (uint64_t)a->size * width[a->storage];
    const uint64_t b_end = b->offset + (uint64_t)b->size * width[b->storage];
    return a->offset < b_end && b->offset < a_end;
}

/* No two values live at the same operation share a byte (section 2); `last` per value, the last that reads it. */
/* The last operation that reads value `number`, UINT32_MAX when a port reads it (live to the end of the step). */
static uint32_t last_reader(const graph_t *g, uint32_t number)
{
    const uint8_t *at = g->blob + HEADER, *end = g->blob + g->ports_at;
    uint32_t last = 0, n, k;
    op_t op;

    for (k = 0; k < g->n_ports; k++) {
        if (n3_rd16(end + 2u * k) == number) {
            return UINT32_MAX;
        }
    }
    for (n = 1; n <= g->n_ops && read_record(at, end, &op); n++, at = op.next) {
        for (k = 0; k < op.n_in; k++) {
            if (n3_rd16(op.inputs + 2u * k) == number) {
                last = n;
            }
        }
    }
    return last;
}

/* No two values live at the same operation share a byte (section 2): a later value v is live with u when v <= u's
 * last reader. */
static int no_live_values_share(const graph_t *g)
{
    const uint8_t *end = g->blob + g->ports_at, *at_u = g->blob + HEADER;
    op_t u, v;
    uint32_t nu, nv;

    for (nu = 1; nu <= g->n_ops; nu++) {
        const uint32_t last = last_reader(g, nu);
        const uint8_t *at_v;
        if (!read_record(at_u, end, &u)) {
            return 0;
        }
        at_v = u.next;
        for (nv = nu + 1; nv <= g->n_ops && nv <= last; nv++) {
            if (!read_record(at_v, end, &v)) {
                return 0;
            }
            if (overlap(&u, &v)) {
                return 0;
            }
            at_v = v.next;
        }
        at_u = u.next;
    }
    return 1;
}

static int graph_open(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    graph_t *g = (graph_t *)params;
    const uint8_t *at = blob + HEADER, *end = blob + len;
    uint64_t cost = 0, scratch = 0;
    uint64_t state_at = STARTED;
    uint32_t k, number;
    uint16_t ops_version;
    op_t op;

    if (params_len < sizeof(graph_t)) {
        return N3_ERR_UNSUPPORTED;
    }
    if (len < HEADER) {
        return N3_ERR_BUNDLE;
    }
    ops_version = n3_rd16(blob);
    if (ops_version > N3_OPS_VERSION) {
        return N3_ERR_UNSUPPORTED;
    }
    g->blob = blob;
    g->n_ops = n3_rd16(blob + 2);
    g->in_h = n3_rd16(blob + 4);
    g->in_w = n3_rd16(blob + 6);
    g->in_c = n3_rd16(blob + 8);
    g->n_ports = blob[10];
    if (ops_version == 0 || blob[11] != 0 || g->n_ops == 0 ||
        g->n_ports == 0 || g->n_ports > MAX_PORTS_OF_GRAPH || g->in_h == 0 || g->in_w == 0 || g->in_c == 0) {
        return N3_ERR_BUNDLE;
    }
    if ((uint64_t)g->in_h * g->in_w * g->in_c > UINT32_MAX) {
        return N3_ERR_UNSUPPORTED; /* this runtime counts a value's elements in 32 bits */
    }
    g->ports_at = len; /* while the records are read, any lookup stays within the blob */
    for (number = 1; number <= g->n_ops; number++) {
        derived_t d = {0};
        if (!read_record(at, end, &op) || op.code < SCALE || op.code > RESAMPLE ||
            (ops_version == 1 && op.code >= AVGPOOL2) ||
            !check_record(g, &op, (uint16_t)number, (uint32_t)state_at, &d)) {
            return N3_ERR_BUNDLE;
        }
        state_at += 4ull * d.state;
        if (state_at > UINT32_MAX) {
            return N3_ERR_BUNDLE;
        }
        cost += d.cost;
        if (op.offset + op.size * width[op.storage] > scratch) {
            scratch = op.offset + op.size * width[op.storage];
        }
        at = op.next;
    }
    g->ports_at = (size_t)(at - blob);
    if (len - g->ports_at != padded((uint32_t)g->n_ports * 2u) || cost > UINT32_MAX || scratch > UINT32_MAX) {
        return N3_ERR_BUNDLE;
    }
    for (k = (uint32_t)g->n_ports * 2u; k < padded((uint32_t)g->n_ports * 2u); k++) {
        if (at[k] != 0) {
            return N3_ERR_BUNDLE;
        }
    }
    declared->in_h = g->in_h;
    declared->in_w = g->in_w;
    declared->in_c = g->in_c;
    declared->n_ports = g->n_ports;
    for (k = 0; k < g->n_ports; k++) {
        const uint16_t v = n3_rd16(at + 2u * k);
        if (v == 0 || v > g->n_ops) {
            return N3_ERR_BUNDLE;
        }
        if (!value_of(g, v, &op)) {
            return N3_ERR_BUNDLE;
        }
        if (op.lo < 0 || op.hi < 1 || op.size > PORT_UNITS_TOP) {
            return N3_ERR_BUNDLE;
        }
        declared->ports[k].port_id = (uint8_t)(k + 1u);
        declared->ports[k].units = (uint16_t)op.size;
        declared->ports[k].largest = (uint32_t)op.hi;
    }
    if (!no_live_values_share(g)) {
        return N3_ERR_BUNDLE;
    }
    g->state_bytes = state_at > STARTED ? (uint32_t)state_at : 0u;
    declared->scratch_bytes = (uint32_t)scratch;
    declared->cost = (uint32_t)cost;
    declared->state_bytes = g->state_bytes;
    return N3_OK;
}

static void graph_start(const void *params, uint8_t *state)
{
    const graph_t *g = (const graph_t *)params;
    uint32_t i;
    for (i = 0; i < g->state_bytes; i++) {
        state[i] = 0;
    }
}

/* --- a step (spec/ops.md, 6 and 7) ---------------------------------------------------------------------------------- */

static const uint8_t *base_of(const op_t *v, const uint8_t *input, const uint8_t *scratch)
{
    return v->code == 0 ? input : scratch + v->offset;
}

static void run_conv2d(const op_t *op, const op_t *in, const uint8_t *x, uint8_t *y)
{
    const uint8_t *a = op->attrs;
    const int32_t kh = a[0], kw = a[1], co = a[2], ci = in->c, h = in->h, w = in->w;
    const int32_t ph = (kh - 1) / 2, pw = (kw - 1) / 2;
    const uint8_t *multiplier = a + 4, *bias = multiplier + 4 * co, *shift = bias + 4 * co;
    const int8_t *weights = (const int8_t *)(shift + padded((uint32_t)co));
    int32_t yy, xx, c, i, j, k; /* positions; element indices are uint32, as a value's elements */

    for (yy = 0; yy < h; yy++) {
        for (xx = 0; xx < w; xx++) {
            for (c = 0; c < co; c++) {
                const int8_t *kernel = weights + (size_t)c * (size_t)(kh * kw * ci);
                int32_t acc = (int32_t)n3_rd32(bias + 4 * c), value;
                for (i = 0; i < kh; i++) {
                    const int32_t row = yy + i - ph;
                    if (row < 0 || row >= h) {
                        continue;
                    }
                    for (j = 0; j < kw; j++) {
                        const int32_t col = xx + j - pw;
                        const int8_t *tap = kernel + (size_t)(i * kw + j) * (size_t)ci;
                        uint32_t at;
                        if (col < 0 || col >= w) {
                            continue;
                        }
                        at = ((uint32_t)row * (uint32_t)w + (uint32_t)col) * (uint32_t)ci;
                        if (in->storage == U8) {
                            for (k = 0; k < ci; k++) {
                                acc += (int32_t)x[at + (uint32_t)k] * tap[k];
                            }
                        } else {
                            for (k = 0; k < ci; k++) {
                                acc += load(x, in->storage, at + (uint32_t)k) * tap[k];
                            }
                        }
                    }
                }
                value = n3_mbqm(acc, (int32_t)n3_rd32(multiplier + 4 * c), (int8_t)shift[c]);
                y[((uint32_t)yy * (uint32_t)w + (uint32_t)xx) * (uint32_t)co + (uint32_t)c] =
                    (uint8_t)(value < 0 ? 0 : (value > 255 ? 255 : value));
            }
        }
    }
}

static void run_maxpool2(const op_t *op, const op_t *in, const uint8_t *x, uint8_t *y)
{
    const uint32_t w = in->w, c = in->c;
    uint32_t yy, xx, k;
    for (yy = 0; yy < op->h; yy++) {
        for (xx = 0; xx < op->w; xx++) {
            for (k = 0; k < c; k++) {
                const uint32_t top = (2u * yy * w + 2u * xx) * c + k, bottom = top + w * c;
                int32_t best = load(x, in->storage, top), v;
                v = load(x, in->storage, top + c);
                best = v > best ? v : best;
                v = load(x, in->storage, bottom);
                best = v > best ? v : best;
                v = load(x, in->storage, bottom + c);
                best = v > best ? v : best;
                store(y, op->storage, (yy * op->w + xx) * c + k, best);
            }
        }
    }
}

static void run_avgpool2(const op_t *op, const op_t *in, const uint8_t *x, uint8_t *y)
{
    const uint32_t w = in->w, c = in->c;
    uint32_t yy, xx, k;
    for (yy = 0; yy < op->h; yy++) {
        for (xx = 0; xx < op->w; xx++) {
            for (k = 0; k < c; k++) {
                const uint32_t top = (2u * yy * w + 2u * xx) * c + k, bottom = top + w * c;
                int32_t sum = load(x, in->storage, top);
                sum += load(x, in->storage, top + c);
                sum += load(x, in->storage, bottom);
                sum += load(x, in->storage, bottom + c);
                store(y, op->storage, (yy * op->w + xx) * c + k, (int32_t)(((int64_t)sum + 2) >> 2));
            }
        }
    }
}

static void run_delay(const op_t *op, const op_t *in, const uint8_t *x, uint8_t *y, int started,
                      const uint8_t *before, uint8_t *after)
{
    uint64_t i;
    for (i = 0; i < op->size; i++) {
        const int32_t v = load(x, in->storage, (uint32_t)i);
        const int32_t old = started ? (int32_t)n3_rd32(before + op->state_at + 4u * (uint32_t)i) : v;
        store(y, op->storage, (uint32_t)i, old);
        store(after + op->state_at, I32, (uint32_t)i, v);
    }
}

static void run_resample(const op_t *op, const op_t *in, const uint8_t *x, uint8_t *y)
{
    const uint8_t *a = op->attrs;
    const uint8_t shift = a[6];
    const uint32_t k = n3_rd32(a + 8);
    const uint64_t e = op->size;
    const uint8_t *index = a + 12;
    const uint8_t *weight = index + 4ull * e * k;
    const int64_t r = shift ? ((int64_t)1 << (shift - 1)) : 0;
    uint64_t ei;
    for (ei = 0; ei < e; ei++) {
        int64_t acc = 0;
        uint32_t kk;
        for (kk = 0; kk < k; kk++) {
            const uint64_t at = ei * k + kk;
            acc += (int64_t)(int16_t)n3_rd16(weight + 2u * at) * load(x, in->storage, n3_rd32(index + 4u * at));
        }
        store(y, op->storage, (uint32_t)ei, (int32_t)((acc + r) >> shift));
    }
}

static void run_sum_space(const op_t *op, const op_t *in, const uint8_t *x, uint8_t *y)
{
    const uint32_t c = in->c, places = (uint32_t)in->h * in->w;
    uint32_t k, p;
    for (k = 0; k < c; k++) {
        int32_t sum = 0;
        for (p = 0; p < places; p++) {
            sum += load(x, in->storage, p * c + k);
        }
        store(y, op->storage, k, sum);
    }
}

static void run_leaky(const op_t *op, const op_t *in, const uint8_t *x, uint8_t *y, int started,
                      const uint8_t *before, uint8_t *after)
{
    const uint8_t shift = op->attrs[0], from_zero = op->attrs[1];
    uint64_t i;
    for (i = 0; i < op->size; i++) {
        const int32_t v = load(x, in->storage, (uint32_t)i);
        int32_t c = started ? (int32_t)n3_rd32(before + op->state_at + 4u * (uint32_t)i)
                            : (from_zero ? 0 : (int32_t)((int64_t)v * ((int64_t)1 << shift)));
        c += v - (c >> shift);                          /* ops.md 7.6: the bound is checked at open */
        store(y, op->storage, (uint32_t)i, c >> shift);
        store(after + op->state_at, I32, (uint32_t)i, c);
    }
}

static int run_concat(const graph_t *g, const op_t *op, const uint8_t *input, uint8_t *scratch)
{
    uint8_t *y = scratch + op->offset;
    uint32_t k;
    uint64_t i;
    uint32_t at = 0;
    op_t in;
    for (k = 0; k < op->n_in; k++) {
        const uint8_t *x;
        if (!value_of(g, n3_rd16(op->inputs + 2u * k), &in)) {
            return N3_ERR_FRONT;
        }
        x = base_of(&in, input, scratch);
        for (i = 0; i < in.size; i++) {
            store(y, op->storage, at++, load(x, in.storage, (uint32_t)i));
        }
    }
    return N3_OK;
}

static int run_op(const graph_t *g, const op_t *op, const uint8_t *input, uint8_t *scratch, int started,
                  const uint8_t *before, uint8_t *after)
{
    uint8_t *y = scratch + op->offset;
    op_t a;
    const uint8_t *x;
    uint64_t i;

    if (op->code == CONCAT) {
        return run_concat(g, op, input, scratch);
    }
    if (!value_of(g, n3_rd16(op->inputs), &a)) {
        return N3_ERR_FRONT;
    }
    x = base_of(&a, input, scratch);
    switch (op->code) {
    case SCALE:
        for (i = 0; i < op->size; i++) {
            store(y, op->storage, (uint32_t)i,
                  (int32_t)((int64_t)load(x, a.storage, (uint32_t)i) * ((int64_t)1 << op->attrs[0])));
        }
        break;
    case SUB:
    case ABSDIFF: {
        /* Open refuses these with anything but two inputs, so the second input is always there. */
        op_t b;
        const uint8_t *z;
        if (!value_of(g, n3_rd16(op->inputs + 2u), &b)) {
            return N3_ERR_FRONT;
        }
        z = base_of(&b, input, scratch);
        for (i = 0; i < op->size; i++) {
            const int32_t d = load(x, a.storage, (uint32_t)i) - load(z, b.storage, (uint32_t)i);
            store(y, op->storage, (uint32_t)i, op->code == SUB || d >= 0 ? d : -d);
        }
        break;
    }
    case POSITIVE:
        for (i = 0; i < op->size; i++) {
            const int32_t v = load(x, a.storage, (uint32_t)i);
            store(y, op->storage, (uint32_t)i, v > 0 ? v : 0);
        }
        break;
    case LEAKY:
        run_leaky(op, &a, x, y, started, before, after);
        break;
    case CONV2D:
        run_conv2d(op, &a, x, y);
        break;
    case MAXPOOL2:
        run_maxpool2(op, &a, x, y);
        break;
    case AVGPOOL2:
        run_avgpool2(op, &a, x, y);
        break;
    case DELAY:
        run_delay(op, &a, x, y, started, before, after);
        break;
    case RESAMPLE:
        run_resample(op, &a, x, y);
        break;
    case SUM_SPACE:
        run_sum_space(op, &a, x, y);
        break;
    default:
        return N3_ERR_FRONT;
    }
    return N3_OK;
}

static int graph_step(const void *params, const uint8_t *input, uint8_t *scratch, const uint8_t *before, uint8_t *after,
                      int32_t *units)
{
    const graph_t *g = (const graph_t *)params;
    const uint8_t *at = g->blob + HEADER, *end = g->blob + g->ports_at;
    const int started = g->state_bytes && n3_rd32(before) != 0;
    uint32_t k, out = 0;
    uint64_t i;
    op_t op;

    while (at < end) {
        if (!read_record(at, end, &op) || run_op(g, &op, input, scratch, started, before, after) != N3_OK) {
            return N3_ERR_FRONT;
        }
        at = op.next;
    }
    for (k = 0; k < g->n_ports; k++) {
        if (!value_of(g, n3_rd16(end + 2u * k), &op)) {
            return N3_ERR_FRONT;
        }
        for (i = 0; i < op.size; i++) {
            units[out++] = load(scratch + op.offset, op.storage, (uint32_t)i);
        }
    }
    if (g->state_bytes) {
        store(after, I32, 0, 1);
    }
    return N3_OK;
}

const n3_front_plugin_t n3_graph_plugin = {N3_FRONT_PLUGIN_SIZES, .name = "graph", .version = 2, .open = graph_open,
                                           .start = graph_start, .step = graph_step};
