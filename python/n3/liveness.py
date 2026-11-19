"""Liveness, the listening side of the Rhythm Machine (spec/arithmetic.md, section 15): phi accrual with the
exponential model on each sender's learnt rhythm, and suspicions grouped by link so an outage reads as "link down".
Φ = 3.32 (E2b); the device keeps a running mean instead of E2b's last 100 gaps."""
from dataclasses import dataclass

FACTOR_Q8 = 1957                    # Φ × ln 10 × 256, Φ = 3.32
WINDOW, MIN_HISTORY, QUIET_PERIODS, HORIZON_MS = 100, 10, 3, 120_000
_GAP_CAP, _WRAP = 2 ** 27 - 1, 2 ** 32


@dataclass
class _Sender:
    heard: bool = False
    last: int = 0
    mean: int = 0                   # gap in 1/16 ms
    gaps: int = 0
    period_ms: int = 0


class Liveness:
    def __init__(self, links, factor_q8=FACTOR_Q8, quiet_periods=QUIET_PERIODS, expected_period_ms=0):
        """links: the link id of each sender, by sender index. factor_q8 (Φ × ln 10 × 256) and quiet_periods are the
        spec's settings, parameters here so their sensitivity can be measured (tools/sweep.py). expected_period_ms:
        the period assumed for a sender until its first card (the listener's own heartbeat period; 0 = none)."""
        if factor_q8 <= 0 or quiet_periods <= 0 or expected_period_ms < 0:
            raise ValueError("factor_q8 and quiet_periods must be positive, expected_period_ms not negative")
        self.links = tuple(links)
        self.factor_q8, self.quiet_periods = factor_q8, quiet_periods
        self.senders = [_Sender(period_ms=expected_period_ms) for _ in self.links]

    def _elapsed(self, s, now):
        return (now - s.last) % _WRAP

    def heard(self, index, now, period_tenths=None):
        """A message from the sender arrived at `now` (ms); a heartbeat also brings its card's period."""
        s = self.senders[index]
        if s.heard:
            s.gaps = min(s.gaps + 1, WINDOW)
            delta = 16 * min(self._elapsed(s, now), _GAP_CAP) - s.mean
            s.mean += abs(delta) // s.gaps * (1 if delta >= 0 else -1)
        s.heard, s.last = True, now % _WRAP
        if period_tenths:
            s.period_ms = 100 * period_tenths

    def suspected(self, index, now):
        s = self.senders[index]
        base = s.mean if s.gaps >= MIN_HISTORY else 16 * s.period_ms
        elapsed = self._elapsed(s, now)
        within_quiet_limit = s.period_ms and elapsed <= self.quiet_periods * s.period_ms
        return s.heard and base > 0 and elapsed * 4096 > self.factor_q8 * base and not within_quiet_limit

    def link_alarm(self, index, now):
        """True when the suspected sender's silence looks like its link's: at least half of the link's other
        recently heard senders are quiet too."""
        if not self.suspected(index, now):
            return False
        recent = quiet = 0
        for other, s in enumerate(self.senders):
            if other == index or self.links[other] != self.links[index] or not s.heard:
                continue
            elapsed = self._elapsed(s, now)
            if elapsed <= HORIZON_MS:
                recent += 1
                quiet += self._quiet(other, now)
        return recent > 0 and 2 * quiet >= recent

    def _quiet(self, index, now):
        """Silent beyond quiet_periods heartbeat periods; while no period is known, suspected on its own rhythm."""
        s = self.senders[index]
        if s.period_ms:
            return self._elapsed(s, now) > self.quiet_periods * s.period_ms
        return self.suspected(index, now)
