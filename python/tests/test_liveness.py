"""arithmetic.md section 15: phi accrual on a learnt rhythm, and suspicions grouped by link."""
from n3.liveness import Liveness

PERIOD = 2000


def beating(liveness, index, beats, start=0, period=PERIOD, card=None):
    for k in range(beats):
        liveness.heard(index, start + k * period, card)
    return start + (beats - 1) * period


def test_a_sender_is_suspected_after_7_6_of_its_mean_gaps():
    live = Liveness([0])
    last = beating(live, 0, 11)                              # 10 gaps of 2 s: the mean is 32,000 sixteenths of a ms
    assert live.senders[0].mean == 16 * PERIOD and live.senders[0].gaps == 10
    assert not live.suspected(0, last + 15289) and live.suspected(0, last + 15290)     # 1957 / 256 * 2000 = 15,289.06


def test_the_card_period_stands_in_until_ten_gaps_are_known():
    live = Liveness([0, 0])
    live.heard(0, 1000, 20)                                  # one heartbeat, period 2.0 s
    live.heard(1, 1000)                                      # a ports message: no period known yet
    assert live.suspected(0, 1000 + 15290) and not live.suspected(0, 1000 + 15000)
    assert not live.suspected(1, 10 ** 6)


def test_nobody_is_suspected_before_being_heard():
    assert not Liveness([0]).suspected(0, 10 ** 9)


def test_the_mean_follows_the_rhythm_with_truncating_steps():
    live = Liveness([0])
    live.heard(0, 0)
    live.heard(0, 100)
    live.heard(0, 300)                                       # gaps 100, 200: mean 1600, then 1600 + 1600 / 2
    assert live.senders[0].mean == 2400
    live.heard(0, 350)                                       # gap 50: 2400 + trunc(-1600 / 3) = 2400 - 533
    assert live.senders[0].mean == 1867


def test_time_may_wrap():
    live = Liveness([0])
    start = 2 ** 32 - 5 * PERIOD
    last = beating(live, 0, 11, start=start)                 # the arrivals cross the wrap
    assert live.senders[0].mean == 16 * PERIOD
    assert not live.suspected(0, (last + 15000) % 2 ** 32) and live.suspected(0, (last + 15300) % 2 ** 32)


def test_an_outage_reads_as_the_link_and_a_single_silence_does_not():
    live = Liveness([0, 0, 0, 1])
    last = max(beating(live, i, 12, card=20) for i in range(4))
    later = last + 20000
    assert all(live.suspected(i, later) and live.link_alarm(i, later) for i in range(3))     # link 0 went quiet together
    assert live.suspected(3, later) and not live.link_alarm(3, later)                        # alone on its link
    alone = Liveness([0, 0, 0])
    beating(alone, 0, 12, card=20)
    for i in (1, 2):
        beating(alone, i, 22, card=20)                       # the others keep beating
    now = 21 * PERIOD + 100
    assert alone.suspected(0, now) and not alone.link_alarm(0, now)


def test_senders_not_heard_for_two_minutes_do_not_vote():
    live = Liveness([0, 0])
    beating(live, 0, 12, card=20)
    beating(live, 1, 12, start=200_000, card=20)
    now = 200_000 + 11 * PERIOD + 20000
    assert live.suspected(1, now) and not live.link_alarm(1, now)       # sender 0 was last heard over 120 s ago


def test_a_neighbour_without_a_known_period_is_quiet_only_once_it_is_suspected_itself():
    """A sender that sends on change and has sent no heartbeat yet: its ports gaps say nothing about its longest
    silence (that is the heartbeat period, still unknown), so it votes "quiet" only when its own rhythm suspects it."""
    live = Liveness([0, 0, 0])
    now = 40_000
    beating(live, 0, 12, card=20)                            # dies after 22 s: suspected from 37,290
    beating(live, 1, 21, card=20)                            # keeps beating, last at 40,000
    last = beating(live, 2, 11, start=now - 1900 - 6000, period=600)     # ports only, mean gap 600 ms, no card
    assert last == now - 1900 and live.suspected(0, now)
    assert not live.link_alarm(0, now)                       # 1.9 s quiet > 3 x 600 ms, yet within its rhythm
    assert not live.suspected(2, last + 4586) and not live.link_alarm(0, last + 4586)     # 1957 / 256 * 600 = 4586.7
    assert live.suspected(2, last + 4587) and live.link_alarm(0, last + 4587)           # now it is quiet: 1 of 2


def test_phi_is_a_setting_of_its_own():
    live = Liveness([0], factor_q8=2 * 1957)                 # twice Φ: twice the silence before suspicion
    last = beating(live, 0, 11)
    assert not live.suspected(0, last + 30578) and live.suspected(0, last + 30579)


def test_the_quiet_multiple_is_a_setting_of_its_own():
    def link_alarm(quiet_periods):
        live = Liveness([0, 0], quiet_periods=quiet_periods)
        beating(live, 0, 11, card=20)
        beating(live, 1, 11, card=20)                        # both stop at 20 s
        return live.link_alarm(0, 20000 + 15290 + 1)         # sender 0 suspected; sender 1 silent 7.6 periods
    assert link_alarm(3) and not link_alarm(8)


def test_a_silence_within_the_quiet_limit_is_never_evidence():
    live = Liveness([0])
    live.heard(0, 0, 20)                                     # a heartbeat: period 2 s
    last = beating(live, 0, 20, start=100, period=100)       # then ports messages every 100 ms (a busy scene)
    assert not live.suspected(0, last + 5000)                # 50 mean gaps, but within 3 periods: a still scene
    assert not live.suspected(0, last + 6000) and live.suspected(0, last + 6001)


def test_until_its_first_card_a_sender_is_expected_at_the_listeners_period():
    live = Liveness([0], expected_period_ms=PERIOD)
    last = beating(live, 0, 20, period=100)                  # ports messages only, every 100 ms: no card yet
    assert not live.suspected(0, last + 6000) and live.suspected(0, last + 6001)
    live.heard(0, last + 100, 40)                            # its card: period 4 s replaces the expected one
    assert not live.suspected(0, last + 100 + 12000) and live.suspected(0, last + 100 + 12001)
