"""The demo network (n3.sim): who hears what within a tick, the receiver's view, and the maintenance rules the
simulation applies on top of the nodes (quarantine, canary checks and rollback)."""
import json
from dataclasses import replace
from functools import lru_cache

import numpy as np
import pytest

from n3.message import KIND_HEARTBEAT, KIND_PORTS, NODE_IMAGERY, NODE_SOUND, parse_message
from n3.node import assemble_node
from n3.receiver import Receiver, sender_table
from n3.rhythm import FLAG_CANARY, FLAG_PEER, FLAG_SHADOW, NodeCard
from n3.sim import (Member, Network, Trace, blame_first_alarm, blame_partner, blame_standout, card_fields, same_kind,
                    summarise_runs)
from tests.helpers import ALARM, PARTNER, PEERS, SENDER, demo, noisy, partner_view, steady
from tests.test_core import smooth_images

CAMERAS = (SENDER,) + PEERS
LINK_OF = {SENDER: 0, PEERS[0]: 0, PEERS[1]: 1, PARTNER: 1}


@lru_cache(maxsize=None)
def members():
    base, node, partner, experience = steady(), *demo()[1:]
    rng = np.random.default_rng(3)
    sound = assemble_node(partner, partner_view(experience), (0.3 * rng.normal(size=(216, 4)), np.zeros(4)), PARTNER,
                          NODE_SOUND, alarm=ALARM)
    cameras = tuple(Member(f"camera {s}", same_kind(base, s) if s != SENDER else base, LINK_OF[s], (0.1 * s, 0.2))
                    for s in CAMERAS)
    return cameras + (Member("microphone", sound, LINK_OF[PARTNER], (0.5, 0.9)),)


def receiver():
    node, partner = demo()[1:3]
    tables = tuple(sender_table(s, 0, node.calibrations) for s in CAMERAS) + (sender_table(PARTNER, 1, partner.calibrations),)
    units = 2 * len(tables[0].gain)
    rng = np.random.default_rng(4)
    return Receiver(tables, rng.integers(-60, 60, (units, 4)).astype(np.int8), np.zeros(4, np.int32))


def network():
    return Network(members(), receiver())


def inputs(scene, seed=0):
    return {**{s: noisy(scene, seed + s, sd=3.0) for s in CAMERAS}, PARTNER: partner_view(scene[None])[0]}


def run(net, scenes, **faults):
    return [net.step(inputs(s, k), **faults) for k, s in enumerate(scenes)]


def test_same_kind_gives_another_node_of_the_kind_that_listens_to_the_original_in_its_own_place():
    parts = steady()
    other = same_kind(parts, PEERS[0])
    assert other.policy.sender_id == PEERS[0] and other.core is parts.core
    assert sorted(t.sender_id for t in other.peers.senders) == sorted((SENDER, PEERS[1], PARTNER))
    with pytest.raises(ValueError):
        same_kind(parts, 77)                                               # not one of its peers
    with pytest.raises(ValueError):
        same_kind(parts, PARTNER)                                          # a partner, not of its kind


# --- delivery ------------------------------------------------------------------------------------------------------

def test_the_first_tick_everyone_sends_and_every_camera_hears_its_peers_and_its_partner_in_the_same_tick():
    record = network().step(inputs(smooth_images(1, seed=30)[0]))
    assert all(record["nodes"][s]["sent"] == KIND_PORTS for s in CAMERAS + (PARTNER,))
    for s in CAMERAS:
        assert sorted(record["nodes"][s]["heard"]) == sorted(set(CAMERAS + (PARTNER,)) - {s})
        assert record["nodes"][s]["valid"] == 3 and record["nodes"][s]["scores"]["peer"] > 0
    assert sorted(record["receiver"]["heard"]) == sorted(CAMERAS + (PARTNER,))
    header, _ = parse_message(bytes.fromhex(record["nodes"][SENDER]["bytes"]))
    assert (header.sender_id, header.node_type, header.kind) == (SENDER, NODE_IMAGERY, KIND_PORTS)


def test_a_sender_whose_tick_comes_later_is_heard_one_tick_later_and_one_whose_comes_earlier_at_once():
    phases = {SENDER: 0.0, PEERS[0]: 0.5, PEERS[1]: 0.5, PARTNER: 0.0}
    net, scenes = Network(members(), receiver(), phases=phases), smooth_images(2, seed=30)
    first, second = run(net, scenes)
    assert sorted(first["nodes"][SENDER]["heard"]) == [PARTNER]            # its peers tick half a tick after it
    assert sorted(first["nodes"][PEERS[0]]["heard"]) == sorted((SENDER, PEERS[1], PARTNER))
    assert set(PEERS) <= set(second["nodes"][SENDER]["heard"])             # their first messages, a tick late
    assert sorted(first["receiver"]["heard"]) == sorted(CAMERAS + (PARTNER,))  # the receiver listens all the time


def test_a_node_that_is_down_neither_ticks_nor_is_heard():
    record = network().step(inputs(smooth_images(1, seed=31)[0]), down={PEERS[0]})
    assert record["nodes"][PEERS[0]] is None and record["down"] == [PEERS[0]] and record["links_down"] == []
    assert all(PEERS[0] not in record["nodes"][s]["heard"] for s in (SENDER, PEERS[1]))
    assert PEERS[0] not in record["receiver"]["heard"]


def test_a_link_that_is_down_carries_nothing_either_way():
    record = network().step(inputs(smooth_images(1, seed=32)[0]), links_down={1})
    cut = [s for s, link in LINK_OF.items() if link == 1]
    assert record["links_down"] == [1] and record["down"] == []
    for s in cut:
        assert record["nodes"][s]["sent"] == KIND_PORTS and record["nodes"][s]["heard"] == []
        assert s not in record["receiver"]["heard"]
    assert sorted(record["nodes"][SENDER]["heard"]) == [PEERS[0]] and record["nodes"][SENDER]["valid"] == 1


def test_a_devices_heartbeat_is_delivered_too_and_carries_its_nodes_card():
    net, scene = network(), smooth_images(1, seed=33)[0]
    records = [net.step(inputs(scene)) for _ in range(21)]
    beat = records[20]["nodes"][SENDER]
    assert beat["sent"] == KIND_HEARTBEAT and beat["card"]["uptime"] == 21 and SENDER in records[20]["receiver"]["heard"]
    assert records[20]["devices"][net.device_of(SENDER)]["heartbeat"] and not records[19]["devices"][net.device_of(SENDER)]["heartbeat"]


# --- the receiver ----------------------------------------------------------------------------------------------------

def test_the_receiver_decides_from_the_last_message_of_each_sender_while_they_stay_silent():
    net, scene = network(), smooth_images(1, seed=34)[0]
    first, *rest = [net.step(inputs(scene)) for _ in range(5)]
    assert all(r["receiver"]["heard"] == [] for r in rest)
    assert all(r["receiver"]["used"] == first["receiver"]["used"] == sorted(CAMERAS + (PARTNER,)) for r in rest)
    assert all(r["receiver"]["decision"] == first["receiver"]["decision"] for r in rest)


def test_the_receiver_stops_using_a_sender_its_liveness_suspects():
    net, scenes = network(), smooth_images(40, seed=35)
    run(net, scenes[:20])
    after = [net.step(inputs(s, 50), down={PEERS[1]}) for s in scenes[20:]]
    assert PEERS[1] in after[-1]["receiver"]["suspected"] and PEERS[1] not in after[-1]["receiver"]["used"]
    assert PEERS[1] in after[0]["receiver"]["used"]                       # not at once: it has to be overdue first
    assert after[-1]["receiver"]["link_alarm"] == []                       # the rest of its link is still heard


def test_a_link_outage_reads_as_a_link_alarm_not_as_dead_senders():
    net, scenes = network(), smooth_images(45, seed=36)
    run(net, scenes[:20])
    last = run(net, scenes[20:], links_down={1})[-1]["receiver"]
    assert sorted(last["link_alarm"]) == sorted(s for s, link in LINK_OF.items() if link == 1)


# --- maintenance -----------------------------------------------------------------------------------------------------

def test_blame_standout_picks_the_camera_whose_level_stands_out_once_its_own_alarm_is_on():
    levels = {1: (40, 10), 2: (300, 10), 3: (50, 10)}                      # (running level, usual level)
    assert blame_standout(levels, active={2}) == 2
    assert blame_standout(levels, active={1, 2}) == 2
    assert blame_standout(levels, active={1}) is None                      # the one that stands out is not on yet
    assert blame_standout({1: (40, 10), 2: (70, 10)}, active={2}) is None  # not twice everyone else's
    assert blame_standout({1: (40, 10), 2: (300, 100)}, active={2}) is None  # relative to its own usual level
    assert blame_standout(levels, active=set()) is None


def test_blame_first_alarm_picks_the_first_and_among_simultaneous_ones_the_furthest_above_its_usual_level():
    levels = {1: (40, 10), 2: (90, 30), 3: (50, 40)}                       # (running level, usual level)
    assert blame_first_alarm({2}, levels) == 2
    assert blame_first_alarm({1, 2}, levels) == 1                           # 4 times its usual level, against 3
    assert blame_first_alarm(set(), levels) is None


def test_the_network_can_run_the_standout_rule_instead():
    net, scenes = Network(members(), receiver(), blame_rule="standout"), smooth_images(80, seed=38)
    run(net, scenes[:20])
    covered = [{**inputs(s, k), PEERS[0]: 255 - inputs(s, k)[PEERS[0]]} for k, s in enumerate(scenes[20:])]
    actions = [a for x in covered for a in net.step(x)["actions"]]
    assert actions and actions[0]["action"] == "quarantine"
    with pytest.raises(ValueError):
        Network(members(), receiver(), blame_rule="loudest")


def test_quarantine_mutes_the_sender_at_every_listener_and_at_the_receiver():
    net, scenes = network(), smooth_images(3, seed=37)
    net.quarantine(PEERS[0])
    record = run(net, scenes)[-1]
    assert record["quarantined"] == [PEERS[0]] and PEERS[0] not in record["receiver"]["used"]
    for s in (SENDER, PEERS[1]):
        assert record["nodes"][s]["muted"] == [PEERS[0]] and PEERS[0] in record["nodes"][s]["heard"]


def test_the_network_quarantines_on_its_own_when_one_camera_stands_out():
    net, scenes = network(), smooth_images(80, seed=38)
    run(net, scenes[:20])
    covered = [{**inputs(s, k), PEERS[0]: 255 - inputs(s, k)[PEERS[0]]} for k, s in enumerate(scenes[20:])]
    records = [net.step(x) for x in covered]
    actions = [a for r in records for a in r["actions"]]
    assert {"tick": actions[0]["tick"], "action": "quarantine", "sender": PEERS[0]}.items() <= actions[0].items()
    assert records[-1]["quarantined"] == [PEERS[0]]


def test_a_bad_core_update_is_checked_on_the_next_tick_and_rolled_back():
    net, scenes = network(), smooth_images(4, seed=39)
    run(net, scenes[:2])
    net.corrupt(SENDER, demo()[0].core)
    record = net.step(inputs(scenes[2]))
    actions = [(a["action"], a["sender"]) for a in record["actions"]]
    assert ("canary alarm", SENDER) in actions and ("rollback", SENDER) in actions
    card = record["nodes"][SENDER]["card"]
    assert card["flags"]["shadow"] and card["flags"]["canary"]
    healthy = net.step(inputs(scenes[3]), check_canaries=True)
    assert not healthy["nodes"][SENDER]["card"]["flags"]["canary"]


def test_a_quarantined_camera_that_agrees_again_is_released_after_probation():
    net, scenes = network(), smooth_images(60, seed=50)
    run(net, scenes[:10])
    net.quarantine(PEERS[0])                                                # blamed, but it is healthy
    records = run(net, scenes[10:])
    released = [a for r in records for a in r["actions"] if a["action"] == "release"]
    assert released and released[0]["sender"] == PEERS[0] and records[-1]["quarantined"] == []
    assert all(PEERS[0] not in r["nodes"][s]["muted"] for r in records[-1:] for s in (SENDER, PEERS[1]))


def test_blame_partner_needs_most_listeners_alarmed_and_quiet_about_themselves():
    quiet = {"cross": True, "novelty": False, "peer": False}
    assert blame_partner([quiet, quiet, {"cross": False, "novelty": False, "peer": False}])
    assert not blame_partner([quiet, {"cross": False, "novelty": False, "peer": False}])        # half is not most
    assert not blame_partner([quiet, {"cross": True, "novelty": True, "peer": False}, quiet | {"peer": True}])
    assert not blame_partner([])


def test_the_receiver_leaves_out_a_partner_its_listeners_disagree_with_and_takes_it_back_when_they_agree():
    net, scenes = network(), smooth_images(140, seed=51)
    run(net, scenes[:40])
    wrong = [{**inputs(s, k), PARTNER: partner_view(scenes[(k + 7) % 140][None])[0]} for k, s in enumerate(scenes[40:100])]
    records = [net.step(x) for x in wrong]
    assert any(PARTNER in r["receiver"]["partner_out"] and PARTNER not in r["receiver"]["used"] for r in records)
    after = run(net, scenes[100:])
    assert PARTNER not in after[-1]["receiver"]["partner_out"]


def test_card_fields_names_every_flag():
    card = NodeCard(2, 1, 99, 7, 30, FLAG_PEER | FLAG_CANARY | FLAG_SHADOW, 20, 32, 64, 16).pack()
    fields = card_fields(card)
    assert (fields["uptime"], fields["messages_sent"], fields["canary_drift"], fields["health"]) == (99, 7, 30, [32, 64, 16])
    assert fields["flags"] == {"novelty": False, "peer": True, "cross": False, "canary": True, "shadow": True, "calibrating": False, "stuck": False}


def test_the_trace_is_json_and_keeps_an_input_only_when_it_changes():
    net, scene = network(), smooth_images(1, seed=40)[0]
    trace = Trace(net, classes=["a", "b", "c", "d"])
    trace.add(net.step(inputs(scene)), inputs(scene), truth=1)
    trace.add(net.step(inputs(scene)), inputs(scene), truth=1)
    trace.event(1, "camera covered")
    data = json.loads(trace.to_json())
    assert [n["id"] for n in data["meta"]["nodes"]] == list(CAMERAS + (PARTNER,))
    assert data["meta"]["events"] == [{"tick": 1, "text": "camera covered"}]
    first, second = data["ticks"]
    assert len(first["inputs"][str(SENDER)]) == 264 and second["inputs"] == {}       # base64 of 196 bytes
    assert first["truth"] == 1 and first["nodes"][str(SENDER)]["sent"] == KIND_PORTS


# --- the resolver role ------------------------------------------------------------------------------------------------

def test_the_lowest_live_resolver_acts_and_a_standby_takes_over_across_a_link_outage():
    from tests.test_resolver import resolver_parts
    low, high = 20 + SENDER, 20 + PEERS[1]                                       # hosted by cameras 1 and 3
    cameras = [replace(m, resolver=resolver_parts(sender_id=20 + m.id)) if m.id in (SENDER, PEERS[1]) else m for m in members()]
    net, scenes = Network(cameras, receiver()), smooth_images(140, seed=66)
    before = run(net, scenes[:20])
    assert before[-1]["resolvers"][low]["role"] == 1 and before[-1]["resolvers"][high]["role"] == 0
    assert before[-1]["resolvers"][low]["device"] == net.device_of(SENDER)
    outage = run(net, scenes[20:90], links_down={LINK_OF[SENDER]})               # camera 3 cannot hear camera 1
    active = [k for k, r in enumerate(outage) if r["resolvers"][high]["role"] == 1]
    assert active and active[0] <= 45                                            # within about 2 x heartbeat ticks
    after = run(net, scenes[90:])
    assert after[-1]["resolvers"][high]["role"] == 0 and after[-1]["resolvers"][low]["role"] == 1   # 23 steps back
    assert set(after[-1]["resolvers"]) == {low, high}


# --- several seeds ----------------------------------------------------------------------------------------------------

def test_summarise_runs_gives_each_measure_its_mean_spread_and_range_over_the_runs_that_have_it():
    runs = [{"accuracy": 90.0, "tick": None}, {"accuracy": 100.0, "tick": 186}, {"accuracy": 95.0, "tick": 190}]
    summary = summarise_runs(runs)
    assert list(summary) == ["accuracy", "tick"]                                # in the order the measures first appear
    assert summary["accuracy"] == {"n": 3, "mean": 95.0, "sd": 5.0, "min": 90.0, "max": 100.0}
    assert summary["tick"] == {"n": 2, "mean": 188.0, "sd": pytest.approx(2.828, abs=1e-3), "min": 186, "max": 190}
    assert summarise_runs([{"x": 7}])["x"]["sd"] == 0.0                          # one run: no spread
    assert summarise_runs([{"x": None}])["x"] == {"n": 0, "mean": None, "sd": None, "min": None, "max": None}
