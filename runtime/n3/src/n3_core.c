/* A project's core run as a front plug-in (spec/front.md, 8). The blob, written by n3.core: the format, what the core keeps,
 * what it takes, what it gives, its settings, each in the order of the core's struct, on 4 bytes throughout. The core's
 * struct is filled from it on every tick, so nothing is kept but the state. */
#include "n3_core.h"
#include "n3_internal.h"

#include <string.h>

#define FORMAT 1u
#define KEPT_MAX (1u << 30)
#define ROUNDED8(bytes) (((bytes) + 7u) & ~(uint64_t)7u)
#define MEMBER_ROOM 16u /* what a member takes in the struct at most, on any target: a pointer, a count and their padding */

typedef struct {
    const n3_core_t *core;
    const uint8_t *blob;
    size_t len;
} opened_t;

typedef char opened_fits_a_front[sizeof(opened_t) <= N3_FRONT_PARAMS_BYTES ? 1 : -1];
typedef char names_fit_the_ports[N3_CORE_NAMES == N3_MAX_PORTS * N3_MAX_SEGMENTS ? 1 : -1];

/* Every array type of n3_core.h, whatever it points at. */
typedef struct {
    const void *at;
    uint32_t count;
} array_t;

typedef struct {
    const uint8_t *next;
    size_t left;
    int broken;
} place_t;

typedef struct {
    n3_frame_t takes;
    uint32_t names;
    uint32_t units[N3_CORE_NAMES], largest[N3_CORE_NAMES]; /* of each name it gives, which is cut at its largest */
    uint64_t kept;                                         /* bytes, each array on a multiple of 8 */
} sizes_t;

static const uint8_t width[] = {1, 1, 2, 2, 4, 4, 8, 8};

static uint32_t word(place_t *at)
{
    uint32_t value;
    if (at->left < 4) {
        at->broken = 1;
        return 0;
    }
    value = n3_rd32(at->next);
    at->next += 4, at->left -= 4;
    return value;
}

static const uint8_t *values(place_t *at, uint32_t count, uint8_t kind)
{
    const uint8_t *first = at->next;
    const uint64_t bytes = ((uint64_t)count * width[kind] + 3u) & ~(uint64_t)3u;
    if (bytes > at->left) {
        at->broken = 1;
        return NULL;
    }
    at->next += (size_t)bytes, at->left -= (size_t)bytes;
    return first;
}

/* An array it keeps: how many, and the values it starts from, NULL for 0. */
static const uint8_t *keep(place_t *at, const n3_core_member_t *member, uint32_t *count)
{
    *count = word(at);
    return word(at) != 0 ? values(at, *count, member->kind) : NULL;
}

static uint32_t length(const n3_core_member_t *list)
{
    uint32_t n = 0;
    while (list != NULL && list[n].name != NULL) {
        n++;
    }
    return n;
}

static uint32_t members(const n3_core_t *core)
{
    return length(core->settings) + length(core->keeps) + length(core->gives);
}

static void point(uint8_t *filled, const n3_core_member_t *member, const void *at, uint32_t count)
{
    array_t array;
    memset(&array, 0, sizeof array);
    array.at = at;
    array.count = count;
    memcpy(filled + member->at, &array, sizeof array);
}

static void set_number(uint8_t *filled, const n3_core_member_t *member, uint32_t value)
{
    if (width[member->kind] == 1) {
        filled[member->at] = (uint8_t)value;
    } else if (width[member->kind] == 2) {
        const uint16_t half = (uint16_t)value;
        memcpy(filled + member->at, &half, sizeof half);
    } else {
        memcpy(filled + member->at, &value, sizeof value);
    }
}

/* The core's struct from the blob; what it keeps in `state` and what it gives in `units`, NULL while there is neither.
 * 0 when the blob ends early or late. */
static int fill(const n3_core_t *core, const uint8_t *blob, size_t len, uint8_t *state, int32_t *units, uint8_t *filled,
                sizes_t *sizes)
{
    const uint32_t settings = length(core->settings), keeps = length(core->keeps);
    place_t at;
    uint32_t k, count;
    uint64_t given = 0;
    at.next = blob, at.left = len, at.broken = 0;
    memset(filled, 0, core->struct_bytes);
    memset(sizes, 0, sizeof *sizes);
    at.broken = word(&at) != FORMAT;
    for (k = 0; k < keeps && !at.broken; k++) {
        (void)keep(&at, &core->keeps[k], &count);
        point(filled, &core->keeps[k], state == NULL ? NULL : state + sizes->kept, count);
        sizes->kept += ROUNDED8((uint64_t)count * width[core->keeps[k].kind]);
    }
    sizes->takes.height = word(&at), sizes->takes.width = word(&at), sizes->takes.channels = word(&at);
    sizes->takes.count = sizes->takes.height * sizes->takes.width * sizes->takes.channels;
    sizes->names = length(core->gives);
    for (k = 0; k < sizes->names; k++) {
        sizes->units[k] = word(&at), sizes->largest[k] = word(&at);
        point(filled, &core->gives[k], units == NULL ? NULL : units + given, sizes->units[k]);
        given += sizes->units[k];
    }
    for (k = 0; k < settings; k++) {
        count = word(&at);
        if (core->settings[k].form == N3_CORE_NUMBER) {
            set_number(filled, &core->settings[k], count);
        } else {
            point(filled, &core->settings[k], values(&at, count, core->settings[k].kind), count);
        }
    }
    return !at.broken && at.left == 0;
}

const char *n3_core_refusal(const n3_core_t *core, const uint8_t *blob, size_t len)
{
    uint64_t filled[N3_CORE_MEMBERS * MEMBER_ROOM / 8];
    sizes_t sizes;
    uint32_t k;
    if (blob == NULL || ((uintptr_t)blob & 3u) != 0 || !fill(core, blob, len, NULL, NULL, (uint8_t *)filled, &sizes)) {
        return "its settings are cut, damaged or of another version of n3";
    }
    for (k = 0; k < sizes.names; k++) {
        if (sizes.units[k] == 0 || sizes.units[k] > N3_MAX_UNITS || sizes.largest[k] == 0 || sizes.largest[k] > INT32_MAX) {
            return "it gives a name no units, or more than a node holds";
        }
    }
    if (sizes.takes.height - 1u >= UINT16_MAX || sizes.takes.width - 1u >= UINT16_MAX ||
        sizes.takes.channels - 1u >= UINT16_MAX || sizes.kept > KEPT_MAX ||
        (uint64_t)sizes.takes.height * sizes.takes.width > UINT32_MAX / sizes.takes.channels) {
        return "it takes a frame, or keeps an array, of a size no device has";
    }
    return core->refuses != NULL ? core->refuses(filled, &sizes.takes) : NULL;
}

int n3_core_open(const n3_core_t *core, void *params, size_t params_len, const uint8_t *blob, size_t len,
                 n3_front_declared_t *declared)
{
    uint64_t filled[N3_CORE_MEMBERS * MEMBER_ROOM / 8];
    opened_t opened;
    sizes_t sizes;
    uint32_t k;
    if (params_len < sizeof opened) {
        return N3_ERR_UNSUPPORTED;
    }
    if (n3_core_refusal(core, blob, len) != NULL) {
        return N3_ERR_BUNDLE;
    }
    (void)fill(core, blob, len, NULL, NULL, (uint8_t *)filled, &sizes);
    opened.core = core, opened.blob = blob, opened.len = len;
    memcpy(params, &opened, sizeof opened);
    memset(declared, 0, sizeof *declared);
    declared->in_h = (uint16_t)sizes.takes.height;
    declared->in_w = (uint16_t)sizes.takes.width;
    declared->in_c = (uint16_t)sizes.takes.channels;
    declared->n_ports = (uint8_t)((sizes.names - 1u) / N3_MAX_SEGMENTS + 1u);
    for (k = 0; k < sizes.names; k++) {
        n3_front_port_t *port = &declared->ports[k / N3_MAX_SEGMENTS];
        port->port_id = (uint8_t)(k / N3_MAX_SEGMENTS + 1u);
        port->units = (uint16_t)(port->units + sizes.units[k]);
        port->largest = sizes.largest[k] > port->largest ? sizes.largest[k] : port->largest;
    }
    declared->state_bytes = (uint32_t)sizes.kept;
    declared->scratch_bytes = members(core) * MEMBER_ROOM + declared->state_bytes + 7u;
    return N3_OK;
}

void n3_core_start(const void *params, uint8_t *state)
{
    const opened_t *opened = (const opened_t *)params;
    const n3_core_member_t *member = opened->core->keeps;
    place_t at;
    at.next = opened->blob, at.left = opened->len, at.broken = 0;
    (void)word(&at);
    for (; member != NULL && member->name != NULL; member++) {
        uint32_t count;
        const uint8_t *from = keep(&at, member, &count);
        const size_t bytes = (size_t)count * width[member->kind], room = (size_t)ROUNDED8(bytes);
        memset(state, 0, room);
        if (from != NULL) {
            memcpy(state, from, bytes);
        }
        state += room;
    }
}

int n3_core_step(const void *params, const uint8_t *input, uint8_t *scratch, const uint8_t *before, uint8_t *after,
                 int32_t *units)
{
    const opened_t *opened = (const opened_t *)params;
    const n3_core_t *core = opened->core;
    uint8_t *filled = scratch + ((0u - (uintptr_t)scratch) & 7u); /* neither the scratch nor the states are aligned */
    uint8_t *state = filled + members(core) * MEMBER_ROOM;
    sizes_t sizes;
    uint32_t k, i;
    int32_t *unit = units;
    if (!fill(core, opened->blob, opened->len, state, units, filled, &sizes)) {
        return N3_ERR_BUNDLE;
    }
    if (sizes.kept != 0) {
        memcpy(state, before, (size_t)sizes.kept);
    }
    for (k = 0; k < sizes.names; k++) {
        memset(unit, 0, sizes.units[k] * sizeof *unit);
        unit += sizes.units[k];
    }
    sizes.takes.at = input;
    core->step(filled, &sizes.takes);
    for (k = 0, unit = units; k < sizes.names; unit += sizes.units[k], k++) {
        for (i = 0; i < sizes.units[k]; i++) {
            unit[i] = unit[i] > (int32_t)sizes.largest[k] ? (int32_t)sizes.largest[k] : unit[i];
        }
    }
    if (sizes.kept != 0) {
        memcpy(after, state, (size_t)sizes.kept);
    }
    return N3_OK;
}
