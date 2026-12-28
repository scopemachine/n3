"""arithmetic.md section 12: novelty, peer deviation and the cross-modal projection."""
import numpy as np

from n3e.monitor import Novelty, Projection, cca, fit_novelty, fit_projections, novelty, project, squared_distance
from n3e.quant import quantize_multiplier


def test_novelty_is_the_integer_formula():
    fitted = Novelty(np.zeros(3, np.int16), np.array([[127, 0, 0]], np.int8))
    # c = z; p = (100 * 127 + 64) >> 7 = 99; r = ((99 * 127 + 64) >> 7, 0, 0) = (98, 0, 0); residual (2, 50, -20)
    assert novelty(fitted, np.array([100, 50, -20])) == 4 + 2500 + 400
    assert novelty(Novelty(np.array([100, 50, -20], np.int16), fitted.basis), np.array([100, 50, -20])) == 0


def test_the_residual_is_clamped():
    fitted = Novelty(np.full(2, -511, np.int16), np.zeros((1, 2), np.int8))
    assert novelty(fitted, np.array([4000, 0])) == 2047 ** 2 + 511 ** 2


def low_rank_messages(n, seed, d=40, rank=5):
    rng = np.random.default_rng(seed)
    mixing = np.random.default_rng(99).normal(size=(rank, d))
    return rng.normal(size=(n, rank)) @ mixing + 0.1 * rng.normal(size=(n, d))


def test_fitted_novelty_separates_usual_messages_from_unusual_ones():
    z = low_rank_messages(2000, 0)
    spread = z.std(0)
    fitted = fit_novelty(z / spread, k=5)
    usual = [novelty(fitted, np.rint(64 * row / spread)) for row in low_rank_messages(200, 1)]
    unusual = [novelty(fitted, np.rint(64 * row)) for row in np.random.default_rng(2).normal(size=(200, 40))]
    assert fitted.basis.shape == (5, 40) and fitted.basis.dtype == np.int8 and np.median(unusual) > 20 * np.median(usual)


def test_projection_is_the_integer_formula():
    p = Projection(np.array([0, 10], np.int16), np.array([[127], [-127]], np.int8), *quantize_multiplier(0.5))
    assert project(p, np.array([64, 10])).tolist() == [4064]         # 127 * 64 / 2
    assert project(p, np.array([511, -501])).tolist() == [8191]      # clamped
    assert squared_distance([3, -4], [0, 0]) == 25


def paired(n, seed, noise=0.3):
    rng = np.random.default_rng(seed)
    latent = rng.normal(size=(n, 4))
    mix_a, mix_b = (np.random.default_rng(s).normal(size=(4, 30)) for s in (50, 51))
    return latent @ mix_a + noise * rng.normal(size=(n, 30)), latent @ mix_b + noise * rng.normal(size=(n, 30))


def test_cca_finds_what_two_messages_share():
    a, b = paired(3000, 0)
    (pa, ma), (pb, mb), correlations = cca(a, b, k=4)
    assert (correlations > 0.9).all() and pa.shape == (30, 4)
    fresh_a, fresh_b = paired(500, 1)
    assert np.corrcoef(((fresh_a - ma) @ pa)[:, 0], ((fresh_b - mb) @ pb)[:, 0])[0, 1] > 0.9


def test_integer_projections_put_matching_events_close_and_mismatched_ones_apart():
    a, b = paired(3000, 0)
    own, partner = fit_projections(a, b, k=4)
    fresh_a, fresh_b = (np.rint(64 * v) for v in paired(400, 1))
    matched = [squared_distance(project(own, x), project(partner, y)) for x, y in zip(fresh_a, fresh_b)]
    mismatched = [squared_distance(project(own, x), project(partner, y)) for x, y in zip(fresh_a, fresh_b[::-1])]
    assert np.median(mismatched) > 5 * np.median(matched) and own.matrix.dtype == np.int8
