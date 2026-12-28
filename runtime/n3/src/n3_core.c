/* A project's core, run (spec/front.md, 8), and its critic (spec/critics/reward.md, 11). The blob, written by n3e.core: the
 * format, what the core keeps and how it fades, what it takes, what it gives, its settings, each in the order of the core's
 * struct, on 4 bytes throughout. The core's struct is filled from it on every tick, so nothing is kept but the state. */
#include "n3_core.h"
#include "n3_internal.h"

#include <string.h>

#define FORMAT 2u
#define STARTS 1u /* what the blob says of an array kept: the values it starts from, else 0 */
#define FADES 2u  /* and the share it keeps a tick (arithmetic.md, 16j), else it stays */
#define KEPT_MAX (1u << 30)
#define ROUNDED8(bytes) (((bytes) + 7u) & ~(uint64_t)7u)
#define DAMAGED "its settings are cut, damaged or of another version of n3"
#define MEMBER_ROOM 16u /* what a member takes in the struct at most, on any target: a pointer, a count and their padding */

typedef struct {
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

/* An array it keeps. */
typedef struct {
    uint32_t count, says, share; /* says: STARTS, FADES */
    const uint8_t *starts;
} kept_t;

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

/* The blob past its format. */
static place_t place_in(const uint8_t *blob, size_t len)
{
    place_t at;
    at.next = blob, at.left = len, at.broken = 0;
    at.broken |= word(&at) != FORMAT;
    return at;
}

static kept_t keep(place_t *at, const n3_core_member_t *member)
{
    kept_t kept;
    kept.count = word(at), kept.says = word(at);
    kept.share = kept.says & FADES ? word(at) : 0;
    kept.starts = kept.says & STARTS ? values(at, kept.count, member->kind) : NULL;
    return kept;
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

/* What the blob says is kept, each array of it in `state` (NULL while there is none), and the bytes of them all. */
static uint64_t fill_kept(place_t *at, const n3_core_member_t *member, uint8_t *state, uint8_t *filled)
{
    uint64_t bytes = 0;
    for (; member != NULL && member->name != NULL && !at->broken; member++) {
        const kept_t kept = keep(at, member);
        at->broken |= (kept.says & ~(STARTS | FADES)) != 0;
        point(filled, member, state == NULL ? NULL : state + bytes, kept.count);
        bytes += ROUNDED8((uint64_t)kept.count * width[member->kind]);
    }
    return bytes;
}

static void fill_settings(place_t *at, const n3_core_member_t *member, uint8_t *filled)
{
    for (; member != NULL && member->name != NULL; member++) {
        const uint32_t value = word(at); /* the number, or how many */
        if (member->form == N3_CORE_NUMBER) {
            set_number(filled, member, value);
        } else {
            point(filled, member, values(at, value, member->kind), value);
        }
    }
}

/* What is kept as it is before the first tick, in `state`. */
static void start_kept(place_t *at, const n3_core_member_t *member, uint8_t *state)
{
    for (; member != NULL && member->name != NULL; member++) {
        const kept_t kept = keep(at, member);
        const size_t bytes = (size_t)kept.count * width[member->kind], room = (size_t)ROUNDED8(bytes);
        memset(state, 0, room);
        if (kept.starts != NULL) {
            memcpy(state, kept.starts, bytes);
        }
        state += room;
    }
}

/* The bit that says a number of this kind is below 0; none for a kind without. */
static uint64_t sign_bit(uint8_t kind)
{
    const int is_signed = kind == N3_CORE_I8 || kind == N3_CORE_I16 || kind == N3_CORE_I32 || kind == N3_CORE_I64;
    return is_signed ? (uint64_t)1 << (8u * width[kind] - 1u) : 0;
}

/* A number's rank among all of its kind, the least at 0: ranks are as far apart as the numbers, and have no sign. */
static uint64_t rank_of(const uint8_t *number, uint8_t kind)
{
    uint64_t value = 0;
    memcpy(&value, number, width[kind]); /* little-endian, as the blob */
    return value ^ sign_bit(kind);
}

/* What is kept, over skipped ticks (arithmetic.md, 16j): each number that fades, toward the one it started from. */
static void fade_kept(place_t *at, const n3_core_member_t *member, uint32_t skipped, uint8_t *state)
{
    static const uint8_t zero[8] = {0};
    for (; member != NULL && member->name != NULL; member++) {
        const kept_t kept = keep(at, member);
        const uint8_t bytes = width[member->kind];
        const uint64_t share = n3_share_over(kept.share, skipped);
        uint32_t i;
        for (i = 0; i < kept.count && (kept.says & FADES) != 0; i++) {
            uint8_t *number = state + (size_t)i * bytes;
            const uint64_t from = rank_of(kept.starts == NULL ? zero : kept.starts + (size_t)i * bytes, member->kind);
            const uint64_t now = rank_of(number, member->kind);
            const uint64_t left = now > from ? from + n3_faded(now - from, share) : from - n3_faded(from - now, share);
            const uint64_t value = left ^ sign_bit(member->kind);
            memcpy(number, &value, bytes);
        }
        state += (size_t)ROUNDED8((uint64_t)kept.count * bytes);
    }
}

/* The core's struct from the blob; what it keeps in `state` and what it gives in `units`, NULL while there is neither.
 * 0 when the blob ends early or late. */
static int fill(const n3_core_t *core, const uint8_t *blob, size_t len, uint8_t *state, int32_t *units, uint8_t *filled,
                sizes_t *sizes)
{
    place_t at = place_in(blob, len);
    uint32_t k;
    uint64_t given = 0;
    memset(filled, 0, core->struct_bytes);
    memset(sizes, 0, sizeof *sizes);
    sizes->kept = fill_kept(&at, core->keeps, state, filled);
    sizes->takes.height = word(&at), sizes->takes.width = word(&at), sizes->takes.channels = word(&at);
    sizes->takes.count = sizes->takes.height * sizes->takes.width * sizes->takes.channels;
    sizes->names = length(core->gives);
    for (k = 0; k < sizes->names; k++) {
        sizes->units[k] = word(&at), sizes->largest[k] = word(&at);
        point(filled, &core->gives[k], units == NULL ? NULL : units + given, sizes->units[k]);
        given += sizes->units[k];
    }
    fill_settings(&at, core->settings, filled);
    return !at.broken && at.left == 0;
}

const char *n3_core_refusal(const n3_core_t *core, const uint8_t *blob, size_t len)
{
    uint64_t filled[N3_CORE_MEMBERS * MEMBER_ROOM / 8];
    sizes_t sizes;
    uint32_t k;
    if (blob == NULL || ((uintptr_t)blob & 3u) != 0 || !fill(core, blob, len, NULL, NULL, (uint8_t *)filled, &sizes)) {
        return DAMAGED;
    }
    for (k = 0; k < sizes.names; k++) {
        if (sizes.units[k] == 0 || sizes.units[k] > N3_MAX_UNITS || sizes.largest[k] == 0 || sizes.largest[k] > INT32_MAX) {
            return "it gives a name no units, or more than a view holds";
        }
    }
    if (sizes.takes.height - 1u >= UINT16_MAX || sizes.takes.width - 1u >= UINT16_MAX ||
        sizes.takes.channels - 1u >= UINT16_MAX || sizes.kept > KEPT_MAX ||
        (uint64_t)sizes.takes.height * sizes.takes.width > UINT32_MAX / sizes.takes.channels) {
        return "it takes a frame, or keeps an array, of a size no device has";
    }
    return core->refusal(filled, &sizes.takes);
}

int n3_core_open(const n3_core_t *core, void *params, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    uint64_t filled[N3_CORE_MEMBERS * MEMBER_ROOM / 8];
    opened_t opened;
    sizes_t sizes;
    uint32_t k;
    if (n3_core_refusal(core, blob, len) != NULL) {
        return N3_ERR_BUNDLE;
    }
    (void)fill(core, blob, len, NULL, NULL, (uint8_t *)filled, &sizes);
    opened.blob = blob, opened.len = len;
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

void n3_core_start(const n3_core_t *core, const void *params, uint8_t *state)
{
    const opened_t *opened = (const opened_t *)params;
    place_t at = place_in(opened->blob, opened->len);
    start_kept(&at, core->keeps, state);
}

int n3_core_step(const n3_core_t *core, const void *params, const uint8_t *input, uint32_t skipped, uint8_t *scratch,
                 const uint8_t *before, uint8_t *after, int32_t *units)
{
    const opened_t *opened = (const opened_t *)params;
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
    if (skipped != 0) {
        place_t at = place_in(opened->blob, opened->len);
        fade_kept(&at, core->keeps, skipped, state);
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

/* --- a critic: the same blob, without what a core takes and gives --------------------------------------------------- */

static int fill_critic(const n3_critic_t *critic, const uint8_t *blob, size_t len, uint8_t *memory, uint8_t *filled,
                       uint64_t *kept)
{
    place_t at = place_in(blob, len);
    memset(filled, 0, critic->struct_bytes);
    *kept = fill_kept(&at, critic->keeps, memory, filled);
    fill_settings(&at, critic->settings, filled);
    return !at.broken && at.left == 0;
}

const char *n3_critic_refusal(const n3_critic_t *critic, const uint8_t *blob, size_t len, uint8_t n_reads, uint8_t n_acts)
{
    uint64_t filled[N3_CORE_MEMBERS * MEMBER_ROOM / 8], kept;
    n3_told_t told;
    if (blob == NULL || ((uintptr_t)blob & 3u) != 0 || !fill_critic(critic, blob, len, NULL, (uint8_t *)filled, &kept)) {
        return DAMAGED;
    }
    if (kept > KEPT_MAX) {
        return "it keeps an array of a size no device has";
    }
    memset(&told, 0, sizeof told);
    told.n_reads = n_reads, told.n_acts = n_acts;
    return critic->refusal(filled, &told);
}

int n3_critic_open(const n3_critic_t *critic, const uint8_t *blob, size_t len, uint8_t n_reads, uint8_t n_acts, size_t *bytes)
{
    uint64_t filled[N3_CORE_MEMBERS * MEMBER_ROOM / 8], kept;
    if (n3_critic_refusal(critic, blob, len, n_reads, n_acts) != NULL) {
        return N3_ERR_BUNDLE;
    }
    (void)fill_critic(critic, blob, len, NULL, (uint8_t *)filled, &kept);
    *bytes = (size_t)kept;
    return N3_OK;
}

void n3_critic_start(const n3_critic_t *critic, const uint8_t *blob, size_t len, uint8_t *memory)
{
    place_t at = place_in(blob, len);
    start_kept(&at, critic->keeps, memory);
}

int n3_critic_judge(const n3_critic_t *critic, const uint8_t *blob, size_t len, uint8_t *memory, const n3_told_t *told)
{
    uint64_t filled[N3_CORE_MEMBERS * MEMBER_ROOM / 8], kept;
    int side;
    if (!fill_critic(critic, blob, len, memory, (uint8_t *)filled, &kept)) {
        return 0;
    }
    side = critic->judge(filled, told);
    if (told->skipped != 0) {
        place_t at = place_in(blob, len);
        fade_kept(&at, critic->keeps, told->skipped, memory);
    }
    return (side > 0) - (side < 0);
}
