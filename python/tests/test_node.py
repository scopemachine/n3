"""A node end to end: unsigned bytes in, v0 message bytes out, everything fitted on the integer pipeline."""
import numpy as np

from n3.front import run_front
from n3.plugins.conv import port_segments, real_ports
from n3.message import KIND_PORTS, NODE_IMAGERY, PORT_COLUMNAR, PORT_WIDE, Header, parse_message
from n3.node import build_node, node_codes, node_messages
from tests.test_plugin_conv import random_trunk, smooth_images


def test_a_node_is_calibrated_on_its_own_integer_port_values():
    experience = smooth_images(400)
    node = build_node(random_trunk(), experience)
    columnar, wide = real_ports(node.front, node.act_scales, *run_front(node.front, experience))
    assert [p.port_id for p in node.ports] == [PORT_COLUMNAR, PORT_WIDE]
    assert node.calibrations[0].scale == np.percentile(columnar, 99.9) and node.calibrations[1].scale == np.percentile(wide, 99.9)
    assert np.allclose(node.calibrations[0].mean, columnar.mean(0)) and np.allclose(node.calibrations[1].std, wide.std(0))


def test_codes_use_the_whole_range_and_match_the_real_rule():
    experience, fresh = smooth_images(400), smooth_images(100, seed=3)
    node = build_node(random_trunk(), experience)
    codes = node_codes(node, fresh)
    columnar, wide = real_ports(node.front, node.act_scales, *run_front(node.front, fresh))
    exact = np.hstack([np.clip(columnar / node.calibrations[0].scale * 15, 0, 15), np.clip(wide / node.calibrations[1].scale * 15, 0, 15)])
    assert codes.shape == (100, 252) and codes.max() == 15 and np.abs(codes - exact).max() <= 0.5 + 1e-3


def test_messages_carry_the_codes_in_138_bytes_with_running_sequence_numbers():
    experience = smooth_images(200)
    node = build_node(random_trunk(), experience)
    messages = node_messages(node, experience[:3], sender_id=4, node_type=NODE_IMAGERY, first_sequence=65535, trace_ids=[7, 8, 9])
    codes = node_codes(node, experience[:3])
    for k, data in enumerate(messages):
        header, ports = parse_message(data)
        assert len(data) == 138 and header == Header(4, NODE_IMAGERY, (65535 + k) % 65536, 0, KIND_PORTS, 7 + k)
        assert np.array_equal(np.concatenate([ports[PORT_COLUMNAR], ports[PORT_WIDE]]), codes[k])
