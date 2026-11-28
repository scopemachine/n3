"""A node as it is exported: its conv front (n3.plugins.conv), its port codes and the calibration it publishes, all
fitted on the node's own unlabelled experience running through the integer pipeline."""
from dataclasses import dataclass, replace

import numpy as np

from n3.alarm import AlarmParams, fit_level, score_shift
from n3.calibration import publish
from n3.front import Front, run_front
from n3.head import quantise_head
from n3.maintain import record_canaries
from n3.message import (KIND_PORTS, PORT_COLUMNAR, PORT_WIDE, Header, build_message, encode_codes, fit_calibration,
                        fit_port_code)
from n3.plugins.conv import port_segments, quantise, real_ports
from n3.monitor import fit_novelty, fit_projections, novelty, project, squared_distance
from n3.policy import DEFAULT_HEARTBEAT_TICKS, DEFAULT_THETA, Policy, change_threshold
from n3.receiver import Z_ONE, Receiver, pool, sender_table, standardise
from n3.runtime import PARTNER_GROUP, PEER_GROUP, NodeParts

_PORT_IDS = {"columnar": PORT_COLUMNAR, "wide": PORT_WIDE}
_SAMPLE = 300       # events used to find a score's typical size


@dataclass(frozen=True)
class Node:
    front: Front
    ports: tuple            # PortCode per port, in message order
    calibrations: tuple     # the published Calibration per port, same order
    act_scales: tuple       # host-side: real value of one activation unit per layer


def build_node(trunk, experience_u8, pools=(True, True), act_percentile=100.0, clip_percentile=99.9):
    """Quantise a float trunk and calibrate its ports on `experience_u8` (n, h, w) unsigned bytes."""
    front, scales = quantise(trunk, experience_u8, pools, act_percentile)
    values = dict(zip(_PORT_IDS, real_ports(front, scales, *run_front(front, experience_u8))))
    calibrations = tuple(fit_calibration(values[name], clip_percentile) for name in _PORT_IDS)
    segments = port_segments(front, scales)
    ports = tuple(fit_port_code(_PORT_IDS[name], segments[name], cal.scale) for name, cal in zip(_PORT_IDS, calibrations))
    return Node(front, ports, calibrations, scales)


def node_codes(node, x_u8):
    """Inputs (n, h, w) -> v0 codes (n, units of all ports), ports side by side in message order."""
    return np.hstack([encode_codes(port, units) for port, units in zip(node.ports, run_front(node.front, x_u8))])


def node_messages(node, x_u8, sender_id, node_type, first_sequence=0, trace_ids=None, confidence=0):
    """One v0 message (bytes) per input."""
    codes = node_codes(node, x_u8)
    bounds = np.cumsum([0] + [p.count for p in node.ports])
    trace_ids = range(len(codes)) if trace_ids is None else trace_ids
    return [build_message(Header(sender_id, node_type, (first_sequence + k) % 65536, confidence, KIND_PORTS, trace % 65536),
                          [(p.port_id, row[a:b]) for p, a, b in zip(node.ports, bounds[:-1], bounds[1:])])
            for k, (row, trace) in enumerate(zip(codes, trace_ids))]


# --- a complete node: everything its bundle holds, fitted on the integer pipeline ------------------------------

def _typical(scores):
    return int(np.median(scores))


def assemble_node(node, experience_u8, head, sender_id, node_type, *, theta=DEFAULT_THETA,
                  heartbeat_ticks=DEFAULT_HEARTBEAT_TICKS, period_tenths=20, versions=(1, 0), peers=(), peer_views=None,
                  partner=None, alarm=AlarmParams(), preset_peer_levels=False, canary_inputs=None, shadow=None):
    """The parts of a node's bundle (n3.runtime.NodeParts).

    head: float (w, b) on the real columnar values. peers: [(sender id, Node)] of the node's own kind;
    peer_views: their inputs (n, peers, h, w) for the scenes of `experience_u8`, to scale the peer-deviation alarm
    and, with preset_peer_levels, to fit its level with everyone in and with each single peer left out.
    partner: (sender id, Node, own inputs, partner inputs) of co-occurring events, for the cross-modal projection.
    alarm: the rule's parameters; each score gets its own shift (and levels)."""
    published = publish(node.calibrations)
    table = sender_table(sender_id, PEER_GROUP, node.calibrations)
    z = standardise(table, node_codes(node, experience_u8))
    fitted = fit_novelty(z / Z_ONE)
    shifts = [score_shift(_typical([novelty(fitted, row) for row in z[:_SAMPLE]]))] * 3
    levels, tables, projections = (), [], None
    if peers:
        tables = [sender_table(peer_id, PEER_GROUP, peer.calibrations) for peer_id, peer in peers]
    if partner is not None:
        partner_id, partner_node, own_inputs, partner_inputs = partner
        tables.append(sender_table(partner_id, PARTNER_GROUP, partner_node.calibrations))
        z_own = standardise(table, node_codes(node, own_inputs))
        z_partner = standardise(tables[-1], node_codes(partner_node, partner_inputs))
        projections = fit_projections(z_own / Z_ONE, z_partner / Z_ONE)
        shifts[2] = score_shift(_typical([squared_distance(project(projections[0], a), project(projections[1], b))
                                          for a, b in zip(z_own[:_SAMPLE], z_partner[:_SAMPLE])]))
    listener = None
    if tables:
        units = sum({t.group: len(t.gain) for t in tables}.values())
        listener = Receiver(tuple(tables), np.zeros((units, 0), np.int8), np.zeros(0, np.int32))
    if peers and peer_views is not None:
        codes = {peer_id: node_codes(peer, peer_views[:, k]) for k, (peer_id, peer) in enumerate(peers)}

        def deviation(muted=()):
            return ((z - pool(listener, codes, muted=muted)[:, :z.shape[1]]) ** 2).sum(1)
        shifts[1] = score_shift(_typical(deviation()))
        if preset_peer_levels:
            params = replace(alarm, shift=shifts[1])
            levels = (fit_level(deviation(), params),) + (tuple(fit_level(deviation((peer_id,)), params) for peer_id, _ in peers)
                                                          if len(peers) > 1 else ())
    integer_head = quantise_head(*head, node.act_scales[-1])
    return NodeParts(
        front=node.front, ports=node.ports, calibration=published, head=integer_head,
        policy=Policy(sender_id, node_type, heartbeat_ticks, period_tenths, change_threshold(theta, z.shape[1]), *versions),
        novelty=fitted, alarms=tuple(replace(alarm, shift=s, levels=l) for s, l in zip(shifts, ((), levels, ()))),
        peers=listener, projections=projections, shadow=shadow,
        canaries=record_canaries(node.front, integer_head, canary_inputs) if canary_inputs is not None else None)


# --- after adaptation ----------------------------------------------------------------------------------------------

def adapted_node(node, trunk):
    """The node with an adapted float trunk: quantised with the old activation scales, so its ports, calibration and
    heads keep their meaning and the old front can serve as its exact shadow (arithmetic.md, section 14)."""
    shape = node.front.declared.input_shape[:2]
    front, _ = quantise(trunk, np.zeros((1,) + shape, np.uint8), act_scales=node.act_scales)
    return Node(front, node.ports, node.calibrations, node.act_scales)


def fit_adaptation_shim(old, new, anchors_u8):
    """The affine shim receivers fold into their table for this node (n3.shim.shim_table): it turns the adapted
    front's standardised messages into the old front's, fitted on a few anchors both fronts have seen (the canaries)."""
    from n3.shim import fit_shim
    table = sender_table(0, PEER_GROUP, old.calibrations)
    cut = old.ports[0].count
    z_old, z_new = (standardise(table, node_codes(n, anchors_u8)) / Z_ONE for n in (old, new))
    return fit_shim("affine", (z_new[:, :cut], z_new[:, cut:]), (z_old[:, :cut], z_old[:, cut:]))


def adaptation_calibration(old, new, anchors_u8):
    """What an adapted node publishes: its old calibration with the receivers' shim folded in (protocol.md,
    section 6). Receivers then need nothing but the calibration update; the node's own checks see its messages in
    the old convention too."""
    from n3.calibration import fold_shim
    return fold_shim(publish(old.calibrations), fit_adaptation_shim(old, new, anchors_u8))
