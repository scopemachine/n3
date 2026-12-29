/* Shared by the n3 sources: little-endian field readers, a bounds-checked cursor over a payload, rounding division,
 * the integer square root and the index into a matrix kept by its upper triangle. */
#ifndef N3_INTERNAL_H
#define N3_INTERNAL_H

#include "n3.h"
#include "n3_core.h"

/* The runtime relies on arithmetic right shifts of negative values (arithmetic.md, conventions). */
typedef char n3_requires_arithmetic_shift[((-1) >> 1) == -1 ? 1 : -1];

/* Divided and rounded half away from zero (arithmetic.md's rdiv); d > 0. */
static inline int64_t n3_rdiv(int64_t n, int64_t d)
{
    return n >= 0 ? (n + d / 2) / d : -((-n + d / 2) / d);
}

/* arithmetic.md, 16j: an echo that keeps `share` a tick (in 1/2^32, below one): the share it keeps over n skipped ticks. */
static inline uint64_t n3_share_over(uint32_t share, uint32_t n)
{
    uint64_t left = (uint64_t)1 << 32, power = share;
    for (; n > 0; n >>= 1) {
        if (n & 1u) {
            left = (left * power) >> 32;
        }
        power = (power * power) >> 32;
    }
    return left;
}

/* And how far from its start it still is, after having been `far` from it: (far x share) >> 32, the product whole. */
static inline uint64_t n3_faded(uint64_t far, uint64_t share)
{
    return (far >> 32) * share + (((far & UINT32_MAX) * share) >> 32);
}

/* The same of a number that starts from 0, on either side of it. */
static inline int64_t n3_faded_signed(int64_t value, uint64_t share)
{
    const int64_t left = (int64_t)n3_faded((uint64_t)(value < 0 ? -value : value), share);
    return value < 0 ? -left : left;
}

/* When a sense is looked at (arithmetic.md, 16j): one tick in `every`, from 1; `since`, the ticks after its last look. */
typedef struct {
    uint16_t every, since;
    uint8_t begun; /* it has been looked at */
} n3_look_t;
int n3_look_due(const n3_look_t *look, uint32_t skipped); /* 1 when a tick with `skipped` just before it looks */
/* The device's tick: 1 when it looks, with the now of what hangs on that sense in `own`. */
int n3_look(n3_look_t *look, const n3_now_t *device, n3_now_t *own);

/* The integer square root (arithmetic.md, 13): the largest whole number whose square is at most `value`. */
static inline uint64_t n3_isqrt(uint64_t value)
{
    uint64_t root = 0, bit = (uint64_t)1 << 62;
    while (bit > value) {
        bit >>= 2;
    }
    while (bit != 0) {
        if (value >= root + bit) {
            value -= root + bit;
            root = (root >> 1) + bit;
        } else {
            root >>= 1;
        }
        bit >>= 2;
    }
    return root;
}

/* What a front runs, a graph of n³'s operations (n3_graph.c) or a core (n3_core.c). `open` reads a 4-byte aligned blob,
 * which outlives the front, into `params` (N3_FRONT_PARAMS_BYTES, aligned to 8) and gives what it declares: N3_ERR_BUNDLE
 * for a malformed one, N3_ERR_UNSUPPORTED for one beyond this runtime. `start` writes a fresh state of the declared bytes.
 * `step` turns the input's bytes into the units of every port, in order, from the state `before`, after `skipped` ticks that
 * did not run (16j), into the state `after` (NULL when it keeps none; no alignment); it writes only `scratch`, `after` and
 * `units`. */
int n3_graph_open(void *params, const uint8_t *blob, size_t len, n3_front_declared_t *declared);
void n3_graph_start(const void *params, uint8_t *state);
int n3_graph_step(const void *params, const uint8_t *input, uint32_t skipped, uint8_t *scratch, const uint8_t *before,
                  uint8_t *after, int32_t *units);
int n3_core_open(const n3_core_t *core, void *params, const uint8_t *blob, size_t len, n3_front_declared_t *declared);
void n3_core_start(const n3_core_t *core, const void *params, uint8_t *state);
int n3_core_step(const n3_core_t *core, const void *params, const uint8_t *input, uint32_t skipped, uint8_t *scratch,
                 const uint8_t *before, uint8_t *after, int32_t *units);

/* A project's critic, from a 4-byte aligned blob that outlives it (n3_core.c): checked, giving the bytes it keeps, which its
 * caller holds, aligned to 8; those bytes as before the first tick; and a tick's side, +1, -1 or 0. */
int n3_critic_open(const n3_critic_t *critic, const uint8_t *blob, size_t len, uint8_t n_reads, uint8_t n_acts, size_t *bytes);
void n3_critic_start(const n3_critic_t *critic, const uint8_t *blob, size_t len, uint8_t *memory);
int n3_critic_judge(const n3_critic_t *critic, const uint8_t *blob, size_t len, uint8_t *memory, const n3_told_t *told);

/* Memory the caller gave must be aligned for the 8-byte words n3 keeps in it. */
static inline int n3_aligned8(const void *memory) { return ((uintptr_t)memory & 7u) == 0; }

/* Entry (i, l), i <= l, of a d x d symmetric matrix kept by its upper triangle. */
static inline size_t n3_pair(uint16_t i, uint16_t l, uint16_t d)
{
    return (size_t)i * d - (size_t)i * (i - 1u) / 2u + (size_t)(l - i);
}

static inline uint16_t n3_rd16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }

static inline uint32_t n3_rd32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

typedef struct {
    const uint8_t *data;
    size_t len, at;
} n3_cursor_t;

/* The next n bytes, or NULL if the payload ends first; then skips to the next multiple of `align`. */
static inline const uint8_t *n3_take(n3_cursor_t *c, size_t n, size_t align)
{
    const uint8_t *p = c->data + c->at;
    if (n > c->len - c->at) {
        return NULL;
    }
    c->at += n;
    c->at = (c->at + align - 1) / align * align;
    if (c->at > c->len) {
        c->at = c->len;
    }
    return p;
}

/* The FRONT header (bundle.md, 2): the fields n3 reads before the ports, which follow in entries of their own. */
#define N3_FRONT_HEADER_BYTES 84u
#define N3_FRONT_DIGEST_AT 28u
#define N3_FRONT_N_PORTS_AT 66u
#define N3_FRONT_PORT_BYTES 8u

/* protocol.md, 2: an id a port may have; 0 is reserved and 255 marks an extension. */
static inline int n3_is_port(uint8_t id) { return id != 0 && id <= N3_PORT_LAST; }

static inline int n3_open_section(n3_cursor_t *c, const uint8_t *bundle, size_t len, uint16_t tag)
{
    c->at = 0;
    return n3_bundle_section(bundle, len, tag, &c->data, &c->len);
}

/* arithmetic.md, sections 7 and 10: a sum of `terms` products of at most `largest_term`, started at `bias`, stays in
 * int32. Bundles that break it are refused. */
int n3_bias_fits(int32_t bias, uint32_t terms, uint64_t largest_term);

void n3_sha256(const uint8_t *data, size_t len, uint8_t digest[N3_DIGEST_BYTES]);

/* A reader and a state it can use: N3_OK, N3_ERR_ARGUMENT for NULL, N3_ERR_STATE for a state never started. */
int n3_reader_usable(const n3_reader_t *reader, const n3_reader_state_t *state);
/* What a correction is about (arithmetic.md, 16e): an input, and the decision there, N3_NO_DECISION when it is about
 * nothing. `late` 0: the last decision; else what stood out most among that many of the last ticks, at most the reader's
 * moments; and how many ticks before the last that was. */
typedef struct {
    const int16_t *input;
    uint8_t decision, ago;
} n3_moment_t;
n3_moment_t n3_reader_moment(const n3_reader_t *reader, const n3_reader_state_t *state, uint8_t late);
/* What the reader would decide at an input now; and at a moment, were its decision there wrong: the best of the others. */
uint8_t n3_reader_decides(const n3_reader_t *reader, const n3_reader_state_t *state, const int16_t *input);
uint8_t n3_reader_instead(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_moment_t *moment);
/* What its readout gives at an input, a value a class: with a reward, what was said alone (16n). */
void n3_reader_said(const n3_reader_t *reader, const n3_reader_state_t *state, const int16_t *input, int64_t *logits);
/* arithmetic.md, 16h: a view's codes from memory, taken into the round as n3_receiver_hear takes its message. */
int n3_receiver_read(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features, const n3_view_codes_t *own);
/* n3_reader_state_bytes and n3_reader_start for a reader handed the messages of only the senders in `heard`, a bit per
 * sender id: the others are views it reads from memory (16h), and no message of theirs is kept. NULL: all of them. */
size_t n3_reader_bytes_hearing(const n3_reader_t *reader, const uint8_t *heard);
int n3_reader_start_hearing(const n3_reader_t *reader, n3_reader_state_t *state, void *memory, size_t bytes,
                            const uint8_t *heard);
/* The groups with a sender in the reader's last decision (16b's step 3): how many of each, n_groups counts. */
const uint8_t *n3_reader_present(const n3_reader_t *reader, const n3_reader_state_t *state);
/* A rebased reader's means taken back (16i): its accumulators from m and d, what lay below 1/256 starting from 0. */
void n3_reader_take_means(const n3_reader_t *reader, n3_reader_state_t *state);
/* The refit from examples, shared with the reader that acts (arithmetic.md, 16f and 16l). */
void n3_heard_rows(const n3_reader_t *reader, const n3_reader_state_t *state, n3_refit_work_t *work);
int n3_ldl(uint16_t d, n3_refit_work_t *work, int64_t ridge, int64_t l_limit);

/* Whether a work area serves a refit at d (started, and at least that large). */
int n3_work_serves(const n3_refit_work_t *work, uint16_t d);
/* The statistics of a reader of examples, emptied in the memory they already have. */
void n3_examples_clear(const n3_reader_t *reader, n3_examples_t *examples);

/* arithmetic.md, 16i: a snapshot's statistics, field by field: their length for a reader, written from a device's
 * statistics (returning past them), N3_OK when `in` is of the reader's shape and within its bounds (16f, 16l), else
 * N3_ERR_BUNDLE, and taken into them. */
size_t n3_examples_snapshot_bytes(const n3_reader_t *reader);
uint8_t *n3_examples_put(const n3_examples_t *examples, uint8_t *out);
int n3_examples_valid(const n3_reader_t *reader, const uint8_t *in);
void n3_examples_take(const n3_reader_t *reader, n3_examples_t *examples, const uint8_t *in);
size_t n3_rows_snapshot_bytes(const n3_reader_t *reader);
uint8_t *n3_rows_put(const n3_rows_t *rows, uint8_t *out);
int n3_rows_valid(const n3_reader_t *reader, const uint8_t *in);
void n3_rows_take(const n3_reader_t *reader, n3_rows_t *rows, const uint8_t *in);
/* The first of a reader that acts's groups that hears what group g hears (16l): a look at one input names it. */
uint8_t n3_acting_first_group(const n3_acting_t *acting, uint8_t g);
/* Rows emptied in the memory they already have. */
void n3_rows_clear(const n3_reader_t *reader, n3_rows_t *rows);

/* What n3_health_start checks of its arguments, without any memory: its errors, in its order. */
int n3_health_check(uint8_t n_views, const uint8_t *senders, const uint8_t *inputs, const uint8_t *units,
                    uint32_t day_ticks, uint32_t commissioning_nights, uint8_t mute);
/* The largest units and others' units among health's views, as a device's layout needs them. */
int n3_health_sizes(uint8_t n_views, const uint8_t *inputs, const uint8_t *units, uint16_t *max_units,
                    uint16_t *max_others);
size_t n3_health_work_bytes_at(uint16_t max_units, uint16_t max_others, uint8_t n_views);

/* arithmetic.md, 16k: health's record of its nights, N3_DEVICE_DAYS_VIEW(commissioning) bytes a view in id order;
 * whether `in` is one 16g can give after `nights`; and taking it back, the day's sums emptied. */
void n3_health_record(const n3_health_t *health, uint8_t *out);
int n3_health_record_valid(const n3_health_t *health, const uint8_t *in, uint32_t nights);
void n3_health_take_record(n3_health_t *health, const uint8_t *in, uint32_t nights);

/* arithmetic.md, 16k: a restart's place in the day and nights run. */
void n3_rhythm_resume(n3_rhythm_t *rhythm, uint32_t day, uint32_t nights);

#endif /* N3_INTERNAL_H */
