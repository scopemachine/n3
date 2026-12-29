/* A device's rewards (bundle.md, 19; critics/reward.md; arithmetic.md, 16n): their section read, the critic of each, or the
 * worth of an output that decides, checked and started, what the firmware says was done and felt, and the judgement that opens
 * a tick. */

#include <string.h>

#include "n3_core.h"
#include "n3_device.h"
#include "n3_internal.h"

#define ENTRY_BYTES 76u
#define OWN_SETTINGS_BYTES 4u
/* An act's tally: how many times in its low half, at most what a critic is told; their directions' sum in its high. */
#define ONE_DONE 1u
#define ONE_TOWARD 65536u
#define DONE_MAX 255u
/* A would, in the word a call hands over: its class above, its amount, from 0, in the low 16 bits. */
#define WOULD_CLASS 65536
#define ROUNDED4(bytes) (((size_t)(bytes) + 3u) & ~(size_t)3u)

/* --- the REWARDS section ------------------------------------------------------------------------------------------- */

int n3_dev_rewards_open(n3_cursor_t *c, uint8_t *count, const uint8_t *bundle, size_t len)
{
    const int status = n3_open_section(c, bundle, len, N3_TAG_REWARDS);
    const uint8_t *head;
    *count = 0;
    if (status != N3_OK) {
        return status == N3_ERR_MISSING ? N3_OK : status;
    }
    head = n3_take(c, 4, 4);
    if (head == NULL || head[0] == 0 || head[1] != 0 || head[2] != 0 || head[3] != 0) {
        return N3_ERR_BUNDLE;
    }
    *count = head[0];
    return N3_OK;
}

static int zeros(const uint8_t *at, size_t n)
{
    while (n > 0 && at[n - 1u] == 0) {
        n--;
    }
    return n == 0;
}

static const uint8_t *act_name(const n3_reward_entry_t *e, uint8_t act)
{
    return e->acts + (size_t)act * N3_DEVICE_NAME_BYTES;
}

int n3_dev_is_outcome(const n3_reward_entry_t *e)
{
    return n3_dev_find_name(e->critic, 1, N3_DEVICE_NAME_BYTES, N3_OUTCOME) == 0;
}

int n3_dev_reward_next(n3_cursor_t *c, n3_reward_entry_t *e)
{
    const uint8_t *head = n3_take(c, ENTRY_BYTES, 4);
    uint8_t k;
    if (head == NULL) {
        return N3_ERR_BUNDLE;
    }
    e->name = head;
    e->critic = head + N3_DEVICE_NAME_BYTES;
    e->version = n3_rd16(head + 64);
    e->output = head[66];
    e->n_reads = head[67];
    e->n_acts = head[68];
    e->settings_bytes = n3_rd32(head + 72);
    e->reads = n3_take(c, ROUNDED4(e->n_reads), 4);
    e->acts = n3_take(c, (size_t)e->n_acts * N3_DEVICE_NAME_BYTES, 4);
    e->settings = n3_take(c, e->settings_bytes, 4);
    if (e->reads == NULL || e->acts == NULL || e->settings == NULL || !zeros(head + 69, 3) ||
        (e->n_acts == 0) != n3_dev_is_outcome(e) || (e->n_reads != 0 && n3_dev_is_outcome(e)) ||
        e->settings_bytes % 4u != 0 || !zeros(e->reads + e->n_reads, ROUNDED4(e->n_reads) - e->n_reads) ||
        !n3_dev_name_valid(e->name) || !n3_dev_name_valid(e->critic)) {
        return N3_ERR_BUNDLE;
    }
    for (k = 0; k < e->n_acts; k++) {
        if (!n3_dev_name_valid(act_name(e, k))) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

static int same_name(const uint8_t *a, const uint8_t *b)
{
    return memcmp(a, b, N3_DEVICE_NAME_BYTES) == 0;
}

/* Two rewards of one name, one output or an act in common; `itself`: one reward, whose own acts are held to each other. */
static int entries_clash(const n3_reward_entry_t *a, const n3_reward_entry_t *b, int itself)
{
    uint8_t j, k;
    if (!itself && (same_name(a->name, b->name) || a->output == b->output)) {
        return 1;
    }
    for (j = 0; j < a->n_acts; j++) {
        for (k = 0; k < (itself ? j : b->n_acts); k++) {
            if (same_name(act_name(a, j), act_name(b, k))) {
                return 1;
            }
        }
    }
    return 0;
}

int n3_dev_reward_clashes(const n3_reward_entry_t *e, uint8_t place, const uint8_t *bundle, size_t len)
{
    n3_cursor_t c;
    uint8_t count, k;
    (void)n3_dev_rewards_open(&c, &count, bundle, len);
    for (k = 0; k < place; k++) {
        n3_reward_entry_t other;
        if (n3_dev_reward_next(&c, &other) != N3_OK || entries_clash(e, &other, 0)) {
            return 1;
        }
    }
    return entries_clash(e, e, 1);
}

/* --- its critic: n³'s own, or one of the project's ----------------------------------------------------------------- */

/* The project's critic of that name and version, NULL for n³'s own; N3_ERR_UNSUPPORTED when it is neither. */
static int critic_of(const n3_reward_entry_t *e, const n3_cores_t *cores, const n3_critic_t **critic)
{
    uint8_t k;
    *critic = NULL;
    if (n3_dev_find_name(e->critic, 1, N3_DEVICE_NAME_BYTES, N3_REWARD) == 0) {
        return e->version == N3_REWARD_VERSION ? N3_OK : N3_ERR_UNSUPPORTED;
    }
    for (k = 0; k < cores->n_critics; k++) {
        if (cores->critics[k]->version == e->version &&
            n3_dev_find_name(e->critic, 1, N3_DEVICE_NAME_BYTES, cores->critics[k]->name) == 0) {
            *critic = cores->critics[k];
            return N3_OK;
        }
    }
    return N3_ERR_UNSUPPORTED;
}

/* bundle.md, 19: the horizon, the own effect and, when it is declared, a word of readings an act. */
static int own_settings(const n3_reward_entry_t *e, n3_reward_settings_t *settings)
{
    uint8_t k, declared;
    memset(settings, 0, sizeof *settings);
    if (e->settings_bytes < OWN_SETTINGS_BYTES || !zeros(e->settings + 2, 2)) {
        return N3_ERR_BUNDLE;
    }
    settings->readings = e->n_reads;
    settings->acts = e->n_acts;
    settings->horizon = e->settings[0];
    settings->own_effect = e->settings[1];
    declared = settings->own_effect == N3_REWARD_DECLARED ? e->n_acts : 0;
    if (e->settings_bytes != OWN_SETTINGS_BYTES + 4u * (size_t)declared) {
        return N3_ERR_BUNDLE;
    }
    if (declared > N3_REWARD_MAX_INPUTS) {
        return N3_ERR_UNSUPPORTED;
    }
    for (k = 0; k < declared; k++) {
        settings->declared[k] = n3_rd32(e->settings + OWN_SETTINGS_BYTES + 4u * (size_t)k);
    }
    return N3_OK;
}

int n3_dev_critic_bytes(const n3_reward_entry_t *e, const n3_cores_t *cores, size_t *bytes)
{
    const n3_critic_t *critic;
    int status = critic_of(e, cores, &critic);
    if (status == N3_OK && critic != NULL) {
        return n3_critic_open(critic, e->settings, e->settings_bytes, e->n_reads, e->n_acts, bytes);
    }
    if (status == N3_OK) {
        n3_reward_settings_t settings;
        status = own_settings(e, &settings);
        return status == N3_OK ? n3_reward_bytes(&settings, bytes) : status;
    }
    return status;
}

int n3_dev_outcome_check(const n3_reward_entry_t *e, uint8_t sources)
{
    uint8_t k;
    if (e->version != N3_OUTCOME_VERSION) {
        return N3_ERR_UNSUPPORTED;
    }
    if (e->settings_bytes != 4u + 4u * (size_t)sources || n3_rd32(e->settings) - 1u >= N3_OUTCOME_WINDOW_MAX) {
        return N3_ERR_BUNDLE;
    }
    for (k = 0; k < sources; k++) {
        if (n3_rd32(e->settings + 4u + 4u * (size_t)k) - 1u >= N3_OUTCOME_MAX) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

uint16_t n3_dev_outcome_weight(const n3_reward_entry_t *e, uint8_t source)
{
    return (uint16_t)n3_rd32(e->settings + 4u + 4u * (size_t)source);
}

#define OUTCOME_STRUCT_BYTES ((sizeof(n3_outcome_t) + 7u) & ~(size_t)7u)

size_t n3_dev_outcome_bytes(const n3_reader_t *reader)
{
    return OUTCOME_STRUCT_BYTES + n3_outcome_bytes(reader);
}

/* As the critic's own fields, which lie in the bundle. */
static void place_entry(n3_device_reward_t *r, const n3_reward_entry_t *e)
{
    r->name = e->name;
    r->reads = e->reads;
    r->settings = e->settings;
    r->settings_bytes = e->settings_bytes;
    r->output = e->output;
    r->n_reads = e->n_reads;
    r->n_acts = e->n_acts;
}

void n3_dev_outcome_start(n3_device_t *d, n3_device_reward_t *r, const n3_reward_entry_t *e)
{
    const uint8_t k = d->outputs[e->output].reader;
    uint8_t f, source = 0;
    place_entry(r, e);
    r->outcome = (n3_outcome_t *)(void *)r->memory;
    r->seen.chosen = N3_NO_DECISION;
    n3_outcome_start(&d->readers[k], &d->reader_states[k], r->outcome, r->memory + OUTCOME_STRUCT_BYTES, n3_rd32(e->settings));
    for (f = 0; f < d->n_feedback; f++) {
        if (d->feedback[f].output == e->output) {
            d->feedback[f].weight = n3_dev_outcome_weight(e, source++);
        }
    }
}

n3_device_reward_t *n3_dev_outcome_reward(const n3_device_t *d, int output)
{
    uint8_t k;
    for (k = 0; k < d->n_rewards; k++) {
        if (d->rewards[k].outcome != NULL && d->rewards[k].output == output) {
            return &d->rewards[k];
        }
    }
    return NULL;
}

int n3_dev_reward_start(n3_device_reward_t *r, const n3_reward_entry_t *e, const n3_cores_t *cores)
{
    n3_reward_settings_t settings;
    int status = critic_of(e, cores, &r->critic);
    place_entry(r, e);
    if (status == N3_OK && r->critic != NULL) {
        n3_critic_start(r->critic, r->settings, r->settings_bytes, r->memory);
        return N3_OK;
    }
    if (status == N3_OK) {
        status = own_settings(e, &settings);
    }
    return status == N3_OK ? n3_reward_start(r->memory, r->memory_bytes, &settings, &r->own) : status;
}

/* --- the tick (arithmetic.md, 16h) --------------------------------------------------------------------------------- */

static int32_t clamped(int32_t x, int32_t most)
{
    return x < -most ? -most : x > most ? most : x;
}

/* What was sensed at this tick, and done and felt since the last, which `skipped` ticks came after. */
static n3_told_t tell(n3_device_t *d, n3_device_reward_t *r, uint32_t skipped)
{
    const n3_device_buffers_t *b = &d->buffers;
    n3_told_t told;
    uint8_t k;
    for (k = 0; k < r->n_reads; k++) {
        b->told_reads[k] = clamped(b->readings[r->reads[k]], N3_REWARD_READING_MAX);
    }
    for (k = 0; k < r->n_acts; k++) {
        const uint32_t since = n3_tally_take(&d->acts[r->first_act + k].done);
        const uint32_t toward = since / ONE_TOWARD; /* its sign in the half's top bit */
        b->told_done[k] = (uint8_t)(since % ONE_TOWARD);
        b->told_toward[k] = (int8_t)(toward == 0 ? 0 : toward < ONE_TOWARD / 2u ? 1 : -1);
    }
    told.reads = b->told_reads;
    told.done = b->told_done;
    told.toward = b->told_toward;
    told.felt = clamped((int32_t)n3_tally_take(&r->felt), N3_REWARD_REWARD_MAX);
    told.skipped = skipped;
    told.n_reads = r->n_reads;
    told.n_acts = r->n_acts;
    return told;
}

/* 16n's steps at a tick: what was done and felt, what another class would have brought, and the moments whose window ended,
 * each weighed before and after where a watcher lent room. */
static void learn_outcome(n3_device_t *d, n3_device_reward_t *r, uint32_t skipped)
{
    const uint8_t k = d->outputs[r->output].reader;
    const n3_reader_t *reader = &d->readers[k];
    n3_reader_state_t *state = &d->reader_states[k];
    const int32_t felt = clamped((int32_t)n3_tally_take(&r->felt), N3_REWARD_REWARD_MAX);
    const n3_seen_reward_t none = {0, 0, 0, 0, N3_NO_DECISION, 0};
    const n3_open_moment_t *moment;
    int32_t said = 0, would;
    const int told = n3_handoff_take_value(&r->done, &said);
    const uint8_t done = (uint8_t)said;
    n3_outcome_lived(reader, state, told ? &done : NULL, felt, skipped);
    if (n3_handoff_take_value(&r->would, &would)) {
        (void)n3_outcome_would(reader, state, (uint8_t)(would / WOULD_CLASS), would % WOULD_CLASS - N3_OUTCOME_MAX);
    }
    r->seen = none;
    while ((moment = n3_outcome_due(r->outcome)) != NULL) {
        const n3_moment_t judged = {moment->input, moment->chosen, 0};
        int64_t *after = r->watched == NULL ? NULL : n3_dev_weigh(d, k, &judged, r->watched);
        n3_outcome_judge(reader, state, moment, &r->seen);
        if (after != NULL) {
            (void)n3_dev_weigh(d, k, &judged, after);
        }
    }
}

void n3_dev_judge(n3_device_t *d, uint32_t skipped)
{
    uint8_t w;
    for (w = 0; w < d->n_rewards; w++) {
        n3_device_reward_t *r = &d->rewards[w];
        n3_reward_report_t *report = &d->buffers.judged[w];
        const uint8_t k = d->outputs[r->output].reader, a = d->reader_hosts[k].acting;
        n3_told_t told;
        if (r->outcome != NULL) {
            learn_outcome(d, r, skipped);
            report->judged = r->seen.judged != 0;
            d->buffers.acting_outputs[r->output] |= report->judged ? N3_OUTPUT_JUDGED : 0;
            continue;
        }
        told = tell(d, r, skipped);
        if (r->critic != NULL) {
            report->side = (int8_t)n3_critic_judge(r->critic, r->settings, r->settings_bytes, r->memory, &told);
            report->judged = report->side != 0;
        } else {
            (void)n3_reward_step(r->own, told.reads, told.felt, told.done, told.toward, told.skipped, report);
        }
        if (report->side != 0 &&
            n3_acting_side(&d->readers[k], &d->reader_states[k], &d->acting[a], report->side) == 1) {
            d->buffers.acting_outputs[r->output] |= N3_OUTPUT_JUDGED;
        }
    }
}

/* --- the calls ------------------------------------------------------------------------------------------------------ */

static int is_name(const uint8_t *held, const char *asked)
{
    return n3_dev_find_name(held, 1, N3_DEVICE_NAME_BYTES, asked) == 0;
}

static int act_index(const n3_device_t *device, const char *name)
{
    const int status = n3_dev_usable(device);
    uint16_t k;
    for (k = 0; status == N3_OK && k < device->n_acts; k++) {
        if (is_name(device->acts[k].name, name)) {
            return k;
        }
    }
    return status == N3_OK ? N3_ERR_MISSING : status;
}

static int reward_index(const n3_device_t *device, const char *name)
{
    const int status = n3_dev_usable(device);
    uint8_t k;
    for (k = 0; status == N3_OK && k < device->n_rewards; k++) {
        if (is_name(device->rewards[k].name, name)) {
            return k;
        }
    }
    return status == N3_OK ? N3_ERR_MISSING : status;
}

static int do_did(n3_device_t *device, int act, int toward)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || act < 0 || act >= device->n_acts || toward < -1 || toward > 1) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    if (n3_tally_since(&device->acts[act].done) % ONE_TOWARD < DONE_MAX) {
        n3_tally_add(&device->acts[act].done, ONE_DONE + ONE_TOWARD * (uint32_t)toward);
    }
    return N3_OK;
}

static int do_reward(n3_device_t *device, int reward, int32_t felt)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || reward < 0 || reward >= device->n_rewards || felt < -N3_REWARD_REWARD_MAX ||
        felt > N3_REWARD_REWARD_MAX) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    n3_tally_add(&device->rewards[reward].felt, (uint32_t)felt);
    return N3_OK;
}

/* The reward of an output that decides, when `chosen` is one of its classes. */
static int outcome_call(const n3_device_t *device, int output, uint8_t chosen, n3_device_reward_t **reward)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK) {
        return status;
    }
    *reward = n3_dev_outcome_reward(device, output);
    return *reward != NULL && chosen < device->readers[device->outputs[output].reader].receiver.n_classes ? N3_OK
                                                                                                         : N3_ERR_ARGUMENT;
}

static int do_done(n3_device_t *device, int output, uint8_t done)
{
    n3_device_reward_t *reward;
    const int status = outcome_call(device, output, done == N3_NO_DECISION ? 0 : done, &reward);
    if (status == N3_OK) {
        n3_handoff_give_value(&reward->done, done);
    }
    return status;
}

static int do_would(n3_device_t *device, int output, uint8_t instead, int32_t amount)
{
    n3_device_reward_t *reward;
    const int status = outcome_call(device, output, instead, &reward);
    if (status != N3_OK || amount < -N3_OUTCOME_MAX || amount > N3_OUTCOME_MAX) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    n3_handoff_give_value(&reward->would, instead * WOULD_CLASS + amount + N3_OUTCOME_MAX);
    return N3_OK;
}

static int do_rewards(const n3_device_t *device, n3_device_rewards_t *rewards)
{
    const int status = n3_dev_usable(device);
    if (status != N3_OK || rewards == NULL) {
        return status != N3_OK ? status : N3_ERR_ARGUMENT;
    }
    rewards->n_rewards = device->n_rewards;
    rewards->rewards = device->buffers.judged;
    return N3_OK;
}

int n3_device_act_index(const n3_device_t *device, const char *name)
{
    return n3_dev_guarded(device, act_index(device, name));
}

int n3_device_reward_index(const n3_device_t *device, const char *name)
{
    return n3_dev_guarded(device, reward_index(device, name));
}

int n3_device_did(n3_device_t *device, int act, int toward)
{
    return n3_dev_guarded(device, do_did(device, act, toward));
}

int n3_device_reward(n3_device_t *device, int reward, int32_t felt)
{
    return n3_dev_guarded(device, do_reward(device, reward, felt));
}

int n3_device_done(n3_device_t *device, int output, uint8_t done)
{
    return n3_dev_guarded(device, do_done(device, output, done));
}

int n3_device_would(n3_device_t *device, int output, uint8_t instead, int32_t amount)
{
    return n3_dev_guarded(device, do_would(device, output, instead, amount));
}

int n3_device_rewards(const n3_device_t *device, n3_device_rewards_t *rewards)
{
    return n3_dev_guarded(device, do_rewards(device, rewards));
}
