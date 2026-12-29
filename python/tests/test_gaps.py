"""Time nobody saw (arithmetic.md, 16j): over skipped ticks an echo of what just happened fades at its own pace, what is usual
and what was learnt stay, and a word given before the gap ends is about what came before it."""
import math

import numpy as np
import pytest

from n3e import ops, seen
from n3e.front import make_front, start_front, step_front
from n3e.graph import GRAPH
from n3e.runtime import Now
from n3e.v1 import Frame, IntakeBuild
from tests.test_acting import PER, SENDERS, Act, heard, linear, two_inputs
from tests.test_core import intake
from tests.test_seen import LET_GO, PRESSED, Pads, build

TICK_S = 0.1
FOREVER = 2 ** 32 - 1                                       # the most ticks a gap is told as

# A touch fills what it keeps, and until the next one it leaves all as it is, so that only a gap moves it.
KEEPER_C = """
#include "n3_core.h"

typedef struct {
    n3_kept_u8s_t last;
    n3_kept_i32s_t slow, quick, stays;
    n3_kept_i64s_t far;
    n3_kept_u64s_t most;
    n3_units_t felt;
} keeper_t;

static void keeper_step(const keeper_t *keeper, const n3_frame_t *takes)
{
    keeper->felt.at[0] = takes->at[0];
    if (takes->at[0] == 0) {
        return;
    }
    keeper->last.at[0] = 0, keeper->last.at[1] = 255, keeper->last.at[2] = 9;
    keeper->slow.at[0] = keeper->quick.at[0] = keeper->stays.at[0] = 1000000;
    keeper->slow.at[1] = keeper->quick.at[1] = keeper->stays.at[1] = -1000000;
    keeper->far.at[0] = INT64_MIN, keeper->far.at[1] = INT64_MAX;
    keeper->most.at[0] = 0, keeper->most.at[1] = UINT64_MAX;
}

N3_CORE(keeper_t) keeper_core = {.step = keeper_step};
"""
STARTS = {"last": [9, 9, 9], "slow": [0, 0], "quick": [300, -300], "stays": [7, 7],
          "far": [2 ** 63 - 1, -2 ** 63], "most": [2 ** 64 - 1, 0]}
FILLED = {"last": [0, 255, 9], "slow": [10 ** 6, -10 ** 6], "quick": [10 ** 6, -10 ** 6], "stays": [10 ** 6, -10 ** 6],
          "far": [-2 ** 63, 2 ** 63 - 1], "most": [0, 2 ** 64 - 1]}
FADES = {"last": 0, "slow": 20.0, "quick": 0.5, "stays": None, "far": 20.0, "most": 20.0}
TOUCH, NOTHING = np.ones((1, 1, 1, 1), np.uint8), np.zeros((1, 1, 1, 1), np.uint8)


@pytest.fixture(scope="module")
def keeper(tmp_path_factory):
    made = intake(tmp_path_factory.mktemp("keeper"), KEEPER_C, "keeper", takes=Frame("touch", (1, 1, 1)), gives={"felt": 1},
                  keeps={**STARTS, "most": np.array(STARTS["most"], np.uint64)}, fades=FADES)     # as a list, numpy's floats
    return made.front(IntakeBuild(TICK_S, None, None)).make()[0]


def left(keeper, skipped):
    """What it keeps by name, touched once and then not for `skipped` ticks that did not run."""
    _, state = step_front(keeper, TOUCH, start_front(keeper))
    _, state = step_front(keeper, NOTHING, state, skipped)
    kept, at = {}, 0
    for member, count, _ in keeper.runs.kept(keeper.blob):
        kept[member.name] = np.frombuffer(state, member.kind, count, at).tolist()
        at += -(-count * member.kind().itemsize // 8) * 8
    return kept


# --- an echo fades --------------------------------------------------------------------------------------------------

def test_without_a_gap_nothing_fades(keeper):
    assert left(keeper, 0) == FILLED


@pytest.mark.parametrize("seconds, share", [(2, math.exp(-0.1)), (20, math.exp(-1)), (40, math.exp(-2))])
def test_after_the_time_stated_about_a_third_is_left(keeper, seconds, share):
    assert left(keeper, round(seconds / TICK_S))["slow"] == pytest.approx([share * 1e6, -share * 1e6], abs=2)


def test_it_fades_toward_what_it_started_from(keeper):
    third = 300 + (1e6 - 300) / math.e                       # of the way back to 300, and to -300
    assert left(keeper, round(0.5 / TICK_S))["quick"] == pytest.approx([third, -third], abs=2)


def test_after_a_long_gap_all_is_as_it_started_but_what_stays(keeper):
    fresh = {**STARTS, "stays": FILLED["stays"]}
    assert left(keeper, 10 ** 6) == fresh and left(keeper, FOREVER) == fresh


def test_what_lasts_no_time_is_gone_after_one_skipped_tick(keeper):
    kept = left(keeper, 1)
    assert kept["last"] == STARTS["last"] and kept["stays"] == FILLED["stays"]


@pytest.mark.parametrize("name", ["slow", "quick", "far", "most"])
@pytest.mark.parametrize("place", [0, 1])
def test_a_longer_gap_leaves_less_and_none_goes_past_the_start(keeper, name, place):
    """Across the whole width of 64 bits too, where no signed number holds the way back."""
    start, filled = STARTS[name][place], FILLED[name][place]
    ways = [(left(keeper, n)[name][place] - start) * (1 if filled > start else -1)
            for n in (0, 1, 2, 3, 7, 50, 199, 200, 201, 1000, 5000, 10 ** 5, FOREVER)]
    assert ways == sorted(ways, reverse=True) and ways[0] == abs(filled - start) and ways[-1] == 0


def test_two_gaps_fade_as_much_as_one_as_long(keeper):
    _, state = step_front(keeper, TOUCH, start_front(keeper))
    whole = left(keeper, 150)["slow"]
    for skipped in (100, 50):
        _, state = step_front(keeper, NOTHING, state, skipped)
    at = 8                                                    # after `last`
    assert np.frombuffer(state, np.int32, 2, at).tolist() == pytest.approx(whole, abs=2)


# --- n³'s own operations ---------------------------------------------------------------------------------------------

def frames(*values):
    return np.array(values, np.uint8).reshape(-1, 1, 1, 1)


def graph(**ports):
    made = ops.Graph((1, 1, 1))
    made.ports(**{name: of(made.input) for name, of in ports.items()})
    return make_front(GRAPH, made.program())


def changed(x):
    """How far it is from the tick before."""
    return ops.absdiff(x, ops.delay(x))


@pytest.mark.parametrize("a_tick", [3, -3])
@pytest.mark.parametrize("skipped", [0, 1, 7, 40])
def test_what_moves_evenly_changed_by_a_ticks_worth_after_any_gap(a_tick, skipped):
    front, rises = graph(a=changed), a_tick > 0
    first = 10 if rises else 245
    _, state = step_front(front, frames(first, first + a_tick), start_front(front))
    then = first + a_tick * (skipped + 2)
    (units,), _ = step_front(front, frames(then, then + a_tick), state, skipped)
    assert units.ravel().tolist() == [3, 3]                   # and on the tick after it, seen as ever


def test_what_stood_still_over_a_gap_did_not_change_and_the_first_tick_has_no_before():
    front = graph(a=changed)
    (units,), state = step_front(front, frames(90), start_front(front), 12)
    (after,), _ = step_front(front, frames(90), state, 12)
    assert units.ravel().tolist() == after.ravel().tolist() == [0]


def test_a_mean_of_what_is_usual_is_as_it_was_after_a_gap():
    front = graph(a=lambda x: ops.leaky(x, 4))
    _, state = step_front(front, frames(*[200] * 9, *[40] * 9), start_front(front))
    ran, slept = (step_front(front, frames(90, 90), state, skipped) for skipped in (0, 10 ** 6))
    assert ran[0][0].tolist() == slept[0][0].tolist() and ran[1] == slept[1]


# --- a device ----------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def pads(tmp_path_factory):
    """Four pads whose holds are counted and fade in a second; a word reaches back two."""
    return build("project", tmp_path_factory.mktemp("late"), **{'from = "button"': 'from = "button"\ndelay_s = 2'})


def held(pads, skipped):
    """How long it takes pad 1 to have been held: for 30 ticks, a gap, and one more."""
    device = Pads(pads)
    for _ in range(30):
        device.tick(PRESSED)
    if skipped:
        device.loop.missed(skipped)
    return device.tick(PRESSED).record()["views"]["holds"]["keeps"]["ticks"][1]


def test_a_device_that_overran_knows_what_was_going_on_and_one_that_slept_does_not(pads):
    assert held(pads, 0) == 31 and held(pads, 1) == 1 + round(30 * math.exp(-0.1)) and held(pads, 600) == 1


def test_a_word_before_the_gap_ends_is_about_what_came_before_it(pads):
    slept, stayed = Pads(pads), Pads(pads)
    for device in (slept, stayed):
        for frame in (LET_GO, LET_GO, PRESSED, LET_GO, LET_GO):
            device.tick(frame)
    slept.loop.missed(600)
    words = [device.tick(LET_GO, pressed=True).record()["words"]["button"] for device in (slept, stayed)]
    assert words[0] == words[1] and words[0]["ago"] == 2 and words[0]["learnt"]


def test_a_word_after_the_gap_finds_only_what_came_since(pads):
    device = Pads(pads)
    for frame in (LET_GO, PRESSED, LET_GO):
        device.tick(frame)
    device.loop.missed(600)
    assert device.tick(LET_GO).tick(LET_GO, pressed=True).record()["words"]["button"]["ago"] == 0


# --- the trace of an output that acts (16l) -----------------------------------------------------------------------------

UNIT_0, UNIT_1 = ([8 + 7 * (j == k) for j in range(len(SENDERS) * PER)] for k in (0, 1))


def acting():
    """Taught on codes that are 8 in the mean, where every feature is 0; it acts, and no side has come."""
    reader, rng = two_inputs(Act(-1000, 1000, 0, 0, 1000)), np.random.default_rng(1)
    for t in range(0, 400, 2):
        codes = rng.integers(1, 16, len(SENDERS) * PER)
        for k, shown in enumerate((codes, 16 - codes)):
            reader.step(heard(shown, t + k))
            reader.target(linear(16 * (shown - 8)))
    reader.taught()
    return reader


def moved(reader):
    """What a side does to each weight."""
    before = reader.readout.weights[:, 0].astype(int)
    assert reader.side(1) == 1
    return reader.readout.weights[:, 0] - before


@pytest.mark.parametrize("skipped", [0, 1, 5, 20])
def test_a_side_reaches_a_moment_before_the_gap_as_if_the_gap_had_been_run(skipped):
    """Each tick keeps 230 parts in 256 of the trace (16l)."""
    reader = acting()
    reader.step(heard(UNIT_0, 400), Now(400))
    reader.step(heard(UNIT_1, 401 + skipped), Now(401 + skipped, skipped=skipped))
    change = moved(reader)
    assert change[1] < -100 and change[0] / change[1] == pytest.approx((230 / 256) ** (skipped + 1), abs=0.02)


def test_after_a_long_gap_a_side_is_about_what_came_since():
    slept, new = acting(), acting()
    slept.step(heard(UNIT_0, 400), Now(400))
    for reader in (slept, new):
        reader.step(heard(UNIT_1, 5000), Now(5000, skipped=4599))
    assert moved(slept).tolist() == moved(new).tolist()


def test_a_gap_is_time_for_the_trace_also_when_the_tick_after_it_hears_nothing():
    reader = acting()
    reader.step(heard(UNIT_0, 400), Now(400))
    assert not reader.step([], Now(5000, skipped=4599)).acting.usable
    reader.step(heard(UNIT_1, 5001), Now(5001))
    change = moved(reader)
    assert change[1] < -100 and change[0] == 0
