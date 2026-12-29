"""arithmetic.md section 16g: health on the device, the nightly score, the report and the mute."""
import numpy as np
import pytest

from n3e.runtime import N3_ERR_UNSUPPORTED, Health, N3Error

Q16 = 1 << 16


PRUNE, GROW, N_MIN = 3277, 6554, 250  # 16g: the bar a worth falls below, a muted view's bar with no baseline, a half


def float_r2(x, y, fit, alpha=0.01, unit=64.0):
    """The held-out R^2 of y from x in floats, fitted on the rows `fit` says and scored on the rest (serial-experiments
    06, probes/health_codes.py)."""
    fx, fy, sx, sy = x[fit], y[fit], x[~fit], y[~fit]
    if np.all(sy.std(0) < 1e-9):
        return 0.0
    mx, my = fx.mean(0), fy.mean(0)
    gram = (fx - mx).T @ (fx - mx) + alpha * len(fx) * unit ** 2 * np.eye(x.shape[1])
    w = np.linalg.solve(gram, (fx - mx).T @ (fy - my))
    residual = ((sy - (sx - mx) @ w - my) ** 2).sum()
    total = ((sy - sy.mean(0)) ** 2).sum()
    return float(np.clip(1 - residual / (total + 1e-12), 0, 1))


def codes(n, units, rng, follow=0.9, scale=120):
    """z codes that follow on from themselves (an AR(1) per unit), clamped as a device's are."""
    out, state = [], np.zeros(units)
    for _ in range(n):
        state = follow * state + np.sqrt(1 - follow ** 2) * rng.normal(size=units)
        out.append(state)
    return np.clip(np.round(np.array(out) * scale), -511, 511).astype(np.int64)


def one_day(own, others=()):
    """View 1 publishes `own` for a day of len(own) ticks; views 2, 3, of inputs of their own, publish `others`, its
    relations. Its line of the night's report."""
    views = [(1, "own", own.shape[1])] + [(2 + k, f"other{k}", o.shape[1]) for k, o in enumerate(others)]
    health = Health(views, len(own), 0)
    for t in range(len(own)):
        health.observe({1: own[t], **{2 + k: o[t] for k, o in enumerate(others)}})
    return health.night().views[0]


def fit_rows(n):
    """The rows of a day of n ticks in its fit half: the first tick counts in neither (it has no previous code)."""
    return 2 * np.arange(1, n) < n


# --- the score ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("units, others", [(4, (4,)), (8, (8, 8)), (6, (8, 4))])
def test_the_integer_r2_agrees_with_the_float_one(units, others):
    rng = np.random.default_rng(units + sum(others))
    y = codes(2000, units, rng)
    mix = rng.normal(size=(units, sum(others))) * 0.3
    x = np.clip(np.round(y @ mix + rng.normal(0, 60, (2000, sum(others)))), -511, 511).astype(np.int64)
    line, fit = one_day(y, np.split(x, np.cumsum(others)[:-1], axis=1)), fit_rows(2000)
    assert line.inward / Q16 == pytest.approx(float_r2(y[:-1].astype(float), y[1:].astype(float), fit), abs=2e-3)
    assert line.between / Q16 == pytest.approx(float_r2(x[1:].astype(float), y[1:].astype(float), fit), abs=2e-3)


def test_a_lone_views_inward_r2_agrees_with_the_float_one():
    """With no others, the regression on its own codes is the night's widest: the scratch must still hold it."""
    y = codes(2000, 16, np.random.default_rng(16))
    expected = float_r2(y[:-1].astype(float), y[1:].astype(float), fit_rows(2000))
    assert one_day(y).inward / Q16 == pytest.approx(expected, abs=2e-3)


def test_a_code_that_does_not_vary_is_worth_nothing():
    line = one_day(np.full((600, 4), 37, np.int64), [codes(600, 4, np.random.default_rng(1))])
    assert line.inward == line.between == line.worth == 0


def test_a_code_the_input_repeats_scores_near_one_and_noise_near_zero():
    rng = np.random.default_rng(2)
    assert one_day(codes(1000, 6, rng, follow=0.999)).inward > 0.95 * Q16
    assert one_day(rng.integers(-300, 300, (1000, 6))).inward < 0.02 * Q16


def test_a_half_too_short_gives_no_score():
    line = one_day(codes(2 * N_MIN, 4, np.random.default_rng(3)))
    assert line.inward is None and line.worth is None


def test_a_view_with_no_others_is_worth_its_inward_score():
    line = one_day(codes(1000, 4, np.random.default_rng(4)))
    assert line.between == 0 and line.worth == line.inward


# --- the night ------------------------------------------------------------------------------------------------------

VIEWS = [(10, "left", 4), (11, "left", 4), (12, "right", 4), (13, "right", 4)]   # (sender, input, units)


def live(health, days, day_ticks, broken=lambda day: (), seed=0, views=VIEWS):
    """Feed `health` days of codes: every view follows on from itself and shares a little with its sensor's other
    view; a broken input's views repeat one code (a stuck sensor). Returns each night's report."""
    rng = np.random.default_rng(seed)
    reports = []
    for day in range(days):
        world = {name: codes(day_ticks, 4, rng) for name in ("left", "right")}
        own = {s: codes(day_ticks, units, rng) for s, _, units in views}
        for t in range(day_ticks):
            z = {}
            for s, name, units in views:
                z[s] = np.full(units, 99) if name in broken(day) else \
                    np.clip((world[name][t] + own[s][t]) // 2, -511, 511)
            health.observe(z)
        reports.append(health.night())
    return reports


def test_mates_are_the_same_inputs_views_and_relations_the_two_lowest_ids_of_other_inputs():
    health = Health(VIEWS[:3] + [(14, "third", 4)], day_ticks=600, commissioning_nights=2)
    assert health.others(10) == [11, 12, 14]                                  # its mate, then the two lowest others
    assert health.others(14) == [10, 11]
    assert Health([(10, "only", 4)], day_ticks=600, commissioning_nights=2).others(10) == []


def test_a_stuck_sensor_is_named_and_muted_the_first_night_and_healthy_ones_are_not():
    health = Health(VIEWS, day_ticks=600, commissioning_nights=2, mute=1)
    reports = live(health, 4, 600, broken=lambda day: ("right",) if day == 3 else ())
    for report in reports[:3]:
        assert not report.named and not report.muted and not any(n.flagged for n in report.views)
    last = reports[3]
    assert last.named == ["right"] and last.muted == [12, 13] and health.muted == {12, 13}
    stuck = {n.sender: n for n in last.views}
    assert stuck[12].worth == 0 and stuck[12].damaged and stuck[13].flagged


def test_a_mute_of_none_names_a_dead_sensor_and_mutes_nothing():
    health = Health(VIEWS, day_ticks=600, commissioning_nights=2, mute=0)
    reports = live(health, 4, 600, broken=lambda day: ("right",) if day == 3 else ())
    assert reports[3].named == ["right"] and reports[3].muted == [] and not health.muted
    assert reports[3].view(12).damaged and not reports[3].view(12).muted


def test_a_muted_sensor_is_heard_again_after_two_good_nights_and_its_baseline_from_commissioning():
    health = Health(VIEWS, day_ticks=600, commissioning_nights=2, mute=1)
    reports = live(health, 7, 600, broken=lambda day: ("right",) if day in (3, 4) else ())
    assert all(n.baseline is not None for n in reports[2].views)
    assert health.baseline[12] == min(r.view(12).worth for r in reports[:2])   # the lower median of two nights
    assert reports[4].muted == [] and reports[4].view(12).muted                    # still muted, still broken
    assert reports[5].unmuted == [] and reports[6].unmuted == [12, 13] and not health.muted


def test_the_last_views_heard_are_never_muted():
    health = Health(VIEWS[2:], day_ticks=600, commissioning_nights=1, mute=1)
    reports = live(health, 3, 600, broken=lambda day: ("right",) if day == 2 else (), views=VIEWS[2:])
    assert reports[2].named == ["right"] and reports[2].muted == [] and not health.muted


def test_a_night_too_early_scores_nothing_and_changes_nothing():
    health = Health(VIEWS, day_ticks=600, commissioning_nights=1, mute=1)
    live(health, 2, 600)
    report = live(health, 1, 300, broken=lambda day: ("right",))[0]               # half a day: no score half
    assert all(n.worth is None for n in report.views) and not report.muted


def test_severity_is_how_far_below_its_baseline_a_view_fell():
    health = Health(VIEWS, day_ticks=600, commissioning_nights=2, mute=1)
    reports = live(health, 4, 600, broken=lambda day: ("right",) if day == 3 else ())
    view = {n.sender: n for n in reports[3].views}
    assert view[12].severity == 256 - 1 and view[10].severity < 128
    assert PRUNE < GROW


def test_codes_beyond_their_clamp_or_for_too_few_views_are_refused_with_nothing_changed():
    health = Health(VIEWS, day_ticks=600, commissioning_nights=1)
    good = {s: np.zeros(units, np.int64) for s, _, units in VIEWS}
    health.observe(good)
    for bad in ({**good, 12: np.array([0, 0, 512, 0])}, {s: v for s, v in good.items() if s != 13},
                {**good, 12: np.zeros(3, np.int64)}):
        with pytest.raises(ValueError):
            health.observe(bad)
    assert health._observed == 1 and health._health.views[0].has_prev == 1


# --- any number of views: the bound is on what one view reads ------------------------------------------------------

THIRTY = [(s, f"input-{s % 10}", 4) for s in range(10, 40)]             # ten inputs of three views each


def two_nights(views, feed, day_ticks=600):
    health = Health(views, day_ticks=day_ticks, commissioning_nights=2)
    reports = []
    for day in range(2):
        for t in range(day * day_ticks, (day + 1) * day_ticks):
            health.observe({s: feed[s][t] for s, _, _ in views})
        reports.append(health.night())
    return reports


def test_on_a_device_of_thirty_views_each_scores_as_beside_only_its_mates_and_relations():
    rng = np.random.default_rng(5)
    world = {name: codes(1200, 4, rng) for _, name, _ in THIRTY}
    feed = {s: np.clip((world[name] + codes(1200, units, rng)) // 2, -511, 511) for s, name, units in THIRTY}
    health = Health(THIRTY, day_ticks=600, commissioning_nights=2)
    assert health.others(10) == [11, 12, 20, 30] and health.others(25) == [10, 11, 15, 35]
    whole = two_nights(THIRTY, feed)
    for sender in (10, 25, 39):
        neighbours = [n for n in THIRTY if n[0] == sender or n[0] in health.others(sender)]
        for among_all, among_its_own in zip(whole, two_nights(neighbours, feed)):
            assert among_all.view(sender) == among_its_own.view(sender)
            assert among_all.view(sender).worth is not None


def test_a_stuck_sensor_among_ten_is_muted_within_the_day():
    rng = np.random.default_rng(6)
    health = Health(THIRTY, day_ticks=600, commissioning_nights=1, mute=2)
    own = {s: codes(600, units, rng) for s, _, units in THIRTY}
    closed = []
    for t in range(600):
        health.observe({s: np.full(units, 99) if name == "input-3" else own[s][t] for s, name, units in THIRTY})
        window = health.window()
        if window:
            closed.append(window)
    assert [line.input for line in closed[0].inputs] == [f"input-{k}" for k in range(10)]
    assert closed[0].named_inputs() == ["input-3"] and closed[0].muted_inputs() == []
    assert closed[1].muted_inputs() == ["input-3"] and health.muted == {13, 23, 33}


def test_a_view_reading_more_than_3060_units_from_its_others_is_refused():
    mates = [(s, "one", 255) for s in range(10, 24)]                    # fourteen views: each would read 13 x 255
    with pytest.raises(N3Error) as refused:
        Health(mates, day_ticks=600, commissioning_nights=1)
    assert refused.value.code == N3_ERR_UNSUPPORTED
