/* A view and its tick (spec/arithmetic.md, sections 9, 11, 12, 12b and 16). */
#include <string.h>

#include "n3_internal.h"

#define Z_LIMIT 511
#define FNV_OFFSET 2166136261u
#define FNV_PRIME 16777619u
#define REPEATS_MAX 65535
#define STATE_MARK 0x6E33A11Cu /* "n3", then a pattern a blank or random state is unlikely to hold */

/* --- opening -------------------------------------------------------------------------------------------- */

static int open_policy(n3_view_t *view, const uint8_t *bundle, size_t len)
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
    view->sender_id = f[0];
    view->sender_type = f[1];
    view->heartbeat_ticks = f[2];
    view->period_tenths = f[3];
    view->change_threshold = n3_rd32(f + 4);
    view->front_version = n3_rd16(f + 8); /* f + 10: reserved */
    view->stuck_ticks = n3_rd16(f + 12);
    view->rest_low = f[14];
    view->rest_high = f[15];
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
    if (projection->dims > N3_MAX_DIMS || projection->units > N3_MAX_PROJECTED || projection->shift > 6) {
        return N3_ERR_UNSUPPORTED;
    }
    projection->mean = (const int16_t *)(const void *)n3_take(c, 2u * projection->units, 4);
    projection->matrix = (const int8_t *)n3_take(c, (size_t)projection->units * projection->dims, 4);
    return means_in_range(projection->mean, projection->units) && projection->matrix != NULL &&
                   projection->mult >= 0 && projection->shift >= -31
               ? N3_OK
               : N3_ERR_BUNDLE;
}

static int open_projections(n3_view_t *view, const uint8_t *bundle, size_t len)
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
    status = open_projection(&view->own, &c);
    return status != N3_OK ? status : open_projection(&view->partner, &c);
}

static int open_alarms(n3_view_t *view, const uint8_t *bundle, size_t len)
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
        n3_alarm_params_t *p = &view->alarms[i];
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

/* An optional section: sets *has and turns "missing" into success. */
static int optional(int status, uint8_t *has)
{
    *has = status == N3_OK;
    return status == N3_ERR_MISSING ? N3_OK : status;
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

static int parts_fit_together(const n3_view_t *view)
{
    const n3_receiver_t *peers = &view->peers;
    uint16_t group0 = 0, group1 = 0;
    if (view->ports.units != view->units || view->novelty.units != view->units || view->front.units != view->units ||
        !ports_code_the_front(&view->ports, &view->front)) {
        return 0;
    }
    if (view->has_peers &&
        (peers->n_groups > 2 || n3_receiver_group_units(peers, 0, &group0) != N3_OK ||
         (group0 != 0 && group0 != view->units))) {
        return 0;
    }
    if (view->has_projections &&
        (!view->has_peers || peers->n_groups != 2 || n3_receiver_group_units(peers, 1, &group1) != N3_OK ||
         view->partner.units != group1 || view->own.units != view->units || view->own.dims != view->partner.dims)) {
        return 0;
    }
    return 1;
}

/* arithmetic.md, 11: each port's count is a byte of the message, and the message one radio frame. */
static uint8_t fits_a_frame(const n3_ports_t *ports)
{
    uint8_t p;
    for (p = 0; p < ports->n_ports; p++) {
        if (ports->ports[p].units > N3_MAX_PORT_UNITS) {
            return 0;
        }
    }
    return n3_message_size(ports) <= N3_RADIO_FRAME_BYTES;
}

/* A state buffer in the scratch, padded to 8 bytes. */
static uint64_t state_room(const n3_front_t *front)
{
    return ((uint64_t)front->declared.state_bytes + 7u) & ~(uint64_t)7u; /* past a 32-bit size_t at the top */
}

/* The scratch the front needs (front.md, 6): a state buffer for the state after the step, then its own. */
static int scratch_for(n3_view_t *view)
{
    const uint64_t need = state_room(&view->front) + view->front.declared.scratch_bytes;
    if (need > UINT32_MAX) {
        return N3_ERR_UNSUPPORTED;
    }
    view->scratch_bytes = (uint32_t)need;
    return N3_OK;
}

int n3_view_open(n3_view_t *view, const uint8_t *bundle, size_t len, const n3_cores_t *cores)
{
    int status;

    if (view == NULL || bundle == NULL || cores == NULL) {
        return N3_ERR_ARGUMENT;
    }
    memset(view, 0, sizeof *view);
    if ((status = n3_front_open(&view->front, bundle, len, cores)) != N3_OK ||
        (status = n3_ports_open(&view->ports, bundle, len)) != N3_OK ||
        (status = open_policy(view, bundle, len)) != N3_OK ||
        (status = n3_calibration_open(&view->calibration, bundle, len)) != N3_OK ||
        (status = open_novelty(&view->novelty, bundle, len)) != N3_OK ||
        (status = open_alarms(view, bundle, len)) != N3_OK ||
        (status = optional(n3_listener_open(&view->peers, bundle, len, N3_TAG_PEERS), &view->has_peers)) != N3_OK ||
        (status = optional(open_projections(view, bundle, len), &view->has_projections)) != N3_OK) {
        return status;
    }
    view->units = view->calibration.units;
    if (view->units > N3_MAX_UNITS) {
        return N3_ERR_UNSUPPORTED;
    }
    if (!parts_fit_together(view)) {
        return N3_ERR_BUNDLE;
    }
    if (view->has_peers && view->peers.n_classes != 0) {
        return N3_ERR_BUNDLE; /* deciding for the network is a reader's job (bundle.md, section 10) */
    }
    view->fits_frame = fits_a_frame(&view->ports);
    if (view->has_peers && !view->fits_frame) {
        return N3_ERR_BUNDLE; /* a peer of its units would have to fit one (arithmetic.md, 12) */
    }
    return scratch_for(view);
}

/* The state's memory, in order, each region aligned to its type: muted bits, four z rows, the table, the front's units
 * and codes, kept messages with their lengths and ticks, peers' features, the front's own state, a round. */
typedef struct {
    const n3_view_t *view;
    uint16_t n_kept, features;
    uint32_t front_state;
} view_sizes_t;

static view_sizes_t view_sizes(const n3_view_t *view)
{
    view_sizes_t sizes = {view, 0, 0, view->front.declared.state_bytes};
    if (view->has_peers) {
        sizes.n_kept = view->peers.n_senders;
        sizes.features = view->peers.n_features;
    }
    return sizes;
}

size_t n3_view_state_bytes(const n3_view_t *view)
{
    view_sizes_t sizes;
    uint64_t bytes;
    if (view == NULL) {
        return 0;
    }
    sizes = view_sizes(view);
    bytes = ((uint64_t)sizes.n_kept + 7u) / 8u + (4ull + 2ull) * 2ull * view->units + 4ull * view->front.units +
            view->units + (uint64_t)sizes.n_kept * N3_RADIO_FRAME_BYTES + sizes.n_kept + 4ull * sizes.n_kept + 4ull * sizes.features +
            sizes.front_state + n3_round_bytes(&view->peers) + 64u;
    return bytes > SIZE_MAX ? SIZE_MAX : (size_t)bytes; /* SIZE_MAX: no memory holds it */
}

int n3_view_start(const n3_view_t *view, n3_view_state_t *state, void *memory, size_t bytes)
{
    view_sizes_t sizes;
    uint8_t *at, i;
    const size_t need = view != NULL ? n3_view_state_bytes(view) : 0;
    if (view == NULL || state == NULL || memory == NULL || !n3_aligned8(memory)) {
        return N3_ERR_ARGUMENT;
    }
    if (bytes < need) {
        return N3_ERR_BUFFER;
    }
    sizes = view_sizes(view);
    memset(memory, 0, need);
    memset(state, 0, sizeof *state);
    at = memory;
    state->muted = at;
    at += (sizes.n_kept + 7u) / 8u;
    at = (uint8_t *)(((uintptr_t)at + 1u) & ~(uintptr_t)1u);
    state->z = (int16_t *)(void *)at;
    at += (size_t)4u * view->units * sizeof(int16_t);
    state->z_prev = state->z + view->units;
    state->z_sent = state->z_prev + view->units;
    state->partner_z = state->z_sent + view->units;
    state->gain = (uint16_t *)(void *)at;
    at += (size_t)view->units * sizeof(uint16_t);
    state->offset = (int16_t *)(void *)at;
    at += (size_t)view->units * sizeof(int16_t);
    n3_calibration_table(view->calibration.mean, view->calibration.spread, view->units, state->gain, state->offset);
    at = (uint8_t *)(((uintptr_t)at + 3u) & ~(uintptr_t)3u);
    state->units = (int32_t *)(void *)at;
    at += (size_t)view->front.units * sizeof(int32_t);
    state->codes = at;
    at += view->units;
    state->kept = at;
    at += (size_t)sizes.n_kept * N3_RADIO_FRAME_BYTES;
    state->kept_len = at;
    at += sizes.n_kept;
    at = (uint8_t *)(((uintptr_t)at + 3u) & ~(uintptr_t)3u);
    state->heard_at = (uint32_t *)(void *)at;
    at += (size_t)sizes.n_kept * sizeof(uint32_t);
    state->features = (int32_t *)(void *)at;
    at += (size_t)sizes.features * sizeof(int32_t);
    state->front_state = at;
    at += sizes.front_state;
    at = (uint8_t *)(((uintptr_t)at + 7u) & ~(uintptr_t)7u);
    state->round = at;
    state->mark = STATE_MARK;
    (void)n3_front_start(&view->front, state->front_state, sizes.front_state);
    for (i = 0; i < 3; i++) {
        n3_alarm_rebase(&state->alarms[i], &view->alarms[i], view->alarms[i].n_levels ? 0 : -1);
    }
    return N3_OK;
}

/* --- maintenance -------------------------------------------------------------------------------------------- */

/* The arguments every maintenance call and the tick need: a view, and a state that n3_view_start prepared. */
static int usable(const n3_view_t *view, const n3_view_state_t *state)
{
    if (view == NULL || state == NULL) {
        return N3_ERR_ARGUMENT;
    }
    return state->mark == STATE_MARK ? N3_OK : N3_ERR_STATE;
}

/* front.md, 4: a step of the front that broke its contract flags the view until it changes front. */
static int noted(n3_view_state_t *state, int status)
{
    if (status == N3_ERR_FRONT) {
        state->front_fault = 1;
    }
    return status;
}

static uint8_t sender_index(const n3_receiver_t *peers, uint8_t sender_id);

/* The listening index of sender_id, or before the first if the view does not listen to it. */
static uint8_t listened_index(const n3_view_t *view, uint8_t sender_id)
{
    return view->has_peers ? sender_index(&view->peers, sender_id) : 255;
}

/* The peer-deviation alarm moves to the level for the peers now muted: level 0 with everyone in, level i with only the
 * i-th peer out, calibration again otherwise or when no such level is known (section 13). */
static int muted_bit(const n3_view_state_t *state, uint8_t index)
{
    return (state->muted[index >> 3] >> (index & 7u)) & 1u;
}

static void rebase_peer_alarm(const n3_view_t *view, n3_view_state_t *state)
{
    const n3_receiver_t *peers = &view->peers;
    uint8_t s, rank = 0, out = 0, out_rank = 0;
    for (s = 0; s < peers->n_senders; s++) {
        n3_sender_t sender;
        if (n3_receiver_sender(peers, s, &sender) == N3_OK && sender.group == 0) {
            rank++;
            if (muted_bit(state, s)) {
                out++;
                out_rank = rank;
            }
        }
    }
    n3_alarm_rebase(&state->alarms[N3_ALARM_PEER], &view->alarms[N3_ALARM_PEER], out == 0 ? 0 : out == 1 ? out_rank : -1);
}

static int set_muted(const n3_view_t *view, n3_view_state_t *state, uint8_t sender_id, int muted)
{
    const int status = usable(view, state);
    uint8_t index;
    n3_sender_t sender;
    if (status != N3_OK) {
        return status;
    }
    index = listened_index(view, sender_id);
    if (index >= view->peers.n_senders) {
        return N3_ERR_MISSING;
    }
    if (muted_bit(state, index) == (muted != 0)) {
        return N3_OK;
    }
    state->muted[index >> 3] = (uint8_t)(state->muted[index >> 3] ^ (1u << (index & 7u)));
    if (n3_receiver_sender(&view->peers, index, &sender) == N3_OK && sender.group == 0) {
        rebase_peer_alarm(view, state);
    }
    return N3_OK;
}

int n3_view_mute(const n3_view_t *view, n3_view_state_t *state, uint8_t sender_id)
{
    return set_muted(view, state, sender_id, 1);
}

int n3_view_unmute(const n3_view_t *view, n3_view_state_t *state, uint8_t sender_id)
{
    return set_muted(view, state, sender_id, 0);
}

void n3_view_recalibrate(const n3_view_t *view, n3_view_state_t *state)
{
    uint8_t i;
    if (usable(view, state) != N3_OK) {
        return;
    }
    for (i = 0; i < 3; i++) {
        n3_alarm_rebase(&state->alarms[i], &view->alarms[i], -1);
    }
}

int n3_view_publish(const n3_view_t *view, n3_view_state_t *state, uint8_t k, uint8_t *out, size_t out_len,
                    size_t *written)
{
    n3_header_t header;
    int status = usable(view, state);

    if (status != N3_OK) {
        return status;
    }
    if (out == NULL || written == NULL) {
        return N3_ERR_ARGUMENT;
    }
    header.sender_id = view->sender_id;
    header.sender_type = view->sender_type;
    header.sequence = state->counters.sequence;
    header.kind = N3_KIND_CALIBRATION;
    header.trace_id = (uint16_t)(state->counters.ticks & 0xFFFF);
    status = n3_calibration_build(&view->calibration, &header, view->front_version, k, out, out_len, written);
    if (status == N3_OK) {
        (void)n3_counters_transmitted(&state->counters, 0);
    }
    return status;
}

/* --- the tick ---------------------------------------------------------------------------------------------------- */

/* Section 12b: the input has repeated, not resting, for the stuck ticks (heartbeat_ticks when they are 0). */
static int stuck(const n3_view_t *view, const n3_view_state_t *state)
{
    return state->repeats >= (view->stuck_ticks != 0 ? view->stuck_ticks : view->heartbeat_ticks);
}

/* An alarm that has a source is still calibrating (protocol.md, flag bit 5). */
static int calibrating(const n3_view_t *view, const n3_view_state_t *state)
{
    uint16_t group0 = 0;
    const int has_peer_group = view->has_peers && n3_receiver_group_units(&view->peers, 0, &group0) == N3_OK &&
                               group0 != 0;
    return !state->alarms[N3_ALARM_NOVELTY].calibrated || (has_peer_group && !state->alarms[N3_ALARM_PEER].calibrated) ||
           (view->has_projections && !state->alarms[N3_ALARM_CROSS].calibrated);
}

void n3_view_card(const n3_view_t *view, const n3_view_state_t *state, uint8_t card[N3_CARD_BYTES])
{
    const n3_alarm_t *alarms;
    uint8_t i;

    if (usable(view, state) != N3_OK || card == NULL) {
        return;
    }
    alarms = state->alarms;

    card[0] = (uint8_t)(view->front_version & 0xFF);
    card[1] = (uint8_t)(view->front_version >> 8);
    card[2] = 0; /* reserved (protocol.md, 5) */
    card[3] = 0;
    for (i = 0; i < 4; i++) {
        card[4 + i] = (uint8_t)((state->counters.ticks >> (8 * i)) & 0xFF);
    }
    card[8] = (uint8_t)(state->counters.sent & 0xFF);
    card[9] = (uint8_t)(state->counters.sent >> 8);
    card[10] = 0; /* reserved */
    card[11] = (uint8_t)((n3_alarm_active(&alarms[N3_ALARM_NOVELTY]) ? N3_FLAG_NOVELTY : 0) |
                         (n3_alarm_active(&alarms[N3_ALARM_PEER]) ? N3_FLAG_PEER : 0) |
                         (n3_alarm_active(&alarms[N3_ALARM_CROSS]) ? N3_FLAG_CROSS : 0) |
                         (calibrating(view, state) ? N3_FLAG_CALIBRATING : 0) |
                         (stuck(view, state) ? N3_FLAG_STUCK : 0) | (state->front_fault ? N3_FLAG_FRONT : 0));
    card[12] = view->period_tenths;
    for (i = 0; i < 3; i++) {
        card[13 + i] = n3_alarm_health(&alarms[i]);
    }
}

static void update_alarm(const n3_view_t *view, n3_view_state_t *state, int which, uint32_t score, n3_report_t *report)
{
    if (n3_alarm_update(&state->alarms[which], &view->alarms[which], score)) {
        report->fired |= (uint8_t)(1u << which);
    }
}

/* The view's z of the tick before; on its first tick, this tick's (section 12). */
static const int16_t *previous_z(const n3_view_state_t *state)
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
static void check_input(const n3_view_t *view, n3_view_state_t *state, const uint8_t *input)
{
    const n3_front_declared_t *d = &view->front.declared;
    const uint32_t bytes = (uint32_t)d->in_h * d->in_w * d->in_c;
    uint32_t h = FNV_OFFSET, i;
    int resting = view->rest_low <= view->rest_high;
    for (i = 0; i < bytes; i++) {
        h = (h ^ input[i]) * FNV_PRIME;
        resting = resting && input[i] >= view->rest_low && input[i] <= view->rest_high;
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

/* The listening sender index of a heard message's sender, or 255 if it is not one the view listens to. */
static uint8_t sender_index(const n3_receiver_t *peers, uint8_t sender_id)
{
    uint8_t i;
    for (i = 0; i < peers->n_senders; i++) {
        n3_sender_t sender;
        if (n3_receiver_sender(peers, i, &sender) != N3_OK || sender.id == sender_id) {
            return i;
        }
    }
    return 255;
}

static void keep(const n3_view_t *view, n3_view_state_t *state, uint8_t index, const uint8_t *message, size_t len)
{
    (void)view;
    state->heard_at[index] = state->counters.ticks;
    if (message != NULL && len <= N3_RADIO_FRAME_BYTES) {
        memcpy(state->kept + (size_t)index * N3_RADIO_FRAME_BYTES, message, len);
        state->kept_len[index] = (uint8_t)len;
    }
}

/* Notes that a listened sender was heard, if it is one. */
static void heard_alive(const n3_view_t *view, n3_view_state_t *state, uint8_t sender_id)
{
    const uint8_t index = sender_index(&view->peers, sender_id);
    if (index < view->peers.n_senders) {
        keep(view, state, index, NULL, 0);
    }
}

/* A message other than a ports message: a heartbeat proves every sender it lists alive, a decision its reader. */
static void hear_other(const n3_view_t *view, n3_view_state_t *state, const uint8_t *message, size_t len)
{
    uint8_t count = 0, k;
    if (len == N3_DECISION_BYTES && message[4] <= N3_PROTOCOL_VERSION && message[5] == N3_KIND_DECISION) {
        heard_alive(view, state, message[0]);
    } else if (n3_heartbeat_check(message, len, NULL, &count) == N3_OK) {
        for (k = 0; k < count; k++) {
            heard_alive(view, state, message[N3_HEADER_BYTES + 1 + (size_t)k * N3_ENTRY_BYTES]);
        }
    }
}

/* This tick's messages: the partner's go into `round`; every sender's last ports message is kept, and any other message
 * notes when a sender was heard (section 12). */
static void hear(const n3_view_t *view, n3_view_state_t *state, const uint8_t *const *heard, const size_t *heard_len,
                 size_t n_heard, n3_round_t *round)
{
    const n3_receiver_t *peers = &view->peers;
    size_t i;

    (void)n3_receiver_begin(peers, round, state->features, state->round, n3_round_bytes(peers));
    round->muted = state->muted;
    for (i = 0; i < n_heard; i++) {
        n3_header_t header;
        uint8_t index = 255;
        if (heard[i] == NULL) {
            continue; /* nothing arrived in this slot */
        }
        if (n3_receiver_hear(peers, round, state->features, heard[i], heard_len[i]) == N3_OK) {
            if (n3_message_check(heard[i], heard_len[i], &header) == N3_OK) {
                index = sender_index(peers, header.sender_id);
            }
            if (index < peers->n_senders) {
                keep(view, state, index, heard[i], heard_len[i]);
            }
        } else if (heard_len[i] > N3_HEADER_BYTES) {
            hear_other(view, state, heard[i], heard_len[i]);
        }
    }
    (void)n3_receiver_means(peers, round, state->features);
}

/* Heard (any message) within 2 x heartbeat_ticks ticks (section 12). */
static int fresh(const n3_view_t *view, const n3_view_state_t *state, uint8_t slot)
{
    return state->counters.ticks - state->heard_at[slot] <= 2u * view->heartbeat_ticks;
}

/* Starts a round over the kept messages of senders that are neither muted nor expired (sums only). */
static void hear_kept(const n3_view_t *view, n3_view_state_t *state, n3_round_t *round)
{
    const n3_receiver_t *peers = &view->peers;
    uint8_t slot;
    (void)n3_receiver_begin(peers, round, state->features, state->round, n3_round_bytes(peers));
    round->muted = state->muted;
    for (slot = 0; slot < peers->n_senders; slot++) {
        if (state->kept_len[slot] != 0 && fresh(view, state, slot)) {
            (void)n3_receiver_hear(peers, round, state->features, state->kept + (size_t)slot * N3_RADIO_FRAME_BYTES,
                                   state->kept_len[slot]);
        }
    }
}

/* The receiver rule over the fresh kept messages; returns how many peers of the view's kind it holds. */
static uint8_t pool_kept(const n3_view_t *view, n3_view_state_t *state)
{
    n3_round_t round;
    hear_kept(view, state, &round);
    n3_receiver_means(&view->peers, &round, state->features);
    return round.present[0];
}

/* Step 4: cross-modal distance when the partner is heard; peer deviation, over the kept messages, on ticks where the
 * view sends a ports message. Each against the closer of the view's messages this tick and the tick before. */
static void listen(const n3_view_t *view, n3_view_state_t *state, const uint8_t *const *heard, const size_t *heard_len,
                   size_t n_heard, int sends_ports, n3_report_t *report)
{
    const n3_receiver_t *peers = &view->peers;
    n3_round_t round;
    uint16_t j;

    hear(view, state, heard, heard_len, n_heard, &round);
    if (view->has_projections && round.present[1] != 0) {
        int32_t own[N3_MAX_DIMS], own_before[N3_MAX_DIMS], partner[N3_MAX_DIMS];
        uint32_t now, before, distance;
        uint16_t partner_start = 0;
        (void)n3_receiver_group_start(peers, 1, &partner_start);
        for (j = 0; j < view->partner.units; j++) {
            state->partner_z[j] = (int16_t)state->features[partner_start + j];
        }
        n3_project(&view->own, state->z, own);
        n3_project(&view->own, previous_z(state), own_before);
        n3_project(&view->partner, state->partner_z, partner);
        now = projected_distance(own, partner, view->own.dims);
        before = projected_distance(own_before, partner, view->own.dims);
        distance = before < now ? before : now;
        report->cross_distance = distance;
        report->valid |= N3_VALID_CROSS;
        update_alarm(view, state, N3_ALARM_CROSS, distance, report);
    }
    {
        uint16_t group0 = 0;
        if (sends_ports && n3_receiver_group_units(peers, 0, &group0) == N3_OK && group0 != 0 && pool_kept(view, state) != 0) {
            const uint32_t now = squared_distance(state->z, state->features, view->units);
            const uint32_t before = squared_distance(previous_z(state), state->features, view->units);
            const uint32_t deviation = before < now ? before : now;
            report->peer_deviation = deviation;
            report->valid |= N3_VALID_PEER;
            update_alarm(view, state, N3_ALARM_PEER, deviation, report);
        }
    }
}

static uint32_t squared_change(const n3_view_t *view, const n3_view_state_t *state)
{
    uint32_t change = 0;
    uint16_t j;
    for (j = 0; j < view->units; j++) {
        const int32_t diff = state->z[j] - state->z_sent[j];
        change += (uint32_t)(diff * diff);
    }
    return change;
}

/* Step 5's decision (section 11): it depends only on z and the policy's state, so it is taken first. */
static int wants_ports(const n3_view_t *view, const n3_view_state_t *state)
{
    return !state->started || squared_change(view, state) > view->change_threshold;
}

/* Step 5: a ports message on change, or nothing (heartbeats are the device's, section 16c); a view that fits no frame
 * goes through the policy alike and sends nothing (section 11). */
static int transmit(const n3_view_t *view, n3_view_state_t *state, uint16_t trace, int sends_ports, uint8_t *out,
                    size_t out_len, size_t *written, n3_report_t *report)
{
    n3_header_t header;

    *written = 0;
    report->sent = 0;
    if (!sends_ports) {
        return N3_OK;
    }
    memcpy(state->z_sent, state->z, (size_t)view->units * sizeof(int16_t));
    state->started = 1;
    update_alarm(view, state, N3_ALARM_NOVELTY, report->novelty, report); /* novelty: on the policy's changes only */
    if (!view->fits_frame) {
        return N3_OK;
    }
    header.sender_id = view->sender_id;
    header.sender_type = view->sender_type;
    header.trace_id = trace;
    header.kind = N3_KIND_PORTS;
    header.sequence = n3_counters_transmitted(&state->counters, 1);
    report->sent = N3_KIND_PORTS;
    return n3_message_build(&view->ports, &header, state->codes, out, out_len, written);
}

int n3_view_codes(const n3_view_t *view, const n3_view_state_t *state, n3_view_codes_t *codes)
{
    const int status = usable(view, state);

    if (status != N3_OK) {
        return status;
    }
    if (codes == NULL) {
        return N3_ERR_ARGUMENT;
    }
    codes->sender_id = view->sender_id;
    codes->units = view->units;
    codes->codes = state->started ? state->codes : NULL; /* the policy passes the first good tick, whatever z is */
    return N3_OK;
}

int n3_view_sense(const n3_view_t *view, n3_view_state_t *state, const n3_now_t *now, const uint8_t *input, uint8_t *scratch,
                  size_t scratch_len, uint8_t *out, size_t out_len, size_t *written, n3_report_t *report)
{
    const n3_front_t *front = view != NULL ? &view->front : NULL;
    uint16_t trace;
    uint16_t j;
    size_t room;
    int status = usable(view, state);

    if (status != N3_OK && view != NULL && state != NULL) {
        return status;
    }
    if (status != N3_OK || now == NULL || input == NULL || scratch == NULL || out == NULL || written == NULL ||
        report == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (state->in_tick) {
        return N3_ERR_STATE;
    }
    if (scratch_len < view->scratch_bytes || (view->fits_frame && out_len < n3_message_size(&view->ports))) {
        return N3_ERR_BUFFER;
    }
    /* The state after the step goes to the scratch's first buffer, kept on success (front.md, 6). */
    room = (size_t)state_room(front);
    status = noted(state, n3_front_run(front, input, now->skipped, scratch + room, scratch_len - room, state->front_state,
                                       scratch, state->units));
    if (status == N3_OK) {
        status = n3_ports_encode(&view->ports, state->units, front->units, state->codes, view->units);
    }
    if (status != N3_OK) {
        return status;
    }
    memcpy(state->front_state, scratch, front->declared.state_bytes);
    trace = n3_counters_at(&state->counters, now);
    check_input(view, state, input);
    for (j = 0; j < view->units; j++) {
        state->z[j] = (int16_t)n3_standardise(state->codes[j], state->gain[j], state->offset[j]);
    }
    memset(report, 0, sizeof *report);
    report->novelty = n3_novelty(&view->novelty, state->z);
    status = transmit(view, state, trace, wants_ports(view, state), out, out_len, written, report);
    state->in_tick = 1;
    return status;
}

int n3_view_listen(const n3_view_t *view, n3_view_state_t *state, const uint8_t *const *heard, const size_t *heard_len,
                   size_t n_heard, n3_report_t *report)
{
    int status = usable(view, state);

    if (status != N3_OK && view != NULL && state != NULL) {
        return status;
    }
    if (status != N3_OK || report == NULL || (n_heard != 0 && (heard == NULL || heard_len == NULL))) {
        return N3_ERR_ARGUMENT;
    }
    if (!state->in_tick) {
        return N3_ERR_STATE;
    }
    if (view->has_peers) {
        listen(view, state, heard, heard_len, n_heard, report->sent == N3_KIND_PORTS, report);
    }
    return N3_OK;
}

int n3_view_finish(const n3_view_t *view, n3_view_state_t *state, n3_report_t *report)
{
    int status = usable(view, state);

    if (status != N3_OK && view != NULL && state != NULL) {
        return status;
    }
    if (status != N3_OK || report == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (!state->in_tick) {
        return N3_ERR_STATE;
    }
    n3_view_card(view, state, report->card);
    memcpy(state->z_prev, state->z, (size_t)view->units * sizeof(int16_t)); /* step 6 */
    state->has_prev = 1;
    state->in_tick = 0;
    return N3_OK;
}

int n3_view_step(const n3_view_t *view, n3_view_state_t *state, const n3_now_t *now, const uint8_t *input,
                 const uint8_t *const *heard,
                 const size_t *heard_len, size_t n_heard, uint8_t *scratch, size_t scratch_len, uint8_t *out,
                 size_t out_len, size_t *written, n3_report_t *report)
{
    int status;

    if (view != NULL && state != NULL && usable(view, state) == N3_OK) {
        if (state->in_tick) {
            return N3_ERR_STATE;
        }
        if (n_heard != 0 && (heard == NULL || heard_len == NULL)) {
            return N3_ERR_ARGUMENT; /* refused before the tick opens */
        }
    }
    status = n3_view_sense(view, state, now, input, scratch, scratch_len, out, out_len, written, report);
    if (status != N3_OK && (state == NULL || !state->in_tick)) {
        return status; /* refused before the front ran: nothing changed */
    }
    (void)n3_view_listen(view, state, heard, heard_len, n_heard, report);
    return status == N3_OK ? n3_view_finish(view, state, report) : (n3_view_finish(view, state, report), status);
}
