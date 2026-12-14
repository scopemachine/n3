/* The device loop (arithmetic.md, 16h) on a device bundle (bundle.md, 17): the device laid out in the firmware's block
 * from the bundle (decision 68), the parts opened in place, the wiring by name, and a tick that takes the presses,
 * runs the night when due, samples the readings, runs the parts as 16c says and acts on the outputs that changed. */
#include <stdlib.h>
#include <string.h>

#include "n3_device.h"
#include "n3_internal.h"

#define HEAD_BYTES 16u
#define ROW_BYTES 4u
#define INPUT_BYTES 8u /* kind, reserved, height, width, channels (bundle.md, 17) */
#define FEEDBACK_BYTES (N3_DEVICE_NAME_BYTES + 4u)
#define KIND_NODE 1
#define KIND_READER 2
#define INPUT_READING 0
#define INPUT_FRAME 1
#define NOT_KEPT N3_DEVICE_NO_SLOT
#define SLOT_NONE 255

static void take_up_mutes(n3_device_t *d);

/* A name of the DEVICE section: 1 to 31 bytes, then zeros to 32. */
static int name_valid(const uint8_t *name)
{
    size_t length = 0, k;
    while (length < N3_DEVICE_NAME_BYTES && name[length] != 0) {
        length++;
    }
    if (length == 0 || length == N3_DEVICE_NAME_BYTES) {
        return 0;
    }
    for (k = length; k < N3_DEVICE_NAME_BYTES; k++) {
        if (name[k] != 0) {
            return 0;
        }
    }
    return 1;
}

/* The k-th of `count` names laid out every `stride` bytes whose text is `name`, or -1. */
static int find_name(const uint8_t *names, uint8_t count, size_t stride, const char *name)
{
    uint8_t k;
    if (name == NULL) {
        return -1;
    }
    for (k = 0; k < count; k++) {
        const uint8_t *candidate = names + (size_t)k * stride;
        size_t i = 0;
        while (i < N3_DEVICE_NAME_BYTES && candidate[i] == (uint8_t)name[i] && name[i] != '\0') {
            i++;
        }
        if (i < N3_DEVICE_NAME_BYTES && candidate[i] == 0 && name[i] == '\0') {
            return k;
        }
    }
    return -1;
}

static int names_distinct(const uint8_t *names, uint8_t count, size_t stride)
{
    uint8_t a, b;
    for (a = 0; a < count; a++) {
        if (!name_valid(names + (size_t)a * stride)) {
            return 0;
        }
        for (b = 0; b < a; b++) {
            if (memcmp(names + (size_t)a * stride, names + (size_t)b * stride, N3_DEVICE_NAME_BYTES) == 0) {
                return 0;
            }
        }
    }
    return 1;
}

static const uint8_t *input_table(const uint8_t *names, uint8_t n_inputs)
{
    return names + (size_t)n_inputs * N3_DEVICE_NAME_BYTES;
}

static const uint8_t *output_names(const uint8_t *names, uint8_t n_inputs)
{
    return input_table(names, n_inputs) + (size_t)n_inputs * INPUT_BYTES;
}

static const uint8_t *feedback_entries(const uint8_t *names, uint8_t n_inputs, uint8_t n_outputs)
{
    return output_names(names, n_inputs) + (size_t)n_outputs * N3_DEVICE_NAME_BYTES;
}

/* --- what a bundle needs: read and checked once, before anything is laid out ------------------------------------- */

/* The DEVICE section and what each part of the bundle turns out to be, as far as the layout and the checks need. */
typedef struct {
    const uint8_t *rows, *names;
    uint8_t device_id, n_parts, n_inputs, n_outputs, n_feedback, commissioning, mute, n_nodes, n_readers;
    uint8_t n_natural, n_acting;
    uint8_t input_kind[N3_DEVICE_MAX_NAMES];
    uint16_t input_shape[N3_DEVICE_MAX_NAMES][3];
    uint32_t input_bytes[N3_DEVICE_MAX_NAMES];
    uint32_t tick_us, day_ticks;
    uint8_t part_type[N3_MAX_HOSTED], part_ticks[N3_MAX_HOSTED], part_tenths[N3_MAX_HOSTED]; /* the Rhythm Machine's */
    uint8_t node_input[N3_MAX_HOSTED], node_part[N3_MAX_HOSTED], node_units[N3_MAX_HOSTED];
    uint8_t reader_part[N3_MAX_HOSTED], reader_kept[N3_MAX_HOSTED], reader_acting[N3_MAX_HOSTED];
    uint8_t reader_classes[N3_MAX_HOSTED], reader_side[N3_MAX_HOSTED]; /* n_classes; has a side step */
    size_t reader_bytes[N3_MAX_HOSTED]; /* a natural reader's statistics, or a reader that acts's rows */
    size_t node_state_bytes[N3_MAX_HOSTED], reader_state_bytes[N3_MAX_HOSTED], acting_bytes[N3_MAX_HOSTED];
    uint8_t reader_senders[N3_MAX_HOSTED];
    uint16_t refit_d;                   /* the largest d among them */
    uint8_t refit_classes;              /* the most classes among them */
    size_t scratch_bytes;               /* the largest a node's tick needs */
    size_t health_work_bytes;
    uint8_t output_reader[N3_DEVICE_MAX_NAMES], feedback_output[N3_DEVICE_MAX_NAMES];
    uint8_t feedback_class[N3_DEVICE_MAX_NAMES], feedback_kind[N3_DEVICE_MAX_NAMES];
} plan_t;

/* The DEVICE section's counts, rows and names, checked as bundle.md, 17 says. */
static int read_device_section(plan_t *p, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *head;
    uint8_t k;
    int status = n3_open_section(&c, bundle, len, N3_TAG_DEVICE);
    if (status != N3_OK) {
        return status == N3_ERR_MISSING ? N3_ERR_BUNDLE : status;
    }
    head = n3_take(&c, HEAD_BYTES, 4);
    if (head == NULL) {
        return N3_ERR_BUNDLE;
    }
    p->device_id = head[0];
    p->n_parts = head[1];
    p->n_inputs = head[2];
    p->n_outputs = head[3];
    p->n_feedback = head[4];
    p->commissioning = head[5];
    p->mute = head[6];
    p->tick_us = n3_rd32(head + 8);
    p->day_ticks = n3_rd32(head + 12);
    if (p->n_parts < 1 || p->n_parts > N3_MAX_HOSTED || p->n_inputs < 1 || p->n_inputs > N3_DEVICE_MAX_NAMES ||
        p->n_outputs > N3_DEVICE_MAX_NAMES || p->n_feedback > N3_DEVICE_MAX_NAMES || p->mute > N3_HEALTH_MUTE_DAY ||
        (p->mute != 0 && p->commissioning == 0) || head[7] != 0 || p->tick_us < 1 || p->day_ticks < 2) {
        return N3_ERR_BUNDLE;
    }
    p->rows = n3_take(&c, (size_t)p->n_parts * ROW_BYTES, 4);
    p->names = n3_take(&c, ((size_t)p->n_inputs + p->n_outputs) * N3_DEVICE_NAME_BYTES +
                               (size_t)p->n_inputs * INPUT_BYTES +
                               (size_t)p->n_feedback * FEEDBACK_BYTES, 4);
    if (p->rows == NULL || p->names == NULL || c.at != c.len ||
        !names_distinct(p->names, p->n_inputs, N3_DEVICE_NAME_BYTES) ||
        !names_distinct(output_names(p->names, p->n_inputs), p->n_outputs, N3_DEVICE_NAME_BYTES) ||
        !names_distinct(feedback_entries(p->names, p->n_inputs, p->n_outputs), p->n_feedback, FEEDBACK_BYTES)) {
        return N3_ERR_BUNDLE;
    }
    for (k = 0; k < p->n_inputs; k++) {
        const uint8_t *entry = input_table(p->names, p->n_inputs) + (size_t)k * INPUT_BYTES;
        const uint16_t height = n3_rd16(entry + 2), width = n3_rd16(entry + 4), channels = n3_rd16(entry + 6);
        uint64_t bytes;
        if (entry[0] > INPUT_FRAME || entry[1] != 0) {
            return N3_ERR_BUNDLE;
        }
        if (entry[0] == INPUT_READING && (height != 1 || width != 1 || channels != 1)) {
            return N3_ERR_BUNDLE;
        }
        if (entry[0] == INPUT_FRAME && (height == 0 || width == 0 || channels == 0)) {
            return N3_ERR_BUNDLE;
        }
        bytes = (uint64_t)height * width * channels;
        if (bytes > UINT32_MAX) {
            return N3_ERR_UNSUPPORTED; /* this runtime counts a frame's bytes in 32 bits */
        }
        p->input_kind[k] = entry[0];
        p->input_shape[k][0] = height;
        p->input_shape[k][1] = width;
        p->input_shape[k][2] = channels;
        p->input_bytes[k] = entry[0] == INPUT_FRAME ? (uint32_t)bytes : 0u;
    }
    for (k = 0; k < p->n_feedback; k++) {
        const uint8_t *entry = feedback_entries(p->names, p->n_inputs, p->n_outputs) +
                               (size_t)k * FEEDBACK_BYTES + N3_DEVICE_NAME_BYTES;
        if (entry[0] >= p->n_outputs || entry[2] > N3_FEEDBACK_SIDE || entry[3] != 0) {
            return N3_ERR_BUNDLE;
        }
        p->feedback_output[k] = entry[0];
        p->feedback_class[k] = entry[1];
        p->feedback_kind[k] = entry[2];
    }
    return N3_OK;
}

static int node_part_open(const plan_t *p, const uint8_t *row, const uint8_t *part, size_t part_len,
                          const n3_plugins_t *plugins, n3_node_t *node, n3_sampler_t *sampler)
{
    int status;
    if (row[2] >= p->n_inputs) {
        return N3_ERR_BUNDLE;
    }
    status = n3_node_open(node, part, part_len, plugins);
    if (status != N3_OK) {
        return status;
    }
    if (node->sender_id != row[1]) {
        return N3_ERR_BUNDLE;
    }
    if (p->input_kind[row[2]] == INPUT_FRAME) {
        status = n3_sampler_open(sampler, part, part_len);
        if (status == N3_OK) {
            return N3_ERR_BUNDLE; /* a node of a frame has no SAMPLER section */
        }
        if (status != N3_ERR_MISSING) {
            return status;
        }
        if (node->front.declared.in_h != p->input_shape[row[2]][0] ||
            node->front.declared.in_w != p->input_shape[row[2]][1] ||
            node->front.declared.in_c != p->input_shape[row[2]][2]) {
            return N3_ERR_BUNDLE; /* its front's input shape is its frame's */
        }
        sampler->low = 0;
        sampler->count = 0;
        sampler->table = NULL;
        return N3_OK;
    }
    status = n3_sampler_open(sampler, part, part_len);
    return status == N3_ERR_MISSING ? N3_ERR_BUNDLE : status;
}

static int reader_part_open(const plan_t *p, const uint8_t *row, const uint8_t *part, size_t part_len,
                            n3_reader_t *reader)
{
    const int status = n3_reader_open(reader, part, part_len);
    if (row[2] >= p->n_outputs || p->output_reader[row[2]] != SLOT_NONE) {
        return N3_ERR_BUNDLE;
    }
    if (status != N3_OK) {
        return status;
    }
    return reader->sender_id == row[1] ? N3_OK : N3_ERR_BUNDLE;
}

static int learns_as(const n3_reader_t *reader, uint8_t kind)
{
    return reader->learns && reader->kind == kind;
}

/* A node's part: what the layout needs of it. */
static int survey_node(plan_t *p, const uint8_t *row, const uint8_t *part, size_t part_len,
                       const n3_plugins_t *plugins)
{
    n3_node_t node;
    n3_sampler_t sampler;
    const uint8_t k = p->n_nodes;
    const int status = node_part_open(p, row, part, part_len, plugins, &node, &sampler);
    if (status != N3_OK) {
        return status;
    }
    p->part_type[p->node_part[k]] = node.node_type;
    p->part_ticks[p->node_part[k]] = node.heartbeat_ticks;
    p->part_tenths[p->node_part[k]] = node.period_tenths;
    p->node_input[k] = row[2];
    p->node_units[k] = node.units > UINT8_MAX ? 0 : (uint8_t)node.units;
    if (node.units > UINT8_MAX && p->commissioning > 0) {
        return N3_ERR_UNSUPPORTED;
    }
    if (node.scratch_bytes > p->scratch_bytes) {
        p->scratch_bytes = node.scratch_bytes;
    }
    p->node_state_bytes[k] = n3_node_state_bytes(&node);
    p->n_nodes++;
    return N3_OK;
}

/* A reader's part: the statistics or rows it keeps, at its own shape. */
static int survey_reader(plan_t *p, const uint8_t *row, const uint8_t *part, size_t part_len)
{
    n3_reader_t reader;
    const uint8_t k = p->n_readers;
    const int status = reader_part_open(p, row, part, part_len, &reader);
    uint16_t d;
    if (status != N3_OK) {
        return status;
    }
    p->part_type[p->reader_part[k]] = N3_SENDER_READER;
    p->part_ticks[p->reader_part[k]] = reader.heartbeat_ticks;
    p->part_tenths[p->reader_part[k]] = reader.period_tenths;
    p->reader_kept[k] = p->reader_acting[k] = NOT_KEPT;
    p->reader_bytes[k] = 0;
    p->reader_classes[k] = reader.receiver.n_classes;
    p->reader_side[k] = reader.act.side_step != 0;
    d = (uint16_t)(reader.receiver.n_features + 1u);
    if (learns_as(&reader, N3_LEARN_NATURAL)) {
        p->reader_kept[k] = p->n_natural++;
        p->reader_bytes[k] = n3_natural_bytes(&reader);
    } else if (learns_as(&reader, N3_LEARN_ACTS)) {
        p->reader_acting[k] = p->n_acting++;
        p->reader_bytes[k] = n3_rows_bytes(&reader);
    }
    if (p->reader_bytes[k] != 0) {
        if (d > p->refit_d) {
            p->refit_d = d;
        }
        if (reader.receiver.n_classes > p->refit_classes) {
            p->refit_classes = reader.receiver.n_classes;
        }
    }
    p->reader_state_bytes[k] = n3_reader_state_bytes(&reader);
    p->acting_bytes[k] = n3_acting_bytes(&reader);
    p->reader_senders[k] = reader.receiver.n_senders;
    p->output_reader[row[2]] = k;
    p->n_readers++;
    return N3_OK;
}

/* bundle.md, 17: a press for an output that decides ("wrong" among two classes, or a class its reader has); a target
 * or a side for one that acts, naming no class; a side only with a side step, and one side source an output. */
static int feedback_fits(const plan_t *p, uint8_t f)
{
    const uint8_t r = p->output_reader[p->feedback_output[f]];
    const uint8_t named = p->feedback_class[f], kind = p->feedback_kind[f];
    uint8_t g;
    if (p->reader_acting[r] != NOT_KEPT) {
        if (kind == N3_FEEDBACK_PRESS || named != 0 || (kind == N3_FEEDBACK_SIDE && !p->reader_side[r])) {
            return 0;
        }
        for (g = 0; g < f; g++) {
            if (kind == N3_FEEDBACK_SIDE && p->feedback_kind[g] == N3_FEEDBACK_SIDE &&
                p->feedback_output[g] == p->feedback_output[f]) {
                return 0;
            }
        }
        return 1;
    }
    return kind == N3_FEEDBACK_PRESS && (named == 0 ? p->reader_classes[r] == 2 : named <= p->reader_classes[r]);
}

/* The parts in the order of their rows, each from its PART section. */
static int survey_parts(plan_t *p, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins)
{
    uint8_t k;
    for (k = 0; k < p->n_parts; k++) {
        const uint8_t *row = p->rows + (size_t)k * ROW_BYTES, *part;
        size_t part_len;
        int status;
        if (row[3] != 0 || row[1] == p->device_id || (k > 0 && row[1] <= p->rows[(size_t)(k - 1) * ROW_BYTES + 1])) {
            return N3_ERR_BUNDLE;
        }
        status = n3_bundle_section(bundle, len, (uint16_t)(N3_TAG_PART + k), &part, &part_len);
        if (status != N3_OK) {
            return status == N3_ERR_MISSING ? N3_ERR_BUNDLE : status;
        }
        if (row[0] == KIND_NODE) {
            p->node_part[p->n_nodes] = k;
            status = survey_node(p, row, part, part_len, plugins);
        } else if (row[0] == KIND_READER) {
            p->reader_part[p->n_readers] = k;
            status = survey_reader(p, row, part, part_len);
        } else {
            status = N3_ERR_BUNDLE;
        }
        if (status != N3_OK) {
            return status;
        }
    }
    return N3_OK;
}

/* The Rhythm Machine of every part, at the quickest rhythm the device hosts (arithmetic.md, 16c). */
static int start_rhythm(const plan_t *p, n3_rhythm_t *rhythm)
{
    uint8_t ids[N3_MAX_HOSTED], quickest = 0, k;
    for (k = 0; k < p->n_parts; k++) {
        ids[k] = p->rows[(size_t)k * ROW_BYTES + 1];
        if (p->part_ticks[k] < p->part_ticks[quickest]) {
            quickest = k;
        }
    }
    return n3_rhythm_start(rhythm, p->device_id, p->part_ticks[quickest], p->part_tenths[quickest], ids, p->part_type,
                           p->n_parts, p->day_ticks);
}

/* Health at the nodes the device hosts: their senders, inputs and units, as n3_health_start takes them. */
static void health_args(const plan_t *p, uint8_t *senders, uint8_t *inputs)
{
    uint8_t k;
    for (k = 0; k < p->n_nodes; k++) {
        senders[k] = p->rows[(size_t)p->node_part[k] * ROW_BYTES + 1];
        inputs[k] = p->node_input[k];
    }
}

/* Everything the bundle must satisfy to open, and what the layout needs of it; nothing is written but `p`. */
static int survey(plan_t *p, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins)
{
    n3_rhythm_t rhythm;
    uint8_t senders[N3_MAX_HOSTED], inputs[N3_MAX_HOSTED], k;
    int status;
    memset(p, 0, sizeof *p);
    memset(p->output_reader, SLOT_NONE, sizeof p->output_reader);
    status = read_device_section(p, bundle, len);
    if (status == N3_OK) {
        status = survey_parts(p, bundle, len, plugins);
    }
    for (k = 0; status == N3_OK && k < p->n_outputs; k++) {
        if (p->output_reader[k] == SLOT_NONE) {
            status = N3_ERR_BUNDLE; /* an output decided by no reader */
        }
    }
    for (k = 0; status == N3_OK && k < p->n_feedback; k++) {
        if (!feedback_fits(p, k)) {
            status = N3_ERR_BUNDLE;
        }
    }
    if (status == N3_OK) {
        status = start_rhythm(p, &rhythm);
    }
    if (status == N3_OK && p->commissioning > 0) {
        uint16_t max_units = 0, max_others = 0;
        health_args(p, senders, inputs);
        status = n3_health_check(p->n_nodes, senders, inputs, p->node_units, p->day_ticks, p->commissioning,
                                 p->mute);
        if (status == N3_OK) {
            (void)n3_health_sizes(p->n_nodes, inputs, p->node_units, &max_units, &max_others);
            p->health_work_bytes = n3_health_work_bytes_at(max_units, max_others, p->n_nodes);
        }
    }
    return status;
}

/* --- the layout: every region at the bundle's own size, aligned to 8, and a guard after each in a test build -------- */

typedef struct {
    size_t at;
    int overflow;
    size_t guards[N3_GUARDS_MAX];
    unsigned n_guards;
} cursor_t;

/* Where a region of `count` items of `each` bytes starts; the cursor moves past it, and past its guard. */
static size_t carve(cursor_t *c, size_t count, size_t each)
{
    const size_t start = c->at;
    size_t bytes;
    if (count == 0 || each == 0) {
        return start;
    }
    if (count > (SIZE_MAX - 7u) / each) {
        c->overflow = 1;
        return start;
    }
    bytes = (count * each + 7u) & ~(size_t)7u;
    if (bytes > SIZE_MAX - N3_GUARD_BYTES - start) {
        c->overflow = 1;
        return start;
    }
#ifdef N3_DEVICE_GUARDS
    if (c->n_guards < N3_GUARDS_MAX) {
        c->guards[c->n_guards++] = start + bytes;
    } else {
        c->overflow = 1;
    }
#endif
    c->at = start + bytes + N3_GUARD_BYTES;
    return start;
}

typedef struct {
    size_t device, nodes, node_states, samplers, readers, reader_states, acting, natural, rows, work, health,
        health_work, health_work_mem, scratch, sent_len, sent;
    size_t node_state_mem[N3_MAX_HOSTED], reader_state_mem[N3_MAX_HOSTED], acting_mem[N3_MAX_HOSTED];
    size_t muted_before[N3_MAX_HOSTED]; /* per reader that acts: its muted bits before a change */
    size_t frames[N3_DEVICE_MAX_NAMES]; /* per input: a frame's bytes, 0 for a reading */
    size_t statistics[N3_MAX_HOSTED]; /* per reader: its natural statistics or its rows */
    size_t total;
    size_t guards[N3_GUARDS_MAX];
    unsigned n_guards;
} layout_t;

static int lay_out(const plan_t *p, layout_t *l)
{
    cursor_t c;
    uint8_t k;
    memset(&c, 0, sizeof c);
    memset(l, 0, sizeof *l);
    l->device = carve(&c, 1, sizeof(struct n3_device));
    l->nodes = carve(&c, p->n_nodes, sizeof(n3_node_t));
    l->node_states = carve(&c, p->n_nodes, sizeof(n3_node_state_t));
    for (k = 0; k < p->n_nodes; k++) {
        l->node_state_mem[k] = carve(&c, p->node_state_bytes[k], 1);
    }
    l->samplers = carve(&c, p->n_nodes, sizeof(n3_sampler_t));
    l->readers = carve(&c, p->n_readers, sizeof(n3_reader_t));
    l->reader_states = carve(&c, p->n_readers, sizeof(n3_reader_state_t));
    for (k = 0; k < p->n_readers; k++) {
        l->reader_state_mem[k] = carve(&c, p->reader_state_bytes[k], 1);
    }
    l->acting = carve(&c, p->n_acting, sizeof(n3_acting_t));
    for (k = 0; k < p->n_readers; k++) {
        l->acting_mem[k] = carve(&c, p->acting_bytes[k], 1);
        l->muted_before[k] = carve(&c, (p->reader_senders[k] + 7u) / 8u, 1);
    }
    l->natural = carve(&c, p->n_natural, sizeof(n3_natural_t));
    l->rows = carve(&c, p->n_acting, sizeof(n3_rows_t));
    for (k = 0; k < p->n_readers; k++) {
        l->statistics[k] = carve(&c, p->reader_bytes[k], 1);
    }
    l->work = carve(&c, n3_natural_work_bytes(p->refit_d, p->refit_classes), 1);
    if (p->commissioning > 0) {
        l->health = carve(&c, n3_health_bytes(p->n_nodes, p->node_input, p->node_units, p->commissioning, p->mute), 1);
        l->health_work = carve(&c, 1, sizeof(n3_health_work_t));
        l->health_work_mem = carve(&c, p->health_work_bytes, 1);
    }
    l->scratch = carve(&c, p->scratch_bytes > 0 ? p->scratch_bytes : 1, 1);
    l->sent_len = carve(&c, 2u * (p->n_nodes + p->n_readers + 1u), sizeof(size_t));
    l->sent = carve(&c, 2u * (p->n_nodes + p->n_readers + 1u), N3_RADIO_FRAME_BYTES);
    for (k = 0; k < p->n_inputs; k++) {
        l->frames[k] = p->input_kind[k] == INPUT_FRAME ? carve(&c, p->input_bytes[k], 1) : 0;
    }
    l->total = c.at;
    l->n_guards = c.n_guards;
    memcpy(l->guards, c.guards, sizeof l->guards);
    return c.overflow ? N3_ERR_UNSUPPORTED : N3_OK;
}

/* --- opening: the device written into the block ------------------------------------------------------------------ */

static void *region(void *block, size_t offset)
{
    return (uint8_t *)block + offset;
}

/* Each acting reader's groups and the input each hears (16l, the gate): a node's input on the device, an input of
 * its own for a sender that is not. */
static void start_acting(n3_device_t *d, const plan_t *p)
{
    uint8_t k, g, j;
    for (k = 0; k < d->n_readers; k++) {
        const n3_receiver_t *r = &d->readers[k].receiver;
        n3_acting_t *acting;
        if (d->reader_acting[k] == NOT_KEPT) {
            continue;
        }
        acting = &d->acting[d->reader_acting[k]];
        (void)n3_acting_start(&d->readers[k], acting, d->acting_mem[k], p->acting_bytes[k], NULL);
        for (g = 0; g < r->n_groups; g++) {
            uint8_t s;
            acting->group_input[g] = (uint8_t)(N3_DEVICE_MAX_NAMES + g);
            for (s = 0; s < r->n_senders; s++) {
                n3_sender_t sender;
                if (n3_receiver_sender(r, s, &sender) != N3_OK || sender.group != g) {
                    continue;
                }
                for (j = 0; j < d->n_nodes; j++) {
                    if (d->nodes[j].sender_id == sender.id) {
                        acting->group_input[g] = d->node_input[j];
                    }
                }
            }
        }
    }
}

/* The parts in the order of their rows, each from its PART section, opened where the layout puts them. */
static int open_parts(n3_device_t *d, const plan_t *p, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins)
{
    uint8_t k;
    for (k = 0; k < p->n_parts; k++) {
        const uint8_t *row = p->rows + (size_t)k * ROW_BYTES, *part;
        size_t part_len;
        int status = n3_bundle_section(bundle, len, (uint16_t)(N3_TAG_PART + k), &part, &part_len);
        if (status != N3_OK) {
            return status;
        }
        if (row[0] == KIND_NODE) {
            const uint8_t n = d->n_nodes++;
            status = node_part_open(p, row, part, part_len, plugins, &d->nodes[n], &d->samplers[n]);
        } else {
            const uint8_t r = d->n_readers++;
            status = n3_reader_open(&d->readers[r], part, part_len);
        }
        if (status != N3_OK) {
            return status;
        }
    }
    return N3_OK;
}

/* Each natural reader's statistics, and each reader that acts's rows, empty over the memory the layout gives them. */
static int start_statistics(n3_device_t *d, const plan_t *p, const layout_t *l, void *block)
{
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        int status = N3_OK;
        if (d->reader_kept[k] != NOT_KEPT) {
            status = n3_natural_start(&d->readers[k], &d->natural[d->reader_kept[k]], region(block, l->statistics[k]),
                                      p->reader_bytes[k]);
        } else if (d->reader_acting[k] != NOT_KEPT) {
            status = n3_rows_start(&d->readers[k], &d->rows[d->reader_acting[k]], region(block, l->statistics[k]),
                                   p->reader_bytes[k]);
        }
        if (status != N3_OK) {
            return status;
        }
    }
    return N3_OK;
}

static void place(n3_device_t *d, const plan_t *p, const layout_t *l, void *block)
{
    uint8_t k;
    d->device_id = p->device_id;
    d->commissioning = p->commissioning;
    d->mute = p->mute;
    d->tick_us = p->tick_us;
    d->day_ticks = p->day_ticks;
    d->n_inputs = p->n_inputs;
    d->n_outputs = p->n_outputs;
    d->n_feedback = p->n_feedback;
    d->names = p->names;
    d->slots = (uint8_t)(p->n_nodes + p->n_readers + 1u);
    memcpy(d->node_input, p->node_input, sizeof d->node_input);
    memcpy(d->node_part, p->node_part, sizeof d->node_part);
    memcpy(d->reader_part, p->reader_part, sizeof d->reader_part);
    memcpy(d->reader_kept, p->reader_kept, sizeof d->reader_kept);
    memcpy(d->reader_acting, p->reader_acting, sizeof d->reader_acting);
    memcpy(d->output_reader, p->output_reader, sizeof d->output_reader);
    memcpy(d->feedback_output, p->feedback_output, sizeof d->feedback_output);
    memcpy(d->feedback_class, p->feedback_class, sizeof d->feedback_class);
    memcpy(d->feedback_kind, p->feedback_kind, sizeof d->feedback_kind);
    memset(d->shown, N3_NO_DECISION, sizeof d->shown);
    d->nodes = region(block, l->nodes);
    d->node_states = region(block, l->node_states);
    d->samplers = region(block, l->samplers);
    d->readers = region(block, l->readers);
    d->reader_states = region(block, l->reader_states);
    d->acting = region(block, l->acting);
    d->natural = region(block, l->natural);
    d->rows = region(block, l->rows);
    d->health_work = p->commissioning > 0 ? region(block, l->health_work) : NULL;
    for (k = 0; k < p->n_nodes; k++) {
        d->node_state_mem[k] = region(block, l->node_state_mem[k]);
    }
    for (k = 0; k < p->n_readers; k++) {
        d->reader_state_mem[k] = region(block, l->reader_state_mem[k]);
        d->acting_mem[k] = region(block, l->acting_mem[k]);
    }
    d->health_work_mem = p->commissioning > 0 ? region(block, l->health_work_mem) : NULL;
    for (k = 0; k < p->n_readers; k++) {
        d->muted_before[k] = region(block, l->muted_before[k]);
    }
    d->scratch = region(block, l->scratch);
    d->scratch_bytes = p->scratch_bytes;
    d->sent_len = region(block, l->sent_len);
    d->sent = region(block, l->sent);
    memcpy(d->input_kind, p->input_kind, sizeof d->input_kind);
    memcpy(d->input_shape, p->input_shape, sizeof d->input_shape);
    memcpy(d->input_bytes, p->input_bytes, sizeof d->input_bytes);
    for (k = 0; k < p->n_inputs; k++) {
        d->frame_bytes[k] = p->input_kind[k] == INPUT_FRAME ? region(block, l->frames[k]) : NULL;
    }
}

#ifdef N3_DEVICE_GUARDS
static void set_guards(n3_device_t *d, const layout_t *l)
{
    unsigned k;
    for (k = 0; k < l->n_guards; k++) {
        d->guard_at[k] = l->guards[k];
        memset((uint8_t *)d + l->guards[k], N3_GUARD_BYTE, N3_GUARD_BYTES);
    }
    d->n_guards = (uint8_t)l->n_guards;
}

/* A guard that is not as it was set is a region that overran: no way back from that in a build that looks for it. */
static void check_guards(const n3_device_t *d)
{
    unsigned k;
    size_t b;
    for (k = 0; k < d->n_guards; k++) {
        for (b = 0; b < N3_GUARD_BYTES; b++) {
            if (((const uint8_t *)d)[d->guard_at[k] + b] != N3_GUARD_BYTE) {
                abort();
            }
        }
    }
}
#endif

/* The status a public call returns, after the guards of a device in use are looked at (a test build only). */
static int guarded(const n3_device_t *device, int status)
{
#ifdef N3_DEVICE_GUARDS
    if (device != NULL && device->mark == N3_DEVICE_MARK) {
        check_guards(device);
    }
#else
    (void)device;
#endif
    return status;
}

/* Each part's state, started over the memory the layout gave it, at its own sizes. */
static int start_states(n3_device_t *d, const plan_t *p, const layout_t *l, void *block)
{
    uint8_t k;
    int status;
    for (k = 0; k < p->n_nodes; k++) {
        status = n3_node_start(&d->nodes[k], &d->node_states[k], d->node_state_mem[k], p->node_state_bytes[k]);
        if (status != N3_OK) {
            return status;
        }
    }
    for (k = 0; k < p->n_readers; k++) {
        status = n3_reader_start(&d->readers[k], &d->reader_states[k], d->reader_state_mem[k],
                                 p->reader_state_bytes[k]);
        if (status != N3_OK) {
            return status;
        }
    }
    (void)block;
    (void)l;
    return N3_OK;
}

static int build(void *block, const plan_t *p, const layout_t *l, const uint8_t *bundle, size_t len,
                 const n3_plugins_t *plugins)
{
    n3_device_t *d = block;
    uint8_t senders[N3_MAX_HOSTED], inputs[N3_MAX_HOSTED], digest[N3_DIGEST_BYTES];
    int status;
    memset(block, 0, l->total);
    place(d, p, l, block);
    status = open_parts(d, p, bundle, len, plugins);
    if (status == N3_OK) {
        status = start_rhythm(p, &d->rhythm);
    }
    if (status == N3_OK) {
        status = start_states(d, p, l, block);
    }
    if (status == N3_OK && p->commissioning > 0) {
        health_args(p, senders, inputs);
        status = n3_health_start(&d->health, region(block, l->health),
                                 n3_health_bytes(p->n_nodes, p->node_input, p->node_units, p->commissioning, p->mute),
                                 p->n_nodes, senders, inputs, p->node_units, p->day_ticks, p->commissioning, p->mute);
    }
    if (status == N3_OK && p->commissioning > 0) {
        status = n3_health_work_start(d->health_work, &d->health, region(block, l->health_work_mem),
                                      p->health_work_bytes);
    }
    if (status == N3_OK && p->refit_d > 0) {
        status = n3_natural_work_start(&d->work, p->refit_d, p->refit_classes, region(block, l->work),
                                       n3_natural_work_bytes(p->refit_d, p->refit_classes));
    }
    if (status == N3_OK) {
        status = start_statistics(d, p, l, block);
    }
    if (status != N3_OK) {
        d->mark = 0;
        return status;
    }
    n3_sha256(bundle, len, digest);
    memcpy(d->fingerprint, digest, N3_DEVICE_FINGERPRINT);
    start_acting(d, p);
#ifdef N3_DEVICE_GUARDS
    set_guards(d, l);
#endif
    d->mark = N3_DEVICE_MARK;
    return N3_OK;
}

int n3_device_needs(const uint8_t *bundle, size_t len, const n3_plugins_t *plugins, size_t *bytes)
{
    plan_t plan;
    layout_t layout;
    int status;
    if (bundle == NULL || !n3_plugins_sized(plugins) || bytes == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (n3_plugins_ask_more(plugins)) {
        return N3_ERR_UNSUPPORTED;
    }
    status = survey(&plan, bundle, len, plugins);
    if (status == N3_OK) {
        status = lay_out(&plan, &layout);
    }
    if (status == N3_OK) {
        *bytes = layout.total;
    }
    return status;
}

int n3_device_open(void *block, size_t block_bytes, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins,
                   n3_device_t **device)
{
    plan_t plan;
    layout_t layout;
    int status;
    if (block == NULL || bundle == NULL || !n3_plugins_sized(plugins) || device == NULL || !n3_aligned8(block)) {
        return N3_ERR_ARGUMENT;
    }
    if (n3_plugins_ask_more(plugins)) {
        return N3_ERR_UNSUPPORTED;
    }
    status = survey(&plan, bundle, len, plugins);
    if (status == N3_OK) {
        status = lay_out(&plan, &layout);
    }
    if (status != N3_OK) {
        return status;
    }
    if (block_bytes < layout.total) {
        return N3_ERR_BUFFER;
    }
    status = build(block, &plan, &layout, bundle, len, plugins);
    if (status != N3_OK) {
        return status;
    }
    *device = block;
    return N3_OK;
}

static int usable(const n3_device_t *device)
{
    if (device == NULL) {
        return N3_ERR_ARGUMENT;
    }
    return device->mark == N3_DEVICE_MARK ? N3_OK : N3_ERR_STATE;
}

static int do_input(n3_device_t *device, const char *name, n3_read_t read, void *context)
{
    int status = usable(device), k;
    if (status != N3_OK || read == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = find_name(device->names, device->n_inputs, N3_DEVICE_NAME_BYTES, name);
    if (k < 0) {
        return N3_ERR_MISSING;
    }
    if (device->input_kind[k] == INPUT_FRAME) {
        return N3_ERR_ARGUMENT;
    }
    device->read[k] = read;
    device->read_context[k] = context;
    return N3_OK;
}

static int do_frame(n3_device_t *device, const char *name, n3_fill_t fill, void *context)
{
    int status = usable(device), k;
    if (status != N3_OK || fill == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = find_name(device->names, device->n_inputs, N3_DEVICE_NAME_BYTES, name);
    if (k < 0) {
        return N3_ERR_MISSING;
    }
    if (device->input_kind[k] == INPUT_READING) {
        return N3_ERR_ARGUMENT;
    }
    device->fill[k] = fill;
    device->fill_context[k] = context;
    return N3_OK;
}

static int do_input_shape(const n3_device_t *device, uint8_t index, uint16_t shape[3])
{
    const int status = usable(device);
    if (status != N3_OK || shape == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    if (index >= device->n_inputs) {
        return N3_ERR_ARGUMENT;
    }
    shape[0] = device->input_shape[index][0];
    shape[1] = device->input_shape[index][1];
    shape[2] = device->input_shape[index][2];
    return device->input_kind[index];
}

static int do_output(n3_device_t *device, const char *name, n3_act_t act, void *context)
{
    int status = usable(device), k;
    if (status != N3_OK || act == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = find_name(output_names(device->names, device->n_inputs), device->n_outputs, N3_DEVICE_NAME_BYTES, name);
    if (k < 0) {
        return N3_ERR_MISSING;
    }
    device->act[k] = act;
    device->act_context[k] = context;
    return N3_OK;
}

static int do_input_index(const n3_device_t *device, const char *name)
{
    const int status = usable(device);
    const int k = status == N3_OK ? find_name(device->names, device->n_inputs, N3_DEVICE_NAME_BYTES, name) : -1;
    return status != N3_OK ? status : (k < 0 ? N3_ERR_MISSING : k);
}

static int do_output_index(const n3_device_t *device, const char *name)
{
    const int status = usable(device);
    const int k = status == N3_OK ? find_name(output_names(device->names, device->n_inputs), device->n_outputs,
                                              N3_DEVICE_NAME_BYTES, name)
                                  : -1;
    return status != N3_OK ? status : (k < 0 ? N3_ERR_MISSING : k);
}

static int do_feedback(n3_device_t *device, const char *name)
{
    int status = usable(device), k;
    if (status != N3_OK) {
        return status;
    }
    k = find_name(feedback_entries(device->names, device->n_inputs, device->n_outputs), device->n_feedback, FEEDBACK_BYTES, name);
    return k < 0 ? N3_ERR_MISSING : k;
}

/* A source of this kind, on a usable device: N3_OK, else the error. */
static int source_of(const n3_device_t *device, int feedback, uint8_t kind)
{
    const int status = usable(device);
    if (status != N3_OK) {
        return status;
    }
    return feedback < 0 || feedback >= device->n_feedback || device->feedback_kind[feedback] != kind ? N3_ERR_ARGUMENT
                                                                                                    : N3_OK;
}

static int do_press(n3_device_t *device, int feedback)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK) {
        return status;
    }
    device->pressed[feedback] = 1;
    return N3_OK;
}

static int do_reset(n3_device_t *device, int feedback, uint32_t day)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK || day == 0) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    device->reset_day[feedback] = day;
    return N3_OK;
}

static int do_forget(n3_device_t *device, int feedback)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK) {
        return status;
    }
    device->forget[feedback] = 1;
    return N3_OK;
}

static int do_target(n3_device_t *device, int feedback, int32_t value)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_TARGET);
    const n3_act_spec_t *a;
    if (status != N3_OK) {
        return status;
    }
    a = &device->readers[device->output_reader[device->feedback_output[feedback]]].act;
    if (value < a->low || value > a->high) {
        return N3_ERR_ARGUMENT;
    }
    device->target[feedback] = value;
    device->has_target[feedback] = 1;
    return N3_OK;
}

static int do_side(n3_device_t *device, int feedback, int side)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_SIDE);
    if (status != N3_OK || (side != 1 && side != -1)) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    device->side[feedback] = (int8_t)side;
    return N3_OK;
}

/* An acting output's index by name: N3_ERR_MISSING for a name the device lacks, N3_ERR_ARGUMENT for one that decides. */
static int acting_output(const n3_device_t *device, const char *name)
{
    const int status = usable(device);
    int k;
    if (status != N3_OK) {
        return status;
    }
    k = find_name(output_names(device->names, device->n_inputs), device->n_outputs, N3_DEVICE_NAME_BYTES, name);
    if (k < 0) {
        return N3_ERR_MISSING;
    }
    return device->reader_acting[device->output_reader[k]] == NOT_KEPT ? N3_ERR_ARGUMENT : k;
}

static int do_taught(n3_device_t *device, const char *output)
{
    const int k = acting_output(device, output);
    if (k < 0) {
        return k;
    }
    device->taught[k] = 1;
    return N3_OK;
}

static int do_reference(n3_device_t *device, const char *output)
{
    const int k = acting_output(device, output);
    if (k < 0) {
        return k;
    }
    device->referenced[k] = 1;
    return N3_OK;
}

/* arithmetic.md, 16h: a press corrects reader k, naming class `named` - 1, or saying "wrong" for 0. */
static int press(n3_device_t *d, uint8_t k, uint8_t named)
{
    if (d->reader_kept[k] != NOT_KEPT) {
        n3_natural_t *natural = &d->natural[d->reader_kept[k]];
        return named == 0 ? n3_natural_wrong(&d->readers[k], &d->reader_states[k], natural, &d->work)
                          : n3_natural_correct(&d->readers[k], &d->reader_states[k], natural, &d->work,
                                               (uint8_t)(named - 1));
    }
    return named == 0 ? n3_reader_wrong(&d->readers[k], &d->reader_states[k])
                      : n3_reader_correct(&d->readers[k], &d->reader_states[k], (uint8_t)(named - 1));
}

/* 16h step 1: a target source's last target (kept as a row: its bit in `targets`), a side source's last side. */
static void take_acting_feedback(n3_device_t *d, uint8_t f, n3_device_acting_report_t *report)
{
    const uint8_t k = d->output_reader[d->feedback_output[f]], a = d->reader_acting[k];
    if (a == NOT_KEPT) {
        return;
    }
    if (d->has_target[f] != 0) {
        const int32_t value = d->target[f];
        d->has_target[f] = 0;
        if (n3_acting_target(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->rows[a], value) == 1) {
            report->targets = (uint16_t)(report->targets | (1u << f));
        }
    }
    if (d->side[f] != 0) {
        const int side = d->side[f];
        d->side[f] = 0;
        if (n3_acting_side(&d->readers[k], &d->reader_states[k], &d->acting[a], side) == 1) {
            report->sides = (uint16_t)(report->sides | (1u << f));
        }
    }
}

/* 16h step 1, then: per output that acts, a pending taught, then a pending reference. */
static void take_acting_calls(n3_device_t *d, n3_device_acting_report_t *report)
{
    uint8_t o;
    for (o = 0; o < d->n_outputs; o++) {
        const uint8_t k = d->output_reader[o], a = d->reader_acting[k];
        if (a == NOT_KEPT) {
            continue;
        }
        if (d->taught[o] != 0) {
            d->taught[o] = 0;
            if (n3_acting_taught(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->rows[a],
                                 &d->work) == N3_OK) {
                report->taught = (uint16_t)(report->taught | (1u << o));
            }
        }
        if (d->referenced[o] != 0) {
            d->referenced[o] = 0;
            if (n3_acting_reference(&d->readers[k], &d->acting[a]) == N3_OK) {
                report->referenced = (uint16_t)(report->referenced | (1u << o));
            }
        }
    }
}

/* A reader that acts takes a change of its muted set up at once (16l), from what it heard `before` the change. */
static void take_up(n3_device_t *d, uint8_t k, const uint8_t *before)
{
    const uint8_t a = d->reader_acting[k];
    const size_t muted_bytes = (size_t)(d->readers[k].receiver.n_senders + 7u) / 8u;
    if (a != NOT_KEPT && memcmp(d->reader_states[k].muted, before, muted_bytes) != 0) {
        (void)n3_acting_refit(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->rows[a], &d->work);
    }
}

static void remember_muted(n3_device_t *d, uint8_t k)
{
    const size_t muted_bytes = (size_t)(d->readers[k].receiver.n_senders + 7u) / 8u;
    memcpy(d->muted_before[k], d->reader_states[k].muted, muted_bytes);
}

static void take_presses(n3_device_t *d, n3_device_report_t *report)
{
    uint8_t f;
    for (f = 0; f < d->n_feedback; f++) {
        if (d->forget[f] != 0) {
            const uint8_t k = d->output_reader[d->feedback_output[f]];
            d->forget[f] = 0;
            if (d->reader_kept[k] != NOT_KEPT) {
                n3_natural_clear(&d->readers[k], &d->natural[d->reader_kept[k]]);
            }
            (void)n3_reader_forget(&d->readers[k], &d->reader_states[k]);
            report->forgets = (uint16_t)(report->forgets | (1u << f));
        }
        if (d->reset_day[f] != 0) {
            const uint8_t k = d->output_reader[d->feedback_output[f]];
            const uint32_t day = d->reset_day[f];
            d->reset_day[f] = 0;
            if (d->reader_kept[k] != NOT_KEPT) {
                (void)n3_natural_reset(&d->readers[k], &d->reader_states[k],
                                      &d->natural[d->reader_kept[k]], &d->work, day);
            } else {
                (void)n3_reader_reset(&d->readers[k], &d->reader_states[k], day);
            }
            report->resets = (uint16_t)(report->resets | (1u << f));
        }
        if (d->pressed[f] != 0) {
            const uint8_t k = d->output_reader[d->feedback_output[f]];
            int status;
            d->pressed[f] = 0;
            status = press(d, k, d->feedback_class[f]);
            if (status == 1) {
                report->learnt = (uint16_t)(report->learnt | (1u << f));
            }
            report->presses = (uint16_t)(report->presses | (1u << f));
        }
        take_acting_feedback(d, f, &d->last_acting);
    }
    take_acting_calls(d, &d->last_acting);
}

/* Health's night, its mutes and unmutes in every reader that hears those senders, then the natural refits (16g). */
static void run_night(n3_device_t *d, n3_device_report_t *report)
{
    uint8_t k, line;
    const int has_health = d->commissioning > 0 && n3_health_night(&d->health, d->health_work, &d->last_health) == N3_OK;
    for (k = 0; k < d->n_readers; k++) {
        remember_muted(d, k);
        for (line = 0; has_health && line < d->last_health.n_nodes; line++) {
            if (d->last_health.nodes[line].flags & N3_HEALTH_MUTED_TONIGHT) {
                (void)n3_reader_mute(&d->readers[k], &d->reader_states[k], d->last_health.nodes[line].sender);
            }
        }
        for (line = 0; has_health && line < d->last_health.n_nodes; line++) {
            if (d->last_health.nodes[line].flags & N3_HEALTH_UNMUTED_TONIGHT) {
                (void)n3_reader_unmute(&d->readers[k], &d->reader_states[k], d->last_health.nodes[line].sender);
            }
        }
        take_up(d, k, d->muted_before[k]);
        if (d->reader_kept[k] != NOT_KEPT) {
            (void)n3_natural_night(&d->readers[k], &d->reader_states[k], &d->natural[d->reader_kept[k]],
                                  &d->work);
        }
    }
    report->night = 1;
}

/* The window after health observes, on a device that mutes day: when it closes every reader takes the mute up at
 * once (arithmetic.md, 16g). */
static void run_window(n3_device_t *d)
{
    int closed;
    if (d->commissioning == 0 || d->mute != N3_HEALTH_MUTE_DAY) {
        return;
    }
    closed = n3_health_window(&d->health, d->health_work, &d->last_window);
    if (closed == 1) {
        d->window_closed = 1;
        take_up_mutes(d);
    }
}

static size_t *sent_len_at(const n3_device_t *d, uint8_t side, uint8_t slot)
{
    return d->sent_len + (size_t)side * d->slots + slot;
}

static uint8_t *sent_at(const n3_device_t *d, uint8_t side, uint8_t slot)
{
    return d->sent + ((size_t)side * d->slots + slot) * N3_RADIO_FRAME_BYTES;
}

/* The messages of `from` slots first to last (in the buffer `side`) other than `self`, appended to heard. */
static size_t gather(const n3_device_t *d, uint8_t side, uint8_t first, uint8_t last, uint8_t self,
                     const uint8_t **heard, size_t *lengths, size_t n)
{
    uint8_t k;
    for (k = first; k <= last; k++) {
        if (k != self && *sent_len_at(d, side, k) != 0) {
            heard[n] = sent_at(d, side, k);
            lengths[n++] = *sent_len_at(d, side, k);
        }
    }
    return n;
}

static void step_parts(n3_device_t *d, n3_device_report_t *report, const int32_t *readings, const n3_now_t *at)
{
    const uint8_t now = d->now, before = (uint8_t)(now ^ 1u), beat = (uint8_t)(d->n_nodes + d->n_readers);
    const uint8_t *heard[N3_DEVICE_SLOTS], *input;
    const int16_t *codes[N3_MAX_HOSTED];
    size_t lengths[N3_DEVICE_SLOTS], n;
    uint8_t cards[N3_MAX_HOSTED * N3_CARD_BYTES], k;
    uint8_t sampled;

    for (k = 0; k < d->n_nodes; k++) {
        if (d->input_kind[d->node_input[k]] == INPUT_FRAME) {
            input = d->frame_bytes[d->node_input[k]];
        } else {
            sampled = n3_sample(&d->samplers[k], readings[d->node_input[k]]);
            input = &sampled;
        }
        n = gather(d, before, 0, beat, k, heard, lengths, 0);
        report->node_status[k] = n3_node_step(&d->nodes[k], &d->node_states[k], at, input, heard, lengths, n, d->scratch,
                                              d->scratch_bytes, sent_at(d, now, k), N3_RADIO_FRAME_BYTES,
                                              sent_len_at(d, now, k), &report->nodes[k]);
        if (report->node_status[k] != N3_OK) {
            *sent_len_at(d, now, k) = 0;
            n3_node_card(&d->nodes[k], &d->node_states[k], report->nodes[k].card);
        }
        memcpy(cards + (size_t)d->node_part[k] * N3_CARD_BYTES, report->nodes[k].card, N3_CARD_BYTES);
        codes[k] = d->node_states[k].z;
    }
    if (d->commissioning > 0) {
        (void)n3_health_observe(&d->health, codes, at);
        run_window(d);
    }
    for (k = 0; k < d->n_readers; k++) {
        const uint8_t slot = (uint8_t)(d->n_nodes + k);
        n = d->n_nodes == 0 ? 0 : gather(d, now, 0, (uint8_t)(d->n_nodes - 1), SLOT_NONE, heard, lengths, 0);
        n = gather(d, before, d->n_nodes, beat, slot, heard, lengths, n);
        report->reader_status[k] = n3_reader_step(&d->readers[k], &d->reader_states[k], at, heard, lengths, n,
                                                    sent_at(d, now, slot), N3_RADIO_FRAME_BYTES,
                                                    sent_len_at(d, now, slot), &report->readers[k]);
        if (report->reader_status[k] != N3_OK) {
            *sent_len_at(d, now, slot) = 0;
            report->readers[k].decision = N3_NO_DECISION;
            n3_reader_card(&d->readers[k], &d->reader_states[k], report->readers[k].card);
        }
        memcpy(cards + (size_t)d->reader_part[k] * N3_CARD_BYTES, report->readers[k].card, N3_CARD_BYTES);
    }
    for (k = 0; k < beat; k++) {
        if (*sent_len_at(d, now, k) != 0) {
            (void)n3_rhythm_transmitted(&d->rhythm, k < d->n_nodes ? d->nodes[k].sender_id
                                                                   : d->readers[k - d->n_nodes].sender_id);
            report->frames[report->n_frames] = sent_at(d, now, k);
            report->frame_len[report->n_frames++] = *sent_len_at(d, now, k);
        }
    }
    *sent_len_at(d, now, beat) = 0;
    if (n3_rhythm_end_tick(&d->rhythm) == 1 &&
        n3_rhythm_heartbeat(&d->rhythm, cards, sent_at(d, now, beat), N3_RADIO_FRAME_BYTES,
                            sent_len_at(d, now, beat)) == N3_OK) {
        report->heartbeat = sent_at(d, now, beat);
        report->heartbeat_len = *sent_len_at(d, now, beat);
        report->frames[report->n_frames] = report->heartbeat;
        report->frame_len[report->n_frames++] = report->heartbeat_len;
    }
    for (k = 0; k <= beat; k++) {
        report->sent_len[k] = *sent_len_at(d, now, k);
        report->sent[k] = report->sent_len[k] != 0 ? sent_at(d, now, k) : NULL;
    }
}

static int do_tick(n3_device_t *device, n3_device_report_t *report, size_t report_size)
{
    int32_t readings[N3_DEVICE_MAX_NAMES];
    n3_now_t at;
    int status = usable(device);
    uint8_t k;

    if (status != N3_OK || report == NULL || report_size < sizeof *report) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    for (k = 0; k < device->n_inputs; k++) {
        if (device->input_kind[k] == INPUT_FRAME ? device->fill[k] == NULL : device->read[k] == NULL) {
            return N3_ERR_STATE;
        }
    }
    memset(report, 0, report_size);
    memset(&device->last_acting, 0, sizeof device->last_acting);
    memset(&device->last_health, 0, sizeof device->last_health);
    memset(&device->last_window, 0, sizeof device->last_window);
    device->window_closed = 0;
    report->n_nodes = device->n_nodes;
    report->n_readers = device->n_readers;
    for (k = 0; k < device->n_nodes; k++) {
        report->node_sender[k] = device->nodes[k].sender_id;
    }
    for (k = 0; k < device->n_readers; k++) {
        report->reader_sender[k] = device->readers[k].sender_id;
    }
    for (k = 0; k < device->n_outputs; k++) {
        if (device->reader_acting[device->output_reader[k]] != NOT_KEPT) {
            device->last_acting.acts = (uint16_t)(device->last_acting.acts | (1u << k));
        }
    }
    take_presses(device, report);
    (void)n3_rhythm_tick(&device->rhythm, &at);
    if (at.night) {
        run_night(device, report);
    }
    for (k = 0; k < device->n_inputs; k++) {
        if (device->input_kind[k] == INPUT_FRAME) {
            device->fill[k](device->fill_context[k], device->frame_bytes[k], device->input_bytes[k]);
            readings[k] = 0;
        } else {
            readings[k] = device->read[k](device->read_context[k]);
        }
    }
    for (k = 0; k < device->n_inputs; k++) {
        report->readings[k] = readings[k];
    }
    step_parts(device, report, readings, &at);
    for (k = 0; k < device->n_outputs; k++) {
        const uint8_t r = device->output_reader[k], decision = report->readers[r].decision;
        report->decisions[k] = decision;
        if (device->reader_acting[r] != NOT_KEPT) {
            if (report->reader_status[r] == N3_OK) {
                (void)n3_acting_tick(&device->readers[r], &device->reader_states[r],
                                     &device->acting[device->reader_acting[r]], &device->last_acting.acting[k]);
            } else {
                device->last_acting.acting[k].value = device->acting[device->reader_acting[r]].value;
            }
            if (device->act[k] != NULL) {
                device->act[k](device->act_context[k], device->last_acting.acting[k].value);
            }
            continue;
        }
        if (decision != N3_NO_DECISION && decision != device->shown[k]) {
            device->shown[k] = decision;
            if (device->act[k] != NULL) {
                device->act[k](device->act_context[k], decision);
            }
        }
    }
    device->now ^= 1u;
    return N3_OK;
}

/* --- a snapshot: what the readers learnt, and the device's days (arithmetic.md, 16i and 16k) -------------------- */

#define SNAPSHOT_MAGIC 0x6e73336eu /* "n3sn" */
#define SNAPSHOT_VERSION 2u
#define HEAD N3_DEVICE_SNAPSHOT_HEAD

#define W_LIMIT (1LL << 22) /* 16e's bound on a reader's weights */
#define ACT_W_MAX (1LL << 24) /* 16l's bounds on what a reader that acts keeps */
#define ACT_B_MAX (1LL << 40)
#define ACT_F_MAX (511LL * 256) /* 16e: the rebase means lie within the range of z, in 1/256 */

static int within(int64_t v, int64_t lo, int64_t hi)
{
    return v >= lo && v <= hi;
}

static int32_t word_at(const uint8_t *at, size_t k)
{
    int32_t v;
    memcpy(&v, at + 4u * k, 4u);
    return v;
}

static uint8_t *put_words(uint8_t *at, const int32_t *words, size_t n)
{
    memcpy(at, words, 4u * n); /* little-endian, as the runtime requires */
    return at + 4u * n;
}

static const uint8_t *get_words(const uint8_t *at, int32_t *words, size_t n)
{
    memcpy(words, at, 4u * n);
    return at + 4u * n;
}

static int acting_reader(const n3_device_t *d, uint8_t k)
{
    return d->reader_acting[k] != NOT_KEPT;
}

static size_t readout_bytes(const n3_device_t *d, uint8_t k)
{
    const size_t f = d->readers[k].receiver.n_features, c = d->readers[k].receiver.n_classes;
    return acting_reader(d, k) ? 4u + 16u * f + 16u : 4u * (f * c + c + 2u * f) + 4u;
}

static size_t statistics_bytes(const n3_device_t *d, uint8_t k)
{
    if (d->reader_kept[k] != NOT_KEPT) {
        return n3_natural_snapshot_bytes(&d->readers[k]);
    }
    return acting_reader(d, k) ? n3_rows_snapshot_bytes(&d->readers[k]) : 0u;
}

static size_t readers_bytes(const n3_device_t *d)
{
    size_t total = 0;
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        total += readout_bytes(d, k) + statistics_bytes(d, k);
    }
    return total;
}

static uint8_t health_nodes(const n3_device_t *d)
{
    return d->commissioning > 0 ? d->health.n_nodes : 0;
}

static size_t days_bytes(const n3_device_t *d)
{
    return N3_DEVICE_DAYS_HEAD + (size_t)health_nodes(d) * N3_DEVICE_DAYS_NODE(d->commissioning);
}

/* An acting reader's own reference (16l): its unit's, so a local snapshot's alone. Its flag, then M' and S'. */
static size_t own_reference_bytes(const n3_device_t *d, uint8_t k)
{
    return acting_reader(d, k) ? 4u + 8u * d->readers[k].receiver.n_features : 0u;
}

static size_t own_references_bytes(const n3_device_t *d)
{
    size_t total = 0;
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        total += own_reference_bytes(d, k);
    }
    return total;
}

static size_t snapshot_bytes(const n3_device_t *d, uint8_t scope)
{
    const size_t unit = scope == N3_SNAPSHOT_LOCAL ? days_bytes(d) + own_references_bytes(d) : 0u;
    return HEAD + readers_bytes(d) + unit + N3_DIGEST_BYTES;
}

static uint8_t *put_acting(const n3_device_t *d, uint8_t k, uint8_t *at)
{
    const n3_acting_t *a = &d->acting[d->reader_acting[k]];
    const size_t f = d->readers[k].receiver.n_features;
    at[0] = a->phase;
    at[1] = a->reference_set;
    at[2] = a->looking;
    at += 4;
    memcpy(at, d->reader_states[k].weights, 4u * f);
    memcpy(at + 4u * f, a->weights_fit, 4u * f);
    memcpy(at + 8u * f, &a->bias, 8u);
    memcpy(at + 8u * f + 8u, &a->bias_fit, 8u);
    memcpy(at + 8u * f + 16u, a->reference_mean, 4u * f);
    memcpy(at + 12u * f + 16u, a->reference_deviation, 4u * f);
    return at + 16u * f + 16u;
}

/* An acting reader's block holds what 16l can give it: flags of 0 or 1, readouts and a reference within bounds. */
static int acting_valid(const n3_device_t *d, uint8_t k, const uint8_t *at)
{
    const size_t f = d->readers[k].receiver.n_features;
    int64_t b, b_fit;
    size_t j;
    if (at[0] > N3_PHASE_ACTING || at[1] > 1 || at[2] > 1 || at[3] != 0) {
        return 0;
    }
    at += 4;
    memcpy(&b, at + 8u * f, 8u);
    memcpy(&b_fit, at + 8u * f + 8u, 8u);
    if (!within(b, -ACT_B_MAX, ACT_B_MAX) || !within(b_fit, -ACT_B_MAX, ACT_B_MAX)) {
        return 0;
    }
    for (j = 0; j < f; j++) {
        if (!within(word_at(at, j), -ACT_W_MAX, ACT_W_MAX) || !within(word_at(at, f + j), -ACT_W_MAX, ACT_W_MAX) ||
            !within(word_at(at + 8u * f + 16u, j), -ACT_F_MAX, ACT_F_MAX) ||
            !within(word_at(at + 12u * f + 16u, j), 0, ACT_F_MAX)) {
            return 0;
        }
    }
    return 1;
}

/* A readout of a reader that does not act: weights within 16e's W_MAX (any bias: 16f's refit may give one beyond it),
 * rebase means within the range of z, deviations within 0 and its double, whether rebasing started 0 or 1, three zeros. */
static int readout_valid(const n3_device_t *d, uint8_t k, const uint8_t *at)
{
    const size_t f = d->readers[k].receiver.n_features, c = d->readers[k].receiver.n_classes;
    const uint8_t *rebasing = at + 4u * (f * c + c + 2u * f);
    size_t j;
    if (acting_reader(d, k)) {
        return acting_valid(d, k, at);
    }
    for (j = 0; j < f * c; j++) {
        if (!within(word_at(at, j), -W_LIMIT, W_LIMIT)) {
            return 0;
        }
    }
    for (j = 0; j < f; j++) {
        if (!within(word_at(at, f * c + c + j), -ACT_F_MAX, ACT_F_MAX) ||
            !within(word_at(at, f * c + c + f + j), 0, 2 * ACT_F_MAX)) {
            return 0;
        }
    }
    return rebasing[0] <= 1 && rebasing[1] == 0 && rebasing[2] == 0 && rebasing[3] == 0;
}

static uint8_t *put_readout(const n3_device_t *d, uint8_t k, uint8_t *at)
{
    const n3_reader_state_t *s = &d->reader_states[k];
    const size_t f = d->readers[k].receiver.n_features, c = d->readers[k].receiver.n_classes;
    if (acting_reader(d, k)) {
        return put_acting(d, k, at);
    }
    at = put_words(at, s->weights, f * c);
    at = put_words(at, s->bias, c);
    at = put_words(at, s->mean, f);
    at = put_words(at, s->deviation, f);
    at[0] = s->rebase_started;
    return at + 4;
}

/* 16l, "Across restarts": the phase, the readouts and the reference back; the running statistics, the trace, the
 * last tick and a teaching's or a look's sums start again (a look that ran starts again). */
static const uint8_t *get_acting(n3_device_t *d, uint8_t k, const uint8_t *at)
{
    const n3_reader_t *r = &d->readers[k];
    n3_acting_t *a = &d->acting[d->reader_acting[k]];
    const size_t f = r->receiver.n_features;
    const int32_t value = a->value;
    const uint8_t groups = r->receiver.n_groups;
    uint8_t g;
    (void)n3_acting_start(r, a, d->acting_mem[k], n3_acting_bytes(r), NULL);
    /* the groups' inputs return to their device's, as at the open */
    for (g = 0; g < groups; g++) {
        uint8_t s, j;
        a->group_input[g] = (uint8_t)(N3_DEVICE_MAX_NAMES + g);
        for (s = 0; s < r->receiver.n_senders; s++) {
            n3_sender_t sender;
            if (n3_receiver_sender(&r->receiver, s, &sender) != N3_OK || sender.group != g) {
                continue;
            }
            for (j = 0; j < d->n_nodes; j++) {
                if (d->nodes[j].sender_id == sender.id) {
                    a->group_input[g] = d->node_input[j];
                }
            }
        }
    }
    a->value = value;
    a->phase = at[0];
    a->reference_set = at[1];
    if (at[2] != 0) {
        (void)n3_acting_reference(r, a);
    }
    at += 4;
    memcpy(d->reader_states[k].weights, at, 4u * f);
    memcpy(a->weights_fit, at + 4u * f, 4u * f);
    memcpy(&a->bias, at + 8u * f, 8u);
    memcpy(&a->bias_fit, at + 8u * f + 8u, 8u);
    memcpy(a->reference_mean, at + 8u * f + 16u, 4u * f);
    memcpy(a->reference_deviation, at + 12u * f + 16u, 4u * f);
    return at + 16u * f + 16u;
}

static const uint8_t *get_readout(n3_device_t *d, uint8_t k, const uint8_t *at)
{
    n3_reader_state_t *s = &d->reader_states[k];
    const size_t f = d->readers[k].receiver.n_features, c = d->readers[k].receiver.n_classes;
    if (acting_reader(d, k)) {
        return get_acting(d, k, at);
    }
    at = get_words(at, s->weights, f * c);
    at = get_words(at, s->bias, c);
    at = get_words(at, s->mean, f);
    at = get_words(at, s->deviation, f);
    s->rebase_started = at[0];
    return at + 4;
}

static uint8_t *put_statistics(const n3_device_t *d, uint8_t k, uint8_t *at)
{
    if (d->reader_kept[k] != NOT_KEPT) {
        return n3_natural_put(&d->natural[d->reader_kept[k]], at);
    }
    return acting_reader(d, k) ? n3_rows_put(&d->rows[d->reader_acting[k]], at) : at;
}

static int statistics_valid(const n3_device_t *d, uint8_t k, const uint8_t *at)
{
    if (d->reader_kept[k] != NOT_KEPT) {
        return n3_natural_valid(&d->readers[k], at);
    }
    return acting_reader(d, k) ? n3_rows_valid(&d->readers[k], at) : N3_OK;
}

static const uint8_t *get_statistics(n3_device_t *d, uint8_t k, const uint8_t *at)
{
    if (d->reader_kept[k] != NOT_KEPT) {
        n3_natural_take(&d->readers[k], &d->natural[d->reader_kept[k]], at);
    } else if (acting_reader(d, k)) {
        n3_rows_take(&d->readers[k], &d->rows[d->reader_acting[k]], at);
    }
    return at + statistics_bytes(d, k);
}

/* 16k: the nights of commissioning, the place in the day, the nights run and health's record. */
static void put_days(const n3_device_t *d, uint8_t *at)
{
    memset(at, 0, N3_DEVICE_DAYS_HEAD);
    at[0] = d->commissioning;
    memcpy(at + 4, &d->rhythm.day, 4u);
    memcpy(at + 8, &d->rhythm.nights, 4u);
    if (health_nodes(d) > 0) {
        n3_health_record(&d->health, at + N3_DEVICE_DAYS_HEAD);
    }
}

static int days_valid(const n3_device_t *d, const uint8_t *at)
{
    return at[0] == d->commissioning && at[1] == 0 && at[2] == 0 && at[3] == 0 &&
           (health_nodes(d) == 0 ||
            n3_health_record_valid(&d->health, at + N3_DEVICE_DAYS_HEAD, n3_rd32(at + 8)));
}

/* Every reader that hears a node health scores takes up its mute, or its unmute. */
static void take_up_mutes(n3_device_t *d)
{
    uint8_t k, j;
    for (k = 0; k < d->n_readers; k++) {
        remember_muted(d, k);
        for (j = 0; j < health_nodes(d); j++) {
            const uint8_t sender = d->health.nodes[j].sender;
            (void)(d->health.nodes[j].muted ? n3_reader_mute(&d->readers[k], &d->reader_states[k], sender)
                                            : n3_reader_unmute(&d->readers[k], &d->reader_states[k], sender));
        }
        take_up(d, k, d->muted_before[k]);
    }
}

static void take_days(n3_device_t *d, const uint8_t *at)
{
    const uint32_t nights = n3_rd32(at + 8);
    n3_rhythm_resume(&d->rhythm, n3_rd32(at + 4), nights);
    if (health_nodes(d) > 0) {
        n3_health_take_record(&d->health, at + N3_DEVICE_DAYS_HEAD, nights);
        take_up_mutes(d);
    }
}

/* `at` is zeroed by the caller, as the three bytes after each flag stay. */
static void put_own_references(const n3_device_t *d, uint8_t *at)
{
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        const size_t f = d->readers[k].receiver.n_features;
        if (acting_reader(d, k)) {
            const n3_acting_t *a = &d->acting[d->reader_acting[k]];
            at[0] = a->own_set;
            memcpy(at + 4u, a->own_mean, 4u * f);
            memcpy(at + 4u + 4u * f, a->own_deviation, 4u * f);
        }
        at += own_reference_bytes(d, k);
    }
}

static int own_references_valid(const n3_device_t *d, const uint8_t *at)
{
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        const size_t f = d->readers[k].receiver.n_features;
        size_t j;
        if (!acting_reader(d, k)) {
            continue;
        }
        if (at[0] > 1 || at[1] != 0 || at[2] != 0 || at[3] != 0) {
            return 0;
        }
        for (j = 0; j < f; j++) {
            if (!within(word_at(at + 4u, j), -ACT_F_MAX, ACT_F_MAX) ||
                !within(word_at(at + 4u + 4u * f, j), 0, ACT_F_MAX)) {
                return 0;
            }
        }
        at += own_reference_bytes(d, k);
    }
    return 1;
}

static void take_own_references(n3_device_t *d, const uint8_t *at)
{
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        const size_t f = d->readers[k].receiver.n_features;
        if (acting_reader(d, k)) {
            n3_acting_t *a = &d->acting[d->reader_acting[k]];
            a->own_set = at[0];
            memcpy(a->own_mean, at + 4u, 4u * f);
            memcpy(a->own_deviation, at + 4u + 4u * f, 4u * f);
        }
        at += own_reference_bytes(d, k);
    }
}

static int do_snapshot(const n3_device_t *device, uint8_t scope, uint8_t *out, size_t len, size_t *written)
{
    const int status = usable(device);
    const uint32_t magic = SNAPSHOT_MAGIC;
    uint32_t sealed;
    size_t need;
    uint8_t *at;
    uint8_t k;

    if (status != N3_OK) {
        return status;
    }
    if (written == NULL || scope > N3_SNAPSHOT_LOCAL) {
        return N3_ERR_ARGUMENT;
    }
    need = snapshot_bytes(device, scope);
    *written = need;
    if (out == NULL) {
        return N3_OK;
    }
    if (len < need) {
        return N3_ERR_ARGUMENT;
    }
    sealed = (uint32_t)(need - N3_DIGEST_BYTES);
    memset(out, 0, need);
    memcpy(out, &magic, 4u);
    out[4] = SNAPSHOT_VERSION;
    out[5] = scope;
    out[6] = device->n_readers;
    out[7] = health_nodes(device);
    memcpy(out + 8, device->fingerprint, N3_DEVICE_FINGERPRINT);
    memcpy(out + 12, &sealed, 4u);
    at = out + HEAD;
    for (k = 0; k < device->n_readers; k++) {
        at = put_statistics(device, k, put_readout(device, k, at));
    }
    if (scope == N3_SNAPSHOT_LOCAL) {
        put_days(device, at);
        at += days_bytes(device);
        put_own_references(device, at);
        at += own_references_bytes(device);
    }
    n3_sha256(out, (size_t)(at - out), at);
    return N3_OK;
}

/* The head and the digest of a snapshot as this device takes it: its length and the length it states, the digest, the
 * magic, version, scope, the readers and health's nodes, the bundle's fingerprint. */
static int snapshot_sealed(const n3_device_t *d, const uint8_t *in, size_t len)
{
    uint8_t digest[N3_DIGEST_BYTES];
    if (len < HEAD + N3_DIGEST_BYTES || n3_rd32(in) != SNAPSHOT_MAGIC || in[4] != SNAPSHOT_VERSION ||
        in[5] > N3_SNAPSHOT_LOCAL || len != snapshot_bytes(d, in[5]) || n3_rd32(in + 12) != len - N3_DIGEST_BYTES) {
        return 0;
    }
    n3_sha256(in, len - N3_DIGEST_BYTES, digest);
    return memcmp(digest, in + len - N3_DIGEST_BYTES, N3_DIGEST_BYTES) == 0 && in[6] == d->n_readers &&
           in[7] == health_nodes(d) && memcmp(in + 8, d->fingerprint, N3_DEVICE_FINGERPRINT) == 0;
}

/* Every check of 16i, and of 16k for a local one, before anything is taken. */
static int snapshot_valid(const n3_device_t *d, const uint8_t *in, size_t len)
{
    const uint8_t *at = in + HEAD;
    uint8_t k;
    if (!snapshot_sealed(d, in, len)) {
        return N3_ERR_BUNDLE;
    }
    for (k = 0; k < d->n_readers; k++) {
        if (!readout_valid(d, k, at)) {
            return N3_ERR_BUNDLE;
        }
        at += readout_bytes(d, k);
        if (statistics_valid(d, k, at) != N3_OK) {
            return N3_ERR_BUNDLE;
        }
        at += statistics_bytes(d, k);
    }
    if (in[5] == N3_SNAPSHOT_LOCAL && (!days_valid(d, at) || !own_references_valid(d, at + days_bytes(d)))) {
        return N3_ERR_BUNDLE;
    }
    return N3_OK;
}

static int do_load(n3_device_t *device, const uint8_t *in, size_t len)
{
    int status = usable(device);
    const uint8_t *at = in;
    uint8_t k;
    if (status != N3_OK) {
        return status;
    }
    if (in == NULL) {
        return N3_ERR_ARGUMENT;
    }
    status = snapshot_valid(device, in, len);
    if (status != N3_OK) {
        return status;
    }
    at += HEAD;
    for (k = 0; k < device->n_readers; k++) {
        at = get_statistics(device, k, get_readout(device, k, at));
    }
    if (in[5] == N3_SNAPSHOT_LOCAL) {
        take_days(device, at);
        take_own_references(device, at + days_bytes(device));
    }
    return N3_OK;
}

static int do_missed(n3_device_t *device, uint32_t n)
{
    int status = usable(device);
    if (status != N3_OK) {
        return status;
    }
    return n3_rhythm_missed(&device->rhythm, n);
}

/* --- the public calls: each looks at the guards of a device in use before it returns (a test build) --------------- */

int n3_device_input(n3_device_t *device, const char *name, n3_read_t read, void *context)
{
    return guarded(device, do_input(device, name, read, context));
}

int n3_device_frame(n3_device_t *device, const char *name, n3_fill_t fill, void *context)
{
    return guarded(device, do_frame(device, name, fill, context));
}

int n3_device_input_shape(const n3_device_t *device, uint8_t index, uint16_t shape[3])
{
    return guarded(device, do_input_shape(device, index, shape));
}

int n3_device_output(n3_device_t *device, const char *name, n3_act_t act, void *context)
{
    return guarded(device, do_output(device, name, act, context));
}

int n3_device_input_index(const n3_device_t *device, const char *name)
{
    return guarded(device, do_input_index(device, name));
}

int n3_device_output_index(const n3_device_t *device, const char *name)
{
    return guarded(device, do_output_index(device, name));
}

uint32_t n3_device_tick_us(const n3_device_t *device)
{
    const uint32_t us = usable(device) == N3_OK ? device->tick_us : 0;
    (void)guarded(device, N3_OK);
    return us;
}

int n3_device_feedback(n3_device_t *device, const char *name)
{
    return guarded(device, do_feedback(device, name));
}

int n3_device_press(n3_device_t *device, int feedback)
{
    return guarded(device, do_press(device, feedback));
}

int n3_device_reset(n3_device_t *device, int feedback, uint32_t day)
{
    return guarded(device, do_reset(device, feedback, day));
}

int n3_device_forget(n3_device_t *device, int feedback)
{
    return guarded(device, do_forget(device, feedback));
}

int n3_device_target(n3_device_t *device, int feedback, int32_t value)
{
    return guarded(device, do_target(device, feedback, value));
}

int n3_device_side(n3_device_t *device, int feedback, int side)
{
    return guarded(device, do_side(device, feedback, side));
}

int n3_device_taught(n3_device_t *device, const char *output)
{
    return guarded(device, do_taught(device, output));
}

int n3_device_reference(n3_device_t *device, const char *output)
{
    return guarded(device, do_reference(device, output));
}

int n3_device_snapshot(const n3_device_t *device, uint8_t scope, uint8_t *out, size_t len, size_t *written)
{
    return guarded(device, do_snapshot(device, scope, out, len, written));
}

int n3_device_load(n3_device_t *device, const uint8_t *in, size_t len)
{
    return guarded(device, do_load(device, in, len));
}

int n3_device_tick(n3_device_t *device, n3_device_report_t *report, size_t report_size)
{
    return guarded(device, do_tick(device, report, report_size));
}

static int do_health(const n3_device_t *device, n3_health_report_t *health)
{
    const int status = usable(device);
    if (status != N3_OK || health == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    *health = device->last_health;
    return N3_OK;
}

static int do_window(const n3_device_t *device, n3_health_window_t *window)
{
    const int status = usable(device);
    if (status != N3_OK || window == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    *window = device->last_window;
    return device->window_closed;
}

static int do_acting(const n3_device_t *device, n3_device_acting_report_t *acting)
{
    const int status = usable(device);
    if (status != N3_OK || acting == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    *acting = device->last_acting;
    return N3_OK;
}

int n3_device_health(const n3_device_t *device, n3_health_report_t *health)
{
    return guarded(device, do_health(device, health));
}

int n3_device_window(const n3_device_t *device, n3_health_window_t *window)
{
    return guarded(device, do_window(device, window));
}

int n3_device_acting(const n3_device_t *device, n3_device_acting_report_t *acting)
{
    return guarded(device, do_acting(device, acting));
}

int n3_device_missed(n3_device_t *device, uint32_t n)
{
    return guarded(device, do_missed(device, n));
}
