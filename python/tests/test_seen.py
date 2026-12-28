"""Seen from inside (arithmetic.md, 16m): what a device shows a watcher is the whole of what it did, by name, and watching
changes nothing."""
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from n3e import seen
from n3e.bundle import read_bundle
from n3e.conformance import check_vectors
from n3e.project import build_project
from n3e.reader import CORRECTIONS
from n3e.runtime import NO_DECISION, C, DeviceLoop

HERE = Path(__file__).resolve().parent
VECTORS = HERE.parents[1] / "spec" / "vectors"
PRESSED, LET_GO = np.array([0, 200, 0, 0], np.uint8), np.zeros(4, np.uint8)
MOST = 255                                                  # what holds.c gives a pad's pressure at


def build(name, where, **changed):
    """A project as one outside n³ would be, its file changed by {old: new}."""
    folder = Path(shutil.copytree(HERE / "outside" / name, where / name))
    toml = folder / "n3.toml"
    text = toml.read_text()
    for old, new in changed.items():
        assert old in text
        text = text.replace(old, new)
    toml.write_text(text)
    for module in [m for m in sys.modules if m.split(".")[0] in ("intakes", "critics")]:
        del sys.modules[module]
    (device,) = build_project(toml)
    return device


class Pads:
    """The lamp and its four pads, seen or not."""

    def __init__(self, device):
        self.loop, self.names, self.now = DeviceLoop(device.device_bundle()), seen.names(device), LET_GO
        self.loop.frame("pads", lambda: self.now)
        self.button = self.loop.feedback("button")

    def tick(self, pads, pressed=False):
        self.now = pads
        if pressed:
            self.loop.press(self.button)
        self.last = self.loop.tick()
        return self

    def record(self):
        return seen.record(self.loop, self.names)


@pytest.fixture(scope="module")
def pads(tmp_path_factory):
    return build("project", tmp_path_factory.mktemp("pads"))


def test_a_node_shows_what_it_gave_and_what_it_keeps_by_the_names_its_intake_gives_them(pads):
    watched = Pads(pads)
    for _ in range(3):
        watched.tick(PRESSED)
    node = watched.record()["nodes"]["holds"]
    assert node["gives"] == {"pressure": [0, 200, 0, 0], "held": [0, 3, 0, 0]}
    assert node["keeps"] == {"ticks": [0, 3, 0, 0]}
    assert watched.tick(LET_GO).record()["nodes"]["holds"]["keeps"] == {"ticks": [0, 0, 0, 0]}


def test_what_everything_weighed_is_the_decision(pads):
    """The lamp learns pad 1 from 600 ticks of play; on each, the class with the largest sum is the one it chose, and a
    sum is its parts'."""
    watched, rng, chosen = Pads(pads), np.random.default_rng(3), set()
    for _ in range(60):
        frame = (rng.integers(0, 2, 4) * 200).astype(np.uint8)
        for k in range(10):
            wrong = k == 9 and watched.last.decisions[0] != (frame[1] > 0)
            lamp = watched.tick(frame, pressed=wrong).record()["outputs"]["lamp"]
            total = {name: lamp["always"][name] + sum(row[c] for port in lamp["weighed"]["holds"].values() for row in port)
                     for c, name in enumerate(("off", "on"))}
            assert lamp["sums"] == total
            assert lamp["decided"] == max(total, key=total.get) == ("off", "on")[watched.last.decisions[0]]
            chosen.add(lamp["decided"])
    assert chosen == {"off", "on"}


def test_it_says_which_pad_the_lamp_learnt(pads):
    watched = Pads(pads)
    for pad in [1, 2, 0, 3] * 40:
        frame = np.where(np.arange(4) == pad, 200, 0).astype(np.uint8)
        for _ in range(5):
            watched.tick(frame)
        if watched.last.decisions[0] != (pad == 1):
            watched.tick(frame, pressed=True)
    for _ in range(5):
        watched.tick(PRESSED)
    weighed = watched.record()["outputs"]["lamp"]["weighed"]["holds"]
    towards_on = np.sum([np.diff(np.array(port), axis=1)[:, 0] for port in weighed.values()], axis=0)
    assert watched.last.decisions[0] == 1 and np.argmax(towards_on) == 1


def test_a_word_shows_what_it_was_about(pads):
    watched = Pads(pads)
    quiet = {"took": False, "learnt": False, "ago": 0, "was": None, "named": None}
    assert watched.tick(PRESSED).record()["words"] == {"button": quiet}
    before = watched.record()["outputs"]["lamp"]["decided"]
    other = {"off": "on", "on": "off"}[before]
    watched.tick(PRESSED, pressed=True)
    assert watched.record()["words"]["button"] == {"took": True, "learnt": True, "ago": 0, "was": before, "named": other}
    assert watched.tick(PRESSED).record()["words"]["button"] == quiet


def test_a_late_word_shows_how_long_before_its_moment_was(tmp_path):
    """The one touch in a second of silence is what the word goes to, five ticks after it."""
    late = build("project", tmp_path, **{'from = "button"': 'from = "button"\ndelay_s = 1'})
    watched = Pads(late)
    for _ in range(30):
        watched.tick(LET_GO)
    watched.tick(PRESSED)
    for _ in range(5):
        watched.tick(LET_GO)
    word = watched.tick(LET_GO, pressed=True).record()["words"]["button"]
    assert word["took"] and word["ago"] == 5


def test_an_output_that_acts_shows_what_makes_up_its_value(tmp_path):
    """The wheel acts on its sum in 1/256, within its range and as fast as it may move: taught 200 where the road is clear,
    it holds the sum's value once it has got there."""
    device = build("driver", tmp_path)
    loop, names, clear = DeviceLoop(device.device_bundle()), seen.names(device), [0]
    loop.input("ahead", lambda: clear[0])
    for whisker in ("whisker-left", "whisker-right"):
        loop.input(whisker, lambda: 0)
    hand = loop.feedback("hand")
    for t in range(400):
        clear[0] = t % 256
        loop.target(hand, 200 if clear[0] > 128 else -200)
        loop.tick()
    loop.taught("wheel")
    for clear[0] in [250] * 50 + [100] * 50:
        tick = loop.tick()
        wheel = seen.record(loop, names)["outputs"]["wheel"]
    total = wheel["always"]["value"] + sum(row[0] for row in wheel["weighed"]["road"]["clear"])
    assert wheel["decided"] == "value" and wheel["sums"] == {"value": total}
    assert abs(total / 256 - tick.acting["wheel"].value) <= 1 and -500 < tick.acting["wheel"].value < 0


def test_a_device_that_hears_nothing_weighs_nothing(pads):
    """Before its first tick."""
    lamp = Pads(pads).record()["outputs"]["lamp"]
    assert lamp["decided"] is None and lamp["sums"] == {"off": 0, "on": 0}
    assert not np.any([row for port in lamp["weighed"]["holds"].values() for row in port])


def test_watching_changes_nothing(pads):
    watched, alone, rng = Pads(pads), Pads(pads), np.random.default_rng(5)
    for t in range(500):
        frame = (rng.integers(0, 2, 4) * MOST).astype(np.uint8)
        pressed = rng.random() < 0.1
        assert watched.tick(frame, pressed).last.decisions == alone.tick(frame, pressed).last.decisions
        watched.record()
    assert watched.loop.snapshot() == alone.loop.snapshot()


def lead(sums, column):
    return sums[column] - np.delete(sums, column).max()


class Watched(DeviceLoop):
    """A device looked into on every tick, whose decisions must be what it shows, and its words what they turned."""

    def __init__(self, bundle):
        super().__init__(bundle)
        self.watch()

    def tick(self):
        tick = super().tick()
        for k, source in enumerate(self.bundle.feedback):
            took, _, was, named = self.seen_word(k)
            if took & C.N3_TOOK_PRESS:
                before, after = (weighed.sum(axis=0) + always for weighed, always in self.seen_change(k))
                assert was == NO_DECISION and not before.any() and not after.any() or was == int(np.argmax(before))
                learnt = took & C.N3_TOOK_LEARNT
                assert learnt or np.array_equal(before, after)
                if learnt and any(reward.output == source.output for reward in self.bundle.rewards):
                    assert lead(after, named) > lead(before, named)            # weighed against what it felt, it may still lose (16n)
                else:
                    assert not learnt or self.learns(source) != CORRECTIONS or named == int(np.argmax(after))
        for k, output in enumerate(self.bundle.outputs):
            decided, weighed, always = self.seen_output(output)
            sums = weighed.sum(axis=0) + always
            if output in tick.acting:
                assert decided == (0 if tick.acting[output].usable else NO_DECISION)
                assert decided == NO_DECISION or sums[0] == self.acting_input(output)[0]
            else:
                assert decided == tick.decisions[k]
                assert decided == NO_DECISION and not sums.any() or decided == int(np.argmax(sums))
        for k in range(len(tick.nodes)):
            self.seen_node(k)
        return tick

    def learns(self, source):
        part = next(p for p in self.bundle.parts if p.kind == "reader" and p.index == source.output)
        return read_bundle(part.bundle).learning.kind


@pytest.mark.parametrize("which", sorted(p.name for p in VECTORS.glob("device_*v*")))
def test_the_sums_are_the_decision_on_every_device_of_the_vectors(which):
    """Readers that learn either way, act (16l's y), or read several nodes; and each, watched, still does what the vectors say."""
    assert check_vectors(VECTORS / which, SimpleNamespace(device_loop=Watched)) == []


def test_the_names_cover_all_that_is_inside(pads, tmp_path):
    names = seen.names(pads)
    assert names["nodes"] == [{"name": "holds", "sender": 2, "input": "pads", "gives": [["pressure", 4], ["held", 4]],
                               "keeps": [{"name": "ticks", "at": 0, "count": 4, "type": "u16", "fades_s": 1.0}]}]
    assert names["outputs"] == [{"name": "lamp", "columns": ["off", "on"], "acts": False,
                                 "hears": [{"nodes": ["holds"], "gives": [["pressure", 4], ["held", 4]]}]}]
    assert json.loads(json.dumps(names)) == names
    driver = seen.names(build("driver", tmp_path))
    assert [r["name"] for r in driver["rewards"]] == ["bumper"] and driver["acts"] == ["near"]


def test_its_paces_say_what_a_pause_takes_and_what_it_leaves(tmp_path):
    """Everything in it that lasts a time of its own, shortest first, by the names its project gave."""
    late = seen.names(build("project", tmp_path / "late", **{'from = "button"': 'from = "button"\ndelay_s = 3',
                                                            "rebase_s = 0": "rebase_s = 100"}))
    paces = [(pace["what"], pace["kind"], pace["seconds"]) for pace in late["paces"]]
    assert paces == [("a tick", "time", 0.1), ("holds keeps ticks", "echo", 1.0), ("a heartbeat", "time", 2.0),
                     ("button reaches back", "echo", 3.0), ("what is usual to lamp", "usual", 102.4), ("a day", "time", 86400.0)]
    acts = {pace["what"]: pace for pace in seen.names(build("driver", tmp_path / "acts"))["paces"]}
    assert acts["the trace of wheel"]["kind"] == "echo" and 0.9 < acts["the trace of wheel"]["seconds"] < 1
    assert "what is usual to lamp" not in {pace["what"] for pace in seen.names(build("project", tmp_path / "now"))["paces"]}


def test_what_is_asked_of_a_place_that_is_not_there_is_refused(pads):
    from n3e.runtime import N3Error
    loop = Pads(pads).loop
    for asked in (lambda: loop.seen_node(1), lambda: loop.seen_word(9)):
        with pytest.raises(N3Error) as refused:
            asked()
        assert refused.value.code == C.N3_ERR_ARGUMENT
    with pytest.raises(KeyError):
        loop.seen_output("no such")
