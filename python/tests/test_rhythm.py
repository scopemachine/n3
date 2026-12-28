"""The Rhythm Machine of a device, the cards, the heartbeat and the decision message, and the send policy
(protocol.md sections 5 and 6; arithmetic.md sections 11 and 16c)."""
import pytest

from n3e.message import KIND_DECISION, KIND_HEARTBEAT, KIND_PORTS, SENDER_DEVICE, SENDER_VIEW, SENDER_READER, Header
from n3e.policy import change_threshold, squared_change
from n3e.runtime import Rhythm as RhythmMachine
from n3e.rhythm import (DECISION_BYTES, Entry, ViewCard, ReaderCard, build_decision, build_heartbeat,
                       heartbeat_bytes, parse_decision, parse_heartbeat)

CARD = ViewCard(front_version=0x0102, uptime=0x0A0B0C0D, messages_sent=5, flags=7,
                heartbeat_period=20, novelty=32, peer_deviation=33, cross_modal=34)
READER_CARD = ReaderCard(task=7, decision=3, role=1, used=4, uptime=0x01020304, decisions_sent=0x0506,
                             heartbeat_period=20)
DEVICE = 50


def test_the_view_card_is_16_little_endian_bytes_with_its_reserved_bytes_0():
    assert CARD.pack() == bytes([2, 1, 0, 0, 0x0D, 0x0C, 0x0B, 0x0A, 5, 0, 0, 7, 20, 32, 33, 34])
    assert ViewCard.unpack(CARD.pack()) == CARD


def test_the_reader_card_is_16_bytes_with_the_period_where_the_view_card_has_it():
    assert READER_CARD.pack() == bytes([7, 3, 1, 4, 4, 3, 2, 1, 6, 5, 0, 0, 20, 0, 0, 0])
    assert ReaderCard.unpack(READER_CARD.pack()) == READER_CARD
    assert READER_CARD.pack()[12] == CARD.pack()[12] == 20


def test_a_heartbeat_carries_one_entry_per_hosted_sender_in_9_plus_18_n_bytes():
    header = Header(DEVICE, SENDER_DEVICE, 9, KIND_HEARTBEAT, 77)
    entries = (Entry(1, SENDER_VIEW, CARD.pack()), Entry(21, SENDER_READER, READER_CARD.pack()))
    data = build_heartbeat(header, entries)
    assert len(data) == heartbeat_bytes(2) == 45 and data[8] == 2 and data[9:11] == bytes([1, SENDER_VIEW])
    assert parse_heartbeat(data) == (header, entries)
    assert heartbeat_bytes(1) == 27 and heartbeat_bytes(13) == 243


@pytest.mark.parametrize("damage", ["cut", "longer", "no entries", "fourteen entries", "a sender twice", "not kind 2"])
def test_a_malformed_heartbeat_is_rejected(damage):
    header = Header(DEVICE, SENDER_DEVICE, 9, KIND_HEARTBEAT, 77)
    entries = [Entry(k + 1, SENDER_VIEW, CARD.pack()) for k in range(2)]
    data = {"cut": lambda: build_heartbeat(header, entries)[:-1],
            "longer": lambda: build_heartbeat(header, entries) + b"\0",
            "no entries": lambda: build_heartbeat(header, entries)[:8] + b"\0",
            "fourteen entries": lambda: build_heartbeat(header, [Entry(k + 1, 1, CARD.pack()) for k in range(14)]),
            "a sender twice": lambda: build_heartbeat(header, [entries[0], entries[0]]),
            "not kind 2": lambda: build_heartbeat(Header(DEVICE, SENDER_DEVICE, 9, KIND_PORTS, 77), entries)}[damage]
    with pytest.raises(ValueError):
        parse_heartbeat(data())


def test_a_decision_message_is_a_header_and_a_reader_card_in_24_bytes():
    header = Header(21, SENDER_READER, 4, KIND_DECISION, 9)
    data = build_decision(header, READER_CARD)
    assert len(data) == DECISION_BYTES == 24 and parse_decision(data) == (header, READER_CARD)
    with pytest.raises(ValueError):
        parse_decision(data[:-1])
    with pytest.raises(ValueError):
        parse_decision(build_decision(Header(21, SENDER_READER, 4, KIND_HEARTBEAT, 9), READER_CARD))


# --- the device's Rhythm Machine (arithmetic.md, section 16c) ------------------------------------------------------

def cards(*senders):
    return {s: CARD.pack() for s in senders}


def test_with_one_sender_a_heartbeat_is_due_after_its_silent_ticks_and_any_transmission_resets_the_count():
    rm = RhythmMachine(DEVICE, heartbeat_ticks=3, period_tenths=20, hosted={1: SENDER_VIEW})
    due = []
    for k in range(7):
        rm.tick()
        if k == 3:
            rm.transmitted(1)
        due.append(rm.end_tick())
        if due[-1]:
            rm.heartbeat(cards(1))
    assert due == [False, False, True, False, False, False, True]


def test_one_heartbeat_serves_every_hosted_sender_when_any_of_them_falls_silent():
    rm = RhythmMachine(DEVICE, 3, 20, hosted={3: SENDER_VIEW, 1: SENDER_VIEW, 21: SENDER_READER})
    beats = []
    for k in range(8):
        trace = rm.tick().tick & 0xFFFF
        rm.transmitted(1)                                               # sender 1 speaks every tick
        if k < 2:
            rm.transmitted(3)
        if rm.end_tick():
            beats.append((trace, rm.heartbeat({**cards(1, 3), 21: READER_CARD.pack()})))
    assert [trace for trace, _ in beats] == [2, 5]                      # 21 silent from the start, then all reset
    (frame,) = beats[1][1]
    header, entries = parse_heartbeat(frame)
    assert (header.sender_id, header.sender_type, header.sequence, header.kind, header.trace_id) == (DEVICE, SENDER_DEVICE, 1, KIND_HEARTBEAT, 5)
    assert [(e.sender_id, e.sender_type) for e in entries] == [(1, SENDER_VIEW), (3, SENDER_VIEW), (21, SENDER_READER)]


def test_the_heartbeat_gives_every_card_the_devices_period():
    rm = RhythmMachine(DEVICE, 1, 15, hosted={1: SENDER_VIEW})
    rm.tick()
    assert rm.end_tick()
    entry = parse_heartbeat(rm.heartbeat(cards(1))[0])[1][0]
    assert ViewCard.unpack(entry.card).heartbeat_period == 15 and entry.card[:12] == CARD.pack()[:12]


def test_the_rhythm_machine_refuses_what_it_does_not_host_or_cannot_carry():
    with pytest.raises(ValueError):
        RhythmMachine(DEVICE, 3, 20, hosted={k: SENDER_VIEW for k in range(1, 255)})    # 254 senders: no ids left
    with pytest.raises(ValueError):
        RhythmMachine(DEVICE, 3, 20, hosted={})
    with pytest.raises(ValueError):
        RhythmMachine(DEVICE, 0, 20, hosted={1: SENDER_VIEW})
    rm = RhythmMachine(DEVICE, 3, 20, hosted={1: SENDER_VIEW, 2: SENDER_VIEW})
    with pytest.raises(ValueError):
        rm.transmitted(9)
    with pytest.raises(ValueError):
        rm.heartbeat(cards(1))                                          # sender 2's card is missing
    with pytest.raises(ValueError):
        rm.heartbeat({1: CARD.pack(), 2: CARD.pack()[:15]})


# --- the send policy (arithmetic.md, section 11) ---------------------------------------------------------------------

def test_the_change_threshold_is_theta_in_summed_squares():
    assert change_threshold(0.85, 252) == int(0.85 ** 2 * 252 * 4096 + 0.5)
    assert squared_change([64, -64, 0], [0, 0, 0]) == 8192      # one standard deviation on two of three units


def test_the_rhythm_hands_every_tick_its_now():
    rhythm = RhythmMachine(40, 3, 20, {1: SENDER_VIEW}, day_ticks=4)
    nows = [rhythm.tick() for _ in range(5)]
    assert [(n.tick, n.day, n.night, n.skipped) for n in nows] == [(k, k, 0, 0) for k in range(4)] + [(4, 0, 1, 0)]
    rhythm.missed(5)
    assert (lambda n: (n.tick, n.day, n.night, n.skipped))(rhythm.tick()) == (10, 2, 1, 5)
    assert rhythm.nights == 2 and rhythm.tick().skipped == 0


def test_a_gap_told_in_pieces_is_one_gap_and_one_too_long_to_count_is_the_longest_there_is():
    rhythm, longest = RhythmMachine(40, 3, 20, {1: SENDER_VIEW}), 2 ** 32 - 1
    rhythm.missed(5), rhythm.missed(7)
    assert rhythm.tick().skipped == 12
    rhythm.missed(longest), rhythm.missed(5)
    assert rhythm.tick().skipped == longest


def test_missed_ticks_count_as_silence_and_advance_the_devices_time():
    rhythm = RhythmMachine(40, 3, 20, {1: SENDER_VIEW})
    rhythm.tick()
    rhythm.transmitted(1)
    assert not rhythm.end_tick()
    assert not rhythm.missed(2) and rhythm.ticks == 3 and rhythm.missed_ticks == 2
    assert rhythm.missed(1) and rhythm.ticks == 4 and rhythm.missed_ticks == 3     # 3 silent ticks: a heartbeat is due
    with pytest.raises(ValueError):
        rhythm.missed(0)
