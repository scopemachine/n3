/* The device calls besides opening, the tick and snapshots (arithmetic.md, 16h): wiring by name, feedback taken at
 * the next tick, skipped ticks, and the reads after a tick. */

#include <stdlib.h>
#include <string.h>

#include "n3_device.h"
#include "n3_internal.h"

#define NOT_KEPT N3_DEVICE_NO_SLOT
int n3_dev_usable(const n3_device_t *device)
{
    if (device == NULL) {
        return N3_ERR_ARGUMENT;
    }
    return device->mark == N3_DEVICE_MARK ? N3_OK : N3_ERR_STATE;
}

int n3_dev_refused(n3_refusal_t *refusal, int status, const n3_refusal_t *at)
{
    if (refusal != NULL) {
        const uint16_t bytes = refusal->refusal_bytes;
        memset(refusal, 0, bytes);
        refusal->refusal_bytes = bytes;
        n3_dev_checking(refusal, N3_AT_NONE, N3_NO_PART, 0);
        if (status != N3_OK) {
            n3_dev_checking(refusal, at->at, at->part, at->offset);
        }
    }
    return status;
}

/* The index of the input, the output or the feedback source named `name` in the DEVICE section, or -1. */
static int input_named(const n3_device_t *device, const char *name)
{
    return n3_dev_find_name(device->names, device->n_inputs, N3_DEVICE_NAME_BYTES, name);
}

static int output_named(const n3_device_t *device, const char *name)
{
    return n3_dev_find_name(n3_dev_output_names(device->names, device->n_inputs), device->n_outputs,
                            N3_DEVICE_NAME_BYTES, name);
}

static int feedback_named(const n3_device_t *device, const char *name)
{
    return n3_dev_find_name(n3_dev_feedback_entries(device->names, device->n_inputs, device->n_outputs),
                            device->n_feedback, N3_DEVICE_FEEDBACK_BYTES, name);
}

static int do_input(n3_device_t *device, const char *name, n3_read_t read, void *context)
{
    int status = n3_dev_usable(device), k;
    if (status != N3_OK || read == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = input_named(device, name);
    if (k < 0) {
        return N3_ERR_MISSING;
    }
    if (device->inputs[k].kind == N3_DEVICE_INPUT_FRAME) {
        return N3_ERR_ARGUMENT;
    }
    device->inputs[k].read = read;
    device->inputs[k].context = context;
    return N3_OK;
}

static int do_frame(n3_device_t *device, const char *name, n3_fill_t fill, void *context)
{
    int status = n3_dev_usable(device), k;
    if (status != N3_OK || fill == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = input_named(device, name);
    if (k < 0) {
        return N3_ERR_MISSING;
    }
    if (device->inputs[k].kind == N3_DEVICE_INPUT_READING) {
        return N3_ERR_ARGUMENT;
    }
    device->inputs[k].fill = fill;
    device->inputs[k].context = context;
    return N3_OK;
}

static int do_input_shape(const n3_device_t *device, uint8_t index, uint16_t shape[3])
{
    const int status = n3_dev_usable(device);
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

static int do_will_read(const n3_device_t *device, uint8_t index)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || index >= device->n_inputs) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    return n3_look_due(&device->inputs[index].look, device->rhythm.skipped);
}

static int do_output(n3_device_t *device, const char *name, n3_act_t act, void *context)
{
    int status = n3_dev_usable(device), k;
    if (status != N3_OK || act == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    k = output_named(device, name);
    if (k < 0) {
        return N3_ERR_MISSING;
    }
    device->outputs[k].act = act;
    device->outputs[k].context = context;
    return N3_OK;
}

static int do_input_index(const n3_device_t *device, const char *name)
{
    const int status = n3_dev_usable(device);
    const int k = status == N3_OK ? input_named(device, name) : -1;
    return status != N3_OK ? status : (k < 0 ? N3_ERR_MISSING : k);
}

static int do_output_index(const n3_device_t *device, const char *name)
{
    const int status = n3_dev_usable(device);
    const int k = status == N3_OK ? output_named(device, name) : -1;
    return status != N3_OK ? status : (k < 0 ? N3_ERR_MISSING : k);
}

static int do_feedback(n3_device_t *device, const char *name)
{
    int status = n3_dev_usable(device), k;
    if (status != N3_OK) {
        return status;
    }
    k = feedback_named(device, name);
    return k < 0 ? N3_ERR_MISSING : k;
}

/* A source of this kind, on a usable device: N3_OK, else the error. */
static int source_of(const n3_device_t *device, int feedback, uint8_t kind)
{
    const int status = n3_dev_usable(device);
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
    n3_handoff_give_call(&device->feedback[feedback].call);
    return N3_OK;
}

static int do_reset(n3_device_t *device, int feedback, uint32_t day)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK || day == 0) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    n3_handoff_give_value(&device->feedback[feedback].reset, (int32_t)day);
    return N3_OK;
}

static int do_forget(n3_device_t *device, int feedback)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_PRESS);
    if (status != N3_OK) {
        return status;
    }
    n3_handoff_give_call(&device->feedback[feedback].forget);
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
    n3_handoff_give_value(&device->feedback[feedback].call, value);
    return N3_OK;
}

static int do_side(n3_device_t *device, int feedback, int side)
{
    const int status = source_of(device, feedback, N3_FEEDBACK_SIDE);
    if (status != N3_OK || (side != 1 && side != -1)) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    n3_handoff_give_value(&device->feedback[feedback].call, side);
    return N3_OK;
}

/* An acting output's index by name: N3_ERR_MISSING for a name the device lacks, N3_ERR_ARGUMENT for one that decides. */
static int acting_output(const n3_device_t *device, const char *name)
{
    const int status = n3_dev_usable(device);
    int k;
    if (status != N3_OK) {
        return status;
    }
    k = output_named(device, name);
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
    n3_handoff_give_call(&device->outputs[k].taught);
    return N3_OK;
}

static int do_reference(n3_device_t *device, const char *output)
{
    const int k = acting_output(device, output);
    if (k < 0) {
        return k;
    }
    n3_handoff_give_value(&device->outputs[k].referenced, 0);
    return N3_OK;
}

/* The first of reader `reader`'s groups that hears device input `input`, or -1. */
static int first_group_hearing(const n3_device_t *device, uint8_t reader, int input)
{
    const n3_receiver_t *r = &device->readers[reader].receiver;
    uint8_t g;
    for (g = 0; g < r->n_groups; g++) {
        if (n3_dev_heard_input(device, r, g) == input) {
            return g;
        }
    }
    return -1;
}

static int do_reference_input(n3_device_t *device, const char *output, const char *input)
{
    const int k = output == NULL || input == NULL ? N3_ERR_ARGUMENT : acting_output(device, output);
    int named, group;
    if (k < 0) {
        return k;
    }
    named = input_named(device, input);
    group = named < 0 ? -1 : first_group_hearing(device, device->outputs[k].reader, named);
    if (group < 0) {
        return N3_ERR_MISSING;
    }
    n3_handoff_give_value(&device->outputs[k].referenced, group + 1);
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

static int do_missed(n3_device_t *device, uint32_t n)
{
    int status = n3_dev_usable(device);
    if (status != N3_OK) {
        return status;
    }
    return n3_rhythm_missed(&device->rhythm, n);
}

#ifdef N3_DEVICE_GUARDS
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
int n3_dev_guarded(const n3_device_t *device, int status)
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

static int do_health(const n3_device_t *device, n3_health_report_t *health)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || health == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    *health = device->last_health;
    return N3_OK;
}

static int do_window(const n3_device_t *device, n3_health_window_t *window)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || window == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    *window = device->last_window;
    return device->window_closed;
}

static int do_acting(const n3_device_t *device, n3_device_acting_report_t *acting)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || acting == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    acting->feedback = device->buffers.acting_feedback;
    acting->outputs = device->buffers.acting_outputs;
    acting->acting = device->buffers.acting;
    return N3_OK;
}

/* --- the public calls: each looks at the guards of a device in use before it returns (a test build) --------------- */

int n3_device_input(n3_device_t *device, const char *name, n3_read_t read, void *context)
{
    return n3_dev_guarded(device, do_input(device, name, read, context));
}

int n3_device_frame(n3_device_t *device, const char *name, n3_fill_t fill, void *context)
{
    return n3_dev_guarded(device, do_frame(device, name, fill, context));
}

int n3_device_input_shape(const n3_device_t *device, uint8_t index, uint16_t shape[3])
{
    return n3_dev_guarded(device, do_input_shape(device, index, shape));
}

int n3_device_output(n3_device_t *device, const char *name, n3_act_t act, void *context)
{
    return n3_dev_guarded(device, do_output(device, name, act, context));
}

int n3_device_will_read(const n3_device_t *device, uint8_t index)
{
    return n3_dev_guarded(device, do_will_read(device, index));
}

int n3_device_input_index(const n3_device_t *device, const char *name)
{
    return n3_dev_guarded(device, do_input_index(device, name));
}

int n3_device_output_index(const n3_device_t *device, const char *name)
{
    return n3_dev_guarded(device, do_output_index(device, name));
}

uint32_t n3_device_tick_us(const n3_device_t *device)
{
    const uint32_t us = n3_dev_usable(device) == N3_OK ? device->tick_us : 0;
    (void)n3_dev_guarded(device, N3_OK);
    return us;
}

int n3_device_feedback(n3_device_t *device, const char *name)
{
    return n3_dev_guarded(device, do_feedback(device, name));
}

int n3_device_press(n3_device_t *device, int feedback)
{
    return n3_dev_guarded(device, do_press(device, feedback));
}

int n3_device_reset(n3_device_t *device, int feedback, uint32_t day)
{
    return n3_dev_guarded(device, do_reset(device, feedback, day));
}

int n3_device_forget(n3_device_t *device, int feedback)
{
    return n3_dev_guarded(device, do_forget(device, feedback));
}

int n3_device_target(n3_device_t *device, int feedback, int32_t value)
{
    return n3_dev_guarded(device, do_target(device, feedback, value));
}

int n3_device_side(n3_device_t *device, int feedback, int side)
{
    return n3_dev_guarded(device, do_side(device, feedback, side));
}

int n3_device_taught(n3_device_t *device, const char *output)
{
    return n3_dev_guarded(device, do_taught(device, output));
}

int n3_device_reference(n3_device_t *device, const char *output)
{
    return n3_dev_guarded(device, do_reference(device, output));
}

int n3_device_reference_input(n3_device_t *device, const char *output, const char *input)
{
    return n3_dev_guarded(device, do_reference_input(device, output, input));
}

int n3_device_gains(n3_device_t *device, const char *output, const uint16_t *gains, size_t n)
{
    return n3_dev_guarded(device, do_gains(device, output, gains, n));
}

int n3_device_acting_input(const n3_device_t *device, const char *output, int64_t *readout, int16_t *deviation,
                           size_t n)
{
    return n3_dev_guarded(device, do_acting_input(device, output, readout, deviation, n));
}

int n3_device_health(const n3_device_t *device, n3_health_report_t *health)
{
    return n3_dev_guarded(device, do_health(device, health));
}

int n3_device_window(const n3_device_t *device, n3_health_window_t *window)
{
    return n3_dev_guarded(device, do_window(device, window));
}

int n3_device_acting(const n3_device_t *device, n3_device_acting_report_t *acting)
{
    return n3_dev_guarded(device, do_acting(device, acting));
}

int n3_device_missed(n3_device_t *device, uint32_t n)
{
    return n3_dev_guarded(device, do_missed(device, n));
}
