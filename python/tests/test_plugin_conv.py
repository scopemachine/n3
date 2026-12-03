"""plugins/n3_conv/conv.md as a graph (decision 51): conv layers with fused ReLU, each optionally followed by 2 x 2
max pooling, built by ConvGraph and run on the `graph` plug-in; quantised from a float trunk against float."""
from dataclasses import replace

import numpy as np
import pytest

from n3.front import run_front
from n3.plugins.conv import (PORT_COLUMNAR, PORT_WIDE, ConvGraph, ConvLayer, ConvParams, float_ports, load_trunk,
                     port_segments, quantise, real_ports, save_trunk)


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
    params = tiny_params(seed)
    return ConvGraph(params, (1.0,) * len(params.layers)).make()[0]


# --- the front ---------------------------------------------------------------------------------------------------

def test_a_graph_front_runs_its_two_ports():
    front = tiny_front()
    assert (front.plugin.name, front.plugin.version) == ("graph", 1)
    columnar, wide = run_front(front, np.random.default_rng(1).integers(0, 256, (3, 6, 6)).astype(np.uint8))
    assert columnar.shape == (3, 3) and wide.shape == (3, 5)         # 3 x 3 x 2 pooled twice, then 2 + 3 wide sums
    assert columnar.any() and (columnar < 255).any()      # neither dead nor saturated


def test_the_imagery_template_has_216_columnar_and_36_wide_units():
    params, scales = quantise(random_trunk(), smooth_images(50))
    front = ConvGraph(params, scales).make()[0]
    columnar, wide = run_front(front, smooth_images(4, seed=1))
    assert columnar.shape == (4, 216) and wide.shape == (4, 36)
    assert columnar.min() >= 0 and columnar.max() <= 255 and wide.min() >= 0 and wide.max() <= 196 * 255


def test_a_non_square_kernel_keeps_the_input_size():
    params, scales = quantise(random_trunk(kernel=(3, 5)), smooth_images(20))
    front = ConvGraph(params, scales).make()[0]
    assert run_front(front, smooth_images(2))[0].shape == (2, 216)


def test_the_template_declares_its_two_ports():
    params, scales = quantise(random_trunk(), smooth_images(50))
    d = ConvGraph(params, scales).make()[0].declared
    assert d.input_shape == (14, 14, 1)
    assert [(p.port_id, p.units, p.largest) for p in d.ports] == [(PORT_COLUMNAR, 216, 255),
                                                                 (PORT_WIDE, 36, 196 * 255)]


# --- its export (host side) --------------------------------------------------------------------------------------

def test_quantised_ports_follow_the_float_front():
    trunk, cal, test = random_trunk(), smooth_images(300), smooth_images(100, seed=2)
    params, scales = quantise(trunk, cal)
    front = ConvGraph(params, scales).make()[0]
    f_col, f_wide = float_ports(trunk, test / 255.0)
    q_col, q_wide = real_ports(params, scales, *run_front(front, test))
    assert np.corrcoef(f_col.ravel(), q_col.ravel())[0, 1] > 0.995
    assert np.corrcoef(f_wide.ravel(), q_wide.ravel())[0, 1] > 0.999
    assert np.abs(f_col - q_col).mean() < 0.02 * f_col.max()


def test_weights_are_quantised_per_output_channel_into_127():
    trunk = random_trunk()
    trunk[1]["w"][..., 5] *= 1e-3                           # a nearly silent channel still uses its full range
    params, _ = quantise(trunk, smooth_images(50))
    for layer in params.layers:
        peak = np.abs(layer.weights.astype(int)).reshape(len(layer.weights), -1).max(1)
        assert (peak == 127).all() and layer.weights.dtype == np.int8 and layer.bias.dtype == np.int32


def test_an_adapted_front_keeps_the_scales_it_is_given():
    params, scales = quantise(random_trunk(), smooth_images(50))
    front = ConvGraph(params, scales).make()[0]
    adapted_params, kept = quantise(random_trunk(seed=1), smooth_images(1), act_scales=scales)
    assert kept == scales
    assert ConvGraph(adapted_params, kept).make()[0].declared == front.declared


def test_port_segments_describe_units_and_their_largest_values():
    params, scales = quantise(random_trunk(), smooth_images(50))
    segments = port_segments(params, scales)
    assert [(n, top) for n, _, top in segments["columnar"]] == [(216, 255)]
    assert [(n, top) for n, _, top in segments["wide"]] == [(12, 196 * 255), (24, 49 * 255)]
    assert segments["columnar"][0][1] == scales[1] and [s for _, s, _ in segments["wide"]] == list(scales)


def test_trunks_are_saved_as_plain_arrays(tmp_path):
    trunk = random_trunk()
    save_trunk(tmp_path / "trunk.npz", trunk)
    loaded = load_trunk(tmp_path / "trunk.npz")
    assert all(np.array_equal(a[k], b[k]) for a, b in zip(trunk, loaded) for k in ("w", "b"))
