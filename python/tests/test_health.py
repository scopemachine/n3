"""arithmetic.md section 16g: health on the device, the nightly score, the report and the mute."""
import numpy as np
import pytest

from n3.health import GROW, N_MIN, PRUNE, Health, HalfSums, r2

Q16 = 1 << 16


def float_r2(a, b, alpha=0.01, unit=64.0):
    """The held-out R^2 of the health probe's device-shaped score (serial-experiments 06, probes/health_codes.py)."""
    half = len(a) // 2
    fa, fb, sa, sb = a[:half], b[:half], a[half:], b[half:]
    if np.all(sb.std(0) < 1e-9):
        return 0.0
    ma, mb = fa.mean(0), fb.mean(0)
    gram = (fa - ma).T @ (fa - ma) + alpha * half * unit ** 2 * np.eye(a.shape[1])
    w = np.linalg.solve(gram, (fa - ma).T @ (fb - mb))
    residual = ((sb - (sa - ma) @ w - mb) ** 2).sum()
    total = ((sb - sb.mean(0)) ** 2).sum()
    return float(np.clip(1 - residual / (total + 1e-12), 0, 1))


def sums_of(x, y):
    """The fit and score halves' sums of a pair, as a device keeps them."""
    half = len(x) // 2
    out = []
    for part in (slice(0, half), slice(half, None)):
        s = HalfSums(x.shape[1], y.shape[1])
        for xi, yi in zip(x[part], y[part]):
            s.add(xi, yi)
        out.append(s)
    return out


def codes(n, units, rng, follow=0.9, scale=120):
    """z codes that follow on from themselves (an AR(1) per unit), clamped as a device's are."""
    out, state = [], np.zeros(units)
    for _ in range(n):
        state = follow * state + np.sqrt(1 - follow ** 2) * rng.normal(size=units)
        out.append(state)
    return np.clip(np.round(np.array(out) * scale), -511, 511).astype(np.int64)


# --- the score ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("units, others", [(4, 4), (6, 18), (16, 48), (16, 64)])
def test_the_integer_r2_agrees_with_the_float_one(units, others):
    rng = np.random.default_rng(units + others)
    y = codes(2001, units, rng)
    x_own = y[:-1]
    mix = rng.normal(size=(units, others)) * 0.3
    x_others = np.clip(np.round(y[1:] @ mix + rng.normal(0, 60, (2000, others))), -511, 511).astype(np.int64)
    for x in (x_own, x_others):
        fit, score = sums_of(x, y[1:])
        assert r2(fit, score) / Q16 == pytest.approx(float_r2(x.astype(float), y[1:].astype(float)), abs=2e-3)


def test_a_code_that_does_not_vary_is_worth_nothing():
    rng = np.random.default_rng(1)
    x = codes(600, 4, rng)
    y = np.full((600, 4), 37, np.int64)
    fit, score = sums_of(x, y)
    assert r2(fit, score) == 0


def test_a_code_the_input_repeats_scores_near_one_and_noise_near_zero():
    rng = np.random.default_rng(2)
    y = codes(1001, 6, rng, follow=0.999)
    fit, score = sums_of(y[:-1], y[1:])
    assert r2(fit, score) > 0.95 * Q16
    noise = rng.integers(-300, 300, (1000, 6))
    fit, score = sums_of(noise[:-1], noise[1:])
    assert r2(fit, score) < 0.02 * Q16


def test_a_half_too_short_gives_no_score():
    rng = np.random.default_rng(3)
    y = codes(2 * N_MIN - 2, 4, rng)
    fit, score = sums_of(y[:-1], y[1:])
    assert r2(fit, score) is None


def test_sums_stay_exact_and_a_half_at_its_limit_counts_no_more():
    s = HalfSums(2, 2)
    s.add(np.array([511, -511]), np.array([-511, 511]))
    assert s.sxx.tolist() == [[511 * 511, -511 * 511], [-511 * 511, 511 * 511]] and s.syy == 2 * 511 * 511
    s.n = 1 << 24
    s.add(np.array([1, 1]), np.array([1, 1]))
    assert s.n == 1 << 24 and s.sx.tolist() == [511, -511]


# --- the night ------------------------------------------------------------------------------------------------------

NODES = [(10, "left", 4), (11, "left", 4), (12, "right", 4), (13, "right", 4)]   # (sender, input, units)


def live(health, days, day_ticks, broken=lambda day: (), seed=0, nodes=NODES):
    """Feed `health` days of codes: every node follows on from itself and shares a little with its sensor's other
    node; a broken input's nodes repeat one code (a stuck sensor). Returns each night's report."""
    rng = np.random.default_rng(seed)
    reports = []
    for day in range(days):
        world = {name: codes(day_ticks, 4, rng) for name in ("left", "right")}
        own = {s: codes(day_ticks, units, rng) for s, _, units in nodes}
        for t in range(day_ticks):
            z = {}
            for s, name, units in nodes:
                z[s] = np.full(units, 99) if name in broken(day) else \
                    np.clip((world[name][t] + own[s][t]) // 2, -511, 511)
            health.observe(z)
        reports.append(health.night())
    return reports


def test_mates_are_the_same_inputs_nodes_and_relations_the_two_lowest_ids_of_other_inputs():
    health = Health(NODES + [(14, "third", 4)], day_ticks=600, commissioning_nights=2)
    assert health.others(10) == [11, 12, 13]
    assert health.others(14) == [10, 11]
    assert Health([(10, "only", 4)], day_ticks=600, commissioning_nights=2).others(10) == []


def test_a_stuck_sensor_is_named_and_muted_the_first_night_and_healthy_ones_are_not():
    health = Health(NODES, day_ticks=600, commissioning_nights=2)
    reports = live(health, 4, 600, broken=lambda day: ("right",) if day == 3 else ())
    for report in reports[:3]:
        assert not report.named and not report.muted and not any(n.flagged for n in report.nodes)
    last = reports[3]
    assert last.named == ["right"] and last.muted == [12, 13] and health.muted == {12, 13}
    stuck = {n.sender: n for n in last.nodes}
    assert stuck[12].worth == 0 and stuck[12].damaged and stuck[13].flagged


def test_a_muted_sensor_is_heard_again_after_two_good_nights_and_its_baseline_from_commissioning():
    health = Health(NODES, day_ticks=600, commissioning_nights=2)
    reports = live(health, 7, 600, broken=lambda day: ("right",) if day in (3, 4) else ())
    assert all(n.baseline is not None for n in reports[2].nodes)
    assert health.baseline[12] == min(r.node(12).worth for r in reports[:2])   # the lower median of two nights
    assert reports[4].muted == [] and reports[4].node(12).muted                    # still muted, still broken
    assert reports[5].unmuted == [] and reports[6].unmuted == [12, 13] and not health.muted


def test_the_last_nodes_heard_are_never_muted():
    health = Health(NODES[2:], day_ticks=600, commissioning_nights=1)
    reports = live(health, 3, 600, broken=lambda day: ("right",) if day == 2 else (), nodes=NODES[2:])
    assert reports[2].named == ["right"] and reports[2].muted == [] and not health.muted


def test_a_night_too_early_scores_nothing_and_changes_nothing():
    health = Health(NODES, day_ticks=600, commissioning_nights=1)
    live(health, 2, 600)
    report = live(health, 1, 300, broken=lambda day: ("right",))[0]               # half a day: no score half
    assert all(n.worth is None for n in report.nodes) and not report.muted


def test_severity_is_how_far_below_its_baseline_a_node_fell():
    health = Health(NODES, day_ticks=600, commissioning_nights=2)
    reports = live(health, 4, 600, broken=lambda day: ("right",) if day == 3 else ())
    node = {n.sender: n for n in reports[3].nodes}
    assert node[12].severity == 256 - 1 and node[10].severity < 128
    assert PRUNE < GROW


def test_codes_beyond_their_clamp_or_for_too_few_nodes_are_refused_with_nothing_changed():
    health = Health(NODES, day_ticks=600, commissioning_nights=1)
    good = {s: np.zeros(units, np.int64) for s, _, units in NODES}
    health.observe(good)
    for bad in ({**good, 12: np.array([0, 0, 512, 0])}, {s: v for s, v in good.items() if s != 13},
                {**good, 12: np.zeros(3, np.int64)}):
        with pytest.raises(ValueError):
            health.observe(bad)
    assert health._tick == 1
