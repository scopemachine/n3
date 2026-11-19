"""spec/defaults.md, "Deriving settings": the alarm's window and hold from a deployment's reaction time."""
import pytest

from n3.alarm import AlarmParams
from n3.derive import HOLD_MIN, WINDOW_MIN, alarm_for_reaction

FITTED = AlarmParams(window=20, hold=10, k_sd=3, calibrate=100)


def test_enough_values_keep_the_fitted_rule():
    params, reaction = alarm_for_reaction(FITTED, rate_per_s=1.5, reaction_s=25)      # 37 values
    assert params == FITTED and reaction == pytest.approx(30 / 1.5)


def test_fewer_values_scale_window_and_hold_down_together():
    params, reaction = alarm_for_reaction(FITTED, rate_per_s=0.5, reaction_s=30)      # 15 values
    assert (params.window, params.hold) == (10, 5) and reaction == pytest.approx(15 / 0.5)
    assert (params.k_sd, params.calibrate, params.shift) == (3, 100, 0)                 # the rest stays


def test_the_floors_hold_and_the_reaction_says_what_is_possible():
    params, reaction = alarm_for_reaction(FITTED, rate_per_s=0.25, reaction_s=20)     # 5 values: below the floors
    assert (params.window, params.hold) == (WINDOW_MIN, HOLD_MIN)
    assert reaction == pytest.approx((WINDOW_MIN + HOLD_MIN) / 0.25) and reaction > 20


@pytest.mark.parametrize("rate, reaction", [(0, 10), (1, 0), (-1, 10)])
def test_rates_and_reactions_are_positive(rate, reaction):
    with pytest.raises(ValueError):
        alarm_for_reaction(FITTED, rate, reaction)
