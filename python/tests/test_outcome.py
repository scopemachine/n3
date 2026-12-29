"""A reward for an output that decides (spec/deployment.md, "[[rewards]]"; arithmetic.md, 16n), as a project states it: a lamp
that nobody teaches, told only how things went, and what it says of why."""
import numpy as np
import pytest

from n3e import seen
from n3e.bundle import read_bundle, read_device_bundle, write_device_bundle
from n3e.cli import main
from n3e.critics import outcome
from n3e.deployment import parse
from n3e.project import build_project
from n3e.runtime import C, DeviceLoop, N3Error
from tests.test_seen import HERE, LET_GO, PRESSED, Pads, build

PROJECT = (HERE / "outside" / "project" / "n3.toml").read_text()
COMFORT = '[[rewards]]\nname = "comfort"\noutput = "lamp"\ndelay_s = 0.55\n\n'          # six ticks of 0.1 s
FELT = {'from = "button"': 'from = "button"\nweight = 40', "[[devices]]": COMFORT + "[[devices]]"}
NOBODY = {'[[feedback]]\noutput = "lamp"\nfrom = "button"\n\n': "", "[[devices]]": COMFORT + "[[devices]]"}


def stated(changes=None, **more):
    text = PROJECT
    for old, new in ((changes or FELT) | more).items():
        assert old in text
        text = text.replace(old, new)
    return text


@pytest.fixture(scope="module")
def felt(tmp_path_factory):
    return build("project", tmp_path_factory.mktemp("felt"), **FELT)


def lives(pads, touches, good=9, liked="on"):
    """Now and then its second pad is touched; the lamp stays as it chose then, and is liked or not half a second after."""
    names = pads.names["outputs"][0]["columns"]
    for _ in range(touches):
        for _ in range(8):
            pads.tick(LET_GO)
        chosen = names[pads.tick(PRESSED).last.decisions[0]]
        for t in range(6):
            if t > 0:
                pads.loop.done("lamp", None)
            if t == 3:
                pads.loop.reward(0, good if chosen == liked else -good)
            pads.tick(LET_GO)
    return pads.tick(LET_GO).tick(PRESSED)


def still(pads):
    """Until no moment is left to be judged; then the second pad, whose moment will not be judged either."""
    for _ in range(8):
        pads.loop.done("lamp", None)
        pads.tick(LET_GO)
    pads.loop.done("lamp", None)
    return pads.tick(PRESSED)


# --- what it learns, and what it says of it ------------------------------------------------------------------------------

def test_a_lamp_nobody_teaches_comes_to_do_what_is_liked(tmp_path):
    alone = Pads.__new__(Pads)
    device = build("project", tmp_path, **NOBODY)
    alone.loop, alone.names, alone.now = DeviceLoop(device.device_bundle()), seen.names(device), LET_GO
    alone.loop.frame("pads", lambda: alone.now)
    assert lives(alone, 30, liked="on").record()["outputs"]["lamp"]["decided"] == "on"
    assert lives(alone, 60, liked="off").record()["outputs"]["lamp"]["decided"] == "off"


def test_a_lamp_whose_choices_are_much_closer_than_its_window_still_learns(tmp_path):
    """Touched every half second and judged over six: twelve choices in a window, more than are held open at once."""
    device = build("project", tmp_path, **NOBODY | {"delay_s = 0.55": "delay_s = 6"})
    loop, now, due, right = DeviceLoop(device.device_bundle()), [LET_GO], {}, []
    loop.frame("pads", lambda: now[0])
    touches, want = (PRESSED, np.array([200, 0, 0, 0], np.uint8)), (1, 0)
    order = np.random.default_rng(0).integers(2, size=600)
    for tick in range(5 * len(order)):
        choosing, which = tick % 5 == 0, order[tick // 5]
        now[0] = touches[which] if choosing else LET_GO
        if tick % 5 != 1:                                       # busy with the last choice until the next
            loop.done("lamp", None)
        loop.reward(0, due.pop(tick, 0))
        decided = loop.tick().decisions[0]
        if choosing:
            right.append(decided == want[which])
            due[tick + 56] = 20 if right[-1] else -20           # felt late in the window, not at once
    assert np.mean(right[-100:]) >= 0.95                        # 0.5 by chance, which is where one never judged stays


def test_why_tells_what_it_felt_from_what_it_was_told(felt):
    """It learnt by itself that on is liked; then a person, whose word weighs 40, says otherwise."""
    pads = still(lives(Pads(felt), 40))
    learnt = pads.record()["outputs"]["lamp"]
    why = seen.why(learnt)
    assert why["decided"] == "on" and why["by"] > 0 and why["said"] == 0 and all(part["said"] == 0 for part in why["parts"])
    pads.loop.done("lamp", None)
    said = still(pads.tick(PRESSED, pressed=True)).record()["outputs"]["lamp"]
    why = seen.why(said)
    assert why["decided"] == "off" and why["said"] > 0 > why["by"] - why["said"]     # told, against what it felt
    assert why["said"] == why["said_always"] + sum(part["said"] for part in why["parts"])
    assert said["sums"] == {c: learnt["sums"][c] + said["said"]["sums"][c] for c in ("off", "on")}


def test_what_a_reward_taught_is_told_by_name(felt):
    pads = lives(Pads(felt), 1)
    pads.loop.watch()
    quiet = pads.record()["rewards"]["comfort"]
    assert quiet == {"judged": 0, "ago": 0, "felt": 0, "chosen": None, "worth": [0, 0], "before": None, "after": None}
    for _ in range(12):
        pads.tick(LET_GO)
    chosen = pads.tick(PRESSED).record()["outputs"]["lamp"]["decided"]
    for t in range(6):
        if t > 0:
            pads.loop.done("lamp", None)
        pads.loop.reward(0, -4 if t in (2, 3) else 0)
        pads.tick(LET_GO)
    told = pads.record()["rewards"]["comfort"]
    assert (told["judged"], told["ago"], told["felt"], told["chosen"]) == (1, 6, -8, chosen)
    taught = seen.taught(told)
    assert taught["chosen"] == chosen and taught["felt"] == -8 and taught["by"] == told["worth"][1] - told["worth"][0] < 0
    assert taught["by"] == taught["always"] + sum(part["by"] for part in taught["parts"])
    assert {part["name"] for part in taught["parts"][:2]} == {"pressure", "held"}
    assert pads.last.judged == ("lamp",) and pads.last.rewards["comfort"].judged
    assert seen.taught(pads.tick(LET_GO).record()["rewards"]["comfort"]) is None


def test_what_would_have_come_is_told_by_the_outputs_name(felt):
    pads = lives(Pads(felt), 20, liked="on")
    before = pads.record()["outputs"]["lamp"]["sums"]
    pads.tick(PRESSED)
    pads.loop.done("lamp", None)
    pads.loop.would("lamp", 0, 100)
    pads.tick(PRESSED)
    assert pads.record()["outputs"]["lamp"]["sums"]["off"] > before["off"] + 10 * outcome.ONE
    for wrong in (lambda: pads.loop.done("lamp", 2), lambda: pads.loop.would("lamp", 0, 1024), lambda: pads.loop.would("lamp", 2, 0)):
        with pytest.raises(N3Error, match="ARGUMENT"):
            wrong()
    with pytest.raises(KeyError, match="bulb"):
        pads.loop.done("bulb", 0)


@pytest.mark.parametrize("told", [lambda loop: loop.reward(0, 0.5), lambda loop: loop.would("lamp", 0, 3.5)])
def test_a_fraction_of_a_unit_felt_is_refused_and_not_felt_as_nothing(felt, told):
    """A project that rewards from 0 to 1 would teach nothing, and never know."""
    with pytest.raises(ValueError, match="0.5|3.5"):
        told(Pads(felt).loop)


def test_what_it_learnt_goes_with_its_snapshot(felt):
    pads = lives(Pads(felt), 25)
    pads.loop.done("lamp", None)
    still(pads.tick(PRESSED, pressed=True))         # a moment that still waits is not in a snapshot
    other = Pads(felt)
    other.loop.load(pads.loop.snapshot())
    assert other.loop.snapshot() == pads.loop.snapshot()
    learnt = still(pads).record()["outputs"]["lamp"]
    assert still(other).record()["outputs"]["lamp"] == learnt and learnt["said"]["sums"]["off"] > learnt["said"]["sums"]["on"]


def test_a_lamp_with_no_reward_says_nothing_of_one(tmp_path):
    record = Pads(build("project", tmp_path)).tick(PRESSED).record()
    assert record["rewards"] == {} and "said" not in record["outputs"]["lamp"] and "said" not in seen.why(record["outputs"]["lamp"])


def test_its_window_is_among_its_paces(felt):
    assert {"what": "comfort waits for what follows", "kind": "time", "seconds": pytest.approx(0.6)} in seen.names(felt)["paces"]


# --- as a project states it ------------------------------------------------------------------------------------------------

def test_it_is_built_as_the_project_states_it(felt):
    (reward,) = read_device_bundle(felt.device_bundle()).rewards
    assert (reward.name, reward.output, reward.reads, reward.acts, reward.critic) == ("comfort", 0, (), (), "outcome")
    assert outcome.Settings.read(reward.settings) == outcome.Settings(window=6, word_weights=(40,))
    (reader,) = [read_bundle(p.bundle) for p in read_device_bundle(felt.device_bundle()).parts if p.kind == "reader"]
    assert reader.learning.rebase_shift == 0 and reader.learning.confirm == 0


def test_it_learns_from_what_it_feels_whatever_its_device_keeps(tmp_path):
    """Where a device keeps bytes an output learns from examples: one with a reward does not."""
    kept = build("project", tmp_path, **FELT, **{"kept_bytes = 0": "kept_bytes = 16384", "bytes = 8192": "bytes = 65536"})
    assert lives(Pads(kept), 30).record()["outputs"]["lamp"]["decided"] == "on"


def test_wrong_names_the_best_of_the_others_among_any_number(tmp_path):
    three = FELT | {'classes = ["off", "on"]': 'classes = ["off", "low", "on"]'}
    pads = lives(Pads(build("project", tmp_path, **three)), 40, liked="on")
    assert pads.record()["outputs"]["lamp"]["decided"] == "on"
    sums = pads.record()["outputs"]["lamp"]["sums"]
    best = max(("off", "low"), key=sums.get)
    assert pads.tick(PRESSED, pressed=True).record()["words"]["button"]["named"] == best


@pytest.mark.parametrize("delay_s, ticks", [(0.05, 1), (0.1, 1), (0.3, 3), (6553.6, 65536)])
def test_its_window_covers_the_delay_in_whole_ticks(tmp_path, delay_s, ticks):
    folder = tmp_path / "project"
    device = build("project", tmp_path, **FELT, **{"delay_s = 0.55": f"delay_s = {delay_s}"})
    assert folder.is_dir() and outcome.Settings.read(device.rewards[0].settings).window == ticks


@pytest.mark.parametrize("change, message", [
    ({'weight = 40': ""}, "weight"),                                                 # nobody assumes how much a word weighs
    ({'weight = 40': "weight = 0"}, "weight"),
    ({'weight = 40': "weight = 1024"}, "weight"),
    ({'weight = 40': "weight = 1.5"}, "weight"),
    ({'weight = 40': "weight = true"}, "weight"),
    ({"delay_s = 0.55\n": ""}, "delay_s"),
    ({"delay_s = 0.55": "delay_s = 0"}, "delay_s"),
    ({"delay_s = 0.55": "delay_s = 0.55\nacts = [\"near\"]"}, "acts"),
    ({"delay_s = 0.55": "delay_s = 0.55\nside_step = 2"}, "side_step"),
    ({"delay_s = 0.55": 'delay_s = 0.55\ncritic = "critics/mine"'}, "critic"),
    ({"rebase_s = 0": "rebase_s = 100"}, "rebase_s"),
    ({"rebase_s = 0": "rebase_s = 0\nconfirm_step = 0.1"}, "confirm_step"),
    ({"rebase_s = 0": 'rebase_s = 0\nlearns = "examples"'}, "examples"),
])
def test_what_it_states_wrongly_is_refused(change, message):
    text = stated()
    for old, new in change.items():
        assert old in text
        text = text.replace(old, new)
    with pytest.raises(ValueError, match=message):
        parse(text)


def test_a_words_weight_is_for_an_output_with_a_reward():
    with pytest.raises(ValueError, match="weight"):
        parse(PROJECT.replace('from = "button"', 'from = "button"\nweight = 40'))


def test_a_delay_longer_than_it_waits_is_refused_by_name(tmp_path):
    with pytest.raises(ValueError, match="comfort.*delay_s"):
        build("project", tmp_path, **FELT, **{"delay_s = 0.55": "delay_s = 6553.7"})


def test_a_critic_of_the_projects_own_cannot_take_its_name():
    from n3e.core import Critic
    assert {"reward", "outcome"} <= set(Critic.taken)


def test_a_bundle_that_misuses_it_is_refused(felt):
    from dataclasses import replace
    device = read_device_bundle(felt.device_bundle())
    (reward,) = device.rewards
    for wrong in (replace(reward, critic="reward"), replace(reward, acts=("near",)), replace(reward, reads=(0,)),
                  replace(reward, settings=outcome.Settings(0, (40,)).blob()), replace(reward, settings=outcome.Settings(6, ()).blob()),
                  replace(reward, settings=outcome.Settings(6, (1024,)).blob()), replace(reward, version=2)):
        with pytest.raises((ValueError, N3Error)):
            read_device_bundle(write_device_bundle(replace(device, rewards=(wrong,))))
            DeviceLoop(write_device_bundle(replace(device, rewards=(wrong,))))


def test_derive_and_inspect_say_how_it_learns(tmp_path, capsys):
    device = build("project", tmp_path, **FELT)
    assert main(["derive", str(tmp_path / "project" / "n3.toml")]) == 0
    assert "from what it feels" in capsys.readouterr().out
    bundle = tmp_path / "board.n3b"
    bundle.write_bytes(device.device_bundle())
    assert main(["inspect", str(bundle)]) == 0
    assert "reward comfort says what each class of lamp is worth, within 6 ticks" in capsys.readouterr().out
