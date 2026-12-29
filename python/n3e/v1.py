"""The contract a project's intakes, reader types and critics are written against, version 1 (spec/deployment.md, "Intakes",
"Reader types" and "Critics"; docs/architecture.md, 14). Until v1 is frozen (decision 19), it is the contract as it stands.

    Intake       how a project takes in what a sensor says: what it takes, what it computes of it (n³'s operations, or a
                 core in C), what it grows up on
    Reading      what an intake takes: a kind and a range of readings
    Frame        what an intake takes: a kind and a shape, frames as they are
    IntakeBuild  what an intake may depend on while it is built
    ops          n³'s operations, which an intake composes (n3e.ops)
    Reader       a reader type: the views it hears, how it learns, its readout before any feedback
    Examples     how a reader learns: it keeps what each press on a mistake showed, summed up, and works its readout out again
                 from all of them (decision 36)
    Steps        how a reader learns: each press on a mistake moves the readout it has, by a step that n³ sizes
    ReaderBuild  what a reader type may depend on while it is built
    Critic       how a project judges a reward, in C of its own
    CriticBuild  what a critic may depend on while it is built
    Trial        what a project meets when it is tried on a computer (n3 try)
"""
from dataclasses import dataclass
from math import floor, log2
from pathlib import Path

from n3e import ops


@dataclass(frozen=True)
class Reading:
    kind: str
    range: tuple                    # (low, high), whole numbers, as the deployment file states an input's

    def __post_init__(self):
        object.__setattr__(self, "range", tuple(self.range))


@dataclass(frozen=True)
class Frame:
    kind: str
    shape: tuple                    # (height, width, channels), as the deployment file states an input's

    def __post_init__(self):
        object.__setattr__(self, "shape", tuple(self.shape))


class IntakeBuild:
    """What an intake sees while it is built: the tick's length, its instance's input, and how soon the project must react
    (needs.reaction_s; None when not stated)."""

    def __init__(self, tick_s, input_name, recording, reaction_s=None, folder="."):
        self.tick_s, self.input = tick_s, input_name
        self.reaction_s = reaction_s
        self._recording, self._folder = recording, Path(folder)

    def recording(self):
        """The readings recorded on the instance's input (inputs.recording, or those the build was handed)."""
        if self._recording is None:
            raise ValueError("no recording is at hand: an intake is given one when its project is built")
        return self._recording()

    def shift_for(self, seconds):
        """The `shift` of ops.leaky whose memory, 2^shift ticks, comes nearest to `seconds`; at least 0."""
        return max(0, floor(log2(max(seconds / self.tick_s, 1)) + 0.5))

    def file(self, name):
        """A file the view's intake_args name, from the project's folder."""
        path = self._folder / name
        if not path.is_file():
            raise ValueError(f"{path} is not there")
        return path


class Intake:
    """How a project takes in what a sensor says. A subclass states what it `takes`, with `sample` for a Reading: Reading(kind,
    range), Frame(kind, shape), or either class itself, for any its input gives, which n³ then sets. It computes in one of
    two ways:

      with n³'s operations: a method runs(self, x, build) -> {name: value}, composing n3e.v1.ops on its input
      in C of its own:      core = "<name>.c", the file beside the class (n3_core.h), and by the names in its struct:
                              gives     {name: how many units}; the units of a name share a scale
                              settings  {name: a number or an array}: what it is told once
                              keeps     {name: how many}, from 0, or {name: an array}, from its values: what it keeps from
                                        one tick to the next
                              fades     {name: seconds}, for each thing it keeps: how fast it fades over ticks the device
                                        skips, the time after which about a third of it is left; 0, it is gone after one;
                                        None, it stays, as a count or a mean of what is usual (experimental)

    Each is an attribute, of the class or set by __init__; gives, settings, keeps and fades may be methods of the build."""
    takes = None
    runs = None
    core = None
    gives = settings = keeps = fades = None

    def sample(self, reading):
        """The byte it computes on, 0 to 255, for one reading within its range (a Reading only)."""
        raise NotImplementedError(f"{type(self).__name__} gives no sample of a reading")

    def experience(self, build):
        """The readings, or frames, it is fitted on; by default its input's recording."""
        return build.recording()

    @classmethod
    def has_sample(cls):
        """Whether it gives a sample of its own (a Reading needs one, a Frame takes none)."""
        return cls.sample is not Intake.sample

    def front(self, build):
        """Its computation, _Composed or _InC, which `make` and `made_on` turn into a front."""
        who = type(self).__name__
        if (self.runs is None) == (self.core is None):
            raise ValueError(f"{who} computes with n³'s operations (runs) or in C (core): one of the two, not "
                             f"{'neither' if self.runs is None else 'both'}")
        if self.takes in (Reading, Frame):
            raise ValueError(f"{who} takes any {self.takes.__name__}, and is told which by its input; with none, state it: "
                             f"takes = {'Reading(kind, range)' if self.takes is Reading else 'Frame(kind, shape)'}")
        if not isinstance(self.takes, (Reading, Frame)):
            raise ValueError(f"{who} states what it takes: takes = Reading(kind, range) or Frame(kind, shape)")
        if self.runs is not None:
            stated = [part for part in ("gives", "settings", "keeps", "fades") if getattr(self, part) is not None]
            if stated:
                raise ValueError(f"{who} states {' and '.join(stated)}, which only a core in C reads; what runs returns says the rest")
            return _Composed(self, build)
        return _InC(self, build)

    def try_on(self, inputs, tick_s):
        """{name: (n, units)}: what it gives for readings, or frames, run in order from the start, on a tick of `tick_s`
        seconds. For a project's tests."""
        import numpy as np
        from n3e.front import run_front
        from n3e.quant import whole_numbers
        front = self.front(IntakeBuild(tick_s, None, None))
        made, _ = front.make()
        x = inputs if isinstance(self.takes, Frame) else [[[self.sample(reading)]] for reading in inputs]
        x = whole_numbers(x, np.uint8, 0, 255, f"what {type(self).__name__} is tried on")
        units = np.hstack(run_front(made, x))
        names, counts = zip(*front.told())
        return dict(zip(names, np.split(units, np.cumsum(counts)[:-1], axis=1)))


class _Composed:
    """An intake's `runs`, traced into a graph."""

    def __init__(self, intake, context):
        self._intake, self._context = intake, context
        self.shape = _shape(intake.takes)

    def build(self, x):
        return self._intake.runs(x, self._context)

    def make(self):
        """(the front, its port segments), as n3e.view.build_view takes them."""
        return ops.front(self.build, self.shape)

    def made_on(self, experience):
        """`make`, its scales found on what the view grows up on (the front's input, n x shape); here they are known."""
        return self.make()

    def told(self):
        """[(name, units)], in order."""
        named = []

        def build(x):
            ports = self.build(x)
            named.extend(ports)
            return ports
        return list(zip(named, (sum(s[0] for s in port) for port in ops.trace(build, self.shape).segments)))


class _InC:
    """An intake's core (n3e.core), told what the intake states."""

    def __init__(self, intake, context):
        from n3e.core import Stated
        self.shape, self._path = _shape(intake.takes), _beside(intake)
        self._stated = Stated(type(intake).__name__, self.shape,
                              *(_part(getattr(intake, part), context) for part in ("gives", "keeps", "settings", "fades")),
                              tick_s=context.tick_s)

    def told(self):
        from n3e.core import core_at
        return [(member.name, self._stated.gives[member.name]) for member in core_at(self._path).gives]

    def make(self):
        from n3e.core import opened
        front = opened(self._path, self._stated)
        return front, tuple([(port.units, 1.0, port.largest)] for port in front.declared.ports)

    def made_on(self, experience):
        from n3e.core import fitted
        return fitted(self._path, self._stated, experience)


def _shape(takes):
    return takes.shape if isinstance(takes, Frame) else (1, 1, 1)


def _beside(own):
    """Its C, beside the class that states it."""
    import sys
    who, core = type(own).__name__, own.core
    if not isinstance(core, str):
        raise ValueError(f'{who}: core is the name of the C file beside it, core = "<name>.c", not {core!r}')
    stating = next((c for c in type(own).__mro__ if "core" in vars(c) and c not in (Intake, Critic)), type(own))
    return Path(sys.modules[stating.__module__].__file__).resolve().parent / core


def _part(value, context):
    return (value(context) if callable(value) else value) or {}


class CriticBuild:
    """What a critic sees while it is built: the tick's length and what its reward states."""

    def __init__(self, tick_s, reads, acts, delay_s=None, changes=None):
        self.tick_s, self.delay_s = tick_s, delay_s
        self.reads = dict(reads)                    # {name: (low, high)} of each reading, in the order the C is told them
        self.acts = tuple(acts)                     # names, likewise
        self.changes = changes                      # {act: the readings it changes itself}; None: not stated


class Critic:
    """How a project judges a reward (critics/reward.md, 11): from what was sensed, done and felt, which way the output erred.
    It computes in C of its own, core = "<name>.c", the file beside the class (n3_core.h, N3_CRITIC), and states by the names
    in its struct:

      settings  {name: a number or an array}: what it is told once
      keeps     {name: how many}, from 0, or {name: an array}, from its values: what it keeps from one tick to the next
      fades     {name: seconds}, for each thing it keeps, as an intake's: how fast it fades over ticks the device skips, once
                the tick that tells of them has been judged

    Each is an attribute, of the class or set by __init__, or a method of the build."""
    core = None
    settings = keeps = fades = None

    def judging(self, build):
        """(its C, compiled; its settings as a bundle holds them)."""
        from n3e.core import Stated, judging
        stated = Stated(type(self).__name__, (), {}, *(_part(getattr(self, part), build) for part in ("keeps", "settings", "fades")),
                        tick_s=build.tick_s)
        return judging(_beside(self), stated, len(build.reads), len(build.acts))


@dataclass(frozen=True)
class Examples:
    rebase_s: float = 0             # the time constant of its running statistics; 0: not rebased

    def __post_init__(self):
        if not self.rebase_s >= 0:
            raise ValueError(f"a reader's rebase_s is 0 or more seconds, not {self.rebase_s!r}")


@dataclass(frozen=True)
class Steps:
    rebase_s: float = 0
    confirm_step: float = 0         # the share a press on a right decision removes (decision 64); 0: none

    def __post_init__(self):
        if not 0 <= self.confirm_step <= 1:
            raise ValueError(f"a reader of steps takes a confirm step of 0 to 1, not {self.confirm_step!r}")
        Examples(self.rebase_s)


class ReaderBuild:
    """What a reader type sees while the reader of one output is built; an output that acts has no classes."""

    def __init__(self, tick_s, name, classes, units, standard_learning, other_units=None, features=None):
        self.tick_s, self.name, self.classes = tick_s, name, tuple(classes or ())
        self.views, self.other_views = tuple(units), tuple(other_units or ())  # its device's; the project's others
        self.units = {**units, **(other_units or {})}
        self._standard_learning, self._features = standard_learning, features

    def standard_learning(self):
        """As outputs.learns states; or n³'s choice (decision 36), Examples with kept bytes and Steps without."""
        return self._standard_learning()

    def features(self, view, readings):
        """(n, units): what a reader hears of `view`, by name, over n ticks, given what the view's input reads (or its frame) at each,
        run in order from a fresh state: how far each unit lies from its usual value, in 1/64 of its usual spread, before any
        rebasing (arithmetic.md, 7b). What a born readout is worked out from."""
        return self._features(view, readings)


class Reader:
    """A reader type. Every member is optional: Reader itself is n³'s standard reader."""

    def hears(self, build):
        """The names of the views it reads, each once, at least one: its device's (build.views), and, experimental,
        those of the project's other devices (build.other_views), heard by message (arithmetic.md, 16h)."""
        return build.views

    def learning(self, build):
        """Examples or Steps."""
        return build.standard_learning()

    def readout(self, build):
        """(weights, bias), int8 features x classes and int32 per class; None: empty."""
        return None


class Trial:
    """(@experimental) What `n3 try` plays to a project's device (spec/deployment.md, "Trials"): a world made up or recorded,
    and what a person in it wants."""

    notice_s = 2                    # for how long an answer must be wrong before the person presses

    def play(self, tick_s, rng):
        """({input: a reading or a frame per tick}, {output: per tick the class that is right, None where any will do}). Asked
        once to teach and once to ask what was learnt, with another `rng`, a numpy Generator: what does not depend on it is
        the same in both."""
        raise NotImplementedError
