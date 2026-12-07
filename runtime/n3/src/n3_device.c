/* The device loop (arithmetic.md, 16h) on a device bundle (bundle.md, 17): the parts opened in place, the wiring by
 * name, and a tick that takes the presses, runs the night when due, samples the readings, runs the parts as 16c says
 * and acts on the outputs that changed. */
#include <string.h>

#include "n3_internal.h"

#define DEVICE_MARK 0x76643364u /* "d3dv" */
#define HEAD_BYTES 16u
#define ROW_BYTES 4u
#define FEEDBACK_BYTES (N3_DEVICE_NAME_BYTES + 4u)
#define KIND_NODE 1
#define KIND_READER 2
#define NOT_KEPT 255
#define SLOT_NONE 255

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

static const uint8_t *output_names(const n3_device_t *d)
{
    return d->names + (size_t)d->n_inputs * N3_DEVICE_NAME_BYTES;
}

static const uint8_t *feedback_entries(const n3_device_t *d)
{
    return d->names + ((size_t)d->n_inputs + d->n_outputs) * N3_DEVICE_NAME_BYTES;
}

static int open_node(n3_device_t *d, const uint8_t *row, const uint8_t *part, size_t part_len,
                     const n3_plugins_t *plugins)
{
    const uint8_t k = d->n_nodes;
    int status;
    if (k == N3_DEVICE_MAX_NODES) {
        return N3_ERR_UNSUPPORTED;
    }
    if (row[2] >= d->n_inputs) {
        return N3_ERR_BUNDLE;
    }
    status = n3_node_open(&d->nodes[k], part, part_len, plugins);
    if (status != N3_OK) {
        return status;
    }
    if (d->nodes[k].sender_id != row[1]) {
        return N3_ERR_BUNDLE;
    }
    status = n3_sampler_open(&d->samplers[k], part, part_len);
    if (status != N3_OK) {
        return status == N3_ERR_MISSING ? N3_ERR_BUNDLE : status;
    }
    if (d->nodes[k].scratch_bytes > N3_DEVICE_SCRATCH) {
        return N3_ERR_UNSUPPORTED;
    }
    n3_node_start(&d->nodes[k], &d->node_states[k]);
    d->node_input[k] = row[2];
    d->n_nodes++;
    return N3_OK;
}

static int open_reader(n3_device_t *d, const uint8_t *row, const uint8_t *part, size_t part_len, uint8_t *natural,
                       uint8_t *acting)
{
    const uint8_t k = d->n_readers;
    int status;
    if (k == N3_DEVICE_MAX_READERS) {
        return N3_ERR_UNSUPPORTED;
    }
    if (row[2] >= d->n_outputs || d->output_reader[row[2]] != SLOT_NONE) {
        return N3_ERR_BUNDLE;
    }
    status = n3_reader_open(&d->readers[k], part, part_len);
    if (status != N3_OK) {
        return status;
    }
    if (d->readers[k].sender_id != row[1]) {
        return N3_ERR_BUNDLE;
    }
    n3_reader_start(&d->readers[k], &d->reader_states[k]);
    d->reader_kept[k] = NOT_KEPT;
    if (d->readers[k].learns && d->readers[k].kind == N3_LEARN_NATURAL) {
        if (*natural == N3_DEVICE_MAX_NATURAL) {
            return N3_ERR_UNSUPPORTED;
        }
        d->reader_kept[k] = (*natural)++;
    }
    d->reader_acting[k] = NOT_KEPT;
    if (d->readers[k].learns && d->readers[k].kind == N3_LEARN_ACTS) {
        if (*acting == N3_DEVICE_MAX_ACTING) {
            return N3_ERR_UNSUPPORTED;
        }
        d->reader_acting[k] = (*acting)++;
    }
    d->output_reader[row[2]] = k;
    d->n_readers++;
    return N3_OK;
}

/* The parts in the order of their rows, each from its PART section. */
static int open_parts(n3_device_t *d, const uint8_t *bundle, size_t len, const uint8_t *rows, uint8_t n_parts,
                      const n3_plugins_t *plugins, uint8_t *natural, uint8_t *acting)
{
    uint8_t k;
    for (k = 0; k < n_parts; k++) {
        const uint8_t *row = rows + (size_t)k * ROW_BYTES, *part;
        size_t part_len;
        int status;
        if (row[3] != 0 || row[1] == d->device_id || (k > 0 && row[1] <= rows[(size_t)(k - 1) * ROW_BYTES + 1])) {
            return N3_ERR_BUNDLE;
        }
        status = n3_bundle_section(bundle, len, (uint16_t)(N3_TAG_PART + k), &part, &part_len);
        if (status != N3_OK) {
            return status == N3_ERR_MISSING ? N3_ERR_BUNDLE : status;
        }
        if (row[0] == KIND_NODE) {
            d->node_part[d->n_nodes] = k;
            status = open_node(d, row, part, part_len, plugins);
        } else if (row[0] == KIND_READER) {
            d->reader_part[d->n_readers] = k;
            status = open_reader(d, row, part, part_len, natural, acting);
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
static int start_rhythm(n3_device_t *d, const uint8_t *rows, uint8_t n_parts)
{
    uint8_t ids[N3_MAX_HOSTED], types[N3_MAX_HOSTED], ticks[N3_MAX_HOSTED], tenths[N3_MAX_HOSTED], quickest = 0, k;
    for (k = 0; k < d->n_nodes; k++) {
        const uint8_t p = d->node_part[k];
        types[p] = d->nodes[k].node_type;
        ticks[p] = d->nodes[k].heartbeat_ticks;
        tenths[p] = d->nodes[k].period_tenths;
    }
    for (k = 0; k < d->n_readers; k++) {
        const uint8_t p = d->reader_part[k];
        types[p] = N3_SENDER_READER;
        ticks[p] = d->readers[k].heartbeat_ticks;
        tenths[p] = d->readers[k].period_tenths;
    }
    for (k = 0; k < n_parts; k++) {
        ids[k] = rows[(size_t)k * ROW_BYTES + 1];
        if (ticks[k] < ticks[quickest]) {
            quickest = k;
        }
    }
    return n3_rhythm_start(&d->rhythm, d->device_id, ticks[quickest], tenths[quickest], ids, types, n_parts,
                           d->day_ticks);
}

static int start_health(n3_device_t *d)
{
    uint8_t senders[N3_DEVICE_MAX_NODES], inputs[N3_DEVICE_MAX_NODES], units[N3_DEVICE_MAX_NODES], k;
    for (k = 0; k < d->n_nodes; k++) {
        if (d->nodes[k].units > UINT8_MAX) {
            return N3_ERR_UNSUPPORTED;
        }
        senders[k] = d->nodes[k].sender_id;
        inputs[k] = d->node_input[k];
        units[k] = (uint8_t)d->nodes[k].units;
    }
    return n3_health_start(&d->health, d->n_nodes, senders, inputs, units, d->day_ticks, d->commissioning);
}

/* The DEVICE section's counts, rows and names, checked as bundle.md, 17 says. */
static int read_device_section(n3_device_t *d, const uint8_t *bundle, size_t len, const uint8_t **rows,
                               uint8_t *n_parts)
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
    d->device_id = head[0];
    *n_parts = head[1];
    d->n_inputs = head[2];
    d->n_outputs = head[3];
    d->n_feedback = head[4];
    d->commissioning = head[5];
    d->tick_us = n3_rd32(head + 8);
    d->day_ticks = n3_rd32(head + 12);
    if (*n_parts < 1 || *n_parts > N3_MAX_HOSTED || d->n_inputs < 1 || d->n_inputs > N3_DEVICE_MAX_NAMES ||
        d->n_outputs > N3_DEVICE_MAX_NAMES || d->n_feedback > N3_DEVICE_MAX_NAMES || head[6] != 0 || head[7] != 0 ||
        d->tick_us < 1 || d->day_ticks < 2) {
        return N3_ERR_BUNDLE;
    }
    *rows = n3_take(&c, (size_t)*n_parts * ROW_BYTES, 4);
    d->names = n3_take(&c, ((size_t)d->n_inputs + d->n_outputs) * N3_DEVICE_NAME_BYTES +
                               (size_t)d->n_feedback * FEEDBACK_BYTES, 4);
    if (*rows == NULL || d->names == NULL || c.at != c.len ||
        !names_distinct(d->names, d->n_inputs, N3_DEVICE_NAME_BYTES) ||
        !names_distinct(output_names(d), d->n_outputs, N3_DEVICE_NAME_BYTES) ||
        !names_distinct(feedback_entries(d), d->n_feedback, FEEDBACK_BYTES)) {
        return N3_ERR_BUNDLE;
    }
    for (k = 0; k < d->n_feedback; k++) {
        const uint8_t *entry = feedback_entries(d) + (size_t)k * FEEDBACK_BYTES + N3_DEVICE_NAME_BYTES;
        if (entry[0] >= d->n_outputs || entry[2] > N3_FEEDBACK_SIDE || entry[3] != 0) {
            return N3_ERR_BUNDLE;
        }
        d->feedback_output[k] = entry[0];
        d->feedback_class[k] = entry[1];
        d->feedback_kind[k] = entry[2];
    }
    return N3_OK;
}

/* bundle.md, 17: a press for an output that decides ("wrong" among two classes, or a class its reader has); a target
 * or a side for one that acts, naming no class; a side only with a side step, and one side source an output. */
static int feedback_fits(const n3_device_t *d, uint8_t f)
{
    const n3_reader_t *r = &d->readers[d->output_reader[d->feedback_output[f]]];
    const uint8_t named = d->feedback_class[f], kind = d->feedback_kind[f];
    uint8_t g;
    if (r->learns && r->kind == N3_LEARN_ACTS) {
        if (kind == N3_FEEDBACK_PRESS || named != 0 || (kind == N3_FEEDBACK_SIDE && r->act.side_step == 0)) {
            return 0;
        }
        for (g = 0; g < f; g++) {
            if (kind == N3_FEEDBACK_SIDE && d->feedback_kind[g] == N3_FEEDBACK_SIDE &&
                d->feedback_output[g] == d->feedback_output[f]) {
                return 0;
            }
        }
        return 1;
    }
    return kind == N3_FEEDBACK_PRESS && (named == 0 ? r->receiver.n_classes == 2 : named <= r->receiver.n_classes);
}

/* Each acting reader's groups and the input each hears (16l, the gate): a node's input on the device, an input of
 * its own for a sender that is not. */
static void start_acting(n3_device_t *d)
{
    uint8_t k, g, j, group_input[N3_MAX_GROUPS];
    for (k = 0; k < d->n_readers; k++) {
        const n3_receiver_t *r = &d->readers[k].receiver;
        if (d->reader_acting[k] == NOT_KEPT) {
            continue;
        }
        for (g = 0; g < N3_MAX_GROUPS; g++) {
            group_input[g] = (uint8_t)(N3_DEVICE_MAX_NAMES + g);
        }
        for (g = 0; g < r->n_groups && g < N3_MAX_GROUPS; g++) {
            uint8_t s;
            for (s = 0; s < r->n_senders && r->senders[s].group != g; s++) {
            }
            for (j = 0; s < r->n_senders && j < d->n_nodes; j++) {
                if (d->nodes[j].sender_id == r->senders[s].id) {
                    group_input[g] = d->node_input[j];
                }
            }
        }
        n3_acting_start(&d->readers[k], &d->acting[d->reader_acting[k]], group_input);
    }
}

/* Each natural reader's statistics, and each reader that acts's rows, empty (16f, 16l). */
static void start_statistics(n3_device_t *d)
{
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        if (d->reader_kept[k] != NOT_KEPT) {
            n3_natural_start(&d->readers[k], &d->natural[d->reader_kept[k]]);
        }
        if (d->reader_acting[k] != NOT_KEPT) {
            n3_rows_start(&d->readers[k], &d->rows[d->reader_acting[k]]);
        }
    }
}

int n3_device_open_sized(n3_device_t *device, size_t device_bytes, const uint8_t *bundle, size_t len,
                         const n3_plugins_t *plugins)
{
    const uint8_t *rows = NULL;
    uint8_t n_parts = 0, natural = 0, acting = 0, k;
    int status;

    if (device == NULL || bundle == NULL || plugins == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (device_bytes != sizeof *device) {
        return N3_ERR_UNSUPPORTED; /* the caller compiled n3.h at other limits (deployment.md, "A device's block") */
    }
    memset(device, 0, sizeof *device);
    memset(device->output_reader, SLOT_NONE, sizeof device->output_reader);
    status = read_device_section(device, bundle, len, &rows, &n_parts);
    if (status == N3_OK) {
        status = open_parts(device, bundle, len, rows, n_parts, plugins, &natural, &acting);
    }
    for (k = 0; status == N3_OK && k < device->n_outputs; k++) {
        if (device->output_reader[k] == SLOT_NONE) {
            status = N3_ERR_BUNDLE; /* an output decided by no reader */
        }
    }
    for (k = 0; status == N3_OK && k < device->n_feedback; k++) {
        if (!feedback_fits(device, k)) {
            status = N3_ERR_BUNDLE;
        }
    }
    if (status == N3_OK) {
        status = start_rhythm(device, rows, n_parts);
    }
    if (status == N3_OK && device->commissioning > 0) {
        status = start_health(device);
    }
    if (status != N3_OK) {
        device->mark = 0;
        return status;
    }
    {
        uint8_t digest[N3_DIGEST_BYTES];
        n3_sha256(bundle, len, digest);
        memcpy(device->fingerprint, digest, N3_DEVICE_FINGERPRINT);
    }
    start_acting(device);
    start_statistics(device);
    memset(device->shown, N3_NO_DECISION, sizeof device->shown);
    device->mark = DEVICE_MARK;
    return N3_OK;
}

static int usable(const n3_device_t *device)
{
    if (device == NULL) {
        return N3_ERR_ARGUMENT;
    }
    return device->mark == DEVICE_MARK ? N3_OK : N3_ERR_STATE;
}

int n3_device_input(n3_device_t *device, const char *name, n3_read_t read, void *context)
{
    int status = usable(device), k;
    if (status != N3_OK || read == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = find_name(device->names, device->n_inputs, N3_DEVICE_NAME_BYTES, name);
    if (k < 0) {
        return N3_ERR_MISSING;
    }
    device->read[k] = read;
    device->read_context[k] = context;
    return N3_OK;
}

int n3_device_output(n3_device_t *device, const char *name, n3_act_t act, void *context)
{
    int status = usable(device), k;
    if (status != N3_OK || act == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = find_name(output_names(device), device->n_outputs, N3_DEVICE_NAME_BYTES, name);
    if (k < 0) {
        return N3_ERR_MISSING;
    }
    device->act[k] = act;
    device->act_context[k] = context;
    return N3_OK;
}

int n3_device_feedback(n3_device_t *device, const char *name)
{
    int status = usable(device), k;
    if (status != N3_OK) {
        return status;
    }
    k = find_name(feedback_entries(device), device->n_feedback, FEEDBACK_BYTES, name);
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

int n3_device_press(n3_device_t *device, int feedback)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK) {
        return status;
    }
    device->pressed[feedback] = 1;
    return N3_OK;
}

int n3_device_reset(n3_device_t *device, int feedback, uint32_t day)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK || day == 0) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    device->reset_day[feedback] = day;
    return N3_OK;
}

int n3_device_forget(n3_device_t *device, int feedback)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK) {
        return status;
    }
    device->forget[feedback] = 1;
    return N3_OK;
}

int n3_device_target(n3_device_t *device, int feedback, int32_t value)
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

int n3_device_side(n3_device_t *device, int feedback, int side)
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
    k = find_name(output_names(device), device->n_outputs, N3_DEVICE_NAME_BYTES, name);
    if (k < 0) {
        return N3_ERR_MISSING;
    }
    return device->reader_acting[device->output_reader[k]] == NOT_KEPT ? N3_ERR_ARGUMENT : k;
}

int n3_device_taught(n3_device_t *device, const char *output)
{
    const int k = acting_output(device, output);
    if (k < 0) {
        return k;
    }
    device->taught[k] = 1;
    return N3_OK;
}

int n3_device_reference(n3_device_t *device, const char *output)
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
static void take_acting_feedback(n3_device_t *d, uint8_t f, n3_device_report_t *report)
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

/* 16h step 1, then: per output that acts, a pending taught, then a pending reference day. */
static void take_acting_calls(n3_device_t *d, n3_device_report_t *report)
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
            if (n3_acting_reference(&d->readers[k], &d->acting[a], d->day_ticks) == N3_OK) {
                report->referenced = (uint16_t)(report->referenced | (1u << o));
            }
        }
    }
}

/* A reader that acts takes a change of its muted set up at once (16l), from what it heard `before` the change. */
static void take_up(n3_device_t *d, uint8_t k, uint32_t before)
{
    const uint8_t a = d->reader_acting[k];
    if (a != NOT_KEPT && d->reader_states[k].muted != before) {
        (void)n3_acting_refit(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->rows[a], &d->work);
    }
}

static void take_presses(n3_device_t *d, n3_device_report_t *report)
{
    uint8_t f;
    for (f = 0; f < d->n_feedback; f++) {
        if (d->forget[f] != 0) {
            const uint8_t k = d->output_reader[d->feedback_output[f]];
            d->forget[f] = 0;
            if (d->reader_kept[k] != NOT_KEPT) {
                n3_natural_start(&d->readers[k], &d->natural[d->reader_kept[k]]);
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
        take_acting_feedback(d, f, report);
    }
    take_acting_calls(d, report);
}

/* Health's night, its mutes and unmutes in every reader that hears those senders, then the natural refits (16g). */
static void run_night(n3_device_t *d, n3_device_report_t *report)
{
    uint8_t k, line;
    const int has_health = d->commissioning > 0 && n3_health_night(&d->health, &d->health_work, &report->health) == N3_OK;
    for (k = 0; k < d->n_readers; k++) {
        const uint32_t before = d->reader_states[k].muted;
        for (line = 0; has_health && line < report->health.n_nodes; line++) {
            if (report->health.nodes[line].flags & N3_HEALTH_MUTED_TONIGHT) {
                (void)n3_reader_mute(&d->readers[k], &d->reader_states[k], report->health.nodes[line].sender);
            }
        }
        for (line = 0; has_health && line < report->health.n_nodes; line++) {
            if (report->health.nodes[line].flags & N3_HEALTH_UNMUTED_TONIGHT) {
                (void)n3_reader_unmute(&d->readers[k], &d->reader_states[k], report->health.nodes[line].sender);
            }
        }
        take_up(d, k, before);
        if (d->reader_kept[k] != NOT_KEPT) {
            (void)n3_natural_night(&d->readers[k], &d->reader_states[k], &d->natural[d->reader_kept[k]],
                                  &d->work);
        }
    }
    report->night = 1;
}

/* The messages of `from` slots first to last (in the buffer `side`) other than `self`, appended to heard. */
static size_t gather(const n3_device_t *d, uint8_t side, uint8_t first, uint8_t last, uint8_t self,
                     const uint8_t **heard, size_t *lengths, size_t n)
{
    uint8_t k;
    for (k = first; k <= last; k++) {
        if (k != self && d->sent_len[side][k] != 0) {
            heard[n] = d->sent[side][k];
            lengths[n++] = d->sent_len[side][k];
        }
    }
    return n;
}

static void step_parts(n3_device_t *d, n3_device_report_t *report, const int32_t *readings, const n3_now_t *at)
{
    const uint8_t now = d->now, before = (uint8_t)(now ^ 1u), beat = (uint8_t)(d->n_nodes + d->n_readers);
    const uint8_t *heard[N3_DEVICE_SLOTS];
    const int16_t *codes[N3_DEVICE_MAX_NODES];
    size_t lengths[N3_DEVICE_SLOTS], n;
    uint8_t cards[N3_MAX_HOSTED * N3_CARD_BYTES], k;

    for (k = 0; k < d->n_nodes; k++) {
        const uint8_t input = n3_sample(&d->samplers[k], readings[d->node_input[k]]);
        n = gather(d, before, 0, beat, k, heard, lengths, 0);
        report->node_status[k] = n3_node_step(&d->nodes[k], &d->node_states[k], at, &input, heard, lengths, n, d->scratch,
                                              sizeof d->scratch, d->sent[now][k], N3_RADIO_FRAME_BYTES,
                                              &d->sent_len[now][k], &report->nodes[k]);
        if (report->node_status[k] != N3_OK) {
            d->sent_len[now][k] = 0;
            n3_node_card(&d->nodes[k], &d->node_states[k], report->nodes[k].card);
        }
        memcpy(cards + (size_t)d->node_part[k] * N3_CARD_BYTES, report->nodes[k].card, N3_CARD_BYTES);
        codes[k] = d->node_states[k].z;
    }
    if (d->commissioning > 0) {
        (void)n3_health_observe(&d->health, codes, at);
    }
    for (k = 0; k < d->n_readers; k++) {
        const uint8_t slot = (uint8_t)(d->n_nodes + k);
        n = d->n_nodes == 0 ? 0 : gather(d, now, 0, (uint8_t)(d->n_nodes - 1), SLOT_NONE, heard, lengths, 0);
        n = gather(d, before, d->n_nodes, beat, slot, heard, lengths, n);
        report->reader_status[k] = n3_reader_step(&d->readers[k], &d->reader_states[k], at, heard, lengths, n,
                                                    d->sent[now][slot], N3_RADIO_FRAME_BYTES, &d->sent_len[now][slot],
                                                    &report->readers[k]);
        if (report->reader_status[k] != N3_OK) {
            d->sent_len[now][slot] = 0;
            report->readers[k].decision = N3_NO_DECISION;
            n3_reader_card(&d->readers[k], &d->reader_states[k], report->readers[k].card);
        }
        memcpy(cards + (size_t)d->reader_part[k] * N3_CARD_BYTES, report->readers[k].card, N3_CARD_BYTES);
    }
    for (k = 0; k < beat; k++) {
        if (d->sent_len[now][k] != 0) {
            (void)n3_rhythm_transmitted(&d->rhythm, k < d->n_nodes ? d->nodes[k].sender_id
                                                                   : d->readers[k - d->n_nodes].sender_id);
            report->frames[report->n_frames] = d->sent[now][k];
            report->frame_len[report->n_frames++] = d->sent_len[now][k];
        }
    }
    d->sent_len[now][beat] = 0;
    if (n3_rhythm_end_tick(&d->rhythm) == 1 &&
        n3_rhythm_heartbeat(&d->rhythm, cards, d->sent[now][beat], N3_RADIO_FRAME_BYTES, &d->sent_len[now][beat]) ==
            N3_OK) {
        report->heartbeat = d->sent[now][beat];
        report->heartbeat_len = d->sent_len[now][beat];
        report->frames[report->n_frames] = report->heartbeat;
        report->frame_len[report->n_frames++] = report->heartbeat_len;
    }
}

int n3_device_tick(n3_device_t *device, n3_device_report_t *report)
{
    int32_t readings[N3_DEVICE_MAX_NAMES];
    n3_now_t at;
    int status = usable(device);
    uint8_t k;

    if (status != N3_OK || report == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    for (k = 0; k < device->n_inputs; k++) {
        if (device->read[k] == NULL) {
            return N3_ERR_STATE;
        }
    }
    memset(report, 0, sizeof *report);
    report->n_nodes = device->n_nodes;
    report->n_readers = device->n_readers;
    take_presses(device, report);
    (void)n3_rhythm_tick(&device->rhythm, &at);
    if (at.night) {
        run_night(device, report);
    }
    for (k = 0; k < device->n_inputs; k++) {
        readings[k] = device->read[k](device->read_context[k]);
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
                                     &device->acting[device->reader_acting[r]], &report->acting[k]);
            } else {
                report->acting[k].value = device->acting[device->reader_acting[r]].value;
            }
            if (device->act[k] != NULL) {
                device->act[k](device->act_context[k], report->acting[k].value);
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
        return n3_natural_bytes(&d->readers[k]);
    }
    return acting_reader(d, k) ? n3_rows_bytes(&d->readers[k]) : 0u;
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

static size_t snapshot_bytes(const n3_device_t *d, uint8_t scope)
{
    return HEAD + readers_bytes(d) + (scope == N3_SNAPSHOT_LOCAL ? days_bytes(d) : 0u) + N3_DIGEST_BYTES;
}

static uint8_t *put_acting(const n3_device_t *d, uint8_t k, uint8_t *at)
{
    const n3_acting_t *a = &d->acting[d->reader_acting[k]];
    const size_t f = d->readers[k].receiver.n_features;
    at[0] = a->phase;
    at[1] = a->reference_set;
    at[2] = a->reference_day;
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
 * last tick and a teaching's or a reference day's sums start again (a reference day that ran starts again). */
static const uint8_t *get_acting(n3_device_t *d, uint8_t k, const uint8_t *at)
{
    const n3_reader_t *r = &d->readers[k];
    n3_acting_t *a = &d->acting[d->reader_acting[k]];
    const size_t f = r->receiver.n_features;
    const int32_t value = a->value;
    uint8_t group_input[N3_MAX_GROUPS];
    memcpy(group_input, a->group_input, sizeof group_input);
    n3_acting_start(r, a, group_input);
    a->value = value;
    a->phase = at[0];
    a->reference_set = at[1];
    a->reference_day = at[2];
    a->reference_left = at[2] ? d->day_ticks : 0;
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
        const uint32_t before = d->reader_states[k].muted;
        for (j = 0; j < health_nodes(d); j++) {
            const uint8_t sender = d->health.nodes[j].sender;
            (void)(d->health.nodes[j].muted ? n3_reader_mute(&d->readers[k], &d->reader_states[k], sender)
                                            : n3_reader_unmute(&d->readers[k], &d->reader_states[k], sender));
        }
        take_up(d, k, before);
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

int n3_device_snapshot(const n3_device_t *device, uint8_t scope, uint8_t *out, size_t len, size_t *written)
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
    return in[5] == N3_SNAPSHOT_LOCAL && !days_valid(d, at) ? N3_ERR_BUNDLE : N3_OK;
}

int n3_device_load(n3_device_t *device, const uint8_t *in, size_t len)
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
    }
    return N3_OK;
}

int n3_device_missed(n3_device_t *device, uint32_t n)
{
    int status = usable(device);
    if (status != N3_OK) {
        return status;
    }
    return n3_rhythm_missed(&device->rhythm, n);
}
