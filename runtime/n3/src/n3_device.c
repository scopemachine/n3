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

/* The DEVICE section and what the layout needs of the parts: counts and largest sizes, nothing kept a part each. */
typedef struct {
    const uint8_t *rows, *names;
    uint8_t device_id, n_parts, n_inputs, n_outputs, n_feedback, commissioning, mute, n_nodes, n_readers;
    uint8_t n_natural, n_acting;
    uint8_t n_remote;      /* the senders a part hears that the device does not host: other devices' */
    uint8_t listened[32];  /* a bit per sender id that a part's tables name */
    uint32_t tick_us, day_ticks;
    uint16_t refit_d;      /* the largest d among the readers that refit */
    uint8_t refit_classes; /* the most classes among them */
    size_t scratch_bytes;  /* the largest a node's tick needs */
    /* what health scores, on a device that has it: each node's sender, the input it reads and its units */
    uint8_t senders[N3_MAX_HOSTED], node_inputs[N3_MAX_HOSTED], units[N3_MAX_HOSTED];
} shape_t;

/* An input's entry in the DEVICE section. */
typedef struct {
    uint8_t kind, reserved;
    uint16_t height, width, channels;
} input_spec_t;

static input_spec_t input_spec(const uint8_t *names, uint8_t n_inputs, uint8_t k)
{
    const uint8_t *entry = input_table(names, n_inputs) + (size_t)k * INPUT_BYTES;
    const input_spec_t spec = {entry[0], entry[1], n3_rd16(entry + 2), n3_rd16(entry + 4), n3_rd16(entry + 6)};
    return spec;
}

static int check_input(const input_spec_t *spec)
{
    const int frame = spec->kind == INPUT_FRAME;
    if (spec->kind > INPUT_FRAME || spec->reserved != 0 ||
        (!frame && (spec->height != 1 || spec->width != 1 || spec->channels != 1)) ||
        (frame && (spec->height == 0 || spec->width == 0 || spec->channels == 0))) {
        return N3_ERR_BUNDLE;
    }
    /* this runtime counts a frame's bytes in 32 bits */
    return (uint64_t)spec->height * spec->width * spec->channels > UINT32_MAX ? N3_ERR_UNSUPPORTED : N3_OK;
}

static uint32_t frame_bytes_of(const input_spec_t *spec)
{
    return spec->kind == INPUT_FRAME ? (uint32_t)spec->height * spec->width * spec->channels : 0u;
}

/* What follows a feedback source's name: its output, what a press names, its kind and a reserved byte. */
static const uint8_t *feedback_tail(const shape_t *s, uint8_t f)
{
    return feedback_entries(s->names, s->n_inputs, s->n_outputs) + (size_t)f * FEEDBACK_BYTES + N3_DEVICE_NAME_BYTES;
}

/* The DEVICE section's counts, rows and names, checked as bundle.md, 17 says. */
static int read_device_section(shape_t *s, const uint8_t *bundle, size_t len)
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
    s->device_id = head[0];
    s->n_parts = head[1];
    s->n_inputs = head[2];
    s->n_outputs = head[3];
    s->n_feedback = head[4];
    s->commissioning = head[5];
    s->mute = head[6];
    s->tick_us = n3_rd32(head + 8);
    s->day_ticks = n3_rd32(head + 12);
    if (s->n_parts < 1 || s->n_parts > N3_MAX_HOSTED || s->n_inputs < 1 || s->mute > N3_HEALTH_MUTE_DAY ||
        (s->mute != 0 && s->commissioning == 0) || head[7] != 0 || s->tick_us < 1 || s->day_ticks < 2) {
        return N3_ERR_BUNDLE;
    }
    s->rows = n3_take(&c, (size_t)s->n_parts * ROW_BYTES, 4);
    s->names = n3_take(&c, ((size_t)s->n_inputs + s->n_outputs) * N3_DEVICE_NAME_BYTES +
                               (size_t)s->n_inputs * INPUT_BYTES +
                               (size_t)s->n_feedback * FEEDBACK_BYTES, 4);
    if (s->rows == NULL || s->names == NULL || c.at != c.len ||
        !names_distinct(s->names, s->n_inputs, N3_DEVICE_NAME_BYTES) ||
        !names_distinct(output_names(s->names, s->n_inputs), s->n_outputs, N3_DEVICE_NAME_BYTES) ||
        !names_distinct(feedback_entries(s->names, s->n_inputs, s->n_outputs), s->n_feedback, FEEDBACK_BYTES)) {
        return N3_ERR_BUNDLE;
    }
    for (k = 0; k < s->n_inputs; k++) {
        const input_spec_t spec = input_spec(s->names, s->n_inputs, k);
        status = check_input(&spec);
        if (status != N3_OK) {
            return status;
        }
    }
    for (k = 0; k < s->n_feedback; k++) {
        const uint8_t *tail = feedback_tail(s, k);
        if (tail[0] >= s->n_outputs || tail[2] > N3_FEEDBACK_SIDE || tail[3] != 0) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

/* Part k of the bundle: its row of the DEVICE section and its PART section. */
typedef struct {
    const uint8_t *row, *bytes;
    size_t len;
} part_t;

static int part_at(const shape_t *s, const uint8_t *bundle, size_t len, uint8_t k, part_t *part)
{
    const int status = n3_bundle_section(bundle, len, (uint16_t)(N3_TAG_PART + k), &part->bytes, &part->len);
    part->row = s->rows + (size_t)k * ROW_BYTES;
    return status == N3_ERR_MISSING ? N3_ERR_BUNDLE : status;
}

static int node_part_open(const shape_t *s, const part_t *part, const n3_plugins_t *plugins, n3_node_t *node,
                          n3_sampler_t *sampler)
{
    const uint8_t *row = part->row;
    input_spec_t input;
    int status;
    if (row[2] >= s->n_inputs) {
        return N3_ERR_BUNDLE;
    }
    input = input_spec(s->names, s->n_inputs, row[2]);
    status = n3_node_open(node, part->bytes, part->len, plugins);
    if (status != N3_OK) {
        return status;
    }
    if (node->sender_id != row[1]) {
        return N3_ERR_BUNDLE;
    }
    if (input.kind == INPUT_FRAME) {
        status = n3_sampler_open(sampler, part->bytes, part->len);
        if (status == N3_OK) {
            return N3_ERR_BUNDLE; /* a node of a frame has no SAMPLER section */
        }
        if (status != N3_ERR_MISSING) {
            return status;
        }
        if (node->front.declared.in_h != input.height || node->front.declared.in_w != input.width ||
            node->front.declared.in_c != input.channels) {
            return N3_ERR_BUNDLE; /* its front's input shape is its frame's */
        }
        sampler->low = 0;
        sampler->count = 0;
        sampler->table = NULL;
        return N3_OK;
    }
    status = n3_sampler_open(sampler, part->bytes, part->len);
    return status == N3_ERR_MISSING ? N3_ERR_BUNDLE : status;
}

static int reader_part_open(const shape_t *s, const part_t *part, n3_reader_t *reader)
{
    const int status = n3_reader_open(reader, part->bytes, part->len);
    if (part->row[2] >= s->n_outputs) {
        return N3_ERR_BUNDLE;
    }
    if (status != N3_OK) {
        return status;
    }
    return reader->sender_id == part->row[1] ? N3_OK : N3_ERR_BUNDLE;
}

static int learns_as(const n3_reader_t *reader, uint8_t kind)
{
    return reader->learns && reader->kind == kind;
}

/* The memory of a natural reader's statistics or of a reader that acts's rows: 0 for a reader that keeps neither. */
static size_t kept_memory(const n3_reader_t *reader)
{
    if (learns_as(reader, N3_LEARN_NATURAL)) {
        return n3_natural_bytes(reader);
    }
    return learns_as(reader, N3_LEARN_ACTS) ? n3_rows_bytes(reader) : 0u;
}

static void mark_listened(shape_t *s, const n3_receiver_t *receiver)
{
    uint8_t k;
    for (k = 0; k < receiver->n_senders; k++) {
        n3_sender_t sender;
        if (n3_receiver_sender(receiver, k, &sender) == N3_OK) {
            s->listened[sender.id >> 3] |= (uint8_t)(1u << (sender.id & 7u));
        }
    }
}

static int listens_to(const shape_t *s, uint8_t id)
{
    return (s->listened[id >> 3] >> (id & 7u)) & 1u;
}

/* The listened senders the device does not host. */
static void count_remote(shape_t *s)
{
    uint8_t k;
    uint16_t id;
    for (k = 0; k < s->n_parts; k++) {
        const uint8_t hosted = s->rows[(size_t)k * ROW_BYTES + 1u];
        s->listened[hosted >> 3] &= (uint8_t)~(1u << (hosted & 7u));
    }
    for (id = 0; id <= UINT8_MAX; id++) {
        s->n_remote = (uint8_t)(s->n_remote + listens_to(s, (uint8_t)id));
    }
}

static int survey_node(shape_t *s, const part_t *part, const n3_plugins_t *plugins)
{
    n3_node_t node;
    n3_sampler_t sampler;
    const int status = node_part_open(s, part, plugins, &node, &sampler);
    if (status != N3_OK) {
        return status;
    }
    if (s->commissioning > 0) {
        if (node.units > UINT8_MAX) {
            return N3_ERR_UNSUPPORTED;
        }
        s->senders[s->n_nodes] = part->row[1];
        s->node_inputs[s->n_nodes] = part->row[2];
        s->units[s->n_nodes] = (uint8_t)node.units;
    }
    if (node.scratch_bytes > s->scratch_bytes) {
        s->scratch_bytes = node.scratch_bytes;
    }
    if (node.has_peers) {
        mark_listened(s, &node.peers);
    }
    s->n_nodes++;
    return N3_OK;
}

static int survey_reader(shape_t *s, const part_t *part)
{
    n3_reader_t reader;
    const int status = reader_part_open(s, part, &reader);
    if (status != N3_OK) {
        return status;
    }
    mark_listened(s, &reader.receiver);
    s->n_natural = (uint8_t)(s->n_natural + learns_as(&reader, N3_LEARN_NATURAL));
    s->n_acting = (uint8_t)(s->n_acting + learns_as(&reader, N3_LEARN_ACTS));
    if (kept_memory(&reader) != 0) {
        const uint16_t d = (uint16_t)(reader.receiver.n_features + 1u);
        if (d > s->refit_d) {
            s->refit_d = d;
        }
        if (reader.receiver.n_classes > s->refit_classes) {
            s->refit_classes = reader.receiver.n_classes;
        }
    }
    s->n_readers++;
    return N3_OK;
}

/* The parts in the order of their rows, ascending by sender id, each from its PART section. */
static int survey_parts(shape_t *s, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins)
{
    uint8_t k;
    for (k = 0; k < s->n_parts; k++) {
        part_t part;
        int status = part_at(s, bundle, len, k, &part);
        if (status != N3_OK) {
            return status;
        }
        if (part.row[3] != 0 || part.row[1] == s->device_id || (k > 0 && part.row[1] <= (part.row - ROW_BYTES)[1])) {
            return N3_ERR_BUNDLE;
        }
        if (part.row[0] == KIND_NODE) {
            status = survey_node(s, &part, plugins);
        } else if (part.row[0] == KIND_READER) {
            status = survey_reader(s, &part);
        } else {
            status = N3_ERR_BUNDLE;
        }
        if (status != N3_OK) {
            return status;
        }
    }
    return N3_OK;
}

/* The reader that decides output `o`, opened: N3_ERR_BUNDLE unless exactly one does. */
static int decider(const shape_t *s, const uint8_t *bundle, size_t len, uint8_t o, n3_reader_t *reader)
{
    part_t part;
    int found = -1, status;
    uint8_t k;
    for (k = 0; k < s->n_parts; k++) {
        const uint8_t *row = s->rows + (size_t)k * ROW_BYTES;
        if (row[0] == KIND_READER && row[2] == o) {
            if (found >= 0) {
                return N3_ERR_BUNDLE;
            }
            found = k;
        }
    }
    if (found < 0) {
        return N3_ERR_BUNDLE;
    }
    status = part_at(s, bundle, len, (uint8_t)found, &part);
    return status == N3_OK ? reader_part_open(s, &part, reader) : status;
}

/* bundle.md, 17: a press for an output that decides ("wrong" among two classes, or a class its reader has); a target
 * or a side for one that acts, naming no class; a side only with a side step, and one side source an output. */
static int feedback_fits(const shape_t *s, uint8_t f, const n3_reader_t *reader)
{
    const uint8_t *tail = feedback_tail(s, f);
    const uint8_t named = tail[1], kind = tail[2], classes = reader->receiver.n_classes;
    uint8_t g;
    if (!learns_as(reader, N3_LEARN_ACTS)) {
        return kind == N3_FEEDBACK_PRESS && (named == 0 ? classes == 2 : named <= classes);
    }
    if (kind == N3_FEEDBACK_PRESS || named != 0 || (kind == N3_FEEDBACK_SIDE && reader->act.side_step == 0)) {
        return 0;
    }
    for (g = 0; g < f; g++) {
        const uint8_t *other = feedback_tail(s, g);
        if (kind == N3_FEEDBACK_SIDE && other[2] == N3_FEEDBACK_SIDE && other[0] == tail[0]) {
            return 0;
        }
    }
    return 1;
}

/* Every output is decided by one reader, and every feedback source fits the reader of its output. */
static int check_wiring(const shape_t *s, const uint8_t *bundle, size_t len)
{
    n3_reader_t reader;
    uint8_t k;
    for (k = 0; k < s->n_outputs; k++) {
        const int status = decider(s, bundle, len, k, &reader);
        if (status != N3_OK) {
            return status;
        }
    }
    for (k = 0; k < s->n_feedback; k++) {
        const int status = decider(s, bundle, len, feedback_tail(s, k)[0], &reader);
        if (status != N3_OK || !feedback_fits(s, k, &reader)) {
            return status != N3_OK ? status : N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

/* Everything the bundle must satisfy to open, and what the layout needs of it; nothing is written but `s`. */
static int survey(shape_t *s, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins)
{
    int status;
    memset(s, 0, sizeof *s);
    status = read_device_section(s, bundle, len);
    if (status == N3_OK) {
        status = survey_parts(s, bundle, len, plugins);
    }
    if (status == N3_OK) {
        count_remote(s);
        status = check_wiring(s, bundle, len);
    }
    if (status == N3_OK && s->commissioning > 0) {
        status = n3_health_check(s->n_nodes, s->senders, s->node_inputs, s->units, s->day_ticks, s->commissioning,
                                 s->mute);
    }
    return status;
}

/* --- the layout: every region at the bundle's own size, aligned to 8, and a guard after each in a test build -------- */

typedef struct {
    uint8_t *block; /* NULL to measure */
    size_t at, n_guards;
    size_t *guards; /* where each guard lies, once the block holds their list */
    size_t guards_max;
    int overflow;
} cursor_t;

/* The region of `count` items of `each` bytes: the cursor moves past it, and past its guard. Its start in the block,
 * NULL when measuring. */
static void *take(cursor_t *c, size_t count, size_t each)
{
    const size_t start = c->at;
    size_t bytes;
    if (count != 0 && each > (SIZE_MAX - 7u) / count) {
        c->overflow = 1;
        return NULL;
    }
    bytes = (count * each + 7u) & ~(size_t)7u;
    if (bytes > SIZE_MAX - N3_GUARD_BYTES - start) {
        c->overflow = 1;
        return NULL;
    }
    if (bytes != 0) {
        c->at = start + bytes + N3_GUARD_BYTES;
        if (c->guards != NULL && c->n_guards < c->guards_max) {
            c->guards[c->n_guards] = start + bytes;
        }
        c->n_guards++;
    }
    return c->block != NULL ? c->block + start : NULL;
}

/* The device's own struct and, in a test build, the list of its guards: at most a region a part four times over, one
 * an input, and the device's own. */
static void take_struct(n3_device_t *d, cursor_t *c, const shape_t *s)
{
    (void)take(c, 1, sizeof *d);
#ifdef N3_DEVICE_GUARDS
    {
        const size_t first = c->at - N3_GUARD_BYTES;
        size_t *guards;
        c->guards_max = 56u + 4u * (size_t)s->n_parts + s->n_inputs;
        guards = take(c, c->guards_max, sizeof *guards);
        if (guards != NULL) {
            guards[0] = first;
            guards[1] = c->at - N3_GUARD_BYTES;
            d->guard_at = c->guards = guards;
        }
    }
#else
    (void)d;
    (void)s;
#endif
}

/* An array each for what the device hosts and what it is wired to. */
static void take_records(n3_device_t *d, cursor_t *c, const shape_t *s)
{
    d->nodes = take(c, s->n_nodes, sizeof *d->nodes);
    d->node_states = take(c, s->n_nodes, sizeof *d->node_states);
    d->samplers = take(c, s->n_nodes, sizeof *d->samplers);
    d->node_hosts = take(c, s->n_nodes, sizeof *d->node_hosts);
    d->readers = take(c, s->n_readers, sizeof *d->readers);
    d->reader_states = take(c, s->n_readers, sizeof *d->reader_states);
    d->reader_hosts = take(c, s->n_readers, sizeof *d->reader_hosts);
    d->acting = take(c, s->n_acting, sizeof *d->acting);
    d->natural = take(c, s->n_natural, sizeof *d->natural);
    d->rows = take(c, s->n_acting, sizeof *d->rows);
    d->inputs = take(c, s->n_inputs, sizeof *d->inputs);
    d->outputs = take(c, s->n_outputs, sizeof *d->outputs);
    d->feedback = take(c, s->n_feedback, sizeof *d->feedback);
}

static void take_node_memory(n3_device_t *d, cursor_t *c, uint8_t n, const n3_node_t *node, uint8_t input,
                             uint8_t part)
{
    n3_device_node_t host;
    host.state_bytes = n3_node_state_bytes(node);
    host.state_mem = take(c, host.state_bytes, 1);
    host.input = input;
    host.part = part;
    if (c->block != NULL) {
        d->node_hosts[n] = host;
    }
}

static void take_reader_memory(n3_device_t *d, cursor_t *c, uint8_t r, const n3_reader_t *reader,
                               n3_device_reader_t host)
{
    host.state_bytes = n3_reader_state_bytes(reader);
    host.acting_bytes = n3_acting_bytes(reader);
    host.statistics_bytes = kept_memory(reader);
    host.state_mem = take(c, host.state_bytes, 1);
    host.acting_mem = take(c, host.acting_bytes, 1);
    host.muted_before = take(c, (reader->receiver.n_senders + 7u) / 8u, 1);
    host.statistics = take(c, host.statistics_bytes, 1);
    if (c->block != NULL) {
        d->reader_hosts[r] = host;
    }
}

/* Each part's own memory, in the order of the rows; its place among the nodes or the readers. */
static int take_part_memory(n3_device_t *d, cursor_t *c, const shape_t *s, const uint8_t *bundle, size_t len,
                            const n3_plugins_t *plugins)
{
    uint8_t k, nodes = 0, readers = 0, natural = 0, acting = 0;
    for (k = 0; k < s->n_parts; k++) {
        part_t part;
        int status = part_at(s, bundle, len, k, &part);
        if (status == N3_OK && part.row[0] == KIND_NODE) {
            n3_node_t node;
            n3_sampler_t sampler;
            status = node_part_open(s, &part, plugins, &node, &sampler);
            if (status == N3_OK) {
                take_node_memory(d, c, nodes++, &node, part.row[2], k);
            }
        } else if (status == N3_OK) {
            n3_reader_t reader;
            status = reader_part_open(s, &part, &reader);
            if (status == N3_OK) {
                n3_device_reader_t host;
                memset(&host, 0, sizeof host);
                host.part = k;
                host.kept = learns_as(&reader, N3_LEARN_NATURAL) ? natural++ : NOT_KEPT;
                host.acting = learns_as(&reader, N3_LEARN_ACTS) ? acting++ : NOT_KEPT;
                take_reader_memory(d, c, readers++, &reader, host);
            }
        }
        if (status != N3_OK) {
            return status;
        }
    }
    return N3_OK;
}

static size_t health_work_bytes(const shape_t *s)
{
    uint16_t max_units = 0, max_others = 0;
    (void)n3_health_sizes(s->n_nodes, s->node_inputs, s->units, &max_units, &max_others);
    return n3_health_work_bytes_at(max_units, max_others, s->n_nodes);
}

static size_t health_memory(const shape_t *s)
{
    return n3_health_bytes(s->n_nodes, s->node_inputs, s->units, s->commissioning, s->mute);
}

/* What the parts share: a refit's scratch, health, a node's scratch and the Rhythm Machine. */
static void take_shared_memory(n3_device_t *d, cursor_t *c, const shape_t *s)
{
    d->work_mem = take(c, n3_natural_work_bytes(s->refit_d, s->refit_classes), 1);
    if (s->commissioning > 0) {
        d->health_mem = take(c, health_memory(s), 1);
        d->health_work = take(c, 1, sizeof *d->health_work);
        d->health_work_mem = take(c, health_work_bytes(s), 1);
    }
    d->scratch = take(c, s->scratch_bytes > 0 ? s->scratch_bytes : 1u, 1);
    d->rhythm_ids = take(c, s->n_parts, 1);
    d->rhythm_types = take(c, s->n_parts, 1);
    d->rhythm_mem = take(c, N3_RHYTHM_BYTES(s->n_parts), 1);
}

static uint16_t slots_of(const shape_t *s)
{
    return (uint16_t)(s->n_parts + N3_HEARTBEAT_FRAMES(s->n_parts));
}

/* What a tick works in: the frames of this tick and the one before, and the arrays its parts and reports fill. */
static void take_buffers(n3_device_t *d, cursor_t *c, const shape_t *s)
{
    n3_device_buffers_t *b = &d->buffers;
    const size_t slots = slots_of(s);
    const size_t waiting = 2u * (size_t)s->n_remote; /* a ports message and a heartbeat frame a remote sender */
    d->sent_len = take(c, 2u * slots, sizeof *d->sent_len);
    d->sent = take(c, 2u * slots, N3_RADIO_FRAME_BYTES);
    d->held_len = take(c, s->n_nodes, sizeof *d->held_len);
    d->remote_ids = take(c, s->n_remote, 1);
    d->inbox_len = take(c, waiting, 1);
    d->inbox = take(c, waiting, N3_RADIO_FRAME_BYTES);
    b->heard = take(c, slots + waiting, sizeof *b->heard);
    b->heard_len = take(c, slots + waiting, sizeof *b->heard_len);
    b->sent = take(c, slots, sizeof *b->sent);
    b->frames = take(c, slots, sizeof *b->frames);
    b->frame_len = take(c, slots, sizeof *b->frame_len);
    b->codes = take(c, s->n_nodes, sizeof *b->codes);
    b->cards = take(c, s->n_parts, N3_CARD_BYTES);
    b->nodes = take(c, s->n_nodes, sizeof *b->nodes);
    b->readers = take(c, s->n_readers, sizeof *b->readers);
    b->node_sender = take(c, s->n_nodes, 1);
    b->reader_sender = take(c, s->n_readers, 1);
    b->node_status = take(c, s->n_nodes, sizeof *b->node_status);
    b->reader_status = take(c, s->n_readers, sizeof *b->reader_status);
    b->readings = take(c, s->n_inputs, sizeof *b->readings);
    b->decisions = take(c, s->n_outputs, 1);
    b->feedback = take(c, s->n_feedback, 1);
    b->acting_feedback = take(c, s->n_feedback, 1);
    b->acting_outputs = take(c, s->n_outputs, 1);
    b->acting = take(c, s->n_outputs, sizeof *b->acting);
}

/* Each input, with a frame input's bytes. */
static void take_inputs(n3_device_t *d, cursor_t *c, const shape_t *s)
{
    uint8_t k;
    for (k = 0; k < s->n_inputs; k++) {
        const input_spec_t spec = input_spec(s->names, s->n_inputs, k);
        const uint32_t bytes = frame_bytes_of(&spec);
        uint8_t *frame = take(c, bytes, 1);
        if (c->block != NULL) {
            n3_device_input_t *input = &d->inputs[k];
            input->kind = spec.kind;
            input->shape[0] = spec.height;
            input->shape[1] = spec.width;
            input->shape[2] = spec.channels;
            input->bytes = bytes;
            input->frame = bytes != 0 ? frame : NULL;
        }
    }
}

/* Every region of the device, in order, each pointer of `d` set to its own. Measuring (no block), `d` is a scratch
 * struct and only the cursor's sizes count. */
static int arrange(n3_device_t *d, cursor_t *c, const shape_t *s, const uint8_t *bundle, size_t len,
                   const n3_plugins_t *plugins)
{
    int status;
    take_struct(d, c, s);
    take_records(d, c, s);
    status = take_part_memory(d, c, s, bundle, len, plugins);
    if (status != N3_OK) {
        return status;
    }
    take_shared_memory(d, c, s);
    take_buffers(d, c, s);
    take_inputs(d, c, s);
    return c->overflow ? N3_ERR_UNSUPPORTED : N3_OK;
}

/* --- opening: the device written into the block ------------------------------------------------------------------ */

/* The device input group `g` hears through its node, or -1: its senders are not on the device. */
static int heard_input(const n3_device_t *d, const n3_receiver_t *r, uint8_t g)
{
    int input = -1;
    uint8_t s, j;
    for (s = 0; s < r->n_senders; s++) {
        n3_sender_t sender;
        if (n3_receiver_sender(r, s, &sender) != N3_OK || sender.group != g) {
            continue;
        }
        for (j = 0; j < d->n_nodes; j++) {
            if (d->nodes[j].sender_id == sender.id) {
                input = d->node_hosts[j].input;
            }
        }
    }
    return input;
}

/* The gate's inputs (16l): groups that hear one device input share the first such group's number, and any other group
 * is an input of its own. Group numbers, so a label fits its byte however many groups there are. */
static void label_inputs(const n3_device_t *d, const n3_receiver_t *r, uint8_t *group_input)
{
    uint8_t first[N3_DEVICE_MAX_NAMES], g;
    memset(first, UINT8_MAX, sizeof first); /* past the last group */
    for (g = 0; g < r->n_groups; g++) {
        const int input = heard_input(d, r, g);
        if (input < 0) {
            group_input[g] = g;
            continue;
        }
        if (first[input] == UINT8_MAX) {
            first[input] = g;
        }
        group_input[g] = first[input];
    }
}

static void start_acting(n3_device_t *d)
{
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        const n3_device_reader_t *host = &d->reader_hosts[k];
        n3_acting_t *acting;
        if (host->acting == NOT_KEPT) {
            continue;
        }
        acting = &d->acting[host->acting];
        (void)n3_acting_start(&d->readers[k], acting, host->acting_mem, host->acting_bytes, NULL);
        label_inputs(d, &d->readers[k].receiver, acting->group_input);
    }
}

static void place_remote(n3_device_t *d, const shape_t *s)
{
    uint16_t id;
    for (id = 0; id <= UINT8_MAX; id++) {
        if (listens_to(s, (uint8_t)id)) {
            d->remote_ids[d->n_remote++] = (uint8_t)id;
        }
    }
}

/* The DEVICE section's facts, and what each output and feedback source is from the start. */
static void place(n3_device_t *d, const shape_t *s)
{
    uint8_t k;
    d->device_id = s->device_id;
    d->commissioning = s->commissioning;
    d->mute = s->mute;
    d->tick_us = s->tick_us;
    d->day_ticks = s->day_ticks;
    d->n_parts = s->n_parts;
    d->n_inputs = s->n_inputs;
    d->n_outputs = s->n_outputs;
    d->n_feedback = s->n_feedback;
    d->names = s->names;
    d->slots = slots_of(s);
    d->scratch_bytes = s->scratch_bytes;
    for (k = 0; k < s->n_outputs; k++) {
        d->outputs[k].shown = N3_NO_DECISION;
    }
    for (k = 0; k < s->n_feedback; k++) {
        const uint8_t *tail = feedback_tail(s, k);
        d->feedback[k].output = tail[0];
        d->feedback[k].named = tail[1];
        d->feedback[k].kind = tail[2];
    }
}

/* The parts in the order of their rows, each from its PART section, opened in their places. */
static int open_parts(n3_device_t *d, const shape_t *s, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins)
{
    uint8_t k;
    for (k = 0; k < s->n_parts; k++) {
        part_t part;
        int status = part_at(s, bundle, len, k, &part);
        if (status == N3_OK && part.row[0] == KIND_NODE) {
            const uint8_t n = d->n_nodes++;
            status = node_part_open(s, &part, plugins, &d->nodes[n], &d->samplers[n]);
            d->buffers.node_sender[n] = part.row[1];
        } else if (status == N3_OK) {
            const uint8_t r = d->n_readers++;
            status = reader_part_open(s, &part, &d->readers[r]);
            d->buffers.reader_sender[r] = part.row[1];
            if (status == N3_OK) {
                d->outputs[part.row[2]].reader = r;
            }
        }
        if (status != N3_OK) {
            return status;
        }
    }
    return N3_OK;
}

/* The quickest part's rhythm, the lowest row among equals. */
typedef struct {
    uint8_t ticks, tenths, part;
} quickest_t;

static void heard_at_rhythm(quickest_t *quickest, uint8_t ticks, uint8_t tenths, uint8_t part)
{
    if (ticks < quickest->ticks || (ticks == quickest->ticks && part < quickest->part)) {
        quickest->ticks = ticks;
        quickest->tenths = tenths;
        quickest->part = part;
    }
}

/* The Rhythm Machine of every part, at the quickest rhythm the device hosts (arithmetic.md, 16c). */
static int start_rhythm(n3_device_t *d)
{
    quickest_t quickest = {UINT8_MAX, 0, UINT8_MAX};
    uint8_t k;
    for (k = 0; k < d->n_nodes; k++) {
        const uint8_t part = d->node_hosts[k].part;
        d->rhythm_ids[part] = d->nodes[k].sender_id;
        d->rhythm_types[part] = d->nodes[k].node_type;
        heard_at_rhythm(&quickest, d->nodes[k].heartbeat_ticks, d->nodes[k].period_tenths, part);
    }
    for (k = 0; k < d->n_readers; k++) {
        const uint8_t part = d->reader_hosts[k].part;
        d->rhythm_ids[part] = d->readers[k].sender_id;
        d->rhythm_types[part] = N3_SENDER_READER;
        heard_at_rhythm(&quickest, d->readers[k].heartbeat_ticks, d->readers[k].period_tenths, part);
    }
    return n3_rhythm_start(&d->rhythm, d->device_id, quickest.ticks, quickest.tenths, d->rhythm_ids, d->rhythm_types,
                           d->n_parts, d->day_ticks, d->rhythm_mem, N3_RHYTHM_BYTES(d->n_parts));
}

#ifdef N3_DEVICE_GUARDS
static void set_guards(n3_device_t *d, const cursor_t *c)
{
    size_t k;
    d->n_guards = c->n_guards;
    for (k = 0; k < d->n_guards; k++) {
        memset((uint8_t *)d + d->guard_at[k], N3_GUARD_BYTE, N3_GUARD_BYTES);
    }
}

/* A guard that is not as it was set is a region that overran: no way back from that in a build that looks for it. */
static void check_guards(const n3_device_t *d)
{
    size_t k, b;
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
static int start_states(n3_device_t *d)
{
    uint8_t k;
    for (k = 0; k < d->n_nodes; k++) {
        const int status = n3_node_start(&d->nodes[k], &d->node_states[k], d->node_hosts[k].state_mem,
                                         d->node_hosts[k].state_bytes);
        if (status != N3_OK) {
            return status;
        }
    }
    for (k = 0; k < d->n_readers; k++) {
        const int status = n3_reader_start(&d->readers[k], &d->reader_states[k], d->reader_hosts[k].state_mem,
                                           d->reader_hosts[k].state_bytes);
        if (status != N3_OK) {
            return status;
        }
    }
    return N3_OK;
}

/* Each natural reader's statistics, and each reader that acts's rows, empty over the memory the layout gives them. */
static int start_statistics(n3_device_t *d)
{
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        const n3_device_reader_t *host = &d->reader_hosts[k];
        int status = N3_OK;
        if (host->kept != NOT_KEPT) {
            status = n3_natural_start(&d->readers[k], &d->natural[host->kept], host->statistics,
                                      host->statistics_bytes);
        } else if (host->acting != NOT_KEPT) {
            status = n3_rows_start(&d->readers[k], &d->rows[host->acting], host->statistics, host->statistics_bytes);
        }
        if (status != N3_OK) {
            return status;
        }
    }
    return N3_OK;
}

static int start_health(n3_device_t *d, const shape_t *s)
{
    int status;
    if (s->commissioning == 0) {
        return N3_OK;
    }
    status = n3_health_start(&d->health, d->health_mem, health_memory(s), s->n_nodes, s->senders, s->node_inputs,
                             s->units, s->day_ticks, s->commissioning, s->mute);
    return status != N3_OK ? status
                           : n3_health_work_start(d->health_work, &d->health, d->health_work_mem,
                                                  health_work_bytes(s));
}

static int build(n3_device_t *d, const shape_t *s, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins)
{
    uint8_t digest[N3_DIGEST_BYTES];
    int status;
    place(d, s);
    place_remote(d, s);
    status = open_parts(d, s, bundle, len, plugins);
    if (status == N3_OK) {
        status = start_rhythm(d);
    }
    if (status == N3_OK) {
        status = start_states(d);
    }
    if (status == N3_OK) {
        status = start_health(d, s);
    }
    if (status == N3_OK && s->refit_d > 0) {
        status = n3_natural_work_start(&d->work, s->refit_d, s->refit_classes, d->work_mem,
                                       n3_natural_work_bytes(s->refit_d, s->refit_classes));
    }
    if (status == N3_OK) {
        status = start_statistics(d);
    }
    if (status != N3_OK) {
        return status;
    }
    n3_sha256(bundle, len, digest);
    memcpy(d->fingerprint, digest, N3_DEVICE_FINGERPRINT);
    start_acting(d);
    return N3_OK;
}

/* The bytes of the block a surveyed bundle needs. */
static int measure(const shape_t *s, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins, size_t *bytes)
{
    n3_device_t scratch;
    cursor_t c;
    int status;
    memset(&c, 0, sizeof c);
    status = arrange(&scratch, &c, s, bundle, len, plugins);
    if (status == N3_OK) {
        *bytes = c.at;
    }
    return status;
}

int n3_device_needs(const uint8_t *bundle, size_t len, const n3_plugins_t *plugins, size_t *bytes)
{
    shape_t shape;
    int status;
    if (bundle == NULL || !n3_plugins_sized(plugins) || bytes == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (n3_plugins_ask_more(plugins)) {
        return N3_ERR_UNSUPPORTED;
    }
    status = survey(&shape, bundle, len, plugins);
    return status == N3_OK ? measure(&shape, bundle, len, plugins, bytes) : status;
}

int n3_device_open(void *block, size_t block_bytes, const uint8_t *bundle, size_t len, const n3_plugins_t *plugins,
                   n3_device_t **device)
{
    shape_t shape;
    cursor_t c;
    n3_device_t *d = block;
    size_t need = 0;
    int status;
    if (block == NULL || bundle == NULL || !n3_plugins_sized(plugins) || device == NULL || !n3_aligned8(block)) {
        return N3_ERR_ARGUMENT;
    }
    if (n3_plugins_ask_more(plugins)) {
        return N3_ERR_UNSUPPORTED;
    }
    status = survey(&shape, bundle, len, plugins);
    if (status == N3_OK) {
        status = measure(&shape, bundle, len, plugins, &need);
    }
    if (status != N3_OK) {
        return status;
    }
    if (block_bytes < need) {
        return N3_ERR_BUFFER;
    }
    memset(block, 0, need);
    memset(&c, 0, sizeof c);
    c.block = block;
    status = arrange(d, &c, &shape, bundle, len, plugins);
    if (status == N3_OK) {
        status = build(d, &shape, bundle, len, plugins);
    }
    if (status != N3_OK) {
        return status;
    }
#ifdef N3_DEVICE_GUARDS
    set_guards(d, &c);
#endif
    d->mark = N3_DEVICE_MARK;
    *device = d;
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
    if (device->inputs[k].kind == INPUT_FRAME) {
        return N3_ERR_ARGUMENT;
    }
    device->inputs[k].read = read;
    device->inputs[k].context = context;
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
    if (device->inputs[k].kind == INPUT_READING) {
        return N3_ERR_ARGUMENT;
    }
    device->inputs[k].fill = fill;
    device->inputs[k].context = context;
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
    shape[0] = device->inputs[index].shape[0];
    shape[1] = device->inputs[index].shape[1];
    shape[2] = device->inputs[index].shape[2];
    return device->inputs[index].kind;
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
    device->outputs[k].act = act;
    device->outputs[k].context = context;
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
    return feedback < 0 || feedback >= device->n_feedback || device->feedback[feedback].kind != kind ? N3_ERR_ARGUMENT
                                                                                                    : N3_OK;
}

static int do_press(n3_device_t *device, int feedback)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK) {
        return status;
    }
    device->feedback[feedback].pressed = 1;
    return N3_OK;
}

static int do_reset(n3_device_t *device, int feedback, uint32_t day)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK || day == 0) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    device->feedback[feedback].reset_day = day;
    return N3_OK;
}

static int do_forget(n3_device_t *device, int feedback)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK) {
        return status;
    }
    device->feedback[feedback].forget = 1;
    return N3_OK;
}

static int do_target(n3_device_t *device, int feedback, int32_t value)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_TARGET);
    const n3_act_spec_t *a;
    if (status != N3_OK) {
        return status;
    }
    a = &device->readers[device->outputs[device->feedback[feedback].output].reader].act;
    if (value < a->low || value > a->high) {
        return N3_ERR_ARGUMENT;
    }
    device->feedback[feedback].target = value;
    device->feedback[feedback].has_target = 1;
    return N3_OK;
}

static int do_side(n3_device_t *device, int feedback, int side)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_SIDE);
    if (status != N3_OK || (side != 1 && side != -1)) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    device->feedback[feedback].side = (int8_t)side;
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
    return device->reader_hosts[device->outputs[k].reader].acting == NOT_KEPT ? N3_ERR_ARGUMENT : k;
}

static int do_taught(n3_device_t *device, const char *output)
{
    const int k = acting_output(device, output);
    if (k < 0) {
        return k;
    }
    device->outputs[k].taught = 1;
    return N3_OK;
}

static int do_reference(n3_device_t *device, const char *output)
{
    const int k = acting_output(device, output);
    if (k < 0) {
        return k;
    }
    device->outputs[k].referenced = 1;
    return N3_OK;
}

/* arithmetic.md, 16l, "The step's gains": the gains of the reader of output `output`, at once. */
static int do_gains(n3_device_t *device, const char *output, const uint16_t *gains, size_t n)
{
    const int k = acting_output(device, output);
    uint8_t reader;
    if (k < 0) {
        return k;
    }
    reader = device->outputs[k].reader;
    if (n > UINT16_MAX) {
        return N3_ERR_ARGUMENT;
    }
    return n3_acting_gains(&device->readers[reader], &device->acting[device->reader_hosts[reader].acting], gains,
                           (uint16_t)n);
}

static int do_acting_input(const n3_device_t *device, const char *output, int64_t *readout, int16_t *deviation,
                           size_t n)
{
    const int k = acting_output(device, output);
    uint8_t reader;
    if (k < 0) {
        return k;
    }
    reader = device->outputs[k].reader;
    if (n > UINT16_MAX) {
        return N3_ERR_ARGUMENT;
    }
    return n3_acting_input(&device->readers[reader], &device->reader_states[reader],
                           &device->acting[device->reader_hosts[reader].acting], readout, deviation, (uint16_t)n);
}

/* arithmetic.md, 16h: a press corrects reader k, naming class `named` - 1, or saying "wrong" for 0. */
static int press(n3_device_t *d, uint8_t k, uint8_t named)
{
    const uint8_t kept = d->reader_hosts[k].kept;
    if (kept != NOT_KEPT) {
        n3_natural_t *natural = &d->natural[kept];
        return named == 0 ? n3_natural_wrong(&d->readers[k], &d->reader_states[k], natural, &d->work)
                          : n3_natural_correct(&d->readers[k], &d->reader_states[k], natural, &d->work,
                                               (uint8_t)(named - 1));
    }
    return named == 0 ? n3_reader_wrong(&d->readers[k], &d->reader_states[k])
                      : n3_reader_correct(&d->readers[k], &d->reader_states[k], (uint8_t)(named - 1));
}

/* 16h step 1: a target source's last target (kept as a row), a side source's last side. */
static void take_acting_feedback(n3_device_t *d, uint8_t f)
{
    n3_device_feedback_t *source = &d->feedback[f];
    const uint8_t k = d->outputs[source->output].reader, a = d->reader_hosts[k].acting;
    if (a == NOT_KEPT) {
        return;
    }
    if (source->has_target != 0) {
        const int32_t value = source->target;
        source->has_target = 0;
        if (n3_acting_target(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->rows[a], value) == 1) {
            d->buffers.acting_feedback[f] |= N3_TOOK_TARGET;
        }
    }
    if (source->side != 0) {
        const int side = source->side;
        source->side = 0;
        if (n3_acting_side(&d->readers[k], &d->reader_states[k], &d->acting[a], side) == 1) {
            d->buffers.acting_feedback[f] |= N3_TOOK_SIDE;
        }
    }
}

/* 16h step 1, then: per output that acts, a pending taught, then a pending reference. */
static void take_acting_calls(n3_device_t *d)
{
    uint8_t o;
    for (o = 0; o < d->n_outputs; o++) {
        n3_device_output_t *output = &d->outputs[o];
        const uint8_t k = output->reader, a = d->reader_hosts[k].acting;
        if (a == NOT_KEPT) {
            continue;
        }
        if (output->taught != 0) {
            output->taught = 0;
            if (n3_acting_taught(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->rows[a],
                                 &d->work) == N3_OK) {
                d->buffers.acting_outputs[o] |= N3_OUTPUT_TAUGHT;
            }
        }
        if (output->referenced != 0) {
            output->referenced = 0;
            if (n3_acting_reference(&d->readers[k], &d->acting[a]) == N3_OK) {
                d->buffers.acting_outputs[o] |= N3_OUTPUT_REFERENCED;
            }
        }
    }
}

/* A reader that acts takes a change of its muted set up at once (16l), from what it heard before the change. */
static void take_up(n3_device_t *d, uint8_t k)
{
    const n3_device_reader_t *host = &d->reader_hosts[k];
    const size_t muted_bytes = (size_t)(d->readers[k].receiver.n_senders + 7u) / 8u;
    if (host->acting != NOT_KEPT && memcmp(d->reader_states[k].muted, host->muted_before, muted_bytes) != 0) {
        (void)n3_acting_refit(&d->readers[k], &d->reader_states[k], &d->acting[host->acting], &d->rows[host->acting],
                              &d->work);
    }
}

static void remember_muted(n3_device_t *d, uint8_t k)
{
    const size_t muted_bytes = (size_t)(d->readers[k].receiver.n_senders + 7u) / 8u;
    memcpy(d->reader_hosts[k].muted_before, d->reader_states[k].muted, muted_bytes);
}

/* A feedback source's pending forget: the reader of its output goes back to its bundle's readout. */
static void forget(n3_device_t *d, uint8_t k)
{
    const uint8_t kept = d->reader_hosts[k].kept;
    if (kept != NOT_KEPT) {
        n3_natural_clear(&d->readers[k], &d->natural[kept]);
    }
    (void)n3_reader_forget(&d->readers[k], &d->reader_states[k]);
}

static void reset(n3_device_t *d, uint8_t k, uint32_t day)
{
    const uint8_t kept = d->reader_hosts[k].kept;
    if (kept != NOT_KEPT) {
        (void)n3_natural_reset(&d->readers[k], &d->reader_states[k], &d->natural[kept], &d->work, day);
    } else {
        (void)n3_reader_reset(&d->readers[k], &d->reader_states[k], day);
    }
}

/* What one feedback source was given since the last tick: a forget, then a reset, then a press. */
static void take_source(n3_device_t *d, uint8_t f)
{
    n3_device_feedback_t *source = &d->feedback[f];
    const uint8_t k = d->outputs[source->output].reader;
    uint8_t took = 0;
    if (source->forget != 0) {
        source->forget = 0;
        forget(d, k);
        took |= N3_TOOK_FORGET;
    }
    if (source->reset_day != 0) {
        const uint32_t day = source->reset_day;
        source->reset_day = 0;
        reset(d, k, day);
        took |= N3_TOOK_RESET;
    }
    if (source->pressed != 0) {
        source->pressed = 0;
        took |= press(d, k, source->named) == 1 ? N3_TOOK_PRESS | N3_TOOK_LEARNT : N3_TOOK_PRESS;
    }
    d->buffers.feedback[f] = took;
}

static void take_feedback(n3_device_t *d)
{
    uint8_t f;
    for (f = 0; f < d->n_feedback; f++) {
        take_source(d, f);
        take_acting_feedback(d, f);
    }
    take_acting_calls(d);
}

/* Health's night, its mutes and unmutes in every reader that hears those senders, then the natural refits (16g). */
static void run_night(n3_device_t *d, n3_device_report_t *report)
{
    uint8_t k, line;
    const int has_health = d->commissioning > 0 && n3_health_night(&d->health, d->health_work, &d->last_health) == N3_OK;
    for (k = 0; k < d->n_readers; k++) {
        const uint8_t kept = d->reader_hosts[k].kept;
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
        take_up(d, k);
        if (kept != NOT_KEPT) {
            (void)n3_natural_night(&d->readers[k], &d->reader_states[k], &d->natural[kept], &d->work);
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

static size_t *sent_len_at(const n3_device_t *d, uint8_t side, uint16_t slot)
{
    return d->sent_len + (size_t)side * d->slots + slot;
}

static uint8_t *sent_at(const n3_device_t *d, uint8_t side, uint16_t slot)
{
    return d->sent + ((size_t)side * d->slots + slot) * N3_RADIO_FRAME_BYTES;
}

/* The messages of the slots from `first` up to `end` (in the buffer `side`) but `self`'s, appended to the heard. */
static size_t gather(n3_device_t *d, uint8_t side, uint16_t first, uint16_t end, uint16_t self, size_t n)
{
    uint16_t k;
    for (k = first; k < end; k++) {
        if (k != self && *sent_len_at(d, side, k) != 0) {
            d->buffers.heard[n] = sent_at(d, side, k);
            d->buffers.heard_len[n++] = *sent_len_at(d, side, k);
        }
    }
    return n;
}

/* What this device's nodes sent this tick, and the message a node's policy withheld, appended to the heard: the radio
 * keeps the policy, the device's own readers do not (16h). */
static size_t gather_own_nodes(n3_device_t *d, size_t n)
{
    uint16_t k;
    for (k = 0; k < d->n_nodes; k++) {
        const size_t len = *sent_len_at(d, d->now, k) != 0 ? *sent_len_at(d, d->now, k) : d->held_len[k];
        if (len != 0) {
            d->buffers.heard[n] = sent_at(d, d->now, k);
            d->buffers.heard_len[n++] = len;
        }
    }
    return n;
}

/* What other devices sent since the last tick, appended to the heard. */
static size_t gather_remote(n3_device_t *d, size_t n)
{
    uint16_t k;
    for (k = 0; k < 2u * d->n_remote; k++) {
        if (d->inbox_len[k] != 0) {
            d->buffers.heard[n] = d->inbox + (size_t)k * N3_RADIO_FRAME_BYTES;
            d->buffers.heard_len[n++] = d->inbox_len[k];
        }
    }
    return n;
}

/* Every node, on its input, on what other devices sent and on what the device sent the tick before. */
static void step_nodes(n3_device_t *d, const n3_now_t *at)
{
    const uint8_t now = d->now, before = (uint8_t)(now ^ 1u);
    n3_device_buffers_t *b = &d->buffers;
    uint8_t k, sampled;
    for (k = 0; k < d->n_nodes; k++) {
        const uint8_t i = d->node_hosts[k].input;
        const uint8_t *input = d->inputs[i].frame;
        size_t n;
        if (d->inputs[i].kind != INPUT_FRAME) {
            sampled = n3_sample(&d->samplers[k], b->readings[i]);
            input = &sampled;
        }
        n = gather(d, before, 0, d->slots, k, gather_remote(d, 0));
        b->node_status[k] = n3_node_step(&d->nodes[k], &d->node_states[k], at, input, b->heard, b->heard_len, n,
                                         d->scratch, d->scratch_bytes, sent_at(d, now, k), N3_RADIO_FRAME_BYTES,
                                         sent_len_at(d, now, k), &b->nodes[k]);
        d->held_len[k] = 0;
        if (b->node_status[k] != N3_OK) {
            *sent_len_at(d, now, k) = 0;
            n3_node_card(&d->nodes[k], &d->node_states[k], b->nodes[k].card);
        } else if (*sent_len_at(d, now, k) == 0 &&
                   n3_node_withheld(&d->nodes[k], &d->node_states[k], sent_at(d, now, k), N3_RADIO_FRAME_BYTES,
                                    &d->held_len[k]) != N3_OK) {
            d->held_len[k] = 0;
        }
        memcpy(b->cards + (size_t)d->node_hosts[k].part * N3_CARD_BYTES, b->nodes[k].card, N3_CARD_BYTES);
        b->codes[k] = d->node_states[k].z;
    }
}

/* Every reader, on what other devices sent, what the nodes sent this tick and what the readers and the heartbeat sent
 * the tick before. */
static void step_readers(n3_device_t *d, const n3_now_t *at)
{
    const uint8_t now = d->now, before = (uint8_t)(now ^ 1u);
    n3_device_buffers_t *b = &d->buffers;
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        const uint16_t slot = (uint16_t)(d->n_nodes + k);
        size_t n = gather_own_nodes(d, gather_remote(d, 0));
        n = gather(d, before, d->n_nodes, d->slots, slot, n);
        b->reader_status[k] = n3_reader_step(&d->readers[k], &d->reader_states[k], at, b->heard, b->heard_len, n,
                                             sent_at(d, now, slot), N3_RADIO_FRAME_BYTES, sent_len_at(d, now, slot),
                                             &b->readers[k]);
        if (b->reader_status[k] != N3_OK) {
            *sent_len_at(d, now, slot) = 0;
            b->readers[k].decision = N3_NO_DECISION;
            n3_reader_card(&d->readers[k], &d->reader_states[k], b->readers[k].card);
        }
        memcpy(b->cards + (size_t)d->reader_hosts[k].part * N3_CARD_BYTES, b->readers[k].card, N3_CARD_BYTES);
    }
}

static void add_frame(n3_device_t *d, n3_device_report_t *report, uint16_t slot)
{
    d->buffers.frames[report->n_frames] = sent_at(d, d->now, slot);
    d->buffers.frame_len[report->n_frames++] = *sent_len_at(d, d->now, slot);
}

/* This tick's frames in order: the nodes', the readers', then the heartbeat's when one is due. */
static void send_frames(n3_device_t *d, n3_device_report_t *report)
{
    const uint8_t now = d->now;
    const uint16_t beat = (uint16_t)(d->n_nodes + d->n_readers);
    n3_device_buffers_t *b = &d->buffers;
    uint16_t slot;
    for (slot = 0; slot < beat; slot++) {
        if (*sent_len_at(d, now, slot) != 0) {
            (void)n3_rhythm_transmitted(&d->rhythm, slot < d->n_nodes ? d->nodes[slot].sender_id
                                                                      : d->readers[slot - d->n_nodes].sender_id);
            add_frame(d, report, slot);
        }
    }
    for (slot = beat; slot < d->slots; slot++) {
        *sent_len_at(d, now, slot) = 0;
    }
    if (n3_rhythm_end_tick(&d->rhythm) == 1) {
        for (slot = beat; slot < d->slots; slot++) {
            if (n3_rhythm_heartbeat(&d->rhythm, b->cards, (uint8_t)(slot - beat), sent_at(d, now, slot),
                                    N3_RADIO_FRAME_BYTES, sent_len_at(d, now, slot)) == N3_OK) {
                add_frame(d, report, slot);
                report->n_beats++;
            }
        }
    }
    for (slot = 0; slot < d->slots; slot++) {
        b->sent[slot] = *sent_len_at(d, now, slot) != 0 ? sent_at(d, now, slot) : NULL;
    }
}

/* A tick's report starts from nothing. */
static void clear_reports(n3_device_t *d)
{
    n3_device_buffers_t *b = &d->buffers;
    memset(b->nodes, 0, d->n_nodes * sizeof *b->nodes);
    memset(b->readers, 0, d->n_readers * sizeof *b->readers);
    memset(b->readings, 0, d->n_inputs * sizeof *b->readings);
    memset(b->feedback, 0, d->n_feedback);
    memset(b->acting_feedback, 0, d->n_feedback);
    memset(b->acting_outputs, 0, d->n_outputs);
    memset(b->acting, 0, d->n_outputs * sizeof *b->acting);
    memset(&d->last_health, 0, sizeof d->last_health);
    memset(&d->last_window, 0, sizeof d->last_window);
    d->window_closed = 0;
}

static void point_report(const n3_device_t *d, n3_device_report_t *report)
{
    const n3_device_buffers_t *b = &d->buffers;
    report->n_nodes = d->n_nodes;
    report->n_readers = d->n_readers;
    report->n_inputs = d->n_inputs;
    report->n_outputs = d->n_outputs;
    report->n_feedback = d->n_feedback;
    report->feedback = b->feedback;
    report->decisions = b->decisions;
    report->readings = b->readings;
    report->nodes = b->nodes;
    report->readers = b->readers;
    report->node_sender = b->node_sender;
    report->reader_sender = b->reader_sender;
    report->node_status = b->node_status;
    report->reader_status = b->reader_status;
    report->sent = b->sent;
    report->sent_len = sent_len_at(d, d->now, 0);
    report->frames = b->frames;
    report->frame_len = b->frame_len;
}

/* Samples every input: a frame input fills its bytes, a reading input is read. */
static void sample_inputs(n3_device_t *d)
{
    uint8_t k;
    for (k = 0; k < d->n_inputs; k++) {
        const n3_device_input_t *input = &d->inputs[k];
        if (input->kind == INPUT_FRAME) {
            input->fill(input->context, input->frame, input->bytes);
        } else {
            d->buffers.readings[k] = input->read(input->context);
        }
    }
}

/* Each output's decision, acted on when it changes; an output that acts takes its value every tick. */
static void act_on_outputs(n3_device_t *d)
{
    n3_device_buffers_t *b = &d->buffers;
    uint8_t k;
    for (k = 0; k < d->n_outputs; k++) {
        n3_device_output_t *output = &d->outputs[k];
        const uint8_t r = output->reader, decision = b->readers[r].decision, a = d->reader_hosts[r].acting;
        b->decisions[k] = decision;
        if (a != NOT_KEPT) {
            if (b->reader_status[r] == N3_OK) {
                (void)n3_acting_tick(&d->readers[r], &d->reader_states[r], &d->acting[a], &b->acting[k]);
            } else {
                b->acting[k].value = d->acting[a].value;
            }
            if (output->act != NULL) {
                output->act(output->context, b->acting[k].value);
            }
            continue;
        }
        if (decision != N3_NO_DECISION && decision != output->shown) {
            output->shown = decision;
            if (output->act != NULL) {
                output->act(output->context, decision);
            }
        }
    }
}

static int do_tick(n3_device_t *device, n3_device_report_t *report, size_t report_size)
{
    n3_now_t at;
    int status = usable(device);
    uint8_t k;

    if (status != N3_OK || report == NULL || report_size < sizeof *report) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    for (k = 0; k < device->n_inputs; k++) {
        const n3_device_input_t *input = &device->inputs[k];
        if (input->kind == INPUT_FRAME ? input->fill == NULL : input->read == NULL) {
            return N3_ERR_STATE;
        }
    }
    memset(report, 0, report_size);
    clear_reports(device);
    point_report(device, report);
    for (k = 0; k < device->n_outputs; k++) {
        if (device->reader_hosts[device->outputs[k].reader].acting != NOT_KEPT) {
            device->buffers.acting_outputs[k] = N3_OUTPUT_ACTS;
        }
    }
    take_feedback(device);
    (void)n3_rhythm_tick(&device->rhythm, &at);
    if (at.night) {
        run_night(device, report);
    }
    sample_inputs(device);
    step_nodes(device, &at);
    if (device->commissioning > 0) {
        (void)n3_health_observe(&device->health, device->buffers.codes, &at);
        run_window(device);
    }
    step_readers(device, &at);
    send_frames(device, report);
    act_on_outputs(device);
    memset(device->inbox_len, 0, 2u * (size_t)device->n_remote);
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
    return d->reader_hosts[k].acting != NOT_KEPT;
}

static size_t readout_bytes(const n3_device_t *d, uint8_t k)
{
    const size_t f = d->readers[k].receiver.n_features, c = d->readers[k].receiver.n_classes;
    return acting_reader(d, k) ? 4u + 16u * f + 16u : 4u * (f * c + c + 2u * f) + 4u;
}

static size_t statistics_bytes(const n3_device_t *d, uint8_t k)
{
    if (d->reader_hosts[k].kept != NOT_KEPT) {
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
    return N3_DEVICE_DAYS_HEAD + (size_t)health_nodes(d) * N3_DEVICE_DAYS_NODE((size_t)d->commissioning);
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
    const n3_acting_t *a = &d->acting[d->reader_hosts[k].acting];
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
    n3_acting_t *a = &d->acting[d->reader_hosts[k].acting];
    const size_t f = r->receiver.n_features;
    const int32_t value = a->value;
    (void)n3_acting_start(r, a, d->reader_hosts[k].acting_mem, d->reader_hosts[k].acting_bytes, NULL);
    label_inputs(d, &r->receiver, a->group_input); /* the groups' inputs return to their device's, as at the open */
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
    if (d->reader_hosts[k].kept != NOT_KEPT) {
        return n3_natural_put(&d->natural[d->reader_hosts[k].kept], at);
    }
    return acting_reader(d, k) ? n3_rows_put(&d->rows[d->reader_hosts[k].acting], at) : at;
}

static int statistics_valid(const n3_device_t *d, uint8_t k, const uint8_t *at)
{
    if (d->reader_hosts[k].kept != NOT_KEPT) {
        return n3_natural_valid(&d->readers[k], at);
    }
    return acting_reader(d, k) ? n3_rows_valid(&d->readers[k], at) : N3_OK;
}

static const uint8_t *get_statistics(n3_device_t *d, uint8_t k, const uint8_t *at)
{
    if (d->reader_hosts[k].kept != NOT_KEPT) {
        n3_natural_take(&d->readers[k], &d->natural[d->reader_hosts[k].kept], at);
    } else if (acting_reader(d, k)) {
        n3_rows_take(&d->readers[k], &d->rows[d->reader_hosts[k].acting], at);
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
        take_up(d, k);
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
            const n3_acting_t *a = &d->acting[d->reader_hosts[k].acting];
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
            n3_acting_t *a = &d->acting[d->reader_hosts[k].acting];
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

int n3_device_gains(n3_device_t *device, const char *output, const uint16_t *gains, size_t n)
{
    return guarded(device, do_gains(device, output, gains, n));
}

int n3_device_acting_input(const n3_device_t *device, const char *output, int64_t *readout, int16_t *deviation,
                           size_t n)
{
    return guarded(device, do_acting_input(device, output, readout, deviation, n));
}

int n3_device_snapshot(const n3_device_t *device, uint8_t scope, uint8_t *out, size_t len, size_t *written)
{
    return guarded(device, do_snapshot(device, scope, out, len, written));
}

int n3_device_load(n3_device_t *device, const uint8_t *in, size_t len)
{
    return guarded(device, do_load(device, in, len));
}

/* The place of `id` among the senders of other devices that a part here hears, or -1. */
static int remote_index(const n3_device_t *d, uint8_t id)
{
    uint8_t k;
    for (k = 0; k < d->n_remote; k++) {
        if (d->remote_ids[k] == id) {
            return k;
        }
    }
    return -1;
}

/* Where a checked message waits for the tick: a node's codes in its sender's slot, a heartbeat frame in that of the
 * first sender it lists that a part here hears (a sender is listed in one frame). -1: nobody here hears it. */
static int inbox_slot(const n3_device_t *d, const uint8_t *message, uint8_t entries)
{
    uint8_t k;
    if (message[5] == N3_KIND_PORTS) {
        return remote_index(d, message[0]);
    }
    for (k = 0; k < entries; k++) {
        const int at = remote_index(d, message[N3_HEADER_BYTES + 1u + (size_t)k * N3_ENTRY_BYTES]);
        if (at >= 0) {
            return d->n_remote + at;
        }
    }
    return -1;
}

static int do_hear(n3_device_t *device, const uint8_t *message, size_t len)
{
    n3_header_t header;
    uint8_t entries = 0;
    int status = usable(device), slot;
    if (status != N3_OK || message == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    if (len > N3_RADIO_FRAME_BYTES || n3_message_check(message, len, &header) != N3_OK ||
        (header.kind == N3_KIND_HEARTBEAT && n3_heartbeat_check(message, len, NULL, &entries) != N3_OK)) {
        return N3_ERR_MESSAGE;
    }
    slot = inbox_slot(device, message, entries);
    if (slot < 0) {
        return N3_ERR_IGNORED;
    }
    memcpy(device->inbox + (size_t)slot * N3_RADIO_FRAME_BYTES, message, len);
    device->inbox_len[slot] = (uint8_t)len;
    return N3_OK;
}

int n3_device_hear(n3_device_t *device, const uint8_t *message, size_t len)
{
    return guarded(device, do_hear(device, message, len));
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
    acting->feedback = device->buffers.acting_feedback;
    acting->outputs = device->buffers.acting_outputs;
    acting->acting = device->buffers.acting;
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
