/* The golden stream of spec/vectors/node_v1 on the board: loaded once (PSRAM), replayed tick by tick by a runner that
 * keeps everything a tick touches in internal RAM. Shared by the bench and soak firmwares. */
#ifndef N3_GOLDEN_H
#define N3_GOLDEN_H

#include <stdbool.h>
#include <stdint.h>
#include "n3.h"

#define GOLDEN_TICKS 360
#define GOLDEN_SLOTS 4
#define GOLDEN_SLOT 140
#define GOLDEN_INPUT 196

typedef struct { /* read-only once loaded: any task may read it (arithmetic.md, section 16d) */
    uint8_t *inputs, *ops, *heard, *out, *bundle;
    size_t bundle_len;
} golden_t;

typedef struct { /* one per task: its owner's state and buffers */
    n3_node_state_t state;
    uint64_t state_memory[8192]; /* the state memory, sized by the bundle at the restart */
    n3_rhythm_t rhythm;
    uint8_t rhythm_memory[N3_RHYTHM_BYTES(1)];
    uint8_t scratch[4096], input[GOLDEN_INPUT], heard[GOLDEN_SLOTS][GOLDEN_SLOT], out[GOLDEN_SLOT];
    const uint8_t *messages[GOLDEN_SLOTS];
    size_t lengths[GOLDEN_SLOTS], n_heard;
} golden_runner_t;

bool golden_load(golden_t *golden);                                  /* mounts the vectors partition; false on failure */
void golden_restart(const n3_node_t *node, golden_runner_t *runner); /* a fresh node state and device */
void golden_feed(golden_runner_t *runner, const golden_t *golden, int t); /* tick t's input and heard messages */
/* One golden tick: 1 if the node's output and its device's heartbeat match the stream; *cycles, its step's CPU cycles. */
int golden_tick(const n3_node_t *node, golden_runner_t *runner, const golden_t *golden, int t, uint32_t *cycles);

#endif
