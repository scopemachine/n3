"""A node as it is exported: the integer core, its port codes and the calibration it publishes, all fitted on
the node's own unlabelled experience running through the integer pipeline."""
from dataclasses import dataclass

import numpy as np

from n3.core import Core, port_segments, quantise_core, real_ports, run_core
from n3.message import (KIND_PORTS, PORT_COLUMNAR, PORT_WIDE, Header, build_message, encode_codes, fit_calibration,
                        fit_port_code)

_PORT_IDS = {"columnar": PORT_COLUMNAR, "wide": PORT_WIDE}


@dataclass(frozen=True)
class Node:
    core: Core
    ports: tuple            # PortCode per port, in message order
    calibrations: tuple     # the published Calibration per port, same order
    act_scales: tuple       # host-side: real value of one activation unit per layer


def build_node(trunk, experience_u8, pools=(True, True), act_percentile=100.0, clip_percentile=99.9):
    """Quantise a float trunk and calibrate its ports on `experience_u8` (n, h, w) unsigned bytes."""
    core, scales = quantise_core(trunk, experience_u8, pools, act_percentile)
    values = dict(zip(_PORT_IDS, real_ports(core, scales, *run_core(core, experience_u8))))
    calibrations = tuple(fit_calibration(values[name], clip_percentile) for name in _PORT_IDS)
    segments = port_segments(core, scales)
    ports = tuple(fit_port_code(_PORT_IDS[name], segments[name], cal.scale) for name, cal in zip(_PORT_IDS, calibrations))
    return Node(core, ports, calibrations, scales)


def node_codes(node, x_u8):
    """Inputs (n, h, w) -> v0 codes (n, units of all ports), ports side by side in message order."""
    return np.hstack([encode_codes(port, units) for port, units in zip(node.ports, run_core(node.core, x_u8))])


def node_messages(node, x_u8, sender_id, node_type, first_sequence=0, trace_ids=None, confidence=0):
    """One v0 message (bytes) per input."""
    codes = node_codes(node, x_u8)
    bounds = np.cumsum([0] + [p.count for p in node.ports])
    trace_ids = range(len(codes)) if trace_ids is None else trace_ids
    return [build_message(Header(sender_id, node_type, (first_sequence + k) % 65536, confidence, KIND_PORTS, trace % 65536),
                          [(p.port_id, row[a:b]) for p, a, b in zip(node.ports, bounds[:-1], bounds[1:])])
            for k, (row, trace) in enumerate(zip(codes, trace_ids))]
