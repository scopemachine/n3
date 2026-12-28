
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
#define N3_MAX_UNITS 1024  /* units of a node, over its ports: past 1,025 novelty leaves uint32 (arithmetic.md, 12) */
#define N3_MAX_PORT_UNITS 255 /* a port's units in a message, whose count is a byte (protocol.md, 3) */
#define N3_MAX_PROJECTED 256 /* units a cross-modal projection takes */
#define N3_MAX_DIMS 16     /* novelty directions, projection dimensions */
#define N3_MAX_WINDOW 32   /* alarm window */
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
#define N3_PROTOCOL_VERSION 0 /* the header's byte 4: every version since 1.0's is read (protocol.md, 1) */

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
#define N3_TAG_REWARDS 18
#define N3_TAG_PART 32 /* PART k of a device bundle is N3_TAG_PART + k (bundle.md, 17) */

/* --- bundle --------------------------------------------------------------------------------------------- */

/* Finds a section. N3_ERR_MISSING if the (valid) bundle does not hold it. */
int n3_bundle_section(const uint8_t *bundle, size_t len, uint16_t tag, const uint8_t **payload, size_t *payload_len);

/* --- front (spec/front.md) --------------------------------------------------------------------------------- */

#define N3_FRONT_NAME_MAX 24
#define N3_DIGEST_BYTES 32 /* SHA-256 */
#define N3_FRONT_PARAMS_BYTES 40 /* what n3 keeps of an opened front beside its blob, on any target */

/* What a front runs (front.md, 1): n3's operations, a graph of them (spec/ops.md), which every runtime runs, or a core. */
#define N3_GRAPH "graph"
#define N3_GRAPH_VERSION 2
#define N3_OPS_VERSION 2 /* graphs that need operation sets up to this one run */

/* A core, the computation of an intake as C of a project's own, and a critic, what judges a reward, as C of its own too
 * (n3_core.h); and the lists of those a device has: the only ones its bundle may name. */
typedef struct n3_core n3_core_t;
typedef struct n3_critic n3_critic_t;
typedef struct {
    const n3_core_t *const *list;
    uint8_t count;
    const n3_critic_t *const *critics;
    uint8_t n_critics;
} n3_cores_t;

/* The cores and critics compiled with this runtime (n3/cores): in the folder `n3 build` writes for a device, those it runs;
 * in n3's own, none. */
extern const n3_cores_t n3_cores;

typedef struct {
    uint8_t port_id;
    uint16_t units;
    uint32_t largest; /* the largest value a unit can take */
} n3_front_port_t;

/* What a front declares, which follows from its blob (front.md, 2). */
typedef struct {
    uint16_t in_h, in_w, in_c;
    uint8_t n_ports;
    n3_front_port_t ports[N3_MAX_PORTS]; /* in ascending port id */
    uint32_t scratch_bytes, cost;
    uint32_t state_bytes; /* kept between steps; 0 = none (front.md, 6) */
} n3_front_declared_t;

typedef struct {
    const n3_core_t *core; /* what it runs; NULL: n3's operations */
    uint8_t digest[N3_DIGEST_BYTES]; /* of its blob: with the name and version of what it runs, its identity (front.md, 1) */
    n3_front_declared_t declared;
    uint16_t units; /* of all ports together */
    uint64_t params[N3_FRONT_PARAMS_BYTES / 8];
} n3_front_t;

/* Opens the FRONT section (front.md, 4): N3_ERR_UNSUPPORTED unless it runs n3's operations or one of `cores`, and its
 * ports and state fit this runtime; N3_ERR_BUNDLE unless the blob has its digest, opens, and declares what the header
 * says. The front points into the bundle, which outlives it. `declared` holds what the blob declares, also when the front
 * is refused for more units than this runtime holds. */
int n3_front_open(n3_front_t *front, const uint8_t *bundle, size_t len, const n3_cores_t *cores);

/* The same from a blob alone, 4-byte aligned, as a front's vectors hold it (front.md, 5): it runs `name`, `version`. */
int n3_front_from_blob(n3_front_t *front, const char *name, uint16_t version, const uint8_t *blob, size_t len,
                       const n3_cores_t *cores);

/* A fresh state (front.md, 6) into `state` (state_len bytes, at least the declared state bytes); nothing for a front
 * that keeps none. */
int n3_front_start(const n3_front_t *front, uint8_t *state, size_t state_len);

/* One step from the state `before`, writing the state `after` (each the declared state bytes, apart; NULL for a front
 * that keeps none): front->units units into `units`, every port in declared order. `skipped`: the ticks skipped since the
 * step before, over which what it keeps of what just happened fades (arithmetic.md, 16j). The caller keeps `after` only when
 * the step returns N3_OK. N3_ERR_BUFFER if the scratch is smaller than declared; N3_ERR_FRONT if the step fails or a
 * unit lies outside its port's range (arithmetic.md, section 4). */
int n3_front_run(const n3_front_t *front, const uint8_t *input, uint32_t skipped, uint8_t *scratch, size_t scratch_len,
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

/* Checks a message as a receiver must and reads its header: N3_ERR_MESSAGE for a damaged one, N3_ERR_UNSUPPORTED for
 * one of a protocol version this runtime does not read. */
int n3_message_check(const uint8_t *message, size_t len, n3_header_t *header);

/* The codes of the port sections of a checked message, in the order sent. */
int n3_message_codes(const uint8_t *message, size_t len, uint8_t *codes, size_t codes_len, size_t *count);

/* --- receiver ------------------------------------------------------------------------------------------------ */

/* A sender of a RECEIVER or PEERS section: its id, its group, how many units it has, and the gain and
 * offset of each unit (arithmetic.md, section 7); both point into the bundle. */
typedef struct {
    uint8_t id, group;
    uint16_t units;
    const uint16_t *gain;
    const int16_t *offset;
} n3_sender_t;

/* A receiver as its bundle describes it: constant. Its senders and groups are read from the bundle's
 * bytes in place (n3_receiver_sender, n3_receiver_group_units, n3_receiver_group_start); nothing is
 * copied into a fixed array, so the bundle's own counts are the only limit. */
typedef struct {
    uint8_t n_senders, n_groups, n_classes;
    uint16_t n_features;
    const uint8_t *section; /* the RECEIVER or PEERS payload: sender by sender, gains and offsets inside */
    size_t section_len;
    const int32_t *bias;
    const int8_t *weights;
} n3_receiver_t;

int n3_receiver_open(n3_receiver_t *receiver, const uint8_t *bundle, size_t len);

/* The peers a node listens to (tag N3_TAG_PEERS): a receiver without a readout. */
int n3_listener_open(n3_receiver_t *listener, const uint8_t *bundle, size_t len, uint16_t tag);

/* The sender at `index` (0 to n_senders - 1) read from the bundle: N3_OK, or N3_ERR_ARGUMENT past them. */
int n3_receiver_sender(const n3_receiver_t *receiver, uint8_t index, n3_sender_t *sender);
/* A group's units (0 for an empty one) and where they start in the features: N3_OK, or N3_ERR_ARGUMENT past them. */
int n3_receiver_group_units(const n3_receiver_t *receiver, uint8_t group, uint16_t *units);
int n3_receiver_group_start(const n3_receiver_t *receiver, uint8_t group, uint16_t *start);

/* One round of listening: who was heard, how many senders of each group, and who is left out (a bit per
 * sender, by position in the bundle). `heard` and `present` point into caller memory of n3_round_bytes
 * bytes; set `muted` after n3_receiver_begin to quarantine senders, from the same kind of memory. */
typedef struct {
    const uint8_t *muted;
    uint8_t *heard, *present;
} n3_round_t;

/* The caller memory a round needs for this receiver, 8-aligned and zeroed by n3_receiver_begin. */
size_t n3_round_bytes(const n3_receiver_t *receiver);

/* Turns the sums of a round into features in place: the first half of n3_receiver_decide. A round whose
 * memory never came from n3_receiver_begin is refused and changes nothing. */
int n3_receiver_means(const n3_receiver_t *receiver, const n3_round_t *round, int32_t *features);

/* arithmetic.md, section 7: one code to z, in 1/64 of the unit's usual spread. */
int32_t n3_standardise(uint8_t code, uint16_t gain, int16_t offset);

/* `features` holds n_features values and belongs to the round from begin to decide. `memory` (bytes from
 * n3_round_bytes, 8-aligned) holds the round's heard bits and per-group counts, zeroed here; short memory
 * is refused with N3_ERR_BUFFER, as n3_natural_start refuses it, and then nothing is written. */
int n3_receiver_begin(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features, void *memory,
                      size_t bytes);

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
#define N3_MAX_HOSTED 253       /* senders on one device: sender ids 1 to 254, the device's own among them */
#define N3_HEARTBEAT_ENTRIES 13 /* senders a heartbeat frame of 250 bytes lists; more go in further frames */
#define N3_HEARTBEAT_FRAMES(senders) (((senders) + N3_HEARTBEAT_ENTRIES - 1u) / N3_HEARTBEAT_ENTRIES)
#define N3_ENTRY_BYTES (2 + N3_CARD_BYTES)
#define N3_HEARTBEAT_BYTES(n) (N3_HEADER_BYTES + 1 + N3_ENTRY_BYTES * (n)) /* protocol.md, section 5 */

/* A tick's now, from the device's Rhythm Machine (arithmetic.md, 16j): the tick t, the place in the day (after the
 * night), 1 when the night is due before this tick's parts, the ticks skipped just before this one. A part on its own is
 * given one by its caller, t from 0 a tick. */
typedef struct {
    uint32_t tick, day;
    uint8_t night;
    uint32_t skipped;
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
 * ascending sender id; every reader's n3_reader_step_own (with its nodes' codes, n3_node_codes); n3_rhythm_transmitted
 * for each sender that sent something (or published between ticks); n3_rhythm_end_tick, and when it says so
 * n3_rhythm_heartbeat with every hosted sender's card, once for each of its n3_rhythm_frames. */
typedef struct {
    uint32_t ticks, missed; /* the device's ticks, skipped ones included; the ticks it skipped */
    uint32_t skipped; /* those of them since the last tick, at most 2^32 - 1 */
    uint32_t day_ticks, day, nights; /* the day's length (0: no day), the place in it, the nights run */
    uint16_t sequence, trace;
    uint8_t device_id, heartbeat_ticks, period_tenths, count;
    uint8_t *ids, *types, *silent, *spoke; /* each `count` bytes of the memory n3_rhythm_start was given */
} n3_rhythm_t;

#define N3_RHYTHM_BYTES(count) (4u * (size_t)(count))

/* ids: the hosted senders in ascending order, none equal to the device's; types: their sender types. heartbeat_ticks and
 * period_tenths: the device's, from the quickest sender it hosts; day_ticks: the day's length, 0 for none. `memory`:
 * N3_RHYTHM_BYTES(count), the rhythm's while it lives. N3_ERR_ARGUMENT when any of that does not hold, N3_ERR_BUFFER
 * for short memory. */
int n3_rhythm_start(n3_rhythm_t *rhythm, uint8_t device_id, uint8_t heartbeat_ticks, uint8_t period_tenths,
                    const uint8_t *ids, const uint8_t *types, size_t count, uint32_t day_ticks, uint8_t *memory,
                    size_t bytes);
int n3_rhythm_tick(n3_rhythm_t *rhythm, n3_now_t *now); /* starts a device tick: its now (16j) */
int n3_rhythm_transmitted(n3_rhythm_t *rhythm, uint8_t sender_id); /* N3_ERR_MISSING if the device does not host it */
int n3_rhythm_end_tick(n3_rhythm_t *rhythm); /* 1 when a heartbeat is due, else 0 */
/* n ticks were skipped (arithmetic.md, 16d and 16j): t, the place in the day, every silent count and the count of
 * missed ticks advance by n; no sender ticks, and the next tick's now says how many. 1 when a heartbeat is due (send it at
 * the next tick), else 0. */
int n3_rhythm_missed(n3_rhythm_t *rhythm, uint32_t n);
/* The frames one heartbeat takes: N3_HEARTBEAT_ENTRIES senders each; 0 for no rhythm. */
uint8_t n3_rhythm_frames(const n3_rhythm_t *rhythm);
/* One frame of the heartbeat: `cards` holds the hosted senders' cards one after the other (N3_CARD_BYTES each, in the
 * order of n3_rhythm_start), `frame` is 0 to n3_rhythm_frames - 1. Written in order: the frames of one heartbeat share
 * its sequence number and trace id, and the last one ends it. */
int n3_rhythm_heartbeat(n3_rhythm_t *rhythm, const uint8_t *cards, uint8_t frame, uint8_t *out, size_t out_len,
                        size_t *written);
/* Checks a heartbeat as a receiver must, as n3_message_check; its entries (sender id, sender type, card) follow at
 * 9 + 18 k. */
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
    uint32_t change_threshold, scratch_bytes; /* scratch: the state after the step, then the front's own (front.md, 6) */
    uint16_t units, front_version;
    uint16_t stuck_ticks;          /* identical input ticks that mean stuck; 0 = heartbeat_ticks (arithmetic.md, 12b) */
    uint8_t rest_low, rest_high;   /* the input bytes at which the sensor rests; none when rest_low > rest_high */
    uint8_t sender_id, node_type, heartbeat_ticks, period_tenths;
    uint8_t has_peers, has_projections;
    uint8_t fits_frame; /* a radio frame carries its ports message (arithmetic.md, 11); else it sends none */
} n3_node_t;

/* A node's memory between ticks, as its bundle sizes it: a shape over memory the caller gives
 * (n3_node_state_bytes of it, 8-aligned): the muted senders' bits, the z of this tick and the last, the
 * z last sent, the partner's z, the node's own table (from its calibration, at the start), the front's step's output, the
 * codes, each listened sender's last message,
 * how long it is and when it was heard, the peers' features, the front's own state (front.md, 6), and a
 * round's memory. */
typedef struct {
    n3_counters_t counters;
    uint8_t *muted; /* a bit per sender, by position in the PEERS section, into the state's memory */
    uint8_t started, has_prev;
    uint8_t front_fault; /* the front in use failed a step (N3_FLAG_FRONT) */
    uint8_t in_tick;   /* sensed, not yet finished: the tick in its three calls */
    uint32_t mark;     /* set by n3_node_start: a state that was never started, or was overwritten, is refused */
    uint16_t repeats;    /* ticks the input has repeated exactly */
    uint32_t input_hash;
    n3_alarm_t alarms[3];
    int16_t *z, *z_prev, *z_sent, *partner_z, *offset;
    uint16_t *gain;
    uint8_t *codes, *kept, *kept_len, *front_state;
    uint32_t *heard_at;
    int32_t *features, *units; /* units: the front's step output, before it is coded */
    uint8_t *round; /* the rounds' heard bits and counts (n3_round_bytes of them) */
} n3_node_state_t;

/* What one tick did. @stable and frozen: an array of it sits in the device's tick report (decision 75), so a new
 * fact goes in a field of the report's own, at its end. */
typedef struct {
    uint8_t sent;  /* 0 or N3_KIND_PORTS: heartbeats are the device's */
    uint8_t valid; /* N3_VALID_*: which listening scores have a value this tick */
    uint8_t fired; /* a bit per alarm (1 << N3_ALARM_*) that fired this tick */
    uint32_t novelty, peer_deviation, cross_distance;
    uint8_t card[N3_CARD_BYTES];
} n3_report_t;

/* Every function checks its arguments: a NULL pointer it needs gives N3_ERR_ARGUMENT (or nothing, for those that return
 * nothing), and a state that n3_node_start did not prepare gives N3_ERR_STATE. A refused call changes nothing. */
int n3_node_open(n3_node_t *node, const uint8_t *bundle, size_t len, const n3_cores_t *cores);

/* The memory a node's state needs, at its units, listened senders and front's state; 0 for NULL, SIZE_MAX when it
 * does not fit size_t. It is the arrays the state points into, not the state struct beside it. n3_node_start starts
 * `state` over 8-aligned `memory` (`bytes` long, at least this many): N3_ERR_ARGUMENT for NULL or a misaligned address,
 * N3_ERR_BUFFER for short memory, and then nothing is written. Starting again over the same memory starts afresh. */
size_t n3_node_state_bytes(const n3_node_t *node);
int n3_node_start(const n3_node_t *node, n3_node_state_t *state, void *memory, size_t bytes);

/* One tick: `input` is the sensor frame; `heard` the messages that arrived since the last tick (any bytes: they
 * are checked). `scratch` holds node->scratch_bytes. A ports message, if the node sends one, is written to `out` (at
 * most n3_message_size bytes; a node that does not fit a frame writes none) and *written is its length, else 0. A node
 * decides nothing and sends no heartbeat: deciding is a reader's job, keeping time the device's. */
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

/* @experimental. A node's codes as its last good tick left them, for the readers of its own device (arithmetic.md, 16h):
 * `codes` points into the node's state, and is NULL before the first good tick. */
typedef struct {
    uint8_t sender_id;
    uint16_t units;
    const uint8_t *codes;
} n3_node_codes_t;

int n3_node_codes(const n3_node_t *node, const n3_node_state_t *state, n3_node_codes_t *codes); /* @experimental */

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
#define N3_LEARN_CORRECTIONS 0 /* LEARNING's kind (bundle.md, 15): a step on each mistake (arithmetic.md, 16e) */
#define N3_LEARN_NATURAL 1     /* a refit from kept statistics (16f) */
#define N3_LEARN_ACTS 2        /* an output that acts (16l) */
#define N3_CORRECTION_FEATURES 4096 /* arithmetic.md, 16e: the most features a reader of corrections reads */
#define N3_NATURAL_FEATURES 128     /* 16f: the most a natural reader reads */
#define N3_ACT_FEATURES 256         /* 16l: the most features a reader that acts reads */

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
    uint16_t step;                /* a reader that acts: in 1/256 of the error a target removes; 0 for the others */
    uint16_t confirm;             /* in 1/256 of the error a confirmation removes (decision 64); 0 for natural */
    uint8_t moments;              /* its last ticks it keeps, for corrections that come late; 0 for acts */
    n3_act_spec_t act;            /* a reader that acts (N3_LEARN_ACTS): its ACT section */
} n3_reader_t;

/* What each class is worth, learnt from a reward (arithmetic.md, 16n): a device's, laid out by n3_device_open. @experimental */
typedef struct n3_worth n3_worth_t;

/* A reader's memory between ticks, as its bundle sizes it: a shape over memory the caller gives
 * (n3_reader_state_bytes of it, 8-aligned): the muted senders' bits, each sender's last message (in a device, none for
 * its own nodes, 16h) with how long it is and when it was heard, the features, the readout, the rebasing statistics and
 * the input of its last decision (16e), its moments, the logits a decision is taken over, and a round's memory. */
typedef struct {
    uint32_t mark;
    n3_counters_t counters;
    uint8_t *muted; /* a bit per sender, by position in the RECEIVER section, into the state's memory */
    uint8_t *kept, *kept_len;
    uint32_t *heard_at; /* the tick counter when that sender was last heard; read only where kept_len says it was */
    uint8_t known_id[N3_MAX_KNOWN_READERS];
    uint32_t known_at[N3_MAX_KNOWN_READERS];
    uint8_t n_known, active, has_announced, announced, decision, used;
    int32_t *features, *weights, *bias, *mean, *deviation;
    int64_t *mean_accumulator, *deviation_accumulator; /* 16e's a and e: m and d with r more bits; NULL unless rebased */
    int16_t *input;
    /* 16e's moments, a ring: the tick counter at each, how far it stood out (S; 0: it decided nothing), its input */
    uint32_t *moment_at, *moment_size;
    int16_t *moment_input;
    uint8_t next_moment;
    int64_t *logits;
    int32_t *logits32; /* a decision over the bundle's readout, in int32 (arithmetic.md, section 7) */
    uint8_t *round; /* the rounds' heard bits and counts (n3_round_bytes of them) */
    uint8_t rebase_started;
    uint32_t lessons; /* 16e's n: the lessons a reader of corrections holds, its starting readout as one; with a worth, 16n's */
    n3_worth_t *worth; /* NULL but where a reward judges what it decides: the readout then holds what was said (16n) */
} n3_reader_state_t;

/* What one tick did. @stable and frozen, as n3_report_t: an array of it sits in the device's tick report. */
typedef struct {
    uint8_t decision; /* N3_NO_DECISION when no kept message qualified */
    uint8_t role;     /* N3_ROLE_ACTIVE, or 0 on standby */
    uint8_t used;     /* senders pooled in the decision */
    uint8_t sent;     /* 0 or N3_KIND_DECISION */
    uint8_t card[N3_CARD_BYTES];
} n3_reader_report_t;

/* As for a node: arguments are checked, a state n3_reader_start did not prepare gives N3_ERR_STATE, and a refused call
 * changes nothing. */
int n3_reader_open(n3_reader_t *reader, const uint8_t *bundle, size_t len);

/* The memory a reader's state needs, at its features, classes and senders; 0 for NULL. It is the arrays
 * the state points into, not the state struct beside it. n3_reader_start starts `state` over 8-aligned
 * `memory` (`bytes` long, at least this many), with n3_node_start's checks and guarantees. */
size_t n3_reader_state_bytes(const n3_reader_t *reader);
int n3_reader_start(const n3_reader_t *reader, n3_reader_state_t *state, void *memory, size_t bytes);

/* One tick on the messages heard since the last one, for a reader with no node of its own device. A decision message, when
 * one is due, is written to `out` (N3_DECISION_BYTES) and *written is its length, else 0. */
int n3_reader_step(const n3_reader_t *reader, n3_reader_state_t *state, const n3_now_t *now, const uint8_t *const *heard,
                     const size_t *heard_len, size_t n_heard, uint8_t *out, size_t out_len, size_t *written,
                     n3_reader_report_t *report);
/* @experimental. The same tick, reading beside the messages `own`, the codes of its device's nodes (n3_node_codes) as of
 * this tick: each that its table names with as many units, unless muted, in the place of any message of that sender. */
int n3_reader_step_own(const n3_reader_t *reader, n3_reader_state_t *state, const n3_now_t *now,
                       const n3_node_codes_t *own, size_t n_own, const uint8_t *const *heard, const size_t *heard_len,
                       size_t n_heard, uint8_t *out, size_t out_len, size_t *written, n3_reader_report_t *report);
int n3_reader_mute(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t sender_id);
int n3_reader_unmute(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t sender_id);
/* A correction (arithmetic.md, 16e): `right` is the class the last decision should have been; with `late` not 0, the
 * decision at the moment that stood out most among that many of the last ticks. Returns 1 when it changed the readout (a
 * mistake, or a confirmation where the reader has a confirm step), 0 when not; N3_ERR_MISSING for a reader that does not
 * learn, N3_ERR_ARGUMENT for a class it does not have or a `late` beyond its moments. n3_reader_wrong is a press saying
 * "wrong" to an output of two classes. */
int n3_reader_correct(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t right, uint8_t late);
int n3_reader_wrong(const n3_reader_t *reader, n3_reader_state_t *state, uint8_t late);
/* A reset (arithmetic.md, 16e): scale the readout and the count of lessons by 1/day, so the past weighs one day of presses (decisions 45
 * and 52). Returns 1; day must be a whole number of presses per day, at least 1. A natural reader is reset with its
 * statistics: n3_natural_reset. */
int n3_reader_reset(const n3_reader_t *reader, n3_reader_state_t *state, uint32_t day);
/* A forget (arithmetic.md, 16e): the readout its bundle gave it and that one's count, as at the start. Returns 1; N3_ERR_MISSING for a
 * reader that does not learn. A natural reader's statistics are emptied apart: n3_natural_start. */
int n3_reader_forget(const n3_reader_t *reader, n3_reader_state_t *state);

/* --- natural: a reader refitted from the statistics it keeps (arithmetic.md, 16f) ------------------------------- */

/* What a natural reader keeps across nights (in a device, and in its snapshot, 16i): per class its count, and the sum and gram (by
 * its upper triangle) of its rows [X_BIAS, input]; even until a reset. A shape over memory the caller gives
 * (n3_natural_bytes of it, 8-aligned): the sums, then the grams, then the counts. */
typedef struct {
    uint32_t mark;
    uint8_t counted, n_classes;
    uint16_t d;
    int64_t *sum;   /* class c's: [c * d] */
    int64_t *gram;  /* class c's: [c * d (d + 1) / 2] */
    uint32_t *count;
} n3_natural_t;

/* A refit's scratch, kept by no one between refits: arrays over memory the caller gives for a largest d
 * (n3_natural_work_bytes of it), and the refit's readout before it is taken. */
typedef struct {
    uint32_t mark;
    uint16_t d; /* the largest d it serves */
    uint8_t classes;
    int64_t *a, *pivot, *v, *z, *w, *share;
    int32_t *l; /* L below the diagonal, in Q20 */
    int32_t *weights, *bias;
    uint8_t *heard; /* per row entry: 0 for a feature of a group whose every sender is muted */
} n3_natural_work_t;

/* The bytes a natural reader's statistics need, a refit at a largest d over `classes` needs, and a reader that acts's
 * rows need (arithmetic.md, 16f and 16l): 0 for a reader of another kind, or for d of 0 or beyond
 * N3_ACT_FEATURES + 1, or for no classes. A natural refit takes d of at most N3_NATURAL_FEATURES + 1 (16f),
 * a refit that acts takes more, to 256 features (16l). */
size_t n3_natural_bytes(const n3_reader_t *reader);
size_t n3_natural_work_bytes(uint16_t d, uint8_t classes);
size_t n3_rows_bytes(const n3_reader_t *reader);
/* The work area over `memory` (`bytes` long, 8-aligned): N3_ERR_ARGUMENT for NULL, a misaligned address, a d of 0 or
 * beyond N3_ACT_FEATURES + 1, or no classes, N3_ERR_BUFFER for short memory, and then nothing is written. */
int n3_natural_work_start(n3_natural_work_t *work, uint16_t d, uint8_t classes, void *memory, size_t bytes);

/* Empty statistics for a natural reader over `memory` (`bytes` long, at least n3_natural_bytes, 8-aligned):
 * N3_ERR_ARGUMENT for NULL or a misaligned address, N3_ERR_MISSING for a reader that is not natural, N3_ERR_BUFFER for
 * short memory, and then nothing is written. Starting again over the same memory empties them. */
int n3_natural_start(const n3_reader_t *reader, n3_natural_t *natural, void *memory, size_t bytes);
/* Whether statistics can be this reader's (arithmetic.md, 16i): N3_OK when they are of its shape and within what
 * folds and resets give; N3_ERR_STATE otherwise, N3_ERR_MISSING for a reader that is not natural. */
int n3_natural_check(const n3_reader_t *reader, const n3_natural_t *natural);
/* A correction to a natural reader, `late` as n3_reader_correct's: folds the decision's input into class `right` and refits
 * at once. Returns 1
 * when it changed the statistics (only a mistake does), 0 when not; N3_ERR_MISSING for a reader that is not natural,
 * N3_ERR_STATE for statistics n3_natural_start did not prepare for it, N3_ERR_ARGUMENT for a class it does not have.
 * n3_reader_correct and n3_reader_wrong refuse a natural reader (N3_ERR_MISSING): it needs its statistics. */
int n3_natural_correct(const n3_reader_t *reader, n3_reader_state_t *state, n3_natural_t *natural,
                      n3_natural_work_t *work, uint8_t right, uint8_t late);
int n3_natural_wrong(const n3_reader_t *reader, n3_reader_state_t *state, n3_natural_t *natural,
                    n3_natural_work_t *work, uint8_t late);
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

/* Its rows, kept across nights and restarts (in a device, and in its snapshot, 16i): over [X_BIAS, input] and a target, the count,
 * the sum, the gram (by its upper triangle) and the products with the target; a shape over memory the caller gives
 * (n3_rows_bytes of it, 8-aligned): the sum, the cross, then the gram. */
typedef struct {
    uint32_t mark;
    uint16_t d, reserved;
    uint32_t count;
    int64_t *sum, *cross, *gram;
} n3_rows_t;

/* What 16l keeps between ticks beside the reader's state: the phase, the readout's bias and its last refit, the gate's
 * running statistics, the reference and the unit's own, their sums, the side's trace, the last tick's value and
 * target. The readout's weights are the reader state's. */
typedef struct {
    uint32_t mark;
    uint8_t phase, reference_set, looking, usable, gate_open, has_target, own_set;
    uint8_t look_input;   /* a look's: 0 at every input, else one more than the first group hearing its input alone */
    uint8_t *group_input; /* the input each group of the reader hears, for the gate, into its memory */
    int32_t value, target;
    int64_t bias, bias_fit;
    int32_t *weights_fit, *mean;
    int64_t *mean_accumulator, *square; /* the gate's m with r more bits (arithmetic.md, 16l, as 16e's a) */
    uint32_t running;
    int32_t *reference_mean, *reference_deviation; /* the teaching's: the scale the readout reads on */
    int32_t *own_mean, *own_deviation;             /* what this unit saw when it looked (a copy's) */
    int64_t *sum_f, *sum_ff;
    uint32_t reference_ticks, look_left;
    int32_t *trace;
    int16_t *deviation; /* the last tick's input less its teaching mean (arithmetic.md, 16l) */
    uint16_t *gain;     /* the firmware's gains of the step: the bias's, then each feature's; 256 each at the start (16l) */
} n3_acting_t;

/* What one acting tick did (16l, "In the report"). */
typedef struct {
    int32_t value;
    uint8_t phase, gate_open, usable;
} n3_acting_report_t;

/* The bytes a reader that acts's state needs, at its features; 0 for NULL or a reader that does not act. */
size_t n3_acting_bytes(const n3_reader_t *reader);
/* Teaching, at the safe value; `group_input` gives each group's input (NULL: each group its own). Over 8-aligned
 * `memory` (`bytes` long, at least n3_acting_bytes). N3_ERR_ARGUMENT for NULL or a misaligned address,
 * N3_ERR_MISSING for a reader that does not act, N3_ERR_BUFFER for short memory, and then nothing is written. */
int n3_acting_start(const n3_reader_t *reader, n3_acting_t *acting, void *memory, size_t bytes,
                    const uint8_t *group_input);
/* Rows, empty, over `memory` (`bytes` long, at least n3_rows_bytes, 8-aligned): the errors and the guarantee of
 * n3_natural_start, N3_ERR_MISSING for a reader that does not act. */
int n3_rows_start(const n3_reader_t *reader, n3_rows_t *rows, void *memory, size_t bytes);
/* Whether rows can be this reader's (16l, "Across restarts"): N3_OK, N3_ERR_STATE, or N3_ERR_MISSING for a reader
 * that does not act. */
int n3_rows_check(const n3_reader_t *reader, const n3_rows_t *rows);
/* The tick's value, after n3_reader_step on the same state and now (16l): the trace over skipped ticks, the input, the gate,
 * the value, the trace. */
int n3_acting_tick(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, const n3_now_t *now,
                   n3_acting_report_t *report);
/* A target for the last tick's input: a row while teaching, a step at once while acting. 1 when it was taken, 0 when
 * the last tick heard nothing usable; N3_ERR_ARGUMENT for a value outside the range. */
int n3_acting_target(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, n3_rows_t *rows,
                     int32_t target);
/* The share of the step a target takes on each input, 0 to 256 (16l, "The step's gains", experimental): the bias's,
 * then each feature's, 256 each from the start. `n` is the reader's features and one. N3_ERR_ARGUMENT for NULL,
 * another `n` or a gain above 256, and then nothing changes; N3_ERR_MISSING for a reader that does not act. The gains
 * are the firmware's: no snapshot keeps them. */
int n3_acting_gains(const n3_reader_t *reader, n3_acting_t *acting, const uint16_t *gains, uint16_t n);
/* What the last tick's target will be measured against: the readout y (in 1/256 of the output's unit, before it is
 * clipped to the range or the slew) and the deviation of each of the `n` features (the reader's). 1 when the last tick
 * was usable, 0 when not (nothing written); N3_ERR_ARGUMENT for NULL or another `n`. */
int n3_acting_input(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_acting_t *acting,
                    int64_t *readout, int16_t *deviation, uint16_t n);
/* A side (+1: it erred high, -1: low): 1 when it moved the readout, 0 while teaching; N3_ERR_MISSING without a side
 * step. */
int n3_acting_side(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, int side);
/* Ends the teaching: the refit, the gate's reference, acting. N3_ERR_STATE while acting, with no rows, or when the refit
 * is refused, and then nothing changes. */
int n3_acting_taught(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, const n3_rows_t *rows,
                     n3_natural_work_t *work);
/* The unit's own reference, for a copy on another unit: it looks for a quarter of the gate's window, then reads every
 * feature on the teaching's scale (16l). N3_ERR_STATE while teaching. */
int n3_acting_reference(const n3_reader_t *reader, n3_acting_t *acting);
/* A reference for one input, a sensor replaced (16l): the look of n3_acting_reference at the input group `group` hears
 * alone; every other feature keeps its own reference, or takes the teaching's. N3_ERR_ARGUMENT for a group the reader
 * lacks, N3_ERR_STATE while teaching or with the reference not set, and then nothing changes. */
int n3_acting_reference_input(const n3_reader_t *reader, n3_acting_t *acting, uint8_t group);
/* A take-up (a mute or an unmute): the refit on what is heard, keeping what was learnt at once. 1 when refitted. */
int n3_acting_refit(const n3_reader_t *reader, n3_reader_state_t *state, n3_acting_t *acting, const n3_rows_t *rows,
                    n3_natural_work_t *work);

/* --- health on the device: the nightly score, the report and the mute (arithmetic.md, 16g) ---------------------- */

#define N3_MAX_NIGHTS 255       /* nights of commissioning: bundle.md, 17 */
#define N3_HEALTH_MAX_OTHERS 3060 /* units a node reads from its others: what 16g's sums are bounded for */
#define N3_HEALTH_NONE (-1)       /* a report's value that is not known: no score, no baseline */
#define N3_HEALTH_FLAGGED 1       /* a report line's flags */
#define N3_HEALTH_DAMAGED 2
#define N3_HEALTH_MUTED 4         /* after the night */
#define N3_HEALTH_NAMED 8         /* its input was named tonight */
#define N3_HEALTH_MUTED_TONIGHT 16
#define N3_HEALTH_UNMUTED_TONIGHT 32
#define N3_HEALTH_MUTE_NONE 0     /* bundle.md, 17: the device names a dead sensor and mutes nothing */
#define N3_HEALTH_MUTE_NIGHT 1    /* it mutes at night (arithmetic.md, 16g) */
#define N3_HEALTH_MUTE_DAY 2      /* it also mutes within the day (its windows, arithmetic.md, 16g) */
#define N3_HEALTH_WINDOW 250      /* counted looks in one window within the day (arithmetic.md, 16g) */
#define N3_HEALTH_WINDOW_HALF 125 /* a window's fit and score half looks */
#define N3_HEALTH_WINDOW_NAMED 1  /* a window line's flags (arithmetic.md, 16g) */
#define N3_HEALTH_WINDOW_MUTED 2  /* the input was muted on this window's close */

/* One half of a node's day: y its code, p its code at the look before, o its others' codes; symmetric sums by their upper
 * triangle. Every array lives in the health's memory, at the node's units and its others' units. */
typedef struct {
    uint32_t n;
    int64_t syy;
    int64_t *sy, *sp, *spp, *spy, *so, *soo, *soy;
} n3_health_half_t;

typedef struct {
    uint8_t sender, input, units;
    uint8_t n_relations, relations[2]; /* node indices; its mates are the other nodes of its input */
    uint8_t muted, has_prev;
    uint16_t others_units;
    uint8_t good_nights, has_last, has_baseline, n_commissioned;
    uint8_t window_count; /* its counted looks in the current window (arithmetic.md, 16g) */
    uint8_t named_before; /* whether the window before named its input */
    int32_t last_worth, baseline;
    int32_t *commissioned; /* one worth a night of commissioning, in the health's memory */
    int16_t *prev;
    n3_health_half_t half[2]; /* fit, score */
} n3_health_node_t;

typedef struct {
    uint8_t sender, input, flags;                     /* flags: N3_HEALTH_FLAGGED ... */
    int32_t worth, inward, between, baseline, severity; /* Q16 (severity 0-255); N3_HEALTH_NONE when not known */
} n3_health_line_t;

typedef struct {
    uint8_t input; /* its health number (arithmetic.md, 16g) */
    uint8_t flags; /* N3_HEALTH_WINDOW_NAMED and N3_HEALTH_WINDOW_MUTED */
} n3_health_window_line_t;

/* A device's health between ticks and across nights, as its nodes size it: a shape over memory the caller gives
 * (n3_health_bytes of it, 8-aligned): the nodes, then their commissioning worths and the reports' lines, then every
 * node's halves (its units and its others' units of sums), then when the mute is day each node's window of two
 * halves, and a scratch for one tick's others (arithmetic.md, 16g). */
typedef struct {
    uint32_t mark, day_ticks, nights, commissioning;
    uint8_t n_nodes, mute;
    n3_health_half_t *window; /* each node's two window halves, NULL unless the mute is day */
    n3_health_node_t *nodes;
    int16_t *x; /* one tick's others, gathered for the sums */
    n3_health_line_t *lines;               /* the last night's report, a line a node */
    n3_health_window_line_t *window_lines; /* the last window's report, a line an input */
} n3_health_t;

/* A night's scratch, kept by no one between nights: a shape over memory the caller gives
 * (n3_health_work_bytes of it, 8-aligned), at the health's units, its others' units and node count. */
typedef struct {
    uint32_t mark;
    uint8_t n_nodes;
    uint16_t max_units, max_others;
    int64_t *a, *pivot, *v, *v_units, *mx, *ex, *my, *ey, *w;
    int32_t *l; /* L below the diagonal, in Q20 */
    int32_t *sorted; /* a node's commissioning worths, sorted for the baseline */
    int32_t *worth; /* each node's worth on the window */
    uint8_t *damaged;
} n3_health_work_t;

typedef struct {
    uint8_t n_nodes;
    const n3_health_line_t *nodes; /* n_nodes of them in sender-id order, in the health's memory until the next night */
} n3_health_report_t;

typedef struct {
    uint8_t n_inputs;
    const n3_health_window_line_t *inputs; /* those whose window closed, in ascending number, until the next closes */
} n3_health_window_t;

/* The bytes health needs for n nodes with each node's units and the input it reads, nights of commissioning (up to
 * N3_MAX_NIGHTS) and a mute (0 none, 1 at night, 2 within the day); 0 beyond them, or when a node would read more than
 * N3_HEALTH_MAX_OTHERS units from its others; SIZE_MAX when no memory holds them. Each node's halves are sized by
 * its units and its others' units: health's memory grows with the bundle, not with the largest any device could
 * host, and with the square of what a node reads. */
size_t n3_health_bytes(uint8_t n_nodes, const uint8_t *inputs, const uint8_t *units, uint32_t commissioning_nights,
                       uint8_t mute);
/* Health for the nodes a device hosts, over `memory` (`bytes` long, 8-aligned): their sender ids (ascending), the
 * input (sensor) each reads and its units; the day's ticks (at least 2), the nights of commissioning and the mute
 * (N3_HEALTH_MUTE_NONE, _NIGHT or _DAY).
 * N3_ERR_ARGUMENT for NULL, a misaligned address, no node, ids not ascending, a node of no units, a day under 2
 * ticks or a mute above N3_HEALTH_MUTE_DAY; N3_ERR_UNSUPPORTED beyond the limits above; N3_ERR_BUFFER for short
 * memory. Nothing is written when refused. */
int n3_health_start(n3_health_t *health, void *memory, size_t bytes, uint8_t n_nodes, const uint8_t *senders,
                    const uint8_t *inputs, const uint8_t *units, uint32_t day_ticks, uint32_t commissioning_nights,
                    uint8_t mute);
/* The bytes a health night's scratch needs for the health a caller started, at its units, its others' units
 * and its node count; 0 for NULL or a state never started. n3_health_work_start starts `work` over 8-aligned
 * `memory` (`bytes` long, at least this many) with n3_natural_start's checks and guarantees. */
size_t n3_health_work_bytes(const n3_health_t *health);
int n3_health_work_start(n3_health_work_t *work, const n3_health_t *health, void *memory, size_t bytes);
/* One tick: codes[k], node k's z (its units) as they stand, and nows[k], its now when it looked on this tick (its place in
 * the day, whether any was skipped before it), NULL when it did not; the nodes of an input look together. N3_ERR_ARGUMENT,
 * with nothing changed, for a code beyond ±511. */
int n3_health_observe(n3_health_t *health, const int16_t *const *codes, const n3_now_t *const *nows);
/* The night: scores, flags, mutes and reinstates; the next day starts. The device then mutes and unmutes the senders
 * flagged N3_HEALTH_MUTED_TONIGHT and N3_HEALTH_UNMUTED_TONIGHT in its readers, and refits its natural readers. */
int n3_health_night(n3_health_t *health, n3_health_work_t *work, n3_health_report_t *report);
/* The window after a tick's observe, on a device that mutes day (arithmetic.md, 16g): 1 when the tick closed a
 * window and `report` holds its per-input flags and the mutes are applied, 0 when no window closed, N3_ERR_* for
 * misuse. */
int n3_health_window(n3_health_t *health, n3_health_work_t *work, n3_health_window_t *report);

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

/* --- the reward critic n3 ships (critics/reward.md): @experimental, all of it ------------------------------------ */

#define N3_REWARD "reward" /* its name and version in a bundle (bundle.md, 19), where a project's critic has its own */
#define N3_REWARD_VERSION 1
#define N3_REWARD_MAX_INPUTS 31   /* readings and acts together (reward.md, 4) */
#define N3_REWARD_MAX_HORIZON 12  /* S: a horizon of at most 4,096 ticks */
#define N3_REWARD_READING_MAX 2097151 /* |x| <= 2^21 - 1 */
#define N3_REWARD_REWARD_MAX 255
#define N3_REWARD_DECLARED 1      /* own effects (reward.md, 3): 0 is unstated, and refused */
#define N3_REWARD_LEARNED 2

typedef struct {
    uint8_t readings;   /* R */
    uint8_t acts;       /* K, at least 1 */
    uint8_t horizon;    /* S: a horizon of 2^S ticks */
    uint8_t own_effect; /* N3_REWARD_DECLARED or N3_REWARD_LEARNED */
    uint32_t declared[N3_REWARD_MAX_INPUTS]; /* declared only: per act, bit i set if it changes reading i; else 0 */
} n3_reward_settings_t;

typedef struct {
    int64_t verdict;  /* Q20 of the reward's unit; 0 on a tick without one */
    int64_t surprise; /* delta, Q20 */
    int64_t value;    /* V after the tick, Q20 */
    int8_t side;      /* +1 the output erred high, -1 low, 0 no lesson */
    uint8_t judged;   /* 1 if a verdict was taken */
    uint8_t lessons;  /* acts that gave a lesson */
} n3_reward_report_t;

typedef struct n3_reward n3_reward_t;

int n3_reward_bytes(const n3_reward_settings_t *settings, size_t *bytes);
int n3_reward_start(void *memory, size_t bytes, const n3_reward_settings_t *settings, n3_reward_t **critic);
/* One tick (reward.md, 6): x[readings], the reward felt since the last call, c[acts] and s[acts], and how many ticks were
 * skipped just before it: what was done and felt came before them, and what it keeps fades over them. */
int n3_reward_step(n3_reward_t *critic, const int32_t *x, int32_t reward, const uint8_t *c, const int8_t *s,
                   uint32_t skipped, n3_reward_report_t *report);

/* --- a reward for an output that decides (arithmetic.md, 16n): @experimental, all of it --------------------------- */

#define N3_OUTCOME "outcome" /* the name and version of that rule where a reward names its critic (bundle.md, 19) */
#define N3_OUTCOME_VERSION 1
#define N3_OUTCOME_WINDOW_MAX 65536 /* L, in ticks */
#define N3_OUTCOME_FEATURES 256     /* the most features its reader reads */
#define N3_WORTH_MAX 1023           /* the most a moment is judged by, and a word is worth, in units of reward */

/* --- the device loop (bundle.md, 17; arithmetic.md, 16h) --------------------------------------------------------- */

/* What the format counts, not a project's limits: 255 inputs, outputs and feedback sources each (bundle.md, 17). */
#define N3_DEVICE_MAX_NAMES 255
#define N3_DEVICE_NAME_BYTES 32

typedef int32_t (*n3_read_t)(void *context);              /* an input's reading; @stable */
typedef void (*n3_fill_t)(void *context, uint8_t *frame, size_t bytes); /* a frame input's bytes (arithmetic.md, 16h); @experimental */
typedef void (*n3_act_t)(void *context, int32_t value); /* an output's new decision, or an acting output's value; @stable */

#define N3_DEVICE_FINGERPRINT 4
#define N3_SNAPSHOT_COPY 0  /* a snapshot's scope: what the readers learnt, for another unit (arithmetic.md, 16i) */
#define N3_SNAPSHOT_LOCAL 1 /* the same and the unit's own days (16k), for the firmware to keep across restarts */
/* A snapshot's pieces (arithmetic.md, 16i, 16k): its head, the days' head and a health node's record. The length of a
 * device's own snapshot is probed with n3_device_snapshot. */
#define N3_DEVICE_SNAPSHOT_HEAD 16
#define N3_DEVICE_DAYS_HEAD 12
#define N3_DEVICE_DAYS_NODE(nights) (16 + 4 * (nights))

/* A device and its loop's state, laid out by n3_device_open in the block its firmware gives it: opaque, so that no
 * layout of n3's reaches a firmware (deployment.md, "A device's block"). Its calls are the ticking task's, but for
 * the feedback calls (_press, _reset, _forget, _target, _side), _did and _reward, an acting output's _taught and
 * _reference, and a deciding one's _done and _would: each kind of them, for one source, act, reward or output, may come from
 * any one task or interrupt while the device ticks in another, and is taken at the next tick or the one after, never lost or taken twice (arithmetic.md, 16d). */
typedef struct n3_device n3_device_t;

/* A static block for a device of `bytes` (n3_device_needs, or devices.bytes in the project's file): aligned to 8. */
#define N3_DEVICE_BLOCK(name, bytes) uint64_t name[((bytes) + 7u) / 8u]

/* What a feedback source took before a tick (the report's `feedback`, a byte a source). */
#define N3_TOOK_PRESS 1
#define N3_TOOK_LEARNT 2 /* a press that changed the readout (a mistake) */
#define N3_TOOK_RESET 4
#define N3_TOOK_FORGET 8

/* What one tick of the loop did: stable fields only (16h, decision 75). Its arrays lie in the device's block, at the
 * bundle's sizes, and hold until the next tick. The experimental parts of the tick are read after it, through
 * n3_device_health, n3_device_window, n3_device_acting and n3_device_rewards. */
typedef struct {
    uint8_t night; /* 1 when a night ran before the tick */
    uint8_t n_nodes, n_readers, n_inputs, n_outputs, n_feedback;
    uint8_t n_beats; /* the heartbeat's frames, the last n_beats of `frames`; 0 when none was due */
    uint16_t n_frames;
    const uint8_t *feedback;                    /* per feedback source: N3_TOOK_* */
    const uint8_t *decisions;                   /* per output, its reader's decision (N3_NO_DECISION: none) */
    const int32_t *readings;                    /* per input, the reading this tick, 0 for a frame input */
    const n3_report_t *nodes;                   /* in ascending sender id */
    const n3_reader_report_t *readers;          /* in ascending sender id */
    const uint8_t *node_sender, *reader_sender; /* their sender ids */
    const int *node_status, *reader_status;     /* a refused tick's error, else 0 */
    /* what the device sent, by slot (nodes, readers, then the heartbeat's frames): NULL and 0 where nothing was */
    const uint8_t *const *sent;
    const size_t *sent_len;
    const uint8_t *const *frames; /* what the device sent, in order: nodes, readers, the heartbeat */
    const size_t *frame_len;
} n3_device_report_t;

/* Where a call refused a bundle or a snapshot (arithmetic.md, 16h and 16i), for a firmware to report. A caller gives
 * NULL, or a record whose `refusal_bytes`, first and always first, is its size as the caller was compiled
 * (N3_REFUSAL_SIZES), a size below the 1.0 size is refused (N3_ERR_ARGUMENT, nothing done). The
 * call writes the rest, refused or not, and zeros beyond the fields this runtime knows. @stable */
typedef struct {
    uint16_t refusal_bytes;
    uint8_t at;      /* what was checked when the call refused: N3_AT_*, N3_AT_NONE when it did not */
    uint8_t part;    /* the part checked, by its row in the DEVICE section, or the reward, by its place; or N3_NO_PART */
    uint32_t offset; /* the byte of the bundle or the snapshot where what was checked starts */
} n3_refusal_t;
#define N3_REFUSAL_SIZES .refusal_bytes = sizeof(n3_refusal_t)
#define N3_NO_PART 255
#define N3_AT_NONE 0         /* nothing refused */
#define N3_AT_CALL 1         /* the call: a NULL, a block short or not aligned, a device not open, the cores */
#define N3_AT_HEAD 2         /* a bundle's head and its table of sections */
#define N3_AT_DEVICE 3       /* its DEVICE section */
#define N3_AT_PART 4         /* a part: its row and its PART section */
#define N3_AT_WIRING 5       /* the reader each output, feedback source and reward names */
#define N3_AT_HEALTH 6       /* health's settings for the device's nodes */
#define N3_AT_MEMORY 7       /* the memory the parts need, laid out */
#define N3_AT_SEAL 8         /* a snapshot that did not arrive whole: its magic, its length, its digest */
#define N3_AT_VERSION 9      /* a snapshot's version */
#define N3_AT_FINGERPRINT 10 /* a snapshot of another bundle */
#define N3_AT_SHAPE 11       /* the rest of a snapshot's head: its scope and length, its readers, health's nodes */
#define N3_AT_READER 12      /* a reader's readout or statistics */
#define N3_AT_DAYS 13        /* a local snapshot's days or own references */
#define N3_AT_REWARD 14      /* a reward: its entry, and the critic that judges it */

/* The block a device bundle (bundle.md, 17) needs, in bytes, with the cores its nodes may name: every check
 * n3_device_open makes, and nothing written. N3_ERR_BUNDLE for a bundle that cannot run, N3_ERR_UNSUPPORTED beyond what
 * n3 supports for one part or the formats (255 nights, health's sizes: bundle.md, 17), N3_ERR_ARGUMENT for a NULL
 * argument; and in `refusal`, when given, where it stopped (arithmetic.md, 16h). */
int n3_device_needs(const uint8_t *bundle, size_t len, const n3_cores_t *cores, size_t *bytes,
                    n3_refusal_t *refusal); /* @stable */
/* Opens a device bundle in `block`, `block_bytes` long and aligned to 8 (N3_DEVICE_BLOCK): lays the device out in it,
 * each region at the bundle's own size, every reader as its bundle gives it and its statistics empty, and gives the
 * device in `*device`. The bundle must outlive the device. Refused with nothing written, and `*device` unchanged: as
 * n3_device_needs for the bundle, N3_ERR_BUFFER for a block shorter than it says, N3_ERR_ARGUMENT for a NULL argument
 * or a block not aligned to 8; and in `refusal`, when given, where it stopped. A longer block leaves the rest
 * unused. */
int n3_device_open(void *block, size_t block_bytes, const uint8_t *bundle, size_t len, const n3_cores_t *cores,
                   n3_device_t **device, n3_refusal_t *refusal); /* @stable */
/* The wiring, by the names in the bundle: N3_ERR_MISSING for a name the device does not have, N3_ERR_ARGUMENT
 * when a reading's callback is wired to a frame input, or a frame's to a reading input. */
int n3_device_input(n3_device_t *device, const char *name, n3_read_t read, void *context); /* @stable */
int n3_device_frame(n3_device_t *device, const char *name, n3_fill_t fill, void *context); /* @experimental */
int n3_device_output(n3_device_t *device, const char *name, n3_act_t act, void *context); /* @stable */
/* An input's kind and shape (bundle.md, 17), for a firmware or binding that asks rather than reading the device:
 * the kind, 0 a reading or 1 a frame, written into `shape` as height, width and channels; N3_ERR_ARGUMENT for an
 * index outside the inputs, or a NULL argument. */
int n3_device_input_shape(const n3_device_t *device, uint8_t index, uint16_t shape[3]); /* @experimental */
/* 1 when the next tick reads this input, 0 when its sensor has nothing new by then (arithmetic.md, 16j): for a firmware
 * that starts a slow measurement before the tick that takes it. N3_ERR_ARGUMENT for an index outside the inputs. */
int n3_device_will_read(const n3_device_t *device, uint8_t index); /* @experimental */
/* Where an input or an output is in the report (its readings and decisions), by its name: >= 0, N3_ERR_MISSING for a
 * name the device does not have. A binding asks instead of reading the device. */
int n3_device_input_index(const n3_device_t *device, const char *name); /* @stable */
int n3_device_output_index(const n3_device_t *device, const char *name); /* @stable */
/* The tick its bundle was built for, in microseconds; 0 for no device. */
uint32_t n3_device_tick_us(const n3_device_t *device); /* @stable */
/* A feedback source's handle (>= 0) for n3_device_press, _target or _side. */
int n3_device_feedback(n3_device_t *device, const char *name); /* @stable */
#define N3_FEEDBACK_PRESS 0 /* a feedback source's kind (bundle.md, 17) */
#define N3_FEEDBACK_TARGET 1
#define N3_FEEDBACK_SIDE 2
/* A target source's target: "the value should be this now" (arithmetic.md, 16h and 16l); the last one given before a
 * tick counts. N3_ERR_ARGUMENT for a source of another kind or a value outside its output's range. From any one task
 * or interrupt (16d), as each feedback call below. */
int n3_device_target(n3_device_t *device, int feedback, int32_t value); /* @experimental */
/* A side source's side: +1 its output erred high, -1 low; the last before a tick counts. */
int n3_device_side(n3_device_t *device, int feedback, int side); /* @experimental */
/* What the device did and what it felt, for the critic of a reward (critics/reward.md): an act's handle and a reward's, by
 * name, N3_ERR_MISSING for one the device does not have. */
int n3_device_act_index(const n3_device_t *device, const char *name);    /* @experimental */
int n3_device_reward_index(const n3_device_t *device, const char *name); /* @experimental */
/* The device did the act once, and its object lay where a higher value of the output would have done more of it (+1), or a
 * lower one (-1), or the firmware does not know (0). Every call before a tick counts, the first 255 of an act. */
int n3_device_did(n3_device_t *device, int act, int toward); /* @experimental */
/* The device felt something good (above 0) or bad (below 0), -255 to 255 a call and a tick, whatever it is about. What is
 * felt before a tick adds up. */
int n3_device_reward(n3_device_t *device, int reward, int32_t felt); /* @experimental */
/* For an output that decides and has a reward (arithmetic.md, 16n). What became of its last decision: the class that was done
 * in its place, or N3_NO_DECISION for nothing, as the output was still busy with what it chose before. With no call, what was
 * decided was done. The last call before a tick counts. */
int n3_device_done(n3_device_t *device, int output, uint8_t done); /* @experimental */
/* What another class would have brought, -N3_WORTH_MAX to N3_WORTH_MAX in all, had it been chosen where the output last chose
 * something it carried out: the last call before a tick counts, and it teaches nothing once that choice's window ended.
 * Both calls: N3_ERR_ARGUMENT for an output without such a reward, or a class or an amount out of range. */
int n3_device_would(n3_device_t *device, int output, uint8_t instead, int32_t amount); /* @experimental */
/* Ends an acting output's teaching at the next tick (16l, taught). N3_ERR_MISSING for a name it does not have,
 * N3_ERR_ARGUMENT for an output that does not act. */
int n3_device_taught(n3_device_t *device, const char *output); /* @experimental */
/* For an acting output of a device given a copy, at the next tick: the unit looks and takes its own reference, so it
 * reads its sensors on the scale the copy was taught on (16i and 16l). Ask it where the unit will work. */
int n3_device_reference(n3_device_t *device, const char *output); /* @experimental */
/* For an acting output of a unit whose sensor at input `input` was replaced, at the next tick: that reference's look at
 * that input alone, every other input read as before (16l, "A reference for one input"). N3_ERR_MISSING for an
 * unknown output or input, or one its reader does not hear; N3_ERR_ARGUMENT for NULL or an output that decides. */
int n3_device_reference_input(n3_device_t *device, const char *output, const char *input); /* @experimental */
/* An output that acts's gains for the step its targets take (16l, "The step's gains"): n3_acting_gains on its reader, at
 * once. `n` is the reader's features and one. N3_ERR_MISSING for an unknown output, N3_ERR_ARGUMENT for one that
 * decides. */
int n3_device_gains(n3_device_t *device, const char *output, const uint16_t *gains, size_t n); /* @experimental */
/* n3_acting_input for an output that acts, after the tick: its readout and the deviation of each of its `n` features. */
int n3_device_acting_input(const n3_device_t *device, const char *output, int64_t *readout, int16_t *deviation,
                           size_t n); /* @experimental */
/* A press of a source: a correction of its output's last decision, or, for a source that comes late, of the one that stood
 * out most in that time (16e), naming the class the bundle gives the source, or "wrong" (arithmetic.md, 16h). Taken at the
 * next tick; presses of one source between two ticks count once. */
int n3_device_press(n3_device_t *device, int feedback); /* @stable */
/* A reset: its output's reader forgets to one `day` of presses (arithmetic.md, 16h). Taken at the next tick, before
 * that source's press. day must be a whole number of presses per day, at least 1. */
int n3_device_reset(n3_device_t *device, int feedback, uint32_t day); /* @stable */
/* A forget: its output's reader goes back to the readout its bundle gave it, and a natural reader's statistics
 * empty (16h). Taken at the next tick, before that source's reset and press. A device may offer both, from one source
 * or two: which one a person's gesture means is the firmware's. */
int n3_device_forget(n3_device_t *device, int feedback); /* @stable */
/* What the device learnt as a snapshot (arithmetic.md 16i, decisions 67 and 69): N3_SNAPSHOT_COPY, the readers'
 * readouts and statistics, for another unit; N3_SNAPSHOT_LOCAL, the same and the device's days and health's record
 * (16k), for the firmware to keep across restarts. Every field is written one by one and a SHA-256 seals the whole.
 * `out` may be NULL to probe the length, which `written` receives; N3_ERR_ARGUMENT
 * for another scope or a short `len`. */
int n3_device_snapshot(const n3_device_t *device, uint8_t scope, uint8_t *out, size_t len, size_t *written); /* @stable */
/* Takes a snapshot of either scope back, on a device opened from the same bundle, whole or not at all: N3_ERR_BUNDLE
 * for a damaged one, one of another bundle, or fields beyond what 16i (and, local, 16k) gives; N3_ERR_UNSUPPORTED for
 * a whole one of a version this runtime does not read; and then nothing changes. A local one also sets the days and
 * health's record and the mutes. On another unit the firmware then asks a reference of each output that acts
 * (n3_device_reference). `refusal`, when given, says where a refusal stopped (16i). */
int n3_device_load(n3_device_t *device, const uint8_t *in, size_t len, n3_refusal_t *refusal); /* @stable */
/* A radio message that another device of the project sent (arithmetic.md, 16h): the parts whose tables name its
 * sender hear it at the next tick. The last to arrive of each sender waits for that tick. N3_ERR_IGNORED for a
 * message nobody here hears, N3_ERR_MESSAGE for a malformed one, N3_ERR_UNSUPPORTED for one of a protocol version not
 * read. How it travelled, when and to whom, is the firmware's. Call it from the thread that ticks. */
int n3_device_hear(n3_device_t *device, const uint8_t *message, size_t len); /* @experimental */
/* One tick (arithmetic.md, 16h): `report_size` is the size of `report` as the caller was compiled, as openat2 takes
 * its struct's size: below the report's size at 1.0, N3_ERR_ARGUMENT with nothing changed and no tick taken; up to
 * this runtime's, the fields it covers (a release adds fields only at the end); above it, every known field is written
 * and the rest zeroed. N3_ERR_STATE while an input has no reading wired. */
int n3_device_tick(n3_device_t *device, n3_device_report_t *report, size_t report_size); /* @stable */
/* The experimental parts of the last tick (16h, 16g, 16l), valid until the next one, through calls of their own so no
 * experimental field sits in the stable report: the last night's health report (zero when no night ran at that tick,
 * or the device has no health); whether a window closed at that tick and, then, its report (1 if one did, else 0);
 * and the acting bits with each acting output's report (zero for the outputs that decide). */
#define N3_TOOK_TARGET 1 /* a feedback source's target was taken: a row while teaching, a step while acting */
#define N3_TOOK_SIDE 2   /* its side moved the readout */
#define N3_OUTPUT_ACTS 1
#define N3_OUTPUT_TAUGHT 2 /* its teaching ended before the tick */
#define N3_OUTPUT_REFERENCED 4
#define N3_OUTPUT_JUDGED 8 /* a reward moved its readout: a verdict, or a moment judged (16n) */
typedef struct {
    const uint8_t *feedback;          /* per feedback source: N3_TOOK_TARGET, N3_TOOK_SIDE */
    const uint8_t *outputs;           /* per output: N3_OUTPUT_* */
    const n3_acting_report_t *acting; /* per output, zero for the outputs that decide */
} n3_device_acting_report_t;
typedef struct {
    uint8_t n_rewards;
    /* in the bundle's order; of a project's critic, its side and whether it gave one; of an output that decides, whether a
     * moment was judged (n3_device_seen_reward says which) */
    const n3_reward_report_t *rewards;
} n3_device_rewards_t;

int n3_device_health(const n3_device_t *device, n3_health_report_t *health);                   /* @experimental */
int n3_device_window(const n3_device_t *device, n3_health_window_t *window);                   /* @experimental */
int n3_device_acting(const n3_device_t *device, n3_device_acting_report_t *acting);            /* @experimental */
int n3_device_rewards(const n3_device_t *device, n3_device_rewards_t *rewards);                /* @experimental */

/* --- seen from inside (arithmetic.md, 16m) ------------------------------------------------------------------------
 * Of the last tick, for a watcher: a device watched and one never watched do the same, bit for bit. What the calls point at
 * lies in the device's block and stands until the next tick or load. */
typedef struct {
    const int32_t *units;  /* what its front gave, every port in order, before it was coded */
    const uint8_t *keeps;  /* its front's state; of a core's, each array on a multiple of 8, in the order of its struct */
    size_t keeps_bytes;    /* 0 when it keeps none */
    uint16_t n_units;
    uint8_t looked; /* 1 when its input was looked at on that tick (16j), else 0 */
} n3_seen_node_t;

typedef struct {
    uint16_t n_features;
    uint8_t n_columns; /* its classes; 1 for an output that acts */
    uint8_t decided;   /* the class; 0 for an output that acts; N3_NO_DECISION: nothing usable was heard */
} n3_seen_output_t;

typedef struct {
    uint8_t took;  /* N3_TOOK_*: a press taken, and whether it changed the readout */
    uint8_t ago;   /* ticks before the reader's last tick that the moment it was about lies */
    uint8_t was;   /* what the readout, before the word, decides there; N3_NO_DECISION: it was about nothing */
    uint8_t named; /* the class the word named; N3_NO_DECISION for "wrong" about nothing */
} n3_seen_word_t;

typedef struct {
    uint32_t ago;    /* ticks before the last one that the moment judged lies */
    int32_t felt;    /* in all since, before it is cut to what a moment is judged by */
    int64_t before;  /* what its class was thought to be worth there, as a logit: 65,536 a unit of reward */
    int64_t after;   /* and is now */
    uint8_t chosen;  /* its class; N3_NO_DECISION: none was judged */
    uint8_t judged;  /* how many moments were, of which this is the last */
} n3_seen_reward_t;

int n3_device_seen_node(const n3_device_t *device, uint8_t node, n3_seen_node_t *seen); /* @experimental */
/* What each feature weighed in the decision, weighed[feature x columns + column], then what always weighs, a value a
 * column: a column's sum is what it was decided by. `n` is (features + 1) x columns; `weighed` NULL and `n` 0 for the
 * sizes alone. */
int n3_device_seen_output(const n3_device_t *device, uint8_t output, n3_seen_output_t *seen, int64_t *weighed,
                          size_t n); /* @experimental */
/* The part of that which people said, of an output that decides and has a reward: the rest it learnt by what it felt (16n).
 * As n3_device_seen_output, with both given; N3_ERR_ARGUMENT for another output. */
int n3_device_seen_output_said(const n3_device_t *device, uint8_t output, int64_t *weighed, size_t n); /* @experimental */
int n3_device_seen_word(const n3_device_t *device, uint8_t feedback, n3_seen_word_t *seen); /* @experimental */
/* Lends the device room for what each press of a source changes: when it takes one, it writes there what the moment the
 * press was about weighed before it, then what it weighs after, each as n3_device_seen_output gives them; zeros for a press
 * about no moment. `n` is 2 x (features + 1) x columns, of the output the source corrects. The room is the device's to write
 * until it is taken back (`room` NULL, `n` 0) or the device is opened again. N3_ERR_ARGUMENT for a source of targets or sides. */
int n3_device_watch_word(n3_device_t *device, uint8_t feedback, int64_t *room, size_t n); /* @experimental */
/* What a reward taught the output it judges, one that decides (16n), and room for what the moment judged weighed before and
 * after, lent as n3_device_watch_word's. N3_ERR_ARGUMENT for the reward of an output that acts. */
int n3_device_seen_reward(const n3_device_t *device, uint8_t reward, n3_seen_reward_t *seen);              /* @experimental */
int n3_device_watch_reward(n3_device_t *device, uint8_t reward, int64_t *room, size_t n); /* @experimental */
/* n ticks were skipped (16d): 1 when a heartbeat is due at the next tick, else 0. */
int n3_device_missed(n3_device_t *device, uint32_t n); /* @stable */

#ifdef __cplusplus
}
#endif

#endif /* N3_H */
