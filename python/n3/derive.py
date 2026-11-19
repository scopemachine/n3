"""Settings derived from what a deployment states (spec/defaults.md, "Deriving settings"). Host side: the result goes
into the bundle or a calibration update; the device keeps counting in values.

The alarm rule counts values (window, hold), so its time depends on the score's event rate: a deployment whose events
are rare reacts slowly with the fitted rule. Given the reaction time it can accept and the event rate measured on site,
the window and hold shrink together to fit, down to floors below which a level is no evidence.
"""
from dataclasses import replace

WINDOW_MIN, HOLD_MIN = 4, 2


def alarm_for_reaction(params, rate_per_s, reaction_s):
    """(the alarm parameters, the reaction time they give in seconds) for a score taking `rate_per_s` values per
    second and a deployment that accepts `reaction_s` seconds to confirm a sustained change. The fitted window and hold
    are kept when the values fit; the reaction returned exceeds `reaction_s` only when even the floors do not fit."""
    if rate_per_s <= 0 or reaction_s <= 0:
        raise ValueError("the event rate and the reaction time must be positive")
    fitted = params.window + params.hold
    budget = int(rate_per_s * reaction_s)
    if budget >= fitted:
        return params, fitted / rate_per_s
    window = max(WINDOW_MIN, params.window * budget // fitted)
    hold = max(HOLD_MIN, budget - window)
    return replace(params, window=window, hold=hold), (window + hold) / rate_per_s
