"""The core: conv layers with fused ReLU and optional 2 × 2 max pooling, and its two ports.

  float_ports     the float core the experiments ran (the reference for accuracy)
  quantise_core   float core + calibration inputs -> the integer core of spec/arithmetic.md
  run_core        the integer core, bit-exact: unsigned bytes in, port units out

A float trunk is a list of {"w": (kh, kw, ci, co), "b": (co,)} per conv layer, as the experiments saved it.
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from n3.quant import INT32_MAX, INT32_MIN, mbqm, quantize_multiplier, round_half_away

TEMPLATE_IMAGERY = 1
INPUT_SCALE, INPUT_ZERO_POINT, ACT_ZERO_POINT, ACT_LEVELS = 1.0 / 255.0, -128, -128, 255
_LAYER_NAMES = ("conv1", "conv2")
_BATCH = 2000


@dataclass(frozen=True)
class ConvLayer:
    weights: np.ndarray        # int8 (co, kh, kw, ci)
    bias: np.ndarray           # int32 (co,)
    multiplier: np.ndarray     # int32 (co,)
    shift: np.ndarray          # int8 (co,)
    pool: bool
    out_zero_point: int = ACT_ZERO_POINT


@dataclass(frozen=True)
class Core:
    input_shape: tuple         # (height, width, channels)
    input_zero_point: int
    layers: tuple
    template: int = TEMPLATE_IMAGERY


# --- shared machinery ----------------------------------------------------------------------------------------

def _windows(x, kh, kw):
    """(n, h, w, c) -> (n, h, w, kh, kw, c): each position's SAME-padded neighbourhood; outside is 0."""
    ph, pw = (kh - 1) // 2, (kw - 1) // 2
    padded = np.pad(x, ((0, 0), (ph, kh - 1 - ph), (pw, kw - 1 - pw), (0, 0)))
    return sliding_window_view(padded, (kh, kw), axis=(1, 2)).transpose(0, 1, 2, 4, 5, 3)


def _max_pool(x):
    n, h, w, c = x.shape
    return x[:, :h - h % 2, :w - w % 2].reshape(n, h // 2, 2, w // 2, 2, c).max((2, 4))


def _batches(x):
    return (x[i:i + _BATCH] for i in range(0, len(x), _BATCH))


# --- the float core --------------------------------------------------------------------------------------------

def _float_maps(trunk, x, pools):
    """Per layer, the conv output after ReLU and before pooling, for inputs (n, h, w) in 0-1."""
    maps, x = [], np.asarray(x, np.float64)[..., None]
    for layer, pool in zip(trunk, pools):
        w = np.asarray(layer["w"], np.float64)
        x = np.maximum(np.tensordot(_windows(x, *w.shape[:2]), w, axes=3) + np.asarray(layer["b"], np.float64), 0.0)
        maps.append(x)
        x = _max_pool(x) if pool else x
    return maps, x


def float_ports(trunk, x, pools=(True, True)):
    """(columnar, wide-field) of the float core for inputs (n, h, w) in 0-1."""
    columnar, wide = [], []
    for batch in _batches(np.asarray(x)):
        maps, last = _float_maps(trunk, batch, pools)
        columnar.append(last.reshape(len(batch), -1))
        wide.append(np.concatenate([m.sum((1, 2)) for m in maps], 1))
    return np.concatenate(columnar), np.concatenate(wide)


def save_trunk(path, trunk):
    """A float trunk as plain arrays (no pickle), with the experiments' names."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, **{f"{name}_{k}": np.asarray(layer[k]) for name, layer in zip(_LAYER_NAMES, trunk) for k in ("w", "b")})


def load_trunk(path):
    with np.load(path, allow_pickle=False) as f:
        return [{k: f[f"{name}_{k}"] for k in ("w", "b")} for name in _LAYER_NAMES]


# --- from float to integer -----------------------------------------------------------------------------------------

def _activation_peaks(trunk, x_u8, pools, percentile):
    peaks = np.array([[np.percentile(m, percentile) for m in _float_maps(trunk, batch / 255.0, pools)[0]]
                      for batch in _batches(x_u8)])
    return peaks.max(0)


def _quantise_layer(layer, scale_in, scale_out, pool):
    w, b = np.asarray(layer["w"], np.float64), np.asarray(layer["b"], np.float64)
    peak = np.abs(w).reshape(-1, w.shape[-1]).max(0)
    scale_w = np.where(peak > 0, peak, 1.0) / 127.0
    pairs = [quantize_multiplier(float(scale_in * s / scale_out)) for s in scale_w]
    return ConvLayer(weights=np.clip(round_half_away(w / scale_w), -127, 127).astype(np.int8).transpose(3, 0, 1, 2).copy(),
                     bias=round_half_away(b / (scale_in * scale_w)).astype(np.int32),
                     multiplier=np.array([m for m, _ in pairs], np.int32), shift=np.array([s for _, s in pairs], np.int8),
                     pool=bool(pool))


def quantise_core(trunk, x_u8, pools=(True, True), act_percentile=100.0, act_scales=None):
    """The integer core for a float trunk. x_u8: calibration inputs (n, h, w) of unsigned bytes; each layer's
    activation scale is its `act_percentile`-th percentile output over them, divided by 255. An adapted core
    takes the `act_scales` of the core it replaces instead (arithmetic.md, section 14).
    Returns (Core, activation scale per layer); the scales stay on the host (ports and provenance)."""
    x_u8 = _checked_input(x_u8, x_u8.shape[1:] + (1,))
    if act_scales is None:
        peaks = _activation_peaks(trunk, x_u8, pools, act_percentile)
        if not (peaks > 0).all():
            raise ValueError("a layer is silent on the calibration inputs: nothing to scale it by")
        act_scales = tuple(float(p) / ACT_LEVELS for p in peaks)
    scales = tuple(act_scales)
    layers = tuple(_quantise_layer(layer, s_in, s_out, pool)
                   for layer, s_in, s_out, pool in zip(trunk, (INPUT_SCALE,) + scales, scales, pools))
    return Core(input_shape=x_u8.shape[1:] + (1,), input_zero_point=INPUT_ZERO_POINT, layers=layers), scales


# --- the integer core ------------------------------------------------------------------------------------------------

def _checked_input(x_u8, input_shape):
    x_u8 = np.asarray(x_u8)
    if x_u8.dtype != np.uint8:
        raise ValueError(f"core inputs are unsigned bytes, not {x_u8.dtype}")
    if x_u8.ndim != 3 or tuple(x_u8.shape[1:]) != tuple(input_shape[:2]) or input_shape[2] != 1:
        raise ValueError(f"expected inputs (n, {input_shape[0]}, {input_shape[1]}), got {x_u8.shape}")
    return x_u8


def _conv(u, layer):
    """u: (n, h, w, ci) inputs minus their zero point. Returns the layer's output minus its zero point (0-255)."""
    co, kh, kw, ci = layer.weights.shape
    weights = layer.weights.transpose(1, 2, 3, 0).astype(np.float64)
    # Every product and partial sum is an integer far below 2^53, so the float64 matrix product is exact.
    acc = np.tensordot(_windows(u, kh, kw).astype(np.float64), weights, axes=3).astype(np.int64) + layer.bias
    if acc.min() < INT32_MIN or acc.max() > INT32_MAX:
        raise OverflowError("a conv accumulator does not fit int32")
    return np.clip(mbqm(acc, layer.multiplier, layer.shift), 0, 127 - layer.out_zero_point)


def _run_batch(core, x_u8):
    u = (x_u8.astype(np.int64) - 128 - core.input_zero_point)[..., None]
    wide = []
    for layer in core.layers:
        u = _conv(u, layer)
        wide.append(u.sum((1, 2)))
        u = _max_pool(u) if layer.pool else u
    return u.reshape(len(u), -1), np.concatenate(wide, 1)


def run_core(core, x_u8):
    """(columnar, wide-field) port units for inputs (n, h, w) of unsigned bytes: int32, values minus zero point."""
    x_u8 = _checked_input(x_u8, core.input_shape)
    parts = [_run_batch(core, batch) for batch in _batches(x_u8)] or [_run_batch(core, x_u8)]
    return tuple(np.concatenate(p).astype(np.int32) for p in zip(*parts))


# --- what the ports mean ---------------------------------------------------------------------------------------------

def _map_sizes(core):
    h, w, _ = core.input_shape
    sizes = []
    for layer in core.layers:
        sizes.append(h * w)
        h, w = (h // 2, w // 2) if layer.pool else (h, w)
    return sizes, h * w


def port_segments(core, scales):
    """port name -> [(units, real value of one unit, largest unit value)], in port order."""
    sizes, last = _map_sizes(core)
    top = 127 - core.layers[-1].out_zero_point
    return {"columnar": [(last * len(core.layers[-1].bias), scales[-1], top)],
            "wide": [(len(layer.bias), scale, size * (127 - layer.out_zero_point))
                     for layer, scale, size in zip(core.layers, scales, sizes)]}


def real_ports(core, scales, columnar, wide):
    """Port units as real values (what the float core would give)."""
    per_unit = np.concatenate([np.full(n, s) for n, s, _ in port_segments(core, scales)["wide"]])
    return columnar * scales[-1], wide * per_unit
