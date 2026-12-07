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
#define KEPT_MARK 0x6B337464u /* "dt3k" */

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

/* arithmetic.md, 16i: each natural reader's statistics taken back when the kept bytes are this device's and they can
 * be that reader's, else started empty; so each reader that acts and its rows (16l); then the kept bytes are marked
 * as the device's. */
static void take_kept(n3_device_t *device, n3_device_kept_t *kept)
{
    const int ours = kept->mark == KEPT_MARK && kept->size == (uint32_t)N3_DEVICE_KEPT_BYTES &&
                     memcmp(kept->fingerprint, device->fingerprint, N3_DEVICE_FINGERPRINT) == 0;
    uint8_t k;
    device->resumed = 0;
    for (k = 0; k < device->n_readers; k++) {
        n3_natural_t *natural;
        if (device->reader_kept[k] == NOT_KEPT) {
            continue;
        }
        natural = &kept->natural[device->reader_kept[k]];
        if (ours && n3_natural_check(&device->readers[k], natural) == N3_OK) {
            device->resumed = (uint8_t)(device->resumed | (1u << k));
        } else {
            n3_natural_start(&device->readers[k], natural);
        }
    }
    for (k = 0; k < device->n_readers; k++) {
        n3_rows_t *rows;
        if (device->reader_acting[k] == NOT_KEPT) {
            continue;
        }
        rows = &kept->rows[device->reader_acting[k]];
        if (ours && n3_rows_check(&device->readers[k], rows) == N3_OK) {
            device->resumed = (uint8_t)(device->resumed | (1u << k));
        } else {
            n3_rows_start(&device->readers[k], rows);
        }
    }
    kept->mark = KEPT_MARK;
    kept->size = (uint32_t)N3_DEVICE_KEPT_BYTES;
    memcpy(kept->fingerprint, device->fingerprint, N3_DEVICE_FINGERPRINT);
    memset(kept->reserved, 0, sizeof kept->reserved);
}

int n3_device_open_sized(n3_device_t *device, size_t device_bytes, const uint8_t *bundle, size_t len,
                         const n3_plugins_t *plugins, n3_device_kept_t *kept, size_t kept_bytes)
{
    const uint8_t *rows = NULL;
    uint8_t n_parts = 0, natural = 0, acting = 0, k;
    int status;

    if (device == NULL || bundle == NULL || plugins == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (device_bytes != sizeof *device || kept_bytes != sizeof(n3_device_kept_t)) {
        return N3_ERR_UNSUPPORTED; /* the caller compiled n3.h at other limits (deployment.md, "A device's limits") */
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
    if (status == N3_OK && natural + acting > 0 && kept == NULL) {
        status = N3_ERR_ARGUMENT;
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
    if (kept != NULL) {
        take_kept(device, kept);
    }
    device->kept = kept;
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
        n3_natural_t *natural = &d->kept->natural[d->reader_kept[k]];
        return named == 0 ? n3_natural_wrong(&d->readers[k], &d->reader_states[k], natural, &d->kept->work)
                          : n3_natural_correct(&d->readers[k], &d->reader_states[k], natural, &d->kept->work,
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
        if (n3_acting_target(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->kept->rows[a], value) == 1) {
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
            if (n3_acting_taught(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->kept->rows[a],
                                 &d->kept->work) == N3_OK) {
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
        (void)n3_acting_refit(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->kept->rows[a], &d->kept->work);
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
                n3_natural_start(&d->readers[k], &d->kept->natural[d->reader_kept[k]]);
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
                                      &d->kept->natural[d->reader_kept[k]], &d->kept->work, day);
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
            (void)n3_natural_night(&d->readers[k], &d->reader_states[k], &d->kept->natural[d->reader_kept[k]],
                                  &d->kept->work);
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

/* --- what the readers learnt, kept across restarts (arithmetic.md, 16i) ----------------------------------------- */

#define SAVE_MAGIC 0x736b336eu /* "n3ks" */
#define SAVE_VERSION 1u

#define ACT_W_MAX (1LL << 24) /* 16l's bounds on what a reader that acts saves */
#define ACT_B_MAX (1LL << 40)
#define ACT_F_MAX (511LL * 256)

static size_t reader_save_bytes(const n3_device_t *d, uint8_t k)
{
    const size_t f = d->readers[k].receiver.n_features, c = d->readers[k].receiver.n_classes;
    return d->reader_acting[k] != NOT_KEPT ? 4u + 16u * f + 16u : 4u * (f * c + c + 2u * f) + 4u;
}

static size_t save_bytes(const n3_device_t *d)
{
    size_t total = N3_DEVICE_SAVE_HEAD;
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        total += reader_save_bytes(d, k);
    }
    return total;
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

static int within(int64_t v, int64_t lo, int64_t hi)
{
    return v >= lo && v <= hi;
}

/* An acting reader's saved block holds what 16l can give it: flags of 0 or 1, readouts and a reference within bounds. */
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
        int32_t w, w_fit, m, s;
        memcpy(&w, at + 4u * j, 4u);
        memcpy(&w_fit, at + 4u * (f + j), 4u);
        memcpy(&m, at + 8u * f + 16u + 4u * j, 4u);
        memcpy(&s, at + 12u * f + 16u + 4u * j, 4u);
        if (!within(w, -ACT_W_MAX, ACT_W_MAX) || !within(w_fit, -ACT_W_MAX, ACT_W_MAX) ||
            !within(m, -ACT_F_MAX, ACT_F_MAX) || !within(s, 0, ACT_F_MAX)) {
            return 0;
        }
    }
    return 1;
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

int n3_device_save(const n3_device_t *device, uint8_t *out, size_t len, size_t *written)
{
    const int status = usable(device);
    const uint32_t magic = SAVE_MAGIC;
    uint8_t *at;
    size_t need;
    uint8_t k;

    if (status != N3_OK) {
        return status;
    }
    if (written == NULL) {
        return N3_ERR_ARGUMENT;
    }
    need = save_bytes(device);
    *written = need;
    if (out == NULL) {
        return N3_OK;
    }
    if (len < need) {
        return N3_ERR_ARGUMENT;
    }
    memset(out, 0, need);
    memcpy(out, &magic, 4u);
    out[4] = SAVE_VERSION;
    out[5] = device->n_readers;
    memcpy(out + 8, device->fingerprint, N3_DEVICE_FINGERPRINT);
    at = out + N3_DEVICE_SAVE_HEAD;
    for (k = 0; k < device->n_readers; k++) {
        const n3_reader_state_t *s = &device->reader_states[k];
        const size_t f = device->readers[k].receiver.n_features, c = device->readers[k].receiver.n_classes;
        if (device->reader_acting[k] != NOT_KEPT) {
            at = put_acting(device, k, at);
            continue;
        }
        at = put_words(at, s->weights, f * c);
        at = put_words(at, s->bias, c);
        at = put_words(at, s->mean, f);
        at = put_words(at, s->deviation, f);
        at[0] = s->rebase_started;
        at += 4;
    }
    return N3_OK;
}

/* 16i: saved bytes of this device's bundle, version and length, each acting block within what 16l gives. */
static int saved_valid(const n3_device_t *device, const uint8_t *in, size_t len)
{
    uint32_t magic;
    const uint8_t *at;
    uint8_t k;
    if (len < N3_DEVICE_SAVE_HEAD || len != save_bytes(device)) {
        return N3_ERR_BUNDLE;
    }
    memcpy(&magic, in, 4u);
    if (magic != SAVE_MAGIC || in[4] != SAVE_VERSION || in[5] != device->n_readers || in[6] != 0 || in[7] != 0 ||
        memcmp(in + 8, device->fingerprint, N3_DEVICE_FINGERPRINT) != 0) {
        return N3_ERR_BUNDLE;
    }
    for (at = in + N3_DEVICE_SAVE_HEAD, k = 0; k < device->n_readers; at += reader_save_bytes(device, k), k++) {
        if (device->reader_acting[k] != NOT_KEPT && !acting_valid(device, k, at)) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

static void take_saved(n3_device_t *device, const uint8_t *in)
{
    const uint8_t *at = in + N3_DEVICE_SAVE_HEAD;
    uint8_t k;
    for (k = 0; k < device->n_readers; k++) {
        n3_reader_state_t *s = &device->reader_states[k];
        const size_t f = device->readers[k].receiver.n_features, c = device->readers[k].receiver.n_classes;
        if (device->reader_acting[k] != NOT_KEPT) {
            at = get_acting(device, k, at);
            continue;
        }
        at = get_words(at, s->weights, f * c);
        at = get_words(at, s->bias, c);
        at = get_words(at, s->mean, f);
        at = get_words(at, s->deviation, f);
        s->rebase_started = at[0];
        at += 4;
    }
}

int n3_device_restore(n3_device_t *device, const uint8_t *in, size_t len)
{
    int status = usable(device);
    if (status != N3_OK) {
        return status;
    }
    if (in == NULL) {
        return N3_ERR_ARGUMENT;
    }
    status = saved_valid(device, in, len); /* checked whole before anything is taken */
    if (status == N3_OK) {
        take_saved(device, in);
    }
    return status;
}

/* --- a snapshot (arithmetic.md 16i, decision 67) ------------------------------------------------------------------ */

#define SNAPSHOT_MAGIC 0x6e73336eu /* "n3sn" */
#define SNAPSHOT_VERSION 1u

static size_t statistics_bytes(const n3_device_t *d)
{
    size_t total = 0;
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        if (d->reader_kept[k] != NOT_KEPT) {
            total += n3_natural_bytes(&d->readers[k]);
        } else if (d->reader_acting[k] != NOT_KEPT) {
            total += n3_rows_bytes(&d->readers[k]);
        }
    }
    return total;
}

int n3_device_snapshot(const n3_device_t *device, uint8_t *out, size_t len, size_t *written)
{
    const int status = usable(device);
    const uint32_t magic = SNAPSHOT_MAGIC;
    uint32_t saved, statistics;
    size_t need, ignored;
    uint8_t *at;
    uint8_t k;

    if (status != N3_OK) {
        return status;
    }
    if (written == NULL) {
        return N3_ERR_ARGUMENT;
    }
    saved = (uint32_t)save_bytes(device);
    statistics = (uint32_t)statistics_bytes(device);
    need = N3_DEVICE_SNAPSHOT_HEAD + (size_t)saved + statistics + N3_DIGEST_BYTES;
    *written = need;
    if (out == NULL) {
        return N3_OK;
    }
    if (len < need) {
        return N3_ERR_ARGUMENT;
    }
    memset(out, 0, N3_DEVICE_SNAPSHOT_HEAD);
    memcpy(out, &magic, 4u);
    out[4] = SNAPSHOT_VERSION;
    memcpy(out + 8, device->fingerprint, N3_DEVICE_FINGERPRINT);
    memcpy(out + 16, &saved, 4u);
    memcpy(out + 20, &statistics, 4u);
    (void)n3_device_save(device, out + N3_DEVICE_SNAPSHOT_HEAD, saved, &ignored);
    at = out + N3_DEVICE_SNAPSHOT_HEAD + saved;
    for (k = 0; k < device->n_readers; k++) {
        if (device->reader_kept[k] != NOT_KEPT) {
            at = n3_natural_put(&device->kept->natural[device->reader_kept[k]], at);
        } else if (device->reader_acting[k] != NOT_KEPT) {
            at = n3_rows_put(&device->kept->rows[device->reader_acting[k]], at);
        }
    }
    n3_sha256(out, (size_t)(at - out), at);
    return N3_OK;
}

/* Every check of 16i before anything is taken: the length, the digest, the head, the saved bytes, the statistics. */
static int snapshot_valid(const n3_device_t *device, const uint8_t *in, size_t len)
{
    uint8_t digest[N3_DIGEST_BYTES];
    uint32_t magic, saved, statistics;
    const uint8_t *at;
    uint8_t k;
    if (len < N3_DEVICE_SNAPSHOT_HEAD + N3_DIGEST_BYTES) {
        return N3_ERR_BUNDLE;
    }
    memcpy(&magic, in, 4u);
    memcpy(&saved, in + 16, 4u);
    memcpy(&statistics, in + 20, 4u);
    if (saved != save_bytes(device) || statistics != statistics_bytes(device) ||
        len != N3_DEVICE_SNAPSHOT_HEAD + (size_t)saved + statistics + N3_DIGEST_BYTES) {
        return N3_ERR_BUNDLE;
    }
    n3_sha256(in, len - N3_DIGEST_BYTES, digest);
    if (memcmp(digest, in + len - N3_DIGEST_BYTES, N3_DIGEST_BYTES) != 0 || magic != SNAPSHOT_MAGIC ||
        in[4] != SNAPSHOT_VERSION || in[5] != 0 || in[6] != 0 || in[7] != 0 ||
        memcmp(in + 8, device->fingerprint, N3_DEVICE_FINGERPRINT) != 0 ||
        memcmp(in + 12, "\0\0\0\0", 4u) != 0 ||
        saved_valid(device, in + N3_DEVICE_SNAPSHOT_HEAD, saved) != N3_OK) {
        return N3_ERR_BUNDLE;
    }
    for (at = in + N3_DEVICE_SNAPSHOT_HEAD + saved, k = 0; k < device->n_readers; k++) {
        if (device->reader_kept[k] != NOT_KEPT) {
            if (n3_natural_valid(&device->readers[k], at) != N3_OK) {
                return N3_ERR_BUNDLE;
            }
            at += n3_natural_bytes(&device->readers[k]);
        } else if (device->reader_acting[k] != NOT_KEPT) {
            if (n3_rows_valid(&device->readers[k], at) != N3_OK) {
                return N3_ERR_BUNDLE;
            }
            at += n3_rows_bytes(&device->readers[k]);
        }
    }
    return N3_OK;
}

int n3_device_load(n3_device_t *device, const uint8_t *in, size_t len)
{
    int status = usable(device);
    const uint8_t *at;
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
    at = in + N3_DEVICE_SNAPSHOT_HEAD + save_bytes(device);
    for (k = 0; k < device->n_readers; k++) {
        if (device->reader_kept[k] != NOT_KEPT) {
            n3_natural_take(&device->readers[k], &device->kept->natural[device->reader_kept[k]], at);
            at += n3_natural_bytes(&device->readers[k]);
        } else if (device->reader_acting[k] != NOT_KEPT) {
            n3_rows_take(&device->readers[k], &device->kept->rows[device->reader_acting[k]], at);
            at += n3_rows_bytes(&device->readers[k]);
        }
    }
    take_saved(device, in + N3_DEVICE_SNAPSHOT_HEAD);
    return N3_OK;
}

/* --- the device's days, kept across restarts (arithmetic.md, 16k) --------------------------------------------- */

#define DAYS_MAGIC 0x646b336eu /* "n3kd" */
#define DAYS_VERSION 1u

static uint8_t health_nodes(const n3_device_t *d)
{
    return d->commissioning > 0 ? d->health.n_nodes : 0;
}

static size_t days_bytes(const n3_device_t *d)
{
    return N3_DEVICE_DAYS_HEAD + (size_t)health_nodes(d) * N3_DEVICE_DAYS_NODE(d->commissioning);
}

int n3_device_save_days(const n3_device_t *device, uint8_t *out, size_t len, size_t *written)
{
    const int status = usable(device);
    const uint32_t magic = DAYS_MAGIC;
    size_t need;

    if (status != N3_OK) {
        return status;
    }
    if (written == NULL) {
        return N3_ERR_ARGUMENT;
    }
    need = days_bytes(device);
    *written = need;
    if (out == NULL) {
        return N3_OK;
    }
    if (len < need) {
        return N3_ERR_ARGUMENT;
    }
    memset(out, 0, N3_DEVICE_DAYS_HEAD);
    memcpy(out, &magic, 4u);
    out[4] = DAYS_VERSION;
    out[5] = health_nodes(device);
    out[6] = device->commissioning;
    memcpy(out + 8, device->fingerprint, N3_DEVICE_FINGERPRINT);
    memcpy(out + 12, &device->rhythm.day, 4u);
    memcpy(out + 16, &device->rhythm.nights, 4u);
    if (health_nodes(device) > 0) {
        n3_health_record(&device->health, out + N3_DEVICE_DAYS_HEAD);
    }
    return N3_OK;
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

int n3_device_restore_days(n3_device_t *device, const uint8_t *in, size_t len)
{
    const int status = usable(device);
    uint32_t day, nights;

    if (status != N3_OK) {
        return status;
    }
    if (in == NULL) {
        return N3_ERR_ARGUMENT;
    }
    if (len != days_bytes(device) || n3_rd32(in) != DAYS_MAGIC || in[4] != DAYS_VERSION ||
        in[5] != health_nodes(device) || in[6] != device->commissioning || in[7] != 0 ||
        memcmp(in + 8, device->fingerprint, N3_DEVICE_FINGERPRINT) != 0) {
        return N3_ERR_BUNDLE;
    }
    day = n3_rd32(in + 12);
    nights = n3_rd32(in + 16);
    if (health_nodes(device) > 0 && !n3_health_record_valid(&device->health, in + N3_DEVICE_DAYS_HEAD, nights)) {
        return N3_ERR_BUNDLE;
    }
    n3_rhythm_resume(&device->rhythm, day, nights);
    if (health_nodes(device) > 0) {
        n3_health_take_record(&device->health, in + N3_DEVICE_DAYS_HEAD, nights);
        take_up_mutes(device);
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
