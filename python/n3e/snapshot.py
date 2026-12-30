"""A snapshot of what a device learnt (arithmetic.md 16i and 16k, decisions 67 and 69), on the host: read, and checked
against the bundle it belongs to by taking it back on a device opened from that bundle in the host library (one
runtime, 49); its readers read and written field by field; and a copy carried into a bundle that adds views (16i,
decision 95)."""
import hashlib
import struct
from dataclasses import dataclass

import numpy as np

from n3e.reader import ACTS, EXAMPLES, STEPS

MAGIC, VERSION = b"n3sn", 2
HEAD, DIGEST = 16, 32
COPY, LOCAL = 0, 1
SCOPES = {COPY: "copy", LOCAL: "local"}
F_MAX = 511 * 256                   # a reference's mean and deviation, and a rebase mean, in 1/256 of a z unit (16l)


@dataclass(frozen=True)
class Snapshot:
    scope: str
    readers: int
    health_views: int
    fingerprint: bytes
    body: bytes         # the readers' readouts and statistics, and for a local snapshot the days after them

    @classmethod
    def parse(cls, data):
        """The snapshot's head and body, once its length, digest, magic, version and scope hold; ValueError naming
        what fails. What the body holds is the bundle's to say: `check` takes it back."""
        data = bytes(data)
        if len(data) < HEAD + DIGEST:
            raise ValueError(f"a snapshot is at least {HEAD + DIGEST} bytes, not {len(data)}")
        if hashlib.sha256(data[:-DIGEST]).digest() != data[-DIGEST:]:
            raise ValueError("its digest does not match: damaged or cut short on the way")
        if data[:4] != MAGIC or data[4] != VERSION or data[5] not in SCOPES:
            raise ValueError("not a snapshot of this version")
        if int.from_bytes(data[12:16], "little") != len(data) - DIGEST:
            raise ValueError("its length does not add up")
        return cls(SCOPES[data[5]], data[6], data[7], data[8:12], data[HEAD:-DIGEST])


def fingerprint(bundle):
    return hashlib.sha256(bytes(bundle)).digest()[:4]


def check(bundle, data):
    """The snapshot, when a device of `bundle` takes it whole (16i, 16k); ValueError naming why not."""
    from n3e.runtime import DeviceLoop, N3Error     # loads the C runtime: only the check needs it
    snapshot = Snapshot.parse(data)
    if snapshot.fingerprint != fingerprint(bundle):
        raise ValueError("it belongs to another bundle")
    try:
        DeviceLoop(bundle).load(data)
    except N3Error as refused:
        raise ValueError(f"a device of this bundle refuses it ({refused})") from None
    return snapshot


# --- the readers, field by field (16i's table) ----------------------------------------------------------------------

@dataclass(frozen=True, eq=False)
class Acting:
    """A reader that acts (16l): its readout, reference and rows. Indices of s, the cross and G count the bias first."""
    phase: int
    reference_set: int
    looking: int
    w: np.ndarray                   # int32 (features,)
    w_refit: np.ndarray             # W°
    b: int
    b_refit: int                    # B°
    mean: np.ndarray                # int32 (features,): the reference's M, in 1/256 of a z unit
    spread: np.ndarray              # S
    rows: int
    sums: np.ndarray                # int64 (d,)
    cross: np.ndarray               # int64 (d,)
    gram: np.ndarray                # int32 (d, d), whole, in the unit `rows` gives: the snapshot keeps its upper triangle


@dataclass(frozen=True, eq=False)
class Deciding:
    """A reader that decides (16e, 16f): its readout and rebasing, the count of a reader of steps, and, of a reader of examples, its
    statistics (None for the others)."""
    w: np.ndarray                   # int32 (features, classes)
    b: np.ndarray                   # int32 (classes,)
    rebase_mean: np.ndarray         # int32 (features,)
    rebase_deviation: np.ndarray
    rebased: int
    lessons: int = None             # a reader of steps: the lessons it holds (16e's n)
    counted: int = None
    classes: int = None
    n: np.ndarray = None            # uint32 (classes,)
    sums: np.ndarray = None         # int64 (classes, d)
    gram: np.ndarray = None         # int64 (classes, d, d), whole


@dataclass(frozen=True)
class _Layout:
    features: int
    classes: int
    kind: int                       # LEARNING's (bundle.md, 15); None: it does not learn

    acts = property(lambda self: self.kind == ACTS)


def _layouts(device):
    """Each reader's shape, in the device's order (16i)."""
    from n3e.bundle import read_bundle
    out = []
    for part in (p for p in device.parts if p.kind == "reader"):
        parts = read_bundle(part.bundle)
        kind = None if parts.learning is None else parts.learning.kind
        out.append(_Layout(*parts.receiver.weights.shape, kind))
    return out


class _Cursor:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, dtype, count=1):
        dtype = np.dtype(dtype)
        if self.at + dtype.itemsize * count > len(self.data):
            raise ValueError("it is shorter than this bundle's readers")
        values = np.frombuffer(self.data, dtype, count, self.at).copy()
        self.at += dtype.itemsize * count
        return values

    def bytes(self, n):
        return self.take("u1", n).tobytes()


def _whole(triangle, d):
    """G from its upper triangle, row by row (16f)."""
    gram, upper = np.zeros((d, d), triangle.dtype), np.triu_indices(d)
    gram[upper] = triangle
    gram.T[upper] = triangle
    return gram


def _triangle(gram, dtype):
    return np.ascontiguousarray(gram[np.triu_indices(len(gram))], dtype).tobytes()


def _read_acting(r, layout):
    f, d = layout.features, layout.features + 1
    phase, reference_set, looking, _ = r.bytes(4)
    w, w_refit = r.take("<i4", f), r.take("<i4", f)
    b, b_refit = (int(v) for v in r.take("<i8", 2))
    mean, spread = r.take("<i4", f), r.take("<i4", f)
    if int(r.take("<u2")[0]) != d or r.bytes(2) != bytes(2):
        raise ValueError("an acting reader's rows are not of its shape")
    rows = int(r.take("<u4")[0])
    sums, cross = r.take("<i8", d), r.take("<i8", d)
    return Acting(phase, reference_set, looking, w, w_refit, b, b_refit, mean, spread, rows, sums, cross,
                  _whole(r.take("<i4", d * (d + 1) // 2), d))


def _read_deciding(r, layout):
    f, c, d = layout.features, layout.classes, layout.features + 1
    w, b = r.take("<i4", f * c).reshape(f, c), r.take("<i4", c)
    mean, deviation = r.take("<i4", f), r.take("<i4", f)
    rebased = r.bytes(4)[0]
    if layout.kind == STEPS:
        return Deciding(w, b, mean, deviation, rebased, lessons=int(r.take("<u4")[0]))
    if layout.kind != EXAMPLES:
        return Deciding(w, b, mean, deviation, rebased)
    counted, classes = r.bytes(2)
    if int(r.take("<u2")[0]) != d or classes != c:
        raise ValueError("the statistics of a reader of examples are not of its shape")
    n, sums, gram = np.zeros(c, np.uint32), np.zeros((c, d), np.int64), np.zeros((c, d, d), np.int64)
    for k in range(c):
        n[k], sums[k] = r.take("<u4")[0], r.take("<i8", d)
        gram[k] = _whole(r.take("<i8", d * (d + 1) // 2), d)
    return Deciding(w, b, mean, deviation, rebased, None, counted, classes, n, sums, gram)


def readers(bundle, data):
    """Each reader's state in a snapshot of a device of `bundle`, in the device's order: Acting or Deciding. ValueError
    when it is not whole or not this bundle's."""
    from n3e.bundle import read_device_bundle
    snapshot = Snapshot.parse(data)
    if snapshot.fingerprint != fingerprint(bundle):
        raise ValueError("it belongs to another bundle")
    layouts = _layouts(read_device_bundle(bundle))
    if snapshot.readers != len(layouts):
        raise ValueError(f"it holds {snapshot.readers} readers, not this bundle's {len(layouts)}")
    r = _Cursor(snapshot.body)
    states = tuple((_read_acting if layout.acts else _read_deciding)(r, layout) for layout in layouts)
    if snapshot.scope == "copy" and r.at != len(snapshot.body):
        raise ValueError("it is longer than this bundle's readers")
    return states


def _acting_bytes(s):
    d = len(s.sums)
    return b"".join([bytes([s.phase, s.reference_set, s.looking, 0]), _i4(s.w), _i4(s.w_refit),
                     struct.pack("<qq", s.b, s.b_refit), _i4(s.mean), _i4(s.spread), struct.pack("<HxxI", d, s.rows),
                     np.asarray(s.sums, "<i8").tobytes(), np.asarray(s.cross, "<i8").tobytes(),
                     _triangle(s.gram, "<i4")])


def _deciding_bytes(s):
    out = [_i4(s.w), _i4(s.b), _i4(s.rebase_mean), _i4(s.rebase_deviation), bytes([s.rebased, 0, 0, 0])]
    if s.lessons is not None:
        out.append(struct.pack("<I", s.lessons))
    if s.n is not None:
        out.append(struct.pack("<BBH", s.counted, s.classes, s.sums.shape[1]))
        out += [struct.pack("<I", int(s.n[k])) + np.asarray(s.sums[k], "<i8").tobytes() + _triangle(s.gram[k], "<i8")
                for k in range(s.classes)]
    return b"".join(out)


def _i4(values):
    return np.ascontiguousarray(values, "<i4").tobytes()


def copy_of(bundle, states):
    """A copy for a device of `bundle` holding the readers' `states` (in the device's order), sealed (16i)."""
    from n3e.bundle import read_device_bundle
    device = read_device_bundle(bundle)
    layouts = _layouts(device)
    if [(layout.acts, layout.features) for layout in layouts] != [
            (isinstance(s, Acting), len(s.mean if isinstance(s, Acting) else s.rebase_mean)) for s in states]:
        raise ValueError("the states are not this bundle's readers")
    body = b"".join(_acting_bytes(s) if isinstance(s, Acting) else _deciding_bytes(s) for s in states)
    health = sum(p.kind == "view" for p in device.parts) if device.commissioning_nights else 0
    head = MAGIC + bytes([VERSION, COPY, len(states), health]) + fingerprint(bundle)
    data = head + struct.pack("<I", HEAD + len(body)) + body
    return data + hashlib.sha256(data).digest()


# --- a copy carried into a bundle that adds views (16i, decision 95) -------------------------------------------------

@dataclass(frozen=True)
class _Group:
    signature: tuple                # per sender, by id: the input of the device it reads (None elsewhere), its table
    units: int
    spread: np.ndarray              # what the reader reads the build's recordings at, per unit; None off the device


@dataclass(frozen=True)
class _Heard:
    """A device's reader for one output: its place among the device's readers and what each of its groups reads."""
    order: int
    parts: object                   # n3e.bundle.Bundle
    groups: tuple                   # _Group, in group order

    @property
    def starts(self):
        return np.cumsum([0] + [g.units for g in self.groups])


def calibration_spread(published_spread, gain):
    """What a reader reads the build's recordings of a unit at, in 1/256 of a z unit: 16 × s × gain, s its published
    spread in code steps and gain the reader's table for it (16i, 7b)."""
    s = 2.0 ** ((np.asarray(published_spread, float) - 128) / 16)
    return np.minimum(np.floor(16 * s * np.asarray(gain, float) + 0.5), F_MAX).astype(np.int64)


def _heard(bundle):
    """Output name -> _Heard, for every reader of the device bundle."""
    from n3e.bundle import read_bundle, read_device_bundle
    device = read_device_bundle(bundle)
    views = {p.sender_id: (device.inputs[p.index], read_bundle(p.bundle).calibration)
             for p in device.parts if p.kind == "view"}
    out = {}
    for order, part in enumerate(p for p in device.parts if p.kind == "reader"):
        parts = read_bundle(part.bundle)
        senders = sorted(parts.receiver.senders, key=lambda s: (s.group, s.sender_id))
        groups = []
        for group in sorted({s.group for s in senders}):
            members = [s for s in senders if s.group == group]
            hosted = [views.get(s.sender_id) for s in members]
            signature = tuple((h and h[0], s.gain.tobytes(), s.offset.tobytes()) for s, h in zip(members, hosted))
            spread = (calibration_spread(hosted[0][1].spread, members[0].gain)
                      if len(members) == 1 and hosted[0] is not None else None)
            groups.append(_Group(signature, len(members[0].gain), spread))
        out[device.outputs[part.index]] = _Heard(order, parts, tuple(groups))
    return out


def _unchanged(output, old, new):
    """ValueError when the reader changed in anything but the views it hears."""
    for what, before, after in (("kind of learning", old.learning and old.learning.kind,
                                 new.learning and new.learning.kind),
                                ("classes", old.receiver.weights.shape[1], new.receiver.weights.shape[1]),
                                ("LEARNING section", old.learning, new.learning), ("ACT section", old.act, new.act)):
        if before != after:
            raise ValueError(f"{output}'s reader changed its {what}: the copy does not carry")


def _inputs(group):
    return {name for name, *_ in group.signature}


def _places(output, old, new):
    """(each old feature's index in the new reader, the new reader's features read from nothing): each old group goes
    to the first new one, not yet taken, that reads the same inputs through the same tables."""
    taken, place = set(), []
    old_starts, new_starts = old.starts, new.starts
    for g, group in enumerate(old.groups):
        match = next((h for h, other in enumerate(new.groups) if h not in taken and other.signature == group.signature),
                     None)
        if match is None:
            named = ", ".join(sorted(str(name) for name in _inputs(group)))
            if any(h not in taken and _inputs(other) & _inputs(group) for h, other in enumerate(new.groups)):
                raise ValueError(f"{output}'s reader heard a view of {named} that the new bundle reads through another "
                                 "table: calibrated anew, it would read the carried weights on another scale")
            raise ValueError(f"{output}'s reader heard a view of {named}, and the new bundle has no view for it")
        taken.add(match)
        place += range(new_starts[match], new_starts[match] + group.units)
    added = [h for h in range(len(new.groups)) if h not in taken]
    for h in added:
        if new.groups[h].spread is None:
            raise ValueError(f"{output}'s reader would hear a new view the device does not host (or a group of several "
                             "senders): its calibration is not in this bundle")
    features = [j for h in added for j in range(new_starts[h], new_starts[h + 1])]
    return np.array(place, int), np.array(features, int)


def _spreads(new, added_features):
    """The new features' calibration spreads, in their order."""
    every = np.concatenate([g.spread if g.spread is not None else np.zeros(g.units, np.int64) for g in new.groups])
    return every[added_features]


def _moved(values, place, size, axis=0):
    out = np.zeros(values.shape[:axis] + (size,) + values.shape[axis + 1:], values.dtype)
    index = [slice(None)] * values.ndim
    index[axis] = place
    out[tuple(index)] = values
    return out


def _carried(state, place, size, spread):
    """`state` with its features moved to `place` among `size`, the others read from nothing (16i)."""
    u, d = np.concatenate(([0], place + 1)), size + 1
    added = np.setdiff1d(np.arange(size), place)
    if isinstance(state, Acting):
        reference = _moved(state.spread, place, size)
        reference[added] = spread
        gram = np.zeros((d, d), np.int64)
        gram[np.ix_(u, u)] = state.gram
        return Acting(state.phase, state.reference_set, state.looking, _moved(state.w, place, size),
                      _moved(state.w_refit, place, size), state.b, state.b_refit, _moved(state.mean, place, size),
                      reference, state.rows, _moved(state.sums, u, d), _moved(state.cross, u, d), gram)
    deviation = _moved(state.rebase_deviation, place, size)
    if state.rebased:
        deviation[added] = spread
    statistics = {}
    if state.n is not None:
        gram = np.zeros((state.classes, d, d), np.int64)
        gram[:, u[:, None], u] = state.gram
        statistics = dict(counted=state.counted, classes=state.classes, n=state.n,
                          sums=_moved(state.sums, u, d, axis=1), gram=gram)
    return Deciding(_moved(state.w, place, size), state.b, _moved(state.rebase_mean, place, size), deviation,
                    state.rebased, state.lessons, **statistics)


def carry(copy, old_bundle, new_bundle):
    """A copy written by a device of `old_bundle`, carried into `new_bundle`: the same outputs and readers, every view
    they heard read through the same table, and perhaps more views (16i, decision 95). Every learnt value moves to its
    feature's place; a new feature starts at nothing, at the spread its calibration reads. Checked by a device of
    `new_bundle` taking it; ValueError naming what does not carry."""
    if Snapshot.parse(copy).scope != "copy":
        raise ValueError("a local snapshot holds the unit's days and health's record of the old views: carry a copy")
    states = readers(old_bundle, copy)
    old, new = _heard(old_bundle), _heard(new_bundle)
    if set(old) != set(new):
        raise ValueError(f"the new bundle's outputs {sorted(new)} are not the old one's {sorted(old)}")
    carried = [None] * len(new)
    for output, reader in new.items():
        before = old[output]
        _unchanged(output, before.parts, reader.parts)
        place, added = _places(output, before, reader)
        size = int(reader.starts[-1])
        carried[reader.order] = _carried(states[before.order], place, size, _spreads(reader, added))
    data = copy_of(new_bundle, carried)
    check(new_bundle, data)
    return data
