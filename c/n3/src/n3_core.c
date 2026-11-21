/* The integer core (spec/arithmetic.md, sections 2-5): portable kernels. */
#include <limits.h>

#include "n3_internal.h"

#define TEMPLATE_IMAGERY 1
#define ZERO_POINT (-128)
#define ACT_MAX 255 /* 127 - ZERO_POINT: activations are kept as value minus zero point */

int32_t n3_mbqm(int32_t x, int32_t multiplier, int shift)
{
    const int left = shift > 0 ? shift : 0, right = shift > 0 ? 0 : -shift;
    int64_t a = (int64_t)x * ((int64_t)1 << left);
    int32_t high, mask, threshold;

    /* The export guarantees that `a` fits int32; saturating keeps a bundle that breaks the promise harmless. */
    a = a > INT32_MAX ? INT32_MAX : (a < INT32_MIN ? INT32_MIN : a);
    high = (a == INT32_MIN && multiplier == INT32_MIN) ? INT32_MAX
                                                       : (int32_t)((a * multiplier + ((int64_t)1 << 30)) >> 31);
    mask = (int32_t)(((int64_t)1 << right) - 1);
    threshold = (mask >> 1) + (high < 0 ? 1 : 0);
    return (high >> right) + ((high & mask) > threshold ? 1 : 0);
}

/* --- opening -------------------------------------------------------------------------------------------- */

int n3_bias_fits(int32_t bias, uint32_t terms, uint32_t largest_term)
{
    const int64_t magnitude = bias < 0 ? -(int64_t)bias : (int64_t)bias;
    return magnitude + (int64_t)terms * largest_term <= INT32_MAX;
}

static int open_layer(n3_layer_t *layer, n3_cursor_t *c, uint32_t channels)
{
    const uint8_t *head = n3_take(c, 8, 4);
    size_t i;

    if (head == NULL) {
        return N3_ERR_BUNDLE;
    }
    layer->kh = head[0];
    layer->kw = head[1];
    layer->ci = head[2];
    layer->co = head[3];
    layer->pool = head[4];
    if (layer->kh % 2 == 0 || layer->kw % 2 == 0 || layer->ci != channels || layer->co == 0 || layer->pool > 1) {
        return N3_ERR_BUNDLE;
    }
    if ((int8_t)head[5] != ZERO_POINT) {
        return N3_ERR_UNSUPPORTED;
    }
    layer->multiplier = (const int32_t *)(const void *)n3_take(c, 4u * layer->co, 4);
    layer->bias = (const int32_t *)(const void *)n3_take(c, 4u * layer->co, 4);
    layer->shift = (const int8_t *)n3_take(c, layer->co, 4);
    layer->weights = (const int8_t *)n3_take(c, (size_t)layer->co * layer->kh * layer->kw * layer->ci, 4);
    if (layer->multiplier == NULL || layer->bias == NULL || layer->shift == NULL || layer->weights == NULL) {
        return N3_ERR_BUNDLE;
    }
    for (i = 0; i < layer->co; i++) {
        if (layer->multiplier[i] < 0 || layer->shift[i] < -31 || layer->shift[i] > 30 || !n3_bias_fits(layer->bias[i], (uint32_t)layer->kh * layer->kw * layer->ci, 255 * 128)) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

/* Layers write alternately at the bottom and at the top of the scratch, so a layer's input (the pooled output
 * of the one before) and its output never overlap. This is the smallest scratch for which that holds. */
static uint32_t scratch_needed(const n3_core_t *core, const uint32_t *in_bytes)
{
    uint32_t need = core->layers[0].out_bytes;
    uint8_t i;
    for (i = 1; i < core->n_layers; i++) {
        const uint32_t pair = core->layers[i].out_bytes + ((i & 1) ? in_bytes[i] : core->layers[i - 1].out_bytes);
        need = pair > need ? pair : need;
    }
    return need;
}

int n3_core_open(n3_core_t *core, const uint8_t *bundle, size_t len, uint16_t tag)
{
    n3_cursor_t c;
    const uint8_t *head;
    uint32_t h, w, channels, wide = 0, in_bytes[N3_MAX_LAYERS];
    uint8_t i;
    int status = n3_open_section(&c, bundle, len, tag);

    if (status != N3_OK) {
        return status;
    }
    head = n3_take(&c, 8, 4);
    if (head == NULL || head[1] == 0 || head[2] == 0 || head[3] == 0 || head[4] == 0) {
        return N3_ERR_BUNDLE;
    }
    if (head[0] != TEMPLATE_IMAGERY || head[1] > N3_MAX_LAYERS || (int8_t)head[5] != ZERO_POINT) {
        return N3_ERR_UNSUPPORTED;
    }
    core->n_layers = head[1];
    core->in_h = head[2];
    core->in_w = head[3];
    core->in_c = head[4];
    h = core->in_h;
    w = core->in_w;
    channels = core->in_c;
    for (i = 0; i < core->n_layers; i++) {
        n3_layer_t *layer = &core->layers[i];
        status = open_layer(layer, &c, channels);
        if (status != N3_OK) {
            return status;
        }
        in_bytes[i] = h * w * channels;
        layer->out_bytes = h * w * layer->co;
        wide += layer->co;
        channels = layer->co;
        if (layer->pool) {
            h /= 2;
            w /= 2;
        }
        if (h == 0 || w == 0) {
            return N3_ERR_BUNDLE;
        }
    }
    if (h * w * channels > UINT16_MAX || wide > UINT16_MAX) {
        return N3_ERR_UNSUPPORTED;
    }
    core->columnar_units = (uint16_t)(h * w * channels);
    core->wide_units = (uint16_t)wide;
    core->scratch_bytes = scratch_needed(core, in_bytes);
    return N3_OK;
}

/* --- running -------------------------------------------------------------------------------------------- */

static int32_t imin(int32_t a, int32_t b) { return a < b ? a : b; }
static int32_t imax(int32_t a, int32_t b) { return a > b ? a : b; }

/* SAME convolution with fused ReLU; in and out hold values minus their zero point, row by row, channel last. */
static void conv_relu(const n3_layer_t *layer, const uint8_t *in, int32_t h, int32_t w, uint8_t *out, int32_t *wide)
{
    const int32_t kh = layer->kh, kw = layer->kw, ci = layer->ci, co = layer->co;
    const int32_t ph = (kh - 1) / 2, pw = (kw - 1) / 2;
    int32_t y, x, c, i, t;

    for (c = 0; c < co; c++) {
        wide[c] = 0;
    }
    for (y = 0; y < h; y++) {
        const int32_t i0 = imax(0, ph - y), i1 = imin(kh, h + ph - y);
        for (x = 0; x < w; x++) {
            const int32_t j0 = imax(0, pw - x), j1 = imin(kw, w + pw - x);
            const int32_t span = (j1 - j0) * ci;
            for (c = 0; c < co; c++) {
                const int8_t *kernel = layer->weights + (size_t)c * (size_t)(kh * kw * ci);
                int32_t acc = layer->bias[c], value;
                for (i = i0; i < i1; i++) {
                    const uint8_t *row = in + ((y + i - ph) * w + (x + j0 - pw)) * ci;
                    const int8_t *weights = kernel + (i * kw + j0) * ci;
                    for (t = 0; t < span; t++) {
                        acc += (int32_t)row[t] * weights[t];
                    }
                }
                value = imin(imax(n3_mbqm(acc, layer->multiplier[c], layer->shift[c]), 0), ACT_MAX);
                out[(y * w + x) * co + c] = (uint8_t)value;
                wide[c] += value;
            }
        }
    }
}

/* 2 x 2 max pooling in place: every value is read before its position is overwritten. */
static void max_pool(uint8_t *map, int32_t h, int32_t w, int32_t channels)
{
    int32_t y, x, c;
    for (y = 0; y < h / 2; y++) {
        for (x = 0; x < w / 2; x++) {
            const uint8_t *a = map + (2 * y * w + 2 * x) * channels, *b = a + w * channels;
            uint8_t *out = map + (y * (w / 2) + x) * channels;
            for (c = 0; c < channels; c++) {
                const uint8_t top = a[c] > a[c + channels] ? a[c] : a[c + channels];
                const uint8_t bottom = b[c] > b[c + channels] ? b[c] : b[c + channels];
                out[c] = top > bottom ? top : bottom;
            }
        }
    }
}

int n3_core_run(const n3_core_t *core, const uint8_t *input, uint8_t *scratch, size_t scratch_len,
                const uint8_t **columnar, int32_t *wide)
{
    const uint8_t *in = input;
    int32_t h = core->in_h, w = core->in_w;
    uint8_t i;

    if (scratch_len < core->scratch_bytes) {
        return N3_ERR_BUFFER;
    }
    for (i = 0; i < core->n_layers; i++) {
        const n3_layer_t *layer = &core->layers[i];
        uint8_t *out = scratch + ((i & 1) ? core->scratch_bytes - layer->out_bytes : 0);
        conv_relu(layer, in, h, w, out, wide);
        wide += layer->co;
        if (layer->pool) {
            max_pool(out, h, w, layer->co);
            h /= 2;
            w /= 2;
        }
        in = out;
    }
    *columnar = in;
    return N3_OK;
}
