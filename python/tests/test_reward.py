"""The reward critic through n3e.critics.reward: the horizon derived (spec/critics/reward.md, 3), the calls and refusals
(9), a tick by hand (6), and its vector sets (the kind `reward`, checked by check_vectors). Its structs are checked
against the compiler with every other (test_binding), its committed set with every other (test_conformance)."""
import json

import numpy as np
import pytest

from n3e.conformance import _sha, check_vectors, write_reward_vectors
from n3e.critics.reward import Critic, Settings, derive
from n3e.runtime import C, N3Error

SERIES = Settings(4, 2, 7, "declared", ((0, 1, 2, 3), (0, 1, 2, 3)))     # series 10's creature


@pytest.mark.parametrize("delay_ticks, horizon", [(60, 7), (20, 6), (0, 5), (1, 5), (10, 5), (11, 5), (2048, 12)])
def test_the_horizon_is_twice_the_longest_delay_or_a_marks_life(delay_ticks, horizon):
    assert derive(delay_ticks * 0.05, 0.05) == horizon


@pytest.mark.parametrize("delay_s, tick_s", [(None, 0.05), (1.0, None), (1.0, 0), (-1, 0.05), (2049 * 0.05, 0.05)])
def test_an_unstated_or_too_long_delay_is_refused(delay_s, tick_s):
    with pytest.raises(ValueError):
        derive(delay_s, tick_s)


def test_the_state_is_sized_by_the_settings():
    assert SERIES.bytes() == 272
    assert Settings(4, 2, 7, "learned").bytes() == 304


@pytest.mark.parametrize("settings", [Settings(4, 2, 7, ""), Settings(4, 0, 7, "declared"),
                                      Settings(4, 2, 13, "declared"), Settings(4, 2, 7, "learned", ((0,),)),
                                      Settings(4, 2, 7, "declared", ((4,),)), Settings(30, 2, 7, "declared")])
def test_settings_out_of_range_or_an_unstated_own_effect_are_refused(settings):
    with pytest.raises(N3Error) as refused:
        Critic(settings)
    assert refused.value.code == C.N3_ERR_UNSUPPORTED


def test_a_meal_after_a_quiet_tick_by_hand():
    critic = Critic(Settings(1, 1, 1, "declared", ((0,),)))
    first = critic.step([0], 0, [0], [1])
    assert (first.side, first.judged, first.verdict, first.surprise, first.value) == (0, 0, 0, 0, 0)
    meal = critic.step([0], 255, [1], [1])
    assert (meal.surprise, meal.verdict, meal.judged, meal.value, meal.side) == (255 << 19, 255 << 19, 1, 255 << 15, 0)
    assert critic.step([0], 0, [0], [1]).surprise == -(255 << 14)


def test_a_tick_is_told_the_ticks_skipped_before_it():
    """S = 1: a tick halves what a value is worth, and the value here is 255 x 2^15 (above)."""
    critic = Critic(Settings(1, 1, 1, "declared", ((0,),)))
    critic.step([0], 0, [0], [1])
    critic.step([0], 255, [1], [1])
    before = critic.state()
    for beyond in (-1, 2 ** 32):
        with pytest.raises(N3Error, match="skipped"):
            critic.step([0], 0, [0], [1], beyond)
    assert critic.state() == before
    assert critic.step([0], 0, [0], [1], 2 ** 32 - 1).surprise == -(255 << 15)


def test_a_refused_step_changes_nothing():
    critic = Critic(Settings(2, 2, 3, "learned"))
    for t in range(20):
        critic.step([10, -20], t % 3 - 1, [1, 0], [1, -1])
    before = critic.state()
    for args in (([2 ** 21, 0], 0, [1, 0], [1, 1]), ([0, 0], 256, [1, 0], [1, 1]), ([0, 0], 0, [1, 0], [0, 2]),
                 ([0], 0, [1, 0], [1, 1]), ([0, 0], 0, [256, 0], [1, 1])):
        with pytest.raises(N3Error) as refused:
            critic.step(*args)
        assert refused.value.code == C.N3_ERR_ARGUMENT
    assert critic.state() == before


def small_world(settings, ticks, seed):
    rng = np.random.default_rng(seed)
    r, k = settings.readings, settings.acts
    return np.hstack([rng.integers(-255, 256, (ticks, 1)), rng.integers(0, 4096, (ticks, r)),
                      (rng.random((ticks, k)) < 0.3).astype(int), rng.integers(-1, 2, (ticks, k)),
                      rng.integers(0, 3, (ticks, 1))])


def test_a_written_set_checks_clean_and_a_changed_report_is_caught_under_a_good_digest(tmp_path):
    settings = Settings(2, 2, 1, "learned")
    write_reward_vectors(tmp_path, [("small", settings, small_world(settings, 300, 1))], provenance={"source": "test"})
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["kind"] == "reward" and manifest["settings"]["cases"] == [{"name": "small", "ticks": 300}]
    reports_entry = manifest["files"]["small.reports"]
    assert reports_entry["dtype"] == "<i8" and reports_entry["shape"] == [300, 6]
    assert check_vectors(tmp_path) == []
    reports = tmp_path / "small.reports.bin"
    data = bytearray(reports.read_bytes())
    data[200 * 48 + 24] ^= 1                                   # tick 200's verdict
    reports.write_bytes(bytes(data))
    manifest["files"]["small.reports"]["sha256"] = _sha(bytes(data))
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    assert check_vectors(tmp_path) == ["small.reports"]


def test_a_damaged_given_file_is_named_and_not_run(tmp_path):
    settings = Settings(1, 1, 1, "declared", ((0,),))
    write_reward_vectors(tmp_path, [("small", settings, small_world(settings, 50, 2))])
    given = tmp_path / "small.given.bin"
    given.write_bytes(b"\xff" * len(given.read_bytes()))     # counts of -1: running it would be refused
    assert check_vectors(tmp_path) == ["small.given"]
