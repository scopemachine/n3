"""A project tried on a computer (`n3 try`; spec/deployment.md, "Trials"): its device built, taught by a person who presses
when it is wrong, then asked about what it has not met, again after a restart, and with each sensor stuck.

    try_project   the deployment file and its trial -> a Tried
    Tried         what came of it: `lines()` to read, `record()` for a program
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from n3e import derive
from n3e.deployment import load
from n3e.project import build_project, instance
from n3e.rhythm import FLAG_STUCK, ViewCard
from n3e.runtime import DeviceLoop
from n3e.v1 import Trial

ANY = -1                            # a tick on which any answer will do
SETTLE_S = 5                        # what a device meets of its world before a sensor is held


@dataclass(frozen=True)
class Score:
    """Per class, on how many ticks it was the right answer and on how many of those it was given."""
    asked: tuple
    right: tuple

    @classmethod
    def of(cls, decided, wanted, classes):
        asked = [wanted == k for k in range(classes)]
        return cls(tuple(int(a.sum()) for a in asked), tuple(int((decided[a] == k).sum()) for k, a in enumerate(asked)))

    @property
    def share(self):
        return sum(self.right) / sum(self.asked)

    @property
    def one_answer(self):
        """What the best single answer, given always, would score."""
        return max(self.asked) / sum(self.asked)

    @property
    def by_class(self):
        return tuple(r / a if a else None for r, a in zip(self.right, self.asked))


@dataclass(frozen=True)
class Run:
    """One device, from its first tick to after its restart; per output by its place."""
    presses: tuple
    before: tuple                   # a Score each: untaught,
    after: tuple                    # taught, on what it has not met,
    restarted: tuple                # and the same started again, from its snapshot where the device keeps one
    kept: int                       # the snapshot's bytes


@dataclass(frozen=True)
class Tried:
    project: str
    outputs: tuple                  # (name, classes)
    runs: tuple
    stuck: dict                     # input -> (seconds stated, seconds until it said so or None)
    kept_bytes: int                 # as the project states them

    def record(self):
        def scores(k, when):
            found = [getattr(run, when)[k] for run in self.runs]
            return {"right": [s.share for s in found], "by_class": [dict(zip(self.outputs[k][1], s.by_class)) for s in found]}
        outputs = {name: {"presses": [run.presses[k] for run in self.runs],
                          "one_answer": [run.after[k].one_answer for run in self.runs],
                          **{when: scores(k, when) for when in ("before", "after", "restarted")}}
                   for k, (name, _) in enumerate(self.outputs)}
        return {"project": self.project, "outputs": outputs, "snapshot_bytes": self.runs[0].kept, "kept_bytes": self.kept_bytes,
                "stuck": {name: {"stated_s": stated, "said_after_s": said} for name, (stated, said) in self.stuck.items()}}

    def lines(self):
        yield (f"{self.project}: {len(self.runs)} new device{'s' * (len(self.runs) > 1)}, each taught in one world and asked in "
               "another")
        for k, (name, classes) in enumerate(self.outputs):
            def right(when):
                return "right " + _span([getattr(run, when)[k].share for run in self.runs], _percent)
            constant = _span([run.after[k].one_answer for run in self.runs], _percent)
            yield f"output {name}"
            yield f"  before teaching      {right('before')}"
            yield f"  taught               {_span([run.presses[k] for run in self.runs], str)} presses"
            yield f"  after, elsewhere     {right('after')} of the time; the best single answer, always given, {constant}"
            width = max(len(class_) for class_ in classes)
            for j, class_ in enumerate(classes):
                yield f"    when it is {class_:{width}}  right {_span([run.after[k].by_class[j] for run in self.runs], _percent)}"
            yield f"  after a restart      {right('restarted')}"
        kept = self.runs[0].kept
        yield (f"kept through a restart: {kept} bytes" if self.kept_bytes else
               f"nothing is kept through a restart (kept_bytes = 0): what it learnt is {kept} bytes")
        for name, (stated, said) in self.stuck.items():
            yield (f"input {name}, held at one value: said to be stuck after {said:g} s (stated: {stated:g} s)" if said is not None
                   else f"input {name}, held at one value: NOT said to be stuck in {2 * stated:g} s (stated: {stated:g} s)")


def _percent(share):
    return f"{100 * share:.1f} %"


def _span(values, told):
    """The least and the most, or one where they read the same; a class no world asked for has no share."""
    found = [v for v in values if v is not None]
    if not found:
        return "never asked"
    least, most = told(min(found)), told(max(found))
    return least if least == most else f"{least} to {most}"


class _World:
    """What one call of a trial's `play` gave, checked: what is sensed, and the class wanted per tick."""

    def __init__(self, played, deployment, device):
        try:
            senses, wanted = played
            senses, wanted = dict(senses), dict(wanted)
        except (TypeError, ValueError):
            raise ValueError("the trial's play gives two tables: what each input senses, and the class each output should "
                             "give") from None
        _same_names("senses", senses, device.inputs)
        _same_names("wants", wanted, device.outputs)
        self.senses = {name: _sensed(name, senses[name], deployment.input(name)) for name in device.inputs}
        self.wanted = [_classes(name, wanted[name], deployment.output(name).classes) for name in device.outputs]
        lengths = {len(per_tick) for per_tick in (*self.senses.values(), *self.wanted)}
        if len(lengths) != 1 or lengths == {0}:
            raise ValueError(f"the trial's inputs and outputs are of {sorted(lengths)} ticks; each has as many as the others, "
                             "and at least one")
        self.ticks, = lengths
        never = [name for name, wanted in zip(device.outputs, self.wanted) if np.all(wanted == ANY)]
        if never:
            raise ValueError(f"the trial wants no class of {', '.join(never)} on any tick")


def _same_names(what, given, expected):
    if set(given) != set(expected):
        raise ValueError(f"the trial {what} {sorted(given)}; the device has {sorted(expected)}")


def _sensed(name, values, found):
    values = np.asarray(values)
    if not len(values):
        return values
    low, high = (0, 255) if found.is_frame else found.range
    shape = tuple(found.shape) if found.is_frame else ()
    if values.shape[1:] != shape or not np.array_equal(values, np.rint(values)) or values.min() < low or values.max() > high:
        raise ValueError(f"the trial's {name} gives whole numbers of {low} to {high}"
                         + (f", {shape} of them a tick" if shape else ", one a tick"))
    return values.astype(np.uint8 if found.is_frame else np.int64)


def _classes(name, wanted, classes):
    places = {None: ANY, **{c: k for k, c in enumerate(classes)}}
    unknown = {str(w) for w in wanted if w not in places}
    if unknown:
        raise ValueError(f"the trial wants {sorted(unknown)} of {name}, whose classes are {list(classes)}")
    return np.array([places[w] for w in wanted], int)


class _Player:
    """A device's bundle, run in worlds."""

    def __init__(self, deployment, device, bundle, notice):
        self.deployment, self.device, self.bundle, self.notice = deployment, device, bundle, notice
        self.sources = [self._sources(name) for name in device.outputs]

    def _sources(self, name):
        """What a person presses to say each class of an output, None where nothing says it."""
        heard = [f for f in self.deployment.feedback if f.output == name]
        wrong = next((f.source for f in heard if f.class_ is None), None)
        return [next((f.source for f in heard if f.class_ == c), wrong) for c in self.deployment.output(name).classes]

    def start(self, snapshot=None):
        loop, now = DeviceLoop(self.bundle), {}
        for name in self.device.inputs:
            wire = loop.frame if self.deployment.input(name).is_frame else loop.input
            wire(name, lambda name=name: now[name])
        if snapshot is not None:
            loop.load(snapshot)
        return loop, now

    def live(self, loop, now, world, taught=False):
        """Per output what it decided on each tick, and the presses it took."""
        decided = np.empty((len(world.wanted), world.ticks), int)
        wrong_for, presses = [0] * len(world.wanted), [0] * len(world.wanted)
        for t in range(world.ticks):
            now.update((name, values[t]) for name, values in world.senses.items())
            decided[:, t] = loop.tick().decisions
            for k, wanted in enumerate(world.wanted if taught else ()):
                wrong_for[k] = wrong_for[k] + 1 if wanted[t] not in (ANY, decided[k, t]) else 0
                if wrong_for[k] >= self.notice:
                    loop.press(loop.feedback(self._says(k, wanted[t])))
                    wrong_for[k], presses[k] = 0, presses[k] + 1
        return decided, tuple(presses)

    def _says(self, k, wanted):
        source = self.sources[k][wanted]
        if source is None:
            name = self.device.outputs[k]
            raise ValueError(f"no feedback says {self.deployment.output(name).classes[wanted]!r} of {name}: the trial's person "
                             "has nothing to press")
        return source

    def scores(self, loop, now, world):
        decided, _ = self.live(loop, now, world)
        return tuple(Score.of(d, w, len(self.deployment.output(name).classes))
                     for name, d, w in zip(self.device.outputs, decided, world.wanted))

    def run(self, lesson, question):
        before = self.scores(*self.start(), question)
        loop, now = self.start()
        _, presses = self.live(loop, now, lesson, taught=True)
        snapshot = loop.snapshot("local")
        again = self.start(snapshot if self.device.kept_bytes else None)
        return Run(presses, before, self.scores(loop, now, question), self.scores(*again, question), len(snapshot))

    def stuck_after(self, name, world, tick_s):
        """Seconds until a view of input `name`, held at one value, says so; None when none does in twice the stated time."""
        loop, now = self.start()
        for t in range(min(world.ticks, max(1, round(SETTLE_S / tick_s)))):
            now.update((other, values[t]) for other, values in world.senses.items())
            loop.tick()
        now[name] = self._held(name, world)
        reads = {p.sender_id for p in loop.bundle.parts if p.kind == "view" and loop.bundle.inputs[p.index] == name}
        for ticks in range(1, 2 * derive.stuck_ticks(self.deployment.input(name).stuck_after_s, tick_s) + 1):
            now.update((other, values[ticks % world.ticks]) for other, values in world.senses.items() if other != name)
            views = loop.tick().views
            if any(ViewCard.unpack(views[sender].card).flags & FLAG_STUCK for sender in reads):
                return ticks * tick_s
        return None

    def _held(self, name, world):
        """A value of its world at which a sensor that is well does not rest."""
        values, rest = world.senses[name], self.deployment.input(name).rest
        if rest is None or values.ndim > 1:
            return values[-1]
        awake = values[(values < rest[0]) | (values > rest[1])]
        return awake[-1] if len(awake) else values[-1]


def _the_device(deployment):
    if len(deployment.devices or ()) != 1:
        raise ValueError(f"n3 try plays a project of one device, not {len(deployment.devices or ())}")
    device, = deployment.devices
    acting = [name for name in device.outputs if deployment.output(name).acts]
    if acting:
        raise ValueError(f"n3 try plays outputs that decide; {', '.join(acting)} acts, and what it does changes what it senses "
                         "next, which a trial cannot say beforehand")
    return device


def try_project(path, trial="trial", runs=3, seed=1):
    """`trial`: a type's file from the project's folder, as the project file names its own; `seed`: of the first run."""
    if runs < 1:
        raise ValueError(f"a project is tried at least once, not {runs} times")
    deployment, folder = load(path), Path(path).resolve().parent
    device = _the_device(deployment)
    tick_s = derive.tick_s(device)
    playing = instance(folder, trial, {}, Trial, "the trial")
    (built,) = build_project(path)
    player = _Player(deployment, device, built.device_bundle(), max(1, round(playing.notice_s / tick_s)))
    worlds = [[_World(playing.play(tick_s, np.random.default_rng((seed + run, asked))), deployment, device)
               for asked in (0, 1)] for run in range(runs)]
    stated = {name: deployment.input(name).stuck_after_s for name in device.inputs}
    return Tried(deployment.project, tuple((name, tuple(deployment.output(name).classes)) for name in device.outputs),
                 tuple(player.run(*pair) for pair in worlds),
                 {name: (after_s, player.stuck_after(name, worlds[0][1], tick_s))
                  for name, after_s in stated.items() if after_s is not None}, device.kept_bytes or 0)
