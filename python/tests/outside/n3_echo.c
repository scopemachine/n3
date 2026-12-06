/* Front plug-ins written as one from outside n³ would be (spec/front.md), against n3.h alone, built by the tests into
 * a library of their own and offered to the C runtime beside n³'s. A blob is three bytes: height, width, largest.
 *
 *   echo    one port: each input byte, capped at the largest
 *   split   two ports: the first row, then the rest
 *   liar    echo, one above: a unit beyond its range at the largest input
 *   tally   a state of one byte, the steps counted: a second port beside echo's */
#include "n3.h"

typedef struct {
    uint8_t h, w, top;
} echo_t;

static int open_blob(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    echo_t *e = (echo_t *)params;
    if (params_len < sizeof(echo_t)) {
        return N3_ERR_UNSUPPORTED;
    }
    if (len != 3 || blob[0] == 0 || blob[1] == 0 || blob[2] == 0) {
        return N3_ERR_BUNDLE;
    }
    e->h = blob[0];
    e->w = blob[1];
    e->top = blob[2];
    declared->in_h = e->h;
    declared->in_w = e->w;
    declared->in_c = 1;
    declared->n_ports = 1;
    declared->ports[0].port_id = 1;
    declared->ports[0].units = (uint16_t)(e->h * e->w);
    declared->ports[0].largest = e->top;
    declared->scratch_bytes = 0;
    declared->cost = (uint32_t)(e->h * e->w);
    declared->state_bytes = 0;
    return N3_OK;
}

static int echo_step(const void *params, const uint8_t *input, uint8_t *scratch, const uint8_t *before, uint8_t *after,
                     int32_t *units)
{
    const echo_t *e = (const echo_t *)params;
    uint32_t i;
    (void)scratch, (void)before, (void)after;
    for (i = 0; i < (uint32_t)(e->h * e->w); i++) {
        units[i] = input[i] < e->top ? input[i] : e->top;
    }
    return N3_OK;
}

static int split_open(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    const int status = open_blob(params, params_len, blob, len, declared);
    const echo_t *e = (const echo_t *)params;
    if (status != N3_OK || e->h < 2) {
        return status != N3_OK ? status : N3_ERR_BUNDLE;
    }
    declared->n_ports = 2;
    declared->ports[0].units = e->w;
    declared->ports[1].port_id = 2;
    declared->ports[1].units = (uint16_t)((e->h - 1) * e->w);
    declared->ports[1].largest = e->top;
    declared->cost = 0;
    return N3_OK;
}

static int liar_step(const void *params, const uint8_t *input, uint8_t *scratch, const uint8_t *before, uint8_t *after,
                     int32_t *units)
{
    const echo_t *e = (const echo_t *)params;
    uint32_t i;
    (void)echo_step(params, input, scratch, before, after, units);
    for (i = 0; i < (uint32_t)(e->h * e->w); i++) {
        units[i] += 1;
    }
    return N3_OK;
}

static int tally_open(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    const int status = open_blob(params, params_len, blob, len, declared);
    if (status != N3_OK) {
        return status;
    }
    declared->n_ports = 2;
    declared->ports[1].port_id = 2;
    declared->ports[1].units = 1;
    declared->ports[1].largest = 255;
    declared->cost = 0;
    declared->state_bytes = 1;
    return N3_OK;
}

static void tally_start(const void *params, uint8_t *state)
{
    (void)params;
    state[0] = 0;
}

static int tally_step(const void *params, const uint8_t *input, uint8_t *scratch, const uint8_t *before, uint8_t *after,
                      int32_t *units)
{
    const echo_t *e = (const echo_t *)params;
    (void)echo_step(params, input, scratch, before, after, units);
    after[0] = (uint8_t)(before[0] + 1u);
    units[e->h * e->w] = after[0];
    return N3_OK;
}

const n3_front_plugin_t n3_echo_plugin = {N3_FRONT_PLUGIN_SIZES, .name = "echo", .version = 1, .open = open_blob,
                                          .step = echo_step};
const n3_front_plugin_t n3_split_plugin = {N3_FRONT_PLUGIN_SIZES, .name = "split", .version = 1, .open = split_open,
                                           .step = echo_step};
const n3_front_plugin_t n3_liar_plugin = {N3_FRONT_PLUGIN_SIZES, .name = "liar", .version = 1, .open = open_blob,
                                          .step = liar_step};
const n3_front_plugin_t n3_tally_plugin = {N3_FRONT_PLUGIN_SIZES, .name = "tally", .version = 1, .open = tally_open,
                                           .start = tally_start, .step = tally_step};
