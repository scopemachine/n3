/* Opening a device (arithmetic.md, 16h; bundle.md, 17; decision 68): the bundle surveyed and checked whole, then
 * the device laid out in the firmware's block, its parts opened in place and started. */

#include <string.h>

#include "n3_device.h"
#include "n3_internal.h"

#define HEAD_BYTES 16u
#define ROW_BYTES 4u
#define INPUT_BYTES 8u /* kind, the ticks between two looks, height, width, channels (bundle.md, 17) */
#define KIND_VIEW 1
#define KIND_READER 2
#define NOT_KEPT N3_DEVICE_NO_SLOT
/* A name of the DEVICE section: 1 to 31 bytes, then zeros to 32. */
int n3_dev_name_valid(const uint8_t *name)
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
int n3_dev_find_name(const uint8_t *names, uint8_t count, size_t stride, const char *name)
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
        if (!n3_dev_name_valid(names + (size_t)a * stride)) {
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

const uint8_t *n3_dev_output_names(const uint8_t *names, uint8_t n_inputs)
{
    return input_table(names, n_inputs) + (size_t)n_inputs * INPUT_BYTES;
}

const uint8_t *n3_dev_feedback_entries(const uint8_t *names, uint8_t n_inputs, uint8_t n_outputs)
{
    return n3_dev_output_names(names, n_inputs) + (size_t)n_outputs * N3_DEVICE_NAME_BYTES;
}

/* --- what a bundle needs: read and checked once, before anything is laid out ------------------------------------- */

/* The DEVICE section and what the layout needs of the parts: counts and largest sizes, nothing kept a part each. */
typedef struct {
    const uint8_t *rows, *names;
    uint8_t device_id, n_parts, n_inputs, n_outputs, n_feedback, commissioning, mute, n_views, n_readers;
    uint8_t n_examples, n_acting;
    uint8_t n_remote;      /* the senders a part hears that the device does not host: other devices' */
    uint8_t listened[32];  /* a bit per sender id that a part's tables name; after the survey, other devices' alone */
    uint32_t tick_us, day_ticks;
    uint16_t refit_d;      /* the largest d among the readers that refit */
    uint8_t refit_classes; /* the most classes among them */
    size_t scratch_bytes;  /* the largest a view's tick needs */
    uint16_t n_acts;       /* over every reward */
    uint8_t n_rewards, most_reads, most_done; /* the most readings and acts of one reward */
    uint8_t weighs[32];    /* a bit per output that decides and has a reward (16n) */
    /* what health scores, on a device that has it: each view's sender, the input it reads and its units */
    uint8_t senders[N3_MAX_HOSTED], view_inputs[N3_MAX_HOSTED], units[N3_MAX_HOSTED];
    size_t device_at; /* the DEVICE section's payload, in the bundle */
    n3_refusal_t at;  /* what is checked: where a refusal stops (16h) */
} shape_t;

/* An input's entry in the DEVICE section. */
typedef struct {
    uint8_t kind, between; /* the ticks it lets pass between two looks */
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
    const int frame = spec->kind == N3_DEVICE_INPUT_FRAME;
    if (spec->kind > N3_DEVICE_INPUT_FRAME ||
        (!frame && (spec->height != 1 || spec->width != 1 || spec->channels != 1)) ||
        (frame && (spec->height == 0 || spec->width == 0 || spec->channels == 0))) {
        return N3_ERR_BUNDLE;
    }
    /* this runtime counts a frame's bytes in 32 bits */
    return (uint64_t)spec->height * spec->width * spec->channels > UINT32_MAX ? N3_ERR_UNSUPPORTED : N3_OK;
}

static uint32_t frame_bytes_of(const input_spec_t *spec)
{
    return spec->kind == N3_DEVICE_INPUT_FRAME ? (uint32_t)spec->height * spec->width * spec->channels : 0u;
}

/* What follows a feedback source's name: its output, what a press names, its kind and how late it comes. */
static const uint8_t *feedback_tail(const shape_t *s, uint8_t f)
{
    const uint8_t *entries = n3_dev_feedback_entries(s->names, s->n_inputs, s->n_outputs);
    return entries + (size_t)f * N3_DEVICE_FEEDBACK_BYTES + N3_DEVICE_NAME_BYTES;
}

/* The DEVICE section's counts, rows and names, checked as bundle.md, 17 says. */
static int read_device_section(shape_t *s, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    const uint8_t *head;
    uint8_t k;
    int status = n3_open_section(&c, bundle, len, N3_TAG_DEVICE);
    if (status == N3_ERR_MISSING) {
        n3_dev_checking(&s->at, N3_AT_DEVICE, N3_NO_PART, 0);
        return N3_ERR_BUNDLE;
    }
    if (status != N3_OK) {
        return status;
    }
    s->device_at = (size_t)(c.data - bundle);
    n3_dev_checking(&s->at, N3_AT_DEVICE, N3_NO_PART, s->device_at);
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
                               (size_t)s->n_feedback * N3_DEVICE_FEEDBACK_BYTES, 4);
    if (s->rows == NULL || s->names == NULL || c.at != c.len ||
        !names_distinct(s->names, s->n_inputs, N3_DEVICE_NAME_BYTES) ||
        !names_distinct(n3_dev_output_names(s->names, s->n_inputs), s->n_outputs, N3_DEVICE_NAME_BYTES) ||
        !names_distinct(n3_dev_feedback_entries(s->names, s->n_inputs, s->n_outputs), s->n_feedback,
                        N3_DEVICE_FEEDBACK_BYTES)) {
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
        if (tail[0] >= s->n_outputs || tail[2] > N3_FEEDBACK_SIDE) {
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

static int view_part_open(const shape_t *s, const part_t *part, const n3_cores_t *cores, n3_view_t *view,
                          n3_sampler_t *sampler)
{
    const uint8_t *row = part->row;
    input_spec_t input;
    int status;
    if (row[2] >= s->n_inputs) {
        return N3_ERR_BUNDLE;
    }
    input = input_spec(s->names, s->n_inputs, row[2]);
    status = n3_view_open(view, part->bytes, part->len, cores);
    if (status != N3_OK) {
        return status;
    }
    if (view->sender_id != row[1]) {
        return N3_ERR_BUNDLE;
    }
    if (input.kind == N3_DEVICE_INPUT_FRAME) {
        status = n3_sampler_open(sampler, part->bytes, part->len);
        if (status == N3_OK) {
            return N3_ERR_BUNDLE; /* a view of a frame has no SAMPLER section */
        }
        if (status != N3_ERR_MISSING) {
            return status;
        }
        if (view->front.declared.in_h != input.height || view->front.declared.in_w != input.width ||
            view->front.declared.in_c != input.channels) {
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

/* The memory of the statistics of a reader of examples or of a reader that acts's rows: 0 for a reader that keeps neither. */
static size_t kept_memory(const n3_reader_t *reader)
{
    if (learns_as(reader, N3_LEARN_EXAMPLES)) {
        return n3_examples_bytes(reader);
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

static int survey_view(shape_t *s, const part_t *part, const n3_cores_t *cores)
{
    n3_view_t view;
    n3_sampler_t sampler;
    const int status = view_part_open(s, part, cores, &view, &sampler);
    if (status != N3_OK) {
        return status;
    }
    if (s->commissioning > 0) {
        if (view.units > UINT8_MAX) {
            return N3_ERR_UNSUPPORTED;
        }
        s->senders[s->n_views] = part->row[1];
        s->view_inputs[s->n_views] = part->row[2];
        s->units[s->n_views] = (uint8_t)view.units;
    }
    if (view.scratch_bytes > s->scratch_bytes) {
        s->scratch_bytes = view.scratch_bytes;
    }
    if (view.has_peers) {
        if (input_spec(s->names, s->n_inputs, part->row[2]).between != 0) {
            return N3_ERR_UNSUPPORTED; /* it would miss what they send between its looks (16j) */
        }
        mark_listened(s, &view.peers);
    }
    s->n_views++;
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
    s->n_examples = (uint8_t)(s->n_examples + learns_as(&reader, N3_LEARN_EXAMPLES));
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
static int survey_parts(shape_t *s, const uint8_t *bundle, size_t len, const n3_cores_t *cores)
{
    uint8_t k;
    for (k = 0; k < s->n_parts; k++) {
        part_t part;
        int status = part_at(s, bundle, len, k, &part);
        n3_dev_checking(&s->at, N3_AT_PART, k, (size_t)((status == N3_OK ? part.bytes : part.row) - bundle));
        if (status != N3_OK) {
            return status;
        }
        if (part.row[3] != 0 || part.row[1] == s->device_id || (k > 0 && part.row[1] <= (part.row - ROW_BYTES)[1])) {
            return N3_ERR_BUNDLE;
        }
        if (part.row[0] == KIND_VIEW) {
            status = survey_view(s, &part, cores);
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

/* An output that decides by what each of its classes is worth (16n). */
static int has_outcome(const shape_t *s, uint8_t output)
{
    return (s->weighs[output >> 3] >> (output & 7u)) & 1u;
}

/* bundle.md, 17: a press for an output that decides ("wrong" among two classes, or among any where a reward says which of the
 * others is best, or a class its reader has); a target
 * or a side for one that acts, naming no class; a side only with a side step, and one side source an output; none later
 * than its reader keeps moments for (one that acts keeps none). */
static int feedback_fits(const shape_t *s, uint8_t f, const n3_reader_t *reader)
{
    const uint8_t *tail = feedback_tail(s, f);
    const uint8_t named = tail[1], kind = tail[2], classes = reader->receiver.n_classes;
    uint8_t g;
    if (tail[3] > reader->moments) {
        return 0;
    }
    if (!learns_as(reader, N3_LEARN_ACTS)) {
        return kind == N3_FEEDBACK_PRESS && (named == 0 ? classes == 2 || has_outcome(s, tail[0]) : named <= classes);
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

/* bundle.md, 19: a reward judges an output of the device that acts, by its side step, or one that decides, by 16n. */
static int check_judged(const shape_t *s, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    uint8_t count, k;
    int status = n3_dev_rewards_open(&c, &count, bundle, len);
    for (k = 0; status == N3_OK && k < s->n_rewards; k++) {
        n3_reward_entry_t entry;
        n3_reader_t reader;
        status = n3_dev_reward_next(&c, &entry);
        if (status == N3_OK) {
            status = decider(s, bundle, len, entry.output, &reader);
        }
        if (status == N3_OK && (n3_dev_is_outcome(&entry) ? !n3_outcome_fits(&reader)
                                                          : !learns_as(&reader, N3_LEARN_ACTS) || reader.act.side_step == 0)) {
            return N3_ERR_BUNDLE;
        }
    }
    return status;
}

/* Every output is decided by one reader, and every feedback source and reward fits the reader of its output. */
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
    return check_judged(s, bundle, len);
}

/* bundle.md, 19: its output and what it reads are the device's, each reading once. */
static int reward_fits(const shape_t *s, const n3_reward_entry_t *entry)
{
    uint8_t j, k;
    if (entry->output >= s->n_outputs) {
        return 0;
    }
    for (k = 0; k < entry->n_reads; k++) {
        if (entry->reads[k] >= s->n_inputs ||
            input_spec(s->names, s->n_inputs, entry->reads[k]).kind != N3_DEVICE_INPUT_READING) {
            return 0;
        }
        for (j = 0; j < k; j++) {
            if (entry->reads[j] == entry->reads[k]) {
                return 0;
            }
        }
    }
    return 1;
}

static uint8_t sources_of(const shape_t *s, uint8_t output)
{
    uint8_t f, sources = 0;
    for (f = 0; f < s->n_feedback; f++) {
        sources = (uint8_t)(sources + (feedback_tail(s, f)[0] == output));
    }
    return sources;
}

/* The bytes a reward keeps, once what it states of itself is checked. */
static int reward_bytes(const shape_t *s, const uint8_t *bundle, size_t len, const n3_reward_entry_t *entry,
                        const n3_cores_t *cores, size_t *bytes)
{
    n3_reader_t reader;
    int status;
    if (!n3_dev_is_outcome(entry)) {
        return n3_dev_critic_bytes(entry, cores, bytes);
    }
    status = n3_dev_outcome_check(entry, sources_of(s, entry->output));
    if (status == N3_OK) {
        status = decider(s, bundle, len, entry->output, &reader);
    }
    if (status == N3_OK) {
        *bytes = n3_dev_outcome_bytes(&reader);
    }
    return status;
}

static int survey_rewards(shape_t *s, const uint8_t *bundle, size_t len, const n3_cores_t *cores)
{
    n3_cursor_t c;
    uint8_t k;
    int status;
    n3_dev_checking(&s->at, N3_AT_REWARD, N3_NO_PART, s->device_at);
    status = n3_dev_rewards_open(&c, &s->n_rewards, bundle, len);
    for (k = 0; status == N3_OK && k < s->n_rewards; k++) {
        n3_reward_entry_t entry;
        size_t bytes;
        n3_dev_checking(&s->at, N3_AT_REWARD, k, (size_t)(c.data - bundle) + c.at);
        status = n3_dev_reward_next(&c, &entry);
        if (status == N3_OK && (!reward_fits(s, &entry) || n3_dev_reward_clashes(&entry, k, bundle, len))) {
            return N3_ERR_BUNDLE;
        }
        if (status == N3_OK) {
            status = reward_bytes(s, bundle, len, &entry, cores, &bytes);
        }
        if (status != N3_OK) {
            return status;
        }
        if (n3_dev_is_outcome(&entry)) {
            s->weighs[entry.output >> 3] |= (uint8_t)(1u << (entry.output & 7u));
        }
        s->n_acts = (uint16_t)(s->n_acts + entry.n_acts);
        s->most_reads = entry.n_reads > s->most_reads ? entry.n_reads : s->most_reads;
        s->most_done = entry.n_acts > s->most_done ? entry.n_acts : s->most_done;
    }
    return status == N3_OK && s->n_rewards > 0 && c.at != c.len ? N3_ERR_BUNDLE : status;
}

/* Everything the bundle must satisfy to open, and what the layout needs of it; nothing is written but `s`. */
static int survey(shape_t *s, const uint8_t *bundle, size_t len, const n3_cores_t *cores)
{
    int status;
    n3_dev_checking(&s->at, N3_AT_HEAD, N3_NO_PART, 0);
    status = read_device_section(s, bundle, len);
    if (status == N3_OK) {
        status = survey_parts(s, bundle, len, cores);
    }
    if (status == N3_OK) {
        status = survey_rewards(s, bundle, len, cores);
    }
    if (status == N3_OK) {
        count_remote(s);
        n3_dev_checking(&s->at, N3_AT_WIRING, N3_NO_PART, s->device_at);
        status = check_wiring(s, bundle, len);
    }
    if (status == N3_OK && s->commissioning > 0) {
        n3_dev_checking(&s->at, N3_AT_HEALTH, N3_NO_PART, s->device_at);
        status = n3_health_check(s->n_views, s->senders, s->view_inputs, s->units, s->day_ticks, s->commissioning,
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
 * an input, one a reward, and the device's own. */
static void take_struct(n3_device_t *d, cursor_t *c, const shape_t *s)
{
    (void)take(c, 1, sizeof *d);
#ifdef N3_DEVICE_GUARDS
    {
        const size_t first = c->at - N3_GUARD_BYTES;
        size_t *guards;
        c->guards_max = 62u + 4u * (size_t)s->n_parts + s->n_inputs + s->n_rewards;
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
    d->views = take(c, s->n_views, sizeof *d->views);
    d->view_states = take(c, s->n_views, sizeof *d->view_states);
    d->samplers = take(c, s->n_views, sizeof *d->samplers);
    d->view_hosts = take(c, s->n_views, sizeof *d->view_hosts);
    d->readers = take(c, s->n_readers, sizeof *d->readers);
    d->reader_states = take(c, s->n_readers, sizeof *d->reader_states);
    d->reader_hosts = take(c, s->n_readers, sizeof *d->reader_hosts);
    d->acting = take(c, s->n_acting, sizeof *d->acting);
    d->examples = take(c, s->n_examples, sizeof *d->examples);
    d->rows = take(c, s->n_acting, sizeof *d->rows);
    d->inputs = take(c, s->n_inputs, sizeof *d->inputs);
    d->outputs = take(c, s->n_outputs, sizeof *d->outputs);
    d->feedback = take(c, s->n_feedback, sizeof *d->feedback);
}

static void take_view_memory(n3_device_t *d, cursor_t *c, uint8_t n, const n3_view_t *view, uint8_t input,
                             uint8_t part)
{
    n3_device_view_t host;
    host.state_bytes = n3_view_state_bytes(view);
    host.state_mem = take(c, host.state_bytes, 1);
    host.input = input;
    host.part = part;
    if (c->block != NULL) {
        d->view_hosts[n] = host;
    }
}

static void take_reader_memory(n3_device_t *d, cursor_t *c, const shape_t *s, uint8_t r, const n3_reader_t *reader,
                               n3_device_reader_t host)
{
    host.state_bytes = n3_reader_bytes_hearing(reader, s->listened);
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

/* Each part's own memory, in the order of the rows; its place among the views or the readers. */
static int take_part_memory(n3_device_t *d, cursor_t *c, const shape_t *s, const uint8_t *bundle, size_t len,
                            const n3_cores_t *cores)
{
    uint8_t k, views = 0, readers = 0, examples = 0, acting = 0;
    for (k = 0; k < s->n_parts; k++) {
        part_t part;
        int status = part_at(s, bundle, len, k, &part);
        if (status == N3_OK && part.row[0] == KIND_VIEW) {
            n3_view_t view;
            n3_sampler_t sampler;
            status = view_part_open(s, &part, cores, &view, &sampler);
            if (status == N3_OK) {
                take_view_memory(d, c, views++, &view, part.row[2], k);
            }
        } else if (status == N3_OK) {
            n3_reader_t reader;
            status = reader_part_open(s, &part, &reader);
            if (status == N3_OK) {
                n3_device_reader_t host;
                memset(&host, 0, sizeof host);
                host.part = k;
                host.kept = learns_as(&reader, N3_LEARN_EXAMPLES) ? examples++ : NOT_KEPT;
                host.acting = learns_as(&reader, N3_LEARN_ACTS) ? acting++ : NOT_KEPT;
                take_reader_memory(d, c, s, readers++, &reader, host);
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
    (void)n3_health_sizes(s->n_views, s->view_inputs, s->units, &max_units, &max_others);
    return n3_health_work_bytes_at(max_units, max_others, s->n_views);
}

static size_t health_memory(const shape_t *s)
{
    return n3_health_bytes(s->n_views, s->view_inputs, s->units, s->commissioning, s->mute);
}

/* What the parts share: a refit's scratch, health, a view's scratch and the Rhythm Machine. */
static void take_shared_memory(n3_device_t *d, cursor_t *c, const shape_t *s)
{
    d->work_mem = take(c, n3_refit_work_bytes(s->refit_d, s->refit_classes), 1);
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
    d->remote_ids = take(c, s->n_remote, 1);
    d->inbox_len = take(c, waiting, 1);
    d->inbox = take(c, waiting, N3_RADIO_FRAME_BYTES);
    b->heard = take(c, slots + waiting, sizeof *b->heard);
    b->heard_len = take(c, slots + waiting, sizeof *b->heard_len);
    b->sent = take(c, slots, sizeof *b->sent);
    b->frames = take(c, slots, sizeof *b->frames);
    b->frame_len = take(c, slots, sizeof *b->frame_len);
    b->codes = take(c, s->n_views, sizeof *b->codes);
    b->nows = take(c, s->n_views, sizeof *b->nows);
    b->own = take(c, s->n_views, sizeof *b->own);
    b->cards = take(c, s->n_parts, N3_CARD_BYTES);
    b->views = take(c, s->n_views, sizeof *b->views);
    b->readers = take(c, s->n_readers, sizeof *b->readers);
    b->view_sender = take(c, s->n_views, 1);
    b->reader_sender = take(c, s->n_readers, 1);
    b->view_status = take(c, s->n_views, sizeof *b->view_status);
    b->reader_status = take(c, s->n_readers, sizeof *b->reader_status);
    b->readings = take(c, s->n_inputs, sizeof *b->readings);
    b->decisions = take(c, s->n_outputs, 1);
    b->feedback = take(c, s->n_feedback, 1);
    b->acting_feedback = take(c, s->n_feedback, 1);
    b->words = take(c, s->n_feedback, sizeof *b->words);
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
            input->look.every = (uint16_t)(spec.between + 1u);
            input->shape[0] = spec.height;
            input->shape[1] = spec.width;
            input->shape[2] = spec.channels;
            input->bytes = bytes;
            input->frame = bytes != 0 ? frame : NULL;
        }
    }
}

/* Each reward, with the memory of its critic, its acts, and what a tick tells and reports of them. */
static int take_rewards(n3_device_t *d, cursor_t *c, const shape_t *s, const uint8_t *bundle, size_t len,
                        const n3_cores_t *cores)
{
    n3_cursor_t at;
    uint8_t count, k, a;
    uint16_t acts = 0;
    int status = n3_dev_rewards_open(&at, &count, bundle, len);
    d->rewards = take(c, s->n_rewards, sizeof *d->rewards);
    d->acts = take(c, s->n_acts, sizeof *d->acts);
    d->buffers.judged = take(c, s->n_rewards, sizeof *d->buffers.judged);
    d->buffers.told_reads = take(c, s->most_reads, sizeof *d->buffers.told_reads);
    d->buffers.told_done = take(c, s->most_done, 1);
    d->buffers.told_toward = take(c, s->most_done, 1);
    for (k = 0; status == N3_OK && k < s->n_rewards; k++) {
        n3_reward_entry_t entry;
        size_t bytes = 0;
        uint8_t *memory;
        status = n3_dev_reward_next(&at, &entry);
        if (status == N3_OK) {
            status = reward_bytes(s, bundle, len, &entry, cores, &bytes);
        }
        if (status != N3_OK) {
            return status;
        }
        memory = take(c, bytes, 1);
        if (c->block != NULL) {
            d->rewards[k].memory = memory;
            d->rewards[k].memory_bytes = bytes;
            d->rewards[k].first_act = acts;
            for (a = 0; a < entry.n_acts; a++) {
                d->acts[acts + a].name = entry.acts + (size_t)a * N3_DEVICE_NAME_BYTES;
            }
        }
        acts = (uint16_t)(acts + entry.n_acts);
    }
    return status;
}

/* Every region of the device, in order, each pointer of `d` set to its own. Measuring (no block), `d` is a scratch
 * struct and only the cursor's sizes count. */
static int arrange(n3_device_t *d, cursor_t *c, const shape_t *s, const uint8_t *bundle, size_t len,
                   const n3_cores_t *cores)
{
    int status;
    take_struct(d, c, s);
    take_records(d, c, s);
    status = take_part_memory(d, c, s, bundle, len, cores);
    if (status != N3_OK) {
        return status;
    }
    take_shared_memory(d, c, s);
    take_buffers(d, c, s);
    take_inputs(d, c, s);
    status = take_rewards(d, c, s, bundle, len, cores);
    if (status != N3_OK) {
        return status;
    }
    return c->overflow ? N3_ERR_UNSUPPORTED : N3_OK;
}

/* --- opening: the device written into the block ------------------------------------------------------------------ */

/* The device input group `g` hears through its view, or -1: its senders are not on the device. */
int n3_dev_heard_input(const n3_device_t *d, const n3_receiver_t *r, uint8_t g)
{
    int input = -1;
    uint8_t s, j;
    for (s = 0; s < r->n_senders; s++) {
        n3_sender_t sender;
        if (n3_receiver_sender(r, s, &sender) != N3_OK || sender.group != g) {
            continue;
        }
        for (j = 0; j < d->n_views; j++) {
            if (d->views[j].sender_id == sender.id) {
                input = d->view_hosts[j].input;
            }
        }
    }
    return input;
}

/* The gate's inputs (16l): groups that hear one device input share the first such group's number, and any other group
 * is an input of its own. Group numbers, so a label fits its byte however many groups there are. */
void n3_dev_label_inputs(const n3_device_t *d, const n3_receiver_t *r, uint8_t *group_input)
{
    uint8_t first[N3_DEVICE_MAX_NAMES], g;
    memset(first, UINT8_MAX, sizeof first); /* past the last group */
    for (g = 0; g < r->n_groups; g++) {
        const int input = n3_dev_heard_input(d, r, g);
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
        n3_dev_label_inputs(d, &d->readers[k].receiver, acting->group_input);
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
    d->n_rewards = s->n_rewards;
    d->n_acts = s->n_acts;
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
        d->feedback[k].late = tail[3];
    }
}

/* The parts in the order of their rows, each from its PART section, opened in their places. */
static int open_parts(n3_device_t *d, const shape_t *s, const uint8_t *bundle, size_t len, const n3_cores_t *cores)
{
    uint8_t k;
    for (k = 0; k < s->n_parts; k++) {
        part_t part;
        int status = part_at(s, bundle, len, k, &part);
        if (status == N3_OK && part.row[0] == KIND_VIEW) {
            const uint8_t n = d->n_views++;
            status = view_part_open(s, &part, cores, &d->views[n], &d->samplers[n]);
            d->buffers.view_sender[n] = part.row[1];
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
    for (k = 0; k < d->n_views; k++) {
        const uint8_t part = d->view_hosts[k].part;
        d->rhythm_ids[part] = d->views[k].sender_id;
        d->rhythm_types[part] = d->views[k].sender_type;
        heard_at_rhythm(&quickest, d->views[k].heartbeat_ticks, d->views[k].period_tenths, part);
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
#endif

/* Each part's state, started over the memory the layout gave it, at its own sizes. */
static int start_states(n3_device_t *d, const shape_t *s)
{
    uint8_t k;
    for (k = 0; k < d->n_views; k++) {
        const int status = n3_view_start(&d->views[k], &d->view_states[k], d->view_hosts[k].state_mem,
                                         d->view_hosts[k].state_bytes);
        if (status != N3_OK) {
            return status;
        }
    }
    for (k = 0; k < d->n_readers; k++) {
        const int status = n3_reader_start_hearing(&d->readers[k], &d->reader_states[k], d->reader_hosts[k].state_mem,
                                                   d->reader_hosts[k].state_bytes, s->listened);
        if (status != N3_OK) {
            return status;
        }
    }
    return N3_OK;
}

/* The statistics of each reader of examples, and each reader that acts's rows, empty over the memory the layout gives them. */
static int start_statistics(n3_device_t *d)
{
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        const n3_device_reader_t *host = &d->reader_hosts[k];
        int status = N3_OK;
        if (host->kept != NOT_KEPT) {
            status = n3_examples_start(&d->readers[k], &d->examples[host->kept], host->statistics,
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
    status = n3_health_start(&d->health, d->health_mem, health_memory(s), s->n_views, s->senders, s->view_inputs,
                             s->units, s->day_ticks, s->commissioning, s->mute);
    return status != N3_OK ? status
                           : n3_health_work_start(d->health_work, &d->health, d->health_work_mem,
                                                  health_work_bytes(s));
}

static int start_rewards(n3_device_t *d, const uint8_t *bundle, size_t len, const n3_cores_t *cores)
{
    n3_cursor_t c;
    uint8_t count, k;
    int status = n3_dev_rewards_open(&c, &count, bundle, len);
    for (k = 0; status == N3_OK && k < d->n_rewards; k++) {
        n3_reward_entry_t entry;
        status = n3_dev_reward_next(&c, &entry);
        if (status == N3_OK && n3_dev_is_outcome(&entry)) {
            n3_dev_outcome_start(d, &d->rewards[k], &entry);
        } else if (status == N3_OK) {
            status = n3_dev_reward_start(&d->rewards[k], &entry, cores);
        }
    }
    return status;
}

static int build(n3_device_t *d, const shape_t *s, const uint8_t *bundle, size_t len, const n3_cores_t *cores)
{
    uint8_t digest[N3_DIGEST_BYTES];
    int status;
    place(d, s);
    place_remote(d, s);
    status = open_parts(d, s, bundle, len, cores);
    if (status == N3_OK) {
        status = start_rhythm(d);
    }
    if (status == N3_OK) {
        status = start_states(d, s);
    }
    if (status == N3_OK) {
        status = start_health(d, s);
    }
    if (status == N3_OK && s->refit_d > 0) {
        status = n3_refit_work_start(&d->work, s->refit_d, s->refit_classes, d->work_mem,
                                     n3_refit_work_bytes(s->refit_d, s->refit_classes));
    }
    if (status == N3_OK) {
        status = start_statistics(d);
    }
    if (status == N3_OK) {
        status = start_rewards(d, bundle, len, cores);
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
static int measure(const shape_t *s, const uint8_t *bundle, size_t len, const n3_cores_t *cores, size_t *bytes)
{
    n3_device_t scratch;
    cursor_t c;
    int status;
    memset(&c, 0, sizeof c);
    status = arrange(&scratch, &c, s, bundle, len, cores);
    if (status == N3_OK) {
        *bytes = c.at;
    }
    return status;
}

/* Every check n3_device_needs makes, and the block the bundle needs in `*bytes`; `s->at` is where a refusal stopped. */
static int needs(shape_t *s, const uint8_t *bundle, size_t len, const n3_cores_t *cores, size_t *bytes)
{
    int status;
    memset(s, 0, sizeof *s);
    n3_dev_checking(&s->at, N3_AT_CALL, N3_NO_PART, 0);
    if (bundle == NULL || cores == NULL || bytes == NULL) {
        return N3_ERR_ARGUMENT;
    }
    status = survey(s, bundle, len, cores);
    if (status != N3_OK) {
        return status;
    }
    n3_dev_checking(&s->at, N3_AT_MEMORY, N3_NO_PART, s->device_at);
    return measure(s, bundle, len, cores, bytes);
}

int n3_device_needs(const uint8_t *bundle, size_t len, const n3_cores_t *cores, size_t *bytes,
                    n3_refusal_t *refusal)
{
    shape_t shape;
    if (!n3_dev_refusal_sized(refusal)) {
        return N3_ERR_ARGUMENT;
    }
    return n3_dev_refused(refusal, needs(&shape, bundle, len, cores, bytes), &shape.at);
}

int n3_device_open(void *block, size_t block_bytes, const uint8_t *bundle, size_t len, const n3_cores_t *cores,
                   n3_device_t **device, n3_refusal_t *refusal)
{
    shape_t shape;
    cursor_t c;
    n3_device_t *d = block;
    n3_refusal_t call;
    size_t need = 0;
    int status;
    if (!n3_dev_refusal_sized(refusal)) {
        return N3_ERR_ARGUMENT;
    }
    n3_dev_checking(&call, N3_AT_CALL, N3_NO_PART, 0);
    if (block == NULL || device == NULL || !n3_aligned8(block)) {
        return n3_dev_refused(refusal, N3_ERR_ARGUMENT, &call);
    }
    status = needs(&shape, bundle, len, cores, &need);
    if (status != N3_OK) {
        return n3_dev_refused(refusal, status, &shape.at);
    }
    if (block_bytes < need) {
        return n3_dev_refused(refusal, N3_ERR_BUFFER, &call);
    }
    memset(block, 0, need);
    memset(&c, 0, sizeof c);
    c.block = block;
    status = arrange(d, &c, &shape, bundle, len, cores);
    if (status == N3_OK) {
        status = build(d, &shape, bundle, len, cores);
    }
    if (status != N3_OK) {
        return n3_dev_refused(refusal, status, &shape.at);
    }
#ifdef N3_DEVICE_GUARDS
    set_guards(d, &c);
#endif
    d->mark = N3_DEVICE_MARK;
    *device = d;
    return n3_dev_refused(refusal, N3_OK, &shape.at);
}
