"""arithmetic.md section 16: a node's tick, end to end."""
from dataclasses import replace

import numpy as np
import pytest

from n3.message import KIND_HEARTBEAT, KIND_PORTS, NODE_IMAGERY, parse_message
from n3.rhythm_machine import FLAG_CALIBRATING, FLAG_CANARY, FLAG_PEER, FLAG_SHADOW, NodeCard, parse_heartbeat
from n3.runtime import SENT_HEARTBEAT, SENT_NOTHING, SENT_PORTS, VALID_CROSS, VALID_PEER, NodeRuntime, from_bundle, to_bundle
from tests.helpers import PEERS, SENDER, demo, heard_for, noisy, steady
from tests.test_core import smooth_images


def test_the_first_tick_sends_and_an_unchanged_scene_stays_silent_until_the_heartbeat():
    parts = demo()[0]
    runtime, scene = NodeRuntime(parts), smooth_images(1, seed=20)[0]
    reports = [runtime.step(scene) for _ in range(22)]
    assert [r.sent for r in reports] == [SENT_PORTS] + [SENT_NOTHING] * 19 + [SENT_HEARTBEAT, SENT_NOTHING]
    header, ports = parse_message(reports[0].out)
    assert len(reports[0].out) == 138 and (header.sender_id, header.node_type, header.sequence, header.kind, header.trace_id) == (SENDER, NODE_IMAGERY, 0, KIND_PORTS, 0)
    assert header.confidence == reports[0].confidence and reports[1].out == b""
    beat, card = parse_heartbeat(reports[20].out)
    assert (beat.sequence, beat.kind, beat.trace_id) == (1, KIND_HEARTBEAT, 20)
    assert (card.uptime, card.messages_sent, card.heartbeat_period, card.core_version, card.shadow_version) == (21, 1, 20, 2, 1)
    assert card.flags & FLAG_CALIBRATING and card.pack() == reports[20].card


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
    assert runtime.step(scenes[2], [b"junk", heard[2][2][:50], heard[2][2]]).valid == VALID_CROSS
    assert runtime.step(scenes[2]).valid == 0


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


def test_canaries_notice_the_adapted_core_and_rollback_restores_the_node_exactly():
    parts = demo()[0]
    runtime, scenes = NodeRuntime(parts), smooth_images(5, seed=25)
    for scene in scenes:
        runtime.step(scene)
    assert runtime.check_canaries() > parts.canaries.threshold and NodeCard.unpack(runtime.card().pack()).flags & FLAG_CANARY
    runtime.rollback()
    assert runtime.check_canaries() == 0
    original = NodeRuntime(replace(parts, core=parts.shadow))
    restored = [runtime.step(s) for s in scenes]
    reference = [original.step(s) for s in scenes]
    assert [(r.cls, r.novelty) for r in restored] == [(r.cls, r.novelty) for r in reference]
    card = NodeCard.unpack(restored[-1].card)
    assert card.flags & FLAG_SHADOW and not card.flags & FLAG_CANARY and card.core_version == card.shadow_version == 1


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
