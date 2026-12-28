/* What a device lets a watcher see of its last tick (arithmetic.md, 16m). Nothing here changes what the device does. */
#include <string.h>

#include "n3_device.h"
#include "n3_internal.h"

static int do_seen_view(const n3_device_t *device, uint8_t view, n3_seen_view_t *seen)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || seen == NULL || view >= device->n_views) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    seen->units = device->view_states[view].units;
    seen->n_units = device->views[view].units;
    seen->keeps = device->view_states[view].front_state;
    seen->keeps_bytes = device->views[view].front.declared.state_bytes;
    seen->looked = device->inputs[device->view_hosts[view].input].looked;
    return N3_OK;
}

/* What a feature weighs, its input times its weight: of a readout the device keeps, with what it is worth where a reward says
 * (16n), at `input`, or of its bundle's. */
static int64_t weighs(const n3_reader_t *reader, const n3_reader_state_t *state, const int16_t *input, uint16_t j, uint8_t c)
{
    const size_t at = (size_t)j * reader->receiver.n_classes + c;
    return reader->learns ? ((int64_t)state->weights[at] + (state->outcome != NULL ? state->outcome->weights[at] : 0)) * input[j]
                          : (int64_t)reader->receiver.weights[at] * state->features[j];
}

static int64_t always(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_acting_t *acting, uint8_t c)
{
    if (acting != NULL) {
        return acting->bias;
    }
    if (!reader->learns) {
        return reader->receiver.bias[c];
    }
    return state->bias[c] + (state->outcome != NULL ? state->outcome->bias[c] : 0);
}

static size_t weighings(const n3_reader_t *reader)
{
    return ((size_t)reader->receiver.n_features + 1u) * reader->receiver.n_classes;
}

static int64_t *weigh(const n3_reader_t *reader, const n3_reader_state_t *state, const n3_acting_t *acting,
                      const n3_moment_t *moment, int64_t *weighed)
{
    const uint8_t classes = reader->receiver.n_classes;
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

int64_t *n3_dev_weigh(const n3_device_t *device, uint8_t k, const n3_moment_t *moment, int64_t *weighed)
{
    const uint8_t a = device->reader_hosts[k].acting;
    return weigh(&device->readers[k], &device->reader_states[k], a == N3_DEVICE_NO_SLOT ? NULL : &device->acting[a], moment,
                 weighed);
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

static int do_seen_output_said(const n3_device_t *device, uint8_t output, int64_t *weighed, size_t n)
{
    const int status = n3_dev_usable(device);
    const n3_device_reward_t *reward = status == N3_OK ? n3_dev_outcome_reward(device, output) : NULL;
    const n3_reader_state_t *state;
    n3_reader_state_t said;
    n3_moment_t last;
    uint8_t k;
    if (reward == NULL || weighed == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = device->outputs[output].reader;
    if (n != weighings(&device->readers[k])) {
        return N3_ERR_ARGUMENT;
    }
    state = &device->reader_states[k];
    said = *state;
    said.outcome = NULL;
    last = n3_reader_moment(&device->readers[k], state, 0);
    (void)weigh(&device->readers[k], &said, NULL, &last, weighed);
    return N3_OK;
}

static int do_seen_reward(const n3_device_t *device, uint8_t reward, n3_seen_reward_t *seen)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || seen == NULL || reward >= device->n_rewards || device->rewards[reward].outcome == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    *seen = device->rewards[reward].seen;
    return N3_OK;
}

static int do_watch_reward(n3_device_t *device, uint8_t reward, int64_t *room, size_t n)
{
    const int status = n3_dev_usable(device);
    n3_device_reward_t *r;
    if (status != N3_OK || reward >= device->n_rewards) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    r = &device->rewards[reward];
    if (r->outcome == NULL || n != (room == NULL ? 0 : 2u * weighings(&device->readers[device->outputs[r->output].reader]))) {
        return N3_ERR_ARGUMENT;
    }
    r->watched = room;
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

int n3_device_seen_view(const n3_device_t *device, uint8_t view, n3_seen_view_t *seen)
{
    return n3_dev_guarded(device, do_seen_view(device, view, seen));
}

int n3_device_seen_output(const n3_device_t *device, uint8_t output, n3_seen_output_t *seen, int64_t *weighed, size_t n)
{
    return n3_dev_guarded(device, do_seen_output(device, output, seen, weighed, n));
}

int n3_device_seen_output_said(const n3_device_t *device, uint8_t output, int64_t *weighed, size_t n)
{
    return n3_dev_guarded(device, do_seen_output_said(device, output, weighed, n));
}

int n3_device_seen_reward(const n3_device_t *device, uint8_t reward, n3_seen_reward_t *seen)
{
    return n3_dev_guarded(device, do_seen_reward(device, reward, seen));
}

int n3_device_watch_reward(n3_device_t *device, uint8_t reward, int64_t *room, size_t n)
{
    return n3_dev_guarded(device, do_watch_reward(device, reward, room, n));
}

int n3_device_seen_word(const n3_device_t *device, uint8_t feedback, n3_seen_word_t *seen)
{
    return n3_dev_guarded(device, do_seen_word(device, feedback, seen));
}

int n3_device_watch_word(n3_device_t *device, uint8_t feedback, int64_t *room, size_t n)
{
    return n3_dev_guarded(device, do_watch_word(device, feedback, room, n));
}
