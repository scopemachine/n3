"""Health on the device (spec/arithmetic.md, section 16g; decision 34): each night every hosted node is scored on the
codes it published that day, a dead sensor is named and its nodes muted, and they are heard again when they score."""
from dataclasses import dataclass

import numpy as np

from n3.reader import _rdiv, ldl

PRUNE = 3277                           # 0.05 in Q16: the bar a worth falls below
GROW = 6554                            # 0.1 in Q16: a muted node's bar while it has no baseline
N_MIN = 250                            # the fewest ticks a half scores on
N_LIMIT = 1 << 24                      # a half's ticks: it counts no more
R = 10486                              # the ridge: 0.01 x 64^2 x 2^8
L_LIMIT = 1 << 28                      # |L| in Q20 at or above it: no score
OTHERS_MAX = 64                        # the most units of others a node is scored on
RELATIONS = 2                          # nodes of other inputs a node is scored on
Z_LIMIT = 511                          # a code's clamp (section 7)
ONE = 1 << 16


class HalfSums:
    """One half's running sums of a code y and what predicts it, x: n, Σx, Σy, Σ‖y‖², Σxx^T, Σxy^T."""

    def __init__(self, x_units, y_units):
        self.n, self.syy = 0, 0
        self.sx, self.sy = np.zeros(x_units, np.int64), np.zeros(y_units, np.int64)
        self.sxx = np.zeros((x_units, x_units), np.int64)
        self.sxy = np.zeros((x_units, y_units), np.int64)

    def add(self, x, y):
        if self.n >= N_LIMIT:
            return
        x, y = np.asarray(x, np.int64), np.asarray(y, np.int64)
        self.n += 1
        self.sx += x
        self.sy += y
        self.syy += int(y @ y)
        self.sxx += np.outer(x, x)
        self.sxy += np.outer(x, y)


def _mean(total, n):
    return _rdiv(np.asarray(total, np.int64) << 8, n)


def r2(fit, score):
    """R² of y from x (Q16): fitted on one half's sums, scored on the other's; None when a half is too short."""
    if min(fit.n, score.n) < N_MIN:
        return None
    ey, eyy = _mean(score.sy, score.n), int(_mean(score.syy, score.n))
    total = eyy - int(_rdiv(ey * ey, 1 << 8).sum())
    if total <= 0:
        return 0
    if fit.sx.size == 0:
        return 0
    mx, my = _mean(fit.sx, fit.n), _mean(fit.sy, fit.n)
    W = _weights(fit, mx, my)
    if W is None:
        return 0
    ex = _mean(score.sx, score.n)
    H = (_mean(score.sxx, score.n) - _rdiv(np.outer(mx, ex), 1 << 8) - _rdiv(np.outer(ex, mx), 1 << 8)
         + _rdiv(np.outer(mx, mx), 1 << 8))
    J = (_mean(score.sxy, score.n) - _rdiv(np.outer(mx, ey), 1 << 8) - _rdiv(np.outer(ex, my), 1 << 8)
         + _rdiv(np.outer(mx, my), 1 << 8))
    Y = eyy - 2 * int(_rdiv(my * ey, 1 << 8).sum()) + int(_rdiv(my * my, 1 << 8).sum())
    V = _rdiv(H[:, :, None] * W[None, :, :], ONE).sum(1)
    residual = Y - 2 * int(_rdiv(W * J, ONE).sum()) + int(_rdiv(W * V, ONE).sum())
    return int(np.clip(ONE - _rdiv(residual * ONE, total), 0, ONE))


def _weights(fit, mx, my):
    """The ridge's W (Q16), x's units by y's, from the fit half; None when the factorisation leaves its bounds."""
    A = _mean(fit.sxx, fit.n) - _rdiv(np.outer(mx, mx), 1 << 8)
    A[np.diag_indices_from(A)] += R
    G = _mean(fit.sxy, fit.n) - _rdiv(np.outer(mx, my), 1 << 8)
    factors = ldl(A, R // 2, L_LIMIT)
    if factors is None:
        return None
    L, D = factors
    d = len(D)
    z = np.zeros_like(G)
    for i in range(d):
        z[i] = G[i] * (1 << 6) - _rdiv(L[i, :i, None] * z[:i], 1 << 20).sum(0)
    w = _rdiv(z << 10, D[:, None])
    W = np.zeros_like(G)
    for i in reversed(range(d)):
        W[i] = w[i] - _rdiv(L[i + 1:, i, None] * W[i + 1:], 1 << 20).sum(0)
    return W


@dataclass(frozen=True)
class NodeHealth:
    """One node's line of the night's report."""
    sender: int
    input: object
    worth: int                         # Q16; None when a half was too short
    inward: int                        # r2(p -> y)
    between: int                       # r2(o -> y)
    flagged: bool
    damaged: bool
    muted: bool
    baseline: int                      # None until commissioning ends
    severity: int                      # 0-255; None without a baseline or a worth


@dataclass(frozen=True)
class HealthReport:
    nodes: tuple                       # NodeHealth, in sender-id order
    named: list                        # the inputs named dead tonight
    muted: list                        # the senders muted tonight
    unmuted: list                      # the senders heard again tonight

    def node(self, sender):
        return next(n for n in self.nodes if n.sender == sender)


@dataclass(frozen=True)
class HealthSettings:
    """What a device's health needs from its deployment: the input (sensor) each hosted node reads, by sender id; the
    day's ticks; the nights of commissioning."""
    inputs: dict
    day_ticks: int
    commissioning_nights: int


class _Node:
    def __init__(self, sender, source, units, others_units):
        self.sender, self.input, self.units = sender, source, units
        self.halves = [(HalfSums(units, units), HalfSums(others_units, units)) for _ in range(2)]
        self.last_worth = None
        self.commissioned = []
        self.good_nights = 0


class Health:
    def __init__(self, nodes, day_ticks, commissioning_nights):
        """nodes: (sender id, input, units) for each node the device hosts; an input is the sensor a node reads."""
        if day_ticks < 2:
            raise ValueError("a day is at least two ticks")
        self.day_ticks, self.commissioning_nights = day_ticks, commissioning_nights
        units = {s: u for s, _, u in nodes}
        self._inputs = {s: i for s, i, _ in nodes}
        self._nodes = {}
        for s in sorted(units):
            others = self.others(s)
            if sum(units[o] for o in others) > OTHERS_MAX:
                raise ValueError(f"node {s} is scored on at most {OTHERS_MAX} units of others")
            self._nodes[s] = _Node(s, self._inputs[s], units[s], sum(units[o] for o in others))
        self.muted, self.baseline = set(), {}
        self._nights, self._tick, self._prev = 0, 0, None

    def others(self, sender):
        """Its mates (the same input's other nodes) and its relations (other inputs' lowest ids), in id order."""
        mates = [s for s in sorted(self._inputs) if s != sender and self._inputs[s] == self._inputs[sender]]
        relations = sorted(s for s in self._inputs if self._inputs[s] != self._inputs[sender])[:RELATIONS]
        return sorted(mates + relations)

    def observe(self, z):
        """One tick: each hosted node's z codes, by sender id (refused, with nothing changed, unless every node has its
        units, each within the clamp)."""
        if set(z) != set(self._nodes) or any(np.shape(z[s]) != (n.units,) or np.abs(z[s]).max() > Z_LIMIT
                                             for s, n in self._nodes.items()):
            raise ValueError(f"a code of {Z_LIMIT} at most for each of nodes {sorted(self._nodes)}, of its units")
        if self._prev is not None:
            half = 0 if 2 * self._tick < self.day_ticks else 1
            for s, node in self._nodes.items():
                own, others = node.halves[half]
                own.add(self._prev[s], z[s])
                if others.sx.size:
                    others.add(np.concatenate([z[o] for o in self.others(s)]), z[s])
        self._prev = {s: np.asarray(v, np.int64) for s, v in z.items()}
        self._tick += 1

    def night(self):
        """Scores the day, flags, mutes and reinstates; starts the next day. Returns the report."""
        scores = {s: self._score(node) for s, node in self._nodes.items()}
        commissioning = self._nights < self.commissioning_nights
        flagged, damaged = {}, {}
        for s, node in self._nodes.items():
            worth, inward, _ = scores[s]
            low_twice = worth is not None and worth < PRUNE and node.last_worth is not None and node.last_worth < PRUNE
            flagged[s] = s not in self.muted and worth is not None and (worth == 0 or low_twice)
            damaged[s] = flagged[s] and inward < PRUNE
        named, muted = self._mute(damaged)
        unmuted = self._reinstate(scores, muted)
        for s, node in self._nodes.items():
            worth = scores[s][0]
            if worth is not None:
                node.last_worth = worth
                if commissioning:
                    node.commissioned.append(worth)
            if commissioning and self._nights + 1 == self.commissioning_nights and node.commissioned:
                self.baseline[s] = sorted(node.commissioned)[(len(node.commissioned) - 1) // 2]
        self._nights += 1
        self._tick, self._prev = 0, None
        for node in self._nodes.values():
            node.halves = [(HalfSums(*own.sxy.shape), HalfSums(*others.sxy.shape)) for own, others in node.halves]
        return HealthReport(tuple(self._line(s, scores[s], flagged[s], damaged[s]) for s in self._nodes),
                            named, muted, unmuted)

    def _score(self, node):
        """(worth, r2(p -> y), r2(o -> y)), or Nones when a half was too short."""
        (fit_own, fit_others), (score_own, score_others) = node.halves
        inward = r2(fit_own, score_own)
        if inward is None:
            return None, None, None
        between = r2(fit_others, score_others) if fit_others.sx.size else 0
        return int(_rdiv(inward * (ONE - between), ONE)), inward, between

    def _mute(self, damaged):
        """Names each input with two or more damaged nodes and mutes its nodes, unless none would be heard."""
        named, muted = [], []
        for source in sorted(set(self._inputs.values()), key=lambda i: min(s for s in self._inputs if self._inputs[s] == i)):
            nodes = [s for s in self._nodes if self._inputs[s] == source]
            if sum(damaged[s] for s in nodes) < 2:
                continue
            named.append(source)
            heard_after = set(self._nodes) - self.muted - set(nodes)
            if heard_after:
                fresh = [s for s in nodes if s not in self.muted]
                self.muted.update(fresh)
                muted += fresh
        return named, muted

    def _reinstate(self, scores, muted_tonight):
        unmuted = []
        for s in sorted(self.muted - set(muted_tonight)):
            worth, inward, _ = scores[s]
            node, baseline = self._nodes[s], self.baseline.get(s)
            scored = worth is not None and worth > 0 and inward >= PRUNE
            good = scored and (worth >= GROW if baseline is None else 2 * worth >= baseline)
            node.good_nights = node.good_nights + 1 if good else 0
            if node.good_nights >= 2:
                node.good_nights = 0
                self.muted.discard(s)
                unmuted.append(s)
        return unmuted

    def _line(self, s, score, flagged, damaged):
        worth, inward, between = score
        baseline = self.baseline.get(s)
        severity = None
        if baseline is not None and worth is not None:
            severity = 0 if baseline == 0 else int(np.clip(_rdiv((baseline - worth) * 256, baseline), 0, 255))
        return NodeHealth(s, self._inputs[s], worth, inward, between, flagged, damaged, s in self.muted, baseline,
                          severity)
