/* What a device lets a watcher see of its last tick (arithmetic.md, 16m). Nothing here writes to the device. */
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

/* What a feature weighs, its input times its weight: of a readout the device keeps, or of its bundle's. */
static int64_t weighs(const n3_reader_t *reader, const n3_reader_state_t *state, uint16_t j, uint8_t c)
{
    const size_t at = (size_t)j * reader->receiver.n_classes + c;
    return reader->learns ? (int64_t)state->weights[at] * state->input[j]
                          : (int64_t)reader->receiver.weights[at] * state->features[j];
}

static int64_t always(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_acting_t *acting, uint8_t c)
{
    if (acting != NULL) {
        return acting->bias;
    }
    return reader->learns ? state->bias[c] : reader->receiver.bias[c];
}

static int do_seen_output(const n3_device_t *device, uint8_t output, n3_seen_output_t *seen, int64_t *weighed, size_t n)
{
    const int status = n3_dev_usable(device);
    const n3_reader_t *reader;
    const n3_reader_state_t *state;
    const n3_acting_t *acting;
    uint8_t k, c;
    uint16_t j;
    if (status != N3_OK || seen == NULL || output >= device->n_outputs) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = device->outputs[output].reader;
    reader = &device->readers[k];
    state = &device->reader_states[k];
    acting = device->reader_hosts[k].acting == N3_DEVICE_NO_SLOT ? NULL : &device->acting[device->reader_hosts[k].acting];
    seen->n_features = reader->receiver.n_features;
    seen->n_columns = reader->receiver.n_classes;
    seen->decided = state->decision;
    if (weighed == NULL && n == 0) {
        return N3_OK;
    }
    if (weighed == NULL || n != ((size_t)seen->n_features + 1u) * seen->n_columns) {
        return N3_ERR_ARGUMENT;
    }
    if (seen->decided == N3_NO_DECISION) {
        memset(weighed, 0, n * sizeof *weighed);
        return N3_OK;
    }
    for (c = 0; c < seen->n_columns; c++) {
        for (j = 0; j < seen->n_features; j++) {
            weighed[(size_t)j * seen->n_columns + c] = weighs(reader, state, j, c);
        }
        weighed[(size_t)seen->n_features * seen->n_columns + c] = always(reader, state, acting, c);
    }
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
