
/* n3: runtime for local intelligent systems on edge and tiny hardware.
 *
 * C99, no dynamic memory: every buffer is the caller's. A node or a receiver is described by a bundle
 * (spec/bundle.md), a constant byte array that these functions read in place. Arithmetic follows
 * spec/arithmetic.md bit for bit; spec/vectors holds the golden vectors.
 *
 * Requirements on the target: little-endian, two's complement, arithmetic right shift of signed values, and
 * bundles stored at a 4-byte aligned address. Both v0 targets (ESP32-S3, Cortex-M4) meet them; the open
 * functions return N3_ERR_UNSUPPORTED where they can detect that one is not met.
 */
#ifndef N3_H
#define N3_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Results: N3_OK or a negative error. */
#define N3_OK 0
#define N3_ERR_BUNDLE (-1)      /* damaged or inconsistent bundle */
#define N3_ERR_UNSUPPORTED (-2) /* valid, but beyond this runtime or this target */
#define N3_ERR_MISSING (-3)     /* the bundle has no such section */
#define N3_ERR_BUFFER (-4)      /* a caller's buffer is too small */
#define N3_ERR_MESSAGE (-5)     /* malformed message: reject (spec/protocol.md, section 4) */
#define N3_ERR_IGNORED (-6)     /* well-formed message that this receiver does not use */
#define N3_ERR_ARGUMENT (-7)    /* a NULL pointer, or a count without its array, where the contract needs them */
#define N3_ERR_STATE (-8)       /* a node state that was never started (n3_node_start), or was overwritten */

#define N3_MAX_LAYERS 4
#define N3_MAX_PORTS 4
#define N3_MAX_SEGMENTS 4
#define N3_MAX_SENDERS 16
#define N3_MAX_GROUPS 4
#define N3_MAX_UNITS 256   /* units of one node's message */
#define N3_MAX_WIDE 64     /* wide-field units */
#define N3_MAX_CLASSES 32  /* classes of a node's own head */
#define N3_MAX_DIMS 16     /* novelty directions, projection dimensions */
#define N3_MAX_WINDOW 32   /* alarm window */
#ifndef N3_MAX_PEERS
#define N3_MAX_PEERS 8     /* peers of a node's own kind whose last message it keeps (a target may lower it) */
#endif
#define N3_RADIO_FRAME_BYTES 250 /* one radio frame: the longest message a node keeps */
#define N3_NOT_A_PEER 255

/* Registries (spec/protocol.md, section 2). */
#define N3_NODE_IMAGERY 1
#define N3_NODE_SOUND 2
#define N3_NODE_SOUND_BAND 3
#define N3_KIND_PORTS 1
#define N3_KIND_HEARTBEAT 2
#define N3_KIND_CALIBRATION 3
#define N3_PORT_COLUMNAR 1
#define N3_PORT_WIDE 2
#define N3_HEADER_BYTES 8

/* Bundle tags (spec/bundle.md). */
#define N3_TAG_CORE 1
#define N3_TAG_PORTS 2
#define N3_TAG_RECEIVER 3
#define N3_TAG_HEAD 4
#define N3_TAG_POLICY 5
#define N3_TAG_CALIBRATION 6
#define N3_TAG_NOVELTY 7
#define N3_TAG_PROJECTIONS 8
#define N3_TAG_PEERS 9
#define N3_TAG_ALARMS 10
#define N3_TAG_CANARIES 11
#define N3_TAG_SHADOW 12

/* --- bundle --------------------------------------------------------------------------------------------- */

/* Finds a section. N3_ERR_MISSING if the (valid) bundle does not hold it. */
int n3_bundle_section(const uint8_t *bundle, size_t len, uint16_t tag, const uint8_t **payload, size_t *payload_len);

/* --- core --------------------------------------------------------------------------------------------------- */

typedef struct {
    uint8_t kh, kw, ci, co, pool;
    uint32_t out_bytes; /* the conv output before pooling: height x width x co */
    const int32_t *multiplier, *bias;
    const int8_t *shift, *weights;
} n3_layer_t;

typedef struct {
    uint8_t n_layers, in_h, in_w, in_c;
    uint16_t columnar_units, wide_units;
    uint32_t scratch_bytes; /* working memory n3_core_run needs */
    n3_layer_t layers[N3_MAX_LAYERS];
} n3_core_t;

int n3_core_open(n3_core_t *core, const uint8_t *bundle, size_t len, uint16_t tag);

/* Runs the core on in_h x in_w x in_c unsigned bytes. `wide` receives wide_units sums; *columnar points at
 * columnar_units bytes inside `scratch`, valid until the scratch is reused. */
int n3_core_run(const n3_core_t *core, const uint8_t *input, uint8_t *scratch, size_t scratch_len,
                const uint8_t **columnar, int32_t *wide);

/* arithmetic.md, section 2. */
int32_t n3_mbqm(int32_t x, int32_t multiplier, int shift);

/* --- ports and the v0 message ------------------------------------------------------------------------------ */

typedef struct {
    uint16_t count, mult;
    uint8_t shift;
} n3_segment_t;

typedef struct {
    uint8_t port_id, n_segments;
    uint16_t units;
    n3_segment_t segments[N3_MAX_SEGMENTS];
} n3_port_t;

typedef struct {
    uint8_t n_ports;
    uint16_t units; /* of all ports together */
    n3_port_t ports[N3_MAX_PORTS];
} n3_ports_t;

typedef struct {
    uint8_t sender_id, node_type;
    uint16_t sequence;
    uint8_t confidence, kind;
    uint16_t trace_id;
} n3_header_t;

int n3_ports_open(n3_ports_t *ports, const uint8_t *bundle, size_t len);

/* Port units -> 4-bit codes, one per byte, ports side by side in message order (ports->units codes). */
int n3_ports_encode(const n3_ports_t *ports, const uint8_t *columnar, size_t n_columnar, const int32_t *wide,
                    size_t n_wide, uint8_t *codes, size_t codes_len);

size_t n3_message_size(const n3_ports_t *ports);
int n3_message_build(const n3_ports_t *ports, const n3_header_t *header, const uint8_t *codes, uint8_t *out,
                     size_t out_len, size_t *written);

/* Checks a message as a receiver must and reads its header. */
int n3_message_check(const uint8_t *message, size_t len, n3_header_t *header);

/* The codes of the columnar and wide-field sections of a checked message, in the order sent. */
int n3_message_codes(const uint8_t *message, size_t len, uint8_t *codes, size_t codes_len, size_t *count);

/* --- receiver ------------------------------------------------------------------------------------------------ */

typedef struct {
    uint8_t id, group;
    uint16_t units;
    const uint16_t *gain;
    const int16_t *offset;
} n3_sender_t;

typedef struct {
    uint8_t n_senders, n_groups, n_classes;
    uint16_t n_features;
    uint16_t group_units[N3_MAX_GROUPS], group_start[N3_MAX_GROUPS];
    n3_sender_t senders[N3_MAX_SENDERS];
    const int32_t *bias;
    const int8_t *weights;
} n3_receiver_t;

/* One round of listening: who was heard, how many senders of each group, and who is left out (a bit per
 * sender, by position in the bundle; set `muted` after n3_receiver_begin to quarantine senders). */
typedef struct {
    uint32_t heard, muted;
    uint8_t present[N3_MAX_GROUPS];
} n3_round_t;

int n3_receiver_open(n3_receiver_t *receiver, const uint8_t *bundle, size_t len);

/* The peers a node listens to (tag N3_TAG_PEERS): a receiver without a readout. */
int n3_listener_open(n3_receiver_t *listener, const uint8_t *bundle, size_t len, uint16_t tag);

/* Turns the sums of a round into features in place: the first half of n3_receiver_decide. */
void n3_receiver_means(const n3_receiver_t *receiver, const n3_round_t *round, int32_t *features);

/* arithmetic.md, section 7: one code to z, in 1/64 of the unit's usual spread. */
int32_t n3_standardise(uint8_t code, uint16_t gain, int16_t offset);

/* `features` holds n_features values and belongs to the round from begin to decide. */
void n3_receiver_begin(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features);

/* Adds one sender's message. N3_ERR_MESSAGE if malformed; N3_ERR_IGNORED if it is not a ports message, comes
 * from an unknown or muted sender, repeats a sender already heard this round, or does not have that sender's
 * units. */
int n3_receiver_hear(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features, const uint8_t *message,
                     size_t len);

/* Turns the sums into features (in place), fills n_classes logits and returns the decision (>= 0). */
int n3_receiver_decide(const n3_receiver_t *receiver, const n3_round_t *round, int32_t *features, int32_t *logits);

/* --- published calibration and its update (arithmetic.md, section 7b; protocol.md, section 6) ---------------- */

#define N3_FRAGMENT_UNITS 118
#define N3_FRAGMENT_HEADER_BYTES 13 /* message header + version, first, count */

typedef struct {
    uint16_t units;
    const uint8_t *mean, *spread; /* one byte each per unit, in message order */
} n3_calibration_t;

int n3_calibration_open(n3_calibration_t *calibration, const uint8_t *bundle, size_t len);

/* The table a receiver derives from n published units. */
void n3_calibration_table(const uint8_t *mean, const uint8_t *spread, uint16_t n, uint16_t *gain, int16_t *offset);

/* The number of fragments an update takes, and fragment k (0-based) of it, header kind set to calibration. */
uint8_t n3_calibration_fragments(const n3_calibration_t *calibration);
int n3_calibration_build(const n3_calibration_t *calibration, const n3_header_t *header, uint16_t version, uint8_t k,
                         uint8_t *out, size_t out_len, size_t *written);

/* Checks a fragment and points at its units: N3_ERR_MESSAGE if it is malformed. The caller finds the sender's
 * table (in RAM), checks first + count against its units, and calls n3_calibration_table on that range. */
int n3_calibration_read(const uint8_t *message, size_t len, n3_header_t *header, uint16_t *version, uint16_t *first,
                        uint8_t *count, const uint8_t **mean, const uint8_t **spread);

/* --- head (arithmetic.md, section 10) -------------------------------------------------------------------------- */

typedef struct {
    uint8_t n_classes, prob_shift;
    uint16_t units, prob_mult;
    const int32_t *bias;
    const int8_t *weights;
} n3_head_t;

int n3_head_open(n3_head_t *head, const uint8_t *bundle, size_t len);

/* Returns the class. Fills the confidence and, unless NULL, n_classes probabilities, both in 1/255. */
int n3_head_read(const n3_head_t *head, const uint8_t *columnar, uint8_t *probabilities, uint8_t *confidence);

/* --- the alarm rule (arithmetic.md, section 13) ------------------------------------------------------------------ */

typedef struct {
    uint8_t shift, window, hold, k_sd, n_levels;
    uint16_t calibrate;
    const uint32_t *levels; /* n_levels pairs: usual, threshold */
} n3_alarm_params_t;

typedef struct {
    uint16_t values[N3_MAX_WINDOW];
    uint8_t count, next, calibrated, armed;
    uint16_t streak, seen;
    uint32_t sum, run, usual, threshold;
    uint64_t s1, s2;
} n3_alarm_t;

/* Starts afresh at a preset level (0 <= level < n_levels), or calibrating (any other level). */
void n3_alarm_rebase(n3_alarm_t *alarm, const n3_alarm_params_t *params, int level);
int n3_alarm_update(n3_alarm_t *alarm, const n3_alarm_params_t *params, uint32_t score); /* 1 if it fires */
int n3_alarm_active(const n3_alarm_t *alarm);
uint8_t n3_alarm_health(const n3_alarm_t *alarm);

/* --- the node's own checks (arithmetic.md, section 12) ----------------------------------------------------------- */

typedef struct {
    uint8_t dims;
    uint16_t units;
    const int16_t *mean;
    const int8_t *basis;
} n3_novelty_t;

typedef struct {
    uint8_t dims;
    int8_t shift;
    uint16_t units;
    int32_t mult;
    const int16_t *mean;
    const int8_t *matrix;
} n3_projection_t;

uint32_t n3_novelty(const n3_novelty_t *novelty, const int16_t *z);
void n3_project(const n3_projection_t *projection, const int16_t *z, int32_t *projected);

/* --- liveness (arithmetic.md, section 15) -------------------------------------------------------------------------- */

typedef struct {
    uint32_t last, mean; /* ms; gap in 1/16 ms */
    uint16_t period_ms;
    uint8_t gaps, heard, link;
} n3_liveness_t;

void n3_liveness_init(n3_liveness_t *senders, size_t count, const uint8_t *links);
/* A message arrived at `now` (ms); period_tenths is the card's heartbeat period, or 0 if it brought none. */
void n3_liveness_heard(n3_liveness_t *sender, uint32_t now, uint8_t period_tenths);
int n3_liveness_suspected(const n3_liveness_t *sender, uint32_t now);
int n3_liveness_link_alarm(const n3_liveness_t *senders, size_t count, size_t index, uint32_t now);

/* --- the Rhythm Machine: the node's own pacemaker (arithmetic.md, sections 11 and 16) ---------------------------- */

/* The one place where a node's sense of time lives: its tick counter (uptime, trace ids), the silent ticks that
 * decide when a heartbeat is due, and the counts of what it sent. It is not a shared clock. */
typedef struct {
    uint32_t ticks;
    uint16_t sequence, messages_sent;
    uint8_t silent, heartbeat_ticks;
} n3_rhythm_t;

void n3_rhythm_start(n3_rhythm_t *rhythm, uint8_t heartbeat_ticks);
uint16_t n3_rhythm_tick(n3_rhythm_t *rhythm);                            /* starts a tick; returns its trace id */
uint16_t n3_rhythm_transmitted(n3_rhythm_t *rhythm, int ports_message);  /* returns the sequence number to use */
int n3_rhythm_stayed_silent(n3_rhythm_t *rhythm);                        /* 1 when a heartbeat is due */

/* --- a node and its tick (arithmetic.md, section 16) --------------------------------------------------------------- */

#define N3_CARD_BYTES 16
#define N3_HEARTBEAT_BYTES (N3_HEADER_BYTES + N3_CARD_BYTES)
#define N3_FLAG_NOVELTY 1
#define N3_FLAG_PEER 2
#define N3_FLAG_CROSS 4
#define N3_FLAG_CANARY 8
#define N3_FLAG_SHADOW 16
#define N3_FLAG_CALIBRATING 32
#define N3_FLAG_STUCK 64 /* the input stayed identical for heartbeat_ticks ticks (arithmetic.md, 12b) */
#define N3_ALARM_NOVELTY 0
#define N3_ALARM_PEER 1
#define N3_ALARM_CROSS 2
#define N3_VALID_PEER 1
#define N3_VALID_CROSS 2

typedef struct {
    uint8_t count, n_classes, threshold;
    uint32_t input_bytes;
    const uint8_t *inputs, *recorded;
} n3_canaries_t;

/* A node as its bundle describes it: constant. */
typedef struct {
    n3_core_t core, shadow;
    n3_ports_t ports;
    n3_head_t head;
    n3_novelty_t novelty;
    n3_projection_t own, partner;
    n3_receiver_t peers;
    n3_canaries_t canaries;
    n3_alarm_params_t alarms[3];
    n3_calibration_t calibration;
    uint16_t gain[N3_MAX_UNITS]; /* the node's own table, derived from its calibration */
    int16_t offset[N3_MAX_UNITS];
    uint32_t change_threshold, scratch_bytes;
    uint16_t units, core_version, shadow_version;
    uint8_t sender_id, node_type, heartbeat_ticks, period_tenths;
    uint8_t has_shadow, has_peers, has_projections, has_canaries;
    uint8_t peer_slot[N3_MAX_SENDERS]; /* listening sender index -> its kept-message slot, or N3_NOT_A_PEER */
} n3_node_t;

/* A node's memory between ticks (about 4 KB, plus 254 bytes per kept peer message). */
typedef struct {
    n3_rhythm_t rhythm;
    uint32_t muted;
    uint8_t started, class_sent, on_shadow, canary_drift, canary_alarm, has_prev;
    uint8_t check_due; /* a canary check at the start of the next tick (arithmetic.md, section 14) */
    uint32_t mark;     /* set by n3_node_start: a state that was never started, or was overwritten, is refused */
    uint16_t repeats;    /* ticks the input has repeated exactly */
    uint32_t input_hash;
    n3_alarm_t alarms[3];
    int16_t z[N3_MAX_UNITS], z_prev[N3_MAX_UNITS], z_sent[N3_MAX_UNITS], partner_z[N3_MAX_UNITS];
    uint8_t codes[N3_MAX_UNITS];
    uint8_t kept[N3_MAX_PEERS][N3_RADIO_FRAME_BYTES]; /* each peer's last ports message (arithmetic.md, 12) */
    uint8_t kept_len[N3_MAX_PEERS];
    uint32_t heard_at[N3_MAX_PEERS];                  /* the tick counter when that peer was last heard */
    int32_t features[2 * N3_MAX_UNITS];
} n3_node_state_t;

/* What one tick did. */
typedef struct {
    uint8_t cls, confidence;
    uint8_t sent;  /* 0, N3_KIND_PORTS or N3_KIND_HEARTBEAT */
    uint8_t valid; /* N3_VALID_*: which listening scores have a value this tick */
    uint8_t fired; /* a bit per alarm (1 << N3_ALARM_*) that fired this tick */
    uint32_t novelty, peer_deviation, cross_distance;
    uint8_t card[N3_CARD_BYTES];
} n3_report_t;

/* Every function checks its arguments: a NULL pointer it needs gives N3_ERR_ARGUMENT (or nothing, for those that return
 * nothing), and a state that n3_node_start did not prepare gives N3_ERR_STATE. A refused call changes nothing. */
int n3_node_open(n3_node_t *node, const uint8_t *bundle, size_t len);
void n3_node_start(const n3_node_t *node, n3_node_state_t *state);

/* One tick: `input` is the sensor frame; `heard` the messages that arrived since the last tick (any bytes: they
 * are checked). `scratch` holds node->scratch_bytes. A transmission, if any, is written to `out` (at most
 * n3_message_size bytes) and *written is its length, else 0. */
int n3_node_step(const n3_node_t *node, n3_node_state_t *state, const uint8_t *input, const uint8_t *const *heard,
                 const size_t *heard_len, size_t n_heard, uint8_t *scratch, size_t scratch_len, uint8_t *out,
                 size_t out_len, size_t *written, n3_report_t *report);

void n3_node_card(const n3_node_t *node, const n3_node_state_t *state, uint8_t card[N3_CARD_BYTES]);

/* Maintenance (arithmetic.md, sections 13 and 14). The canary check returns the drift (0-255) and sets or clears the
 * canary alarm; a failed check rolls back to the shadow core. The node also checks on its own at its first tick and
 * after a peer-deviation or cross-modal alarm fires. Rollback switches to the shadow core; mute quarantines a sender
 * the node listens to and unmute takes it back; recalibrate makes every alarm calibrate again on site.
 * N3_ERR_MISSING if the node has no canaries, no shadow core or no such sender. */
int n3_node_check_canaries(const n3_node_t *node, n3_node_state_t *state, uint8_t *scratch, size_t scratch_len);
int n3_node_rollback(const n3_node_t *node, n3_node_state_t *state);
int n3_node_mute(const n3_node_t *node, n3_node_state_t *state, uint8_t sender_id);
int n3_node_unmute(const n3_node_t *node, n3_node_state_t *state, uint8_t sender_id);
void n3_node_recalibrate(const n3_node_t *node, n3_node_state_t *state);

/* Fragment k of the node's calibration update (n3_calibration_fragments(&node->calibration) of them). Each one is a
 * transmission: it takes a sequence number and resets the Rhythm Machine's silent count. */
int n3_node_publish(const n3_node_t *node, n3_node_state_t *state, uint8_t k, uint8_t *out, size_t out_len,
                    size_t *written);

#ifdef __cplusplus
}
#endif

#endif /* N3_H */
