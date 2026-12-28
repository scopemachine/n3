/* What a device lets a watcher see of its last tick (arithmetic.md, 16m). Nothing here changes what the device does. */
#include <string.h>

#include "n3_device.h"
#include "n3_internal.h"

static int do_seen_node(const n3_device_t *device, uint8_t node, n3_seen_node_t *seen)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || seen == NULL || node >= device->n_nodes) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    seen->units = device->node_states[node].units;
    seen->n_units = device->nodes[node].units;
    seen->keeps = device->node_states[node].front_state;
    seen->keeps_bytes = device->nodes[node].front.declared.state_bytes;
    seen->looked = device->inputs[device->node_hosts[node].input].looked;
    return N3_OK;
}

/* What a feature weighs, its input times its weight: of a readout the device keeps, at `input`, or of its bundle's. */
static int64_t weighs(const n3_reader_t *reader, const n3_reader_state_t *state, const int16_t *input, uint16_t j, uint8_t c)
{
    const size_t at = (size_t)j * reader->receiver.n_classes + c;
    return reader->learns ? (int64_t)state->weights[at] * input[j]
                          : (int64_t)reader->receiver.weights[at] * state->features[j];
}

static int64_t always(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_acting_t *acting, uint8_t c)
{
    if (acting != NULL) {
        return acting->bias;
    }
    return reader->learns ? state->bias[c] : reader->receiver.bias[c];
}

static size_t weighings(const n3_reader_t *reader)
{
    return ((size_t)reader->receiver.n_features + 1u) * reader->receiver.n_classes;
}

int64_t *n3_dev_weigh(const n3_device_t *device, uint8_t k, const n3_moment_t *moment, int64_t *weighed)
{
    const n3_reader_t *reader = &device->readers[k];
    const n3_reader_state_t *state = &device->reader_states[k];
    const uint8_t a = device->reader_hosts[k].acting, classes = reader->receiver.n_classes;
    const n3_acting_t *acting = a == N3_DEVICE_NO_SLOT ? NULL : &device->acting[a];
    uint16_t j;
    uint8_t c;
    if (moment->decision == N3_NO_DECISION) {
        memset(weighed, 0, weighings(reader) * sizeof *weighed);
        return weighed + weighings(reader);
    }
    for (j = 0; j < reader->receiver.n_features; j++) {
        for (c = 0; c < classes; c++) {
            *weighed++ = weighs(reader, state, moment->input, j, c);
        }
    }
    for (c = 0; c < classes; c++) {
        *weighed++ = always(reader, state, acting, c);
    }
    return weighed;
}

static int do_seen_output(const n3_device_t *device, uint8_t output, n3_seen_output_t *seen, int64_t *weighed, size_t n)
{
    const int status = n3_dev_usable(device);
    const n3_reader_t *reader;
    n3_moment_t last;
    uint8_t k;
    if (status != N3_OK || seen == NULL || output >= device->n_outputs) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = device->outputs[output].reader;
    reader = &device->readers[k];
    last = n3_reader_moment(reader, &device->reader_states[k], 0);
    seen->n_features = reader->receiver.n_features;
    seen->n_columns = reader->receiver.n_classes;
    seen->decided = last.decision;
    if (weighed == NULL && n == 0) {
        return N3_OK;
    }
    if (weighed == NULL || n != weighings(reader)) {
        return N3_ERR_ARGUMENT;
    }
    (void)n3_dev_weigh(device, k, &last, weighed);
    return N3_OK;
}

static int do_seen_word(const n3_device_t *device, uint8_t feedback, n3_seen_word_t *seen)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || seen == NULL || feedback >= device->n_feedback) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    *seen = device->buffers.words[feedback];
    return N3_OK;
}

static int do_watch_word(n3_device_t *device, uint8_t feedback, int64_t *room, size_t n)
{
    const int status = n3_dev_usable(device);
    n3_device_feedback_t *source;
    if (status != N3_OK || feedback >= device->n_feedback) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    source = &device->feedback[feedback];
    if (source->kind != N3_FEEDBACK_PRESS ||
        n != (room == NULL ? 0 : 2u * weighings(&device->readers[device->outputs[source->output].reader]))) {
        return N3_ERR_ARGUMENT;
    }
    source->watched = room;
    return N3_OK;
}

int n3_device_seen_node(const n3_device_t *device, uint8_t node, n3_seen_node_t *seen)
{
    return n3_dev_guarded(device, do_seen_node(device, node, seen));
}

int n3_device_seen_output(const n3_device_t *device, uint8_t output, n3_seen_output_t *seen, int64_t *weighed, size_t n)
{
    return n3_dev_guarded(device, do_seen_output(device, output, seen, weighed, n));
}

int n3_device_seen_word(const n3_device_t *device, uint8_t feedback, n3_seen_word_t *seen)
{
    return n3_dev_guarded(device, do_seen_word(device, feedback, seen));
}

int n3_device_watch_word(n3_device_t *device, uint8_t feedback, int64_t *room, size_t n)
{
    return n3_dev_guarded(device, do_watch_word(device, feedback, room, n));
}
