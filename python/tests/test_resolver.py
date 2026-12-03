"""arithmetic.md section 16b: the resolver, a component of its own that listens, pools and decides for the network."""
from dataclasses import replace

import numpy as np
import pytest

from n3.message import (KIND_DECISION, KIND_HEARTBEAT, KIND_PORTS, SENDER_DEVICE, SENDER_NODE, SENDER_RESOLVER, Header,
                        parse_message)
from n3.policy import ResolverPolicy
from n3.receiver import Receiver, decide, pool, sender_table
from n3.parts import ResolverParts, resolver_from_bundle as from_bundle, resolver_to_bundle as to_bundle
from n3.runtime import NO_DECISION, ROLE_ACTIVE
from n3.rhythm import Entry, NodeCard, ResolverCard, build_decision, build_heartbeat, parse_decision
from tests.helpers import PARTNER, demo, heard_for, on_runtime
from tests.test_plugin_conv import smooth_images

CAMERAS, ME, TASK = (1, 2, 3), 21, 1



def resolver_parts(sender_id=ME, task=TASK, heartbeat_ticks=20, classes=4, seed=4):
    """A resolver listening to three cameras (group 0) and the microphone (group 1)."""
    node, partner = demo()[1:3]
    tables = tuple(sender_table(s, 0, node.calibrations) for s in CAMERAS) + (sender_table(PARTNER, 1, partner.calibrations),)
    rng = np.random.default_rng(seed)
    readout = rng.integers(-60, 60, (2 * len(tables[0].gain), classes)).astype(np.int8)
    return ResolverParts(Receiver(tables, readout, np.zeros(classes, np.int32)),
                         ResolverPolicy(sender_id, task, heartbeat_ticks, 20))


def heard(scenes, seed=0):
    return heard_for(scenes, seed=seed, peers=CAMERAS)


def codes_of(messages):
    out = {}
    for data in messages:
        header, ports = parse_message(data)
        out[header.sender_id] = np.concatenate([ports[p] for p in sorted(ports)])[None]
    return out


def announcement(sender_id, task=TASK, decision=2, sequence=0):
    card = ResolverCard(task, decision, ROLE_ACTIVE, 3, 10, 1, 20)
    return build_decision(Header(sender_id, SENDER_RESOLVER, sequence, 0, KIND_DECISION, 0), card)


def test_the_decision_is_the_receiver_rule_over_the_last_message_kept_from_every_fresh_sender():
    parts, scenes = resolver_parts(), smooth_images(2, seed=70)
    resolver, messages = on_runtime(parts), heard(scenes)
    first = resolver.step(messages[0])
    expected = int(decide(parts.receiver, pool(parts.receiver, codes_of(messages[0])))[0][0])
    assert (first.decision, first.used, first.role) == (expected, 4, ROLE_ACTIVE)
    later = resolver.step()                                                  # nobody heard: the kept messages stand
    assert (later.decision, later.used) == (expected, 4) and later.sent == 0


def test_with_nobody_heard_there_is_no_decision_and_nothing_is_sent():
    report = on_runtime(resolver_parts()).step()
    assert (report.decision, report.used, report.sent, report.out) == (NO_DECISION, 0, 0, b"")


def test_an_active_resolver_announces_a_new_decision_once():
    parts, scenes = resolver_parts(), smooth_images(12, seed=71)
    resolver = on_runtime(parts)
    reports = [resolver.step(m) for m in heard(scenes)]
    decisions = [r.decision for r in reports]
    assert len(set(decisions)) > 1                                           # the scenes differ in decision
    changed = [True] + [a != b for a, b in zip(decisions[1:], decisions[:-1])]
    assert [r.sent == KIND_DECISION for r in reports] == changed
    header, card = parse_decision(reports[0].out)
    assert (header.sender_id, header.node_type, header.sequence, header.kind, header.trace_id) == (ME, SENDER_RESOLVER, 0, KIND_DECISION, 0)
    assert (card.task, card.decision, card.role, card.used, card.uptime, card.decisions_sent) == (TASK, decisions[0], 1, 4, 1, 1)
    assert card.pack() == reports[0].card


def test_a_kept_message_expires_after_twice_the_heartbeat_ticks_and_a_heartbeat_that_lists_its_sender_renews_it():
    parts, scene = resolver_parts(heartbeat_ticks=5), smooth_images(1, seed=72)
    messages = heard(scene)[0]
    silent, beating = on_runtime(parts), on_runtime(parts)
    silent.step(messages)
    beating.step(messages)
    entries = [Entry(s, SENDER_NODE, NodeCard(1, 0, 5, 1, 0, 0, 20, 32, 32, 32).pack()) for s in CAMERAS + (PARTNER,)]
    beat = build_heartbeat(Header(60, SENDER_DEVICE, 0, 0, KIND_HEARTBEAT, 0), entries)
    for k in range(1, 11):
        assert silent.step().used == 4                                       # fresh up to 10 ticks
        beating.step([beat] if k == 6 else [])
    assert (silent.step().used, silent.step().decision) == (0, NO_DECISION)
    assert beating.step().used == 4


def test_a_resolver_stands_by_for_a_lower_id_of_its_task_and_takes_over_when_it_falls_silent():
    parts, messages = resolver_parts(heartbeat_ticks=5), heard(smooth_images(1, seed=73))[0]
    resolver = on_runtime(parts)
    first = resolver.step(messages + [announcement(ME - 1)])
    assert first.role == 0 and first.sent == 0 and first.decision != NO_DECISION     # it decides, silently
    quiet = [resolver.step(messages) for _ in range(10)]                    # the cameras go on talking
    assert all(r.role == 0 and r.sent == 0 for r in quiet)
    takeover = resolver.step(messages)                                       # 11 ticks without a word from 20
    assert takeover.role == ROLE_ACTIVE and takeover.sent == KIND_DECISION   # it has just become active


def test_only_a_lower_id_of_the_same_task_makes_a_resolver_stand_by():
    messages = heard(smooth_images(1, seed=74))[0]
    for other, task in ((ME + 1, TASK), (ME - 1, TASK + 1)):
        assert on_runtime(resolver_parts()).step(messages + [announcement(other, task)]).role == ROLE_ACTIVE


def test_a_heartbeat_entry_of_a_resolver_of_the_task_counts_as_hearing_it():
    messages = heard(smooth_images(1, seed=75))[0]
    card = ResolverCard(TASK, 2, 0, 3, 10, 1, 20).pack()
    beat = build_heartbeat(Header(60, SENDER_DEVICE, 0, 0, KIND_HEARTBEAT, 0), [Entry(ME - 1, SENDER_RESOLVER, card)])
    assert on_runtime(resolver_parts()).step(messages + [beat]).role == 0


def test_mute_leaves_a_sender_out_of_the_decision_and_unmute_takes_it_back():
    parts, messages = resolver_parts(), heard(smooth_images(1, seed=76))[0]
    resolver = on_runtime(parts)
    resolver.step(messages)
    resolver.mute(CAMERAS[1])
    left_out = resolver.step()
    rest = {s: c for s, c in codes_of(messages).items() if s != CAMERAS[1]}
    assert left_out.used == 3 and left_out.decision == int(decide(parts.receiver, pool(parts.receiver, rest))[0][0])
    resolver.unmute(CAMERAS[1])
    assert resolver.step().used == 4
    with pytest.raises(ValueError):
        resolver.mute(77)                                                    # not a sender it listens to


def test_strange_and_broken_messages_are_ignored():
    parts, messages = resolver_parts(), heard(smooth_images(1, seed=77))[0]
    resolver = on_runtime(parts)
    rubbish = [b"", b"\x01", messages[0][:60], bytes(range(200)), announcement(ME - 1)[:23],
               build_decision(Header(ME - 1, SENDER_RESOLVER, 0, 0, KIND_PORTS, 0), ResolverCard(TASK, 1, 1, 1, 1, 1, 20))]
    report = resolver.step(rubbish)
    assert (report.used, report.role, report.decision) == (0, ROLE_ACTIVE, NO_DECISION)
    assert resolver.step(messages).used == 4


def test_a_resolver_survives_its_bundle_and_needs_a_readout():
    parts = resolver_parts()
    back = from_bundle(to_bundle(parts))
    assert back.policy == parts.policy and np.array_equal(back.receiver.weights, parts.receiver.weights)
    messages = heard(smooth_images(1, seed=78))[0]
    assert on_runtime(back).step(messages) == on_runtime(parts).step(messages)
    blank = replace(parts.receiver, weights=np.zeros((parts.receiver.weights.shape[0], 0), np.int8), bias=np.zeros(0, np.int32))
    with pytest.raises(ValueError):
        on_runtime(replace(parts, receiver=blank))
