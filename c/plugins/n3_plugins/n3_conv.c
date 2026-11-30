/* The front plug-in `conv`, version 1 (spec/plugins/conv.md): conv layers with fused ReLU, each optionally followed by
 * 2 x 2 max pooling; ports columnar and wide-field. Portable kernels, written against n3.h alone. */
#include "n3_plugins.h"

#define MAX_LAYERS 4
#define ZERO_POINT (-128)
#define ACT_MAX 255 /* 127 - ZERO_POINT: activations are kept as value minus zero point */
#define INT32_TOP 2147483647

typedef struct {
    uint8_t kh, kw, ci, co, pool;
    uint32_t in_bytes, out_bytes; /* its input (the pooled output before it) and its output before pooling */
    const int32_t *multiplier, *bias;
    const int8_t *shift, *weights;
} conv_layer_t;

typedef struct {
    uint8_t n_layers, in_h, in_w;
    uint16_t columnar_units;
    uint32_t scratch_bytes;
    conv_layer_t layers[MAX_LAYERS];
} conv_t;

typedef char conv_fits_a_front[sizeof(conv_t) <= N3_FRONT_PARAMS_BYTES ? 1 : -1];

typedef struct {
    const uint8_t *data;
    size_t len, at;
} reader_t;

/* The next n bytes and their padding to 4 (section 6), or NULL if the blob ends first. */
static const uint8_t *take(reader_t *r, size_t n)
{
    const size_t padded = (n + 3u) & ~(size_t)3u;
    const uint8_t *p = r->data + r->at;
    if (padded > r->len - r->at) {
        return NULL;
    }
    r->at += padded;
    return p;
}

/* --- opening -------------------------------------------------------------------------------------------- */

static int bias_fits(int32_t bias, uint32_t terms)
{
    const int64_t magnitude = bias < 0 ? -(int64_t)bias : (int64_t)bias;
    return magnitude + (int64_t)terms * ACT_MAX * 128 <= INT32_TOP;
}

static int open_layer(conv_layer_t *layer, reader_t *r, uint32_t channels)
{
    const uint8_t *head = take(r, 8);
    uint8_t c;

    if (head == NULL) {
        return N3_ERR_BUNDLE;
    }
    layer->kh = head[0];
    layer->kw = head[1];
    layer->ci = head[2];
    layer->co = head[3];
    layer->pool = head[4];
    if (layer->kh % 2 == 0 || layer->kw % 2 == 0 || layer->ci != channels || layer->co == 0 || layer->pool > 1 ||
        (int8_t)head[5] != ZERO_POINT || head[6] != 0 || head[7] != 0) {
        return N3_ERR_BUNDLE;
    }
    layer->multiplier = (const int32_t *)(const void *)take(r, 4u * layer->co);
    layer->bias = (const int32_t *)(const void *)take(r, 4u * layer->co);
    layer->shift = (const int8_t *)take(r, layer->co);
    layer->weights = (const int8_t *)take(r, (size_t)layer->co * layer->kh * layer->kw * layer->ci);
    if (layer->multiplier == NULL || layer->bias == NULL || layer->shift == NULL || layer->weights == NULL) {
        return N3_ERR_BUNDLE;
    }
    for (c = 0; c < layer->co; c++) {
        if (layer->multiplier[c] < 0 || layer->shift[c] < -31 || layer->shift[c] > 30 ||
            !bias_fits(layer->bias[c], (uint32_t)layer->kh * layer->kw * layer->ci)) {
            return N3_ERR_BUNDLE;
        }
    }
    return N3_OK;
}

/* Section 5: layers write in turn at the bottom and the top of the scratch, each beside its input. */
static uint32_t scratch_needed(const conv_t *conv)
{
    uint32_t need = conv->layers[0].out_bytes;
    uint8_t i;
    for (i = 1; i < conv->n_layers; i++) {
        const uint32_t beside = (i & 1) ? conv->layers[i].in_bytes : conv->layers[i - 1].out_bytes;
        const uint32_t pair = conv->layers[i].out_bytes + beside;
        need = pair > need ? pair : need;
    }
    return need;
}

static int conv_open(void *params, size_t params_len, const uint8_t *blob, size_t len, n3_front_declared_t *declared)
{
    conv_t *conv = (conv_t *)params;
    reader_t r;
    const uint8_t *head;
    uint32_t h, w, channels, wide = 0;
    uint64_t cost = 0;
    uint8_t i;

    if (params_len < sizeof(conv_t) || ((uintptr_t)blob & 3u) != 0) {
        return N3_ERR_UNSUPPORTED;
    }
    r.data = blob;
    r.len = len;
    r.at = 0;
    head = take(&r, 8);
    if (head == NULL || head[0] == 0 || head[0] > MAX_LAYERS || head[1] == 0 || head[2] == 0 || head[3] == 0 ||
        (int8_t)head[4] != ZERO_POINT || head[5] != 0 || head[6] != 0 || head[7] != 0) {
        return N3_ERR_BUNDLE;
    }
    conv->n_layers = head[0];
    conv->in_h = head[1];
    conv->in_w = head[2];
    h = head[1];
    w = head[2];
    channels = head[3];
    for (i = 0; i < conv->n_layers; i++) {
        conv_layer_t *layer = &conv->layers[i];
        const int status = open_layer(layer, &r, channels);
        if (status != N3_OK) {
            return status;
        }
        layer->in_bytes = h * w * channels;
        layer->out_bytes = h * w * layer->co;
        cost += (uint64_t)layer->out_bytes * layer->kh * layer->kw * layer->ci;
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
    if (r.at != len || h * w * channels > UINT16_MAX || cost > UINT32_MAX) {
        return N3_ERR_BUNDLE;
    }
    conv->columnar_units = (uint16_t)(h * w * channels);
    conv->scratch_bytes = scratch_needed(conv);
    declared->in_h = head[1];
    declared->in_w = head[2];
    declared->in_c = head[3];
    declared->n_ports = 2;
    declared->ports[0].port_id = N3_CONV_COLUMNAR;
    declared->ports[0].units = conv->columnar_units;
    declared->ports[0].largest = ACT_MAX;
    declared->ports[1].port_id = N3_CONV_WIDE;
    declared->ports[1].units = (uint16_t)wide;
    declared->ports[1].largest = (uint32_t)head[1] * head[2] * ACT_MAX; /* the first map is the largest */
    declared->scratch_bytes = conv->scratch_bytes;
    declared->cost = (uint32_t)cost;
    return N3_OK;
}

/* --- running -------------------------------------------------------------------------------------------- */

static int32_t imin(int32_t a, int32_t b) { return a < b ? a : b; }
static int32_t imax(int32_t a, int32_t b) { return a > b ? a : b; }

/* SAME convolution with fused ReLU; in and out hold values minus their zero point, row by row, channel last. */
static void conv_relu(const conv_layer_t *layer, const uint8_t *in, int32_t h, int32_t w, uint8_t *out, int32_t *wide)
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

/* The input bytes p are already values minus their zero point: (p - 128) - (-128). */
static int conv_step(const void *params, const uint8_t *input, uint8_t *scratch, const uint8_t *before, uint8_t *after,
                     int32_t *units)
{
    const conv_t *conv = (const conv_t *)params;
    const uint8_t *in = input;
    int32_t h = conv->in_h, w = conv->in_w, *wide = units + conv->columnar_units;
    uint16_t j;
    uint8_t i;

    (void)before, (void)after; /* conv keeps no state */
    for (i = 0; i < conv->n_layers; i++) {
        const conv_layer_t *layer = &conv->layers[i];
        uint8_t *out = scratch + ((i & 1) ? conv->scratch_bytes - layer->out_bytes : 0);
        conv_relu(layer, in, h, w, out, wide);
        wide += layer->co;
        if (layer->pool) {
            max_pool(out, h, w, layer->co);
            h /= 2;
            w /= 2;
        }
        in = out;
    }
    for (j = 0; j < conv->columnar_units; j++) {
        units[j] = in[j];
    }
    return N3_OK;
}

const n3_front_plugin_t n3_conv_plugin = {"conv", 1, conv_open, NULL, conv_step};
