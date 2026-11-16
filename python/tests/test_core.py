"""arithmetic.md sections 3-5: the integer core and its ports, against a literal reading of the spec and against float."""
import numpy as np
import pytest

from n3.core import ConvLayer, Core, float_ports, load_trunk, port_segments, quantise_core, real_ports, run_core, save_trunk
from tests.test_quant import spec_mbqm


def random_trunk(seed=0, kernel=(3, 3)):
    rng = np.random.default_rng(seed)
    kh, kw = kernel
    return [{"w": rng.normal(size=(kh, kw, 1, 12)) * np.sqrt(2 / (kh * kw)), "b": 0.1 * rng.normal(size=12)},
            {"w": rng.normal(size=(3, 3, 12, 24)) * np.sqrt(2 / 108), "b": 0.1 * rng.normal(size=24)}]


def smooth_images(n, seed=0, size=14):
    rng = np.random.default_rng(seed)
    coarse = rng.random((n, size // 2, size // 2))
    return np.rint(255 * np.repeat(np.repeat(coarse, 2, 1), 2, 2)).astype(np.uint8)


def tiny_core(seed=0):
    rng = np.random.default_rng(seed)

    def layer(ci, co, pool):
        return ConvLayer(weights=rng.integers(-127, 128, (co, 3, 3, ci)).astype(np.int8),
                         bias=rng.integers(-2000, 2000, co).astype(np.int32),
                         multiplier=rng.integers(2 ** 30, 2 ** 31, co).astype(np.int32),
                         shift=rng.integers(-9, -6, co).astype(np.int8), pool=pool, out_zero_point=-128)
    return Core(input_shape=(6, 6, 1), input_zero_point=-128, layers=(layer(1, 2, True), layer(2, 3, True)))


def spec_core(core, image):
    """Sections 3-5 with plain loops, for one image (h, w) of unsigned bytes."""
    x = [[[int(p) - 128] for p in row] for row in image]
    zp_in, wide = core.input_zero_point, []
    for layer in core.layers:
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
                                    acc += (x[yy][xj][k] - zp_in) * int(layer.weights[c, i, j, k])
                    v = layer.out_zero_point + spec_mbqm(acc, int(layer.multiplier[c]), int(layer.shift[c]))
                    out[y][xx][c] = min(max(v, layer.out_zero_point), 127)
        wide += [sum(out[y][xx][c] - layer.out_zero_point for y in range(h) for xx in range(w)) for c in range(co)]
        if layer.pool:
            out = [[[max(out[2 * y + a][2 * xx + b][c] for a in (0, 1) for b in (0, 1)) for c in range(co)]
                    for xx in range(w // 2)] for y in range(h // 2)]
        x, zp_in = out, layer.out_zero_point
    columnar = [v - zp_in for row in x for cell in row for v in cell]
    return columnar, wide


def test_run_core_is_the_spec_bit_for_bit():
    core = tiny_core()
    images = np.random.default_rng(1).integers(0, 256, (3, 6, 6)).astype(np.uint8)
    columnar, wide = run_core(core, images)
    for n, image in enumerate(images):
        expected_columnar, expected_wide = spec_core(core, image)
        assert columnar[n].tolist() == expected_columnar and wide[n].tolist() == expected_wide
    assert columnar.any() and (columnar < 255).any()      # neither dead nor saturated: the comparison means something


def test_the_imagery_template_has_216_columnar_and_36_wide_values():
    core, _ = quantise_core(random_trunk(), smooth_images(50))
    columnar, wide = run_core(core, smooth_images(4, seed=1))
    assert columnar.shape == (4, 216) and wide.shape == (4, 36)
    assert columnar.min() >= 0 and columnar.max() <= 255 and wide.min() >= 0 and wide.max() <= 196 * 255


def test_quantised_ports_follow_the_float_core():
    trunk, cal, test = random_trunk(), smooth_images(300), smooth_images(100, seed=2)
    core, scales = quantise_core(trunk, cal)
    f_col, f_wide = float_ports(trunk, test / 255.0)
    q_col, q_wide = real_ports(core, scales, *run_core(core, test))
    assert np.corrcoef(f_col.ravel(), q_col.ravel())[0, 1] > 0.995
    assert np.corrcoef(f_wide.ravel(), q_wide.ravel())[0, 1] > 0.999
    assert np.abs(f_col - q_col).mean() < 0.02 * f_col.max()


def test_weights_are_quantised_per_output_channel_into_127():
    trunk = random_trunk()
    trunk[1]["w"][..., 5] *= 1e-3                           # a nearly silent channel still uses its full range
    core, _ = quantise_core(trunk, smooth_images(50))
    for layer in core.layers:
        peak = np.abs(layer.weights.astype(int)).reshape(len(layer.weights), -1).max(1)
        assert (peak == 127).all() and layer.weights.dtype == np.int8 and layer.bias.dtype == np.int32


def test_a_non_square_kernel_keeps_the_input_size():
    core, _ = quantise_core(random_trunk(kernel=(3, 5)), smooth_images(20))
    assert run_core(core, smooth_images(2))[0].shape == (2, 216)


def test_port_segments_describe_units_and_their_largest_values():
    core, scales = quantise_core(random_trunk(), smooth_images(50))
    segments = port_segments(core, scales)
    assert [(n, top) for n, _, top in segments["columnar"]] == [(216, 255)]
    assert [(n, top) for n, _, top in segments["wide"]] == [(12, 196 * 255), (24, 49 * 255)]
    assert segments["columnar"][0][1] == scales[1] and [s for _, s, _ in segments["wide"]] == list(scales)


def test_run_core_rejects_the_wrong_input():
    core = tiny_core()
    with pytest.raises(ValueError):
        run_core(core, np.zeros((1, 5, 6), np.uint8))
    with pytest.raises(ValueError):
        run_core(core, np.zeros((1, 6, 6), np.float32))


def test_trunks_are_saved_as_plain_arrays(tmp_path):
    trunk = random_trunk()
    save_trunk(tmp_path / "core.npz", trunk)
    loaded = load_trunk(tmp_path / "core.npz")
    assert all(np.array_equal(a[k], b[k]) for a, b in zip(trunk, loaded) for k in ("w", "b"))
