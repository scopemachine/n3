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

/* What it keeps from one tick to the next: as the last tick left it. */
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

/* --- n³'s side: a core as a front plug-in (front.md, 3). `n3 build` writes these records under the core's own C. ---------- */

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

/* A core of any struct; each list ends at a member without a name. */
typedef struct {
    uint16_t struct_bytes;
    void (*step)(const void *core, const n3_frame_t *takes);
    const char *(*refusal)(const void *core, const n3_frame_t *takes);
    const n3_core_member_t *settings, *keeps, *gives;
} n3_core_t;

/* What is wrong with a blob for this core, in words, or NULL. */
const char *n3_core_refusal(const n3_core_t *core, const uint8_t *blob, size_t len);

/* n3_front_plugin_t's open, for `core`, and its start and step, for any. */
int n3_core_open(const n3_core_t *core, void *params, size_t params_len, const uint8_t *blob, size_t len,
                 n3_front_declared_t *declared);
void n3_core_start(const void *params, uint8_t *state);
int n3_core_step(const void *params, const uint8_t *input, uint8_t *scratch, const uint8_t *before, uint8_t *after,
                 int32_t *units);

/* Defines `plugin`, the front plug-in that runs `core`. */
#define N3_CORE_PLUGIN(plugin, core, core_name, core_version) \
    static int plugin##_open(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared) \
    { \
        return n3_core_open(&(core), params, params_len, blob, len, declared); \
    } \
    const n3_front_plugin_t plugin = {N3_FRONT_PLUGIN_SIZES, .name = core_name, .version = core_version, \
                                      .open = plugin##_open, .start = n3_core_start, .step = n3_core_step}

#ifdef __cplusplus
}
#endif

#endif /* N3_CORE_H */
