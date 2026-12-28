"""A node end to end: unsigned bytes in, v0 message bytes out, everything fitted on the integer pipeline."""
import numpy as np
import pytest

from n3e.front import run_front
from n3e.intakes.conv import PORT_COLUMNAR, PORT_WIDE, export_node
from n3e.message import KIND_PORTS, SENDER_NODE, Header, parse_message
from n3e.node import assemble_node, build_node, node_codes, node_messages, real_values
from n3e.intakes.leaky_bank import leaky_bank_front
from n3e import ops
from tests.helpers import PROBE_BANK, light, on_runtime
from tests.test_conv import random_trunk, smooth_images


def test_a_node_is_calibrated_on_its_own_integer_port_values():
    experience = smooth_images(400)
    node = export_node(random_trunk(), experience)
    columnar, wide = real_values(node, run_front(node.front, experience))
    assert [p.port_id for p in node.ports] == [PORT_COLUMNAR, PORT_WIDE]
    assert node.calibrations[0].scale == np.percentile(columnar, 99.9) and node.calibrations[1].scale == np.percentile(wide, 99.9)
    assert np.allclose(node.calibrations[0].mean, columnar.mean(0)) and np.allclose(node.calibrations[1].std, wide.std(0))


def test_codes_use_the_whole_range_and_match_the_real_rule():
    experience, fresh = smooth_images(400), smooth_images(100, seed=3)
    node = export_node(random_trunk(), experience)
    codes = node_codes(node, fresh)
    columnar, wide = real_values(node, run_front(node.front, fresh))
    exact = np.hstack([np.clip(columnar / node.calibrations[0].scale * 15, 0, 15), np.clip(wide / node.calibrations[1].scale * 15, 0, 15)])
    assert codes.shape == (100, 252) and codes.max() == 15 and np.abs(codes - exact).max() <= 0.5 + 1e-3


def test_messages_carry_the_codes_in_138_bytes_with_running_sequence_numbers():
    experience = smooth_images(200)
    node = export_node(random_trunk(), experience)
    messages = node_messages(node, experience[:3], sender_id=4, node_type=SENDER_NODE, first_sequence=65535, trace_ids=[7, 8, 9])
    codes = node_codes(node, experience[:3])
    for k, data in enumerate(messages):
        header, ports = parse_message(data)
        assert len(data) == 138 and header == Header(4, SENDER_NODE, (65535 + k) % 65536, KIND_PORTS, 7 + k)
        assert np.array_equal(np.concatenate([ports[PORT_COLUMNAR], ports[PORT_WIDE]]), codes[k])


def test_any_front_exports_as_a_node_from_its_segments():
    """A leaky bank, which keeps a state, calibrated on a stream it runs in order: codes for every port."""
    bank, segments = leaky_bank_front(*PROBE_BANK)
    stream = (128 + 60 * np.sin(np.arange(2000) / 50)).astype(np.uint8).reshape(-1, 1, 1, 1)
    node = build_node(bank, segments, stream)
    assert [p.port_id for p in node.ports] == [1, 2, 3] and [p.count for p in node.ports] == [1, 14, 2]
    codes = node_codes(node, stream)
    assert codes.shape == (2000, 17) and codes.max() <= 15 and len(np.unique(codes[:, 0])) > 4


def test_segments_must_cover_every_port():
    bank, segments = leaky_bank_front(*PROBE_BANK)
    with pytest.raises(ValueError, match="segments"):
        build_node(bank, segments[:2], np.zeros((10, 1, 1, 1), np.uint8))


def scales(count, units=1):
    """A node whose one input is told in `count` real scales of its own, over `units` units each."""
    experience = np.repeat(light(400, seed=2).reshape(-1, 1, 1, 1), units, axis=2)
    front = ops.front(lambda x: {"all": ops.concat([ops.scale(x, k) for k in range(count)])}, (1, units, 1))
    return on_runtime(assemble_node(build_node(*front, experience), experience, 4, SENDER_NODE))


def test_a_port_of_more_scales_than_a_node_carries_is_refused_where_it_is_built():
    assert len(scales(4).code) == 4
    with pytest.raises(ValueError, match="port 1 .*5 scales.*at most 4"):
        scales(5)


def test_a_node_of_more_units_than_a_node_carries_is_refused_where_it_is_built():
    assert len(scales(2, units=512).code) == 1024
    with pytest.raises(ValueError, match="1026 units.*at most 1024"):
        scales(2, units=513)
