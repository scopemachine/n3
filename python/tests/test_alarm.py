"""arithmetic.md section 13: the alarm rule in integers."""
import numpy as np
import pytest

from n3e.alarm import Alarm, AlarmParams, fit_level, score_shift

SMALL = AlarmParams(window=4, hold=3, k_sd=2, calibrate=6)


def feed(alarm, values):
    return [alarm.update(v) for v in values]


def test_calibration_takes_the_usual_level_and_spread_of_the_running_window():
    alarm = Alarm(SMALL)
    assert feed(alarm, [10] * 6) == [False] * 6 and alarm.calibrated
    assert (alarm.usual, alarm.threshold) == (40, 40)            # a full window of 10s; no spread
    varied = Alarm(SMALL)
    feed(varied, [0, 8, 0, 8, 0, 8])                             # runs: 0, 16, 10, 16, 16, 16
    runs = [0, 16, 10, 16, 16, 16]
    usual = sum(runs) // 6
    assert (varied.usual, varied.threshold) == (usual, usual + 2 * int((sum(r * r for r in runs) // 6 - usual ** 2) ** 0.5))


def test_it_fires_after_hold_values_above_and_only_again_after_dropping_back():
    alarm = Alarm(SMALL)
    feed(alarm, [10] * 6)
    assert feed(alarm, [20] * 6) == [False, False, True, False, False, False] and alarm.active
    assert feed(alarm, [10] * 4) == [False] * 4 and not alarm.active
    assert feed(alarm, [20] * 3) == [False, False, True]


def test_nothing_fires_while_calibrating():
    alarm = Alarm(SMALL)
    assert not any(feed(alarm, [10, 10, 10000, 10000, 10000])) and not alarm.calibrated and alarm.health == 0


def test_the_health_byte_is_the_level_over_the_usual_one_in_32nds():
    alarm = Alarm(SMALL)
    feed(alarm, [10] * 6)
    assert alarm.health == 32
    feed(alarm, [20] * 4)
    assert alarm.health == 64
    feed(alarm, [10 ** 6] * 4)
    assert alarm.health == 255


def test_the_shift_scales_scores_and_large_scores_saturate():
    alarm = Alarm(AlarmParams(shift=4, window=1, hold=1, k_sd=1, calibrate=1))
    alarm.update(40)                                             # (40 + 8) >> 4 = 3
    assert alarm.usual == 3
    alarm.update(2 ** 32 - 1)
    assert alarm.run == 65535
    assert score_shift(2 ** 20) == 10 and score_shift(100) == 0


def test_preset_levels_skip_calibration_and_rebase_starts_afresh():
    alarm = Alarm(AlarmParams(window=4, hold=2, k_sd=2, calibrate=6, levels=((40, 44), (80, 90))))
    assert alarm.calibrated and feed(alarm, [20, 20, 20]) == [False, True, False]     # a part-filled window counts as full
    alarm.rebase((80, 90))
    assert (alarm.usual, alarm.threshold, alarm.run, alarm.active) == (80, 90, 0, False)
    assert feed(alarm, [20] * 5) == [False] * 5                  # 80 is not above the new threshold
    alarm.rebase()
    assert not alarm.calibrated


def test_fit_level_is_what_a_device_would_calibrate():
    scores = np.random.default_rng(0).integers(900, 1100, 600)
    device = Alarm(AlarmParams())
    feed(device, scores[:500])
    assert fit_level(scores, AlarmParams()) == (device.usual, device.threshold)
    with pytest.raises(ValueError):
        fit_level(scores[:100], AlarmParams())


def test_steady_noise_never_fires_and_a_shift_is_caught_soon_after_the_hold():
    rng = np.random.default_rng(1)
    alarm = Alarm(AlarmParams())
    assert not any(feed(alarm, rng.gamma(4.0, 250.0, 6000).astype(int)))
    fired = feed(alarm, (3 * rng.gamma(4.0, 250.0, 200)).astype(int))
    assert 50 <= fired.index(True) < 80
