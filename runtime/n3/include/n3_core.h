/* A core: the computation of an intake as C of a project's own (spec/front.md, 8), one file that includes this header. Its
 * data is one struct, whose types say what each member is; what it does is in functions; and it says at its end that it is a
 * core, and which function does what. For <name>.c:
 *
 *     typedef struct {
 *         int32_t longest;            a setting: a number of 8 to 32 bits, or an array of them (n3_i32s_t)
 *         n3_kept_u16s_t ticks;       what it keeps from one tick to the next
 *         n3_units_t held;            what it gives
 *     } holds_t;
 *
 *     static void holds_step(const holds_t *holds, const n3_frame_t *takes) { ... }
 *
 *     N3_CORE(holds_t) holds_core = {
 *         .step = holds_step,
 *     };
 *
 * The intake that names the file states the same names in Python, with their values and how many there are; n³ compares the
 * two when the project is built, and fills the struct on each tick. */
#ifndef N3_CORE_H
#define N3_CORE_H

#include "n3.h"

#ifdef __cplusplus
extern "C" {
#endif

/* A critic, what judges a reward (spec/critics/reward.md, 11), is C of a project's own in the same way: its struct holds its
 * settings and what it keeps, and it says at its end that it is a critic.
 *
 *     static int bumps_judge(const bumps_t *bumps, const n3_told_t *told) { ... }
 *
 *     N3_CRITIC(bumps_t) bumps_critic = {
 *         .judge = bumps_judge,
 *     };
 */

/* What it takes on a tick: height x width x channels bytes, a row after another. */
typedef struct {
    const uint8_t *at;
    uint32_t count, height, width, channels;
} n3_frame_t;

/* An array of its settings, to be read. */
typedef struct { const int8_t *at; uint32_t count; } n3_i8s_t;
typedef struct { const uint8_t *at; uint32_t count; } n3_u8s_t;
typedef struct { const int16_t *at; uint32_t count; } n3_i16s_t;
typedef struct { const uint16_t *at; uint32_t count; } n3_u16s_t;
typedef struct { const int32_t *at; uint32_t count; } n3_i32s_t;
typedef struct { const uint32_t *at; uint32_t count; } n3_u32s_t;

/* What it keeps from one tick to the next: as the last tick left it, or, when ticks were skipped, nearer to what it started
 * from, as fast as its class states (`fades`; spec/arithmetic.md, 16j). A critic's fades after the tick that tells of them. */
typedef struct { int8_t *at; uint32_t count; } n3_kept_i8s_t;
typedef struct { uint8_t *at; uint32_t count; } n3_kept_u8s_t;
typedef struct { int16_t *at; uint32_t count; } n3_kept_i16s_t;
typedef struct { uint16_t *at; uint32_t count; } n3_kept_u16s_t;
typedef struct { int32_t *at; uint32_t count; } n3_kept_i32s_t;
typedef struct { uint32_t *at; uint32_t count; } n3_kept_u32s_t;
typedef struct { int64_t *at; uint32_t count; } n3_kept_i64s_t;
typedef struct { uint64_t *at; uint32_t count; } n3_kept_u64s_t;

/* What it gives, to be written on each tick: whole numbers from 0 up, and 0 where nothing is written. */
typedef struct { int32_t *at; uint32_t count; } n3_units_t;

/* What a core is, declared at its end as <name>_core:
 *   .step      does one tick, on what it takes
 *   .refusal   when some settings cannot run: asked before the first tick, with every count but nothing yet in what it takes,
 *              keeps and gives; NULL when all is well, else what is wrong, in words */
#define N3_CORE(type) \
    const struct { \
        void (*step)(const type *core, const n3_frame_t *takes); \
        const char *(*refusal)(const type *core, const n3_frame_t *takes); \
    }

/* What a critic is told on a tick: what was sensed on it, and what was done and felt since the last. */
typedef struct {
    const int32_t *reads; /* the readings the reward reads, in the order the project names them */
    const uint8_t *done;  /* per act, in the project's order: how many times, at most 255 */
    const int8_t *toward; /* per act: +1 its object lay where a higher value of the output would have done more of it, -1 a
                           * lower one, 0 not known */
    int32_t felt;         /* above 0 good, below 0 bad, -255 to 255; 0 nothing */
    uint32_t skipped;     /* the ticks that did not run just before this one: what was done and felt came before them */
    uint8_t n_reads, n_acts;
} n3_told_t;

/* What a critic is, declared at its end as <name>_critic:
 *   .judge     says which way the output erred: above 0 it was too high, below 0 too low, 0 it cannot say
 *   .refusal   as a core's, asked with the counts of reads and acts but nothing yet in them */
#define N3_CRITIC(type) \
    const struct { \
        int (*judge)(const type *critic, const n3_told_t *told); \
        const char *(*refusal)(const type *critic, const n3_told_t *told); \
    }

/* --- n³'s side: a core of any struct. `n3 build` writes this record under the core's own C. ------------------------------ */

#define N3_CORE_NUMBER 0 /* what a member is: a setting alone, an array of settings, an array kept, units */
#define N3_CORE_ARRAY 1
#define N3_CORE_KEPT 2
#define N3_CORE_UNITS 3
#define N3_CORE_I8 0 /* and of which numbers */
#define N3_CORE_U8 1
#define N3_CORE_I16 2
#define N3_CORE_U16 3
#define N3_CORE_I32 4
#define N3_CORE_U32 5
#define N3_CORE_I64 6
#define N3_CORE_U64 7
#define N3_CORE_MEMBERS 32 /* the most a core's struct holds */
#define N3_CORE_NAMES 16   /* the most it gives: N3_MAX_SEGMENTS scales in each of N3_MAX_PORTS ports */

typedef struct {
    const char *name;
    uint16_t at;
    uint8_t form, kind;
} n3_core_member_t;

/* `version` is of its C as it stood when it was built (front.md, 1); each list ends at a member without a name. */
struct n3_core {
    const char *name;
    uint16_t version, struct_bytes;
    void (*step)(const void *core, const n3_frame_t *takes);
    const char *(*refusal)(const void *core, const n3_frame_t *takes);
    const n3_core_member_t *settings, *keeps, *gives;
};

/* As a core, without anything it gives. */
struct n3_critic {
    const char *name;
    uint16_t version, struct_bytes;
    int (*judge)(const void *critic, const n3_told_t *told);
    const char *(*refusal)(const void *critic, const n3_told_t *told);
    const n3_core_member_t *settings, *keeps;
};

/* What is wrong with a blob for this core, or for this critic of so many reads and acts, in words, or NULL. */
const char *n3_core_refusal(const n3_core_t *core, const uint8_t *blob, size_t len);
const char *n3_critic_refusal(const n3_critic_t *critic, const uint8_t *blob, size_t len, uint8_t n_reads, uint8_t n_acts);

#ifdef __cplusplus
}
#endif

#endif /* N3_CORE_H */
