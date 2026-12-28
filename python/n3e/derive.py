"""Settings derived from what a deployment states (spec/defaults.md, "Deriving settings"). Host side: the result goes
into the bundle or a calibration update; the device keeps counting in values.

The alarm rule counts values (window, hold), so its time depends on the score's event rate: a deployment whose events
are rare reacts slowly with the fitted rule. Given the reaction time it can accept and the event rate measured on site,
the window and hold shrink together to fit, down to floors below which a level is no evidence.

From a deployment file (spec/deployment.md, n3e.deployment): the functions taking a deployment never substitute a
default for what it does not state; they raise NotStated, and whoever builds the bundle decides whether n³'s default
behaviour stands.
"""
import math
from dataclasses import dataclass, replace
from numbers import Real

from n3e.deployment import NotStated
from n3e.policy import DEFAULT_THETA
from n3e.reader import MOMENTS_MAX, SHIFT_MAX

WINDOW_MIN, HOLD_MIN = 4, 2
STUCK_TICKS_MAX = 65535         # the bundle's field (bundle.md, section 6)
SHARE_ONE = 1 << 32             # the whole of what an echo was, a tick before (arithmetic.md, 16j)
DAY_S = 86_400                  # a day, from one night to the next (arithmetic.md, 16g)
LOOK_TICKS_MAX = 256            # from one look at an input to the next (bundle.md, 17)
HEALTH_LOOKS_MIN = 502          # a day: 250 counted in each half, and its first, which follows none (arithmetic.md, 16g)


@dataclass(frozen=True)
class Stuck:
    """An input's stuck rule (arithmetic.md, section 12b): ticks unchanged, and the range of input bytes at which the
    sensor rests (None: it has no resting value)."""
    ticks: int
    rest: tuple = None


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


def send_theta(deployment, heard_elsewhere=False):
    """θ of a view's send policy (arithmetic.md, 11): 0 on a deployment of one device, whose messages never leave it
    (decision 55), and for a view a reader of another device hears, which hears it only through what it sends
    (decision 88); n³'s default elsewhere, and where the file states no devices."""
    return 0.0 if heard_elsewhere or len(deployment.devices or ()) == 1 else DEFAULT_THETA


def tick_s(device):
    """The tick length of `device` in seconds, as the project states it (arithmetic.md, section 16d)."""
    return device.require("tick_ms", "every setting counted in ticks") / 1000


def tick_s_of(deployment, name):
    """The tick length of the device that senses or decides `name`, which what is counted for it is counted in."""
    device = deployment.device_of(name)
    if device is None:
        raise NotStated("devices", f"the tick that {name} is counted in")
    return tick_s(device)


def look_ticks(deployment, name):
    """The ticks from one look at input `name` to the next, as inputs.every_ms states (arithmetic.md, 16j); 1 when it does not."""
    every_ms = deployment.input(name).every_ms
    if every_ms is None:
        return 1
    tick_ms = tick_s_of(deployment, name) * 1000
    ticks, stated = round(every_ms / tick_ms), f"inputs.{name}.every_ms is {every_ms:g} ms"
    if ticks > LOOK_TICKS_MAX:
        raise ValueError(f"{stated}, {every_ms / tick_ms:g} ticks of {tick_ms:g} ms; an input is looked at every {LOOK_TICKS_MAX} "
                         f"ticks at least, {LOOK_TICKS_MAX * tick_ms:g} ms")
    if not math.isclose(every_ms, ticks * tick_ms, rel_tol=1e-9):
        below = math.floor(every_ms / tick_ms)
        nearest = " or ".join(f"{k * tick_ms:g}" for k in (below, below + 1) if k)
        raise ValueError(f"{stated}, {every_ms / tick_ms:g} ticks of {tick_ms:g} ms; an input is looked at on a tick: state {nearest}")
    return ticks


def look_s(deployment, name):
    """How long from one look at input `name` to the next: the tick of the views that read it."""
    return look_ticks(deployment, name) * tick_s_of(deployment, name)


def alarm_for_deployment(params, rate_per_s, deployment):
    """alarm_for_reaction with the deployment's stated reaction time."""
    return alarm_for_reaction(params, rate_per_s,
                              deployment.needs.require("reaction_s", "the alarm's window and hold"))


def stuck_ticks(seconds, tick_length_s):
    """The whole ticks that cover `seconds`: a sensor is never called stuck sooner than stated."""
    if seconds <= 0 or tick_length_s <= 0:
        raise ValueError("the stuck time and the tick length must be positive")
    ticks = math.ceil(seconds / tick_length_s - 1e-9)
    if ticks > STUCK_TICKS_MAX:
        raise ValueError(f"{seconds} s is {ticks} ticks of {tick_length_s} s, more than {STUCK_TICKS_MAX}")
    return max(ticks, 1)


def late_ticks(delay_s, tick_length_s):
    """The whole ticks that cover the longest a press comes after what it is about (arithmetic.md, 16e)."""
    return math.ceil(delay_s / tick_length_s - 1e-9)


def share_kept(seconds, tick_length_s, where):
    """The share of an echo that a skipped tick leaves, in 1/2^32, so that about a third of it, 1/e, is left after `seconds`
    (arithmetic.md, 16j); 0: none."""
    if isinstance(seconds, bool) or not isinstance(seconds, Real) or not 0 <= seconds < math.inf:
        raise ValueError(f"{where} in a number of seconds, 0 or more, or None when it stays, not {seconds!r}")
    if seconds > tick_length_s * SHARE_ONE:
        raise ValueError(f"{where} in {seconds} s, more than the {tick_length_s * SHARE_ONE:g} s a share counts in ticks of "
                         f"{tick_length_s} s; None: it stays")
    return min(round(SHARE_ONE * math.exp(-tick_length_s / seconds)), SHARE_ONE - 1) if seconds else 0


def seconds_kept(share, tick_length_s):
    """share_kept, read back, to the four digits a person looks at."""
    return float(f"{-tick_length_s / math.log(share / SHARE_ONE):.4g}") if share else 0.0


def moments(deployment, output_name):
    """The ticks the reader of `output_name` keeps: the most any of its sources comes late."""
    tick = tick_s_of(deployment, output_name)
    kept = 0
    for source in deployment.feedback:
        if source.output == output_name:
            late = late_ticks(source.delay_s, tick)
            if late > MOMENTS_MAX:
                raise ValueError(f"feedback.{source.source}.delay_s is {source.delay_s} s, {late} ticks of {tick} s; a reader "
                                 f"keeps at most {MOMENTS_MAX}, {MOMENTS_MAX * tick:g} s (arithmetic.md, 16e)")
            kept = max(kept, late)
    return kept


def stuck_looks(deployment, name):
    """The stuck time of input `name`, in its looks."""
    return stuck_ticks(deployment.input(name).require("stuck_after_s", "its stuck rule"), look_s(deployment, name))


def stuck_for_input(deployment, name, to_input):
    """The stuck rule of input `name`: its stuck time in its looks, and its resting range mapped into the view's input
    bytes by `to_input` (the view's encoding of one reading of this sensor)."""
    ticks, rest = stuck_looks(deployment, name), deployment.input(name).rest
    return Stuck(ticks=ticks, rest=None if rest is None else (to_input(rest[0]), to_input(rest[1])))


def reader_learning(deployment, output):
    """How the reader of `output` learns: by steps where a reward says what its classes are worth (arithmetic.md, 16n); or
    as outputs.learns states; or (decision 36) from examples where its device keeps bytes across nights for their statistics
    and by steps where it keeps none."""
    if deployment.reward_of(output) is not None:
        return "steps"
    stated = deployment.output(output).learns
    if stated is not None:
        return stated
    needed_for = f"how the reader of {output} learns"
    if deployment.devices is None:
        raise NotStated("devices", needed_for)
    kept = deployment.device_of(output).require("kept_bytes", needed_for)
    return "examples" if kept > 0 else "steps"


def rebase_shift(deployment, output):
    """The rebase shift of `output`'s reader (arithmetic.md, 16e): its running statistics' time constant, 2^r ticks,
    about the stated outputs.rebase_s; 0 (not rebased) when that is 0, and where a reward says what its classes are worth."""
    if not deployment.output(output).acts and deployment.reward_of(output) is not None:
        return 0
    seconds = deployment.output(output).require("rebase_s", f"the rebasing of {output}'s reader")
    return rebase_shift_for(seconds, tick_s_of(deployment, output), f"outputs.{output}.rebase_s")


def rebase_shift_for(seconds, tick, where="rebase_s"):
    """r = round(log2(seconds / tick)), 1 to SHIFT_MAX; 0 (not rebased) for 0 s."""
    if seconds == 0:
        return 0
    shift = round(math.log2(seconds / tick))
    if not 1 <= shift <= SHIFT_MAX:
        raise ValueError(f"{where} of {seconds} s is {seconds / tick:g} ticks; the reader's rebasing takes about 2 to "
                         f"2^{SHIFT_MAX} ticks ({2 * tick:g} to {2 ** SHIFT_MAX * tick:g} s)")
    return shift


def window_ticks(reaction_s, tick_s):
    """Long-window memory in ticks for a window front (decision 54), at least 1."""
    if reaction_s <= 0 or tick_s <= 0:
        raise ValueError("reaction_s and tick_s must be positive")
    return max(1, round(reaction_s / tick_s))


def window2_ticks(reaction_s, tick_s):
    """(long, short) window memories in ticks for a two-unit window front (decision 54)."""
    long_ticks = window_ticks(reaction_s, tick_s)
    return long_ticks, max(1, long_ticks // 6)


def day_ticks(device):
    """A device's day in its ticks (arithmetic.md, 16g): from one night to the next, 86,400 s."""
    return round(DAY_S / tick_s(device))


def commissioning_nights(deployment):
    """The nights of commissioning (16g): the nights within the stated health.commissioning_s, at least one. A
    simulation that shortens its days keeps their number."""
    seconds = deployment.health.require("commissioning_s", "each view's healthy baseline")
    return max(1, math.ceil(seconds / DAY_S - 1e-9))
