/* The front plug-in `leaky-bank`, version 1 (spec/plugins/leaky-bank.md): leaky integrators of a scalar stream at
 * several time constants and the jitter around the fastest; the first front that keeps a state. Written against n3.h
 * alone. */
#include "n3_plugins.h"

#define MEANS_MIN 2
#define MEANS_MAX 16
#define JITTERS_MAX 4
#define SHIFT_MAX 16
#define FRAC 8                               /* x = b << 8 */
#define LARGEST (255u << FRAC)               /* the largest value of any unit */

typedef struct {
    uint8_t means, jitters;
    uint8_t shift[MEANS_MAX], jitter_shift[JITTERS_MAX];
} bank_t;

static uint32_t padded(uint32_t n)
{
    return (n + 3u) & ~3u;
}

/* The state (section 1): `started`, the means, the jitters, each int32 little-endian, read and written byte by byte. */
static int32_t get(const uint8_t *state, uint32_t index)
{
    const uint8_t *p = state + 4u * index;
    return (int32_t)((uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24);
}

static void put(uint8_t *state, uint32_t index, int32_t value)
{
    uint8_t *p = state + 4u * index;
    const uint32_t v = (uint32_t)value;
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

/* Section 4: K, J, two reserved bytes, the shifts, zero padding to 4. */
static int bank_open(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    bank_t *bank = (bank_t *)params;
    uint32_t i, shifts;

    if (params_len < sizeof(bank_t)) {
        return N3_ERR_UNSUPPORTED;
    }
    if (len < 4 || blob[0] < MEANS_MIN || blob[0] > MEANS_MAX || blob[1] > JITTERS_MAX || blob[2] != 0 || blob[3] != 0) {
        return N3_ERR_BUNDLE;
    }
    shifts = (uint32_t)blob[0] + blob[1];
    if (len != 4u + padded(shifts)) {
        return N3_ERR_BUNDLE;
    }
    for (i = 0; i < padded(shifts); i++) {
        if (i < shifts ? blob[4 + i] > SHIFT_MAX : blob[4 + i] != 0) {
            return N3_ERR_BUNDLE;
        }
    }
    bank->means = blob[0];
    bank->jitters = blob[1];
    for (i = 0; i < bank->means; i++) {
        bank->shift[i] = blob[4 + i];
    }
    for (i = 0; i < bank->jitters; i++) {
        bank->jitter_shift[i] = blob[4 + bank->means + i];
    }
    declared->in_h = declared->in_w = declared->in_c = 1;
    declared->n_ports = bank->jitters ? 3 : 2;
    declared->ports[0].port_id = N3_LEAKY_BANK_LEVEL;
    declared->ports[0].units = 1;
    declared->ports[1].port_id = N3_LEAKY_BANK_CHANGE;
    declared->ports[1].units = (uint16_t)(2u * (bank->means - 1u));
    declared->ports[2].port_id = N3_LEAKY_BANK_JITTER;
    declared->ports[2].units = bank->jitters;
    for (i = 0; i < declared->n_ports; i++) {
        declared->ports[i].largest = LARGEST;
    }
    declared->scratch_bytes = 0;
    declared->cost = shifts + 1u;
    declared->state_bytes = 4u * (1u + shifts);
    return N3_OK;
}

static void bank_start(const void *params, uint8_t *state)
{
    const bank_t *bank = (const bank_t *)params;
    uint32_t i;
    for (i = 0; i < 1u + bank->means + bank->jitters; i++) {
        put(state, i, 0);
    }
}

/* Section 1, one step; section 2, its units: the level, how far the fastest mean is above each slower one, then below
 * it, then the jitters. A step moves each value towards its target and never past it, so all stay in 0 to 65,280. */
static int bank_step(const void *params, const uint8_t *input, uint8_t *scratch, const uint8_t *before, uint8_t *after,
                     int32_t *units)
{
    const bank_t *bank = (const bank_t *)params;
    const int32_t x = (int32_t)input[0] << FRAC;
    const int started = get(before, 0) != 0;
    int32_t m[MEANS_MAX], d;
    uint32_t k, at = 1;

    (void)scratch;
    for (k = 0; k < bank->means; k++) {
        const int32_t mean = started ? get(before, 1 + k) : x;
        m[k] = mean + ((x - mean) >> bank->shift[k]);
        put(after, 1 + k, m[k]);
    }
    d = x > m[0] ? x - m[0] : m[0] - x;
    for (k = 0; k < bank->jitters; k++) {
        const int32_t jitter = started ? get(before, 1 + bank->means + k) : 0;
        const int32_t updated = jitter + ((d - jitter) >> bank->jitter_shift[k]);
        put(after, 1 + bank->means + k, updated);
        units[2u * (bank->means - 1u) + 1u + k] = updated;
    }
    put(after, 0, 1);
    units[0] = m[0];
    for (k = 1; k < bank->means; k++, at++) {
        units[at] = m[0] > m[k] ? m[0] - m[k] : 0;
        units[at + bank->means - 1u] = m[k] > m[0] ? m[k] - m[0] : 0;
    }
    return N3_OK;
}

const n3_front_plugin_t n3_leaky_bank_plugin = {"leaky-bank", 1, bank_open, bank_start, bank_step};
