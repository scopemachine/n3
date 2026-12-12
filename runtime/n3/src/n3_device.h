/* A device as n3 lays it out in its block (deployment.md, "A device's block"): private to the runtime, which is the
 * only code that reads it. The firmware reaches a device through n3.h's calls alone; the tests look inside through this
 * header. */
#ifndef N3_DEVICE_H
#define N3_DEVICE_H

#include "n3.h"

#define N3_DEVICE_MARK 0x76643364u /* "d3dv" */
#define N3_DEVICE_NO_SLOT 255      /* a reader that is not natural, or does not act */

#define N3_GUARDS_MAX 40u /* regions: the device, its parts' arrays, each reader's statistics, work, health, buffers */
#ifdef N3_DEVICE_GUARDS
#define N3_GUARD_BYTES 64u
#define N3_GUARD_BYTE 0xA5u
#else
#define N3_GUARD_BYTES 0u
#endif

struct n3_device {
    uint32_t mark;
    uint8_t device_id, n_nodes, n_readers, n_inputs, n_outputs, n_feedback, commissioning, mute, now;
    uint8_t slots; /* what a tick sends: its nodes, its readers and the heartbeat */
    uint32_t tick_us, day_ticks;
    uint8_t input_kind[N3_DEVICE_MAX_NAMES]; /* 0 a reading, 1 a frame (bundle.md, 17) */
    uint16_t input_shape[N3_DEVICE_MAX_NAMES][3];
    uint32_t input_bytes[N3_DEVICE_MAX_NAMES]; /* a frame's bytes, 0 for a reading */
    const uint8_t *names; /* the DEVICE section's inputs, outputs and feedback entries, in the bundle */
    n3_node_t *nodes;
    n3_node_state_t *node_states;
    uint8_t *node_state_mem[N3_MAX_HOSTED]; /* each node's state's arrays, in the block */
    n3_sampler_t *samplers;
    uint8_t node_input[N3_MAX_HOSTED], node_part[N3_MAX_HOSTED];
    n3_reader_t *readers;
    n3_reader_state_t *reader_states;
    uint8_t *reader_state_mem[N3_MAX_HOSTED]; /* each reader's state's arrays, in the block */
    uint8_t reader_part[N3_MAX_HOSTED];
    uint8_t reader_kept[N3_MAX_HOSTED], reader_acting[N3_MAX_HOSTED]; /* N3_DEVICE_NO_SLOT: no */
    n3_acting_t *acting;
    uint8_t *acting_mem[N3_MAX_HOSTED]; /* each reader that acts's arrays, in the block */
    uint8_t *muted_before[N3_MAX_HOSTED]; /* each reader's muted bits before a night or a window */
    uint8_t output_reader[N3_DEVICE_MAX_NAMES], feedback_output[N3_DEVICE_MAX_NAMES], shown[N3_DEVICE_MAX_NAMES];
    uint8_t feedback_class[N3_DEVICE_MAX_NAMES]; /* what a press names: 0 "wrong", c + 1 class c (bundle.md, 17) */
    uint8_t feedback_kind[N3_DEVICE_MAX_NAMES];  /* N3_FEEDBACK_PRESS, _TARGET or _SIDE */
    n3_read_t read[N3_DEVICE_MAX_NAMES];
    void *read_context[N3_DEVICE_MAX_NAMES];
    n3_fill_t fill[N3_DEVICE_MAX_NAMES];
    void *fill_context[N3_DEVICE_MAX_NAMES];
    uint8_t *frame_bytes[N3_DEVICE_MAX_NAMES]; /* each frame input's bytes in the device's block */
    n3_act_t act[N3_DEVICE_MAX_NAMES];
    void *act_context[N3_DEVICE_MAX_NAMES];
    volatile uint8_t pressed[N3_DEVICE_MAX_NAMES];
    volatile uint32_t reset_day[N3_DEVICE_MAX_NAMES]; /* a pending reset's day weight, 0 for none */
    volatile uint8_t forget[N3_DEVICE_MAX_NAMES];     /* a pending forget */
    volatile int32_t target[N3_DEVICE_MAX_NAMES];     /* a target source's last target, while has_target */
    volatile uint8_t has_target[N3_DEVICE_MAX_NAMES];
    volatile int8_t side[N3_DEVICE_MAX_NAMES];        /* a side source's last side, 0 for none */
    volatile uint8_t taught[N3_DEVICE_MAX_NAMES];     /* per output: a pending taught */
    volatile uint8_t referenced[N3_DEVICE_MAX_NAMES]; /* per output: a pending reference day */
    uint8_t fingerprint[N3_DEVICE_FINGERPRINT];       /* the bundle's, for what is saved (16i) */
    n3_device_acting_report_t last_acting;             /* the last tick's acting parts (16h, experimental) */
    n3_health_report_t last_health;                    /* the last tick's night report, if a night ran (16g) */
    n3_health_window_t last_window;                    /* the window that closed at the last tick, if one did */
    uint8_t window_closed;                             /* 1 when a window closed at the last tick */
    n3_rhythm_t rhythm;
    n3_health_t health;
    n3_health_work_t *health_work;
    uint8_t *health_work_mem; /* the health night's scratch, in the block */
    n3_natural_t *natural; /* each natural reader's statistics (16f), in reader order */
    n3_rows_t *rows;       /* each reader that acts's rows (16l), in reader order */
    n3_natural_work_t work; /* a refit's scratch, at the largest d among the readers that refit */
    uint8_t *scratch;
    size_t scratch_bytes;  /* the most a node's tick needs */
    uint8_t *sent;         /* [2][slots][N3_RADIO_FRAME_BYTES]: this tick's and the tick before's, by `now` */
    size_t *sent_len;      /* [2][slots] */
#ifdef N3_DEVICE_GUARDS
    size_t guard_at[N3_GUARDS_MAX]; /* where each guard lies, from the block's start */
    uint8_t n_guards;
#endif
};

#endif /* N3_DEVICE_H */
