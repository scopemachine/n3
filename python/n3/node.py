"""A node as it is exported: any front (a plug-in, spec/front.md), its port codes and the calibration it publishes,
all fitted on the node's own unlabelled experience running through the integer pipeline (arithmetic.md, 8). How a
front is made (a conv quantised from a float trunk, a leaky bank from its time constants) is its plug-in's."""
from dataclasses import dataclass, replace

import numpy as np

from n3.alarm import AlarmParams, fit_level, score_shift
from n3.calibration import publish
from n3.front import Front, run_front
from n3.head import quantise_head
from n3.maintain import record_canaries
from n3.message import KIND_PORTS, Header, build_message, encode_codes, fit_calibration, fit_port_code
from n3.monitor import fit_novelty, fit_projections, novelty, project, squared_distance
from n3.policy import DEFAULT_HEARTBEAT_TICKS, DEFAULT_THETA, Policy, change_threshold
from n3.receiver import Z_ONE, Receiver, pool, sender_table, standardise
from n3.runtime import PARTNER_GROUP, PEER_GROUP, NodeParts

_SAMPLE = 300       # events used to find a score's typical size


@dataclass(frozen=True)
class Node:
    front: Front
    ports: tuple            # PortCode per port, in message order
    calibrations: tuple     # the published Calibration per port, same order
    segments: tuple         # host-side, per port: [(units, real value of one unit, largest unit value)]
    plugin_data: object = None      # host-side, what the plug-in's export keeps for itself; n³ never reads it


def build_node(front, segments, experience_u8, clip_percentile=99.9):
    """Calibrate any front's ports on its own unlabelled experience, run in order from a fresh state: `segments` per
    declared port, as its plug-in's export gives them."""
    if len(segments) != len(front.declared.ports):
        raise ValueError(f"segments for {len(segments)} ports, but the front declares {len(front.declared.ports)}")
    values = [units * unit_scales(per_port) for units, per_port in zip(run_front(front, experience_u8), segments)]
    calibrations = tuple(fit_calibration(v, clip_percentile) for v in values)
    ports = tuple(fit_port_code(port.port_id, per_port, cal.scale)
                  for port, per_port, cal in zip(front.declared.ports, segments, calibrations))
    return Node(front, ports, calibrations, tuple(tuple(per_port) for per_port in segments))


def unit_scales(segments):
    """A port's segments -> the real value of one unit, per unit."""
    return np.concatenate([np.full(units, scale) for units, scale, _ in segments])


def real_values(node, units):
    """run_front's units -> real values, per port."""
    return tuple(u * unit_scales(segments) for u, segments in zip(units, node.segments))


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
                  partner=None, alarm=AlarmParams(), preset_peer_levels=False, canary_inputs=None, canary_steps=1,
                  shadow=None, head_port=0, stuck=None):
    """The parts of a node's bundle (n3.runtime.NodeParts).

    head: float (w, b) on the real values of port `head_port` (0: the front's first), or None for a node whose readers
    decide (bundle.md, 5). stuck: the input's stuck rule (n3.derive.Stuck), or None for n³'s default. peers: [(sender id, Node)] of the node's own kind;
    peer_views: their inputs (n, peers, h, w) for the scenes of `experience_u8`, to scale the peer-deviation alarm
    and, with preset_peer_levels, to fit its level with everyone in and with each single peer left out.
    partner: (sender id, Node, own inputs, partner inputs) of co-occurring events, for the cross-modal projection.
    alarm: the rule's parameters; each score gets its own shift (and levels). canary_inputs: canary_steps inputs per
    canary, in order (arithmetic.md, 14)."""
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
    integer_head = None
    if head is not None:
        index = 0 if head_port == 0 else [p.port_id for p in node.front.declared.ports].index(head_port)
        integer_head = replace(quantise_head(*head, unit_scales(node.segments[index])[:, None]), port=head_port)
    rule = {} if stuck is None else {"stuck_ticks": stuck.ticks, **({} if stuck.rest is None else
                                                                   {"rest_low": stuck.rest[0], "rest_high": stuck.rest[1]})}
    return NodeParts(
        front=node.front, ports=node.ports, calibration=published, head=integer_head,
        policy=Policy(sender_id, node_type, heartbeat_ticks, period_tenths, change_threshold(theta, z.shape[1]), *versions,
                      **rule),
        novelty=fitted, alarms=tuple(replace(alarm, shift=s, levels=l) for s, l in zip(shifts, ((), levels, ()))),
        peers=listener, projections=projections, shadow=shadow,
        canaries=(record_canaries(node.front, integer_head, canary_inputs, steps=canary_steps)
                  if canary_inputs is not None else None))
