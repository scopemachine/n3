"""The front plug-in `conv`, version 1 (spec/plugins/conv.md): conv layers with fused ReLU, each optionally followed
by 2 × 2 max pooling; ports columnar and wide-field.

  CONV             the plug-in (n3.plugins registers it)
  quantise         float trunk + calibration inputs -> (its Front, the activation scale per layer)
  float_ports      the float front the experiments ran (the reference for accuracy)
  port_segments    per port, its segments: units, the real value of one unit, the largest unit value
  real_ports       port units as real values
  export_node      float trunk + unlabelled experience -> an exported node (n3.node), its activation scales kept
  adapted_node     the node with an adapted trunk, quantised with the old scales; fit_adaptation_shim and
                   adaptation_calibration bring receivers back to the old code

A float trunk is a list of {"w": (kh, kw, ci, co), "b": (co,)} per conv layer, as the experiments saved it.
"""
import struct
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from n3.calibration import fold_shim, publish
from n3.front import Declarations, FrontPort, make_front
from n3.layout import Cursor, array_bytes
from n3.node import build_node, node_codes
from n3.quant import INT32_MAX, mbqm, quantize_multiplier, round_half_away
from n3.receiver import Z_ONE, sender_table, standardise
from n3.runtime import PEER_GROUP
from n3.shim import fit_shim

PORT_COLUMNAR, PORT_WIDE = 1, 2                 # conv's port ids (spec/plugins/conv.md)

ZERO_POINT, ACT_LEVELS, INPUT_SCALE, MAX_LAYERS = -128, 255, 1.0 / 255.0, 4
_TOP = 127 - ZERO_POINT                        # the largest value of an activation minus its zero point
_HEADER, _LAYER = struct.Struct("<BBBBb3s"), struct.Struct("<BBBBBb2s")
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


# --- the plug-in -----------------------------------------------------------------------------------------------------

def _check(params):
    """Section 6: what `open` refuses beyond the layout."""
    if not 1 <= len(params.layers) <= MAX_LAYERS:
        raise ValueError(f"{len(params.layers)} layers, not 1 to {MAX_LAYERS}")
    h, w, channels = params.input_shape
    for layer in params.layers:
        co, kh, kw, ci = layer.weights.shape
        if kh % 2 == 0 or kw % 2 == 0:
            raise ValueError(f"a {kh} x {kw} kernel: kernels are odd")
        if ci != channels or co == 0:
            raise ValueError(f"a layer of {ci} -> {co} channels after {channels}")
        if (layer.multiplier < 0).any() or (layer.shift < -31).any() or (layer.shift > 30).any():
            raise ValueError("a multiplier below 0 or a shift outside -31..30")
        if np.abs(layer.bias.astype(np.int64)).max() + kh * kw * ci * _TOP * 128 > INT32_MAX:
            raise ValueError("a bias lets an accumulator leave int32")
        channels = co
        h, w = (h // 2, w // 2) if layer.pool else (h, w)
        if h == 0 or w == 0:
            raise ValueError("a layer pools its map away")


def _scratch_bytes(params):
    """Section 5: layers write in turn at the bottom and the top of the scratch, each beside its input."""
    sizes, _ = _map_sizes(params)
    out = [size * len(layer.bias) for size, layer in zip(sizes, params.layers)]
    need = out[0]
    for i in range(1, len(out)):
        beside = sizes[i] * params.layers[i].weights.shape[3] if i % 2 else out[i - 1]
        need = max(need, out[i] + beside)
    return need


def _conv(u, layer):
    """u: (n, h, w, ci) inputs minus their zero point. Returns the layer's output minus its zero point (0-255)."""
    co, kh, kw, ci = layer.weights.shape
    weights = layer.weights.transpose(1, 2, 3, 0).astype(np.float64)
    # Every product and partial sum is an integer far below 2^53, so the float64 matrix product is exact; the bias
    # bound checked at open keeps the sum within int32.
    acc = np.tensordot(_windows(u, kh, kw).astype(np.float64), weights, axes=3).astype(np.int64) + layer.bias
    return np.clip(mbqm(acc, layer.multiplier, layer.shift), 0, _TOP)


def _run_batch(params, x_u8):
    u, wide = x_u8.astype(np.int64), []           # q - zero point = (p - 128) + 128
    for layer in params.layers:
        u = _conv(u, layer)
        wide.append(u.sum((1, 2)))
        u = _max_pool(u) if layer.pool else u
    return u.reshape(len(u), -1), np.concatenate(wide, 1)


class Conv:
    name, version = "conv", 1

    def read(self, blob):
        r = Cursor(blob)
        n_layers, h, w, c, zero_point, reserved = r.take(_HEADER)
        if zero_point != ZERO_POINT or any(reserved):
            raise ValueError("an input zero point other than -128, or reserved bytes set")
        layers = []
        for _ in range(n_layers):
            kh, kw, ci, co, pool, out_zero_point, reserved = r.take(_LAYER)
            if pool > 1 or out_zero_point != ZERO_POINT or any(reserved):
                raise ValueError("a layer with pool above 1, an output zero point other than -128, or reserved set")
            multiplier, bias, shift = r.array("i4", co), r.array("i4", co), r.array("i1", co)
            layers.append(ConvLayer(r.array("i1", co * kh * kw * ci, (co, kh, kw, ci)), bias, multiplier, shift,
                                    bool(pool)))
        if r.at != len(blob):
            raise ValueError("bytes after the last layer")
        params = ConvParams((h, w, c), tuple(layers))
        _check(params)
        return params

    def write(self, params):
        out = _HEADER.pack(len(params.layers), *params.input_shape, ZERO_POINT, bytes(3))
        for layer in params.layers:
            co, kh, kw, ci = layer.weights.shape
            out += _LAYER.pack(kh, kw, ci, co, int(layer.pool), ZERO_POINT, bytes(2))
            out += (array_bytes(layer.multiplier, "i4") + array_bytes(layer.bias, "i4") + array_bytes(layer.shift, "i1")
                    + array_bytes(layer.weights, "i1"))
        return out

    def declare(self, params):
        sizes, last = _map_sizes(params)
        layers = params.layers
        ports = (FrontPort(PORT_COLUMNAR, last * len(layers[-1].bias), _TOP),
                 FrontPort(PORT_WIDE, sum(len(layer.bias) for layer in layers), max(sizes) * _TOP))
        cost = sum(size * layer.weights.size for size, layer in zip(sizes, layers))
        return Declarations(tuple(params.input_shape), ports, _scratch_bytes(params), cost)

    def step(self, params, x_u8):
        parts = [_run_batch(params, batch) for batch in _batches(x_u8)] or [_run_batch(params, x_u8)]
        return tuple(np.concatenate(p) for p in zip(*parts))


CONV = Conv()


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
    """The integer front for a float trunk. x_u8: calibration inputs (n, h, w) of unsigned bytes; each layer's
    activation scale is its `act_percentile`-th percentile output over them, divided by 255. An adapted front takes
    the `act_scales` of the front it replaces instead (arithmetic.md, section 14).
    Returns (Front, activation scale per layer); the scales stay on the host (ports and provenance)."""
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
    return make_front(CONV, ConvParams(x_u8.shape[1:] + (1,), layers)), scales


# --- what the ports mean ----------------------------------------------------------------------------------------------

def port_segments(front, scales):
    """port name -> [(units, real value of one unit, largest unit value)], in port order (section 4)."""
    sizes, last = _map_sizes(front.params)
    layers = front.params.layers
    return {"columnar": [(last * len(layers[-1].bias), scales[-1], _TOP)],
            "wide": [(len(layer.bias), scale, size * _TOP) for layer, scale, size in zip(layers, scales, sizes)]}


def real_ports(front, scales, columnar, wide):
    """Port units as real values (what the float front would give)."""
    per_unit = np.concatenate([np.full(n, s) for n, s, _ in port_segments(front, scales)["wide"]])
    return columnar * scales[-1], wide * per_unit


# --- a node on a conv front, and its adaptation (host side) --------------------------------------------------------

def export_node(trunk, experience_u8, pools=(True, True), act_percentile=100.0, clip_percentile=99.9):
    """Quantise a float trunk and calibrate its ports on `experience_u8` (n, h, w) unsigned bytes; the activation
    scales stay with the node as its plug-in data, for adapted_node."""
    front, scales = quantise(trunk, experience_u8, pools, act_percentile)
    segments = port_segments(front, scales)
    node = build_node(front, (segments["columnar"], segments["wide"]), experience_u8, clip_percentile)
    return replace(node, plugin_data=scales)


def adapted_node(node, trunk):
    """The node with an adapted float trunk: quantised with the old activation scales, so its ports, calibration and
    heads keep their meaning and the old front can serve as its exact shadow (arithmetic.md, section 14)."""
    shape = node.front.declared.input_shape[:2]
    front, _ = quantise(trunk, np.zeros((1,) + shape, np.uint8), act_scales=node.plugin_data)
    return replace(node, front=front)


def fit_adaptation_shim(old, new, anchors_u8):
    """The affine shim receivers fold into their table for this node (n3.shim.shim_table): it turns the adapted
    front's standardised messages into the old front's, fitted on a few anchors both fronts have seen (the canaries)."""
    table = sender_table(0, PEER_GROUP, old.calibrations)
    cut = old.ports[0].count
    z_old, z_new = (standardise(table, node_codes(n, anchors_u8)) / Z_ONE for n in (old, new))
    return fit_shim("affine", (z_new[:, :cut], z_new[:, cut:]), (z_old[:, :cut], z_old[:, cut:]))


def adaptation_calibration(old, new, anchors_u8):
    """What an adapted node publishes: its old calibration with the receivers' shim folded in (protocol.md,
    section 6). Receivers then need nothing but the calibration update; the node's own checks see its messages in
    the old convention too."""
    return fold_shim(publish(old.calibrations), fit_adaptation_shim(old, new, anchors_u8))

