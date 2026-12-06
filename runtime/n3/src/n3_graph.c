/* The front plug-in `graph`, version 1 (spec/ops.md): a front as a list of n³'s operations (OpsV1). The blob states
 * what the rules derive (each value's shape, range, storage, offsets); open checks every field against its own
 * derivation, so a step runs from the blob alone. Values and the state are read and written byte by byte. */
#include "n3_internal.h"

#define HEADER 12u
#define RECORD 24u
#define MAX_PORTS_OF_GRAPH 4u
#define SIDE_MAX 255u
#define SHIFT_MAX 30u
#define STARTED 4u
#define PORT_UNITS_TOP 65535u

enum { SCALE = 1, SUB, ABSDIFF, POSITIVE, CONCAT, LEAKY, CONV2D, MAXPOOL2, SUM_SPACE };
enum { U8, I8, U16, I16, I32, STORAGES };

typedef struct {
    const uint8_t *blob;
    uint16_t n_ops;
    uint8_t n_ports, in_h, in_w, in_c;
    uint32_t ports_at, state_bytes;
} graph_t;

typedef char graph_fits_a_front[sizeof(graph_t) <= N3_FRONT_PARAMS_BYTES ? 1 : -1];

/* One operation's record (section 4), or the input as value 0. */
typedef struct {
    uint8_t code, n_in, h, w, c, storage;
    uint16_t attr_len;
    uint32_t offset, state_at, size;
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
    op->attr_len = n3_rd16(at + 2);
    op->h = at[4];
    op->w = at[5];
    op->c = at[6];
    op->storage = at[7];
    op->offset = n3_rd32(at + 8);
    op->state_at = n3_rd32(at + 12);
    op->lo = (int32_t)n3_rd32(at + 16);
    op->hi = (int32_t)n3_rd32(at + 20);
    op->size = (uint32_t)op->h * op->w * op->c;
    op->inputs = at + RECORD;
    inputs_len = padded(op->n_in);
    if ((size_t)(end - op->inputs) < inputs_len || (op->attr_len & 3u) != 0 ||
        (size_t)(end - op->inputs) - inputs_len < op->attr_len) {
        return 0;
    }
    for (i = op->n_in; i < inputs_len; i++) {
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
    op->size = (uint32_t)g->in_h * g->in_w * g->in_c;
    op->storage = U8;
    op->lo = 0;
    op->hi = 255;
    op->attrs = input; /* the input's elements, for a step */
}

/* Value `number`: 0 the input, else operation `number`'s record (already checked whole at open). */
/* Value `number`, whole: 0 the input, else operation `number`'s record. Open checked every record of a bundle it
 * accepted, so a step that meets a truncated one fails instead of walking past the blob. */
static int value_of(const graph_t *g, uint8_t number, op_t *op)
{
    const uint8_t *at = g->blob + HEADER, *end = g->blob + g->ports_at;
    uint8_t k;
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
    uint8_t h, w, c;
    int64_t lo, hi;
    uint64_t cost;
    uint32_t state; /* int32 elements */
} derived_t;

static int conv2d_attrs_fit(const op_t *op, const op_t *in, derived_t *d)
{
    const uint8_t *a = op->attrs;
    const uint32_t kh = a[0], kw = a[1], co = a[2], ci = in->c;
    const uint32_t taps = kh * kw * ci;
    const uint8_t *multiplier = a + 4, *bias = multiplier + 4u * co, *shift = bias + 4u * co;
    const uint8_t *weights = shift + padded(co);
    const int64_t largest = in->lo < 0 && -in->lo > in->hi ? -in->lo : in->hi;
    uint32_t c, t;

    if (op->attr_len < 4u || kh % 2u == 0 || kw % 2u == 0 || co == 0 || a[3] != 0 ||
        op->attr_len != 4u + 8u * co + padded(co) + padded(co * taps)) {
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
    d->c = (uint8_t)co;
    d->lo = 0;
    d->hi = 255;
    d->cost = (uint64_t)in->h * in->w * co * taps;
    return 1;
}

/* The rule's shape, range, cost and state for `op` on inputs `in`; 0 for what the rules refuse. */
static int derive(const op_t *op, const op_t *in, derived_t *d)
{
    const uint8_t *a = op->attrs;
    uint32_t k, total = 0;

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
            d->lo = in[k].lo < d->lo ? in[k].lo : d->lo;
            d->hi = in[k].hi > d->hi ? in[k].hi : d->hi;
        }
        d->h = d->w = 1;
        d->c = (uint8_t)total;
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
        d->h = (uint8_t)(in[0].h / 2u);
        d->w = (uint8_t)(in[0].w / 2u);
        d->lo = in[0].lo;
        d->hi = in[0].hi;
        return 1;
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
static int check_record(const graph_t *g, const op_t *op, uint8_t number, uint32_t state_at, derived_t *d)
{
    op_t in[2];
    uint32_t k;

    for (k = 0; k < op->n_in; k++) {
        if (op->inputs[k] >= number) {
            return 0;
        }
    }
    if (op->code == CONCAT) { /* any number of inputs: derive pairwise from a running hull */
        op_t hull, next;
        derived_t part;
        uint32_t total;
        if (op->n_in < 2 || op->attr_len != 0) {
            return 0;
        }
        if (!value_of(g, op->inputs[0], &hull)) {
            return 0;
        }
        total = hull.size;
        for (k = 1; k < op->n_in; k++) {
            if (!value_of(g, op->inputs[k], &next)) {
                return 0;
            }
            total += next.size;
            hull.lo = next.lo < hull.lo ? next.lo : hull.lo;
            hull.hi = next.hi > hull.hi ? next.hi : hull.hi;
        }
        part.h = part.w = 1;
        part.c = (uint8_t)total;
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
            if (!value_of(g, op->inputs[k], &in[k])) {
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
static int no_live_values_share(const graph_t *g, const uint8_t *last)
{
    const uint8_t *end = g->blob + g->ports_at, *at_v = g->blob + HEADER;
    op_t v, u;
    uint16_t nv, nu;

    for (nv = 1; nv <= g->n_ops; nv++) {
        const uint8_t *at_u = g->blob + HEADER;
        if (!read_record(at_v, end, &v)) {
            return 0;
        }
        for (nu = 1; nu < nv; nu++) {
            if (!read_record(at_u, end, &u)) {
                return 0;
            }
            if (last[nu] >= nv && overlap(&u, &v)) {
                return 0;
            }
            at_u = u.next;
        }
        at_v = v.next;
    }
    return 1;
}

static int graph_open(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    graph_t *g = (graph_t *)params;
    uint8_t last[256] = {0};
    const uint8_t *at = blob + HEADER, *end = blob + len;
    uint64_t cost = 0, scratch = 0;
    uint32_t state_at = STARTED, k;
    uint16_t number;
    op_t op;

    if (params_len < sizeof(graph_t)) {
        return N3_ERR_UNSUPPORTED;
    }
    if (len < HEADER) {
        return N3_ERR_BUNDLE;
    }
    if (n3_rd16(blob) > N3_OPS_VERSION) {
        return N3_ERR_UNSUPPORTED;
    }
    g->blob = blob;
    g->in_h = blob[2];
    g->in_w = blob[3];
    g->in_c = blob[4];
    g->n_ops = n3_rd16(blob + 6);
    g->n_ports = blob[8];
    if (n3_rd16(blob) == 0 || blob[5] || blob[9] || blob[10] || blob[11] || g->n_ops == 0 || g->n_ops > 255 ||
        g->n_ports == 0 || g->n_ports > MAX_PORTS_OF_GRAPH || g->in_h == 0 || g->in_w == 0 || g->in_c == 0) {
        return N3_ERR_BUNDLE;
    }
    g->ports_at = (uint32_t)len; /* while the records are read, any lookup stays within the blob */
    for (number = 1; number <= g->n_ops; number++) {
        derived_t d;
        if (!read_record(at, end, &op) || !check_record(g, &op, (uint8_t)number, state_at, &d)) {
            return N3_ERR_BUNDLE;
        }
        for (k = 0; k < op.n_in; k++) {
            last[op.inputs[k]] = (uint8_t)number;
        }
        state_at += 4u * d.state;
        cost += d.cost;
        if (op.offset + (uint64_t)op.size * width[op.storage] > scratch) {
            scratch = op.offset + (uint64_t)op.size * width[op.storage];
        }
        at = op.next;
    }
    g->ports_at = (uint32_t)(at - blob);
    if (len - g->ports_at != padded(g->n_ports) || cost > UINT32_MAX || scratch > UINT32_MAX) {
        return N3_ERR_BUNDLE;
    }
    for (k = g->n_ports; k < padded(g->n_ports); k++) {
        if (at[k] != 0) {
            return N3_ERR_BUNDLE;
        }
    }
    declared->in_h = g->in_h;
    declared->in_w = g->in_w;
    declared->in_c = g->in_c;
    declared->n_ports = g->n_ports;
    for (k = 0; k < g->n_ports; k++) {
        const uint8_t v = at[k];
        if (v == 0 || v > g->n_ops) {
            return N3_ERR_BUNDLE;
        }
        if (!value_of(g, v, &op)) {
            return N3_ERR_BUNDLE;
        }
        if (op.lo < 0 || op.hi < 1 || op.size > PORT_UNITS_TOP) {
            return N3_ERR_BUNDLE;
        }
        last[v] = 255; /* read at the end */
        declared->ports[k].port_id = (uint8_t)(k + 1u);
        declared->ports[k].units = (uint16_t)op.size;
        declared->ports[k].largest = (uint32_t)op.hi;
    }
    if (!no_live_values_share(g, last)) {
        return N3_ERR_BUNDLE;
    }
    g->state_bytes = state_at > STARTED ? state_at : 0u;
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
    int32_t yy, xx, c, i, j, k;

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
                        const int8_t *tap = kernel + (i * kw + j) * ci;
                        const uint32_t at = (uint32_t)((row * w + col) * ci);
                        if (col < 0 || col >= w) {
                            continue;
                        }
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
                y[(yy * w + xx) * co + c] = (uint8_t)(value < 0 ? 0 : (value > 255 ? 255 : value));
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
    uint32_t i;
    for (i = 0; i < op->size; i++) {
        const int32_t v = load(x, in->storage, i);
        int32_t c = started ? (int32_t)n3_rd32(before + op->state_at + 4u * i)
                            : (from_zero ? 0 : (int32_t)((int64_t)v * ((int64_t)1 << shift)));
        c += v - (c >> shift);                          /* ops.md 7.6: the bound is checked at open */
        store(y, op->storage, i, c >> shift);
        store(after + op->state_at, I32, i, c);
    }
}

static int run_concat(const graph_t *g, const op_t *op, const uint8_t *input, uint8_t *scratch)
{
    uint8_t *y = scratch + op->offset;
    uint32_t k, i, at = 0;
    op_t in;
    for (k = 0; k < op->n_in; k++) {
        const uint8_t *x;
        if (!value_of(g, op->inputs[k], &in)) {
            return N3_ERR_FRONT;
        }
        x = base_of(&in, input, scratch);
        for (i = 0; i < in.size; i++) {
            store(y, op->storage, at++, load(x, in.storage, i));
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
    uint32_t i;

    if (op->code == CONCAT) {
        return run_concat(g, op, input, scratch);
    }
    if (!value_of(g, op->inputs[0], &a)) {
        return N3_ERR_FRONT;
    }
    x = base_of(&a, input, scratch);
    switch (op->code) {
    case SCALE:
        for (i = 0; i < op->size; i++) {
            store(y, op->storage, i, (int32_t)((int64_t)load(x, a.storage, i) * ((int64_t)1 << op->attrs[0])));
        }
        break;
    case SUB:
    case ABSDIFF: {
        /* Open refuses these with anything but two inputs, so the second input is always there. */
        op_t b;
        const uint8_t *z;
        if (!value_of(g, op->inputs[1], &b)) {
            return N3_ERR_FRONT;
        }
        z = base_of(&b, input, scratch);
        for (i = 0; i < op->size; i++) {
            const int32_t d = load(x, a.storage, i) - load(z, b.storage, i);
            store(y, op->storage, i, op->code == SUB || d >= 0 ? d : -d);
        }
        break;
    }
    case POSITIVE:
        for (i = 0; i < op->size; i++) {
            const int32_t v = load(x, a.storage, i);
            store(y, op->storage, i, v > 0 ? v : 0);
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
    default:
        run_sum_space(op, &a, x, y);
        break;
    }
    return N3_OK;
}

static int graph_step(const void *params, const uint8_t *input, uint8_t *scratch, const uint8_t *before, uint8_t *after,
                      int32_t *units)
{
    const graph_t *g = (const graph_t *)params;
    const uint8_t *at = g->blob + HEADER, *end = g->blob + g->ports_at;
    const int started = g->state_bytes && n3_rd32(before) != 0;
    uint32_t k, i, out = 0;
    op_t op;

    while (at < end) {
        if (!read_record(at, end, &op) || run_op(g, &op, input, scratch, started, before, after) != N3_OK) {
            return N3_ERR_FRONT;
        }
        at = op.next;
    }
    for (k = 0; k < g->n_ports; k++) {
        if (!value_of(g, end[k], &op)) {
            return N3_ERR_FRONT;
        }
        for (i = 0; i < op.size; i++) {
            units[out++] = load(scratch + op.offset, op.storage, i);
        }
    }
    if (g->state_bytes) {
        store(after, I32, 0, 1);
    }
    return N3_OK;
}

const n3_front_plugin_t n3_graph_plugin = {N3_FRONT_PLUGIN_SIZES, .name = "graph", .version = 1, .open = graph_open,
                                           .start = graph_start, .step = graph_step};
