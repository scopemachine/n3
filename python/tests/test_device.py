"""arithmetic.md section 16c: a device hosts nodes and resolvers on one tick, delivers between them locally, and
sends one heartbeat for all of them."""
from dataclasses import replace

import numpy as np
import pytest

from n3.calibration import table_of
from n3.runtime import Device
from n3.health import HealthSettings
from n3.message import KIND_DECISION, KIND_HEARTBEAT, KIND_PORTS, SENDER_DEVICE, SENDER_NODE, SENDER_RESOLVER, Header
from n3.policy import ResolverPolicy
from n3.reader import Learning
from n3.receiver import Receiver, SenderTable, decide, pool
from n3.parts import ResolverParts
from n3.runtime import NO_DECISION
from n3.rhythm import NodeCard, parse_heartbeat
from n3.parts import VALID_PEER
from n3.runtime import SENT_NOTHING, SENT_PORTS
from n3.sim import same_kind
from tests.helpers import PEERS, SENDER, bank_demo, light, steady, on_runtime
from tests.test_plugin_conv import smooth_images
from tests.test_resolver import codes_of, resolver_parts

DEVICE = 50


def kinds(frames):
    return [Header.unpack(f).kind for f in frames]


def test_a_device_with_one_node_sends_its_ports_and_a_heartbeat_after_twenty_silent_ticks():
    device, scene = Device(DEVICE, nodes=[on_runtime(steady())]), smooth_images(1, seed=80)[0]
    ticks = [device.step({SENDER: scene}) for _ in range(22)]
    assert [kinds(t.frames) for t in ticks] == [[KIND_PORTS]] + [[]] * 19 + [[KIND_HEARTBEAT], []]
    header, entries = parse_heartbeat(ticks[20].frames[0])
    assert (header.sender_id, header.node_type, header.sequence, header.confidence, header.kind, header.trace_id) == (
        DEVICE, SENDER_DEVICE, 0, 0, KIND_HEARTBEAT, 20)
    assert len(ticks[20].frames[0]) == 27 and [(e.sender_id, e.sender_type) for e in entries] == [(SENDER, SENDER_NODE)]
    card = NodeCard.unpack(entries[0].card)
    assert (card.uptime, card.messages_sent, card.heartbeat_period) == (21, 1, 20) and entries[0].card == ticks[20].nodes[SENDER].card
    assert [t.nodes[SENDER].sent for t in ticks] == [SENT_PORTS] + [SENT_NOTHING] * 21


def test_two_nodes_on_one_device_tick_together_and_share_one_heartbeat():
    still, moving = steady(), same_kind(steady(), PEERS[1])
    device = Device(DEVICE, nodes=[on_runtime(moving), on_runtime(still)])
    scenes, scene = smooth_images(22, seed=81), smooth_images(1, seed=82)[0]
    ticks = [device.step({SENDER: scene, PEERS[1]: s}) for s in scenes]
    assert all(t.nodes[PEERS[1]].sent == SENT_PORTS for t in ticks)       # node 3 speaks every tick, node 1 once
    assert [k for k, t in enumerate(ticks) if KIND_HEARTBEAT in kinds(t.frames)] == [20]
    assert kinds(ticks[20].frames) == [KIND_PORTS, KIND_HEARTBEAT]          # the nodes' messages go first
    assert [e.sender_id for e in parse_heartbeat(ticks[20].frames[1])[1]] == [SENDER, PEERS[1]]


def test_a_node_hears_its_siblings_one_tick_later():
    device = Device(DEVICE, nodes=[on_runtime(steady()), on_runtime(same_kind(steady(), PEERS[1]))])
    scenes = smooth_images(2, seed=83)
    first = device.step({SENDER: scenes[0], PEERS[1]: scenes[0]})
    second = device.step({SENDER: scenes[1], PEERS[1]: scenes[1]})
    assert not first.nodes[SENDER].valid & VALID_PEER                      # nothing of node 3's yet
    assert second.nodes[SENDER].valid & VALID_PEER and second.nodes[PEERS[1]].valid & VALID_PEER


def test_a_resolver_hears_its_own_devices_node_in_the_same_tick():
    parts = resolver_parts()
    device = Device(DEVICE, nodes=[on_runtime(steady())], resolvers=[on_runtime(parts)])
    tick = device.step({SENDER: smooth_images(1, seed=84)[0]})
    expected = int(decide(parts.receiver, pool(parts.receiver, codes_of(tick.frames[:1])))[0][0])
    assert kinds(tick.frames) == [KIND_PORTS, KIND_DECISION]
    assert (tick.resolvers[parts.policy.sender_id].decision, tick.resolvers[parts.policy.sender_id].used) == (expected, 1)


def test_the_device_beats_at_the_quickest_rhythm_it_hosts():
    quick = replace(resolver_parts(), policy=ResolverPolicy(21, 1, 10, 7))
    device = Device(DEVICE, nodes=[on_runtime(steady())], resolvers=[on_runtime(quick)])
    scene = smooth_images(1, seed=85)[0]
    ticks = [device.step({SENDER: scene}) for _ in range(12)]
    beats = [k for k, t in enumerate(ticks) if KIND_HEARTBEAT in kinds(t.frames)]
    assert beats == [10]                                                     # ten ticks after the decision went out
    entries = parse_heartbeat(ticks[10].frames[-1])[1]
    assert [(e.sender_id, e.sender_type, e.card[12]) for e in entries] == [(SENDER, SENDER_NODE, 7), (21, SENDER_RESOLVER, 7)]


def test_a_calibration_update_counts_as_its_node_speaking():
    device, scene = Device(DEVICE, nodes=[on_runtime(steady())]), smooth_images(1, seed=86)[0]
    beats = []
    for k in range(32):
        if k == 10:
            assert len(device.publish_calibration(SENDER)) == 3              # 252 units: three fragments
        beats += [k] if KIND_HEARTBEAT in kinds(device.step({SENDER: scene}).frames) else []
    assert beats == [30]


def test_a_device_refuses_two_senders_with_one_id_and_inputs_for_nobody():
    with pytest.raises(ValueError):
        Device(DEVICE, nodes=[on_runtime(steady()), on_runtime(steady())])
    with pytest.raises(ValueError):
        Device(SENDER, nodes=[on_runtime(steady())])                         # the device's id is taken
    with pytest.raises(ValueError):
        Device(DEVICE)
    device = Device(DEVICE, nodes=[on_runtime(steady())])
    with pytest.raises(ValueError):
        device.step({})                                                      # node 1 has no input
    assert device.ticks == 0


# --- the night: health and the readers (16g) ------------------------------------------------------------------------

LEFT, RIGHT, READER = (4, 5), (6, 7), 21


def light_pair(senders):
    """Two leaky-bank light nodes on one sensor: the quicker bank and the slower (bank_demo's shadow)."""
    quick = replace(bank_demo()[0], head=None, canaries=None, shadow=None)
    slow = replace(quick, front=bank_demo()[0].shadow)
    return [replace(p, policy=replace(p.policy, sender_id=s)) for p, s in zip((quick, slow), senders)]


def light_device(day_ticks, commissioning_nights=1):
    """The demo's device: two light sensors, each read by two nodes, and a natural reader hearing all four."""
    parts = light_pair(LEFT) + light_pair(RIGHT)
    nodes = [on_runtime(p) for p in parts]
    tables = tuple(SenderTable(p.policy.sender_id, g, *table_of(p.calibration)) for g, p in enumerate(parts))
    units = sum(len(t.gain) for t in tables)
    reader = on_runtime(ResolverParts(Receiver(tables, np.zeros((units, 2), np.int8), np.zeros(2, np.int32)),
                                    ResolverPolicy(READER, 1, 20, 20), Learning.natural()))
    inputs = {**dict.fromkeys(LEFT, "left"), **dict.fromkeys(RIGHT, "right")}
    return Device(DEVICE, nodes, [reader], HealthSettings(inputs, day_ticks, commissioning_nights)), reader


def live_day(device, reader, day, ticks, dead=()):
    """One day of both sensors (the right one 20 ticks behind); the LED on when the left is dim, a press on every
    seventh tick the reader is wrong. A dead sensor reads one value."""
    left, right = light(ticks, seed=day), light(ticks + 20, seed=100 + day)[20:]
    for t in range(ticks):
        frames = {"left": left[t], "right": np.full((1, 1), 120, np.uint8) if "right" in dead else right[t]}
        device.step({s: frames["left" if s in LEFT else "right"] for s in LEFT + RIGHT})
        if reader.decision not in (NO_DECISION, int(left[t, 0, 0] < 120)) and t % 7 == 0:
            reader.wrong()


def test_at_night_a_device_names_a_dead_sensor_mutes_its_nodes_in_its_readers_and_refits_them():
    device, reader = light_device(600)
    reports = []
    for day in range(3):
        live_day(device, reader, day, 600, dead=("right",) if day == 2 else ())
        reports.append(device.night())
    assert [r.named for r in reports] == [[], [], ["right"]] and reports[2].muted == list(RIGHT)
    assert reader.muted == set(RIGHT)
    right = slice(reader.readout.weights.shape[0] // 2, None)
    assert not reader.readout.weights[right].any() and reader.readout.weights[:right.start].any()


def test_without_health_the_night_refits_the_natural_readers_alone():
    device, reader = light_device(600)
    device.health = None
    live_day(device, reader, 0, 300)
    before = reader.readout.weights.copy()
    assert device.night() is None and np.array_equal(reader.readout.weights, before)


def test_health_settings_name_an_input_for_each_node_and_nothing_else():
    nodes = [on_runtime(p) for p in light_pair(LEFT)]
    with pytest.raises(ValueError, match="input"):
        Device(DEVICE, nodes, health=HealthSettings({LEFT[0]: "left"}, 600, 1))
    with pytest.raises(ValueError, match="input"):
        Device(DEVICE, nodes, health=HealthSettings({**dict.fromkeys(LEFT, "left"), 9: "left"}, 600, 1))
