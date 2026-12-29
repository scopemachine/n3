"""arithmetic.md section 16c: a device hosts views and readers on one tick, delivers between them locally, and
sends one heartbeat for all of them."""
from dataclasses import replace

import numpy as np
import pytest

from n3e.calibration import table_of
from n3e.runtime import Device
from n3e.health import HealthSettings
from n3e.message import KIND_DECISION, KIND_HEARTBEAT, KIND_PORTS, SENDER_DEVICE, SENDER_VIEW, SENDER_READER, Header
from n3e.policy import ResolverPolicy
from n3e.reader import Learning
from n3e.receiver import Receiver, SenderTable, decide, pool
from n3e.parts import ReaderParts
from n3e.runtime import NO_DECISION
from n3e.rhythm import ViewCard, parse_heartbeat
from n3e.parts import VALID_PEER
from n3e.intakes.leaky_bank import leaky_bank_front
from n3e.runtime import SENT_NOTHING, SENT_PORTS
from tests.helpers import PEERS, SENDER, bank_view, image_view, light, on_runtime, same_kind
from tests.test_conv import smooth_images
from tests.test_resolver import codes_of, reader_parts

DEVICE = 50


def kinds(frames):
    return [Header.unpack(f).kind for f in frames]


def test_a_device_with_one_view_sends_its_ports_and_a_heartbeat_after_twenty_silent_ticks():
    device, scene = Device(DEVICE, views=[on_runtime(image_view()[0])]), smooth_images(1, seed=80)[0]
    ticks = [device.step({SENDER: scene}) for _ in range(22)]
    assert [kinds(t.frames) for t in ticks] == [[KIND_PORTS]] + [[]] * 19 + [[KIND_HEARTBEAT], []]
    header, entries = parse_heartbeat(ticks[20].frames[0])
    assert (header.sender_id, header.sender_type, header.sequence, header.kind, header.trace_id) == (
        DEVICE, SENDER_DEVICE, 0, KIND_HEARTBEAT, 20)
    assert len(ticks[20].frames[0]) == 27 and [(e.sender_id, e.sender_type) for e in entries] == [(SENDER, SENDER_VIEW)]
    card = ViewCard.unpack(entries[0].card)
    assert (card.uptime, card.messages_sent, card.heartbeat_period) == (21, 1, 20) and entries[0].card == ticks[20].views[SENDER].card
    assert [t.views[SENDER].sent for t in ticks] == [SENT_PORTS] + [SENT_NOTHING] * 21


def test_two_views_on_one_device_tick_together_and_share_one_heartbeat():
    still, moving = image_view()[0], same_kind(image_view()[0], PEERS[1])
    device = Device(DEVICE, views=[on_runtime(moving), on_runtime(still)])
    scenes, scene = smooth_images(22, seed=81), smooth_images(1, seed=82)[0]
    ticks = [device.step({SENDER: scene, PEERS[1]: s}) for s in scenes]
    assert all(t.views[PEERS[1]].sent == SENT_PORTS for t in ticks)       # view 3 speaks every tick, view 1 once
    assert [k for k, t in enumerate(ticks) if KIND_HEARTBEAT in kinds(t.frames)] == [20]
    assert kinds(ticks[20].frames) == [KIND_PORTS, KIND_HEARTBEAT]          # the views' messages go first
    assert [e.sender_id for e in parse_heartbeat(ticks[20].frames[1])[1]] == [SENDER, PEERS[1]]


def test_a_view_hears_its_siblings_one_tick_later():
    device = Device(DEVICE, views=[on_runtime(image_view()[0]), on_runtime(same_kind(image_view()[0], PEERS[1]))])
    scenes = smooth_images(2, seed=83)
    first = device.step({SENDER: scenes[0], PEERS[1]: scenes[0]})
    second = device.step({SENDER: scenes[1], PEERS[1]: scenes[1]})
    assert not first.views[SENDER].valid & VALID_PEER                      # nothing of view 3's yet
    assert second.views[SENDER].valid & VALID_PEER and second.views[PEERS[1]].valid & VALID_PEER


def test_a_reader_hears_its_own_devices_view_in_the_same_tick():
    parts = reader_parts()
    device = Device(DEVICE, views=[on_runtime(image_view()[0])], readers=[on_runtime(parts)])
    tick = device.step({SENDER: smooth_images(1, seed=84)[0]})
    expected = int(decide(parts.receiver, pool(parts.receiver, codes_of(tick.frames[:1])))[0][0])
    assert kinds(tick.frames) == [KIND_PORTS, KIND_DECISION]
    assert (tick.readers[parts.policy.sender_id].decision, tick.readers[parts.policy.sender_id].used) == (expected, 1)


def test_the_device_beats_at_the_quickest_rhythm_it_hosts():
    quick = replace(reader_parts(), policy=ResolverPolicy(21, 1, 10, 7))
    device = Device(DEVICE, views=[on_runtime(image_view()[0])], readers=[on_runtime(quick)])
    scene = smooth_images(1, seed=85)[0]
    ticks = [device.step({SENDER: scene}) for _ in range(12)]
    beats = [k for k, t in enumerate(ticks) if KIND_HEARTBEAT in kinds(t.frames)]
    assert beats == [10]                                                     # ten ticks after the decision went out
    entries = parse_heartbeat(ticks[10].frames[-1])[1]
    assert [(e.sender_id, e.sender_type, e.card[12]) for e in entries] == [(SENDER, SENDER_VIEW, 7), (21, SENDER_READER, 7)]


def test_skipped_ticks_reach_every_part_as_the_devices_time():
    device, scene = Device(DEVICE, views=[on_runtime(image_view()[0])]), smooth_images(1, seed=87)[0]
    device.step({SENDER: scene})
    device.missed(30)
    tick = device.step({SENDER: scene})
    assert ViewCard.unpack(tick.views[SENDER].card).uptime == device.ticks == 32


def test_a_calibration_update_counts_as_its_view_speaking():
    device, scene = Device(DEVICE, views=[on_runtime(image_view()[0])]), smooth_images(1, seed=86)[0]
    beats = []
    for k in range(32):
        if k == 10:
            assert len(device.publish_calibration(SENDER)) == 3              # 252 units: three fragments
        beats += [k] if KIND_HEARTBEAT in kinds(device.step({SENDER: scene}).frames) else []
    assert beats == [30]


def test_a_device_refuses_two_senders_with_one_id_and_inputs_for_nobody():
    with pytest.raises(ValueError):
        Device(DEVICE, views=[on_runtime(image_view()[0]), on_runtime(image_view()[0])])
    with pytest.raises(ValueError):
        Device(SENDER, views=[on_runtime(image_view()[0])])                         # the device's id is taken
    with pytest.raises(ValueError):
        Device(DEVICE)
    device = Device(DEVICE, views=[on_runtime(image_view()[0])])
    with pytest.raises(ValueError):
        device.step({})                                                      # view 1 has no input
    assert device.ticks == 0


# --- the night: health and the readers (16g) ------------------------------------------------------------------------

LEFT, RIGHT, READER = (4, 5), (6, 7), 21


def light_pair(senders):
    """Two leaky-bank light views on one sensor: bank_view's bank and a slower one."""
    quick = bank_view()[0]
    slow = replace(quick, front=leaky_bank_front((2, 5, 7), (4,))[0])
    return [replace(p, policy=replace(p.policy, sender_id=s)) for p, s in zip((quick, slow), senders)]


def light_device(day_ticks, commissioning_nights=1, mute=1):
    """The two-lights board: two light sensors, each read by two views, and a reader of examples hearing all four."""
    parts = light_pair(LEFT) + light_pair(RIGHT)
    views = [on_runtime(p) for p in parts]
    tables = tuple(SenderTable(p.policy.sender_id, g, *table_of(p.calibration)) for g, p in enumerate(parts))
    units = sum(len(t.gain) for t in tables)
    reader = on_runtime(ReaderParts(Receiver(tables, np.zeros((units, 2), np.int8), np.zeros(2, np.int32)),
                                    ResolverPolicy(READER, 1, 20, 20), Learning.examples()))
    inputs = {**dict.fromkeys(LEFT, "left"), **dict.fromkeys(RIGHT, "right")}
    return Device(DEVICE, views, [reader], HealthSettings(inputs, day_ticks, commissioning_nights, mute)), reader


def live_day(device, reader, day, ticks, dead=()):
    """One day of both sensors (the right one 20 ticks behind); the LED on when the left is dim, a press on every
    seventh tick the reader is wrong. A dead sensor reads one value. The nights that ran, health's reports."""
    left, right, nights = light(ticks, seed=day), light(ticks + 20, seed=100 + day)[20:], []
    for t in range(ticks):
        frames = {"left": left[t], "right": np.full((1, 1), 120, np.uint8) if "right" in dead else right[t]}
        tick = device.step({s: frames["left" if s in LEFT else "right"] for s in LEFT + RIGHT})
        nights += [tick.night.health] if tick.night else []
        if reader.decision not in (NO_DECISION, int(left[t, 0, 0] < 120)) and t % 7 == 0:
            reader.wrong()
    return nights


def test_at_night_a_device_names_a_dead_sensor_mutes_its_views_in_its_readers_and_refits_them():
    device, reader = light_device(600)
    reports = [r for day in range(3) for r in live_day(device, reader, day, 600, dead=("right",) if day == 2 else ())]
    reports += live_day(device, reader, 3, 1)                                 # the third night, at the next dawn
    assert [r.named for r in reports] == [[], [], ["right"]] and reports[2].muted == list(RIGHT)
    assert reader.muted == set(RIGHT)
    right = slice(reader.readout.weights.shape[0] // 2, None)
    assert not reader.readout.weights[right].any() and reader.readout.weights[:right.start].any()


def test_without_a_mute_the_night_names_a_dead_sensor_and_mutes_nothing():
    device, reader = light_device(600, mute=0)
    reports = [r for day in range(3) for r in live_day(device, reader, day, 600, dead=("right",) if day == 2 else ())]
    reports += live_day(device, reader, 3, 1)
    assert [r.named for r in reports] == [[], [], ["right"]] and reports[2].muted == [] and not reader.muted


def test_without_health_the_night_refits_the_readers_of_examples_alone():
    device, reader = light_device(600)
    device.health = None
    live_day(device, reader, 0, 600)
    before = reader.readout.weights.copy()
    tick = device.step({s: light(1)[0] for s in LEFT + RIGHT})
    assert tick.night.health is None and np.array_equal(reader.readout.weights, before)


def test_the_night_comes_from_the_devices_time_skipped_ticks_included():
    device, reader = light_device(600)
    live_day(device, reader, 0, 590)
    device.missed(10)
    assert len(live_day(device, reader, 1, 1)) == 1 and device.rhythm.nights == 1 and device.ticks == 601


def test_health_settings_name_an_input_for_each_view_and_nothing_else():
    views = [on_runtime(p) for p in light_pair(LEFT)]
    with pytest.raises(ValueError, match="input"):
        Device(DEVICE, views, health=HealthSettings({LEFT[0]: "left"}, 600, 1))
    with pytest.raises(ValueError, match="input"):
        Device(DEVICE, views, health=HealthSettings({**dict.fromkeys(LEFT, "left"), 9: "left"}, 600, 1))
