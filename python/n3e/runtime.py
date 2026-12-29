"""The public face of n3's one runtime (the C runtime, reached through n3e._native).

    View, Reader, Device, DeviceLoop, Health, Liveness, Rhythm, Front, Slice
    N3Error          a call the runtime refused; .code is its N3_ERR_*
    ViewReport, ReaderReport, Readout, AlarmState, HealthLine, HealthNight, DeviceTick, Night, LoopTick
    C                the header's N3_* constants as a namespace; each is also a module-level name
    RUNTIME          the runtime as n3e.conformance takes it

A runtime object is opened from bundle bytes alone. Builder parts (n3e.parts) reach it only through a
`from_parts` classmethod, so passing parts where bytes are meant is a TypeError, never a silent dispatch.
"""
import struct
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np

from n3e._native import (C, DEFINES, N3Error, _Bundle, _Messages, _bit_ids, _bytes, _check, _check_refused, _refusal,
                        _span, _words, cores, ffi, layout_expression, layout_probes, layout_value, lib)
from n3e.bundle import read_bundle, read_device_bundle
from n3e.critics import outcome
from n3e.critics.reward import Report as RewardReport
from n3e.quant import UINT32_MAX, whole_number

globals().update(DEFINES)
_VIEW_REPORT, _READER_REPORT = struct.Struct("<BBBxIII16s"), struct.Struct("<BBBB16s")
SENT_NOTHING, SENT_PORTS = 0, N3_KIND_PORTS
NO_DECISION, ROLE_ACTIVE = 255, 1


def _bundle_bytes(bundle, what):
    if not isinstance(bundle, (bytes, bytearray, memoryview)):
        raise TypeError(f"a {what} is opened from bundle bytes, not {type(bundle).__name__}; "
                        f"builder parts go through {what}.from_parts")
    return bytes(bundle)

# --- a view -------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Now:
    """A tick's now (arithmetic.md, 16j): the tick t, its place in the day, whether the night is due before the
    tick's parts and how many ticks were skipped just before it."""
    tick: int
    day: int = 0
    night: int = 0
    skipped: int = 0

    def c(self):
        return ffi.new("n3_now_t *", (self.tick, self.day, self.night, self.skipped))


@dataclass(frozen=True)
class ViewReport:
    sent: int
    valid: int
    fired: int
    novelty: int
    peer_deviation: int
    cross_distance: int
    card: bytes
    out: bytes

    def pack(self):
        return _VIEW_REPORT.pack(self.sent, self.valid, self.fired, self.novelty,
                                 self.peer_deviation, self.cross_distance, self.card)


@dataclass(frozen=True)
class AlarmState:
    """An alarm as the reference's n3e.alarm.Alarm reads (arithmetic.md, 11): its running level against its levels."""
    calibrated: bool
    armed: bool
    run: int
    usual: int
    threshold: int

    @property
    def active(self):
        return self.calibrated and not self.armed


class View:
    def __init__(self, bundle):
        self._bundle = _Bundle(_bundle_bytes(bundle, "View"))
        self._view = ffi.new("n3_view_t *")
        _check(lib.n3_view_open(self._view, self._bundle.data, self._bundle.length, cores()), "n3_view_open")
        self._state = ffi.new("n3_view_state_t *")
        self._memory = _words(lib.n3_view_state_bytes(self._view))
        _check(lib.n3_view_start(self._view, self._state, *_span(self._memory)), "n3_view_start")
        self._scratch = ffi.new("uint8_t[]", max(1, self._view.scratch_bytes))
        self._out = ffi.new("uint8_t[]", C.N3_RADIO_FRAME_BYTES)
        declared = self._view.front.declared
        self.frame_bytes = declared.in_h * declared.in_w * declared.in_c
        peers = self._view.peers
        self.listening = []
        if self._view.has_peers:
            sender = ffi.new("n3_sender_t *")
            for k in range(peers.n_senders):
                _check(lib.n3_receiver_sender(ffi.addressof(self._view, "peers"), k, sender), "n3_receiver_sender")
                self.listening.append(sender.id)
        self._tick = None                                   # this tick's report and message, from sense to finish

    @classmethod
    def from_parts(cls, parts):
        from n3e.parts import view_to_bundle
        return cls(view_to_bundle(parts))

    sender_id = property(lambda self: self._view.sender_id)
    sender_type = property(lambda self: self._view.sender_type)
    heartbeat_ticks = property(lambda self: self._view.heartbeat_ticks)
    period_tenths = property(lambda self: self._view.period_tenths)
    units = property(lambda self: self._view.units)
    muted = property(lambda self: _bit_ids(_bytes(self._state.muted, (len(self.listening) + 7) // 8),
                                         self.listening))

    @property
    def code(self):
        return np.frombuffer(ffi.buffer(self._state.z, 2 * self.units), np.int16).copy()

    @property
    def alarms(self):
        """Novelty, peer deviation and cross-modal distance, in the order of N3_ALARM_*."""
        return tuple(AlarmState(bool(a.calibrated), bool(a.armed), a.run, a.usual, a.threshold)
                     for a in (self._state.alarms[k] for k in range(3)))

    def frame(self, x):
        """The sensor frame as the tick takes it, refused before anything changes when its size is not the front's."""
        if not isinstance(x, np.ndarray) or x.dtype != np.uint8 or x.size != self.frame_bytes:
            raise ValueError(f"view {self.sender_id} reads frames of {self.frame_bytes} uint8 bytes, not {x!r:.40}")
        return np.ascontiguousarray(x).tobytes()

    def step(self, x, heard=(), now=None):
        """One tick at `now`, a Now (the tick after its last when None)."""
        frame, messages = self.frame(x), _Messages(heard)
        written, report = ffi.new("size_t *"), ffi.new("n3_report_t *")
        _check(lib.n3_view_step(self._view, self._state, self._now(now), frame, messages.pointers, messages.lengths, messages.count,
                                self._scratch, len(self._scratch), self._out, len(self._out), written, report),
               "n3_view_step")
        return self._report(report, _bytes(self._out, written[0]))

    def sense(self, x, now=None):
        """Steps 1 to 3: the ports message the view sends this tick (b"" if none)."""
        frame, written, report = self.frame(x), ffi.new("size_t *"), ffi.new("n3_report_t *")
        _check(lib.n3_view_sense(self._view, self._state, self._now(now), frame, self._scratch, len(self._scratch), self._out,
                                 len(self._out), written, report), "n3_view_sense")
        self._tick = (report, _bytes(self._out, written[0]))
        return self._tick[1]

    fits_frame = property(lambda self: bool(self._view.fits_frame), doc="A radio frame carries its message (11).")

    def codes(self):
        """Experimental (16h): the view's codes as its last good tick left them, for the readers of its own device: the
        runtime's n3_view_codes_t, read in place while the view lives."""
        codes = ffi.new("n3_view_codes_t *")
        _check(lib.n3_view_codes(self._view, self._state, codes), "n3_view_codes")
        return codes[0]

    def listen(self, heard=()):
        messages, report = _Messages(heard), self._tick[0] if self._tick else ffi.new("n3_report_t *")
        _check(lib.n3_view_listen(self._view, self._state, messages.pointers, messages.lengths, messages.count,
                                  report), "n3_view_listen")

    def finish(self):
        report, out = self._tick if self._tick else (ffi.new("n3_report_t *"), b"")
        _check(lib.n3_view_finish(self._view, self._state, report), "n3_view_finish")
        self._tick = None
        return self._report(report, out)

    @staticmethod
    def _report(report, out):
        return ViewReport(report.sent, report.valid, report.fired, report.novelty,
                          report.peer_deviation, report.cross_distance, _bytes(report.card, C.N3_CARD_BYTES), out)

    def card(self):
        card = ffi.new("uint8_t[]", C.N3_CARD_BYTES)
        lib.n3_view_card(self._view, self._state, card)
        return _bytes(card, len(card))

    def mute(self, sender_id):
        _check(lib.n3_view_mute(self._view, self._state, sender_id), "n3_view_mute")

    def unmute(self, sender_id):
        _check(lib.n3_view_unmute(self._view, self._state, sender_id), "n3_view_unmute")

    def recalibrate(self):
        lib.n3_view_recalibrate(self._view, self._state)

    def publish_calibration(self):
        """The calibration update (protocol.md, section 6): its fragments, one transmission each."""
        written, parts = ffi.new("size_t *"), []
        for k in range(lib.n3_calibration_fragments(ffi.addressof(self._view, "calibration"))):
            _check(lib.n3_view_publish(self._view, self._state, k, self._out, len(self._out), written),
                   "n3_view_publish")
            parts.append(_bytes(self._out, written[0]))
        return parts

    ticks = property(lambda self: self._state.counters.ticks)

    def _now(self, now):
        return (now or Now(self.ticks)).c()

    @property
    def front_state(self):
        """The front's own state (front.md, 6)."""
        return _bytes(self._state.front_state, self._view.front.declared.state_bytes)


# --- a reader ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class ReaderReport:
    decision: int
    role: int
    used: int
    sent: int
    card: bytes
    out: bytes
    acting: "ActingReport" = None   # a reader that acts: its tick's value (arithmetic.md, 16l)

    def pack(self):
        return _READER_REPORT.pack(self.decision, self.role, self.used, self.sent, self.card)


@dataclass(frozen=True)
class ActingReport:
    value: int
    phase: int                      # 0 teaching, 1 acting
    gate_open: bool
    usable: bool


@dataclass(frozen=True)
class Readout:
    weights: np.ndarray             # features x classes
    bias: np.ndarray


class Reader:
    def __init__(self, bundle):
        self._bundle = _Bundle(_bundle_bytes(bundle, "Reader"))
        self._reader = ffi.new("n3_reader_t *")
        _check(lib.n3_reader_open(self._reader, self._bundle.data, self._bundle.length), "n3_reader_open")
        self._state = ffi.new("n3_reader_state_t *")
        self._memory = _words(lib.n3_reader_state_bytes(self._reader))
        _check(lib.n3_reader_start(self._reader, self._state, *_span(self._memory)), "n3_reader_start")
        receiver = self._reader.receiver
        self.senders = []
        sender = ffi.new("n3_sender_t *")
        for k in range(receiver.n_senders):
            _check(lib.n3_receiver_sender(ffi.addressof(self._reader, "receiver"), k, sender), "n3_receiver_sender")
            self.senders.append(sender.id)
        self.keeps_examples = bool(self._reader.learns) and self._reader.kind == C.N3_LEARN_EXAMPLES
        self.acts = bool(self._reader.learns) and self._reader.kind == C.N3_LEARN_ACTS
        self._examples = self._work = self._acting = self._rows = None
        d = self._reader.receiver.n_features + 1             # the rows are [X_BIAS, input]
        if self.keeps_examples:
            self._examples, self._work = ffi.new("n3_examples_t *"), ffi.new("n3_refit_work_t *")
            self._memory = [self._memory, _words(lib.n3_examples_bytes(self._reader)),
                            _words(lib.n3_refit_work_bytes(d, receiver.n_classes))]
            _check(lib.n3_examples_start(self._reader, self._examples, *_span(self._memory[1])), "n3_examples_start")
            _check(lib.n3_refit_work_start(self._work, d, receiver.n_classes, *_span(self._memory[2])),
                   "n3_refit_work_start")
        if self.acts:
            self._acting, self._rows = ffi.new("n3_acting_t *"), ffi.new("n3_rows_t *")
            self._work = ffi.new("n3_refit_work_t *")
            self._memory = [self._memory, _words(lib.n3_rows_bytes(self._reader)),
                            _words(lib.n3_refit_work_bytes(d, receiver.n_classes)),
                            _words(lib.n3_acting_bytes(self._reader))]
            _check(lib.n3_acting_start(self._reader, self._acting, *_span(self._memory[3]), ffi.NULL),
                   "n3_acting_start")
            _check(lib.n3_rows_start(self._reader, self._rows, *_span(self._memory[1])), "n3_rows_start")
            _check(lib.n3_refit_work_start(self._work, d, receiver.n_classes, *_span(self._memory[2])),
                   "n3_refit_work_start")
        self._out = ffi.new("uint8_t[]", C.N3_DECISION_BYTES)

    @classmethod
    def from_parts(cls, parts):
        from n3e.parts import reader_to_bundle
        return cls(reader_to_bundle(parts))

    sender_id = property(lambda self: self._reader.sender_id)
    sender_type = property(lambda self: C.N3_SENDER_READER)
    heartbeat_ticks = property(lambda self: self._reader.heartbeat_ticks)
    period_tenths = property(lambda self: self._reader.period_tenths)
    muted = property(lambda self: _bit_ids(_bytes(self._state.muted, (len(self.senders) + 7) // 8), self.senders))
    decision = property(lambda self: self._state.decision)
    lessons = property(lambda self: self._state.lessons)

    def hears(self, sender_id):
        return sender_id in self.senders

    @property
    def readout(self):
        receiver = self._reader.receiver
        n = receiver.n_features * receiver.n_classes
        weights = np.frombuffer(ffi.buffer(self._state.weights, 4 * n), np.int32).reshape(receiver.n_features, -1)
        if self.acts:
            return Readout(weights.copy(), np.array([self._acting.bias], np.int64))
        bias = np.frombuffer(ffi.buffer(self._state.bias, 4 * receiver.n_classes), np.int32)
        return Readout(weights.copy(), bias.copy())

    def step(self, heard=(), now=None, own=()):
        """One tick at `now`, a Now (the tick after its last when None); `own`: the views of its own device, whose codes
        it reads from their memory (16h, experimental)."""
        messages, own = _Messages(heard), ffi.new("n3_view_codes_t[]", [view.codes() for view in own])
        written, report = ffi.new("size_t *"), ffi.new("n3_reader_report_t *")
        now = (now or Now(self._state.counters.ticks)).c()
        _check(lib.n3_reader_step_own(self._reader, self._state, now, own, len(own), messages.pointers, messages.lengths,
                                      messages.count, self._out, len(self._out), written, report), "n3_reader_step_own")
        acting = None
        if self.acts:
            tick = ffi.new("n3_acting_report_t *")
            _check(lib.n3_acting_tick(self._reader, self._state, self._acting, now, tick), "n3_acting_tick")
            acting = ActingReport(tick.value, tick.phase, bool(tick.gate_open), bool(tick.usable))
        return ReaderReport(report.decision, report.role, report.used, report.sent,
                              _bytes(report.card, C.N3_CARD_BYTES), _bytes(self._out, written[0]), acting)

    def mute(self, sender_id):
        _check(lib.n3_reader_mute(self._reader, self._state, sender_id), "n3_reader_mute")
        self._take_up()

    def unmute(self, sender_id):
        _check(lib.n3_reader_unmute(self._reader, self._state, sender_id), "n3_reader_unmute")
        self._take_up()

    def _take_up(self):
        """A reader that acts takes a change of what it hears up at once (arithmetic.md, 16l)."""
        if self.acts:
            _check(lib.n3_acting_refit(self._reader, self._state, self._acting, self._rows, self._work),
                   "n3_acting_refit")

    # --- a reader that acts (arithmetic.md, 16l) ---

    def target(self, value):
        """A target for the last tick's input, a row while teaching and a step while acting: 1 when taken, 0 when not."""
        return _check(lib.n3_acting_target(self._reader, self._state, self._acting or ffi.NULL,
                                           self._rows or ffi.NULL, whole_number(value, "a target")), "n3_acting_target")

    def gains(self, values):
        """(@experimental) The gain of each feature, 0 to 256, in the step a target takes (arithmetic.md, 16l, "The step's gains"): 256
        each from the start, and the firmware's alone."""
        gains = _gains(values)
        _check(lib.n3_acting_gains(self._reader, self._acting or ffi.NULL, ffi.from_buffer("uint16_t[]", gains),
                                   len(gains)), "n3_acting_gains")

    def last_input(self):
        """(@experimental) (readout, deviation) of the last tick, what its target will be measured against: the readout in 1/256 of the
        output's unit before the range and the slew, the deviation per feature (int16); None when it was not usable."""
        n = self._reader.receiver.n_features
        readout, deviation = ffi.new("int64_t *"), np.zeros(n, np.int16)
        used = _check(lib.n3_acting_input(self._reader, self._state, self._acting or ffi.NULL, readout,
                                          ffi.from_buffer("int16_t[]", deviation), n), "n3_acting_input")
        return (int(readout[0]), deviation) if used else None

    def side(self, side):
        """+1: the output erred high; -1: low."""
        return _check(lib.n3_acting_side(self._reader, self._state, self._acting or ffi.NULL, whole_number(side, "a side")),
                      "n3_acting_side")

    def taught(self):
        return _check(lib.n3_acting_taught(self._reader, self._state, self._acting or ffi.NULL,
                                           self._rows or ffi.NULL, self._work or ffi.NULL), "n3_acting_taught")

    def reference(self, group=None):
        """The unit's own reference, for a copy on another unit: a look, then the teaching's scale (16l). With `group`, a
        sensor replaced: the look at the input that group hears alone, every other feature read as before."""
        if group is None:
            return _check(lib.n3_acting_reference(self._reader, self._acting or ffi.NULL), "n3_acting_reference")
        return _check(lib.n3_acting_reference_input(self._reader, self._acting or ffi.NULL, group),
                      "n3_acting_reference_input")

    @property
    def acting(self):
        """What 16l keeps beside the readout: the phase, the gate, the references, the trace, the rows' count."""
        if not self.acts:
            return None
        a, n = self._acting, self._reader.receiver.n_features

        def ints(field, size):
            return np.frombuffer(ffi.buffer(field, size * n), {2: np.int16, 4: np.int32, 8: np.int64}[size]).copy()
        return SimpleNamespace(phase=a.phase, value=a.value, gate_open=bool(a.gate_open),
                               reference_set=bool(a.reference_set), looking=bool(a.looking), own_set=bool(a.own_set),
                               reference_mean=ints(a.reference_mean, 4), reference_deviation=ints(a.reference_deviation, 4),
                               own_mean=ints(a.own_mean, 4), own_deviation=ints(a.own_deviation, 4),
                               mean=ints(a.mean, 4), square=ints(a.square, 8), trace=ints(a.trace, 4),
                               deviation=ints(a.deviation, 2),
                               weights_fit=ints(a.weights_fit, 4), bias_fit=a.bias_fit, rows=self._rows.count)

    def correct(self, right, late=0):
        """The class the last decision should have been; with `late`, the one at the moment that stood out most among that
        many of the last ticks (arithmetic.md, 16e)."""
        if self.keeps_examples:
            return _check(lib.n3_examples_correct(self._reader, self._state, self._examples, self._work, right, late),
                          "n3_examples_correct")
        return _check(lib.n3_reader_correct(self._reader, self._state, right, late), "n3_reader_correct")

    def wrong(self, late=0):
        if self.keeps_examples:
            return _check(lib.n3_examples_wrong(self._reader, self._state, self._examples, self._work, late),
                          "n3_examples_wrong")
        return _check(lib.n3_reader_wrong(self._reader, self._state, late), "n3_reader_wrong")

    def reset(self, day):
        """A reset (arithmetic.md, 16e; decisions 45 and 52): the past weighs one day of `day` presses."""
        if self.keeps_examples:
            return _check(lib.n3_examples_reset(self._reader, self._state, self._examples, self._work,
                                                   whole_number(day, "a day of presses", 0, UINT32_MAX)),
                          "n3_examples_reset")
        return _check(lib.n3_reader_reset(self._reader, self._state, whole_number(day, "a day of presses", 0, UINT32_MAX)), "n3_reader_reset")

    def night(self):
        return _check(lib.n3_examples_night(self._reader, self._state, self._examples or ffi.NULL,
                                          self._work or ffi.NULL), "n3_examples_night")

    @property
    def input(self):
        """The input of its last decision, as a reader learns from it (arithmetic.md, 16e)."""
        n = self._reader.receiver.n_features
        return np.frombuffer(ffi.buffer(self._state.input, 2 * n), np.int16).copy()

    @property
    def statistics(self):
        """The kept statistics of a reader of examples (16f): per class its count, and the sum of its rows [X_BIAS, input]."""
        if not self.keeps_examples:
            return None
        k, d = self._examples.n_classes, self._examples.d
        return SimpleNamespace(count=np.array([self._examples.count[c] for c in range(k)], np.int64),
                               sum=np.array([[self._examples.sum[c * d + j] for j in range(d)] for c in range(k)], np.int64))


# --- a device -----------------------------------------------------------------------------------------------------

class Rhythm:
    """A device's pacemaker and time (n3_rhythm_*, arithmetic.md, 16c and 16j): its tick and day, a silent count per
    hosted sender, and one heartbeat for all of them. hosted: sender id -> sender type; day_ticks 0 for no day."""

    def __init__(self, device_id, heartbeat_ticks, period_tenths, hosted, day_ticks=0):
        if not 1 <= len(hosted) <= C.N3_MAX_HOSTED or not 1 <= heartbeat_ticks <= 255:
            raise ValueError(f"a device hosts 1 to {C.N3_MAX_HOSTED} senders and beats every 1 to 255 ticks")
        self.hosted = sorted(hosted)
        self._rhythm = ffi.new("n3_rhythm_t *")
        self._memory = ffi.new("uint8_t[]", 4 * len(self.hosted))   # N3_RHYTHM_BYTES: the rhythm's while it lives
        _check(lib.n3_rhythm_start(self._rhythm, device_id, heartbeat_ticks, period_tenths,
                                   ffi.new("uint8_t[]", self.hosted), ffi.new("uint8_t[]", [hosted[s] for s in self.hosted]),
                                   len(self.hosted), day_ticks, self._memory, len(self._memory)), "n3_rhythm_start")
        self._out = ffi.new("uint8_t[]", C.N3_RADIO_FRAME_BYTES)

    device_id = property(lambda self: self._rhythm.device_id)
    ticks = property(lambda self: self._rhythm.ticks)
    missed_ticks = property(lambda self: self._rhythm.missed)
    nights = property(lambda self: self._rhythm.nights)
    trace = property(lambda self: self._rhythm.trace)

    def tick(self):
        """Starts a device tick: its Now."""
        now = ffi.new("n3_now_t *")
        _check(lib.n3_rhythm_tick(self._rhythm, now), "n3_rhythm_tick")
        return Now(now.tick, now.day, now.night, now.skipped)

    def transmitted(self, sender_id):
        _check(lib.n3_rhythm_transmitted(self._rhythm, sender_id), f"n3_rhythm_transmitted ({sender_id})")

    def end_tick(self):
        return lib.n3_rhythm_end_tick(self._rhythm) == 1

    def missed(self, n):
        return _check(lib.n3_rhythm_missed(self._rhythm, n), "n3_rhythm_missed") == 1

    def heartbeat(self, cards):
        """The heartbeat's frames, of N3_HEARTBEAT_ENTRIES senders each, from cards: sender id -> its card
        (N3_CARD_BYTES), one for every hosted sender."""
        if set(cards) != set(self.hosted) or any(len(cards[s]) != C.N3_CARD_BYTES for s in self.hosted):
            raise ValueError(f"a heartbeat takes a card of {C.N3_CARD_BYTES} bytes for each of {self.hosted}")
        packed, written, frames = b"".join(cards[s] for s in self.hosted), ffi.new("size_t *"), []
        for frame in range(lib.n3_rhythm_frames(self._rhythm)):
            _check(lib.n3_rhythm_heartbeat(self._rhythm, packed, frame, self._out, len(self._out), written),
                   "n3_rhythm_heartbeat")
            frames.append(_bytes(self._out, written[0]))
        return tuple(frames)


@dataclass(frozen=True)
class DeviceTick:
    """What one tick of a device did."""
    frames: tuple           # the transmissions, in order: views' messages, decisions, the heartbeat
    views: dict             # sender id -> the view's report
    readers: dict           # sender id -> the reader's report
    heartbeats: tuple       # the heartbeat's frames; () when none was due
    night: object = None    # a Night when one ran before the tick's parts


@dataclass(frozen=True)
class Night:
    health: object          # health's report, or None on a device without health


@dataclass(frozen=True)
class LoopTick:
    """What one tick of the device loop did."""
    presses: tuple          # the feedback sources taken before it
    learnt: tuple           # the ones whose press changed the readout (a mistake)
    resets: tuple           # the ones whose reset was taken before it
    forgets: tuple          # the ones whose forget was taken before it
    night: Night            # None when no night ran before it
    decisions: tuple        # per output, its reader's decision this tick
    frames: tuple
    views: dict
    readers: dict
    heartbeats: tuple
    window: object = None   # @experimental: the window that closed on this tick's observe, or None (arithmetic.md, 16g)
    targets: tuple = ()     # the target sources whose target was taken (arithmetic.md, 16l)
    sides: tuple = ()       # the side sources whose side moved the readout
    taught: tuple = ()      # the outputs whose teaching ended before the tick
    referenced: tuple = ()  # the outputs whose reference began
    acting: dict = None     # per output that acts, by name: its tick (ActingReport)
    judged: tuple = ()      # the outputs a reward moved: a verdict, or a moment judged (16n)
    rewards: dict = None    # per reward, by name: what its critic said (RewardReport)


class Device:
    """A device's tick as the application runs it (n3.h, the Rhythm Machine), with the reference's interface
    (spec/arithmetic.md, section 16c): sense, its views in ascending sender id; finish, their listening, then its readers on
    the views' codes in memory and what they heard, then the heartbeat when one is due. A reader reads its device's views
    the same tick, and hears everything else the next. `health`, an n3e.health.HealthSettings, or None for none; the day is its
    day_ticks, or `day_ticks` without health (none when 0). The night runs when the device's time says (16j)."""
    def __init__(self, device_id, views=(), readers=(), health=None, day_ticks=0):
        self.views = {n.sender_id: n for n in sorted(views, key=lambda n: n.sender_id)}
        self.readers = {r.sender_id: r for r in sorted(readers, key=lambda r: r.sender_id)}
        hosted = sorted({**self.views, **self.readers}.items())
        if len(hosted) != len(views) + len(readers):
            raise ValueError("every sender on a device has its own sender id")
        if not hosted:
            raise ValueError("a device hosts at least one view or reader")
        heartbeat_ticks, _, period = min((c.heartbeat_ticks, s, c.period_tenths) for s, c in hosted)
        self.device_id = device_id
        self.rhythm = Rhythm(device_id, heartbeat_ticks, period, {s: c.sender_type for s, c in hosted},
                             health.day_ticks if health is not None else day_ticks)
        self._local, self._ports, self._night = [], None, None  # sent the tick before; this tick's ports and night
        self.health = None if health is None else self._health(health)

    def _health(self, settings):
        if set(settings.inputs) != set(self.views):
            raise ValueError(f"health names an input for each view: {sorted(self.views)}")
        return Health([(s, settings.inputs[s], n.units) for s, n in self.views.items()], settings.day_ticks,
                      settings.commissioning_nights, settings.mute)

    def sense(self, inputs):
        """inputs: view sender id -> its sensor frame. Starts the tick; returns the views' ports messages."""
        if set(inputs) != set(self.views):
            raise ValueError(f"one input per view: {sorted(self.views)}")
        frames = {s: view.frame(inputs[s]) for s, view in self.views.items()}     # refused before anything changes
        now = self._now = self.rhythm.tick()
        self._night = Night(self._run_night()) if now.night else None
        self._ports = {s: view.sense(np.frombuffer(frames[s], np.uint8), now) for s, view in self.views.items()}
        if self.health is not None:
            self.health.observe({s: view.code for s, view in self.views.items()}, now)
        return [p for p in self._ports.values() if p]

    def finish(self, heard=()):
        """The rest of the tick, on the radio messages (bytes) that arrived: listening, the readers, the heartbeat."""
        if self._ports is None:
            raise RuntimeError("no tick in progress: call sense first")
        heard, before = list(heard), self._local
        views = {}
        for s, view in self.views.items():
            view.listen(heard + [d for sender, d in before if sender != s])
            views[s] = view.finish()
        sent_now = [(s, r.out) for s, r in views.items() if r.out]
        readers = {}
        for s, reader in self.readers.items():
            local = [d for sender, d in before if sender in (*self.readers, self.device_id) and sender != s]
            readers[s] = reader.step(heard + local, self._now, self.views.values())
        sent_now += [(s, r.out) for s, r in readers.items() if r.out]
        for s, _ in sent_now:
            self.rhythm.transmitted(s)
        heartbeats = ()
        if self.rhythm.end_tick():
            heartbeats = self.rhythm.heartbeat({**{s: r.card for s, r in views.items()},
                                                **{s: r.card for s, r in readers.items()}})
        self._local, self._ports = sent_now + [(self.device_id, frame) for frame in heartbeats], None
        return DeviceTick(tuple(d for _, d in sent_now) + heartbeats, views, readers, heartbeats, self._night)

    def step(self, inputs, heard=()):
        self.sense(inputs)
        return self.finish(heard)

    ticks = property(lambda self: self.rhythm.ticks)

    def missed(self, n):
        """n ticks were skipped (16d): True when a heartbeat is due at the next tick."""
        return self.rhythm.missed(n)

    def publish_calibration(self, view_id):
        """A view's calibration update (protocol.md, section 7): its fragments, which count as the view speaking."""
        if view_id not in self.views:
            raise ValueError(f"view {view_id} is not on device {self.device_id}")
        fragments = self.views[view_id].publish_calibration()
        self.rhythm.transmitted(view_id)
        return fragments

    def _run_night(self):
        """Health's night, its mutes and unmutes in every reader that hears those senders, then the refit of each reader
        of examples (arithmetic.md, 16g). Returns health's report, or None without health."""
        report = None if self.health is None else self.health.night()
        for reader in self.readers.values():
            if report is not None:
                for s in (s for s in report.muted if reader.hears(s)):
                    reader.mute(s)
                for s in (s for s in report.unmuted if reader.hears(s)):
                    reader.unmute(s)
            if reader.keeps_examples:
                reader.night()
        return report


# --- health -------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class HealthLine:
    sender: int
    input: object
    worth: int                      # None where the runtime says N3_HEALTH_NONE
    inward: int
    between: int
    flagged: bool
    damaged: bool
    muted: bool
    baseline: int
    severity: int


@dataclass(frozen=True)
class HealthNight:
    views: tuple
    named: list
    muted: list
    unmuted: list

    def view(self, sender):
        return next(n for n in self.views if n.sender == sender)


@dataclass(frozen=True)
class HealthWindowLine:
    input: object
    named: bool
    muted: bool


@dataclass(frozen=True)
class HealthWindow:
    inputs: tuple

    def named_inputs(self):
        return [line.input for line in self.inputs if line.named]

    def muted_inputs(self):
        return [line.input for line in self.inputs if line.muted]


def _known(value):
    return None if value == C.N3_HEALTH_NONE else value


def _health_night(report, inputs):
    """A night's n3_health_report_t, as the reference reports it; `inputs` names the runtime's input numbers."""
    lines = [report.views[k] for k in range(report.n_views)]
    views = tuple(HealthLine(n.sender, inputs[n.input], _known(n.worth), _known(n.inward), _known(n.between),
                             bool(n.flags & C.N3_HEALTH_FLAGGED), bool(n.flags & C.N3_HEALTH_DAMAGED),
                             bool(n.flags & C.N3_HEALTH_MUTED), _known(n.baseline), _known(n.severity))
                  for n in lines)
    named = list(dict.fromkeys(inputs[n.input] for n in lines if n.flags & C.N3_HEALTH_NAMED))
    return HealthNight(views, named, [n.sender for n in lines if n.flags & C.N3_HEALTH_MUTED_TONIGHT],
                       [n.sender for n in lines if n.flags & C.N3_HEALTH_UNMUTED_TONIGHT])


def _health_window(report, inputs):
    lines = tuple(HealthWindowLine(inputs[report.inputs[k].input], bool(report.inputs[k].flags & C.N3_HEALTH_WINDOW_NAMED),
                                   bool(report.inputs[k].flags & C.N3_HEALTH_WINDOW_MUTED))
                  for k in range(report.n_inputs))
    return HealthWindow(lines)


class Health:
    def __init__(self, views, day_ticks, commissioning_nights, mute=0):
        """views: (sender id, input, units) each, in ascending sender id; an input is any value, the runtime numbers
        them in their order. `mute` is 0 none, 1 at night, 2 within the day too (bundle.md, 17)."""
        views = [tuple(n) for n in views]
        self._inputs = list(dict.fromkeys(i for _, i, _ in views))
        self._senders = [s for s, _, _ in views]
        self.mute = mute
        self._health, self._work = ffi.new("n3_health_t *"), ffi.new("n3_health_work_t *")
        input_ids = ffi.new("uint8_t[]", [self._inputs.index(i) for _, i, _ in views])
        view_units = ffi.new("uint8_t[]", [u for _, _, u in views])
        self._memory = _words(lib.n3_health_bytes(len(views), input_ids, view_units, commissioning_nights, mute))
        self._observed, self._day = 0, 0                 # the caller's time when it gives none (16j)
        _check(lib.n3_health_start(self._health, *_span(self._memory), len(views), ffi.new("uint8_t[]", self._senders),
                                   input_ids, view_units, day_ticks, commissioning_nights,
                                   mute),
               "n3_health_start")
        self._work_memory = _words(lib.n3_health_work_bytes(self._health))
        _check(lib.n3_health_work_start(self._work, self._health, *_span(self._work_memory)),
               "n3_health_work_start")

    def observe(self, z, now=None):
        """z: sender id -> the view's codes this tick, at `now` (a Now; when None, the tick after the last observed,
        its place in the day counted from the last night); refused with nothing changed unless one row of its units for
        every view, each within the clamp of z."""
        views = self._health.views
        if set(z) != set(self._senders) or any(len(z[s]) != views[k].units for k, s in enumerate(self._senders)):
            raise ValueError(f"health observes the codes of {self._senders}, each of its units")
        rows = [ffi.from_buffer("int16_t[]", np.ascontiguousarray(z[s], np.int16)) for s in self._senders]
        now = now or Now(self._observed, self._day)
        at = now.c()
        _check(lib.n3_health_observe(self._health, ffi.new("const int16_t *[]", rows),
                                     ffi.new("const n3_now_t *[]", [at] * len(rows))), "n3_health_observe")
        self._observed, self._day = now.tick + 1, now.day + 1

    def night(self):
        report = ffi.new("n3_health_report_t *")
        _check(lib.n3_health_night(self._health, self._work, report), "n3_health_night")
        self._day = 0
        return _health_night(report, self._inputs)

    def window(self):
        """The window after the last observe (arithmetic.md, 16g): None when no window closed, else its report."""
        report = ffi.new("n3_health_window_t *")
        closed = _check(lib.n3_health_window(self._health, self._work, report), "n3_health_window")
        if closed == 0:
            return None
        return _health_window(report, self._inputs)

    def _view(self, sender):
        return self._health.views[self._senders.index(sender)]

    def others(self, sender):
        """Its mates and relations (16g), by sender id."""
        views, me = self._health.views, self._senders.index(sender)
        relations = [views[me].relations[k] for k in range(views[me].n_relations)]
        return [s for k, s in enumerate(self._senders)
                if k != me and (views[k].input == views[me].input or k in relations)]

    @property
    def muted(self):
        return {s for k, s in enumerate(self._senders) if self._health.views[k].muted}

    @property
    def baseline(self):
        return {s: self._health.views[k].baseline for k, s in enumerate(self._senders)
                if self._health.views[k].has_baseline}


# --- liveness -----------------------------------------------------------------------------------------------------

class Liveness:
    """The listening side of the Rhythm Machine (arithmetic.md, 15). links: each sender's link id, by sender index;
    expected_period_ms: the period assumed for a sender until its first card (0 = none)."""

    def __init__(self, links, expected_period_ms=0):
        self._count = len(links)
        self._senders = ffi.new("n3_liveness_t[]", max(1, self._count))
        lib.n3_liveness_init(self._senders, self._count, ffi.new("uint8_t[]", list(links) or [0]))
        if expected_period_ms:
            lib.n3_liveness_expect(self._senders, self._count, expected_period_ms)

    @property
    def senders(self):
        """Each sender's learnt rhythm: its mean gap (in 1/16 ms) and the gaps counted."""
        return [SimpleNamespace(mean=self._senders[k].mean, gaps=self._senders[k].gaps) for k in range(self._count)]

    def heard(self, index, now, period_tenths=None):
        lib.n3_liveness_heard(self._senders + index, now & 0xFFFFFFFF, period_tenths or 0)     # time wraps (15)

    def suspected(self, index, now):
        return bool(lib.n3_liveness_suspected(self._senders + index, now & 0xFFFFFFFF))

    def link_alarm(self, index, now):
        return bool(lib.n3_liveness_link_alarm(self._senders, self._count, index, now & 0xFFFFFFFF))


# --- the device loop --------------------------------------------------------------------------------------------------

class DeviceLoop:
    """n3_device_* (section 16h): readings and actions as Python callables."""

    def __init__(self, bundle):
        bundle = _bundle_bytes(bundle, "DeviceLoop")
        self.bundle = read_device_bundle(bundle)
        self._bundle = _Bundle(bundle)
        needs, refusal = ffi.new("size_t *"), _refusal()
        _check_refused(lib.n3_device_needs(self._bundle.data, self._bundle.length, cores(), needs, refusal),
                       "n3_device_needs", refusal)
        self.needs = needs[0]
        self._block, self._device = _words(self.needs), ffi.new("n3_device_t **")
        _check_refused(lib.n3_device_open(self._block, ffi.sizeof(self._block), self._bundle.data, self._bundle.length,
                                          cores(), self._device, refusal), "n3_device_open", refusal)
        self._device = self._device[0]
        self._report, self._callbacks, self._inputs, self._readings = ffi.new("n3_device_report_t *"), [], set(), {}
        self._frames, self._frame_data, self._watched, self._watched_rewards = {}, {}, {}, {}

    @property
    def inputs_kinds(self):
        """Per input in the bundle's order: 0 a reading, 1 a frame (bundle.md, 17)."""
        return self.bundle.inputs_kinds

    @property
    def inputs_shapes(self):
        """Per input in the bundle's order: its height, width and channels (1, 1, 1 for a reading)."""
        return self.bundle.inputs_shapes

    def input_shape(self, index):
        """An input's kind and shape by its index: (0, (1, 1, 1)) for a reading, (1, shape) for a frame."""
        return self.bundle.inputs_kinds[index], self.bundle.inputs_shapes[index]

    def _features(self, output):
        """The features of the reader of `output`."""
        for part in self.bundle.parts:
            if part.kind == "reader" and self.bundle.outputs[part.index] == output:
                return read_bundle(part.bundle).receiver.weights.shape[0]
        raise N3Error(C.N3_ERR_MISSING, f"output {output!r}")

    def _wired(self, status, what, name):
        if status == C.N3_ERR_MISSING:
            raise KeyError(f"the device has no {what} {name!r}")
        return _check(status, f"n3_device_{what}")

    def input(self, name, read):
        """Wires an input to `read()`: the whole number its sensor gives, asked before each tick that looks at it. One that is no
        whole number, or an error of read()'s own, stops the tick before the device lives it."""
        taken = [None]
        callback = ffi.callback("int32_t(void *)", lambda context: taken[0])
        self._callbacks.append(callback)
        self._wired(lib.n3_device_input(self._device, name.encode(), callback, ffi.NULL), "input", name)
        self._readings[name] = read, taken
        self._inputs.add(name)

    def frame(self, name, fill):
        """Wires a frame input (@experimental) to `fill()`: the frame of each tick that reads it, as bytes or a uint8 array of
        the input's shape."""
        if name not in self.bundle.inputs:
            raise KeyError(f"the device has no frame {name!r}")
        cache = [None]
        self._frame_data[name] = cache

        def fill_it(context, frame, n):
            ffi.memmove(frame, cache[0], n)

        callback = ffi.callback("void(void *, uint8_t *, size_t)", fill_it)
        self._callbacks.append(callback)
        self._wired(lib.n3_device_frame(self._device, name.encode(), callback, ffi.NULL), "frame", name)
        self._frames[name] = fill
        self._inputs.add(name)

    def will_read(self, name):
        """(@experimental) Whether the next tick reads this input, or its sensor has nothing new by then (arithmetic.md, 16j)."""
        if name not in self.bundle.inputs:
            raise KeyError(f"the device has no input {name!r}")
        return _check(lib.n3_device_will_read(self._device, self.bundle.inputs.index(name)), "n3_device_will_read") == 1

    def output(self, name, act):
        callback = ffi.callback("void(void *, int32_t)", lambda context, value: act(value))
        self._callbacks.append(callback)
        self._wired(lib.n3_device_output(self._device, name.encode(), callback, ffi.NULL), "output", name)

    def feedback(self, name):
        return self._wired(lib.n3_device_feedback(self._device, name.encode()), "feedback source", name)

    def hear(self, message):
        """A radio message another device of the project sent (arithmetic.md, 16h, experimental): the parts that hear
        its sender hear it at the next tick. False when nobody here hears it."""
        data = bytes(message)
        status = lib.n3_device_hear(self._device, data, len(data))
        if status == C.N3_ERR_IGNORED:
            return False
        _check(status, "n3_device_hear")
        return True

    def press(self, feedback):
        """A press of a source (arithmetic.md, 16h): it names its class, or says "wrong", at the next tick."""
        _check(lib.n3_device_press(self._device, feedback), "n3_device_press")

    def reset(self, feedback, day):
        """A reset (arithmetic.md, 16h): its reader forgets to one `day` of presses at the next tick."""
        _check(lib.n3_device_reset(self._device, feedback, whole_number(day, "a day of presses", 0, UINT32_MAX)), "n3_device_reset")

    def forget(self, feedback):
        """A forget (arithmetic.md, 16h): its reader goes back to its bundle's readout at the next tick."""
        _check(lib.n3_device_forget(self._device, feedback), "n3_device_forget")

    def target(self, feedback, value):
        """A target source's target (@experimental; arithmetic.md, 16h and 16l): "the value should be this now", at the next tick."""
        _check(lib.n3_device_target(self._device, feedback, whole_number(value, "a target")), "n3_device_target")

    def gains(self, output, values):
        """(@experimental) An acting output's gains, 0 to 256 a feature, in the step its targets take (16l, "The step's gains"): at once,
        and the firmware's alone (no snapshot keeps them)."""
        gains = _gains(values)
        _check(lib.n3_device_gains(self._device, output.encode(), ffi.from_buffer("uint16_t[]", gains), len(gains)),
               "n3_device_gains")

    def acting_input(self, output):
        """(@experimental) (readout, deviation) of an acting output's last tick (see Reader.last_input), by its features; None when the
        tick was not usable. The deviation is as long as the reader's features, which the call needs to be given."""
        n = self._features(output)
        readout, deviation = ffi.new("int64_t *"), np.zeros(n, np.int16)
        used = _check(lib.n3_device_acting_input(self._device, output.encode(), readout,
                                                 ffi.from_buffer("int16_t[]", deviation), n), "n3_device_acting_input")
        return (int(readout[0]), deviation) if used else None

    def side(self, feedback, side):
        """A side source's side (@experimental): +1 its output erred high, -1 low, at the next tick."""
        _check(lib.n3_device_side(self._device, feedback, whole_number(side, "a side")), "n3_device_side")

    def act_index(self, name):
        """An act's handle for `did` (@experimental; critics/reward.md, 2)."""
        return self._wired(lib.n3_device_act_index(self._device, name.encode()), "act_index", name)

    def reward_index(self, name):
        """A reward's handle for `reward` (@experimental)."""
        return self._wired(lib.n3_device_reward_index(self._device, name.encode()), "reward_index", name)

    def did(self, act, toward=0):
        """The device did the act once (@experimental), its object where a higher value of the output would have done more of it
        (+1), a lower one (-1), or not known (0): every call before a tick counts."""
        _check(lib.n3_device_did(self._device, act, whole_number(toward, "where an act went")), "n3_device_did")

    def reward(self, reward, felt):
        """The device felt something good (above 0) or bad (below 0), -255 to 255 (@experimental): what comes before a tick
        adds up."""
        _check(lib.n3_device_reward(self._device, reward, whole_number(felt, "what was felt")), "n3_device_reward")

    def done(self, output, done=None):
        """What became of the last decision of an output that has a reward and decides (@experimental; arithmetic.md, 16n): the class
        that was done in its place, or None for nothing, as it was busy with what it chose before. The last before a tick counts."""
        _check(lib.n3_device_done(self._device, self._output_index(output), NO_DECISION if done is None
                                    else whole_number(done, "the class that was done")), "n3_device_done")

    def would(self, output, instead, amount):
        """What another class would have brought in all, -1023 to 1023, where it last chose something it carried out (@experimental;
        16n): taught nothing once that choice's window ended. The last before a tick counts."""
        _check(lib.n3_device_would(self._device, self._output_index(output), whole_number(instead, "another class"),
                                     whole_number(amount, "what another class would have brought")), "n3_device_would")

    def _output_index(self, name):
        return self._wired(lib.n3_device_output_index(self._device, name.encode()), "output", name)

    def _decides_by_outcome(self, output):
        return any(reward.critic == outcome.NAME and reward.output == output for reward in self.bundle.rewards)

    def _rewards(self):
        """What the critic of each reward said of the last tick, by its name."""
        said = ffi.new("n3_device_rewards_t *")
        _check(lib.n3_device_rewards(self._device, said), "n3_device_rewards")
        reports = (said.rewards[k] for k in range(said.n_rewards))
        return {reward.name: RewardReport(r.side, r.judged, r.lessons, r.verdict, r.surprise, r.value)
                for reward, r in zip(self.bundle.rewards, reports)}

    def taught(self, output):
        """Ends an acting output's teaching at the next tick (@experimental, 16l)."""
        self._wired(lib.n3_device_taught(self._device, output.encode()), "taught", output)

    def reference(self, output, input=None):
        """The unit's own reference for an acting output, from the next tick: it was given a copy (@experimental, 16i,
        16l). With `input`, the sensor of that input was replaced: the look at it alone, every other input read as before
        (16l, "A reference for one input")."""
        if input is None:
            self._wired(lib.n3_device_reference(self._device, output.encode()), "reference", output)
            return
        status = lib.n3_device_reference_input(self._device, output.encode(), input.encode())
        if status == C.N3_ERR_MISSING:
            raise KeyError(f"the device has no output {output!r}, or its reader hears no input {input!r}")
        _check(status, "n3_device_reference_input")

    _SCOPES = {"local": C.N3_SNAPSHOT_LOCAL, "copy": C.N3_SNAPSHOT_COPY}

    def snapshot(self, scope="local"):
        """What the device learnt, as a snapshot (arithmetic.md, 16i, decisions 67 and 69): "local", for the firmware to
        keep across restarts (the readers' readouts and statistics, the days and health's record), or "copy", the
        readers' alone, for another unit of its bundle."""
        if scope not in self._SCOPES:
            raise ValueError(f"a snapshot's scope is 'local' or 'copy', not {scope!r}")
        written = ffi.new("size_t *")
        _check(lib.n3_device_snapshot(self._device, self._SCOPES[scope], ffi.NULL, 0, written), "n3_device_snapshot")
        out = ffi.new("uint8_t[]", written[0])
        _check(lib.n3_device_snapshot(self._device, self._SCOPES[scope], out, written[0], written), "n3_device_snapshot")
        return _bytes(out, written[0])

    def load(self, snapshot):
        """Takes a snapshot of either scope back whole, or refuses it and changes nothing (16i, 16k). On another unit,
        follow it with a reference for each output that acts."""
        refusal = _refusal()
        _check_refused(lib.n3_device_load(self._device, snapshot, len(snapshot), refusal), "n3_device_load", refusal)

    def missed(self, n):
        _check(lib.n3_device_missed(self._device, n), "n3_device_missed")

    def seen_view(self, view):
        """(@experimental) What a view gave at the last tick, by its place in ascending sender id: (its units, int32; the bytes
        its front keeps; whether its input was looked at) (arithmetic.md, 16m; by name: n3e.seen)."""
        seen = ffi.new("n3_seen_view_t *")
        _check(lib.n3_device_seen_view(self._device, view, seen), "n3_device_seen_view")
        return np.array(ffi.unpack(seen.units, seen.n_units), np.int32), _bytes(seen.keeps, seen.keeps_bytes), seen.looked == 1

    def seen_output(self, output):
        """(@experimental) What an output's last decision was made of (16m): (the class, 0 for an output that acts, NO_DECISION
        for none; what each feature weighed, int64 features x columns; what always weighs, a value a column)."""
        if output not in self.bundle.outputs:
            raise KeyError(f"the device has no output {output!r}")
        place, seen = self.bundle.outputs.index(output), ffi.new("n3_seen_output_t *")
        weighed = np.zeros(self._weighings(place, seen), np.int64)
        _check(lib.n3_device_seen_output(self._device, place, seen, ffi.from_buffer("int64_t[]", weighed), weighed.size),
               "n3_device_seen_output")
        return seen.decided, weighed[:-1], weighed[-1]

    def seen_output_said(self, output):
        """(@experimental) The part of that which people said (16n), as seen_output's last two; None for an output that has no reward
        or acts."""
        place = self._output_index(output)
        if not self._decides_by_outcome(place):
            return None
        weighed = np.zeros(self._weighings(place, ffi.new("n3_seen_output_t *")), np.int64)
        _check(lib.n3_device_seen_output_said(self._device, place, ffi.from_buffer("int64_t[]", weighed), weighed.size),
               "n3_device_seen_output_said")
        return weighed[:-1], weighed[-1]

    def seen_reward(self, reward):
        """(@experimental) What the reward of an output that decides taught at the last tick (16n), of the last moment judged: (how
        many were; ticks before the last; what was felt; its class, NO_DECISION for none; what that was worth there before, and
        after, 65,536 a unit of reward)."""
        seen = ffi.new("n3_seen_reward_t *")
        _check(lib.n3_device_seen_reward(self._device, reward, seen), "n3_device_seen_reward")
        return seen.judged, seen.ago, seen.felt, seen.chosen, seen.before, seen.after

    def _weighings(self, output, seen):
        """The shape of what an output's moment weighs: a row a feature and one for what always weighs, a value a column."""
        _check(lib.n3_device_seen_output(self._device, output, seen, ffi.NULL, 0), "n3_device_seen_output")
        return seen.n_features + 1, seen.n_columns

    def seen_word(self, feedback):
        """(@experimental) What a press taken at the last tick was about (16m): (N3_TOOK_*; how many ticks before the reader's
        last tick; the class decided there; the class it named), NO_DECISION for a class there is none of."""
        seen = ffi.new("n3_seen_word_t *")
        _check(lib.n3_device_seen_word(self._device, feedback, seen), "n3_device_seen_word")
        return seen.took, seen.ago, seen.was, seen.named

    def watch(self, *feedback):
        """(@experimental) Keeps what each press of these sources changes, from the next one on (16m); of every source of presses
        when none is named, and what each reward of an output that decides teaches."""
        if not feedback:
            self._watch_rewards()
        for source in feedback or [k for k, f in enumerate(self.bundle.feedback) if f.kind == "press"]:
            room = np.zeros((2, *self._weighings(self.bundle.feedback[source].output, ffi.new("n3_seen_output_t *"))), np.int64)
            _check(lib.n3_device_watch_word(self._device, source, ffi.from_buffer("int64_t[]", room), room.size),
                   "n3_device_watch_word")
            self._watched[source] = room                               # the device writes here for as long as the loop lives

    def _watch_rewards(self):
        for k, reward in enumerate(self.bundle.rewards):
            if self._decides_by_outcome(reward.output):
                room = np.zeros((2, *self._weighings(reward.output, ffi.new("n3_seen_output_t *"))), np.int64)
                _check(lib.n3_device_watch_reward(self._device, k, ffi.from_buffer("int64_t[]", room), room.size), "n3_device_watch_reward")
                self._watched_rewards[k] = room

    def seen_change(self, feedback):
        """(@experimental) What the moment of a source's last press weighed before it and after (16m), each as (a row a feature,
        what always weighs); None for a source that is not watched."""
        return _before_and_after(self._watched.get(feedback))

    def seen_taught(self, reward):
        """(@experimental) The same of the last moment a reward judged, of an output that decides (16n)."""
        return _before_and_after(self._watched_rewards.get(reward))

    def tick(self):
        for name, (read, taken) in self._readings.items():
            if self.will_read(name):
                taken[0] = whole_number(read(), f"what {name} read")
        for name, fill in self._frames.items():
            if not self.will_read(name):
                continue
            shape = self.bundle.inputs_shapes[self.bundle.inputs.index(name)]
            size = shape[0] * shape[1] * shape[2]
            value = fill()
            if isinstance(value, np.ndarray):
                if value.dtype != np.uint8 or value.size != size:
                    raise ValueError(f"{name} gives frames of {size} uint8 bytes (shape {shape}), not {value.shape} {value.dtype}")
                data = value.tobytes()
            elif isinstance(value, (bytes, bytearray, memoryview)):
                data = bytes(value)
                if len(data) != size:
                    raise ValueError(f"{name} gives frames of {size} bytes (shape {shape}), not {len(data)} bytes")
            else:
                raise ValueError(f"{name} gives frames as bytes or a uint8 array of shape {shape}, not {value!r:.40}")
            self._frame_data[name][0] = data
        status, r = lib.n3_device_tick(self._device, self._report, ffi.sizeof("n3_device_report_t")), self._report
        if status == C.N3_ERR_STATE:
            unwired = [n for n in self.bundle.inputs if n not in self._inputs]
            raise RuntimeError(f"no input or frame wired for {', '.join(unwired)}")
        _check(status, "n3_device_tick")

        def sent(slot):
            return _bytes(r.sent[slot], r.sent_len[slot]) if r.sent_len[slot] else b""

        views = {r.view_sender[k]: ViewReport(n.sent, n.valid, n.fired, n.novelty,
                                                  n.peer_deviation, n.cross_distance, _bytes(n.card, C.N3_CARD_BYTES),
                                                  sent(k))
                 for k, n in ((k, r.views[k]) for k in range(r.n_views))}
        readers = {r.reader_sender[k]: ReaderReport(n.decision, n.role, n.used, n.sent,
                                                          _bytes(n.card, C.N3_CARD_BYTES), sent(r.n_views + k))
                   for k, n in ((k, r.readers[k]) for k in range(r.n_readers))}
        health, win, acting_c = ffi.new("n3_health_report_t *"), ffi.new("n3_health_window_t *"), ffi.new("n3_device_acting_report_t *")
        _check(lib.n3_device_health(self._device, health), "n3_device_health")
        window_closed = lib.n3_device_window(self._device, win)
        _check(window_closed, "n3_device_window")
        _check(lib.n3_device_acting(self._device, acting_c), "n3_device_acting")
        night = None
        if r.night:
            night = Night(_health_night(health, self.bundle.inputs) if self.bundle.commissioning_nights else None)
        window = _health_window(win, self.bundle.inputs) if window_closed == 1 else None
        feedback, outputs = [name for name, *_ in self.bundle.feedback], self.bundle.outputs
        acts = {o for p in self.bundle.parts if p.kind == "reader" and read_bundle(p.bundle).act is not None
                for o in (self.bundle.outputs[p.index],)}
        acting = {name: ActingReport(acting_c.acting[k].value, acting_c.acting[k].phase, bool(acting_c.acting[k].gate_open),
                                     bool(acting_c.acting[k].usable))
                  for k, name in enumerate(outputs) if name in acts}
        def marked(names, taken, bit):
            return tuple(name for k, name in enumerate(names) if taken[k] & bit)

        frames = tuple(_bytes(r.frames[k], r.frame_len[k]) for k in range(r.n_frames))
        return LoopTick(presses=marked(feedback, r.feedback, C.N3_TOOK_PRESS),
                        learnt=marked(feedback, r.feedback, C.N3_TOOK_LEARNT),
                        resets=marked(feedback, r.feedback, C.N3_TOOK_RESET),
                        forgets=marked(feedback, r.feedback, C.N3_TOOK_FORGET),
                        night=night, decisions=tuple(r.decisions[k] for k in range(len(outputs))),
                        frames=frames, views=views, readers=readers, heartbeats=frames[len(frames) - r.n_beats:],
                        window=window,
                        targets=marked(feedback, acting_c.feedback, C.N3_TOOK_TARGET),
                        sides=marked(feedback, acting_c.feedback, C.N3_TOOK_SIDE),
                        taught=marked(outputs, acting_c.outputs, C.N3_OUTPUT_TAUGHT),
                        referenced=marked(outputs, acting_c.outputs, C.N3_OUTPUT_REFERENCED),
                        acting=acting, judged=marked(outputs, acting_c.outputs, C.N3_OUTPUT_JUDGED), rewards=self._rewards())


def _before_and_after(room):
    return None if room is None else tuple((weighed[:-1].copy(), weighed[-1].copy()) for weighed in room)


def _gains(values):
    """A row of gains as the C calls take it: whole numbers, 0 to 256 a feature (the runtime refuses above 256)."""
    gains = np.asarray(values)
    if gains.ndim != 1 or (gains.size and (gains.min() < 0 or gains.max() > 0xFFFF)):
        raise ValueError(f"gains are a row of whole numbers from 0 to 256, not {gains!r:.60}")
    return np.ascontiguousarray(gains, np.uint16)


# --- a front, and the vertical slice ---------------------------------------------------------------------------------

class _FrontRun:
    """Runs an opened n3_front_t on inputs in order from a fresh state: one int32 array (n, units) per port."""

    def __init__(self, front):
        declared = front.declared
        self._front = front
        self.ports = [declared.ports[k] for k in range(declared.n_ports)]
        self.input_shape = (declared.in_h, declared.in_w, declared.in_c)
        self._scratch = ffi.new("uint8_t[]", max(1, declared.scratch_bytes))
        self._states = [ffi.new("uint8_t[]", max(1, declared.state_bytes)) for _ in range(2)]
        self._units = ffi.new("int32_t[]", max(1, front.units))

    state_bytes = property(lambda self: self._front.declared.state_bytes)
    scratch_bytes = property(lambda self: self._front.declared.scratch_bytes)
    cost = property(lambda self: self._front.declared.cost)

    def start(self):
        """A fresh state (front.md, 6): b"" for a front that keeps none."""
        _check(lib.n3_front_start(self._front, self._states[0], len(self._states[0])), "n3_front_start")
        return _bytes(self._states[0], self.state_bytes)

    def run(self, x):
        return self.step(x, self.start())[0]

    def step(self, x, state, skipped=0):
        """Inputs run in order from `state`, the first after `skipped` ticks that did not run: per port, int32 units
        (n, units); and the state after."""
        frames = np.ascontiguousarray(x, np.uint8).reshape(len(x), -1)
        if len(state) != self.state_bytes:
            raise ValueError(f"a state of {self.state_bytes} bytes, not {len(state)}")
        before, after = self._states
        ffi.memmove(before, state, len(state))
        rows = np.empty((len(frames), self._front.units), np.int32)
        for n, frame in enumerate(frames):
            _check(lib.n3_front_run(self._front, ffi.from_buffer("uint8_t[]", frame), 0 if n else skipped, self._scratch,
                                    len(self._scratch), before, after, self._units), "n3_front_run")
            rows[n] = np.frombuffer(ffi.buffer(self._units, 4 * self._front.units), np.int32)
            before, after = after, before
        units = tuple(np.split(rows, np.cumsum([p.units for p in self.ports])[:-1], axis=1))
        return units, _bytes(before, self.state_bytes)


class Front(_FrontRun):
    """A front opened from its blob alone (front.md, 5), and the name and version of what it runs: its declarations, and its
    steps on inputs in order from a fresh state, or from a given one."""

    def __init__(self, name, version, blob):
        self._blob = _Bundle(blob)
        front = ffi.new("n3_front_t *")
        status = lib.n3_front_from_blob(front, name.encode(), version, self._blob.data, self._blob.length, cores())
        ports = front.declared.ports[0:front.declared.n_ports]
        units = sum(port.units for port in ports)
        if status == N3_ERR_UNSUPPORTED and units > C.N3_MAX_UNITS:
            raise ValueError(f"the front gives {units} units; a view holds at most {C.N3_MAX_UNITS}, over all its ports")
        _check(status, f"{name} {version}")
        super().__init__(front)


class Slice:
    """The vertical slice's steps on a view bundle and a receiver bundle, as the C runtime takes them."""

    def __init__(self, view_bundle, receiver_bundle):
        self._view, self._receiver_bundle = _Bundle(view_bundle), _Bundle(receiver_bundle)
        front = ffi.new("n3_front_t *")
        _check(lib.n3_front_open(front, self._view.data, self._view.length, cores()), "n3_front_open")
        self._run = _FrontRun(front)
        self._ports, self._receiver = ffi.new("n3_ports_t *"), ffi.new("n3_receiver_t *")
        self._calibration = ffi.new("n3_calibration_t *")
        _check(lib.n3_ports_open(self._ports, self._view.data, self._view.length), "n3_ports_open")
        _check(lib.n3_receiver_open(self._receiver, self._receiver_bundle.data, self._receiver_bundle.length),
               "n3_receiver_open")
        _check(lib.n3_calibration_open(self._calibration, self._view.data, self._view.length), "n3_calibration_open")
        self._round_memory = _words(lib.n3_round_bytes(self._receiver))
        self._codes = ffi.new("uint8_t[]", max(1, self._ports.units))
        self._out = ffi.new("uint8_t[]", C.N3_RADIO_FRAME_BYTES)

    def front(self, x):
        return self._run.run(x)

    @staticmethod
    def _header(h):
        return ffi.new("n3_header_t *", {"sender_id": h.sender_id, "sender_type": h.sender_type, "sequence": h.sequence,
                                         "kind": h.kind, "trace_id": h.trace_id})

    def message(self, header, units):
        units = np.ascontiguousarray(units, np.int32)
        written = ffi.new("size_t *")
        _check(lib.n3_ports_encode(self._ports, ffi.from_buffer("int32_t[]", units), len(units), self._codes,
                                   len(self._codes)), "n3_ports_encode")
        _check(lib.n3_message_build(self._ports, self._header(header), self._codes, self._out, len(self._out),
                                    written), "n3_message_build")
        return _bytes(self._out, written[0])

    def decide(self, heard):
        r = self._receiver
        round_, features = ffi.new("n3_round_t *"), ffi.new("int32_t[]", r.n_features)
        logits = ffi.new("int32_t[]", r.n_classes)
        _check(lib.n3_receiver_begin(r, round_, features, *_span(self._round_memory)), "n3_receiver_begin")
        for message in heard:
            _check(lib.n3_receiver_hear(r, round_, features, message, len(message)), "n3_receiver_hear")
        decision = _check(lib.n3_receiver_decide(r, round_, features, logits), "n3_receiver_decide")
        return (np.frombuffer(ffi.buffer(features, 4 * r.n_features), np.int32).copy(),
                np.frombuffer(ffi.buffer(logits, 4 * r.n_classes), np.int32).copy(), decision)

    def fragments(self, header, version, first_sequence):
        written, parts = ffi.new("size_t *"), []
        for k in range(lib.n3_calibration_fragments(self._calibration)):
            h = self._header(header)
            h.sequence = (first_sequence + k) % 65536
            _check(lib.n3_calibration_build(self._calibration, h, version, k, self._out, len(self._out), written),
                   "n3_calibration_build")
            parts.append(_bytes(self._out, written[0]))
        return parts

    def table(self, parts):
        units = self._calibration.units
        gain, offset = ffi.new("uint16_t[]", units), ffi.new("int16_t[]", units)
        got, version, first = ffi.new("n3_header_t *"), ffi.new("uint16_t *"), ffi.new("uint16_t *")
        count, mean, spread = ffi.new("uint8_t *"), ffi.new("const uint8_t **"), ffi.new("const uint8_t **")
        for data in parts:
            _check(lib.n3_calibration_read(data, len(data), got, version, first, count, mean, spread),
                   "n3_calibration_read")
            if first[0] + count[0] > units:
                raise N3Error(C.N3_ERR_MESSAGE, "a fragment beyond the sender's units")
            lib.n3_calibration_table(mean[0], spread[0], count[0], gain + first[0], offset + first[0])
        return (np.frombuffer(ffi.buffer(gain, 2 * units), np.uint16).copy(),
                np.frombuffer(ffi.buffer(offset, 2 * units), np.int16).copy())


class _Runtime:
    """The C runtime as n3e.conformance replays a set on it."""
    view, reader, device_loop = staticmethod(View), staticmethod(Reader), staticmethod(DeviceLoop)
    front, slice = staticmethod(Front), staticmethod(Slice)
    Device, Health, Liveness = Device, Health, Liveness


RUNTIME = _Runtime()
