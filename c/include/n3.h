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

#define N3_MAX_LAYERS 4
#define N3_MAX_PORTS 4
#define N3_MAX_SEGMENTS 4
#define N3_MAX_SENDERS 16
#define N3_MAX_GROUPS 4

/* Registries (spec/protocol.md, section 2). */
#define N3_NODE_IMAGERY 1
#define N3_NODE_SOUND 2
#define N3_NODE_SOUND_BAND 3
#define N3_KIND_PORTS 1
#define N3_KIND_HEARTBEAT 2
#define N3_PORT_COLUMNAR 1
#define N3_PORT_WIDE 2
#define N3_HEADER_BYTES 8

/* Bundle tags (spec/bundle.md). */
#define N3_TAG_CORE 1
#define N3_TAG_PORTS 2
#define N3_TAG_RECEIVER 3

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

/* One round of listening: who was heard, and how many senders of each group. */
typedef struct {
    uint32_t heard;
    uint8_t present[N3_MAX_GROUPS];
} n3_round_t;

int n3_receiver_open(n3_receiver_t *receiver, const uint8_t *bundle, size_t len);

/* arithmetic.md, section 7: one code to z, in 1/64 of the unit's usual spread. */
int32_t n3_standardise(uint8_t code, uint16_t gain, int16_t offset);

/* `features` holds n_features values and belongs to the round from begin to decide. */
void n3_receiver_begin(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features);

/* Adds one sender's message. N3_ERR_MESSAGE if malformed; N3_ERR_IGNORED if it is not a ports message, comes
 * from an unknown sender, repeats a sender already heard this round, or does not have that sender's units. */
int n3_receiver_hear(const n3_receiver_t *receiver, n3_round_t *round, int32_t *features, const uint8_t *message,
                     size_t len);

/* Turns the sums into features (in place), fills n_classes logits and returns the decision (>= 0). */
int n3_receiver_decide(const n3_receiver_t *receiver, const n3_round_t *round, int32_t *features, int32_t *logits);

#ifdef __cplusplus
}
#endif

#endif /* N3_H */
