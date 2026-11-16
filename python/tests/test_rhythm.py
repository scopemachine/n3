"""The Rhythm Machine, the node card and the send policy (protocol.md section 5; arithmetic.md section 11)."""
import pytest

from n3.message import KIND_HEARTBEAT, KIND_PORTS, NODE_IMAGERY, Header
from n3.policy import change_threshold, squared_change
from n3.rhythm_machine import NodeCard, RhythmMachine, build_heartbeat, parse_heartbeat

CARD = NodeCard(core_version=0x0102, shadow_version=3, uptime=0x0A0B0C0D, messages_sent=5, canary_drift=6, flags=7,
                heartbeat_period=20, novelty=32, peer_deviation=33, cross_modal=34)


def test_the_node_card_is_16_little_endian_bytes():
    assert CARD.pack() == bytes([2, 1, 3, 0, 0x0D, 0x0C, 0x0B, 0x0A, 5, 0, 6, 7, 20, 32, 33, 34])
    assert NodeCard.unpack(CARD.pack()) == CARD


def test_a_heartbeat_is_a_header_and_a_card_in_24_bytes():
    header = Header(4, NODE_IMAGERY, 9, 200, KIND_HEARTBEAT, 77)
    data = build_heartbeat(header, CARD)
    assert len(data) == 24 and parse_heartbeat(data) == (header, CARD)
    with pytest.raises(ValueError):
        parse_heartbeat(build_heartbeat(Header(4, NODE_IMAGERY, 9, 200, KIND_PORTS, 77), CARD))
    with pytest.raises(ValueError):
        parse_heartbeat(data[:-1])


def test_a_heartbeat_is_due_after_the_silent_ticks_and_any_transmission_resets_the_count():
    rm = RhythmMachine(heartbeat_ticks=3, period_tenths=20)
    assert [rm.stayed_silent() for _ in range(3)] == [False, False, True]
    rm.transmitted(ports_message=False)
    assert [rm.stayed_silent() for _ in range(2)] == [False, False]
    rm.transmitted(ports_message=True)                      # a message is also proof of life
    assert [rm.stayed_silent() for _ in range(3)] == [False, False, True]


def test_sequence_numbers_count_every_transmission_and_messages_sent_only_ports_messages():
    rm = RhythmMachine(20, 20, sequence=65535)
    assert [rm.transmitted(True), rm.transmitted(False), rm.transmitted(True)] == [65535, 0, 1]
    assert rm.messages_sent == 2 and rm.sequence == 2


def test_ticks_give_uptime_and_wrapping_trace_ids():
    rm = RhythmMachine(20, 20, ticks=65535)
    assert [rm.tick(), rm.tick()] == [65535, 0] and rm.ticks == 65537


def test_the_change_threshold_is_theta_in_summed_squares():
    assert change_threshold(0.85, 252) == int(0.85 ** 2 * 252 * 4096 + 0.5)
    assert squared_change([64, -64, 0], [0, 0, 0]) == 8192      # one standard deviation on two of three units
