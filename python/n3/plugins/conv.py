"""Conv as a graph of n³'s operations (plugins/n3_conv/conv.md, decision 51): conv layers with fused ReLU, each optionally followed
by 2 × 2 max pooling; ports columnar and wide-field.

  ConvGraph        the front as n³'s operations (spec/ops.md), on the `graph` plug-in
  quantise         float trunk + calibration inputs -> (its ConvParams, the activation scale per layer)
  float_ports      the float front the experiments ran (the reference for accuracy)
  port_segments    per port, its segments: units, the real value of one unit, the largest unit value
  real_ports       port units as real values
  export_node      float trunk + unlabelled experience -> an exported node (n3.node), its activation scales kept

A float trunk is a list of {"w": (kh, kw, ci, co), "b": (co,)} per conv layer, as the experiments saved it.
"""
import struct
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from n3.node import build_node
from n3.quant import quantize_multiplier, round_half_away
from n3.v1 import FrontV1, ops

PORT_COLUMNAR, PORT_WIDE = 1, 2                 # conv's port ids (plugins/n3_conv/conv.md)

ACT_LEVELS, INPUT_SCALE = 255, 1.0 / 255.0
_TOP = 255                                     # the largest value of an activation minus its zero point (-128)
_LAYER_NAMES = ("conv1", "conv2")
_BATCH = 2000


@dataclass(frozen=True)
class ConvLayer:
    weights: np.ndarray        # int8 (co, kh, kw, ci)
    bias: np.ndarray           # int32 (co,)
    multiplier: np.ndarray     # int32 (co,)
    shift: np.ndarray          # int8 (co,)
    pool: bool


@dataclass(frozen=True)
class ConvParams:
    input_shape: tuple         # (height, width, channels)
    layers: tuple              # ConvLayers


# --- shared machinery ----------------------------------------------------------------------------------------------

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


def _map_sizes(params):
    """Per layer, its map's height × width before pooling; then the last pooled map's."""
    h, w, _ = params.input_shape
    sizes = []
    for layer in params.layers:
        sizes.append(h * w)
        h, w = (h // 2, w // 2) if layer.pool else (h, w)
    return sizes, h * w


# --- the front, as a graph (decision 51) --------------------------------------------------------------------------------

class ConvGraph(FrontV1):
    """Conv's front as a graph: per layer conv2d, its wide-field sums, then a 2 x 2 max pool where it has one. The
    input bytes are already values minus their zero point (section 1). `scales`: each layer's activation scale, the
    real value of one unit (section 7)."""

    def __init__(self, params, scales):
        self.params, self.scales, self.shape = params, tuple(scales), tuple(params.input_shape)

    def build(self, x):
        wide = []
        for layer, scale in zip(self.params.layers, self.scales):
            x = ops.conv2d(x, layer.weights, layer.bias, layer.multiplier, layer.shift, unit=scale)
            wide.append(ops.sum_space(x))
            x = ops.maxpool2(x) if layer.pool else x
        return {"columnar": x, "wide": wide[0] if len(wide) == 1 else ops.concat(wide)}


# --- the float front ------------------------------------------------------------------------------------------------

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
    """(columnar, wide-field) of the float front for inputs (n, h, w) in 0-1."""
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


# --- from float to integer (section 7) ------------------------------------------------------------------------------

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


def quantise(trunk, x_u8, pools=(True, True), act_percentile=100.0, act_scales=None):
    """The integer parameters for a float trunk. x_u8: calibration inputs (n, h, w) of unsigned bytes; each layer's
    activation scale is its `act_percentile`-th percentile output over them, divided by 255. An adapted front takes
    the `act_scales` of the front it replaces instead (arithmetic.md, section 14).
    Returns (ConvParams, activation scale per layer); the scales stay on the host (ports and provenance)."""
    x_u8 = np.asarray(x_u8)
    if x_u8.dtype != np.uint8 or x_u8.ndim != 3:
        raise ValueError(f"calibration inputs are unsigned bytes (n, h, w), not {x_u8.dtype} {x_u8.shape}")
    if act_scales is None:
        peaks = _activation_peaks(trunk, x_u8, pools, act_percentile)
        if not (peaks > 0).all():
            raise ValueError("a layer is silent on the calibration inputs: nothing to scale it by")
        act_scales = tuple(float(p) / ACT_LEVELS for p in peaks)
    scales = tuple(act_scales)
    layers = tuple(_quantise_layer(layer, s_in, s_out, pool)
                   for layer, s_in, s_out, pool in zip(trunk, (INPUT_SCALE,) + scales, scales, pools))
    return ConvParams(x_u8.shape[1:] + (1,), layers), scales


# --- what the ports mean ----------------------------------------------------------------------------------------------

def port_segments(params, scales):
    """port name -> [(units, real value of one unit, largest unit value)], in port order (plugins/n3_conv/conv.md, 4)."""
    sizes, last = _map_sizes(params)
    layers = params.layers
    return {"columnar": [(last * len(layers[-1].bias), scales[-1], _TOP)],
            "wide": [(len(layer.bias), scale, size * _TOP) for layer, scale, size in zip(layers, scales, sizes)]}


def real_ports(params, scales, columnar, wide):
    """Port units as real values (what the float front would give)."""
    per_unit = np.concatenate([np.full(n, s) for n, s, _ in port_segments(params, scales)["wide"]])
    return columnar * scales[-1], wide * per_unit


# --- a node on a conv front (host side) ---------------------------------------------------------------------------

def export_node(trunk, experience_u8, pools=(True, True), act_percentile=100.0, clip_percentile=99.9):
    """Quantise a float trunk and calibrate its ports on `experience_u8` (n, h, w) unsigned bytes; the front is a
    graph (ConvGraph), and the activation scales stay with the node as its plug-in data (the real value of its
    units, arithmetic.md, section 14)."""
    params, scales = quantise(trunk, experience_u8, pools, act_percentile)
    front, segments = ConvGraph(params, scales).make()
    node = build_node(front, segments, experience_u8, clip_percentile)
    return replace(node, plugin_data=scales)
