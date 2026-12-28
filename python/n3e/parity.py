"""One life played to a device here, for a page's copy of it to play too (spec/deployment.md, "What a page serves"): n3 build
--web writes it as web/check.json, and web/check.mjs says on which tick, if any, the two were not the same, over all that is
inside (arithmetic.md, 16m) and all that was sent and learnt.

  life(device, names)     a DeviceBuild -> what it met and heard, and a digest of what it did on each tick
"""
import base64
import hashlib
import json
from dataclasses import dataclass

import numpy as np

from n3e import seen
from n3e.critics.outcome import UNITS_MAX
from n3e.runtime import NO_DECISION, DeviceLoop, N3Error

FORMAT, TICKS = 1, 600
OFTEN, SPEAKS = 0.25, 0.05                           # how likely at a tick: what is felt, or a target while taught; a word
STRANGE, RUNS, RUN = 24, 4, 25                       # moments at random; stretches of what its views grew up on, and their ticks
HELD_MOST = 8                                        # ticks of a moment at random
MOST_BYTES = 1 << 20                                 # of each of the two kinds of moment: a camera meets fewer
DIGEST = 16                                          # hexadecimal digits of each
SNAPSHOT_EVERY = 50
RESETS_AT, ACTING_FROM, RESTART_AT, SKIPS_AT, FORGETS_AT = 100, 200, 300, 400, 500


def life(device, names, seed=1):
    rng = np.random.default_rng(seed)
    moments, stretches = _met(device, rng)
    played, ticks, ahead = _Played(device, names), [], []
    for t in range(TICKS):
        ahead = ahead or list(stretches[rng.integers(len(stretches))])
        moment, told = ahead.pop(0), _told(device, rng, t)
        ticks.append({"moment": moment, "told": told, "digest": played.tick(moments[moment], told, t)})
    return {"format": FORMAT, "snapshotEvery": SNAPSHOT_EVERY,
            "moments": [{name: base64.b64encode(read).decode() if isinstance(read, bytes) else read for name, read in m.items()}
                        for m in moments], "ticks": ticks}


# --- what it meets, and what it is told: n3.js's calls, by name ---------------------------------------------------------

def _met(device, rng):
    """(the moments, the stretches of them it may meet, by their places): half the stretches are one moment at random, which is
    far from what it knows, held; half a run of what its views grew up on, in order."""
    size = max(1, sum(int(np.prod(shape)) for kind, shape in zip(device.inputs_kinds, device.inputs_shapes) if kind))
    strange, run = (max(2, min(most, MOST_BYTES // (runs * size))) for most, runs in ((STRANGE, 1), (RUN, RUNS)))
    moments = [_at_random(device, rng) for _ in range(strange)]
    held = [[k] * int(rng.integers(1, HELD_MOST + 1)) for k in range(strange)]
    runs = []
    for _ in range(RUNS):
        known = _known(device, rng, run)
        runs.append(range(len(moments), len(moments) + run))
        moments += [{**_at_random(device, rng), **{name: read[k] for name, read in known.items()}} for k in range(run)]
    return moments, held + runs * (strange // RUNS)


def _known(device, rng, ticks):
    """By input, what a view that reads it was fitted on, from somewhere in it on: frames, or readings it takes for the same."""
    known = {}
    for view in device.views:
        lived, sampler = np.asarray(view.experience), view.parts.sampler
        at = (int(rng.integers(len(lived))) + np.arange(ticks)) % len(lived)
        if sampler is None:
            known[view.input] = [frame.astype(np.uint8).tobytes() for frame in lived[at]]
        else:
            reads = {int(byte): sampler.low + k for k, byte in reversed(list(enumerate(sampler.table)))}
            known[view.input] = [reads[int(byte)] for byte in lived[at].reshape(ticks)]
    return known


def _at_random(device, rng):
    """Every input at random: a frame as bright as it happens to be, a reading anywhere in its range."""
    ranges = {view.input: view.parts.sampler for view in device.views}
    met = {}
    for name, frame, shape in zip(device.inputs, device.inputs_kinds, device.inputs_shapes):
        if frame:
            met[name] = (rng.integers(0, 256, int(np.prod(shape))) * rng.random()).astype(np.uint8).tobytes()
        else:
            sampler = ranges.get(name)
            low, high = (0, 1) if sampler is None else (sampler.low, sampler.low + len(sampler.table) - 1)
            met[name] = int(rng.integers(low, high + 1))
    return met


def _told(device, rng, t):
    told = []
    for source in device.feedback:
        reader = device.readers[source.output].parts
        teaching = source.kind == "target" and t < ACTING_FROM
        if rng.random() < (OFTEN if teaching else SPEAKS):
            told.append({"press": lambda s=source: ["press", s.name],
                         "side": lambda s=source: ["side", s.name, int(rng.choice([-1, 1]))],
                         "target": lambda s=source, r=reader: ["target", s.name, int(rng.integers(r.act.low, r.act.high + 1))],
                         }[source.kind]())
        if source.kind == "press" and t == RESETS_AT:
            told.append(["reset", source.name, 4])
        if source.kind == "press" and t == FORGETS_AT:
            told.append(["forget", source.name])
    for reward in device.rewards:
        told += [["did", act, int(rng.integers(-1, 2))] for act in reward.acts if rng.random() < OFTEN]
        if rng.random() < OFTEN:
            told.append(["reward", reward.name, int(rng.integers(-255, 256))])
        output = device.readers[reward.output]
        if output.parts.act is None and rng.random() < OFTEN:                # of one that decides: busy, or another done instead
            told.append(["done", output.name, None if rng.random() < 0.8 else str(rng.choice(output.columns))])
        if output.parts.act is None and rng.random() < SPEAKS:
            told.append(["would", output.name, str(rng.choice(output.columns)), int(rng.integers(-UNITS_MAX, UNITS_MAX + 1))])
    acting = [reader.name for reader in device.readers if reader.parts.act is not None]
    if t == ACTING_FROM:
        told += [["taught", name] for name in acting]
    if t == RESTART_AT:
        told.append(["restart"])
        told += [["reference", name] for name in acting]
    if t == SKIPS_AT:
        told.append(["missed", max(1, device.day_ticks - TICKS)])
    return told


# --- what it does --------------------------------------------------------------------------------------------------------

@dataclass
class _Played:
    device: object
    names: dict

    def __post_init__(self):
        self.bundle, self.met = self.device.device_bundle(), None
        self.loop = self._opened()

    def _opened(self):
        loop = DeviceLoop(self.bundle)
        for name, frame in zip(self.device.inputs, self.device.inputs_kinds):
            (loop.frame if frame else loop.input)(name, lambda name=name: self.met[name])
        loop.watch()
        return loop

    def tick(self, met, told, t):
        self.met = met
        refused = [k for k, (call, *given) in enumerate(told) if not self._tell(call, *given)]
        tick = self.loop.tick()
        did = {"does": self._does(tick), "sent": [frame.hex() for frame in tick.frames], "refused": refused,
               "seen": seen.record(self.loop, self.names)}
        did["why"] = {name: seen.why(output) for name, output in did["seen"]["outputs"].items()}
        did["taught"] = {name: seen.taught(reward) for name, reward in did["seen"]["rewards"].items()}
        did["changed"] = {name: seen.changed(word) for name, word in did["seen"]["words"].items()}
        if t % SNAPSHOT_EVERY == SNAPSHOT_EVERY - 1:
            did["learnt"] = self.loop.snapshot().hex()
        return hashlib.sha256(canonical(did).encode()).hexdigest()[:DIGEST]

    def _tell(self, call, *given):
        """False when n³ refuses it, as it may a teaching ended with nothing taught."""
        loop = self.loop
        try:
            if call == "restart":
                kept, self.loop = loop.snapshot(), self._opened()
                self.loop.load(kept)
            elif call in ("press", "target", "side", "reset", "forget"):
                getattr(loop, call)(loop.feedback(given[0]), *given[1:])
            elif call == "did":
                loop.did(loop.act_index(given[0]), given[1])
            elif call in ("done", "would"):
                output, named, *amount = given
                columns = next(one["columns"] for one in self.names["outputs"] if one["name"] == output)
                getattr(loop, call)(output, None if named is None else columns.index(named), *amount)
            elif call == "reward":
                loop.reward(loop.reward_index(given[0]), given[1])
            else:
                getattr(loop, call)(*given)
        except N3Error:
            return False
        return True

    def _does(self, tick):
        does = {}
        for output, decided in zip(self.names["outputs"], tick.decisions):
            does[output["name"]] = (tick.acting[output["name"]].value if output["acts"]
                                    else None if decided == NO_DECISION else output["columns"][decided])
        return does


def canonical(value):
    """Its JSON with every object's names in order: check.mjs writes the same text."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
