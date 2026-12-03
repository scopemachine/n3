/* A node and its tick (spec/arithmetic.md, sections 9, 11, 12, 12b, 14 and 16). */
#include <string.h>

#include "n3_internal.h"

#define Z_LIMIT 511
#define FNV_OFFSET 2166136261u
#define FNV_PRIME 16777619u
#define REPEATS_MAX 65535
#define STATE_MARK 0x6E33A11Cu /* "n3", then a pattern a blank or random state is unlikely to hold */

/* --- opening -------------------------------------------------------------------------------------------- */

static int open_policy(n3_node_t *node, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status = n3_open_section(&c, bundle, len, N3_TAG_POLICY);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 16, 4);
    if (f == NULL || f[2] == 0) {
        return N3_ERR_BUNDLE;
    }
    node->sender_id = f[0];
    node->node_type = f[1];
    node->heartbeat_ticks = f[2];
    node->period_tenths = f[3];
    node->change_threshold = n3_rd32(f + 4);
    node->front_version = n3_rd16(f + 8);
    node->shadow_version = n3_rd16(f + 10);
    node->stuck_ticks = n3_rd16(f + 12);
    node->rest_low = f[14];
    node->rest_high = f[15];
    return N3_OK;
}

/* Means lie within the range of z, so differences from them cannot overflow the sums that follow. */
static int means_in_range(const int16_t *mean, uint16_t units)
{
    uint16_t j;
    for (j = 0; mean != NULL && j < units; j++) {
        if (mean[j] < -Z_LIMIT || mean[j] > Z_LIMIT) {
            return 0;
        }
    }
    return mean != NULL;
}

static int open_novelty(n3_novelty_t *novelty, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status = n3_open_section(&c, bundle, len, N3_TAG_NOVELTY);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[0] == 0) {
        return N3_ERR_BUNDLE;
    }
    if (f[0] > N3_MAX_DIMS) {
        return N3_ERR_UNSUPPORTED;
    }
    novelty->dims = f[0];
    novelty->units = n3_rd16(f + 2);
    novelty->mean = (const int16_t *)(const void *)n3_take(&c, 2u * novelty->units, 4);
    novelty->basis = (const int8_t *)n3_take(&c, (size_t)novelty->dims * novelty->units, 4);
    return means_in_range(novelty->mean, novelty->units) && novelty->basis != NULL ? N3_OK : N3_ERR_BUNDLE;
}

static int open_projection(n3_projection_t *projection, n3_cursor_t *c)
{
    const uint8_t *f = n3_take(c, 8, 4);
    if (f == NULL || f[0] == 0) {
        return N3_ERR_BUNDLE;
    }
    projection->dims = f[0];
    projection->shift = (int8_t)f[1];
    projection->units = n3_rd16(f + 2);
    projection->mult = (int32_t)n3_rd32(f + 4);
    /* 252 x 1022 x 127 < 2^25: a left shift of up to 6 keeps the product within int32. */
    if (projection->dims > N3_MAX_DIMS || projection->units > N3_MAX_UNITS || projection->shift > 6) {
        return N3_ERR_UNSUPPORTED;
    }
    projection->mean = (const int16_t *)(const void *)n3_take(c, 2u * projection->units, 4);
    projection->matrix = (const int8_t *)n3_take(c, (size_t)projection->units * projection->dims, 4);
    return means_in_range(projection->mean, projection->units) && projection->matrix != NULL &&
                   projection->mult >= 0 && projection->shift >= -31
               ? N3_OK
               : N3_ERR_BUNDLE;
}

static int open_projections(n3_node_t *node, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    int status = n3_open_section(&c, bundle, len, N3_TAG_PROJECTIONS);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[0] != 2) {
        return N3_ERR_BUNDLE;
    }
    status = open_projection(&node->own, &c);
    return status != N3_OK ? status : open_projection(&node->partner, &c);
}

static int open_alarms(n3_node_t *node, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *f;
    uint8_t i;
    int status = n3_open_section(&c, bundle, len, N3_TAG_ALARMS);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[0] != 3) {
        return N3_ERR_BUNDLE;
    }
    for (i = 0; i < 3; i++) {
        n3_alarm_params_t *p = &node->alarms[i];
        f = n3_take(&c, 8, 4);
        if (f == NULL || f[0] > 31 || f[1] == 0 || f[1] > N3_MAX_WINDOW || f[2] == 0 || n3_rd16(f + 4) == 0) {
            return N3_ERR_BUNDLE;
        }
        p->shift = f[0];
        p->window = f[1];
        p->hold = f[2];
        p->k_sd = f[3];
        p->calibrate = n3_rd16(f + 4);
        p->n_levels = f[6];
        p->levels = (const uint32_t *)(const void *)n3_take(&c, 8u * p->n_levels, 4);
        if (p->levels == NULL) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

static int open_canaries(n3_node_t *node, const uint8_t *bundle, size_t len)
{
    n3_canaries_t *canaries = &node->canaries;
    n3_cursor_t c;
    const uint8_t *f;
    uint64_t inputs_len;
    int status = n3_open_section(&c, bundle, len, N3_TAG_CANARIES);
    if (status != N3_OK) {
        return status;
    }
    f = n3_take(&c, 4, 4);
    if (f == NULL || f[0] == 0 || !node->has_head || f[1] != node->head.n_classes) { /* read through the head */
        return N3_ERR_BUNDLE;
    }
    canaries->count = f[0];
    canaries->n_classes = f[1];
    canaries->threshold = f[2];
    canaries->steps = (uint16_t)(f[3] + 1u);
    if (canaries->steps > 1 && node->front.declared.state_bytes == 0) {
        return N3_ERR_BUNDLE; /* bundle.md, 12: one step per canary for a front that keeps no state */
    }
    canaries->input_bytes = (uint32_t)node->front.declared.in_h * node->front.declared.in_w * node->front.declared.in_c;
    inputs_len = (uint64_t)canaries->count * canaries->steps * canaries->input_bytes; /* beyond a 32-bit size_t */
    if (inputs_len > c.len - c.at) {
        return N3_ERR_BUNDLE;
    }
    canaries->inputs = n3_take(&c, (size_t)inputs_len, 4);
    canaries->recorded = n3_take(&c, (size_t)canaries->count * canaries->n_classes, 4);
    return canaries->inputs != NULL && canaries->recorded != NULL ? N3_OK : N3_ERR_BUNDLE;
}

/* An optional section: sets *has and turns "missing" into success. */
static int optional(int status, uint8_t *has)
{
    *has = status == N3_OK;
    return status == N3_ERR_MISSING ? N3_OK : status;
}

/* bundle.md, 13: a shadow is the same plug-in with the same input and ports. */
static int same_shape(const n3_front_t *a, const n3_front_t *b)
{
    const n3_front_declared_t *x = &a->declared, *y = &b->declared;
    uint8_t p;
    if (a->plugin != b->plugin || x->in_h != y->in_h || x->in_w != y->in_w || x->in_c != y->in_c ||
        x->n_ports != y->n_ports) {
        return 0;
    }
    for (p = 0; p < x->n_ports; p++) {
        if (x->ports[p].port_id != y->ports[p].port_id || x->ports[p].units != y->ports[p].units ||
            x->ports[p].largest != y->ports[p].largest) {
            return 0;
        }
    }
    return 1;
}

/* PORTS codes the front's ports: the same ids, in the same order, with the same units. */
static int ports_code_the_front(const n3_ports_t *ports, const n3_front_t *front)
{
    uint8_t p;
    if (ports->n_ports != front->declared.n_ports) {
        return 0;
    }
    for (p = 0; p < ports->n_ports; p++) {
        if (ports->ports[p].port_id != front->declared.ports[p].port_id ||
            ports->ports[p].units != front->declared.ports[p].units) {
            return 0;
        }
    }
    return 1;
}

static int parts_fit_together(const n3_node_t *node)
{
    const n3_receiver_t *peers = &node->peers;
    if (node->ports.units != node->units || node->novelty.units != node->units || node->front.units != node->units ||
        !ports_code_the_front(&node->ports, &node->front)) {
        return 0;
    }
    if (node->has_shadow && !same_shape(&node->front, &node->shadow)) {
        return 0;
    }
    if (node->has_peers && (peers->n_groups > 2 || (peers->group_units[0] != 0 && peers->group_units[0] != node->units))) {
        return 0;
    }
    if (node->has_projections &&
        (!node->has_peers || peers->n_groups != 2 || node->partner.units != peers->group_units[1] ||
         node->own.units != node->units || node->own.dims != node->partner.dims)) {
        return 0;
    }
    return 1;
}

/* Every sender the node listens to gets a slot for its last message (section 12). */
static int assign_kept_slots(n3_node_t *node)
{
    uint8_t i;
    memset(node->kept_slot, N3_NOT_KEPT, sizeof node->kept_slot);
    if (node->has_peers && node->peers.n_senders > N3_MAX_KEPT) {
        return N3_ERR_UNSUPPORTED;
    }
    for (i = 0; node->has_peers && i < node->peers.n_senders; i++) {
        node->kept_slot[i] = i;
    }
    return N3_OK;
}

/* A state buffer in the scratch, padded to 8 bytes. */
static size_t state_room(const n3_front_t *front)
{
    return ((size_t)front->declared.state_bytes + 7u) & ~(size_t)7u;
}

/* The scratch a front needs (front.md, 6): two state buffers (the state after a tick; a canary's two), then its own. */
static uint64_t front_scratch(const n3_front_t *front)
{
    return 2u * (uint64_t)state_room(front) + front->declared.scratch_bytes;
}

static int scratch_for(n3_node_t *node)
{
    uint64_t need = front_scratch(&node->front);
    if (node->has_shadow && front_scratch(&node->shadow) > need) {
        need = front_scratch(&node->shadow);
    }
    if (need > UINT32_MAX) {
        return N3_ERR_UNSUPPORTED;
    }
    node->scratch_bytes = (uint32_t)need;
    return N3_OK;
}

int n3_node_open(n3_node_t *node, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins)
{
    int status;

    if (node == NULL || bundle == NULL || plugins == NULL) {
        return N3_ERR_ARGUMENT;
    }
    memset(node, 0, sizeof *node);
    if ((status = n3_front_open(&node->front, plugins, bundle, len, N3_TAG_FRONT)) != N3_OK ||
        (status = n3_ports_open(&node->ports, bundle, len)) != N3_OK ||
        (status = optional(n3_head_open(&node->head, bundle, len, &node->front), &node->has_head)) != N3_OK ||
        (status = open_policy(node, bundle, len)) != N3_OK ||
        (status = n3_calibration_open(&node->calibration, bundle, len)) != N3_OK ||
        (status = open_novelty(&node->novelty, bundle, len)) != N3_OK ||
        (status = open_alarms(node, bundle, len)) != N3_OK ||
        (status = optional(n3_front_open(&node->shadow, plugins, bundle, len, N3_TAG_SHADOW), &node->has_shadow)) !=
            N3_OK ||
        (status = optional(n3_listener_open(&node->peers, bundle, len, N3_TAG_PEERS), &node->has_peers)) != N3_OK ||
        (status = optional(open_projections(node, bundle, len), &node->has_projections)) != N3_OK ||
        (status = optional(open_canaries(node, bundle, len), &node->has_canaries)) != N3_OK) {
        return status;
    }
    node->units = node->calibration.units;
    if (node->units > N3_MAX_UNITS ||
        (node->has_peers && node->peers.n_features > 2 * N3_MAX_UNITS)) {
        return N3_ERR_UNSUPPORTED;
    }
    if (!parts_fit_together(node)) {
        return N3_ERR_BUNDLE;
    }
    if ((status = assign_kept_slots(node)) != N3_OK) {
        return status;
    }
    if (node->has_peers && node->peers.n_classes != 0) {
        return N3_ERR_BUNDLE; /* deciding for the network is a resolver's job (bundle.md, section 10) */
    }
    n3_calibration_table(node->calibration.mean, node->calibration.spread, node->units, node->gain, node->offset);
    return scratch_for(node);
}

void n3_node_start(const n3_node_t *node, n3_node_state_t *state)
{
    uint8_t i;
    if (node == NULL || state == NULL) {
        return;
    }
    memset(state, 0, sizeof *state);
    state->check_due = 1;
    state->mark = STATE_MARK;
    (void)n3_front_start(&node->front, state->front_state, sizeof state->front_state);
    for (i = 0; i < 3; i++) {
        n3_alarm_rebase(&state->alarms[i], &node->alarms[i], node->alarms[i].n_levels ? 0 : -1);
    }
}

/* --- maintenance -------------------------------------------------------------------------------------------- */

/* The arguments every maintenance call and the tick need: a node, and a state that n3_node_start prepared. */
static int usable(const n3_node_t *node, const n3_node_state_t *state)
{
    if (node == NULL || state == NULL) {
        return N3_ERR_ARGUMENT;
    }
    return state->mark == STATE_MARK ? N3_OK : N3_ERR_STATE;
}

static const n3_front_t *active_front(const n3_node_t *node, const n3_node_state_t *state)
{
    return state->on_shadow ? &node->shadow : &node->front;
}

/* The node moves to its shadow front, which starts fresh: it did not run beside the front (front.md, 6). The fault flag
 * described the front it leaves (protocol.md, 5). */
static void use_shadow(const n3_node_t *node, n3_node_state_t *state)
{
    state->on_shadow = 1;
    state->front_fault = 0;
    (void)n3_front_start(&node->shadow, state->front_state, sizeof state->front_state);
}

/* front.md, 4: a step of the front in use that broke its contract flags the node until it changes front. */
static int noted(n3_node_state_t *state, int status)
{
    if (status == N3_ERR_FRONT) {
        state->front_fault = 1;
    }
    return status;
}

int n3_node_rollback(const n3_node_t *node, n3_node_state_t *state)
{
    const int status = usable(node, state);
    if (status != N3_OK) {
        return status;
    }
    if (!node->has_shadow) {
        return N3_ERR_MISSING;
    }
    if (!state->on_shadow) {
        use_shadow(node, state);
    }
    return N3_OK;
}

/* Canary i's units after its last input, its inputs run in order from a fresh state of its own in the scratch
 * (arithmetic.md, 14). A front with no state needs only the last input. */
static int canary_units(const n3_front_t *front, const n3_canaries_t *canaries, uint8_t i, uint8_t *scratch,
                        size_t scratch_len, int32_t *units)
{
    const size_t room = state_room(front);
    const uint8_t *input = canaries->inputs + (size_t)i * canaries->steps * canaries->input_bytes;
    uint8_t *before = scratch, *after = scratch + room, *swap;
    uint16_t s;
    int status;

    if (scratch_len < 2 * room) {
        return N3_ERR_BUFFER;
    }
    if (front->declared.state_bytes == 0) {
        return n3_front_run(front, input + (size_t)(canaries->steps - 1u) * canaries->input_bytes, scratch + 2 * room,
                            scratch_len - 2 * room, NULL, NULL, units);
    }
    (void)n3_front_start(front, before, room);
    for (s = 0; s < canaries->steps; s++) {
        status = n3_front_run(front, input + (size_t)s * canaries->input_bytes, scratch + 2 * room, scratch_len - 2 * room,
                              before, after, units);
        if (status != N3_OK) {
            return status;
        }
        swap = before;
        before = after;
        after = swap;
    }
    return N3_OK;
}

/* n3_canary_measure in a buffer of N3_MAX_UNITS units the caller owns: the tick lends its own. */
static int measure(const n3_node_t *node, int shadow, uint8_t first, uint8_t count, uint8_t *scratch,
                   size_t scratch_len, int32_t *units, uint32_t *distance)
{
    const n3_canaries_t *canaries;
    uint8_t now[N3_MAX_CLASSES], confidence;
    uint32_t sum = 0;
    uint8_t i, c;

    if (node == NULL || scratch == NULL || distance == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!node->has_canaries || (shadow && !node->has_shadow)) {
        return N3_ERR_MISSING;
    }
    canaries = &node->canaries;
    if (count == 0 || (unsigned)first + count > canaries->count) {
        return N3_ERR_ARGUMENT;
    }
    for (i = first; i < first + count; i++) {
        const uint8_t *recorded = canaries->recorded + (size_t)i * canaries->n_classes;
        const int status = canary_units(shadow ? &node->shadow : &node->front, canaries, i, scratch, scratch_len, units);
        if (status != N3_OK) {
            return status;
        }
        (void)n3_head_read(&node->head, units, now, &confidence);
        for (c = 0; c < canaries->n_classes; c++) {
            sum += (uint32_t)(now[c] > recorded[c] ? now[c] - recorded[c] : recorded[c] - now[c]);
        }
    }
    *distance += sum; /* at most 255 canaries x 32 classes x 255: no overflow */
    return N3_OK;
}

int n3_canary_measure(const n3_node_t *node, int shadow, uint8_t first, uint8_t count, uint8_t *scratch,
                      size_t scratch_len, uint32_t *distance)
{
    int32_t units[N3_MAX_UNITS];
    return measure(node, shadow, first, count, scratch, scratch_len, units, distance);
}

int n3_node_decide_canaries(const n3_node_t *node, n3_node_state_t *state, int shadow, uint32_t distance)
{
    const n3_canaries_t *canaries;
    uint32_t drift;
    const int status = usable(node, state);

    if (status != N3_OK) {
        return status;
    }
    if (!node->has_canaries) {
        return N3_ERR_MISSING;
    }
    if ((shadow != 0) != (state->on_shadow != 0)) {
        return N3_ERR_IGNORED; /* the measurement no longer describes the front in use */
    }
    canaries = &node->canaries;
    drift = (distance + canaries->count) / (2u * canaries->count);
    state->canary_drift = (uint8_t)(drift < 255u ? drift : 255u);
    state->canary_alarm = state->canary_drift > canaries->threshold;
    if (state->canary_alarm && node->has_shadow && !state->on_shadow) {
        use_shadow(node, state); /* a failed check rolls back at once */
    }
    return state->canary_drift;
}

/* The whole check through the front in use, for a node that has canaries. */
static int check_canaries(const n3_node_t *node, n3_node_state_t *state, uint8_t *scratch, size_t scratch_len,
                          int32_t *units)
{
    uint32_t distance = 0;
    const int status = measure(node, state->on_shadow, 0, node->canaries.count, scratch, scratch_len, units, &distance);

    if (status != N3_OK) {
        return noted(state, status);
    }
    state->check_due = 0; /* a whole check answers a due one */
    state->check_next = 0;
    return n3_node_decide_canaries(node, state, state->on_shadow, distance);
}

int n3_node_check_canaries(const n3_node_t *node, n3_node_state_t *state, uint8_t *scratch, size_t scratch_len)
{
    int32_t units[N3_MAX_UNITS];
    const int status = usable(node, state);

    if (status != N3_OK) {
        return status;
    }
    if (scratch == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!node->has_canaries) {
        return N3_ERR_MISSING;
    }
    return check_canaries(node, state, scratch, scratch_len, units);
}

int n3_node_canary_budget(const n3_node_t *node, n3_node_state_t *state, uint8_t budget)
{
    const int status = usable(node, state);
    if (status != N3_OK) {
        return status;
    }
    state->canary_budget = budget;
    return N3_OK;
}

/* Step 0 of a tick with a check due: the whole check, or the budget's share of it, in the tick's units. 1 once it
 * decided, 0 while it goes on, or an error. */
static int step_canaries(const n3_node_t *node, n3_node_state_t *state, uint8_t *scratch, size_t scratch_len,
                         int32_t *units)
{
    uint8_t count;
    int status;

    if (!node->has_canaries) {
        return 1;
    }
    if (state->canary_budget == 0) {
        status = check_canaries(node, state, scratch, scratch_len, units);
        return status < 0 ? status : 1;
    }
    if (state->check_next == 0 || state->check_shadow != state->on_shadow) { /* new, or the front changed */
        state->check_next = 0;
        state->check_distance = 0;
        state->check_shadow = state->on_shadow;
    }
    count = (uint8_t)(node->canaries.count - state->check_next);
    count = count < state->canary_budget ? count : state->canary_budget;
    status = measure(node, state->check_shadow, state->check_next, count, scratch, scratch_len, units,
                     &state->check_distance);
    if (status != N3_OK) {
        return noted(state, status); /* check_shadow is the front in use: a front change restarts the check */
    }
    state->check_next = (uint8_t)(state->check_next + count);
    if (state->check_next < node->canaries.count) {
        return 0;
    }
    state->check_next = 0;
    status = n3_node_decide_canaries(node, state, state->check_shadow, state->check_distance);
    return status < 0 ? status : 1;
}

static uint8_t sender_index(const n3_receiver_t *peers, uint8_t sender_id);

/* The listening index of sender_id, or N3_MAX_SENDERS if the node does not listen to it. */
static uint8_t listened_index(const n3_node_t *node, uint8_t sender_id)
{
    return node->has_peers ? sender_index(&node->peers, sender_id) : N3_MAX_SENDERS;
}

/* The peer-deviation alarm moves to the level for the peers now muted: level 0 with everyone in, level i with only the
 * i-th peer out, calibration again otherwise or when no such level is known (section 13). */
static void rebase_peer_alarm(const n3_node_t *node, n3_node_state_t *state)
{
    const n3_receiver_t *peers = &node->peers;
    uint8_t s, rank = 0, out = 0, out_rank = 0;
    for (s = 0; s < peers->n_senders; s++) {
        if (peers->senders[s].group == 0) {
            rank++;
            if ((state->muted >> s) & 1u) {
                out++;
                out_rank = rank;
            }
        }
    }
    n3_alarm_rebase(&state->alarms[N3_ALARM_PEER], &node->alarms[N3_ALARM_PEER], out == 0 ? 0 : out == 1 ? out_rank : -1);
}

static int set_muted(const n3_node_t *node, n3_node_state_t *state, uint8_t sender_id, int muted)
{
    const int status = usable(node, state);
    uint8_t index;
    uint32_t bit;
    if (status != N3_OK) {
        return status;
    }
    index = listened_index(node, sender_id);
    if (index >= N3_MAX_SENDERS) {
        return N3_ERR_MISSING;
    }
    bit = (uint32_t)1 << index;
    if (((state->muted & bit) != 0) == (muted != 0)) {
        return N3_OK;
    }
    state->muted = muted ? state->muted | bit : state->muted & ~bit;
    if (node->peers.senders[index].group == 0) {
        rebase_peer_alarm(node, state);
    }
    return N3_OK;
}

int n3_node_mute(const n3_node_t *node, n3_node_state_t *state, uint8_t sender_id)
{
    return set_muted(node, state, sender_id, 1);
}

int n3_node_unmute(const n3_node_t *node, n3_node_state_t *state, uint8_t sender_id)
{
    return set_muted(node, state, sender_id, 0);
}

void n3_node_recalibrate(const n3_node_t *node, n3_node_state_t *state)
{
    uint8_t i;
    if (usable(node, state) != N3_OK) {
        return;
    }
    for (i = 0; i < 3; i++) {
        n3_alarm_rebase(&state->alarms[i], &node->alarms[i], -1);
    }
}

int n3_node_publish(const n3_node_t *node, n3_node_state_t *state, uint8_t k, uint8_t *out, size_t out_len,
                    size_t *written)
{
    n3_header_t header;
    int status = usable(node, state);

    if (status != N3_OK) {
        return status;
    }
    if (out == NULL || written == NULL) {
        return N3_ERR_ARGUMENT;
    }
    header.sender_id = node->sender_id;
    header.node_type = node->node_type;
    header.sequence = state->counters.sequence;
    header.confidence = 0;
    header.kind = N3_KIND_CALIBRATION;
    header.trace_id = (uint16_t)(state->counters.ticks & 0xFFFF);
    status = n3_calibration_build(&node->calibration, &header, state->on_shadow ? node->shadow_version : node->front_version,
                                  k, out, out_len, written);
    if (status == N3_OK) {
        (void)n3_counters_transmitted(&state->counters, 0);
    }
    return status;
}

/* --- the tick ---------------------------------------------------------------------------------------------------- */

/* Section 12b: the input has repeated, not resting, for the stuck ticks (heartbeat_ticks when they are 0). */
static int stuck(const n3_node_t *node, const n3_node_state_t *state)
{
    return state->repeats >= (node->stuck_ticks != 0 ? node->stuck_ticks : node->heartbeat_ticks);
}

/* An alarm that has a source is still calibrating (protocol.md, flag bit 5). */
static int calibrating(const n3_node_t *node, const n3_node_state_t *state)
{
    const int has_peer_group = node->has_peers && node->peers.group_units[0] != 0;
    return !state->alarms[N3_ALARM_NOVELTY].calibrated || (has_peer_group && !state->alarms[N3_ALARM_PEER].calibrated) ||
           (node->has_projections && !state->alarms[N3_ALARM_CROSS].calibrated);
}

void n3_node_card(const n3_node_t *node, const n3_node_state_t *state, uint8_t card[N3_CARD_BYTES])
{
    uint16_t version;
    const n3_alarm_t *alarms;
    uint8_t i;

    if (usable(node, state) != N3_OK || card == NULL) {
        return;
    }
    version = state->on_shadow ? node->shadow_version : node->front_version;
    alarms = state->alarms;

    card[0] = (uint8_t)(version & 0xFF);
    card[1] = (uint8_t)(version >> 8);
    card[2] = (uint8_t)(node->shadow_version & 0xFF);
    card[3] = (uint8_t)(node->shadow_version >> 8);
    for (i = 0; i < 4; i++) {
        card[4 + i] = (uint8_t)((state->counters.ticks >> (8 * i)) & 0xFF);
    }
    card[8] = (uint8_t)(state->counters.sent & 0xFF);
    card[9] = (uint8_t)(state->counters.sent >> 8);
    card[10] = state->canary_drift;
    card[11] = (uint8_t)((n3_alarm_active(&alarms[N3_ALARM_NOVELTY]) ? N3_FLAG_NOVELTY : 0) |
                         (n3_alarm_active(&alarms[N3_ALARM_PEER]) ? N3_FLAG_PEER : 0) |
                         (n3_alarm_active(&alarms[N3_ALARM_CROSS]) ? N3_FLAG_CROSS : 0) |
                         (state->canary_alarm ? N3_FLAG_CANARY : 0) | (state->on_shadow ? N3_FLAG_SHADOW : 0) |
                         (calibrating(node, state) ? N3_FLAG_CALIBRATING : 0) |
                         (stuck(node, state) ? N3_FLAG_STUCK : 0) | (state->front_fault ? N3_FLAG_FRONT : 0));
    card[12] = node->period_tenths;
    for (i = 0; i < 3; i++) {
        card[13 + i] = n3_alarm_health(&alarms[i]);
    }
}

static void update_alarm(const n3_node_t *node, n3_node_state_t *state, int which, uint32_t score, n3_report_t *report)
{
    if (n3_alarm_update(&state->alarms[which], &node->alarms[which], score)) {
        report->fired |= (uint8_t)(1u << which);
    }
}

/* The node's z of the tick before; on its first tick, this tick's (section 12). */
static const int16_t *previous_z(const n3_node_state_t *state)
{
    return state->has_prev ? state->z_prev : state->z;
}

static uint32_t squared_distance(const int16_t *z, const int32_t *features, uint16_t units)
{
    uint32_t sum = 0;
    uint16_t j;
    for (j = 0; j < units; j++) {
        const int32_t diff = z[j] - features[j];
        sum += (uint32_t)(diff * diff);
    }
    return sum;
}

static uint32_t projected_distance(const int32_t *a, const int32_t *b, uint8_t dims)
{
    uint32_t sum = 0;
    uint8_t k;
    for (k = 0; k < dims; k++) {
        const int32_t diff = a[k] - b[k];
        sum += (uint32_t)(diff * diff);
    }
    return sum;
}

/* Section 12b: FNV-1a over the input; `repeats` counts the ticks it came back identical, unless it is resting (every
 * byte in the rest range). */
static void check_input(const n3_node_t *node, n3_node_state_t *state, const uint8_t *input)
{
    const n3_front_declared_t *d = &node->front.declared;
    const uint32_t bytes = (uint32_t)d->in_h * d->in_w * d->in_c;
    uint32_t h = FNV_OFFSET, i;
    int resting = node->rest_low <= node->rest_high;
    for (i = 0; i < bytes; i++) {
        h = (h ^ input[i]) * FNV_PRIME;
        resting = resting && input[i] >= node->rest_low && input[i] <= node->rest_high;
    }
    if (state->has_prev && h == state->input_hash && !resting) { /* not on the first tick */
        if (state->repeats < REPEATS_MAX) {
            state->repeats++;
        }
    } else {
        state->repeats = 0;
    }
    state->input_hash = h;
}

/* The listening sender index of a heard message's sender, or N3_MAX_SENDERS if it is not one the node listens to. */
static uint8_t sender_index(const n3_receiver_t *peers, uint8_t sender_id)
{
    uint8_t i;
    for (i = 0; i < peers->n_senders && peers->senders[i].id != sender_id; i++) {
    }
    return i < peers->n_senders ? i : N3_MAX_SENDERS;
}

static void keep(const n3_node_t *node, n3_node_state_t *state, uint8_t index, const uint8_t *message, size_t len)
{
    const uint8_t slot = node->kept_slot[index];
    if (slot == N3_NOT_KEPT) {
        return;
    }
    state->heard_at[slot] = state->counters.ticks;
    if (message != NULL && len <= N3_RADIO_FRAME_BYTES) {
        memcpy(state->kept[slot], message, len);
        state->kept_len[slot] = (uint8_t)len;
    }
}

/* Notes that a listened sender was heard, if it is one. */
static void heard_alive(const n3_node_t *node, n3_node_state_t *state, uint8_t sender_id)
{
    const uint8_t index = sender_index(&node->peers, sender_id);
    if (index < N3_MAX_SENDERS) {
        keep(node, state, index, NULL, 0);
    }
}

/* A message other than a ports message: a heartbeat proves every sender it lists alive, a decision its resolver. */
static void hear_other(const n3_node_t *node, n3_node_state_t *state, const uint8_t *message, size_t len)
{
    uint8_t count = 0, k;
    if (len == N3_DECISION_BYTES && message[5] == N3_KIND_DECISION) {
        heard_alive(node, state, message[0]);
    } else if (n3_heartbeat_check(message, len, NULL, &count) == N3_OK) {
        for (k = 0; k < count; k++) {
            heard_alive(node, state, message[N3_HEADER_BYTES + 1 + (size_t)k * N3_ENTRY_BYTES]);
        }
    }
}

/* This tick's messages: the partner's go into `round`; every sender's last ports message is kept, and any other message
 * notes when a sender was heard (section 12). */
static void hear(const n3_node_t *node, n3_node_state_t *state, const uint8_t *const *heard, const size_t *heard_len,
                 size_t n_heard, n3_round_t *round)
{
    const n3_receiver_t *peers = &node->peers;
    size_t i;

    n3_receiver_begin(peers, round, state->features);
    round->muted = state->muted;
    for (i = 0; i < n_heard; i++) {
        const uint32_t before = round->heard;
        if (heard[i] == NULL) {
            continue; /* nothing arrived in this slot */
        }
        if (n3_receiver_hear(peers, round, state->features, heard[i], heard_len[i]) == N3_OK) {
            uint8_t index = 0;
            while (!((round->heard & ~before) & ((uint32_t)1 << index))) {
                index++;
            }
            keep(node, state, index, heard[i], heard_len[i]);
        } else if (heard_len[i] > N3_HEADER_BYTES) {
            hear_other(node, state, heard[i], heard_len[i]);
        }
    }
    n3_receiver_means(peers, round, state->features);
}

/* Heard (any message) within 2 x heartbeat_ticks ticks (section 12). */
static int fresh(const n3_node_t *node, const n3_node_state_t *state, uint8_t slot)
{
    return state->heard_at[slot] != 0 && state->counters.ticks - state->heard_at[slot] <= 2u * node->heartbeat_ticks;
}

/* Starts a round over the kept messages of senders that are neither muted nor expired (sums only). */
static void hear_kept(const n3_node_t *node, n3_node_state_t *state, n3_round_t *round)
{
    const n3_receiver_t *peers = &node->peers;
    uint8_t slot;
    n3_receiver_begin(peers, round, state->features);
    round->muted = state->muted;
    for (slot = 0; slot < peers->n_senders; slot++) {
        if (state->kept_len[slot] != 0 && fresh(node, state, slot)) {
            (void)n3_receiver_hear(peers, round, state->features, state->kept[slot], state->kept_len[slot]);
        }
    }
}

/* The receiver rule over the fresh kept messages; returns how many peers of the node's kind it holds. */
static uint8_t pool_kept(const n3_node_t *node, n3_node_state_t *state)
{
    n3_round_t round;
    hear_kept(node, state, &round);
    n3_receiver_means(&node->peers, &round, state->features);
    return round.present[0];
}

/* Step 5: cross-modal distance when the partner is heard; peer deviation, over the kept messages, on ticks where the
 * node sends a ports message. Each against the closer of the node's messages this tick and the tick before. */
static void listen(const n3_node_t *node, n3_node_state_t *state, const uint8_t *const *heard, const size_t *heard_len,
                   size_t n_heard, int sends_ports, n3_report_t *report)
{
    const n3_receiver_t *peers = &node->peers;
    n3_round_t round;
    uint16_t j;

    hear(node, state, heard, heard_len, n_heard, &round);
    if (node->has_projections && round.present[1] != 0) {
        int32_t own[N3_MAX_DIMS], own_before[N3_MAX_DIMS], partner[N3_MAX_DIMS];
        uint32_t now, before, distance;
        for (j = 0; j < node->partner.units; j++) {
            state->partner_z[j] = (int16_t)state->features[peers->group_start[1] + j];
        }
        n3_project(&node->own, state->z, own);
        n3_project(&node->own, previous_z(state), own_before);
        n3_project(&node->partner, state->partner_z, partner);
        now = projected_distance(own, partner, node->own.dims);
        before = projected_distance(own_before, partner, node->own.dims);
        distance = before < now ? before : now;
        report->cross_distance = distance;
        report->valid |= N3_VALID_CROSS;
        update_alarm(node, state, N3_ALARM_CROSS, distance, report);
    }
    if (sends_ports && peers->group_units[0] != 0 && pool_kept(node, state) != 0) {
        const uint32_t now = squared_distance(state->z, state->features, node->units);
        const uint32_t before = squared_distance(previous_z(state), state->features, node->units);
        const uint32_t deviation = before < now ? before : now;
        report->peer_deviation = deviation;
        report->valid |= N3_VALID_PEER;
        update_alarm(node, state, N3_ALARM_PEER, deviation, report);
    }
}

static uint32_t squared_change(const n3_node_t *node, const n3_node_state_t *state)
{
    uint32_t change = 0;
    uint16_t j;
    for (j = 0; j < node->units; j++) {
        const int32_t diff = state->z[j] - state->z_sent[j];
        change += (uint32_t)(diff * diff);
    }
    return change;
}

/* Step 6's decision (section 11): it depends only on z, the class and the policy's state, so it is taken first. */
static int wants_ports(const n3_node_t *node, const n3_node_state_t *state, const n3_report_t *report)
{
    return !state->started || squared_change(node, state) > node->change_threshold || report->cls != state->class_sent;
}

/* Step 6: a ports message on change or surprise, or nothing (heartbeats are the device's, section 16c). */
static int transmit(const n3_node_t *node, n3_node_state_t *state, uint16_t trace, int sends_ports, uint8_t *out,
                    size_t out_len, size_t *written, n3_report_t *report)
{
    n3_header_t header;

    *written = 0;
    report->sent = 0;
    if (!sends_ports) {
        return N3_OK;
    }
    header.sender_id = node->sender_id;
    header.node_type = node->node_type;
    header.confidence = report->confidence;
    header.trace_id = trace;
    header.kind = N3_KIND_PORTS;
    header.sequence = n3_counters_transmitted(&state->counters, 1);
    memcpy(state->z_sent, state->z, sizeof state->z_sent);
    state->class_sent = report->cls;
    state->started = 1;
    report->sent = N3_KIND_PORTS;
    update_alarm(node, state, N3_ALARM_NOVELTY, report->novelty, report); /* novelty: on transmissions only */
    return n3_message_build(&node->ports, &header, state->codes, out, out_len, written);
}

int n3_node_sense(const n3_node_t *node, n3_node_state_t *state, const uint8_t *input, uint8_t *scratch,
                  size_t scratch_len, uint8_t *out, size_t out_len, size_t *written, n3_report_t *report)
{
    const n3_front_t *front;
    uint16_t trace;
    int32_t units[N3_MAX_UNITS];
    uint16_t j;
    size_t room;
    int status = usable(node, state);

    if (status != N3_OK && node != NULL && state != NULL) {
        return status;
    }
    if (status != N3_OK || input == NULL || scratch == NULL || out == NULL || written == NULL || report == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (state->in_tick) {
        return N3_ERR_STATE;
    }
    if (scratch_len < node->scratch_bytes || out_len < n3_message_size(&node->ports)) {
        return N3_ERR_BUFFER;
    }
    if (state->check_due) { /* step 0 (section 14) */
        if ((status = step_canaries(node, state, scratch, scratch_len, units)) < 0) {
            return status;
        }
        state->check_due = status == 1 ? 0 : 1;
    }
    front = active_front(node, state);
    room = state_room(front); /* the state after the step goes to the scratch's first buffer, kept on success (front.md, 6) */
    status = noted(state, n3_front_run(front, input, scratch + 2 * room, scratch_len - 2 * room, state->front_state,
                                       scratch, units));
    if (status == N3_OK) {
        status = n3_ports_encode(&node->ports, units, front->units, state->codes, sizeof state->codes);
    }
    if (status != N3_OK) {
        return status;
    }
    memcpy(state->front_state, scratch, front->declared.state_bytes);
    trace = n3_counters_tick(&state->counters);
    check_input(node, state, input);
    for (j = 0; j < node->units; j++) {
        state->z[j] = (int16_t)n3_standardise(state->codes[j], node->gain[j], node->offset[j]);
    }
    memset(report, 0, sizeof *report);
    report->cls = node->has_head ? (uint8_t)n3_head_read(&node->head, units, NULL, &report->confidence) : N3_NO_CLASS;
    report->novelty = n3_novelty(&node->novelty, state->z);
    status = transmit(node, state, trace, wants_ports(node, state, report), out, out_len, written, report);
    state->in_tick = 1;
    return status;
}

int n3_node_listen(const n3_node_t *node, n3_node_state_t *state, const uint8_t *const *heard, const size_t *heard_len,
                   size_t n_heard, n3_report_t *report)
{
    int status = usable(node, state);

    if (status != N3_OK && node != NULL && state != NULL) {
        return status;
    }
    if (status != N3_OK || report == NULL || (n_heard != 0 && (heard == NULL || heard_len == NULL))) {
        return N3_ERR_ARGUMENT;
    }
    if (!state->in_tick) {
        return N3_ERR_STATE;
    }
    if (node->has_peers) {
        listen(node, state, heard, heard_len, n_heard, report->sent == N3_KIND_PORTS, report);
        if (report->fired & ((1u << N3_ALARM_PEER) | (1u << N3_ALARM_CROSS))) {
            state->check_due = 1; /* the network noticed: check at the next tick */
        }
    }
    return N3_OK;
}

int n3_node_finish(const n3_node_t *node, n3_node_state_t *state, n3_report_t *report)
{
    int status = usable(node, state);

    if (status != N3_OK && node != NULL && state != NULL) {
        return status;
    }
    if (status != N3_OK || report == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!state->in_tick) {
        return N3_ERR_STATE;
    }
    n3_node_card(node, state, report->card);
    memcpy(state->z_prev, state->z, sizeof state->z_prev); /* step 7 */
    state->has_prev = 1;
    state->in_tick = 0;
    return N3_OK;
}

int n3_node_step(const n3_node_t *node, n3_node_state_t *state, const uint8_t *input, const uint8_t *const *heard,
                 const size_t *heard_len, size_t n_heard, uint8_t *scratch, size_t scratch_len, uint8_t *out,
                 size_t out_len, size_t *written, n3_report_t *report)
{
    int status;

    if (node != NULL && state != NULL && usable(node, state) == N3_OK) {
        if (state->in_tick) {
            return N3_ERR_STATE;
        }
        if (n_heard != 0 && (heard == NULL || heard_len == NULL)) {
            return N3_ERR_ARGUMENT; /* refused before the tick opens */
        }
    }
    status = n3_node_sense(node, state, input, scratch, scratch_len, out, out_len, written, report);
    if (status != N3_OK && (state == NULL || !state->in_tick)) {
        return status; /* refused before the front ran: nothing changed */
    }
    (void)n3_node_listen(node, state, heard, heard_len, n_heard, report);
    return status == N3_OK ? n3_node_finish(node, state, report) : (n3_node_finish(node, state, report), status);
}
