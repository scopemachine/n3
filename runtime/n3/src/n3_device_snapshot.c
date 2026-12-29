/* What a device learnt, as a snapshot (arithmetic.md, 16i and 16k; decisions 67 and 69): written field by field and
 * sealed by a SHA-256, taken back whole or not at all. */

#include <string.h>

#include "n3_device.h"
#include "n3_internal.h"

#define NOT_KEPT N3_DEVICE_NO_SLOT
#define SNAPSHOT_MAGIC 0x6e73336eu /* "n3sn" */
#define SNAPSHOT_VERSION 2u
#define SNAPSHOT_FIRST 2u /* 1.0's: a device takes back every version since (16i) */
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

static int correcting_reader(const n3_device_t *d, uint8_t k)
{
    return d->readers[k].learns && d->readers[k].kind == N3_LEARN_STEPS;
}

/* What each class of its output is worth, where a reward says (16n), or NULL. */
static n3_outcome_t *outcome_of(const n3_device_t *d, uint8_t k)
{
    return d->reader_states[k].outcome;
}

static size_t readout_bytes(const n3_device_t *d, uint8_t k)
{
    const size_t f = d->readers[k].receiver.n_features, c = d->readers[k].receiver.n_classes;
    return acting_reader(d, k) ? 4u + 16u * f + 16u : 4u * (f * c + c + 2u * f) + 4u;
}

static size_t statistics_bytes(const n3_device_t *d, uint8_t k)
{
    if (d->reader_hosts[k].kept != NOT_KEPT) {
        return n3_examples_snapshot_bytes(&d->readers[k]);
    }
    if (correcting_reader(d, k)) {
        return sizeof d->reader_states[k].lessons + (outcome_of(d, k) != NULL ? n3_outcome_snapshot_bytes(&d->readers[k]) : 0u);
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

static size_t days_bytes(const n3_device_t *d)
{
    return N3_DEVICE_DAYS_HEAD + (size_t)n3_dev_health_views(d) * N3_DEVICE_DAYS_VIEW((size_t)d->commissioning);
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
    at[3] = a->look_input;
    at += 4;
    memcpy(at, d->reader_states[k].weights, 4u * f);
    memcpy(at + 4u * f, a->weights_fit, 4u * f);
    memcpy(at + 8u * f, &a->bias, 8u);
    memcpy(at + 8u * f + 8u, &a->bias_fit, 8u);
    memcpy(at + 8u * f + 16u, a->reference_mean, 4u * f);
    memcpy(at + 12u * f + 16u, a->reference_deviation, 4u * f);
    return at + 16u * f + 16u;
}

/* A look's input (16i): 0, or, for a look that runs with the reference set, one more than a group that is the first
 * to hear its input. */
static int look_input_valid(const n3_device_t *d, uint8_t k, const uint8_t *at)
{
    const n3_acting_t *a = &d->acting[d->reader_hosts[k].acting];
    const uint8_t g = (uint8_t)(at[3] - 1u);
    if (at[3] == 0) {
        return 1;
    }
    return at[1] == 1 && at[2] == 1 && g < d->readers[k].receiver.n_groups && n3_acting_first_group(a, g) == g;
}

/* An acting reader's block holds what 16l can give it: flags of 0 or 1, readouts and a reference within bounds. */
static int acting_valid(const n3_device_t *d, uint8_t k, const uint8_t *at)
{
    const size_t f = d->readers[k].receiver.n_features;
    int64_t b, b_fit;
    size_t j;
    if (at[0] > N3_PHASE_ACTING || at[1] > 1 || at[2] > 1 || !look_input_valid(d, k, at)) {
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

/* A readout of a reader that does not act: weights within 16e's W_MAX, or 16n's with a reward (any bias: 16f's refit may give one beyond it),
 * rebase means within the range of z, deviations within 0 and its double, whether rebasing started 0 or 1, three zeros. */
static int readout_valid(const n3_device_t *d, uint8_t k, const uint8_t *at)
{
    const size_t f = d->readers[k].receiver.n_features, c = d->readers[k].receiver.n_classes;
    const uint8_t *rebasing = at + 4u * (f * c + c + 2u * f);
    const int64_t most = outcome_of(d, k) != NULL ? N3_OUTCOME_W_MAX : W_LIMIT;
    size_t j;
    if (acting_reader(d, k)) {
        return acting_valid(d, k, at);
    }
    for (j = 0; j < f * c; j++) {
        if (!within(word_at(at, j), -most, most)) {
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
 * last tick and a teaching's or a look's sums start again (a look that ran starts again, restart_looks). */
static const uint8_t *get_acting(n3_device_t *d, uint8_t k, const uint8_t *at)
{
    const n3_reader_t *r = &d->readers[k];
    n3_acting_t *a = &d->acting[d->reader_hosts[k].acting];
    const size_t f = r->receiver.n_features;
    const int32_t value = a->value;
    (void)n3_acting_start(r, a, d->reader_hosts[k].acting_mem, d->reader_hosts[k].acting_bytes, NULL);
    /* the groups' inputs return to their device's, as at the open */
    n3_dev_label_inputs(d, &r->receiver, a->group_input);
    a->value = value;
    a->phase = at[0];
    a->reference_set = at[1];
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
    n3_reader_take_means(&d->readers[k], s);
    s->rebase_started = at[0];
    return at + 4;
}

static uint8_t *put_statistics(const n3_device_t *d, uint8_t k, uint8_t *at)
{
    if (d->reader_hosts[k].kept != NOT_KEPT) {
        return n3_examples_put(&d->examples[d->reader_hosts[k].kept], at);
    }
    if (correcting_reader(d, k)) {
        memcpy(at, &d->reader_states[k].lessons, sizeof d->reader_states[k].lessons);
        at += sizeof d->reader_states[k].lessons;
        return outcome_of(d, k) != NULL ? n3_outcome_put(&d->readers[k], outcome_of(d, k), at) : at;
    }
    return acting_reader(d, k) ? n3_rows_put(&d->rows[d->reader_hosts[k].acting], at) : at;
}

static int statistics_valid(const n3_device_t *d, uint8_t k, const uint8_t *at)
{
    if (d->reader_hosts[k].kept != NOT_KEPT) {
        return n3_examples_valid(&d->readers[k], at);
    }
    if (outcome_of(d, k) != NULL) {
        return n3_outcome_valid(&d->readers[k], at + sizeof d->reader_states[k].lessons);
    }
    return acting_reader(d, k) ? n3_rows_valid(&d->readers[k], at) : N3_OK;
}

static const uint8_t *get_statistics(n3_device_t *d, uint8_t k, const uint8_t *at)
{
    if (d->reader_hosts[k].kept != NOT_KEPT) {
        n3_examples_take(&d->readers[k], &d->examples[d->reader_hosts[k].kept], at);
    } else if (correcting_reader(d, k)) {
        memcpy(&d->reader_states[k].lessons, at, sizeof d->reader_states[k].lessons);
        if (outcome_of(d, k) != NULL) {
            n3_outcome_take(&d->readers[k], outcome_of(d, k), at + sizeof d->reader_states[k].lessons);
        }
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
    if (n3_dev_health_views(d) > 0) {
        n3_health_record(&d->health, at + N3_DEVICE_DAYS_HEAD);
    }
}

static int days_valid(const n3_device_t *d, const uint8_t *at)
{
    return at[0] == d->commissioning && at[1] == 0 && at[2] == 0 && at[3] == 0 &&
           (n3_dev_health_views(d) == 0 ||
            n3_health_record_valid(&d->health, at + N3_DEVICE_DAYS_HEAD, n3_rd32(at + 8)));
}

static void take_days(n3_device_t *d, const uint8_t *at)
{
    const uint32_t nights = n3_rd32(at + 8);
    n3_rhythm_resume(&d->rhythm, n3_rd32(at + 4), nights);
    if (n3_dev_health_views(d) > 0) {
        n3_health_take_record(&d->health, at + N3_DEVICE_DAYS_HEAD, nights);
        n3_dev_take_up_mutes(d);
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
    const int status = n3_dev_usable(device);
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
    out[7] = n3_dev_health_views(device);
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

/* That a snapshot arrived whole, as every version says it: the magic, the length it states, the digest. */
static int snapshot_whole(const uint8_t *in, size_t len)
{
    uint8_t digest[N3_DIGEST_BYTES];
    if (len < HEAD + N3_DIGEST_BYTES || n3_rd32(in) != SNAPSHOT_MAGIC || n3_rd32(in + 12) != len - N3_DIGEST_BYTES) {
        return 0;
    }
    n3_sha256(in, len - N3_DIGEST_BYTES, digest);
    return memcmp(digest, in + len - N3_DIGEST_BYTES, N3_DIGEST_BYTES) == 0;
}

/* The rest of its head as this device takes it: the scope and the length it makes, the readers and health's views. */
static int snapshot_fits(const n3_device_t *d, const uint8_t *in, size_t len)
{
    return in[5] <= N3_SNAPSHOT_LOCAL && len == snapshot_bytes(d, in[5]) && in[6] == d->n_readers &&
           in[7] == n3_dev_health_views(d);
}

/* Every check of 16i, and of 16k for a local one, before anything is taken; `checking` says what each looks at. */
static int snapshot_valid(const n3_device_t *d, const uint8_t *in, size_t len, n3_refusal_t *checking)
{
    const uint8_t *at = in + HEAD;
    uint8_t k;
    n3_dev_checking(checking, N3_AT_SEAL, N3_NO_PART, 0);
    if (!snapshot_whole(in, len)) {
        return N3_ERR_BUNDLE;
    }
    n3_dev_checking(checking, N3_AT_VERSION, N3_NO_PART, 4);
    if (in[4] < SNAPSHOT_FIRST || in[4] > SNAPSHOT_VERSION) {
        return N3_ERR_UNSUPPORTED;
    }
    n3_dev_checking(checking, N3_AT_FINGERPRINT, N3_NO_PART, 8);
    if (memcmp(in + 8, d->fingerprint, N3_DEVICE_FINGERPRINT) != 0) {
        return N3_ERR_BUNDLE;
    }
    n3_dev_checking(checking, N3_AT_SHAPE, N3_NO_PART, 5);
    if (!snapshot_fits(d, in, len)) {
        return N3_ERR_BUNDLE;
    }
    for (k = 0; k < d->n_readers; k++) {
        n3_dev_checking(checking, N3_AT_READER, d->reader_hosts[k].part, (size_t)(at - in));
        if (!readout_valid(d, k, at)) {
            return N3_ERR_BUNDLE;
        }
        at += readout_bytes(d, k);
        if (statistics_valid(d, k, at) != N3_OK) {
            return N3_ERR_BUNDLE;
        }
        at += statistics_bytes(d, k);
    }
    n3_dev_checking(checking, N3_AT_DAYS, N3_NO_PART, (size_t)(at - in));
    if (in[5] == N3_SNAPSHOT_LOCAL && (!days_valid(d, at) || !own_references_valid(d, at + days_bytes(d)))) {
        return N3_ERR_BUNDLE;
    }
    return N3_OK;
}

/* Whether `in` can be taken back by `d`, with nothing taken: `checking` says what was checked when it stopped. */
static int load_checked(const n3_device_t *d, const uint8_t *in, size_t len, n3_refusal_t *checking)
{
    const int status = n3_dev_usable(d);
    n3_dev_checking(checking, N3_AT_CALL, N3_NO_PART, 0);
    if (status != N3_OK) {
        return status;
    }
    if (in == NULL) {
        return N3_ERR_ARGUMENT;
    }
    return snapshot_valid(d, in, len, checking);
}

/* 16l, "Across restarts": a look that ran starts again, at the input it looked at, once the references are back. */
static void restart_looks(n3_device_t *d, const uint8_t *in)
{
    const uint8_t *at = in + HEAD;
    uint8_t k;
    for (k = 0; k < d->n_readers; k++) {
        if (acting_reader(d, k) && at[2] != 0) {
            n3_acting_t *a = &d->acting[d->reader_hosts[k].acting];
            if (at[3] == 0) {
                (void)n3_acting_reference(&d->readers[k], a);
            } else {
                (void)n3_acting_reference_input(&d->readers[k], a, (uint8_t)(at[3] - 1u));
            }
        }
        at += readout_bytes(d, k) + statistics_bytes(d, k);
    }
}

static int do_load(n3_device_t *device, const uint8_t *in, size_t len, n3_refusal_t *refusal)
{
    n3_refusal_t checking;
    const int status = load_checked(device, in, len, &checking);
    const uint8_t *at = in;
    uint8_t k;
    if (status != N3_OK) {
        return n3_dev_refused(refusal, status, &checking);
    }
    at += HEAD;
    for (k = 0; k < device->n_readers; k++) {
        at = get_statistics(device, k, get_readout(device, k, at));
    }
    if (in[5] == N3_SNAPSHOT_LOCAL) {
        take_days(device, at);
        take_own_references(device, at + days_bytes(device));
    }
    restart_looks(device, in);
    return n3_dev_refused(refusal, N3_OK, &checking);
}

int n3_device_snapshot(const n3_device_t *device, uint8_t scope, uint8_t *out, size_t len, size_t *written)
{
    return n3_dev_guarded(device, do_snapshot(device, scope, out, len, written));
}

int n3_device_load(n3_device_t *device, const uint8_t *in, size_t len, n3_refusal_t *refusal)
{
    if (!n3_dev_refusal_sized(refusal)) {
        return N3_ERR_ARGUMENT;
    }
    return n3_dev_guarded(device, do_load(device, in, len, refusal));
}
