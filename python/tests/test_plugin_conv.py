"""plugins/conv.md: the conv front, against a literal reading of its spec and against float."""
from dataclasses import replace

import numpy as np
import pytest

from n3.front import FrontPort, make_front, open_front, run_front
from n3.message import PORT_COLUMNAR, PORT_WIDE
from n3.plugins.conv import (CONV, ZERO_POINT, ConvLayer, ConvParams, float_ports, load_trunk, port_segments, quantise,
                             real_ports, save_trunk)
from tests.test_quant import spec_mbqm

INT32_MAX = 2 ** 31 - 1


def random_trunk(seed=0, kernel=(3, 3)):
    rng = np.random.default_rng(seed)
    kh, kw = kernel
    return [{"w": rng.normal(size=(kh, kw, 1, 12)) * np.sqrt(2 / (kh * kw)), "b": 0.1 * rng.normal(size=12)},
            {"w": rng.normal(size=(3, 3, 12, 24)) * np.sqrt(2 / 108), "b": 0.1 * rng.normal(size=24)}]


def smooth_images(n, seed=0, size=14):
    rng = np.random.default_rng(seed)
    coarse = rng.random((n, size // 2, size // 2))
    return np.rint(255 * np.repeat(np.repeat(coarse, 2, 1), 2, 2)).astype(np.uint8)


def random_layer(rng, ci, co, pool, kernel=(3, 3)):
    return ConvLayer(weights=rng.integers(-127, 128, (co,) + kernel + (ci,)).astype(np.int8),
                     bias=rng.integers(-2000, 2000, co).astype(np.int32),
                     multiplier=rng.integers(2 ** 30, 2 ** 31, co).astype(np.int32),
                     shift=rng.integers(-9, -6, co).astype(np.int8), pool=pool)


def tiny_params(seed=0):
    rng = np.random.default_rng(seed)
    return ConvParams(input_shape=(6, 6, 1), layers=(random_layer(rng, 1, 2, True), random_layer(rng, 2, 3, True)))


def tiny_front(seed=0):
    return make_front(CONV, tiny_params(seed))


def spec_conv(params, image):
    """Sections 2-4 with plain loops, for one image (h, w) of unsigned bytes."""
    x, wide = [[[int(p) - 128] for p in row] for row in image], []
    for layer in params.layers:
        co, kh, kw, ci = layer.weights.shape
        h, w = len(x), len(x[0])
        out = [[[0] * co for _ in range(w)] for _ in range(h)]
        for y in range(h):
            for xx in range(w):
                for c in range(co):
                    acc = int(layer.bias[c])
                    for i in range(kh):
                        for j in range(kw):
                            yy, xj = y + i - (kh - 1) // 2, xx + j - (kw - 1) // 2
                            if 0 <= yy < h and 0 <= xj < w:
                                for k in range(ci):
                                    acc += (x[yy][xj][k] - ZERO_POINT) * int(layer.weights[c, i, j, k])
                    v = ZERO_POINT + spec_mbqm(acc, int(layer.multiplier[c]), int(layer.shift[c]))
                    out[y][xx][c] = min(max(v, ZERO_POINT), 127)
        wide += [sum(out[y][xx][c] - ZERO_POINT for y in range(h) for xx in range(w)) for c in range(co)]
        if layer.pool:
            out = [[[max(out[2 * y + a][2 * xx + b][c] for a in (0, 1) for b in (0, 1)) for c in range(co)]
                    for xx in range(w // 2)] for y in range(h // 2)]
        x = out
    return [v - ZERO_POINT for row in x for cell in row for v in cell], wide


# --- its rule ----------------------------------------------------------------------------------------------------

def test_the_front_is_its_spec_bit_for_bit():
    front = tiny_front()
    images = np.random.default_rng(1).integers(0, 256, (3, 6, 6)).astype(np.uint8)
    columnar, wide = run_front(front, images)
    for n, image in enumerate(images):
        expected_columnar, expected_wide = spec_conv(front.params, image)
        assert columnar[n].tolist() == expected_columnar and wide[n].tolist() == expected_wide
    assert columnar.any() and (columnar < 255).any()      # neither dead nor saturated: the comparison means something


def test_the_imagery_template_has_216_columnar_and_36_wide_units():
    front, _ = quantise(random_trunk(), smooth_images(50))
    columnar, wide = run_front(front, smooth_images(4, seed=1))
    assert columnar.shape == (4, 216) and wide.shape == (4, 36)
    assert columnar.min() >= 0 and columnar.max() <= 255 and wide.min() >= 0 and wide.max() <= 196 * 255


def test_a_non_square_kernel_keeps_the_input_size():
    front, _ = quantise(random_trunk(kernel=(3, 5)), smooth_images(20))
    assert run_front(front, smooth_images(2))[0].shape == (2, 216)


# --- its declarations --------------------------------------------------------------------------------------------

def test_the_template_declares_its_two_ports_scratch_and_cost():
    front, _ = quantise(random_trunk(), smooth_images(50))
    d = front.declared
    assert (front.plugin.name, front.plugin.version) == ("conv", 1)
    assert d.input_shape == (14, 14, 1)
    assert d.ports == (FrontPort(PORT_COLUMNAR, 216, 255), FrontPort(PORT_WIDE, 36, 196 * 255))
    assert d.scratch_bytes == 14 * 14 * 12                    # the first map; the second fits beside its input
    assert d.cost == 14 * 14 * 12 * 9 + 7 * 7 * 24 * 9 * 12   # multiply-accumulates


def test_scratch_holds_each_layers_output_beside_its_input():
    rng = np.random.default_rng(0)
    params = ConvParams((8, 8, 1), (random_layer(rng, 1, 1, True), random_layer(rng, 1, 4, False),
                                    random_layer(rng, 4, 8, False)))
    # layer 1 writes at the top beside its pooled input (4 x 4 x 4 + 4 x 4 x 1); layer 2 at the bottom beside
    # layer 1's whole output (4 x 4 x 8 + 4 x 4 x 4)
    assert make_front(CONV, params).declared.scratch_bytes == 4 * 4 * 8 + 4 * 4 * 4


# --- its blob ----------------------------------------------------------------------------------------------------

def test_a_blob_reads_back_as_the_parameters_written():
    params = tiny_params()
    blob = CONV.write(params)
    back = CONV.read(blob)
    assert back.input_shape == params.input_shape and CONV.write(back) == blob
    assert all(np.array_equal(getattr(a, f), getattr(b, f)) and getattr(a, f).dtype == getattr(b, f).dtype
               for a, b in zip(params.layers, back.layers) for f in ("weights", "bias", "multiplier", "shift"))
    assert blob[:8] == bytes([2, 6, 6, 1, 0x80, 0, 0, 0])       # layers, h, w, channels, zero point -128, reserved
    assert len(blob) % 4 == 0


LAYER1 = 8                                                     # offset of the first layer's header in tiny's blob


@pytest.mark.parametrize("change", [
    lambda b: b[:-4],                                          # cut short
    lambda b: b + bytes(4),                                    # bytes after the last layer
    lambda b: bytes([0]) + b[1:],                              # no layer
    lambda b: b[:4] + bytes([0]) + b[5:],                      # input zero point 0
    lambda b: b[:5] + bytes([1]) + b[6:],                      # reserved not 0
    lambda b: b[:LAYER1 + 4] + bytes([2]) + b[LAYER1 + 5:],    # pool 2
    lambda b: b[:LAYER1 + 5] + bytes([0]) + b[LAYER1 + 6:],    # output zero point 0
])
def test_a_malformed_blob_is_refused(change):
    with pytest.raises(ValueError, match="conv"):
        open_front("conv", 1, change(CONV.write(tiny_params())))


def layer_changed(**fields):
    params = tiny_params()
    return replace(params, layers=(replace(params.layers[0], **fields),) + params.layers[1:])


@pytest.mark.parametrize("params", [
    layer_changed(weights=np.zeros((2, 2, 3, 1), np.int8)),                       # an even kernel
    layer_changed(weights=np.zeros((2, 3, 3, 2), np.int8)),                       # channels the input has not
    layer_changed(multiplier=np.array([-1, 2 ** 30], np.int32)),
    layer_changed(shift=np.array([31, 0], np.int8)),
    layer_changed(shift=np.array([-32, 0], np.int8)),
    ConvParams((1, 1, 1), (random_layer(np.random.default_rng(0), 1, 2, True),)),  # pooling a map away
    ConvParams((6, 6, 1), tuple(random_layer(np.random.default_rng(0), 1, 1, False) for _ in range(5))),  # five layers
])
def test_parameters_outside_the_rule_are_refused(params):
    with pytest.raises(ValueError, match="conv"):
        open_front("conv", 1, CONV.write(params))


def test_a_bias_that_could_overflow_the_accumulator_is_refused():
    """Section 2: a damaged or forged bias must not take the int32 sum out of range."""
    edge = INT32_MAX - 3 * 3 * 1 * 255 * 128
    open_front("conv", 1, CONV.write(layer_changed(bias=np.array([-edge, 0], np.int32))))     # just inside
    with pytest.raises(ValueError, match="int32"):
        open_front("conv", 1, CONV.write(layer_changed(bias=np.array([-edge - 1, 0], np.int32))))


# --- its export (host side) ------------------------------------------------------------------------------------

def test_quantised_ports_follow_the_float_front():
    trunk, cal, test = random_trunk(), smooth_images(300), smooth_images(100, seed=2)
    front, scales = quantise(trunk, cal)
    f_col, f_wide = float_ports(trunk, test / 255.0)
    q_col, q_wide = real_ports(front, scales, *run_front(front, test))
    assert np.corrcoef(f_col.ravel(), q_col.ravel())[0, 1] > 0.995
    assert np.corrcoef(f_wide.ravel(), q_wide.ravel())[0, 1] > 0.999
    assert np.abs(f_col - q_col).mean() < 0.02 * f_col.max()


def test_weights_are_quantised_per_output_channel_into_127():
    trunk = random_trunk()
    trunk[1]["w"][..., 5] *= 1e-3                           # a nearly silent channel still uses its full range
    front, _ = quantise(trunk, smooth_images(50))
    for layer in front.params.layers:
        peak = np.abs(layer.weights.astype(int)).reshape(len(layer.weights), -1).max(1)
        assert (peak == 127).all() and layer.weights.dtype == np.int8 and layer.bias.dtype == np.int32


def test_an_adapted_front_keeps_the_scales_it_is_given():
    front, scales = quantise(random_trunk(), smooth_images(50))
    adapted, kept = quantise(random_trunk(seed=1), smooth_images(1), act_scales=scales)
    assert kept == scales and adapted.declared == front.declared


def test_port_segments_describe_units_and_their_largest_values():
    front, scales = quantise(random_trunk(), smooth_images(50))
    segments = port_segments(front, scales)
    assert [(n, top) for n, _, top in segments["columnar"]] == [(216, 255)]
    assert [(n, top) for n, _, top in segments["wide"]] == [(12, 196 * 255), (24, 49 * 255)]
    assert segments["columnar"][0][1] == scales[1] and [s for _, s, _ in segments["wide"]] == list(scales)


def test_trunks_are_saved_as_plain_arrays(tmp_path):
    trunk = random_trunk()
    save_trunk(tmp_path / "trunk.npz", trunk)
    loaded = load_trunk(tmp_path / "trunk.npz")
    assert all(np.array_equal(a[k], b[k]) for a, b in zip(trunk, loaded) for k in ("w", "b"))
