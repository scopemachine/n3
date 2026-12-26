"""spec/ops.md: n³'s operations (OpsV1) and the graph front. The test of the set: the graph's cases give their
committed units bit for bit (conv_v1 and leaky_bank_v1 hold graph blobs since decision 51); then what a graph
derives, and what opening its blob refuses."""
import json
import struct
from pathlib import Path

import numpy as np
import pytest

import n3.plugins  # noqa: F401  (registers the standard plug-ins, the graph among them)
from n3 import ops
from n3.front import Unsupported, _runtime_front, make_front, open_front, run_front, start_front, step_front
from n3.graph import GRAPH, read as read_graph
from n3.v1 import FrontV1
from n3.plugins.conv import ConvGraph, ConvLayer, ConvParams, port_segments as conv_segments, quantise
from n3.plugins.leaky_bank import LEVEL_TOP, LeakyBank, LeakyBankParams
from tests.test_plugin_conv import random_trunk, smooth_images, tiny_params

VECTORS = Path(__file__).resolve().parents[2] / "spec" / "vectors"


def cases(name):
    folder = VECTORS / name
    manifest = json.loads((folder / "manifest.json").read_text())
    for case in manifest["cases"]:
        yield (case["name"], (folder / case["blob"]).read_bytes(), case["count"],
               np.frombuffer((folder / case["inputs"]).read_bytes(), np.uint8),
               np.frombuffer((folder / case["units"]).read_bytes(), "<i4"))


def graph_front(blob):
    return make_front(GRAPH, read_graph(blob))


def case_blob(name, case):
    return next(c for c in cases(name) if c[0] == case)[1]


@pytest.mark.parametrize("name, blob, count, inputs, units", list(cases("leaky_bank_v1")))
def test_the_leaky_bank_graph_gives_its_vectors(name, blob, count, inputs, units):
    front = graph_front(blob)
    assert front.plugin is GRAPH
    got = np.hstack(run_front(front, inputs.reshape(count, 1, 1, 1)))
    assert np.array_equal(got.ravel(), units)


INPUT_SHAPES = {"imagery": (14, 14, 1), "sound": (14, 14, 1), "three-layers": (9, 7, 3)}


@pytest.mark.parametrize("name, blob, count, inputs, units", list(cases("conv_v1")))
def test_conv_as_a_graph_gives_its_vectors(name, blob, count, inputs, units):
    front = graph_front(blob)
    assert front.plugin is GRAPH
    got = np.hstack(run_front(front, inputs.reshape((count,) + INPUT_SHAPES[name])))
    assert np.array_equal(got.ravel(), units)


@pytest.mark.parametrize("params, units, state", [
    (LeakyBankParams((1, 4, 6, 8, 10, 12, 14, 15), (6, 10)), (1, 14, 2), 44),  # the probe bank
    (LeakyBankParams((1, 4, 6), (3,)), (1, 4, 1), 20),                          # bank_demo's bank
    (LeakyBankParams((2, 5, 7), (4,)), (1, 4, 1), 20),                          # a slower one (test_device)
    (LeakyBankParams((1, 3, 5, 7), (4,)), (1, 6, 1), 24),                       # node_state_v1's bank
    (LeakyBankParams((2, 4, 6, 8), (5,)), (1, 6, 1), 24),                       # a slower one (health_v1)
    (LeakyBankParams((0, 0, 0), (3,)), (1, 4, 1), 20),                          # means that never lag
    (LeakyBankParams((1, 4), (4,)), (1, 2, 1), 16),                            # the project's probe
    (LeakyBankParams((0, 15), (0, 15)), (1, 2, 2), 20),                         # the harshest stream's bank
    (LeakyBankParams((0, 3), ()), (1, 2), 12),                                  # no jitter: no jitter port
])
def test_every_converted_leaky_bank_build_runs_its_ports(params, units, state):
    """Every bank the builders and the tests made from the old plug-in, built from `.make()` instead (decision 51)."""
    front, segments = LeakyBank.of(params).make()
    assert front.plugin is GRAPH
    assert tuple(p.units for p in front.declared.ports) == units
    assert front.declared.state_bytes == state
    expected = tuple(((n, 1 / 256, LEVEL_TOP),) for n in units)
    assert segments == expected
    stream = np.arange(64, dtype=np.uint8).reshape(-1, 1, 1, 1)
    assert sum(u.shape[1] for u in run_front(front, stream)) == sum(units)


def three_layer_params():
    """The shapes the trained fronts do not have, as make_vectors builds them (same seed)."""
    rng = np.random.default_rng(3)
    layers = []
    for ci, co, kernel, pool in ((3, 4, (3, 1), True), (4, 5, (1, 1), False), (5, 2, (3, 3), True)):
        kh, kwd = kernel
        layers.append(ConvLayer(weights=rng.integers(-127, 128, (co, kh, kwd, ci)).astype(np.int8),
                                bias=rng.integers(-3000, 3000, co).astype(np.int32),
                                multiplier=rng.integers(2 ** 30, 2 ** 31, co).astype(np.int32),
                                shift=rng.integers(-10, -7, co).astype(np.int8), pool=pool))
    return ConvParams((9, 7, 3), tuple(layers))


def test_every_converted_conv_build_runs_its_ports():
    """Every conv shape the builders and the tests made from the old plug-in, built from `ConvGraph` (decision 51)."""
    tiny = tiny_params()
    front, _ = ConvGraph(tiny, (1.0, 1.0)).make()
    assert front.plugin is GRAPH
    assert tuple(p.units for p in front.declared.ports) == (3, 5)
    three = ConvGraph(three_layer_params(), (1.0, 1.0, 1.0)).make()[0]
    assert tuple(p.units for p in three.declared.ports) == (4, 11)
    params, scales = quantise(random_trunk(), smooth_images(50))
    exported = ConvGraph(params, scales).make()[0]
    assert tuple(p.units for p in exported.declared.ports) == (216, 36)


def test_a_conv_graph_declares_what_the_export_computes():
    params, scales = quantise(random_trunk(), smooth_images(50))
    graph, segments = ConvGraph(params, scales).make()
    assert segments == tuple(tuple(s) for s in conv_segments(params, scales).values())


def test_a_leaky_bank_graph_declares_what_its_rule_says():
    params = LeakyBankParams((1, 4, 6, 8, 10, 12, 14, 15), (6, 10))
    _, segments = LeakyBank.of(params).make()
    assert segments == (((1, 1 / 256, LEVEL_TOP),), ((14, 1 / 256, LEVEL_TOP),), ((2, 1 / 256, LEVEL_TOP),))


def test_storage_follows_the_range():
    graph = ops.Graph((1, 1, 2))
    x = graph.input
    assert x.range == (0, 255) and x.storage == "u8"
    assert ops.scale(x, 8).storage == "u16" and ops.sub(x, x).storage == "i16"
    assert ops.scale(x, 16).storage == "i32" and ops.positive(ops.sub(x, x)).storage == "u8"
    assert ops.concat(x, x).shape == (1, 1, 4) and ops.sum_space(ops.Graph((4, 4, 3)).input).range == (0, 16 * 255)


def test_an_operation_that_could_leave_int32_is_refused():
    x = ops.Graph((1, 1, 1)).input
    with pytest.raises(ValueError, match="int32"):
        ops.scale(x, 24)
    with pytest.raises(ValueError, match="int32"):
        ops.sub(ops.scale(x, 23), ops.scale(ops.sub(x, x), 23))


def test_a_leaky_whose_carry_could_leave_int32_is_refused():
    """spec/ops.md 7.6: the state holds the mean times 2^shift and its remainder, within int32."""
    x = ops.Graph((1, 1, 1)).input
    assert ops.leaky(x, 23).range == (0, 255)                  # 255 x 2^23 + 2^23 - 1 = 2^31 - 1
    with pytest.raises(ValueError, match="int32"):
        ops.leaky(x, 24)
    both = ops.sub(x, x)                                        # [-255, 255]: -255 x 2^23 still fits
    assert ops.leaky(both, 23).range == (-255, 255)
    with pytest.raises(ValueError, match="int32"):
        ops.leaky(both, 24)


def test_a_conv_with_an_even_kernel_or_lost_channels_is_refused():
    rng = np.random.default_rng(0)
    even = ConvLayer(weights=rng.integers(-127, 128, (2, 2, 3, 1)).astype(np.int8),
                     bias=np.zeros(2, np.int32), multiplier=np.full(2, 2 ** 30, np.int32),
                     shift=np.zeros(2, np.int8), pool=False)
    with pytest.raises(ValueError, match="odd"):
        ConvGraph(ConvParams((6, 6, 2), (even,)), (1.0,)).make()
    narrow = ConvLayer(weights=rng.integers(-127, 128, (2, 3, 3, 2)).astype(np.int8),
                       bias=np.zeros(2, np.int32), multiplier=np.full(2, 2 ** 30, np.int32),
                       shift=np.zeros(2, np.int8), pool=False)
    with pytest.raises(ValueError, match="channels"):
        ConvGraph(ConvParams((6, 6, 1), (narrow,)), (1.0,)).make()


def test_a_conv_whose_accumulator_could_overflow_is_refused():
    edge = 2 ** 31 - 1 - 3 * 3 * 1 * 127 * 255        # |bias| + the weights' sum times the largest input
    refusing = ConvLayer(weights=np.full((1, 3, 3, 1), 127, np.int8), bias=np.array([-edge - 1], np.int32),
                         multiplier=np.full(1, 2 ** 30, np.int32), shift=np.zeros(1, np.int8), pool=False)
    with pytest.raises(ValueError, match="int32"):
        ConvGraph(ConvParams((6, 6, 1), (refusing,)), (1.0,)).make()
    inside = ConvLayer(weights=np.full((1, 3, 3, 1), 127, np.int8), bias=np.array([-edge], np.int32),
                       multiplier=np.full(1, 2 ** 30, np.int32), shift=np.zeros(1, np.int8), pool=False)
    ConvGraph(ConvParams((6, 6, 1), (inside,)), (1.0,)).make()


def test_the_runtime_refuses_a_conv_whose_weight_count_wraps_32_bits():
    """20 channels of 61 x 65 x 54,161 weights are 2^32 + 4: a runtime counting them in 32 bits expects four bytes."""
    kh, kw, co, ci, conv2d = 61, 65, 20, 54161, 7
    assert co * kh * kw * ci == 2 ** 32 + 4
    attrs = struct.pack("<4B", kh, kw, co, 0) + bytes(4 * co + 4 * co + co + 4)
    header = struct.pack("<HHHHHBB", 1, 1, 1, 1, ci, 1, 0)
    record = struct.pack("<BBBBHHHHIIIii", conv2d, 1, 0, 0, 1, 1, co, 0, len(attrs), 0, 0, 0, 255)
    inputs, ports = struct.pack("<HH", 0, 0), struct.pack("<HH", 1, 0)
    with pytest.raises(ValueError):
        _runtime_front("graph", 2, header + record + inputs + attrs + ports)


def test_values_of_another_shape_or_unit_or_graph_do_not_mix():
    x, other = ops.Graph((2, 2, 1)).input, ops.Graph((2, 2, 1)).input
    with pytest.raises(ValueError, match="shape"):
        ops.sub(x, ops.maxpool2(x))
    with pytest.raises(ValueError, match="unit"):
        ops.sub(x, ops.scale(x, 1))
    with pytest.raises(ValueError, match="graph"):
        ops.sub(x, other)


def test_a_graph_runs_its_steps_in_order_from_the_state_it_is_given():
    front = graph_front(case_blob("leaky_bank_v1", "probe"))
    x = np.arange(0, 250, 5, dtype=np.uint8).reshape(-1, 1, 1, 1)
    whole = run_front(front, x)
    first, state = step_front(front, x[:20], start_front(front))
    rest, _ = step_front(front, x[20:], state)
    assert all(np.array_equal(w, np.vstack([a, b])) for w, a, b in zip(whole, first, rest))
    assert start_front(front) == bytes(front.declared.state_bytes)


def test_first_fit_lets_a_value_take_the_bytes_of_one_no_longer_read():
    graph = ops.Graph((4, 4, 1))
    a = ops.scale(graph.input, 1)
    b = ops.maxpool2(a)                 # a is read for the last time here
    c = ops.maxpool2(b)                 # b's last read: c may not take b's bytes, but may take a's
    graph.ports(c=c)
    placed = {op.value: op.offset for op in graph.layout()}
    assert placed[a.index] == 0 and placed[c.index] == 0 and placed[b.index] >= 32


def damaged(blob, at, value):
    out = bytearray(blob)
    out[at] = value
    return bytes(out)


def test_opening_a_graph_checks_what_it_states():
    blob = case_blob("leaky_bank_v1", "probe")
    assert open_front("graph", 2, blob).declared == graph_front(blob).declared
    with pytest.raises(Unsupported):
        open_front("graph", 2, damaged(blob, 0, 3))                 # needs OpsV3
    with pytest.raises(Unsupported):
        open_front("graph", 1, blob)                                # version 1 is no longer offered
    op = 12                                                         # the first operation's record
    for at, value in ((op, 99), (op + 4, 2), (op + 16, 1), (op + 24, 9), (op + 2, 8), (op + 3, 1), (op + 10, 1),
                      (11, 1)):
        with pytest.raises(ValueError):
            open_front("graph", 2, damaged(blob, at, value))
    bad = bytearray(blob)                                           # a value number not below its own
    bad[op + 32] = 1
    bad[op + 33] = 0
    with pytest.raises(ValueError, match="before it"):
        open_front("graph", 2, bytes(bad))
    with pytest.raises(ValueError):
        open_front("graph", 2, blob + bytes(4))


def test_the_runtime_refuses_a_leaky_whose_carry_could_leave_int32():
    """spec/ops.md 7.6, checked by the C runtime at open, not only by the builder: a byte's leaky at shift 23 fits
    exactly, at 24 it does not."""
    graph = ops.Graph((1, 1, 1))
    graph.ports(a=ops.leaky(graph.input, 23))
    blob = bytearray(graph.blob())
    shift = 12 + 32 + 4                                             # header, the record, its input: its attributes
    assert blob[shift] == 23
    _runtime_front("graph", 2, bytes(blob))
    blob[shift] = 24
    with pytest.raises(ValueError):
        _runtime_front("graph", 2, bytes(blob))
    with pytest.raises(ValueError, match="int32"):
        open_front("graph", 2, bytes(blob))                         # the builder's reading refuses it too


def test_values_live_at_once_may_not_share_bytes():
    graph = ops.Graph((1, 1, 1))
    a = ops.scale(graph.input, 1)
    graph.ports(a=a, b=ops.scale(a, 1))
    blob = bytearray(graph.blob())
    second = 12 + 32 + 4 + 4                                        # header, first record, its input, its attributes
    blob[second + 16:second + 20] = (0).to_bytes(4, "little")      # b placed over a, both read at the end
    with pytest.raises(ValueError, match="share"):
        open_front("graph", 2, bytes(blob))


class Halves(FrontV1):
    """A front of two operations: the input's top half above a threshold, as an example of a front class."""
    shape = (1, 1, 1)

    def build(self, x):
        return {"above": ops.positive(ops.sub(x, ops.scale(ops.positive(ops.sub(x, x)), 0)))}


def test_a_front_class_with_build_is_traced_into_a_graph_front():
    front, segments = Halves().make()
    assert front.plugin is GRAPH and [p.port_id for p in front.declared.ports] == [1]
    assert segments == (((1, 1.0, 255),),)
    assert front == make_front(GRAPH, ops.trace(Halves().build, (1, 1, 1)).graph)


def _resample_value(graph, a):
    return ops.resample(a, (1, 1, 2), np.array([[0, 1], [1, 2]]), np.array([[3, -1], [-2, 5]]), 1)


def test_avgpool2_shape_range_and_storage():
    graph = ops.Graph((4, 5, 3))
    x = ops.scale(graph.input, 4)
    y = ops.avgpool2(x)
    assert y.shape == (2, 2, 3) and y.range == (0, 16 * 255) and y.storage == "u16"
    assert y.unit == x.unit


def test_avgpool2_rounds_half_up_and_drops_an_odd_side():
    graph = ops.Graph((5, 5, 1))
    y = ops.avgpool2(graph.input)
    graph.ports(a=ops.positive(y))
    front = make_front(GRAPH, graph.program())
    x = np.full((1, 5, 5, 1), 2, np.uint8)
    x[0, 0, 0, 0] = 1
    got = np.hstack(run_front(front, x))
    assert got[0, 0] == (1 + 2 + 2 + 2 + 2) >> 2
    assert got.shape == (1, 4)


def test_delay_keeps_the_input_then_the_previous_step():
    graph = ops.Graph((2, 2, 1))
    graph.ports(a=ops.delay(graph.input))
    front = make_front(GRAPH, graph.program())
    x = np.array([10, 20], np.uint8).reshape(2, 1, 1, 1) + np.arange(8, dtype=np.uint8).reshape(2, 2, 2, 1)
    got = run_front(front, x)[0]
    assert np.array_equal(got[0], x[0].ravel())
    assert np.array_equal(got[1], x[0].ravel())
    _, _ = step_front(front, x, start_front(front))


def test_resample_shape_range_and_storage_from_mixed_sign_weights():
    graph = ops.Graph((1, 1, 3))
    y = _resample_value(graph, graph.input)
    assert y.shape == (1, 1, 2)
    assert y.storage == "i16"
    lo = min((3 * 0 + -1 * 255 + 1) >> 1, (-2 * 255 + 5 * 0 + 1) >> 1)
    hi = max((3 * 255 + -1 * 0 + 1) >> 1, (-2 * 0 + 5 * 255 + 1) >> 1)
    assert y.range == (lo, hi)
    assert y.unit == graph.input.unit


def _mean_of_four(x):
    """Every pixel of a 2 x 2 frame read as the frame's mean, with weights of 64 in 256."""
    return ops.resample(x, (2, 2, 1), np.tile(np.arange(4), (4, 1)), np.full((4, 4), 64), 8)


def test_a_mean_by_resample_is_in_its_inputs_unit():
    graph = ops.Graph((2, 2, 1))
    beside = ops.concat(graph.input, _mean_of_four(graph.input))
    assert beside.segments == ((8, 1.0, 255),)                      # a port reads both on one scale
    assert ops.absdiff(graph.input, _mean_of_four(graph.input)).unit == 1.0


def test_resample_runs_its_weighted_sum():
    graph = ops.Graph((1, 1, 3))
    y = _resample_value(graph, graph.input)
    graph.ports(a=ops.positive(y))
    front = make_front(GRAPH, graph.program())
    got = np.hstack(run_front(front, np.array([[[[10, 20, 30]]]], np.uint8)))
    assert got[0, 0] == ((3 * 10 - 1 * 20 + 1) >> 1)
    assert got[0, 1] == ((-2 * 20 + 5 * 30 + 1) >> 1)


def test_resample_with_an_index_beyond_the_input_is_refused():
    graph = ops.Graph((1, 1, 3))
    with pytest.raises(ValueError, match="index"):
        ops.resample(graph.input, (1, 1, 1), np.array([[3]]), np.array([[1]]), 0)


def test_a_graph_of_OpsV1_names_set_1_and_OpsV2_names_set_2():
    from n3.graph import read as read_graph
    plain = ops.Graph((1, 1, 1))
    plain.ports(a=ops.positive(plain.input))
    assert read_graph(plain.blob()).__class__.__name__ == "Program"
    assert struct.unpack_from("<H", plain.blob())[0] == 1
    mixed = ops.Graph((2, 2, 1))
    mixed.ports(a=ops.delay(mixed.input))
    assert struct.unpack_from("<H", mixed.blob())[0] == 2
    _runtime_front("graph", 2, mixed.blob())


def test_a_shape_wider_than_255_and_a_concat_of_300_build_and_run():
    graph = ops.Graph((300, 2, 1))
    y = ops.avgpool2(graph.input)
    assert y.shape == (150, 1, 1)
    graph.ports(a=ops.positive(y))
    front = make_front(GRAPH, graph.program())
    assert front.declared.input_shape == (300, 2, 1)
    got = np.hstack(run_front(front, np.full((1, 300, 2, 1), 7, np.uint8)))
    assert got.shape == (1, 150) and (got == 7).all()
    wide = ops.Graph((15, 10, 1))
    cat = ops.concat(ops.positive(wide.input), ops.positive(wide.input))
    assert cat.shape == (1, 1, 300) and cat.size == 300
    assert cat.range == (0, 255)
