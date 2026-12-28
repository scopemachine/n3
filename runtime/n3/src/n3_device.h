/* A device as n3 lays it out in its block (deployment.md, "A device's block"): private to the runtime, which is the
 * only code that reads it. The firmware reaches a device through n3.h's calls alone; the tests look inside through this
 * header. */
#ifndef N3_DEVICE_H
#define N3_DEVICE_H

#include "n3.h"
#include "n3_handoff.h"
#include "n3_internal.h"
#include "n3_outcome.h"

#define N3_DEVICE_MARK 0x76643364u /* "d3dv" */
#define N3_DEVICE_NO_SLOT 255      /* a reader that keeps no examples, or does not act */
#define N3_DEVICE_FEEDBACK_BYTES (N3_DEVICE_NAME_BYTES + 4u) /* a feedback source's entry (bundle.md, 17) */
#define N3_DEVICE_INPUT_READING 0                            /* an input's kind (bundle.md, 17) */
#define N3_DEVICE_INPUT_FRAME 1

#ifdef N3_DEVICE_GUARDS
#define N3_GUARD_BYTES 64u
#define N3_GUARD_BYTE 0xA5u
#else
#define N3_GUARD_BYTES 0u
#endif

/* What the device keeps beside each part, input, output and feedback source, at the bundle's own counts. */
typedef struct {
    uint8_t *state_mem; /* its state's arrays */
    size_t state_bytes;
    uint8_t input, part; /* the input it reads; its row among the parts */
} n3_device_view_t;

typedef struct {
    uint8_t *state_mem, *acting_mem;
    uint8_t *muted_before; /* its muted bits before a night or a window */
    uint8_t *statistics;   /* of a reader of examples, or the rows of one that acts */
    size_t state_bytes, acting_bytes, statistics_bytes;
    uint8_t part, kept, acting; /* its row; its place among the readers of examples and those that act, or NO_SLOT */
} n3_device_reader_t;

typedef struct {
    n3_read_t read; /* wired for a reading */
    n3_fill_t fill; /* wired for a frame */
    void *context;
    uint8_t *frame;  /* a frame's bytes in the block, NULL for a reading */
    uint32_t bytes;  /* a frame's bytes, 0 for a reading */
    uint16_t shape[3];
    uint8_t kind; /* 0 a reading, 1 a frame (bundle.md, 17) */
    n3_look_t look;
    n3_now_t now;   /* of its last look, for its views */
    uint8_t looked; /* on the last tick */
} n3_device_input_t;

typedef struct {
    n3_act_t act;
    void *context;
    n3_handoff_t taught, referenced; /* an acting output's, from any one task each (16d); a reference carries its
                                      * look's input: 0 every input, else one more than its reader's first group */
    uint8_t reader, shown;           /* the reader that decides it; the decision it last acted on */
} n3_device_output_t;

typedef struct {
    n3_handoff_t call;          /* the source's own: a press, a target or a side, from any one task each (16d) */
    n3_handoff_t forget, reset; /* a press source's, a reset carrying its day */
    int64_t *watched;           /* what a watcher lent for what its presses change (16m), or NULL */
    uint8_t output;
    uint8_t named; /* what a press names: 0 "wrong", c + 1 class c (bundle.md, 17) */
    uint8_t kind;  /* N3_FEEDBACK_PRESS, _TARGET or _SIDE */
    uint8_t late;  /* a press: the most ticks it comes after what it is about (16e) */
    uint16_t weight; /* a press of an output with a reward: how much it counts beside what is felt (16n) */
} n3_device_feedback_t;

/* An act of the device's, over the acts of every reward in the bundle's order. */
typedef struct {
    n3_tally_t done;     /* its times and their directions since the last tick (n3_device_reward.c), from any one task */
    const uint8_t *name; /* in the bundle */
} n3_device_act_t;

typedef struct {
    n3_tally_t felt; /* since the last tick, from any one task */
    const uint8_t *name, *reads, *settings; /* in the bundle; `reads` are the device's inputs */
    size_t settings_bytes, memory_bytes;
    uint8_t *memory; /* its critic's */
    const n3_critic_t *critic; /* the project's, or NULL: n³'s own, `own`, or, of an output that decides, `outcome` */
    n3_reward_t *own;
    n3_outcome_t *outcome;     /* what each class is worth (16n) */
    n3_handoff_t done, would;  /* of an output that decides, from any one task each: n3_device_reward.c packs a would */
    int64_t *watched;          /* what a watcher lent for what a moment judged weighed (16m), or NULL */
    n3_seen_reward_t seen;     /* the last tick's */
    uint16_t first_act;
    uint8_t output, n_reads, n_acts;
} n3_device_reward_t;

/* A tick's working memory: what the parts hear and send, and the arrays of the two reports. By slot: the views, the
 * readers, then the heartbeat's frames. */
typedef struct {
    const uint8_t **heard, **sent, **frames;
    size_t *heard_len, *frame_len;
    const int16_t **codes;
    const n3_now_t **nows; /* each view's now, NULL when its input was not looked at */
    n3_view_codes_t *own; /* what the readers read of each view (16h) */
    uint8_t *cards; /* a card per part, in the order of the parts */
    n3_report_t *views;
    n3_reader_report_t *readers;
    uint8_t *view_sender, *reader_sender, *decisions, *feedback;
    int *view_status, *reader_status;
    int32_t *readings;
    uint8_t *acting_feedback, *acting_outputs;
    n3_seen_word_t *words; /* per feedback source, what its word was about (16m) */
    n3_acting_report_t *acting;
    n3_reward_report_t *judged; /* per reward */
    int32_t *told_reads;        /* what a critic is told, at the most any reads and does */
    uint8_t *told_done;
    int8_t *told_toward;
} n3_device_buffers_t;

struct n3_device {
    uint32_t mark;
    uint8_t device_id, n_parts, n_views, n_readers, n_inputs, n_outputs, n_feedback, commissioning, mute, now;
    uint16_t slots; /* what a tick sends: its views, its readers and the heartbeat's frames */
    uint32_t tick_us, day_ticks;
    const uint8_t *names; /* the DEVICE section's inputs, outputs and feedback entries, in the bundle */
    n3_view_t *views;
    n3_view_state_t *view_states;
    n3_sampler_t *samplers;
    n3_device_view_t *view_hosts;
    n3_reader_t *readers;
    n3_reader_state_t *reader_states;
    n3_device_reader_t *reader_hosts;
    n3_device_input_t *inputs;
    n3_device_output_t *outputs;
    n3_device_feedback_t *feedback;
    n3_device_buffers_t buffers;
    uint8_t fingerprint[N3_DEVICE_FINGERPRINT]; /* the bundle's, for what is saved (16i) */
    n3_health_report_t last_health;              /* the last tick's night report, if a night ran (16g) */
    n3_health_window_t last_window;              /* the window that closed at the last tick, if one did */
    uint8_t window_closed;                       /* 1 when a window closed at the last tick */
    uint8_t *rhythm_ids, *rhythm_types, *rhythm_mem;
    n3_rhythm_t rhythm;
    n3_health_t health;
    n3_health_work_t *health_work;
    uint8_t *health_mem, *health_work_mem; /* health's memory and its night's scratch */
    n3_acting_t *acting;
    n3_examples_t *examples; /* the statistics of each reader of examples (16f), in reader order */
    n3_rows_t *rows;       /* each reader that acts's rows (16l), in reader order */
    n3_refit_work_t work; /* a refit's scratch, at the largest d among the readers that refit */
    uint8_t *work_mem;
    uint8_t *scratch;
    size_t scratch_bytes; /* the most a view's tick needs */
    uint8_t *sent;        /* [2][slots][N3_RADIO_FRAME_BYTES]: this tick's and the tick before's, by `now` */
    size_t *sent_len;     /* [2][slots] */
    uint8_t n_remote;     /* the senders of other devices that a part here hears */
    uint8_t *remote_ids;  /* theirs, ascending */
    uint8_t *inbox;       /* [2 n_remote][N3_RADIO_FRAME_BYTES]: the newest ports message of each, then heartbeats */
    uint8_t *inbox_len;   /* [2 n_remote]: 0 when nothing waits; emptied by the tick */
    n3_device_reward_t *rewards;
    n3_device_act_t *acts;
    uint16_t n_acts;
    uint8_t n_rewards;
#ifdef N3_DEVICE_GUARDS
    size_t *guard_at; /* where each guard lies, from the block's start */
    size_t n_guards;
#endif
};

/* Shared by the device's sources: opening (n3_device_open.c), the calls (n3_device.c), the tick and the snapshot. */
int n3_dev_usable(const n3_device_t *device);
int n3_dev_guarded(const n3_device_t *device, int status); /* a call's status, after a test build looks at the guards */
/* What each feature of reader k weighs at a moment, then what always does (16m), zeros at none: the end of what it wrote. */
int64_t *n3_dev_weigh(const n3_device_t *device, uint8_t k, const n3_moment_t *moment, int64_t *weighed);
int n3_dev_find_name(const uint8_t *names, uint8_t count, size_t stride, const char *name);
/* What a check of a bundle or a snapshot looks at, where a refusal stops (arithmetic.md, 16h and 16i). */
static inline void n3_dev_checking(n3_refusal_t *at, uint8_t what, uint8_t part, size_t offset)
{
    at->at = what;
    at->part = part;
    at->offset = (uint32_t)offset;
}
/* A caller's refusal record: NULL, or sized at least as 1.0's. */
static inline int n3_dev_refusal_sized(const n3_refusal_t *refusal)
{
    return refusal == NULL || refusal->refusal_bytes >= sizeof *refusal;
}
/* `status`, and where it stopped (`at`) in the caller's record when it gave one: zeros beyond, nothing for N3_OK. */
int n3_dev_refused(n3_refusal_t *refusal, int status, const n3_refusal_t *at);
const uint8_t *n3_dev_output_names(const uint8_t *names, uint8_t n_inputs);
const uint8_t *n3_dev_feedback_entries(const uint8_t *names, uint8_t n_inputs, uint8_t n_outputs);
/* The device input group g of receiver r hears, or -1 for a group of senders hosted elsewhere. */
int n3_dev_heard_input(const n3_device_t *d, const n3_receiver_t *r, uint8_t g);
void n3_dev_label_inputs(const n3_device_t *d, const n3_receiver_t *r, uint8_t *group_input);
void n3_dev_take_up_mutes(n3_device_t *d);

/* An entry of the REWARDS section, where it lies in the bundle (bundle.md, 19). */
typedef struct {
    const uint8_t *name, *critic, *reads, *acts, *settings;
    size_t settings_bytes;
    uint16_t version;
    uint8_t output, n_reads, n_acts;
} n3_reward_entry_t;
/* The section's entries one after another: `count` of them, 0 for a bundle without the section; each checked for what can be
 * told from itself. */
int n3_dev_rewards_open(n3_cursor_t *c, uint8_t *count, const uint8_t *bundle, size_t len);
int n3_dev_reward_next(n3_cursor_t *c, n3_reward_entry_t *entry);
/* 1 when the entry at `place` names what an earlier one does, or an act twice. */
int n3_dev_reward_clashes(const n3_reward_entry_t *entry, uint8_t place, const uint8_t *bundle, size_t len);
/* The bytes its critic keeps, once its settings are checked; and the critic started in them (`memory` and its bytes set). */
int n3_dev_critic_bytes(const n3_reward_entry_t *entry, const n3_cores_t *cores, size_t *bytes);
int n3_dev_reward_start(n3_device_reward_t *reward, const n3_reward_entry_t *entry, const n3_cores_t *cores);
/* bundle.md, 19: whether it judges an output that decides, by 16n; its settings checked for the `sources` of feedback its
 * output has; and how much the word of the `source`-th of them weighs. Its memory is n3_dev_outcome_bytes long, and it starts there
 * hung on its output's reader. */
int n3_dev_is_outcome(const n3_reward_entry_t *entry);
int n3_dev_outcome_check(const n3_reward_entry_t *entry, uint8_t sources);
uint16_t n3_dev_outcome_weight(const n3_reward_entry_t *entry, uint8_t source);
size_t n3_dev_outcome_bytes(const n3_reader_t *reader);
void n3_dev_outcome_start(n3_device_t *d, n3_device_reward_t *reward, const n3_reward_entry_t *entry);
/* The reward that says what each class of output `output` is worth, NULL when none does. */
n3_device_reward_t *n3_dev_outcome_reward(const n3_device_t *d, int output);
/* Every reward judged, on this tick's readings, the ticks skipped before it told, and its side given to its output's reader
 * (16h). */
void n3_dev_judge(n3_device_t *d, uint32_t skipped);
int n3_dev_name_valid(const uint8_t *name);

/* The views health scores: none before commissioning is stated. */
static inline uint8_t n3_dev_health_views(const n3_device_t *d)
{
    return d->commissioning > 0 ? d->health.n_views : 0;
}

#endif /* N3_DEVICE_H */
