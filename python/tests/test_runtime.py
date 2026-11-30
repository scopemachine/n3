"""arithmetic.md section 16: a node's tick, end to end."""
from dataclasses import replace

import numpy as np
import pytest

from n3.front import FrontError, make_front, port_units, run_front, start_front, step_front
from n3.head import head_logits, read_head
from n3.maintain import canary_distance
from n3.message import KIND_HEARTBEAT, KIND_PORTS, SENDER_DEVICE, SENDER_NODE, Header, build_message, parse_message
from n3.monitor import input_hash
from n3.plugins.conv import CONV, PORT_COLUMNAR, PORT_WIDE
from n3.plugins.leaky_bank import LEAKY_BANK, LeakyBankParams
from n3.rhythm import (FLAG_CALIBRATING, FLAG_CANARY, FLAG_FRONT, FLAG_PEER, FLAG_SHADOW, FLAG_STUCK, Entry, NodeCard,
                       build_heartbeat)
from n3.runtime import SENT_NOTHING, SENT_PORTS, VALID_CROSS, VALID_PEER, NodeRuntime, from_bundle, to_bundle
from tests.helpers import BANK_SHIFTS, PARTNER, PEERS, SENDER, bank_demo, demo, heard_for, light, noisy, steady
from tests.test_plugin_conv import smooth_images


def test_the_first_tick_sends_and_an_unchanged_scene_stays_silent():
    parts = steady()
    runtime, scene = NodeRuntime(parts), smooth_images(1, seed=20)[0]
    reports = [runtime.step(scene) for _ in range(22)]
    assert [r.sent for r in reports] == [SENT_PORTS] + [SENT_NOTHING] * 21     # heartbeats are the device's (16c)
    header, ports = parse_message(reports[0].out)
    assert len(reports[0].out) == 138 and (header.sender_id, header.node_type, header.sequence, header.kind, header.trace_id) == (SENDER, SENDER_NODE, 0, KIND_PORTS, 0)
    assert header.confidence == reports[0].confidence and reports[1].out == b""
    card = NodeCard.unpack(reports[20].card)
    assert (card.uptime, card.messages_sent, card.heartbeat_period, card.front_version, card.shadow_version) == (21, 1, 20, 2, 1)
    assert card.flags & FLAG_CALIBRATING


def test_a_changed_scene_or_a_changed_class_sends():
    parts = steady()
    runtime, scenes = NodeRuntime(parts), smooth_images(12, seed=21)
    assert [runtime.step(s).sent for s in scenes] == [SENT_PORTS] * 12
    never = NodeRuntime(replace(parts, policy=replace(parts.policy, change_threshold=2 ** 32 - 1)))
    reports = [never.step(s) for s in scenes]
    classes = [r.cls for r in reports]
    assert len(set(classes)) > 1                                             # the scenes differ in class
    assert [r.sent == SENT_PORTS for r in reports[1:]] == [a != b for a, b in zip(classes[1:], classes[:-1])]


def test_listening_gives_peer_deviation_and_cross_modal_distance_only_when_someone_is_heard():
    parts = steady()
    runtime, scenes = NodeRuntime(parts), smooth_images(3, seed=22)
    heard = heard_for(scenes)
    full = runtime.step(scenes[0], heard[0])
    assert full.valid == VALID_PEER | VALID_CROSS and full.peer_deviation > 0 and full.cross_distance > 0
    assert runtime.step(scenes[1], heard[1][:2]).valid == VALID_PEER          # the partner is missing
    only_partner = runtime.step(scenes[2], [b"junk", heard[2][2][:50], heard[2][2]])
    assert only_partner.sent == SENT_PORTS and only_partner.valid == VALID_PEER | VALID_CROSS  # peers kept from tick 1
    assert runtime.step(scenes[2]).valid == 0                                  # nothing sent, nobody heard


def test_a_message_from_another_scene_is_further_away_than_one_from_the_same_scene():
    parts = steady()
    scenes = smooth_images(40, seed=23)
    heard = heard_for(scenes)
    same, other = NodeRuntime(parts), NodeRuntime(parts)
    matched = [same.step(s, h) for s, h in zip(scenes, heard)]
    mismatched = [other.step(s, h) for s, h in zip(scenes, heard[1:] + heard[:1])]
    assert np.median([r.peer_deviation for r in mismatched]) > 3 * np.median([r.peer_deviation for r in matched])
    assert np.median([r.cross_distance for r in mismatched]) > 1.5 * np.median([r.cross_distance for r in matched])


def test_a_faulty_peer_raises_the_alarm_and_muting_it_moves_to_the_level_without_it():
    parts = steady()
    runtime, scenes = NodeRuntime(parts), smooth_images(60, seed=24)
    good = heard_for(scenes)
    bad = [[m] + h[1:] for m, h in zip([h[0] for h in heard_for(255 - scenes)], good)]      # peer 2 sees something else
    reports = [runtime.step(s, h) for s, h in zip(scenes, good[:20] + bad[20:])]
    fired = [k for k, r in enumerate(reports) if r.fired & 2]
    assert fired and 20 < fired[0] < 35 and NodeCard.unpack(reports[fired[0]].card).flags & FLAG_PEER
    runtime.mute(PEERS[0])
    alarm = runtime.alarms[1]
    assert (alarm.usual, alarm.threshold) == parts.alarms[1].levels[1] and not alarm.active and alarm.run == 0
    after = [runtime.step(s, h) for s, h in zip(scenes, bad)]
    assert not any(r.fired & 2 for r in after) and all(r.valid & VALID_PEER for r in after)
    runtime.mute(PEERS[1])                                                   # nobody left: no level is known
    assert not runtime.alarms[1].calibrated and not runtime.step(scenes[0], bad[0]).valid & VALID_PEER
    with pytest.raises(ValueError):
        runtime.mute(77)


def test_the_first_tick_checks_the_canaries_and_a_failed_check_rolls_back_exactly():
    parts = demo()[0]                                                        # starts on an adapted (damaged) front
    runtime, scenes = NodeRuntime(parts), smooth_images(5, seed=25)
    restored = [runtime.step(s) for s in scenes]
    assert runtime.on_shadow and runtime.canary_drift > parts.canaries.threshold
    card = NodeCard.unpack(restored[0].card)
    assert card.flags & FLAG_SHADOW and card.flags & FLAG_CANARY            # the card shows what happened
    original = NodeRuntime(replace(parts, front=parts.shadow))
    reference = [original.step(s) for s in scenes]
    assert [(r.cls, r.novelty) for r in restored] == [(r.cls, r.novelty) for r in reference]
    assert runtime.check_canaries() == 0 and not NodeCard.unpack(runtime.card().pack()).flags & FLAG_CANARY
    assert NodeCard.unpack(runtime.card().pack()).front_version == 1


def test_an_installed_front_is_checked_before_it_is_used():
    runtime, scenes = NodeRuntime(steady()), smooth_images(3, seed=48)
    runtime.step(scenes[0])
    good = runtime.front
    runtime.install(demo()[0].front)                                         # a bad update arrives
    assert runtime.front is not good and runtime.parts.shadow is good and not runtime.on_shadow
    runtime.step(scenes[1])
    assert runtime.on_shadow and runtime.front is good


def test_a_peer_alarm_makes_the_node_check_its_canaries_on_the_next_tick():
    parts = steady()
    runtime, scenes = NodeRuntime(parts), smooth_images(60, seed=24)
    runtime.step(scenes[0])                                                 # the first check passes
    runtime.parts = replace(runtime.parts, front=demo()[0].front)             # silent damage: nothing checks it yet
    good = heard_for(scenes)
    bad = [[m] + h[1:] for m, h in zip([h[0] for h in heard_for(255 - scenes)], good)]
    on_shadow = []
    for s, h in zip(scenes[1:], good[1:20] + bad[20:]):
        report = runtime.step(s, h)
        on_shadow.append((report.fired & 6 != 0, runtime.on_shadow))
        if runtime.on_shadow:
            break
    first_alarm = next(k for k, (fired, _) in enumerate(on_shadow) if fired)
    assert not any(shadow for _, shadow in on_shadow[:first_alarm + 1])     # not before the alarm
    assert on_shadow[first_alarm + 1][1]                                    # checked and rolled back on the next tick


def test_recalibrate_makes_every_alarm_calibrate_again_on_site():
    runtime = NodeRuntime(steady())                                         # its peer levels are preset
    assert runtime.alarms[1].calibrated
    runtime.recalibrate()
    assert not any(a.calibrated for a in runtime.alarms)
    assert NodeCard.unpack(runtime.card().pack()).flags & FLAG_CALIBRATING


def test_the_calibrating_flag_counts_only_alarms_that_have_a_source():
    lone = NodeRuntime(replace(steady(), peers=None, projections=None))
    lone.recalibrate()                                                      # its bundle had preset peer levels
    scenes = smooth_images(31, seed=49)
    reports = [lone.step(s) for s in scenes]                                # novelty calibrates on 30 sends
    assert lone.alarms[0].calibrated and not lone.alarms[1].calibrated
    assert not NodeCard.unpack(reports[-1].card).flags & FLAG_CALIBRATING   # no peers: nothing left to calibrate


def test_unmute_takes_a_peer_back_and_rebases_to_the_level_for_whoever_is_still_out():
    parts = steady()
    runtime, levels = NodeRuntime(parts), parts.alarms[1].levels
    peer = runtime.alarms[1]
    runtime.mute(PEERS[0])
    assert (runtime.alarms[1].usual, runtime.alarms[1].threshold) == levels[1]
    runtime.unmute(PEERS[0])
    assert (runtime.alarms[1].usual, runtime.alarms[1].threshold) == levels[0] and runtime.muted == set()
    runtime.mute(PEERS[0])
    runtime.mute(PEERS[1])
    assert not runtime.alarms[1].calibrated                                 # two out: no level is known
    runtime.unmute(PEERS[1])
    assert (runtime.alarms[1].usual, runtime.alarms[1].threshold) == levels[1]
    runtime.unmute(PARTNER)                                                 # not muted: nothing happens
    with pytest.raises(ValueError):
        runtime.unmute(77)
    assert peer is runtime.alarms[1]


def test_a_node_survives_its_bundle():
    parts = demo()[0]
    data = to_bundle(parts)
    again = from_bundle(data)
    assert to_bundle(again) == data
    scenes = smooth_images(8, seed=26)
    heard = heard_for(scenes)
    a, b = NodeRuntime(parts), NodeRuntime(again)
    assert [a.step(s, h) for s, h in zip(scenes, heard)] == [b.step(s, h) for s, h in zip(scenes, heard)]


def test_a_node_without_peers_or_shadow_still_ticks():
    parts = replace(demo()[0], peers=None, projections=None, shadow=None, canaries=None)
    runtime = NodeRuntime(from_bundle(to_bundle(parts)))
    assert runtime.step(noisy(smooth_images(1)[0], 1), [b"anything"]).valid == 0
    with pytest.raises(ValueError):
        runtime.rollback()
    with pytest.raises(ValueError):
        runtime.check_canaries()


# --- the novelty alarm on transmissions, a late peer, a stuck input (arithmetic.md, sections 12, 12b and 16) ---------

def test_the_novelty_alarm_takes_a_value_only_on_ticks_that_send_a_ports_message():
    parts = steady()                                            # its alarms calibrate on 30 values
    runtime, scenes = NodeRuntime(parts), smooth_images(31, seed=40)
    held = [runtime.step(noisy(scenes[0], k, sd=0.5)) for k in range(40)]
    assert sum(r.sent == SENT_PORTS for r in held) < 30
    assert not runtime.alarms[0].calibrated                              # 40 ticks, but fewer than 30 values
    changing = [runtime.step(s) for s in scenes[1:]]
    assert all(r.sent == SENT_PORTS for r in changing)
    assert runtime.alarms[0].calibrated


def test_a_peer_message_that_arrives_a_tick_late_reads_as_if_it_had_come_on_time():
    parts = steady()
    scenes = smooth_images(2, seed=41)
    heard = heard_for(scenes)
    on_time = NodeRuntime(parts).step(scenes[0], heard[0])
    late = NodeRuntime(parts)
    late.step(scenes[0])
    report = late.step(scenes[1], heard[0])                    # the scene changed; the peers' messages are about the last one
    assert report.valid == VALID_PEER | VALID_CROSS
    assert (report.peer_deviation, report.cross_distance) == (on_time.peer_deviation, on_time.cross_distance)
    elsewhere = NodeRuntime(parts).step(scenes[1], heard[0])
    assert elsewhere.peer_deviation > report.peer_deviation    # without the tick before, it is a disagreement


def test_an_input_that_stays_identical_raises_the_stuck_flag_and_a_living_one_never_does():
    runtime, scene = NodeRuntime(steady()), smooth_images(1, seed=42)[0]
    reports = [runtime.step(scene) for _ in range(22)]               # heartbeat_ticks = 20
    flags = [NodeCard.unpack(r.card).flags & FLAG_STUCK for r in reports]
    assert not any(flags[:20]) and all(flags[20:])
    assert not NodeCard.unpack(runtime.step(noisy(scene, 1, sd=0.5)).card).flags & FLAG_STUCK
    living = NodeRuntime(steady())
    assert not any(NodeCard.unpack(living.step(noisy(scene, k, sd=0.5)).card).flags & FLAG_STUCK for k in range(30))


def test_the_stuck_rule_takes_its_ticks_and_leaves_an_input_at_rest_alone():
    stuck = lambda report: bool(NodeCard.unpack(report.card).flags & FLAG_STUCK)
    parts, scene = steady(), smooth_images(1, seed=42)[0]
    five = replace(parts, policy=replace(parts.policy, stuck_ticks=5))
    runtime = NodeRuntime(five)
    assert [stuck(runtime.step(scene)) for _ in range(7)] == [False] * 5 + [True] * 2
    resting = replace(five, policy=replace(five.policy, rest_low=0, rest_high=10))
    dark = np.full_like(scene, 3)                                     # a sensor resting in the dark: constant, healthy
    runtime = NodeRuntime(resting)
    assert not any(stuck(runtime.step(dark)) for _ in range(30))
    almost = dark.copy()
    almost.flat[0] = 11                                               # one byte outside the rest range: not resting
    runtime = NodeRuntime(resting)
    assert [stuck(runtime.step(almost)) for _ in range(7)] == [False] * 5 + [True] * 2


def test_the_input_hash_is_fnv_1a_over_the_bytes_in_order():
    assert input_hash(np.zeros((0,), np.uint8)) == 2166136261
    assert input_hash(np.frombuffer(b"a", np.uint8)) == 0xE40C292C          # the published FNV-1a 32 test value
    assert input_hash(np.frombuffer(b"foobar", np.uint8)) == 0xBF9CF968


def test_sense_listen_and_finish_are_the_tick_in_three_phases():
    parts = demo()[0]
    scenes = np.repeat(smooth_images(8, seed=43), 3, axis=0)
    heard = heard_for(scenes)
    whole, phased = NodeRuntime(parts), NodeRuntime(parts)
    for scene, h in zip(scenes, heard):
        a = whole.step(scene, h)
        ports = phased.sense(scene)
        phased.listen(h)
        b = phased.finish()
        assert a == b and ports == (b.out if b.sent == SENT_PORTS else b"")
    with pytest.raises(RuntimeError):
        phased.finish()                                                  # a tick is finished once


# --- peer deviation on the node's own transmissions, against kept peer messages (arithmetic.md, section 12) ---------

def test_peer_deviation_takes_a_value_only_on_ticks_where_the_node_sends():
    parts = steady()
    runtime, scene = NodeRuntime(parts), smooth_images(1, seed=44)[0]
    heard = heard_for(np.repeat(scene[None], 6, axis=0))
    reports = [runtime.step(scene, h) for h in heard]                     # the peers chatter, the node's view stays
    assert [r.sent for r in reports] == [SENT_PORTS] + [SENT_NOTHING] * 5
    assert reports[0].valid & VALID_PEER and not any(r.valid & VALID_PEER for r in reports[1:])
    assert all(r.valid & VALID_CROSS for r in reports)                    # the partner is still compared when heard


def test_a_send_tick_uses_the_last_message_kept_from_each_peer():
    parts = steady()
    scenes = smooth_images(2, seed=45)
    heard = heard_for(scenes)
    on_time = NodeRuntime(parts)
    on_time.step(scenes[0])
    reference = on_time.step(scenes[1], heard[1])
    kept = NodeRuntime(parts)
    kept.step(scenes[0], heard[1][:2])                                      # the peers' messages arrive early
    report = kept.step(scenes[1])                                           # nobody heard, but the node sends
    assert report.sent == SENT_PORTS and report.valid == VALID_PEER
    assert report.peer_deviation == reference.peer_deviation


def test_a_kept_message_expires_when_its_peer_falls_silent_and_a_heartbeat_keeps_it_alive():
    parts = steady()                                                        # heartbeat_ticks = 20: expiry after 40
    scenes = smooth_images(43, seed=46)
    heard = heard_for(scenes[:1])[0][:2]
    silent, beating = NodeRuntime(parts), NodeRuntime(parts)
    silent.step(scenes[0], heard)
    beating.step(scenes[0], heard)
    card = NodeCard(1, 0, 21, 1, 0, 0, 20, 32, 32, 32).pack()
    beats = [build_heartbeat(Header(50, SENDER_DEVICE, 0, 0, KIND_HEARTBEAT, 20), [Entry(p, SENDER_NODE, card) for p in PEERS])]
    for k, scene in enumerate(scenes[1:41], start=1):
        assert silent.step(scene).valid & VALID_PEER                        # still fresh up to 40 ticks
        beating.step(scene, beats if k == 30 else ())
    assert not silent.step(scenes[41]).valid & VALID_PEER                   # 41 ticks without a word: expired
    assert beating.step(scenes[41]).valid & VALID_PEER                      # the heartbeat at 30 renewed it


def test_a_muted_peer_is_left_out_of_the_kept_messages():
    parts = steady()
    scenes = smooth_images(2, seed=47)
    heard = heard_for(scenes[:1])[0][:2]
    runtime = NodeRuntime(parts)
    runtime.step(scenes[0], heard)
    runtime.mute(PEERS[0])
    runtime.mute(PEERS[1])
    assert not runtime.step(scenes[1]).valid & VALID_PEER


def test_a_frame_of_the_wrong_shape_or_type_is_refused_and_changes_nothing():
    runtime, scene = NodeRuntime(steady()), smooth_images(1, seed=52)[0]
    for wrong in (scene[:10], scene.astype(np.float32), scene[..., None].repeat(2, axis=2), None):
        with pytest.raises(ValueError):
            runtime.step(wrong)
    assert runtime.counters.ticks == 0 and runtime.step(scene).sent == SENT_PORTS


# --- a node decides only for itself (arithmetic.md, section 16) ----------------------------------------------------

def test_a_node_whose_listening_rule_has_a_readout_is_refused():
    parts = steady()
    readout = np.ones((parts.peers.weights.shape[0], 4), np.int8)
    with pytest.raises(ValueError):
        NodeRuntime(replace(parts, peers=replace(parts.peers, weights=readout, bias=np.zeros(4, np.int32))))


def test_a_check_spread_over_ticks_decides_with_its_last_canary():
    parts = demo()[0]                                                        # 3 canaries; starts on a damaged front
    whole = NodeRuntime(parts).check_canaries()
    runtime, scenes = NodeRuntime(parts), smooth_images(4, seed=26)
    runtime.canary_budget = 1                                               # one canary per tick
    shadow = []
    for s in scenes:
        runtime.step(s)
        shadow.append(runtime.on_shadow)
    assert shadow == [False, False, True, True] and runtime.canary_drift == whole


def test_the_measurement_adds_up_and_the_decision_needs_the_front_it_measured():
    parts = demo()[0]
    runtime = NodeRuntime(parts)
    head, canaries = parts.head, parts.canaries
    whole = canary_distance(parts.front, head, canaries, 0, 3)
    assert canary_distance(parts.front, head, canaries, 0, 1) + canary_distance(parts.front, head, canaries, 1, 2) == whole
    with pytest.raises(ValueError):
        canary_distance(parts.front, head, canaries, 2, 2)                    # beyond the canaries
    assert runtime.decide_canaries(whole, shadow=True) is None and not runtime.on_shadow    # measured another front
    assert runtime.decide_canaries(whole, shadow=False) == NodeRuntime(parts).check_canaries() and runtime.on_shadow


def test_the_head_reads_the_port_its_bundle_names():
    from n3.front import port_units, run_front
    from n3.head import Head, head_logits, read_head
    parts = steady()
    wide = parts.front.declared.ports[1]
    rng = np.random.default_rng(3)
    head = Head(rng.integers(-3, 4, (wide.units, 3)).astype(np.int8), np.zeros(3, np.int32), 1, 12, port=PORT_WIDE)
    runtime, scene = NodeRuntime(replace(parts, head=head, canaries=None)), smooth_images(1, seed=21)[0]
    report = runtime.step(scene)
    units = run_front(parts.front, scene[None])
    assert report.cls == int(read_head(head, head_logits(head, port_units(parts.front, units, PORT_WIDE)))[0][0])


class Flaky:
    """conv, but while `breaking` its first unit falls below its range."""
    name, version, breaking = CONV.name, CONV.version, False

    def step(self, params, x_u8):
        units = [np.array(u) for u in CONV.step(params, x_u8)]
        if self.breaking:
            units[0][:, 0] = -1
        return units


def flags(runtime):
    return NodeCard.unpack(runtime.card().pack()).flags


def test_a_front_that_fails_a_step_is_flagged_until_the_node_changes_front():
    flaky, parts = Flaky(), demo()[0]
    parts = replace(parts, front=replace(parts.front, plugin=flaky), shadow=replace(parts.shadow, plugin=flaky))
    runtime, scenes = NodeRuntime(parts), smooth_images(3, seed=60)
    flaky.breaking = True
    with pytest.raises(FrontError):
        runtime.check_canaries()                                             # on a canary
    assert flags(runtime) & (FLAG_FRONT | FLAG_SHADOW) == FLAG_FRONT
    runtime.rollback()
    assert flags(runtime) & (FLAG_FRONT | FLAG_SHADOW) == FLAG_SHADOW         # another front: not flagged
    flaky.breaking = False
    runtime.step(scenes[0])
    assert not flags(runtime) & FLAG_FRONT
    flaky.breaking, ticks = True, runtime.counters.ticks
    with pytest.raises(FrontError):
        runtime.step(scenes[1])
    assert runtime.counters.ticks == ticks and flags(runtime) & FLAG_FRONT   # the tick did not happen
    flaky.breaking = False
    runtime.step(scenes[2])
    assert flags(runtime) & FLAG_FRONT                                       # the front in use broke its contract once
    runtime.rollback()
    assert flags(runtime) & FLAG_FRONT                                       # already on it: the same front
    runtime.install(parts.front)
    assert not flags(runtime) & FLAG_FRONT


def renamed(data, ids):
    header, ports = parse_message(data)
    return build_message(header, [(ids[p], codes) for p, codes in ports.items()])


def test_a_peer_is_heard_whatever_port_ids_its_front_declares():
    scenes = smooth_images(3, seed=61)
    heard = heard_for(scenes)
    other_ids = [[renamed(m, {PORT_COLUMNAR: 3, PORT_WIDE: 254}) for m in tick] for tick in heard]
    as_sent = [NodeRuntime(steady()).step(s, h) for s, h in zip(scenes, heard)]
    as_renamed = [NodeRuntime(steady()).step(s, h) for s, h in zip(scenes, other_ids)]
    assert as_renamed[0].valid == VALID_PEER | VALID_CROSS
    assert [(r.peer_deviation, r.cross_distance) for r in as_renamed] == [(r.peer_deviation, r.cross_distance) for r in as_sent]



# --- a front that keeps a state (front.md, 6) ------------------------------------------------------------------------

def classes_of(parts, front, inputs):
    """The head's classes for inputs run in order through `front` from a fresh state."""
    units = run_front(front, inputs)
    return read_head(parts.head, head_logits(parts.head, port_units(front, units, parts.head.port)))[0].tolist()


def test_a_stateful_front_carries_its_state_from_tick_to_tick():
    parts, _ = bank_demo()
    runtime, stream = NodeRuntime(replace(parts, canaries=None)), light(120, seed=3)
    classes = [runtime.step(x).cls for x in stream]
    assert classes == classes_of(parts, parts.front, stream) and {0, 1} <= set(classes)    # rises and falls
    assert runtime.front_state == step_front(parts.front, stream, start_front(parts.front))[1]


class Brittle:
    """The leaky bank, but while `breaking` its level unit leaves its range."""
    name, version, breaking = LEAKY_BANK.name, LEAKY_BANK.version, False

    def start(self, params):
        return LEAKY_BANK.start(params)

    def step(self, params, x_u8, state):
        units, after = LEAKY_BANK.step(params, x_u8, state)
        if self.breaking:
            units = (units[0] + units[0].max() + 2 ** 16,) + units[1:]
        return units, after


def test_a_failed_step_leaves_the_fronts_state_as_it_was():
    brittle, parts = Brittle(), replace(bank_demo()[0], canaries=None, shadow=None)
    runtime, twin = NodeRuntime(replace(parts, front=replace(parts.front, plugin=brittle))), NodeRuntime(parts)
    stream = light(60, seed=4)
    for x in stream[:30]:
        runtime.step(x), twin.step(x)
    state, brittle.breaking = runtime.front_state, True
    with pytest.raises(FrontError):
        runtime.step(stream[30])
    assert runtime.front_state == state
    brittle.breaking = False
    assert [runtime.step(x).cls for x in stream[30:]] == [twin.step(x).cls for x in stream[30:]]
    assert runtime.front_state == twin.front_state


def test_a_front_starts_fresh_whenever_it_becomes_the_active_one():
    parts, _ = bank_demo()
    runtime, stream = NodeRuntime(replace(parts, canaries=None)), light(50, seed=5)
    assert runtime.front_state == start_front(parts.front)
    for x in stream:
        runtime.step(x)
    assert runtime.front_state != start_front(parts.front)
    runtime.rollback()                                                       # the shadow did not run beside it
    assert runtime.front_state == start_front(parts.shadow)
    assert runtime.step(stream[-1]).cls == classes_of(parts, parts.shadow, stream[-1:])[0]
    new = make_front(LEAKY_BANK, LeakyBankParams((1, 3, 5), (3,)))
    runtime.install(new)
    assert runtime.front_state == start_front(new)


def test_a_canary_check_leaves_the_fronts_state_alone():
    parts, _ = bank_demo()
    runtime, stream = NodeRuntime(parts), light(50, seed=6)
    for x in stream:
        runtime.step(x)
    state = runtime.front_state
    assert runtime.check_canaries() == 0 and runtime.front_state == state and not runtime.on_shadow


def test_a_failed_check_rolls_back_to_a_shadow_that_starts_fresh():
    parts, _ = bank_demo()
    numb = make_front(LEAKY_BANK, LeakyBankParams((0, 0, 0), BANK_SHIFTS[1]))               # its means never lag
    runtime, stream = NodeRuntime(replace(parts, front=numb, shadow=parts.front)), light(60, seed=7)
    classes = [runtime.step(x).cls for x in stream]
    assert runtime.on_shadow and runtime.canary_drift > parts.canaries.threshold
    assert classes == classes_of(parts, parts.front, stream)


# --- a node without a head: its readers decide (bundle.md, 5; arithmetic.md, 10) -------------------------------------

def test_a_node_without_a_head_has_no_class_and_sends_on_change_alone():
    parts, _ = bank_demo()
    headless = replace(parts, head=None, canaries=None)
    runtime, stream = NodeRuntime(headless), light(120, seed=8)
    reports = [runtime.step(x) for x in stream]
    assert {(r.cls, r.confidence) for r in reports} == {(255, 0)}
    assert all(parse_message(r.out)[0].confidence == 0 for r in reports if r.sent == SENT_PORTS)
    never = NodeRuntime(replace(headless, policy=replace(parts.policy, change_threshold=2 ** 32 - 1)))
    assert [never.step(x).sent for x in stream] == [SENT_PORTS] + [SENT_NOTHING] * (len(stream) - 1)
    assert runtime.front_state == step_front(parts.front, stream, start_front(parts.front))[1]


def test_canaries_need_a_head_to_be_read_through():
    parts, _ = bank_demo()
    with pytest.raises(ValueError, match="head"):
        NodeRuntime(replace(parts, head=None))
