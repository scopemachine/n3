/* What each class of an output that decides is worth, learnt from a reward (arithmetic.md, 16n): private to the runtime. It
 * hangs on the state of the reader that decides the output (n3_reader_state_t's `outcome`), which holds beside it, in its own
 * readout, what people said. */
#ifndef N3_OUTCOME_H
#define N3_OUTCOME_H

#include "n3_internal.h"

#define N3_OUTCOME_OPEN 8 /* O: the moments it holds open at most */
#define N3_OUTCOME_W_MAX (1L << 24)
#define N3_OUTCOME_B_MAX (1LL << 40)
#define N3_OUTCOME_ONE 65536 /* a unit of reward, on the scale of a logit */

/* A choice that waits for what follows it. */
typedef struct {
    int16_t *input;
    uint32_t size, ticks; /* S, how far it stood out; the ticks since */
    int32_t felt;
    uint8_t chosen, carried_out, passing;
} n3_open_moment_t;

struct n3_outcome {
    int32_t *weights; /* U, features x classes; A beside it */
    int64_t *bias;
    int32_t *usual; /* q, in 1/256 of an input's unit */
    uint32_t window;
    uint8_t started;     /* the usual has */
    uint8_t first, held; /* the oldest open moment, in the ring; how many are open */
    n3_open_moment_t open[N3_OUTCOME_OPEN];
};

/* Whether a reader can have one: of steps, plain, two classes or more, at most N3_OUTCOME_FEATURES features. */
int n3_outcome_fits(const n3_reader_t *reader);
/* The memory it needs beside its struct, and it started there, hung on `state`, the readout taken back to its start. */
size_t n3_outcome_bytes(const n3_reader_t *reader);
void n3_outcome_start(const n3_reader_t *reader, n3_reader_state_t *state, n3_outcome_t *outcome, void *memory, uint32_t window);
/* Back to the bundle's readout, no moment open; the usual stays. */
void n3_outcome_forget(const n3_reader_t *reader, n3_outcome_t *outcome);
/* What each class is worth at an input, added to `logits`. */
void n3_outcome_add(const n3_reader_t *reader, const n3_outcome_t *outcome, const int16_t *input, int64_t *logits);

/* A tick's steps, in this order: (1) and (2), what the firmware says was done with the last decision (N3_NO_DECISION: nothing,
 * as it was busy; NULL when it says nothing: what was decided) and what was felt since, `skipped` ticks before this one; then
 * what another class would have brought, 1 when that taught it; then (3), each moment whose window ended, the oldest first,
 * until NULL, and its judgement, which is told in `seen`. */
void n3_outcome_lived(const n3_reader_t *reader, const n3_reader_state_t *state, const uint8_t *done, int32_t felt, uint32_t skipped);
int n3_outcome_would(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t instead, int32_t amount);
const n3_open_moment_t *n3_outcome_due(n3_outcome_t *outcome);
void n3_outcome_judge(const n3_reader_t *reader, n3_reader_state_t *state, const n3_open_moment_t *moment, n3_seen_reward_t *seen);
/* A person's word about a moment, which weighs `units` of reward: 1 when it changed what was said, 0 when the output does so already. */
int n3_outcome_told(const n3_reader_t *reader, n3_reader_state_t *state, const n3_moment_t *moment, uint8_t right,
                    uint16_t units);

/* arithmetic.md, 16i: its part of a snapshot, as n3_examples_put and its siblings. */
size_t n3_outcome_snapshot_bytes(const n3_reader_t *reader);
uint8_t *n3_outcome_put(const n3_reader_t *reader, const n3_outcome_t *outcome, uint8_t *out);
int n3_outcome_valid(const n3_reader_t *reader, const uint8_t *in);
void n3_outcome_take(const n3_reader_t *reader, n3_outcome_t *outcome, const uint8_t *in);

#endif /* N3_OUTCOME_H */
