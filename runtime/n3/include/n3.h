
/* n3: runtime for local intelligent systems on edge and tiny hardware.
 *
 * C99, no dynamic memory: every buffer is the caller's. A node, a receiver or a reader is described by a bundle
 * (spec/bundle.md), a constant byte array that these functions read in place. Arithmetic follows
 * spec/arithmetic.md bit for bit; spec/vectors holds the golden vectors.
 *
 * Requirements on the target: little-endian, two's complement, arithmetic right shift of signed values, and
 * bundles stored at a 4-byte aligned address. Both v0 targets (ESP32-S3, Cortex-M4) meet them; the open
 * functions return N3_ERR_UNSUPPORTED where they can detect that one is not met.
 *
 * Ownership (spec/arithmetic.md, section 16d): what is opened from a bundle (n3_node_t, n3_reader_t, n3_receiver_t)
 * never changes, and any number of tasks may read it at once. A state (n3_node_state_t, n3_reader_state_t,
 * n3_liveness_t, n3_rhythm_t) has one owner at a time: two tasks never call into the same state at once. The runtime
 * takes no locks; calls on different states are independent.
 */
#ifndef N3_H
#define N3_H

#include <stddef.h>
#include <stdint.h>

/* A project's limits for one device, written by n3 build beside its bundle (spec/deployment.md, "A device's limits"):
 * a firmware names the header, e.g. -DN3_LIMITS='"board.limits.h"'. Unnamed, the defaults below stand. */
#ifdef N3_LIMITS
#include N3_LIMITS
#endif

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
#define N3_ERR_STATE (-8)       /* a state that was never started (n3_node_start, n3_reader_start), or was overwritten */
#define N3_ERR_FRONT (-9)       /* a front's step failed, or gave a unit outside its port's range (arithmetic.md, 4) */

#define N3_MAX_PORTS 4
#define N3_MAX_SEGMENTS 4
#define N3_MAX_SENDERS 16
#define N3_MAX_GROUPS 4
#define N3_MAX_UNITS 256   /* units of one node's message, and of its front */
#define N3_MAX_CLASSES 32  /* classes of a readout */
#define N3_MAX_DIMS 16     /* novelty directions, projection dimensions */
#define N3_MAX_WINDOW 32   /* alarm window */
#ifndef N3_MAX_KEPT
#define N3_MAX_KEPT 8      /* senders (peers and partner) whose last message a node keeps (a target may lower it) */
#endif
#define N3_RADIO_FRAME_BYTES 250 /* one radio frame: the longest message a node keeps */
#define N3_NOT_KEPT 255

/* Registries (spec/protocol.md, section 2). */
#define N3_SENDER_NODE 1 /* sender types: a node, whatever its front */
#define N3_SENDER_DEVICE 4
#define N3_SENDER_READER 5
#define N3_KIND_PORTS 1
#define N3_KIND_HEARTBEAT 2
#define N3_KIND_CALIBRATION 3
#define N3_KIND_DECISION 5
#define N3_PORT_LAST 254     /* port ids are the front's, 1 to 254 (front.md, 2); 255 marks an extension */
#define N3_HEADER_BYTES 8

/* Bundle tags (spec/bundle.md). */
#define N3_TAG_FRONT 1
#define N3_TAG_PORTS 2
#define N3_TAG_RECEIVER 3
#define N3_TAG_POLICY 5
#define N3_TAG_CALIBRATION 6
#define N3_TAG_NOVELTY 7
#define N3_TAG_PROJECTIONS 8
#define N3_TAG_PEERS 9
#define N3_TAG_ALARMS 10
#define N3_TAG_RESOLVER 13
#define N3_TAG_LEARNING 14
#define N3_TAG_SAMPLER 15
#define N3_TAG_DEVICE 16
#define N3_TAG_ACT 17
#define N3_TAG_PART 32 /* PART k of a device bundle is N3_TAG_PART + k (bundle.md, 17) */

/* --- bundle --------------------------------------------------------------------------------------------- */

/* Finds a section. N3_ERR_MISSING if the (valid) bundle does not hold it. */
int n3_bundle_section(const uint8_t *bundle, size_t len, uint16_t tag, const uint8_t **payload, size_t *payload_len);

/* --- front (spec/front.md) --------------------------------------------------------------------------------- */

#define N3_FRONT_NAME_MAX 24
#define N3_DIGEST_BYTES 32 /* SHA-256 */
#define N3_FRONT_PARAMS_BYTES 256 /* room for a plug-in's opened parameters; most point into the blob */
#ifndef N3_MAX_FRONT_STATE
#define N3_MAX_FRONT_STATE 256 /* bytes of a front's own state a node holds (front.md, 6) */
#endif

typedef struct {
    uint8_t port_id;
    uint16_t units;
    uint32_t largest; /* the largest value a unit can take */
} n3_front_port_t;

/* What a plug-in declares for a blob (front.md, section 2). */
typedef struct {
    uint8_t in_h, in_w, in_c, n_ports;
    n3_front_port_t ports[N3_MAX_PORTS]; /* in ascending port id */
    uint32_t scratch_bytes, cost;
    uint32_t state_bytes; /* kept between steps; 0 = none (front.md, 6) */
} n3_front_declared_t;

/* A front plug-in (front.md, section 3). `open` reads a blob into `params` (params_len bytes, aligned for any type; it
 * may point into the blob, which outlives the front, never into params: a front may be moved) and declares for it: N3_ERR_BUNDLE for a malformed blob,
 * N3_ERR_UNSUPPORTED for one beyond this target or its parameters' room. `start` writes a fresh state of state_bytes
 * into `state`; NULL for a plug-in whose fronts keep none. `step` turns in_h x in_w x in_c input bytes into the units of
 * every port, in declared order, reading the state `before` and writing the state `after` (state_bytes each, NULL when
 * the front keeps none; byte arrays with no alignment); it writes only `scratch` (scratch_bytes), `after` and `units`,
 * and allocates nothing. `plugin_bytes` and `declared_bytes`, first and always first, are the sizes of this record
 * and of n3_front_declared_t as the plug-in was compiled, which N3_FRONT_PLUGIN_SIZES sets: a runtime offers only a
 * plug-in whose sizes are its own (front.md, 3). Set the rest by name, so a field added later leaves its source valid.
 */
typedef struct {
    uint16_t plugin_bytes, declared_bytes;
    const char *name; /* 1-24 ASCII letters, digits or '-' */
    uint16_t version;
    int (*open)(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared);
    void (*start)(const void *params, uint8_t *state);
    int (*step)(const void *params, const uint8_t *input, uint8_t *scratch, const uint8_t *before, uint8_t *after,
                int32_t *units);
} n3_front_plugin_t;

#define N3_FRONT_PLUGIN_SIZES .plugin_bytes = sizeof(n3_front_plugin_t), .declared_bytes = sizeof(n3_front_declared_t)

/* The front plug-in `graph`, version 1 (spec/ops.md): a front as a list of n³'s operations, its blob the graph. Every
 * runtime offers it; it runs graphs that need operation sets up to N3_OPS_VERSION. */
#define N3_OPS_VERSION 1
extern const n3_front_plugin_t n3_graph_plugin;

/* The plug-ins a runtime offers: the only ones its bundles may name. */
typedef struct {
    const n3_front_plugin_t *const *list;
    uint8_t count;
} n3_plugins_t;

typedef struct {
    const n3_front_plugin_t *plugin;
    uint8_t digest[N3_DIGEST_BYTES]; /* of its blob: with the plug-in's name and version, its identity (front.md, 1) */
    n3_front_declared_t declared;
    uint16_t units; /* of all ports together */
    uint64_t params[N3_FRONT_PARAMS_BYTES / 8];
} n3_front_t;

/* Opens the FRONT section (front.md, section 4): N3_ERR_UNSUPPORTED unless `plugins` offers its plug-in
 * (with a `start` if it keeps a state) and its ports and state fit this runtime; N3_ERR_BUNDLE unless the blob has its
 * digest, opens, and declares what the header says. */
int n3_front_open(n3_front_t *front, const n3_plugins_t *plugins, const uint8_t *bundle, size_t len);

/* A fresh state (front.md, 6) into `state` (state_len bytes, at least the declared state bytes); nothing for a front
 * that keeps none. */
int n3_front_start(const n3_front_t *front, uint8_t *state, size_t state_len);

/* One step from the state `before`, writing the state `after` (each the declared state bytes, apart; NULL for a front
 * that keeps none): front->units units into `units`, every port in declared order. The caller keeps `after` only when
 * the step returns N3_OK. N3_ERR_BUFFER if the scratch is smaller than declared; N3_ERR_FRONT if the step fails or a
 * unit lies outside its port's range (arithmetic.md, section 4). */
int n3_front_run(const n3_front_t *front, const uint8_t *input, uint8_t *scratch, size_t scratch_len,
                 const uint8_t *before, uint8_t *after, int32_t *units);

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
    uint8_t kind; /* byte 4 of the header is reserved, written 0 (protocol.md, 1) */
    uint16_t trace_id;
} n3_header_t;

int n3_ports_open(n3_ports_t *ports, const uint8_t *bundle, size_t len);

/* The front's units (n_units, every port in order, each 0 or more) -> 4-bit codes, one per byte, ports side by side in
 * message order (ports->units codes). N3_ERR_BUNDLE if the ports do not have those units. */
int n3_ports_encode(const n3_ports_t *ports, const int32_t *units, size_t n_units, uint8_t *codes, size_t codes_len);

size_t n3_message_size(const n3_ports_t *ports);
int n3_message_build(const n3_ports_t *ports, const n3_header_t *header, const uint8_t *codes, uint8_t *out,
                     size_t out_len, size_t *written);

/* Checks a message as a receiver must and reads its header. */
int n3_message_check(const uint8_t *message, size_t len, n3_header_t *header);

/* The codes of the port sections of a checked message, in the order sent. */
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
/* The period assumed for senders whose card was not heard yet (arithmetic.md, section 15): the listener's own
 * heartbeat period, by default. A card's period replaces it. */
void n3_liveness_expect(n3_liveness_t *senders, size_t count, uint16_t period_ms);
void n3_liveness_heard(n3_liveness_t *sender, uint32_t now, uint8_t period_tenths);
int n3_liveness_suspected(const n3_liveness_t *sender, uint32_t now);
int n3_liveness_link_alarm(const n3_liveness_t *senders, size_t count, size_t index, uint32_t now);

/* --- the Rhythm Machine: a device's sense of time (arithmetic.md, section 16c) ------------------------------------ */

#define N3_CARD_BYTES 16
#define N3_CARD_PERIOD 12 /* the byte of the heartbeat period, in a node card and in a reader card */
#define N3_MAX_HOSTED 13  /* senders on one device: what one heartbeat in a 250-byte frame carries */
#define N3_ENTRY_BYTES (2 + N3_CARD_BYTES)
#define N3_HEARTBEAT_BYTES(n) (N3_HEADER_BYTES + 1 + N3_ENTRY_BYTES * (n)) /* protocol.md, section 5 */

/* A tick's now, from the device's Rhythm Machine (arithmetic.md, 16j): the tick t, the place in the day (after the
 * night), 1 when the night is due before this tick's parts, 1 when the tick before was skipped. A part on its own is
 * given one by its caller, t from 0 a tick. */
typedef struct {
    uint32_t tick, day;
    uint8_t night, skipped;
} n3_now_t;

/* A sender's own counts: the ticks lived (t + 1 of its last tick: uptime), its sequence number, and the messages its
 * card counts. */
typedef struct {
    uint32_t ticks;
    uint16_t sequence, sent;
} n3_counters_t;

uint16_t n3_counters_at(n3_counters_t *counters, const n3_now_t *now); /* starts a tick; returns its trace id */
uint16_t n3_counters_transmitted(n3_counters_t *counters, int counted); /* returns the sequence number to use */

/* A device hosts nodes and readers on one tick. Its pacemaker keeps a silent count per hosted sender and sends one
 * heartbeat for all of them. The application runs a device's tick as: n3_rhythm_tick; every node's n3_node_step in
 * ascending sender id; every reader's n3_reader_step (with what the nodes sent this tick); n3_rhythm_transmitted
 * for each sender that sent something (or published between ticks); n3_rhythm_end_tick, and when it says so
 * n3_rhythm_heartbeat with every hosted sender's card. */
typedef struct {
    uint32_t ticks, missed; /* the device's ticks, skipped ones included; the ticks it skipped */
    uint32_t day_ticks, day, nights; /* the day's length (0: no day), the place in it, the nights run */
    uint16_t sequence, trace;
    uint8_t skipped;
    uint8_t device_id, heartbeat_ticks, period_tenths, count;
    uint8_t ids[N3_MAX_HOSTED], types[N3_MAX_HOSTED], silent[N3_MAX_HOSTED], spoke[N3_MAX_HOSTED];
} n3_rhythm_t;

/* ids: the hosted senders in ascending order, none equal to the device's; types: their sender types. heartbeat_ticks and
 * period_tenths: the device's, from the quickest sender it hosts; day_ticks: the day's length, 0 for none.
 * N3_ERR_ARGUMENT when any of that does not hold. */
int n3_rhythm_start(n3_rhythm_t *rhythm, uint8_t device_id, uint8_t heartbeat_ticks, uint8_t period_tenths,
                    const uint8_t *ids, const uint8_t *types, size_t count, uint32_t day_ticks);
int n3_rhythm_tick(n3_rhythm_t *rhythm, n3_now_t *now); /* starts a device tick: its now (16j) */
int n3_rhythm_transmitted(n3_rhythm_t *rhythm, uint8_t sender_id); /* N3_ERR_MISSING if the device does not host it */
int n3_rhythm_end_tick(n3_rhythm_t *rhythm); /* 1 when a heartbeat is due, else 0 */
/* n ticks were skipped (arithmetic.md, 16d and 16j): t, the place in the day, every silent count and the count of
 * missed ticks advance by n; no sender ticks. 1 when a heartbeat is due (send it at the next tick), else 0. */
int n3_rhythm_missed(n3_rhythm_t *rhythm, uint32_t n);
/* The heartbeat: `cards` holds the hosted senders' cards one after the other (N3_CARD_BYTES each, in the order of
 * n3_rhythm_start). */
int n3_rhythm_heartbeat(n3_rhythm_t *rhythm, const uint8_t *cards, uint8_t *out, size_t out_len, size_t *written);
/* Checks a heartbeat as a receiver must; its entries (sender id, sender type, card) follow at 9 + 18 k. */
int n3_heartbeat_check(const uint8_t *message, size_t len, n3_header_t *header, uint8_t *count);

/* --- a node and its tick (arithmetic.md, section 16) --------------------------------------------------------------- */

#define N3_FLAG_NOVELTY 1
#define N3_FLAG_PEER 2
#define N3_FLAG_CROSS 4
#define N3_FLAG_CALIBRATING 32
#define N3_FLAG_STUCK 64 /* the input stayed identical, not resting, for the stuck ticks (arithmetic.md, 12b) */
#define N3_FLAG_FRONT 128 /* the front in use failed a step (front.md, 4); cleared when the node changes front */
#define N3_ALARM_NOVELTY 0
#define N3_ALARM_PEER 1
#define N3_ALARM_CROSS 2
#define N3_VALID_PEER 1
#define N3_VALID_CROSS 2

/* A node as its bundle describes it: constant. */
typedef struct {
    n3_front_t front;
    n3_ports_t ports;
    n3_novelty_t novelty;
    n3_projection_t own, partner;
    n3_receiver_t peers;
    n3_alarm_params_t alarms[3];
    n3_calibration_t calibration;
    uint16_t gain[N3_MAX_UNITS]; /* the node's own table, derived from its calibration */
    int16_t offset[N3_MAX_UNITS];
    uint32_t change_threshold, scratch_bytes; /* scratch: the state after the step, then the front's own (front.md, 6) */
    uint16_t units, front_version;
    uint16_t stuck_ticks;          /* identical input ticks that mean stuck; 0 = heartbeat_ticks (arithmetic.md, 12b) */
    uint8_t rest_low, rest_high;   /* the input bytes at which the sensor rests; none when rest_low > rest_high */
    uint8_t sender_id, node_type, heartbeat_ticks, period_tenths;
    uint8_t has_peers, has_projections;
    uint8_t kept_slot[N3_MAX_SENDERS]; /* listening sender index -> its kept-message slot, or N3_NOT_KEPT */
} n3_node_t;

/* A node's memory between ticks (about 4 KB and N3_MAX_FRONT_STATE bytes, plus 254 bytes per kept message). */
typedef struct {
    n3_counters_t counters;
    uint32_t muted;
    uint8_t started, has_prev;
    uint8_t front_fault; /* the front in use failed a step (N3_FLAG_FRONT) */
    uint8_t in_tick;   /* sensed, not yet finished: the tick in its three calls */
    uint32_t mark;     /* set by n3_node_start: a state that was never started, or was overwritten, is refused */
    uint16_t repeats;    /* ticks the input has repeated exactly */
    uint32_t input_hash;
    n3_alarm_t alarms[3];
    int16_t z[N3_MAX_UNITS], z_prev[N3_MAX_UNITS], z_sent[N3_MAX_UNITS], partner_z[N3_MAX_UNITS];
    uint8_t codes[N3_MAX_UNITS];
    uint8_t kept[N3_MAX_KEPT][N3_RADIO_FRAME_BYTES]; /* each sender's last ports message (arithmetic.md, 12) */
    uint8_t kept_len[N3_MAX_KEPT];
    uint32_t heard_at[N3_MAX_KEPT];                  /* the tick counter when that sender was last heard */
    int32_t features[2 * N3_MAX_UNITS];
    uint8_t front_state[N3_MAX_FRONT_STATE]; /* the front's own (front.md, 6): fresh when the node starts */
} n3_node_state_t;

/* What one tick did. */
typedef struct {
    uint8_t sent;  /* 0 or N3_KIND_PORTS: heartbeats are the device's */
    uint8_t valid; /* N3_VALID_*: which listening scores have a value this tick */
    uint8_t fired; /* a bit per alarm (1 << N3_ALARM_*) that fired this tick */
    uint32_t novelty, peer_deviation, cross_distance;
    uint8_t card[N3_CARD_BYTES];
} n3_report_t;

/* Every function checks its arguments: a NULL pointer it needs gives N3_ERR_ARGUMENT (or nothing, for those that return
 * nothing), and a state that n3_node_start did not prepare gives N3_ERR_STATE. A refused call changes nothing. */
int n3_node_open(n3_node_t *node, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins);
void n3_node_start(const n3_node_t *node, n3_node_state_t *state);

/* One tick: `input` is the sensor frame; `heard` the messages that arrived since the last tick (any bytes: they
 * are checked). `scratch` holds node->scratch_bytes. A ports message, if the node sends one, is written to `out` (at
 * most n3_message_size bytes) and *written is its length, else 0. A node decides nothing and sends no heartbeat:
 * deciding is a reader's job, keeping time the device's. */
int n3_node_step(const n3_node_t *node, n3_node_state_t *state, const n3_now_t *now, const uint8_t *input, const uint8_t *const *heard,
                 const size_t *heard_len, size_t n_heard, uint8_t *scratch, size_t scratch_len, uint8_t *out,
                 size_t out_len, size_t *written, n3_report_t *report);

/* The same tick in three calls, for a device whose nodes hear each other within the tick: n3_node_sense (steps 1 to
 * 3, and the ports message it sends), n3_node_listen (step 4, on what was heard, which may include its neighbours'
 * messages of this tick), n3_node_finish (step 6: the card in the report). Each, out of that order, is refused with
 * N3_ERR_STATE and changes nothing; so is n3_node_step while a tick is open. */
int n3_node_sense(const n3_node_t *node, n3_node_state_t *state, const n3_now_t *now, const uint8_t *input, uint8_t *scratch,
                  size_t scratch_len, uint8_t *out, size_t out_len, size_t *written, n3_report_t *report);
int n3_node_listen(const n3_node_t *node, n3_node_state_t *state, const uint8_t *const *heard, const size_t *heard_len,
                   size_t n_heard, n3_report_t *report);
int n3_node_finish(const n3_node_t *node, n3_node_state_t *state, n3_report_t *report);

void n3_node_card(const n3_node_t *node, const n3_node_state_t *state, uint8_t card[N3_CARD_BYTES]);

/* Maintenance (arithmetic.md, section 13): mute quarantines a sender the node listens to and unmute takes it back
 * (N3_ERR_MISSING for a sender it does not listen to); recalibrate makes every alarm calibrate again on site. */
int n3_node_mute(const n3_node_t *node, n3_node_state_t *state, uint8_t sender_id);
int n3_node_unmute(const n3_node_t *node, n3_node_state_t *state, uint8_t sender_id);
void n3_node_recalibrate(const n3_node_t *node, n3_node_state_t *state);

/* Fragment k of the node's calibration update (n3_calibration_fragments(&node->calibration) of them). Each one is a
 * transmission: it takes a sequence number; tell the device's Rhythm Machine (n3_rhythm_transmitted). */
int n3_node_publish(const n3_node_t *node, n3_node_state_t *state, uint8_t k, uint8_t *out, size_t out_len,
                    size_t *written);

/* --- a reader and its tick (arithmetic.md, section 16b) --------------------------------------------------------- */

#define N3_DECISION_BYTES (N3_HEADER_BYTES + N3_CARD_BYTES) /* protocol.md, section 6 */
#define N3_NO_DECISION 255
#define N3_ROLE_ACTIVE 1
#define N3_MAX_KNOWN_READERS 4 /* known readers of the task: the first four it learns of */
#ifndef N3_MAX_READER_FEATURES
#define N3_MAX_READER_FEATURES 64 /* features a reader that learns reads (arithmetic.md, 16e) */
#endif
#ifndef N3_MAX_READER_WEIGHTS
#define N3_MAX_READER_WEIGHTS 256 /* its features x classes */
#endif
#ifndef N3_MAX_NATURAL_CLASSES
#define N3_MAX_NATURAL_CLASSES 4 /* classes a natural reader keeps statistics for (arithmetic.md, 16f) */
#endif
#define N3_LEARN_CORRECTIONS 0 /* LEARNING's kind (bundle.md, 15): a step on each mistake (arithmetic.md, 16e) */
#define N3_LEARN_NATURAL 1     /* a refit from kept statistics (16f) */
#define N3_LEARN_ACTS 2        /* an output that acts (16l) */
#define N3_NATURAL_D (N3_MAX_READER_FEATURES + 1)                /* a row: the bias input, then the features */
#define N3_NATURAL_PAIRS (N3_NATURAL_D * (N3_NATURAL_D + 1) / 2) /* a symmetric matrix, by its upper triangle */

/* What a reader that acts gives (ACT, bundle.md 18): a value within [low, high], the safe value, the most it moves a
 * tick (0: no limit) and how far a side moves it (0: no side source), in the output's unit. */
typedef struct {
    int32_t low, high, safe;
    uint32_t slew, side_step;
} n3_act_spec_t;

/* A reader as its bundle describes it (RECEIVER with classes, RESOLVER, and LEARNING when it learns): constant. */
typedef struct {
    n3_receiver_t receiver;
    uint8_t sender_id, task, heartbeat_ticks, period_tenths;
    uint8_t learns, rebase_shift; /* LEARNING (bundle.md, 15): the readout learns from corrections; 0: not rebased */
    uint8_t kind;                 /* N3_LEARN_CORRECTIONS or N3_LEARN_NATURAL */
    uint16_t step;                /* in 1/256 of the error a correction removes; 0 for natural */
    uint16_t confirm;             /* in 1/256 of the error a confirmation removes (decision 64); 0 for natural */
    n3_act_spec_t act;            /* a reader that acts (N3_LEARN_ACTS): its ACT section */
} n3_reader_t;

/* A reader's memory between ticks (about 4 KB, plus 254 bytes per sender it listens to). */
typedef struct {
    uint32_t mark;
    n3_counters_t counters;
    uint32_t muted; /* a bit per sender, by position in the RECEIVER section */
    uint8_t kept[N3_MAX_KEPT][N3_RADIO_FRAME_BYTES]; /* each sender's last ports message */
    uint8_t kept_len[N3_MAX_KEPT];
    uint32_t heard_at[N3_MAX_KEPT]; /* the tick counter when that sender was last heard; 0 = never */
    uint8_t known_id[N3_MAX_KNOWN_READERS];
    uint32_t known_at[N3_MAX_KNOWN_READERS];
    uint8_t n_known, active, has_announced, announced, decision, used;
    int32_t features[2 * N3_MAX_UNITS];
    /* a reader's (arithmetic.md, 16e): its readout, rebasing statistics and the input of its last decision */
    int32_t weights[N3_MAX_READER_WEIGHTS], bias[N3_MAX_CLASSES];
    int32_t mean[N3_MAX_READER_FEATURES], deviation[N3_MAX_READER_FEATURES];
    int16_t input[N3_MAX_READER_FEATURES];
    uint8_t rebase_started;
} n3_reader_state_t;

/* What one tick did. */
typedef struct {
    uint8_t decision; /* N3_NO_DECISION when no kept message qualified */
    uint8_t role;     /* N3_ROLE_ACTIVE, or 0 on standby */
    uint8_t used;     /* senders pooled in the decision */
    uint8_t sent;     /* 0 or N3_KIND_DECISION */
    uint8_t card[N3_CARD_BYTES];
} n3_reader_report_t;

/* As for a node: arguments are checked, a state n3_reader_start did not prepare gives N3_ERR_STATE, and a refused call
 * changes nothing. A reader listens to at most N3_MAX_KEPT senders (N3_ERR_UNSUPPORTED otherwise). */
int n3_reader_open(n3_reader_t *reader, const uint8_t *bundle, size_t len);
void n3_reader_start(const n3_reader_t *reader, n3_reader_state_t *state);

/* One tick on the messages heard since the last one, its device's nodes' messages of this tick included. A decision
 * message, when one is due, is written to `out` (N3_DECISION_BYTES) and *written is its length, else 0. */
int n3_reader_step(const n3_reader_t *reader, n3_reader_state_t *state, const n3_now_t *now, const uint8_t *const *heard,
                     const size_t *heard_len, size_t n_heard, uint8_t *out, size_t out_len, size_t *written,
                     n3_reader_report_t *report);
int n3_reader_mute(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t sender_id);
int n3_reader_unmute(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t sender_id);
/* A correction (arithmetic.md, 16e): `right` is the class the last decision should have been. Returns 1 when it changed
 * the readout (a mistake, or a confirmation where the reader has a confirm step), 0 when not; N3_ERR_MISSING for a
 * reader that does not learn, N3_ERR_ARGUMENT for a class it does not have. n3_reader_wrong is a press saying "wrong" to an output of two classes. */
int n3_reader_correct(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t right);
int n3_reader_wrong(const n3_reader_t *reader, n3_reader_state_t *state);
/* A reset (arithmetic.md, 16e): scale the readout by 1/day, so the past weighs one day of presses (decisions 45
 * and 52). Returns 1; day must be a whole number of presses per day, at least 1. A natural reader is reset with its
 * statistics: n3_natural_reset. */
int n3_reader_reset(const n3_reader_t *reader, n3_reader_state_t *state, uint32_t day);
/* A forget (arithmetic.md, 16e): the readout its bundle gave it, as at the start. Returns 1; N3_ERR_MISSING for a
 * reader that does not learn. A natural reader's statistics are emptied apart: n3_natural_start. */
int n3_reader_forget(const n3_reader_t *reader, n3_reader_state_t *state);

/* --- natural: a reader refitted from the statistics it keeps (arithmetic.md, 16f) ------------------------------- */

/* What a natural reader keeps across nights (the device's kept bytes): per class its count, and the sum and gram (by
 * its upper triangle) of its rows [X_BIAS, input]; even until a reset. About 17.7 KB a class at 64 features. */
typedef struct {
    uint32_t mark;
    uint8_t counted, n_classes;
    uint16_t d;
    uint32_t count[N3_MAX_NATURAL_CLASSES];
    int64_t sum[N3_MAX_NATURAL_CLASSES][N3_NATURAL_D];
    int64_t gram[N3_MAX_NATURAL_CLASSES][N3_NATURAL_PAIRS];
} n3_natural_t;

/* A refit's scratch, kept by no one between refits (about 27 KB at 64 features). */
typedef struct {
    int64_t a[N3_NATURAL_PAIRS];
    int32_t l[N3_NATURAL_PAIRS]; /* L below the diagonal, in Q20 */
    int64_t pivot[N3_NATURAL_D], v[N3_NATURAL_D], z[N3_NATURAL_D], w[N3_NATURAL_D];
    int64_t share[N3_MAX_NATURAL_CLASSES];
    int32_t weights[N3_MAX_READER_WEIGHTS], bias[N3_MAX_NATURAL_CLASSES]; /* the refit, before it is taken */
    uint8_t heard[N3_NATURAL_D]; /* per row entry: 0 for a feature of a group whose every sender is muted */
} n3_natural_work_t;

/* Empty statistics for a natural reader (nothing when either is NULL or the reader is not natural). */
void n3_natural_start(const n3_reader_t *reader, n3_natural_t *natural);
/* Whether kept statistics can be this reader's (arithmetic.md, 16i): N3_OK when they are of its shape and within what
 * folds and resets give; N3_ERR_STATE otherwise, N3_ERR_MISSING for a reader that is not natural. */
int n3_natural_check(const n3_reader_t *reader, const n3_natural_t *natural);
/* A correction to a natural reader: folds the last decision's input into class `right` and refits at once. Returns 1
 * when it changed the statistics (only a mistake does), 0 when not; N3_ERR_MISSING for a reader that is not natural,
 * N3_ERR_STATE for statistics n3_natural_start did not prepare for it, N3_ERR_ARGUMENT for a class it does not have.
 * n3_reader_correct and n3_reader_wrong refuse a natural reader (N3_ERR_MISSING): it needs its statistics. */
int n3_natural_correct(const n3_reader_t *reader, n3_reader_state_t *state, n3_natural_t *natural,
                      n3_natural_work_t *work, uint8_t right);
int n3_natural_wrong(const n3_reader_t *reader, n3_reader_state_t *state, n3_natural_t *natural,
                    n3_natural_work_t *work);
/* The night's refit: 1 when the readout was refitted, 0 when no class has rows or a bound did not hold (kept). */
int n3_natural_night(const n3_reader_t *reader, n3_reader_state_t *state, const n3_natural_t *natural,
                    n3_natural_work_t *work);
/* A reset (arithmetic.md, 16f): scale every class's statistics by 1/day, make the weighing counted and refit at
 * once (decisions 45 and 52). Returns 1; day must be a whole number of presses per day, at least 1. */
int n3_natural_reset(const n3_reader_t *reader, n3_reader_state_t *state, n3_natural_t *natural,
                    n3_natural_work_t *work, uint32_t day);
void n3_reader_card(const n3_reader_t *reader, const n3_reader_state_t *state, uint8_t card[N3_CARD_BYTES]);

/* --- a reader that acts (arithmetic.md, 16l) --------------------------------------------------------------------- */

#define N3_PHASE_TEACHING 0
#define N3_PHASE_ACTING 1

/* Its rows, kept across nights and restarts (the device's kept bytes): over [X_BIAS, input] and a target, the count,
 * the sum, the gram (by its upper triangle) and the products with the target. */
typedef struct {
    uint32_t mark;
    uint16_t d, reserved;
    uint32_t count;
    int64_t sum[N3_NATURAL_D], cross[N3_NATURAL_D];
    int64_t gram[N3_NATURAL_PAIRS];
} n3_rows_t;

/* What 16l keeps between ticks beside the reader's state: the phase, the readout's bias and its last refit, the gate's
 * running statistics and reference, a reference's sums, the side's trace, the last tick's value and target. The
 * readout's weights are the reader state's. */
typedef struct {
    uint32_t mark;
    uint8_t phase, reference_set, reference_day, usable, gate_open, has_target;
    uint8_t group_input[N3_MAX_GROUPS]; /* the input each group of the reader hears, for the gate */
    int32_t value, target;
    int64_t bias, bias_fit;
    int32_t weights_fit[N3_MAX_READER_FEATURES];
    int32_t mean[N3_MAX_READER_FEATURES];
    int64_t square[N3_MAX_READER_FEATURES];
    uint32_t running;
    int32_t reference_mean[N3_MAX_READER_FEATURES], reference_deviation[N3_MAX_READER_FEATURES];
    int64_t sum_f[N3_MAX_READER_FEATURES], sum_ff[N3_MAX_READER_FEATURES];
    uint32_t reference_ticks, reference_left;
    int32_t trace[N3_MAX_READER_FEATURES];
} n3_acting_t;

/* What one acting tick did (16l, "In the report"). */
typedef struct {
    int32_t value;
    uint8_t phase, gate_open, usable;
} n3_acting_report_t;

/* Teaching, at the safe value, with no rows; `group_input` gives each group's input (NULL: each group its own). Nothing
 * when an argument is NULL or the reader does not act. */
void n3_acting_start(const n3_reader_t *reader, n3_acting_t *acting, const uint8_t *group_input);
void n3_rows_start(const n3_reader_t *reader, n3_rows_t *rows);
/* Whether kept rows can be this reader's (16l, "Across restarts"): N3_OK, N3_ERR_STATE, or N3_ERR_MISSING for a reader
 * that does not act. */
int n3_rows_check(const n3_reader_t *reader, const n3_rows_t *rows);
/* The tick's value, after n3_reader_step on the same state (16l): its input, the gate, the value, the trace. */
int n3_acting_tick(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting,
                   n3_acting_report_t *report);
/* A target for the last tick's input: kept as a row and, while acting, taken at once. 1 when it was kept, 0 when the
 * last tick heard nothing usable; N3_ERR_ARGUMENT for a value outside the range. */
int n3_acting_target(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, n3_rows_t *rows,
                     int32_t target);
/* A side (+1: it erred high, -1: low): 1 when it moved the readout, 0 while teaching; N3_ERR_MISSING without a side
 * step. */
int n3_acting_side(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, int side);
/* Ends the teaching: the refit, the gate's reference, acting. N3_ERR_STATE while acting, with no rows, or when the refit
 * is refused, and then nothing changes. */
int n3_acting_taught(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, const n3_rows_t *rows,
                     n3_natural_work_t *work);
/* A reference day: the gate's reference taken again over the next `day` ticks (a copy on another unit).
 * N3_ERR_STATE while teaching. */
int n3_acting_reference(const n3_reader_t *reader, n3_acting_t *acting, uint32_t day);
/* A take-up (a mute or an unmute): the refit on what is heard, keeping what was learnt at once. 1 when refitted. */
int n3_acting_refit(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, const n3_rows_t *rows,
                    n3_natural_work_t *work);

/* --- health on the device: the nightly score, the report and the mute (arithmetic.md, 16g) ---------------------- */

#ifndef N3_MAX_HEALTH_NODES
#define N3_MAX_HEALTH_NODES 4 /* nodes a device's health scores */
#endif
#ifndef N3_MAX_HEALTH_UNITS
#define N3_MAX_HEALTH_UNITS 8 /* units of one of them */
#endif
#ifndef N3_MAX_HEALTH_OTHERS
#define N3_MAX_HEALTH_OTHERS 24 /* units of its others: its mates and relations (16g allows 64) */
#endif
#ifndef N3_MAX_COMMISSIONING
#define N3_MAX_COMMISSIONING 32 /* nights of commissioning */
#endif
#define N3_HEALTH_OWN_PAIRS (N3_MAX_HEALTH_UNITS * (N3_MAX_HEALTH_UNITS + 1) / 2)
#define N3_HEALTH_OTHERS_PAIRS (N3_MAX_HEALTH_OTHERS * (N3_MAX_HEALTH_OTHERS + 1) / 2)
#define N3_HEALTH_NONE (-1)       /* a report's value that is not known: no score, no baseline */
#define N3_HEALTH_FLAGGED 1       /* a report line's flags */
#define N3_HEALTH_DAMAGED 2
#define N3_HEALTH_MUTED 4         /* after the night */
#define N3_HEALTH_NAMED 8         /* its input was named tonight */
#define N3_HEALTH_MUTED_TONIGHT 16
#define N3_HEALTH_UNMUTED_TONIGHT 32

/* One half of a node's day: y its code, p its code the tick before, o its others' codes; symmetric sums by their upper
 * triangle. */
typedef struct {
    uint32_t n;
    int64_t sy[N3_MAX_HEALTH_UNITS], syy;
    int64_t sp[N3_MAX_HEALTH_UNITS], spp[N3_HEALTH_OWN_PAIRS], spy[N3_MAX_HEALTH_UNITS * N3_MAX_HEALTH_UNITS];
    int64_t so[N3_MAX_HEALTH_OTHERS], soo[N3_HEALTH_OTHERS_PAIRS], soy[N3_MAX_HEALTH_OTHERS * N3_MAX_HEALTH_UNITS];
} n3_health_half_t;

typedef struct {
    uint8_t sender, input, units, n_others, others[N3_MAX_HEALTH_NODES]; /* others: node indices, in id order */
    uint8_t others_units, muted, good_nights, has_last, has_baseline, n_commissioned;
    int32_t last_worth, baseline, commissioned[N3_MAX_COMMISSIONING];
    int16_t prev[N3_MAX_HEALTH_UNITS];
    n3_health_half_t half[2]; /* fit, score */
} n3_health_node_t;

/* A device's health between ticks and across nights (about 10 KB a node at the default limits). */
typedef struct {
    uint32_t mark, day_ticks, nights, commissioning;
    uint8_t n_nodes, has_prev;
    n3_health_node_t nodes[N3_MAX_HEALTH_NODES];
} n3_health_t;

/* A night's scratch, kept by no one between nights. */
typedef struct {
    int64_t a[N3_HEALTH_OTHERS_PAIRS], pivot[N3_MAX_HEALTH_OTHERS], v[N3_MAX_HEALTH_OTHERS];
    int32_t l[N3_HEALTH_OTHERS_PAIRS]; /* L below the diagonal, in Q20 */
    int64_t mx[N3_MAX_HEALTH_OTHERS], ex[N3_MAX_HEALTH_OTHERS], my[N3_MAX_HEALTH_UNITS], ey[N3_MAX_HEALTH_UNITS];
    int64_t w[N3_MAX_HEALTH_OTHERS * N3_MAX_HEALTH_UNITS]; /* the forward solve, then W in Q16 */
    uint8_t damaged[N3_MAX_HEALTH_NODES];
} n3_health_work_t;

typedef struct {
    uint8_t sender, input, flags;                     /* flags: N3_HEALTH_FLAGGED ... */
    int32_t worth, inward, between, baseline, severity; /* Q16 (severity 0-255); N3_HEALTH_NONE when not known */
} n3_health_line_t;

typedef struct {
    uint8_t n_nodes;
    n3_health_line_t nodes[N3_MAX_HEALTH_NODES]; /* in sender-id order */
} n3_health_report_t;

/* Health for the nodes a device hosts: their sender ids (ascending), the input (sensor) each reads and its units; the
 * day's ticks (at least 2) and the nights of commissioning. N3_ERR_ARGUMENT for NULL, no node, ids not ascending, a
 * node of no units or a day under 2 ticks; N3_ERR_UNSUPPORTED beyond the limits above. */
int n3_health_start(n3_health_t *health, uint8_t n_nodes, const uint8_t *senders, const uint8_t *inputs,
                    const uint8_t *units, uint32_t day_ticks, uint32_t commissioning_nights);
/* One tick: codes[k], node k's z (its units), at `now` (its place in the day, whether the tick before was skipped);
 * N3_ERR_ARGUMENT, with nothing changed, for a code beyond ±511. */
int n3_health_observe(n3_health_t *health, const int16_t *const *codes, const n3_now_t *now);
/* The night: scores, flags, mutes and reinstates; the next day starts. The device then mutes and unmutes the senders
 * flagged N3_HEALTH_MUTED_TONIGHT and N3_HEALTH_UNMUTED_TONIGHT in its readers, and refits its natural readers. */
int n3_health_night(n3_health_t *health, n3_health_work_t *work, n3_health_report_t *report);

/* --- a node's sampler (bundle.md, 16; arithmetic.md, 16h) -------------------------------------------------------- */

typedef struct {
    int32_t low;
    uint32_t count;
    const uint8_t *table; /* count bytes, in the bundle */
} n3_sampler_t;

/* A node bundle's SAMPLER section: N3_ERR_MISSING without one, N3_ERR_BUNDLE for a damaged one or one beside a front
 * that does not read 1 x 1 x 1 bytes. */
int n3_sampler_open(n3_sampler_t *sampler, const uint8_t *bundle, size_t len);
/* The front's input byte for a reading, the reading clamped to the table's range; 0 for NULL. */
uint8_t n3_sample(const n3_sampler_t *sampler, int32_t reading);

/* --- the device loop (bundle.md, 17; arithmetic.md, 16h) --------------------------------------------------------- */

#ifndef N3_DEVICE_MAX_NODES
#define N3_DEVICE_MAX_NODES 4
#endif
#ifndef N3_DEVICE_MAX_READERS
#define N3_DEVICE_MAX_READERS 4
#endif
#ifndef N3_DEVICE_MAX_NATURAL
#define N3_DEVICE_MAX_NATURAL 2 /* natural readers whose statistics n3_device_kept_t holds */
#endif
#ifndef N3_DEVICE_MAX_ACTING
#define N3_DEVICE_MAX_ACTING 1 /* readers that act whose rows n3_device_kept_t holds (arithmetic.md, 16l) */
#endif
#ifndef N3_DEVICE_SCRATCH
#define N3_DEVICE_SCRATCH 4096 /* the largest scratch a node of the device may need */
#endif
#ifndef N3_DEVICE_MAX_NAMES
#define N3_DEVICE_MAX_NAMES 16 /* inputs, outputs and feedback sources, each */
#endif
#define N3_DEVICE_NAME_BYTES 32
#define N3_DEVICE_SLOTS (N3_DEVICE_MAX_NODES + N3_DEVICE_MAX_READERS + 1) /* what a tick sends: nodes, readers, beat */

typedef int32_t (*n3_read_t)(void *context);              /* an input's reading */
typedef void (*n3_act_t)(void *context, int32_t value); /* an output's new decision, or an acting output's value */

#define N3_DEVICE_FINGERPRINT 4
#define N3_DEVICE_SAVE_HEAD (8 + N3_DEVICE_FINGERPRINT)
/* a reader's block, or one that acts (16l: 4 + 16 x features + 16 bytes), whichever is larger, at most */
#define N3_DEVICE_SAVE_READER (4 * (N3_MAX_READER_WEIGHTS + N3_MAX_CLASSES + 4 * N3_MAX_READER_FEATURES) + 24)
/* The most n3_device_save writes (arithmetic.md, 16i). */
#define N3_DEVICE_SAVE_MAX (N3_DEVICE_SAVE_HEAD + N3_DEVICE_MAX_READERS * N3_DEVICE_SAVE_READER)
#define N3_DEVICE_DAYS_HEAD (16 + N3_DEVICE_FINGERPRINT)
#define N3_DEVICE_DAYS_NODE(nights) (16 + 4 * (nights)) /* a node's record, with its nights of commissioning */
/* A snapshot (arithmetic.md, 16i): its head, a natural reader's and a reader that acts's statistics at most, and the
 * most n3_device_snapshot writes. */
#define N3_DEVICE_SNAPSHOT_HEAD 24
#define N3_DEVICE_SNAPSHOT_NATURAL (4 + N3_MAX_NATURAL_CLASSES * (4 + 8 * (N3_NATURAL_D + N3_NATURAL_PAIRS)))
#define N3_DEVICE_SNAPSHOT_ROWS (8 + 8 * (2 * N3_NATURAL_D + N3_NATURAL_PAIRS))
#define N3_DEVICE_SNAPSHOT_MAX                                                                                      \
    (N3_DEVICE_SNAPSHOT_HEAD + N3_DEVICE_SAVE_MAX + N3_DEVICE_MAX_NATURAL * N3_DEVICE_SNAPSHOT_NATURAL +           \
     N3_DEVICE_MAX_ACTING * N3_DEVICE_SNAPSHOT_ROWS + N3_DIGEST_BYTES)
/* The most n3_device_save_days writes (arithmetic.md, 16k). */
#define N3_DEVICE_DAYS_MAX (N3_DEVICE_DAYS_HEAD + N3_MAX_HEALTH_NODES * N3_DEVICE_DAYS_NODE(N3_MAX_COMMISSIONING))

/* What a device keeps across nights and restarts (its kept bytes, decision 36; arithmetic.md, 16i): its mark, their
 * length and its bundle's fingerprint, set when it opens, and each natural reader's statistics; then a refit's work
 * area. The caller places it (PSRAM, flash-backed RAM) and keeps its first N3_DEVICE_KEPT_BYTES bytes across restarts;
 * NULL for a device without natural readers. */
typedef struct {
    uint32_t mark, size;
    uint8_t fingerprint[N3_DEVICE_FINGERPRINT], reserved[4];
    n3_natural_t natural[N3_DEVICE_MAX_NATURAL];
    n3_rows_t rows[N3_DEVICE_MAX_ACTING]; /* each reader that acts (16l) */
    n3_natural_work_t work;                /* scratch: not kept */
} n3_device_kept_t;
#define N3_DEVICE_KEPT_BYTES offsetof(n3_device_kept_t, work)

/* A device and its loop's state, opened from a device bundle that must outlive it. */
typedef struct {
    uint32_t mark;
    uint8_t device_id, n_nodes, n_readers, n_inputs, n_outputs, n_feedback, commissioning, now;
    uint8_t resumed; /* a bit per reader, in the device's order, whose kept statistics it took back when it opened */
    uint32_t tick_us, day_ticks;
    const uint8_t *names; /* the DEVICE section's inputs, outputs and feedback entries, in the bundle */
    n3_node_t nodes[N3_DEVICE_MAX_NODES];
    n3_node_state_t node_states[N3_DEVICE_MAX_NODES];
    n3_sampler_t samplers[N3_DEVICE_MAX_NODES];
    uint8_t node_input[N3_DEVICE_MAX_NODES], node_part[N3_DEVICE_MAX_NODES];
    n3_reader_t readers[N3_DEVICE_MAX_READERS];
    n3_reader_state_t reader_states[N3_DEVICE_MAX_READERS];
    uint8_t reader_part[N3_DEVICE_MAX_READERS], reader_kept[N3_DEVICE_MAX_READERS]; /* 255: not natural */
    uint8_t reader_acting[N3_DEVICE_MAX_READERS];                                    /* 255: does not act */
    n3_acting_t acting[N3_DEVICE_MAX_ACTING];
    uint8_t output_reader[N3_DEVICE_MAX_NAMES], feedback_output[N3_DEVICE_MAX_NAMES], shown[N3_DEVICE_MAX_NAMES];
    uint8_t feedback_class[N3_DEVICE_MAX_NAMES]; /* what a press names: 0 "wrong", c + 1 class c (bundle.md, 17) */
    uint8_t feedback_kind[N3_DEVICE_MAX_NAMES];  /* N3_FEEDBACK_PRESS, _TARGET or _SIDE */
    n3_read_t read[N3_DEVICE_MAX_NAMES];
    void *read_context[N3_DEVICE_MAX_NAMES];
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
    n3_rhythm_t rhythm;
    n3_health_t health;
    n3_health_work_t health_work;
    n3_device_kept_t *kept;
    uint8_t scratch[N3_DEVICE_SCRATCH];
    uint8_t sent[2][N3_DEVICE_SLOTS][N3_RADIO_FRAME_BYTES]; /* this tick's and the tick before's, by `now` */
    size_t sent_len[2][N3_DEVICE_SLOTS];
} n3_device_t;

/* What one tick of the loop did. */
typedef struct {
    uint16_t presses;  /* a bit per feedback source taken before the tick */
    uint16_t learnt;   /* a bit per feedback source whose press changed the readout (a mistake) */
    uint16_t resets;   /* a bit per feedback source whose reset was taken before the tick */
    uint16_t forgets;  /* a bit per feedback source whose forget was taken before the tick */
    uint8_t night;     /* 1 when a night ran before the tick; `health` holds its report on a device with health */
    uint8_t n_nodes, n_readers, n_frames;
    uint8_t decisions[N3_DEVICE_MAX_NAMES]; /* per output, its reader's decision this tick (N3_NO_DECISION: none) */
    uint16_t targets, sides;                /* a bit per feedback source whose target (kept as a row) or side was taken */
    uint16_t taught, referenced;            /* a bit per output whose taught or reference day was taken */
    n3_acting_report_t acting[N3_DEVICE_MAX_NAMES]; /* per output that acts, its tick (16l); zero for the others */
    n3_report_t nodes[N3_DEVICE_MAX_NODES];             /* in ascending sender id */
    n3_reader_report_t readers[N3_DEVICE_MAX_READERS]; /* in ascending sender id */
    int node_status[N3_DEVICE_MAX_NODES], reader_status[N3_DEVICE_MAX_READERS]; /* a refused tick's error, else 0 */
    n3_health_report_t health;
    const uint8_t *frames[N3_DEVICE_SLOTS]; /* what the device sent, in order: nodes, readers, the heartbeat */
    size_t frame_len[N3_DEVICE_SLOTS];
    const uint8_t *heartbeat; /* NULL when none was due */
    size_t heartbeat_len;
    int32_t readings[N3_DEVICE_MAX_NAMES]; /* per input, the reading this tick, 0 for no wired input */
} n3_device_report_t;

/* Opens a device bundle (bundle.md, 17) with the plug-ins its nodes may name: N3_ERR_BUNDLE for one that cannot run,
 * N3_ERR_UNSUPPORTED beyond the limits above, N3_ERR_ARGUMENT for a device with natural readers and no `kept`.
 * `device_bytes` and `kept_bytes` are the sizes the caller compiled n3_device_t and n3_device_kept_t at, which the
 * macro n3_device_open passes: N3_ERR_UNSUPPORTED, with nothing written, when they are not the runtime's
 * (deployment.md, "A device's limits"). */
int n3_device_open_sized(n3_device_t *device, size_t device_bytes, const uint8_t *bundle, size_t len,
                         const n3_plugins_t *plugins, n3_device_kept_t *kept, size_t kept_bytes);
#define n3_device_open(device, bundle, len, plugins, kept)                                                           \
    n3_device_open_sized((device), sizeof(n3_device_t), (bundle), (len), (plugins), (kept), sizeof(n3_device_kept_t))
/* The wiring, by the names in the bundle: N3_ERR_MISSING for a name the device does not have. */
int n3_device_input(n3_device_t *device, const char *name, n3_read_t read, void *context);
int n3_device_output(n3_device_t *device, const char *name, n3_act_t act, void *context);
/* A feedback source's handle (>= 0) for n3_device_press, _target or _side. */
int n3_device_feedback(n3_device_t *device, const char *name);
#define N3_FEEDBACK_PRESS 0 /* a feedback source's kind (bundle.md, 17) */
#define N3_FEEDBACK_TARGET 1
#define N3_FEEDBACK_SIDE 2
/* A target source's target: "the value should be this now" (arithmetic.md, 16h and 16l); the last one given before a
 * tick counts. N3_ERR_ARGUMENT for a source of another kind or a value outside its output's range. */
int n3_device_target(n3_device_t *device, int feedback, int32_t value);
/* A side source's side: +1 its output erred high, -1 low; the last before a tick counts. */
int n3_device_side(n3_device_t *device, int feedback, int side);
/* Ends an acting output's teaching at the next tick (16l, taught). N3_ERR_MISSING for a name it does not have,
 * N3_ERR_ARGUMENT for an output that does not act. */
int n3_device_taught(n3_device_t *device, const char *output);
/* A reference day for an acting output at the next tick: its gate's reference taken again over the device's next day
 * (a copy of a taught device on another unit, 16i and 16l). */
int n3_device_reference(n3_device_t *device, const char *output);
/* A press of a source: a correction of its output's last decision, naming the class the bundle gives the source, or
 * "wrong" (arithmetic.md, 16h). One byte written, so any task may call it; taken at the next tick. */
int n3_device_press(n3_device_t *device, int feedback);
/* A reset: its output's reader forgets to one `day` of presses (arithmetic.md, 16h). Taken at the next tick, before
 * that source's press. day must be a whole number of presses per day, at least 1. */
int n3_device_reset(n3_device_t *device, int feedback, uint32_t day);
/* A forget: its output's reader goes back to the readout its bundle gave it, and a natural reader's statistics
 * empty (16h). Taken at the next tick, before that source's reset and press. A device may offer both, from one source
 * or two: which one a person's gesture means is the firmware's. */
int n3_device_forget(n3_device_t *device, int feedback);
/* What the readers learnt, as bytes for the device to keep across restarts (arithmetic.md, 16i): `out` may be NULL
 * to probe the length (at most N3_DEVICE_SAVE_MAX), which `written` receives; N3_ERR_ARGUMENT when `len` is short.
 * A natural reader's statistics are not in them: they live in the caller's kept bytes already. */
int n3_device_save(const n3_device_t *device, uint8_t *out, size_t len, size_t *written);
/* Takes saved bytes back, on a device opened from the same bundle: N3_ERR_BUNDLE for bytes of another bundle, another
 * version or another length, and then nothing changes. */
int n3_device_restore(n3_device_t *device, const uint8_t *in, size_t len);
/* What the device learnt as a snapshot (arithmetic.md 16i, decision 67), for the firmware to carry to whatever keeps
 * it and give back to this device or another of the same bundle: the saved bytes, each reader's statistics field by
 * field, a SHA-256 of the whole. `out` may be NULL to probe the length (at most N3_DEVICE_SNAPSHOT_MAX), which
 * `written` receives; N3_ERR_ARGUMENT when `len` is short. Health's record and the device's time are not in it. */
int n3_device_snapshot(const n3_device_t *device, uint8_t *out, size_t len, size_t *written);
/* Takes a snapshot back, whole or not at all: N3_ERR_BUNDLE for a damaged one, one of another bundle or version, or
 * statistics beyond their reader's shape or bounds, and then nothing changes. On another unit the firmware then
 * starts a reference day for each output that acts (n3_device_reference). */
int n3_device_load(n3_device_t *device, const uint8_t *in, size_t len);
/* The device's days as bytes to keep across restarts (arithmetic.md, 16k): the place in the day, the nights run and
 * health's record; `out` and `len` as for n3_device_save (at most N3_DEVICE_DAYS_MAX). Save after each night and
 * every so often between: what a restart loses is the time since. */
int n3_device_save_days(const n3_device_t *device, uint8_t *out, size_t len, size_t *written);
/* Takes them back: N3_ERR_BUNDLE for bytes of another bundle, version or shape, or with a field health cannot give,
 * and then nothing changes. Health's mutes are taken up by the readers; the day's sums start empty. */
int n3_device_restore_days(n3_device_t *device, const uint8_t *in, size_t len);
/* One tick (arithmetic.md, 16h). N3_ERR_STATE while an input has no reading wired. */
int n3_device_tick(n3_device_t *device, n3_device_report_t *report);
/* n ticks were skipped (16d): 1 when a heartbeat is due at the next tick, else 0. */
int n3_device_missed(n3_device_t *device, uint32_t n);

#ifdef __cplusplus
}
#endif

#endif /* N3_H */
