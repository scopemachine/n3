/* A core made for the tests, written by hand as `n3 build` writes one (n3_core.h; front.md, 8), and the golden node's
 * bundle with this core as its front. It takes the node's frames and gives its two ports: 216 units, each a byte of the
 * frame, and 36 that count the ticks. */
#ifndef N3_TEST_PROBE_CORE_H
#define N3_TEST_PROBE_CORE_H

#include <stddef.h>

#include "check.h"
#include "n3_core.h"
#include "n3_internal.h"

#define PROBE_STATE 8u /* what it keeps, a uint32, on a multiple of 8 */

typedef struct {
    n3_kept_u32s_t ticks;
    n3_units_t first, second, third, fourth, count;
} probe_t;

static int32_t probe_adds; /* to every byte it gives: with too much a unit passes its largest, with too little it is below 0 */

static void probe_step(const void *core, const n3_frame_t *takes)
{
    const probe_t *probe = (const probe_t *)core;
    const n3_units_t *bytes[4];
    uint32_t k, i, at = 0;
    bytes[0] = &probe->first, bytes[1] = &probe->second, bytes[2] = &probe->third, bytes[3] = &probe->fourth;
    for (k = 0; k < 4; k++) {
        for (i = 0; i < bytes[k]->count; i++, at++) {
            bytes[k]->at[i] = (int32_t)takes->at[at % takes->count] + probe_adds;
        }
    }
    probe->ticks.at[0]++;
    for (i = 0; i < probe->count.count; i++) {
        probe->count.at[i] = (int32_t)probe->ticks.at[0];
    }
}

static const char *probe_refusal(const void *core, const n3_frame_t *takes)
{
    (void)core;
    return takes->count == 196 ? NULL : "it takes frames of 196 bytes";
}

static const n3_core_member_t probe_keeps[] = {{"ticks", (uint16_t)offsetof(probe_t, ticks), N3_CORE_KEPT, N3_CORE_U32},
                                               {NULL, 0, 0, 0}};
static const n3_core_member_t probe_gives[] = {{"first", (uint16_t)offsetof(probe_t, first), N3_CORE_UNITS, N3_CORE_I32},
                                               {"second", (uint16_t)offsetof(probe_t, second), N3_CORE_UNITS, N3_CORE_I32},
                                               {"third", (uint16_t)offsetof(probe_t, third), N3_CORE_UNITS, N3_CORE_I32},
                                               {"fourth", (uint16_t)offsetof(probe_t, fourth), N3_CORE_UNITS, N3_CORE_I32},
                                               {"count", (uint16_t)offsetof(probe_t, count), N3_CORE_UNITS, N3_CORE_I32},
                                               {NULL, 0, 0, 0}};
static const n3_core_t probe = {"probe", 7, sizeof(probe_t), probe_step, probe_refusal, NULL, probe_keeps, probe_gives};
static const n3_core_t *const probe_list[] = {&probe};
static const n3_cores_t probe_cores = {probe_list, 1, NULL, 0};

static const uint32_t probe_blob[] = {2,                                     /* the format */
                                      1, 2, 1u << 31,                        /* it keeps one number, from 0, half of it a tick */
                                      14, 14, 1,                             /* what it takes */
                                      54, 255, 54, 255, 54, 255, 54, 255,    /* what it gives: units, their largest */
                                      36, 196 * 255};

static inline void probe_put32(uint8_t *at, uint32_t value)
{
    at[0] = (uint8_t)value;
    at[1] = (uint8_t)(value >> 8);
    at[2] = (uint8_t)(value >> 16);
    at[3] = (uint8_t)(value >> 24);
}

/* The golden node's bundle (node_v1, whose first section is its front) running the probe: its length in `out`. The header
 * keeps the input's shape and the ports it had, which the probe must then declare too. */
static inline size_t probe_node(uint8_t *out, const uint8_t *node, size_t len)
{
    const size_t header = N3_FRONT_HEADER_BYTES + 2u * N3_FRONT_PORT_BYTES, own = 16u + ((n3_rd32(node + 12) + 3u) & ~3u);
    uint8_t *front = out + 16;

    memcpy(out, node, 16u + header);
    probe_put32(out + 12, (uint32_t)(header + sizeof probe_blob));
    front[0] = (uint8_t)probe.version;
    front[2] = (uint8_t)strlen(probe.name);
    memset(front + 4, 0, N3_FRONT_NAME_MAX);
    memcpy(front + 4, probe.name, strlen(probe.name));
    n3_sha256((const uint8_t *)probe_blob, sizeof probe_blob, front + N3_FRONT_DIGEST_AT);
    probe_put32(front + 68, 6u * 16u + PROBE_STATE + 7u); /* its scratch: the struct's six members, what it keeps, aligned */
    probe_put32(front + 72, 0);                           /* a core states no cost */
    probe_put32(front + 76, PROBE_STATE);
    probe_put32(front + 80, sizeof probe_blob);
    memcpy(front + header, probe_blob, sizeof probe_blob);
    memcpy(front + header + sizeof probe_blob, node + own, len - own);
    return 16u + header + sizeof probe_blob + len - own;
}

#endif /* N3_TEST_PROBE_CORE_H */
