/* A device's tick (arithmetic.md, 16h): the readings, what the rewards say of them, the feedback given since the last tick,
 * the night when due, the parts in 16c's order, the frames and the outputs; and what other devices sent, kept until that
 * tick. */

#include <string.h>

#include "n3_device.h"
#include "n3_internal.h"

#define NOT_KEPT N3_DEVICE_NO_SLOT
/* arithmetic.md, 16h: a press of `source` corrects reader k, naming its class, or saying "wrong" for a `named` of 0; with a
 * reward it is a word about `moment`, as much as its source weighs (16n). */
static int press(n3_device_t *d, uint8_t k, const n3_device_feedback_t *source, const n3_moment_t *moment, uint8_t right)
{
    const uint8_t kept = d->reader_hosts[k].kept, named = source->named, late = source->late;
    if (d->reader_states[k].outcome != NULL) {
        return n3_outcome_told(&d->readers[k], &d->reader_states[k], moment, right, source->weight);
    }
    if (kept != NOT_KEPT) {
        n3_examples_t *examples = &d->examples[kept];
        return named == 0 ? n3_examples_wrong(&d->readers[k], &d->reader_states[k], examples, &d->work, late)
                          : n3_examples_correct(&d->readers[k], &d->reader_states[k], examples, &d->work,
                                                (uint8_t)(named - 1), late);
    }
    return named == 0 ? n3_reader_wrong(&d->readers[k], &d->reader_states[k], late)
                      : n3_reader_correct(&d->readers[k], &d->reader_states[k], (uint8_t)(named - 1), late);
}

/* What a press about a moment names there (16m). */
static n3_seen_word_t about(const n3_device_t *d, uint8_t k, const n3_moment_t *moment, const n3_device_feedback_t *source)
{
    const n3_seen_word_t word = {0, moment->ago, moment->decision,
                                 source->named != 0 ? (uint8_t)(source->named - 1u)
                                                    : n3_reader_instead(&d->readers[k], &d->reader_states[k], moment)};
    return word;
}

/* A press taken: what it is about noted before it changes the readout and, where a watcher lent room, what that moment weighs
 * before and after (16m). */
static uint8_t take_press(n3_device_t *d, uint8_t f, uint8_t k)
{
    const n3_device_feedback_t *source = &d->feedback[f];
    const n3_moment_t moment = n3_reader_moment(&d->readers[k], &d->reader_states[k], source->late);
    int64_t *after = NULL;
    int learnt;
    d->buffers.words[f] = about(d, k, &moment, source);
    if (source->watched != NULL) {
        after = n3_dev_weigh(d, k, &moment, source->watched);
    }
    learnt = press(d, k, source, &moment, d->buffers.words[f].named) == 1;
    if (after != NULL) {
        (void)n3_dev_weigh(d, k, &moment, after);
    }
    return learnt ? N3_TOOK_PRESS | N3_TOOK_LEARNT : N3_TOOK_PRESS;
}

/* 16h step 3: a target source's last target, a side source's last side unless a reward's verdict moved the output. */
static void take_acting_feedback(n3_device_t *d, uint8_t f)
{
    n3_device_feedback_t *source = &d->feedback[f];
    const uint8_t k = d->outputs[source->output].reader, a = d->reader_hosts[k].acting;
    int32_t value;
    if (a == NOT_KEPT || !n3_handoff_take_value(&source->call, &value)) {
        return;
    }
    if (source->kind == N3_FEEDBACK_TARGET) {
        if (n3_acting_target(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->rows[a], value) == 1) {
            d->buffers.acting_feedback[f] |= N3_TOOK_TARGET;
        }
    } else if ((d->buffers.acting_outputs[source->output] & N3_OUTPUT_JUDGED) == 0 &&
               n3_acting_side(&d->readers[k], &d->reader_states[k], &d->acting[a],
                              (int)value) == 1) {
        d->buffers.acting_feedback[f] |= N3_TOOK_SIDE;
    }
}

/* A reference's look at every input (0) or at the input group `look` - 1 hears (16l). */
static int take_reference(const n3_reader_t *reader, n3_acting_t *acting, int32_t look)
{
    if (look == 0) {
        return n3_acting_reference(reader, acting);
    }
    if (look < 0 || look > UINT8_MAX) {
        return N3_ERR_STATE;
    }
    return n3_acting_reference_input(reader, acting, (uint8_t)(look - 1));
}

/* 16h step 3, then: per output that acts, a pending taught, then a pending reference. */
static void take_acting_calls(n3_device_t *d)
{
    uint8_t o;
    for (o = 0; o < d->n_outputs; o++) {
        n3_device_output_t *output = &d->outputs[o];
        const uint8_t k = output->reader, a = d->reader_hosts[k].acting;
        int32_t look = 0;
        if (a == NOT_KEPT) {
            continue;
        }
        if (n3_handoff_take_call(&output->taught) &&
            n3_acting_taught(&d->readers[k], &d->reader_states[k], &d->acting[a], &d->rows[a], &d->work) == N3_OK) {
            d->buffers.acting_outputs[o] |= N3_OUTPUT_TAUGHT;
        }
        if (n3_handoff_take_value(&output->referenced, &look) &&
            take_reference(&d->readers[k], &d->acting[a], look) == N3_OK) {
            d->buffers.acting_outputs[o] |= N3_OUTPUT_REFERENCED;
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

/* Every reader that hears a view health scores takes up its mute, or its unmute. */
void n3_dev_take_up_mutes(n3_device_t *d)
{
    uint8_t k, j;
    for (k = 0; k < d->n_readers; k++) {
        remember_muted(d, k);
        for (j = 0; j < n3_dev_health_views(d); j++) {
            const uint8_t sender = d->health.views[j].sender;
            (void)(d->health.views[j].muted ? n3_reader_mute(&d->readers[k], &d->reader_states[k], sender)
                                            : n3_reader_unmute(&d->readers[k], &d->reader_states[k], sender));
        }
        take_up(d, k);
    }
}

/* A feedback source's pending forget: the reader of its output goes back to its bundle's readout. */
static void forget(n3_device_t *d, uint8_t k)
{
    const uint8_t kept = d->reader_hosts[k].kept;
    if (kept != NOT_KEPT) {
        n3_examples_clear(&d->readers[k], &d->examples[kept]);
    }
    (void)n3_reader_forget(&d->readers[k], &d->reader_states[k]);
}

static void reset(n3_device_t *d, uint8_t k, uint32_t day)
{
    const uint8_t kept = d->reader_hosts[k].kept;
    if (kept != NOT_KEPT) {
        (void)n3_examples_reset(&d->readers[k], &d->reader_states[k], &d->examples[kept], &d->work, day);
    } else {
        (void)n3_reader_reset(&d->readers[k], &d->reader_states[k], day);
    }
}

/* What a press source was given since the last tick: a forget, then a reset, then a press. */
static void take_press_source(n3_device_t *d, uint8_t f)
{
    n3_device_feedback_t *source = &d->feedback[f];
    const uint8_t k = d->outputs[source->output].reader;
    uint8_t took = 0;
    int32_t day;
    if (n3_handoff_take_call(&source->forget)) {
        forget(d, k);
        took |= N3_TOOK_FORGET;
    }
    if (n3_handoff_take_value(&source->reset, &day)) {
        reset(d, k, (uint32_t)day);
        took |= N3_TOOK_RESET;
    }
    if (n3_handoff_take_call(&source->call)) {
        took |= take_press(d, f, k);
    }
    d->buffers.feedback[f] = took;
    d->buffers.words[f].took = took;
}

static void take_feedback(n3_device_t *d)
{
    uint8_t f;
    for (f = 0; f < d->n_feedback; f++) {
        if (d->feedback[f].kind == N3_FEEDBACK_PRESS) {
            take_press_source(d, f);
        } else {
            take_acting_feedback(d, f);
        }
    }
    take_acting_calls(d);
}

/* Health's night, its mutes and unmutes in every reader that hears those senders, then the refits from examples (16g). */
static void run_night(n3_device_t *d, n3_device_report_t *report)
{
    uint8_t k, line;
    const int has_health = d->commissioning > 0 && n3_health_night(&d->health, d->health_work, &d->last_health) == N3_OK;
    for (k = 0; k < d->n_readers; k++) {
        const uint8_t kept = d->reader_hosts[k].kept;
        remember_muted(d, k);
        for (line = 0; has_health && line < d->last_health.n_views; line++) {
            if (d->last_health.views[line].flags & N3_HEALTH_MUTED_TONIGHT) {
                (void)n3_reader_mute(&d->readers[k], &d->reader_states[k], d->last_health.views[line].sender);
            }
        }
        for (line = 0; has_health && line < d->last_health.n_views; line++) {
            if (d->last_health.views[line].flags & N3_HEALTH_UNMUTED_TONIGHT) {
                (void)n3_reader_unmute(&d->readers[k], &d->reader_states[k], d->last_health.views[line].sender);
            }
        }
        take_up(d, k);
        if (kept != NOT_KEPT) {
            (void)n3_examples_night(&d->readers[k], &d->reader_states[k], &d->examples[kept], &d->work);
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
        n3_dev_take_up_mutes(d);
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

/* View k, on its input's look at `at`, on what other devices sent and on what the device sent the tick before. */
static void step_view(n3_device_t *d, uint8_t k, const n3_now_t *at)
{
    const uint8_t now = d->now, i = d->view_hosts[k].input;
    n3_device_buffers_t *b = &d->buffers;
    const uint8_t *input = d->inputs[i].frame;
    const size_t n = gather(d, (uint8_t)(now ^ 1u), 0, d->slots, k, gather_remote(d, 0));
    uint8_t sampled;
    if (d->inputs[i].kind != N3_DEVICE_INPUT_FRAME) {
        sampled = n3_sample(&d->samplers[k], b->readings[i]);
        input = &sampled;
    }
    b->view_status[k] = n3_view_step(&d->views[k], &d->view_states[k], at, input, b->heard, b->heard_len, n,
                                     d->scratch, d->scratch_bytes, sent_at(d, now, k), N3_RADIO_FRAME_BYTES,
                                     sent_len_at(d, now, k), &b->views[k]);
    if (b->view_status[k] != N3_OK) {
        *sent_len_at(d, now, k) = 0;
        n3_view_card(&d->views[k], &d->view_states[k], b->views[k].card);
    }
    b->codes[k] = d->view_states[k].z;
    (void)n3_view_codes(&d->views[k], &d->view_states[k], &b->own[k]);
}

/* Every view whose input was looked at; the others send nothing, and what they gave stands (16j). */
static void step_views(n3_device_t *d)
{
    n3_device_buffers_t *b = &d->buffers;
    uint8_t k;
    for (k = 0; k < d->n_views; k++) {
        const n3_device_input_t *input = &d->inputs[d->view_hosts[k].input];
        uint8_t *card = b->cards + (size_t)d->view_hosts[k].part * N3_CARD_BYTES;
        b->nows[k] = input->looked ? &input->now : NULL;
        if (input->looked) {
            step_view(d, k, &input->now);
            memcpy(card, b->views[k].card, N3_CARD_BYTES);
        } else {
            b->view_status[k] = N3_OK;
            *sent_len_at(d, d->now, k) = 0;
            memcpy(b->views[k].card, card, N3_CARD_BYTES);
        }
    }
}

/* Every reader, on the views' codes in memory (16h), what other devices sent and what the readers and the heartbeat sent
 * the tick before. */
static void step_readers(n3_device_t *d, const n3_now_t *at)
{
    const uint8_t now = d->now, before = (uint8_t)(now ^ 1u);
    n3_device_buffers_t *b = &d->buffers;
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        const uint16_t slot = (uint16_t)(d->n_views + k);
        const size_t n = gather(d, before, d->n_views, d->slots, slot, gather_remote(d, 0));
        b->reader_status[k] = n3_reader_step_own(&d->readers[k], &d->reader_states[k], at, b->own, d->n_views, b->heard,
                                                 b->heard_len, n, sent_at(d, now, slot), N3_RADIO_FRAME_BYTES,
                                                 sent_len_at(d, now, slot), &b->readers[k]);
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

/* This tick's frames in order: the views', the readers', then the heartbeat's when one is due. */
static void send_frames(n3_device_t *d, n3_device_report_t *report)
{
    const uint8_t now = d->now;
    const uint16_t beat = (uint16_t)(d->n_views + d->n_readers);
    n3_device_buffers_t *b = &d->buffers;
    uint16_t slot;
    for (slot = 0; slot < beat; slot++) {
        if (*sent_len_at(d, now, slot) != 0) {
            (void)n3_rhythm_transmitted(&d->rhythm, slot < d->n_views ? d->views[slot].sender_id
                                                                      : d->readers[slot - d->n_views].sender_id);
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

/* A tick's report starts from nothing, but for the readings: an input not looked at keeps its last (16j). */
static void clear_reports(n3_device_t *d)
{
    n3_device_buffers_t *b = &d->buffers;
    const n3_seen_word_t none = {0, 0, N3_NO_DECISION, N3_NO_DECISION};
    uint8_t f;
    for (f = 0; f < d->n_feedback; f++) {
        b->words[f] = none;
    }
    memset(b->views, 0, d->n_views * sizeof *b->views);
    memset(b->readers, 0, d->n_readers * sizeof *b->readers);
    memset(b->feedback, 0, d->n_feedback);
    memset(b->acting_feedback, 0, d->n_feedback);
    memset(b->acting_outputs, 0, d->n_outputs);
    memset(b->acting, 0, d->n_outputs * sizeof *b->acting);
    if (d->n_rewards > 0) {
        memset(b->judged, 0, d->n_rewards * sizeof *b->judged);
    }
    memset(&d->last_health, 0, sizeof d->last_health);
    memset(&d->last_window, 0, sizeof d->last_window);
    d->window_closed = 0;
}

static void point_report(const n3_device_t *d, n3_device_report_t *report)
{
    const n3_device_buffers_t *b = &d->buffers;
    report->n_views = d->n_views;
    report->n_readers = d->n_readers;
    report->n_inputs = d->n_inputs;
    report->n_outputs = d->n_outputs;
    report->n_feedback = d->n_feedback;
    report->feedback = b->feedback;
    report->decisions = b->decisions;
    report->readings = b->readings;
    report->views = b->views;
    report->readers = b->readers;
    report->view_sender = b->view_sender;
    report->reader_sender = b->reader_sender;
    report->view_status = b->view_status;
    report->reader_status = b->reader_status;
    report->sent = b->sent;
    report->sent_len = sent_len_at(d, d->now, 0);
    report->frames = b->frames;
    report->frame_len = b->frame_len;
}

/* Reads every input that has something new (16j): a frame input fills its bytes, a reading input is read. */
static void sample_inputs(n3_device_t *d, const n3_now_t *at)
{
    uint8_t k;
    for (k = 0; k < d->n_inputs; k++) {
        n3_device_input_t *input = &d->inputs[k];
        input->looked = (uint8_t)n3_look(&input->look, at, &input->now);
        if (!input->looked) {
            continue;
        }
        if (input->kind == N3_DEVICE_INPUT_FRAME) {
            input->fill(input->context, input->frame, input->bytes);
        } else {
            d->buffers.readings[k] = input->read(input->context);
        }
    }
}

/* Each output's decision, acted on when it changes; an output that acts takes its value every tick. */
static void act_on_outputs(n3_device_t *d, const n3_now_t *at)
{
    n3_device_buffers_t *b = &d->buffers;
    uint8_t k;
    for (k = 0; k < d->n_outputs; k++) {
        n3_device_output_t *output = &d->outputs[k];
        const uint8_t r = output->reader, decision = b->readers[r].decision, a = d->reader_hosts[r].acting;
        b->decisions[k] = decision;
        if (a != NOT_KEPT) {
            if (b->reader_status[r] == N3_OK) {
                (void)n3_acting_tick(&d->readers[r], &d->reader_states[r], &d->acting[a], at, &b->acting[k]);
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
    int status = n3_dev_usable(device);
    uint8_t k;

    if (status != N3_OK || report == NULL || report_size < sizeof *report) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    for (k = 0; k < device->n_inputs; k++) {
        const n3_device_input_t *input = &device->inputs[k];
        if (input->kind == N3_DEVICE_INPUT_FRAME ? input->fill == NULL : input->read == NULL) {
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
    (void)n3_rhythm_tick(&device->rhythm, &at);
    sample_inputs(device, &at);
    n3_dev_judge(device, at.skipped);
    take_feedback(device);
    if (at.night) {
        run_night(device, report);
    }
    step_views(device);
    if (device->commissioning > 0) {
        (void)n3_health_observe(&device->health, device->buffers.codes, device->buffers.nows);
        run_window(device);
    }
    step_readers(device, &at);
    send_frames(device, report);
    act_on_outputs(device, &at);
    memset(device->inbox_len, 0, 2u * (size_t)device->n_remote);
    device->now ^= 1u;
    return N3_OK;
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

/* Where a checked message waits for the tick: a view's codes in its sender's slot, a heartbeat frame in that of the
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
    int status = n3_dev_usable(device), slot;
    if (status != N3_OK || message == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    status = len > N3_RADIO_FRAME_BYTES ? N3_ERR_MESSAGE : n3_message_check(message, len, &header);
    if (status == N3_OK && header.kind == N3_KIND_HEARTBEAT) {
        status = n3_heartbeat_check(message, len, NULL, &entries);
    }
    if (status != N3_OK) {
        return status;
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
    return n3_dev_guarded(device, do_hear(device, message, len));
}

int n3_device_tick(n3_device_t *device, n3_device_report_t *report, size_t report_size)
{
    return n3_dev_guarded(device, do_tick(device, report, report_size));
}
