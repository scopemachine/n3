"""Why a device decided what it did, and what a word changed (arithmetic.md, 16m)."""
import numpy as np
import pytest

from n3e import seen
from n3e.runtime import C, DeviceLoop, N3Error
from tests.test_seen import LET_GO, PRESSED, Pads, build

SAYS_ON = '\n[[feedback]]\noutput = "lamp"\nfrom = "it-was-on"\nclass = "on"\n\n[[devices]]'


@pytest.fixture(scope="module")
def pads(tmp_path_factory):
    return build("project", tmp_path_factory.mktemp("pads"))


@pytest.fixture(scope="module", params=["corrections", "natural"])
def learner(request, tmp_path_factory):
    """The lamp, learning either way."""
    learns = {} if request.param == "corrections" else {"rebase_s = 0": 'rebase_s = 0\nlearns = "natural"',
                                                        "kept_bytes = 0": "kept_bytes = 16384", "bytes = 8192": "bytes = 65536"}
    return build("project", tmp_path_factory.mktemp(request.param), **learns)


def watched(device):
    pads = Pads(device)
    pads.loop.watch()
    return pads


def lamp(pads):
    return pads.record()["outputs"]["lamp"]


# --- what a word changed ---------------------------------------------------------------------------------------------------

def test_a_word_shows_what_its_moment_weighed_before_it_and_after(learner):
    """Before: what the lamp's decision weighed when it was taken. After: what a device that starts with what this one had learnt
    by then makes of that same moment."""
    taught = watched(learner).tick(PRESSED)
    decision = lamp(taught)
    word = taught.tick(LET_GO, pressed=True).record()["words"]["button"]
    assert word["learnt"] and word["before"] == decision and word["was"] == decision["decided"]
    another = Pads(learner)
    another.loop.load(taught.loop.snapshot())
    assert word["after"] == lamp(another.tick(PRESSED)) and word["after"]["decided"] == word["named"]


def test_a_late_word_shows_the_moment_it_went_to_not_the_last_one(tmp_path):
    """A touch, five ticks of silence, the word: twice, since a lamp that has learnt nothing weighs nothing at any moment."""
    late = watched(build("project", tmp_path, **{'from = "button"': 'from = "button"\ndelay_s = 1'}))
    for _ in range(2):
        for _ in range(30):
            late.tick(LET_GO)
        touched = lamp(late.tick(PRESSED))
        for _ in range(5):
            silent = lamp(late.tick(LET_GO))
        word = late.tick(LET_GO, pressed=True).record()["words"]["button"]
        assert word["ago"] == 5 and word["before"] == touched
        assert word["after"]["decided"] == word["named"] != touched["decided"]
    assert touched != silent


def test_a_word_that_found_it_right_changed_nothing(tmp_path):
    pads = watched(build("project", tmp_path, **{"\n[[devices]]": SAYS_ON}))
    pads.tick(PRESSED).tick(PRESSED, pressed=lamp(pads)["decided"] == "off")
    assert lamp(pads.tick(PRESSED))["decided"] == "on"
    pads.loop.press(pads.loop.feedback("it-was-on"))
    word = pads.tick(PRESSED).record()["words"]["it-was-on"]
    assert word["took"] and not word["learnt"] and word["was"] == word["named"] == "on"
    assert word["before"] == word["after"] and np.any(list(word["before"]["always"].values()))
    changed = seen.changed(word)
    assert changed["over"] == "off" and changed["before"] == changed["after"] > 0


def test_a_word_about_no_moment_shows_none(pads):
    word = watched(pads).tick(PRESSED, pressed=True).record()["words"]["button"]
    assert word["took"] and word["was"] is None and word["before"] is None and word["after"] is None
    assert seen.changed(word) is None


def test_what_a_word_changed_is_shown_on_its_tick_alone(pads):
    lit = watched(pads).tick(PRESSED).tick(PRESSED, pressed=True)
    assert lit.record()["words"]["button"]["before"] is not None
    word = lit.tick(PRESSED).record()["words"]["button"]
    assert not word["took"] and word["before"] is None and word["after"] is None


def test_a_loop_not_told_to_watch_says_so_when_asked(pads):
    word = Pads(pads).tick(PRESSED).tick(PRESSED, pressed=True).record()["words"]["button"]
    assert "before" not in word and "after" not in word
    with pytest.raises(ValueError, match="watch"):
        seen.changed(word)


def test_a_device_watched_for_its_words_does_and_learns_the_same(learner):
    seen_all, alone, rng = watched(learner), Pads(learner), np.random.default_rng(5)
    for _ in range(300):
        frame, pressed = (rng.integers(0, 2, 4) * 200).astype(np.uint8), rng.random() < 0.1
        assert seen_all.tick(frame, pressed).last.decisions == alone.tick(frame, pressed).last.decisions
        seen_all.record()
    assert seen_all.loop.snapshot() == alone.loop.snapshot()


def test_only_a_word_that_names_a_class_can_be_watched(tmp_path):
    """The driver's hand gives targets: what they move is the regression of an output that acts, not one moment's weights."""
    loop = DeviceLoop(build("driver", tmp_path).device_bundle())
    loop.watch()                                                               # of its sources, those that press: none here
    with pytest.raises(N3Error) as refused:
        loop.watch(loop.feedback("hand"))
    assert refused.value.code == C.N3_ERR_ARGUMENT


# --- the two readings, on numbers anyone can add up ---------------------------------------------------------------------------

def weighing(always, **nodes):
    """`always` and each unit's row, a value a class: a, b, c."""
    classes = "abc"[:len(always)]
    sums = [a + sum(row[c] for gives in nodes.values() for units in gives.values() for row in units) for c, a in enumerate(always)]
    return {"columns": list(classes), "decided": classes[sums.index(max(sums))], "weighed": nodes, "always": dict(zip(classes, always)),
            "sums": dict(zip(classes, sums))}


def test_why_sets_what_it_decided_against_the_class_it_nearly_was():
    """a 2, b 4, c 3: b, over c. The eye's edge spoke for b by 6 and its glow against by 5, so without the edge it was c."""
    eye = {"edge": [[1, 5, 0], [0, 1, 0]], "glow": [[0, -2, 3]]}
    assert seen.why(weighing([1, 0, 0], eye=eye)) == {
        "decided": "b", "over": "c", "by": 1, "always": 0,
        "parts": [{"node": "eye", "name": "edge", "by": 6, "units": [5, 1], "without": "c"},
                  {"node": "eye", "name": "glow", "by": -5, "units": [-5], "without": "b"}]}


def test_what_two_say_alike_neither_turned():
    why = seen.why(weighing([1, 0], eye={"edge": [[0, 3]]}, ear={"hum": [[0, 3]]}))
    assert why["by"] == 5 and why["always"] == -1
    assert [(part["node"], part["by"], part["without"]) for part in why["parts"]] == [("ear", 3, "b"), ("eye", 3, "b")]


def test_a_tie_goes_to_the_first_class_as_the_decision_does():
    even = seen.why(weighing([2, 0], eye={"edge": [[0, 2]]}))
    assert (even["decided"], even["over"], even["by"], even["parts"][0]["without"]) == ("a", "b", 0, "a")
    nothing = seen.why(weighing([0, 0, 0], eye={"edge": [[0, 0, 0]]}))
    assert (nothing["decided"], nothing["over"], nothing["by"]) == ("a", "b", 0)


def test_why_of_an_output_that_acts_is_what_makes_up_its_value():
    wheel = {"columns": ["value"], "decided": "value", "weighed": {"road": {"clear": [[700], [-100]]}}, "always": {"value": -90}, "sums": {"value": 510}}
    assert seen.why(wheel) == {"decided": "value", "over": None, "by": 510, "always": -90,
                               "parts": [{"node": "road", "name": "clear", "by": 600, "units": [700, -100], "without": -90}]}


def test_a_device_that_heard_nothing_has_no_why(pads):
    assert seen.why(lamp(Pads(pads))) is None


def test_changed_sets_the_class_named_against_the_one_it_was():
    """It was b by 4; the word named a, which is ahead by 3 since. Most of that came off the edge."""
    before = weighing([0, 1], eye={"edge": [[0, 4]], "glow": [[1, 0]]})
    after = weighing([1, 0], eye={"edge": [[2, 1]], "glow": [[1, 0]]})
    word = {"was": "b", "named": "a", "before": before, "after": after}
    assert seen.changed(word) == {
        "named": "a", "over": "b", "before": -4, "after": 3, "always": [-1, 1],
        "parts": [{"node": "eye", "name": "edge", "before": -4, "after": 1, "units": [[-4], [1]]},
                  {"node": "eye", "name": "glow", "before": 1, "after": 1, "units": [[1], [1]]}]}


# --- on a life ----------------------------------------------------------------------------------------------------------------

def test_on_a_life_both_readings_add_up_to_what_was_decided(learner):
    """400 ticks and a "wrong" at random on some: why's parts make up the lead of the class decided, and changed's that of the
    class the word named, further ahead after it than before."""
    pads, rng, words = watched(learner), np.random.default_rng(3), 0
    for _ in range(400):
        frame = (rng.integers(0, 2, 4) * 200).astype(np.uint8)
        output = lamp(pads.tick(frame))
        why = seen.why(output)
        assert why["by"] == why["always"] + sum(part["by"] for part in why["parts"]) >= 0
        assert why["by"] == output["sums"][why["decided"]] - output["sums"][why["over"]] and why["decided"] == output["decided"]
        weights = [abs(part["by"]) for part in why["parts"]]
        assert weights == sorted(weights, reverse=True)
        if rng.random() < 0.1:
            changed, words = seen.changed(pads.tick(frame, pressed=True).record()["words"]["button"]), words + 1
            assert changed["over"] == why["decided"] and changed["named"] == why["over"] and changed["before"] == -why["by"]
            assert changed["after"] == changed["always"][1] + sum(part["after"] for part in changed["parts"]) > changed["before"]
    assert words >= 20
