# Golden vectors

Each folder is one vector set. An implementation conforms when, from the bundles and the given arrays alone, it
reproduces every output file byte for byte. `manifest.json` names the set's kind, its settings, the shapes, a
SHA-256 per file and the provenance. `python/n3e/conformance.py` (`check_vectors`) is the reference check;
`tools/make_vectors.py` regenerates all sets; `runtime/tests/` holds the C checks. At 1.0, and at each release that
changes a format's version, `tools/freeze_formats.py` copies these sets into `spec/frozen/<release>/`, which every
later runtime must still run (decision 85).

All files are raw arrays, C order, little-endian, without headers.

Licence: the inputs of `slice_v1`, `view_v1` and `conv_v1` are MNIST digits and FSDD clips (through `fixtures/`), so these sets
are shared under CC BY-SA, unlike the rest of the spec (Apache-2.0). Planned: regenerate them from procedural inputs
(the shapes and counting generators), so that the spec can travel under one licence.

## slice_v1

The vertical slice: 64 events, 2 senders (ids 1 and 2) running `view.n3b`; the receiver in `receiver.n3b`
averages them and reads a digit (10 classes). Events 0–55 are MNIST test digits, 56–63 are edge inputs (black,
white, two checkerboards, four noise images). Sender 2 sees each scene shifted by one pixel, with noise.

Given: `inputs.bin`, `present.bin`. E = 64 events, S = 2 senders.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `inputs.bin` | uint8 | E × S × 14 × 14 | The front's input at each sender |
| `present.bin` | uint8 | E × S | 1 if the receiver hears that sender for that event |
| `columnar.bin` | uint8 | E × S × 216 | Columnar port units (`arithmetic.md`, section 5) |
| `wide.bin` | int32 | E × S × 36 | Wide-field port units |
| `messages.bin` | uint8 | E × S × 138 | The v0 message of each sender (`protocol.md`) |
| `features.bin` | int16 | E × 252 | The receiver's pooled features (`arithmetic.md`, section 7) |
| `logits.bin` | int32 | E × 10 | Readout logits |
| `decisions.bin` | uint8 | E | The decision |
| `calibration.bin` | uint8 | S × 3 × 250 | Each sender's calibration update after its messages (`protocol.md`, section 6), as slots: byte 0 = length, then the fragment. Version 1, sequence numbers from (65530 + 64) mod 65536, trace id 64 |
| `gain.bin` | uint16 | S × 252 | The table a receiver rebuilds from that update (`arithmetic.md`, section 7b): equal to the receiver bundle's |
| `offset.bin` | int16 | S × 252 | |

Message headers: sender type 1, kind 1, sequence number = (65530 + event) mod 65536,
trace id = (event × 257) mod 65536. A sender's message is built even when the receiver does not hear it.

## view_v1

One imagery view (sender 4) for 360 ticks on a device of its own (device 40: `arithmetic.md`, section 16c), with two
peers of its kind (senders 2 and 3, on device 30) and a sound partner (sender 9) (`arithmetic.md`, section 16).
Scenes stay 1 to 6 ticks; ticks 110–164 are perfectly still; from tick 200 the camera is
brighter; from tick 225 the partner's microphone is dead (silent clips). The still stretch repeats exactly, so it shows
the stuck flag (`arithmetic.md`, section 12b); the brighter camera shows in novelty and peer deviation, the dead
microphone in the cross-modal distance. The peers' device sends a heartbeat listing both every 20 ticks (slot 3).
Sender 2 is muted at tick 250 and unmuted at 310, and the view recalibrates its alarms at 340. While the standard is
pre-alpha the set keeps its name when the rules change; it is regenerated with them.

Given: `inputs.bin`, `ops.bin`, `heard.bin`. Settings: `mute` = 2, `device` = 40.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `inputs.bin` | uint8 | 360 × 14 × 14 | The view's input at each tick |
| `ops.bin` | uint8 | 360 | Before the tick: 0 nothing, 1 mute the sender in `mute`, 2 recalibrate, 3 unmute the sender in `mute` |
| `heard.bin` | uint8 | 360 × 4 × 140 | Message slots that arrive for the tick (peer 2, peer 3, the partner, the peers' device heartbeat): byte 0 = length (0 = none), then the bytes, zero padded. Some are lost, cut short, of another kind, from a stranger, or repeated |
| `out.bin` | uint8 | 360 × 140 | The device's transmission as a slot: the view's ports message (138), the device's heartbeat (27) or nothing |
| `report.bin` | uint8 | 360 × 32 | sent kind, valid bits, fired bits, a zero byte; novelty, peer deviation, cross-modal distance (uint32 each); the 16-byte view card |

The alarm rule here is window 20, hold 10, 3 sd, calibrate 100, and 40 for novelty, which takes one value per ports
message (shorter than the default, to keep the stream small).

## resolver_v1

One reader (sender 24, task 1) for 360 ticks on a device of its own (device 60: `arithmetic.md`, sections 16b and
16c). It listens to whom view_v1's view listens to (senders 2 and 3, the partner 9) with a random 10-class readout,
and hears view_v1's slots 0–2. Slot 3 carries reader 20 of the same task: its decisions at ticks 150–159 and a
heartbeat of its device listing it at tick 190, so reader 24 stands by from 150 to 230 (40 ticks after it last heard
20), and acts otherwise. Sender 2 is muted at 250 and unmuted at 310.

Given: `ops.bin`, `heard.bin`. Settings: `mute` = 2, `device` = 60.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `ops.bin` | uint8 | 360 | Before the tick: 0 nothing, 1 mute the sender in `mute`, 3 unmute it (4, a press, is reader_v1's) |
| `heard.bin` | uint8 | 360 × 4 × 140 | Message slots, as in view_v1; slot 3 holds reader 20's messages where it has one, else the peers' device heartbeat |
| `out.bin` | uint8 | 360 × 140 | The device's transmission as a slot: a decision (24), the device's heartbeat (27) or nothing |
| `report.bin` | uint8 | 360 × 20 | decision (255: none), role (1: active), senders used, sent kind; the 16-byte reader card |

## liveness_v1

Heartbeats of four senders (links 0, 0, 0, 1; period 2 s, jittered, 1% lost) and a poll every second, for 160 s
on a clock that wraps: sender 3 dies at 60 s and link 0 is down from 100 to 130 s (`arithmetic.md`, section 15).

Given: `events.bin`. Settings: `links`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `events.bin` | uint8 | 384 × 8 | time in ms (uint32), sender index (255 = a poll, nobody heard), the card's heartbeat period in tenths of a second (0 = none), 2 zero bytes |
| `state.bin` | uint8 | 384 × 2 | After the event: a bit per sender for "suspected", and a bit per sender for "link alarm" |

## conv_v1

Conv's own vectors (`front.md`, 5; `fronts/conv.md`): blobs, inputs and the units they give, with no bundle around
them. A runtime runs each blob as a front alone and compares every unit. Unlike the sets above, the manifest is that of
a front's vectors (`front.md`, 5).

| Case | Inputs | What it covers |
| --- | --- | --- |
| `imagery` | 20 × 14 × 14 × 1: 12 MNIST test digits and the 8 edge inputs of slice_v1 | view_v1's front (the developed imagery trunk) |
| `sound` | 8 × 14 × 14 × 1: FSDD clips | the fixtures' sound trunk |
| `three-layers` | 8 × 9 × 7 × 3: random bytes | random parameters: three input channels, 3 × 1 and 1 × 1 kernels, a third layer |

Per case: `<case>.blob`; `<case>.inputs.bin`, uint8, n × height × width × channels; `<case>.units.bin`, int32, n × the
units of every port, ports in declared order.

## leaky_bank_v1

The leaky bank's own vectors (`front.md`, 5; `fronts/leaky-bank.md`), as conv_v1 is conv's. Each case's inputs run
in order from one fresh state, so its units also check the state carried from step to step.

| Case | Inputs | What it covers |
| --- | --- | --- |
| `probe` | 800 × 1 × 1 × 1: a procedural light (levels switched on or changed slowly, some flickering, noise) | the probe's bank at 0.1 s (`fronts/leaky-bank.md`, 3): 8 means up to shift 16 and 2 jitters, 17 units |
| `two-means` | 64: 255, 0, 255, 0 and 128, held 8, 24, 16, 4 and 12 steps | the smallest bank, shifts 0 and 16, no jitter: a mean that follows at once, one that can only fall, the largest value 65,280 |
| `widest` | 300 random bytes | the largest bank: 16 means and 4 jitters at random shifts, 84 bytes of state |

Per case, the files of conv_v1.

## graph_v2

The operations' own vectors (`ops.md`; `graph`, version 2). The conv and leaky-bank cases are kept under
their graph names, giving the same units as conv_v1 and leaky_bank_v1, plus a graph of every operation over signed
values and every storage, and a robot camera's view.

| Case | Inputs | What it covers |
| --- | --- | --- |
| `conv-imagery` | 20 × 14 × 14 × 1 | view's front, as in conv_v1 |
| `conv-sound` | 8 × 14 × 14 × 1 | sound trunk, as in conv_v1 |
| `conv-three-layers` | 8 × 9 × 7 × 3 | random three-layer parameters, as in conv_v1 |
| `leaky-bank-probe` | 800 × 1 × 1 × 1 | the probe's bank, as in leaky_bank_v1 |
| `leaky-bank-two-means` | 64 × 1 × 1 × 1 | the smallest bank, as in leaky_bank_v1 |
| `leaky-bank-widest` | 300 × 1 × 1 × 1 | the largest bank, as in leaky_bank_v1 |
| `every-operation` | 60 × 3 × 4 × 2: random bytes, the first six 255 and the next six 0 | all twelve operations (OpsV1 and OpsV2): a mean's difference, a scaled mean, a distance from a second mean, a convolution, pooling, sums, an average pool, a delayed mean and a two-tap resample |
| `camera-views` | 40 × 28 × 28 × 3: a moving 8 × 8 patch with noise | a robot camera view: luma by `resample` (three taps, about 0.299, 0.587, 0.114, shift 8), `avgpool2` to 14 × 14, a frame difference by `delay` and `sub`, a log-polar `resample` of 14 × 14 (four bilinear taps), 3 × 3 `conv2d`, `maxpool2`, a second `conv2d`, `sum_space`, `concat` and a 1 × 1 `conv2d` to 16 units |

Per case, the files of conv_v1.

## view_state_v1

One light view (sender 4) whose front keeps a state, for 360 ticks on a device of its own (device 40): a leaky bank
with means at shifts 1, 3, 5 and 7 and a jitter at 4 (8 units, 24 bytes of state), starting fresh (`front.md`, 6).
It sends on the light's changes, 23 ports messages in 360 ticks. The view listens to nobody: the ports
messages of a stranger (sender 77) arrive every seventh tick and are ignored. The inputs are procedural, so the set
is shared under the spec's licence.

Given: `inputs.bin`, `ops.bin`, `heard.bin`. Settings: `mute` = 77 (no tick mutes), `device` = 40.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `inputs.bin` | uint8 | 360 × 1 × 1 | The light at each tick |
| `ops.bin` | uint8 | 360 | Before the tick, as in view_v1: 0 at every tick |
| `heard.bin` | uint8 | 360 × 1 × 140 | One message slot, as in view_v1: the stranger's ports message at ticks 3, 10, 17 … |
| `out.bin` | uint8 | 360 × 140 | The device's transmission as a slot: the view's ports message, the device's heartbeat or nothing |
| `report.bin` | uint8 | 360 × 32 | As in view_v1 |

## reader_v1

One reader that learns (sender 25, task 1, `arithmetic.md`, 16e) of a light view, for 600 ticks. The
view is view_state_v1's leaky bank (sender 4), built on this set's own light and sending every change of its codes
(θ = 0), as a project of one device builds it. The reader starts from an empty two-class readout, rebases its input at
shift 8, so that its n-th lesson removes 1/√n of its error (16e). It was run on the view's device (40), so it heard the view's ports messages
the same tick (on 292 of the 600) and the device's heartbeat the tick after (16c). The presses are a user's who wants the LED on (class 1) while the
light is below 100: when the reader was wrong, a press came before the next tick with a chance of 0.2. The reader
reads "off" until the first press at tick 10, takes 10 presses, and is right on 92 % of the last third. The inputs are
procedural, so the set is shared under the spec's licence.

The replay runs the reader on a device of its own (60) and gives it what it heard on device 40.

Given: `ops.bin`, `heard.bin`. Settings: `mute` = 4 (no tick mutes), `device` = 60.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `ops.bin` | uint8 | 600 | Before the tick: 0 nothing, 4 a press ("wrong" to the last decision: `n3_reader_wrong`) |
| `heard.bin` | uint8 | 600 × 2 × 140 | Message slots, as in view_v1: the view's ports message of the tick, the view's device heartbeat of the tick before |
| `out.bin` | uint8 | 600 × 140 | The device's transmission as a slot: a decision (24), the device's heartbeat (27) or nothing |
| `report.bin` | uint8 | 600 × 20 | As in resolver_v1 |

## reader_examples_v1

The two-lights board's shape (`arithmetic.md`, 16f): two light sensors, each read by a leaky-bank view on device 40
(senders 4 and 5, view_state_v1's bank, θ = 0; the second light is the first with its own noise), and a reader that learns from **examples**, of
both (sender 25, task 1; one group per view), starting empty and rebasing at shift 8. The user wants the LED on while
the first light is below 100 and presses as in reader_v1: a press folds the input of the last decision into the right
class and refits at once. The second view is muted at tick 220 and unmuted at 400 (decision 38: the next refit runs
without its features, whose weights come out 0, then with them again); nights (op 5) at 150, 300 and 450 refit too.
11 presses, the first at tick 3; right on 86 % of the last third (the light ramps slowly through the wish's threshold,
where a reader that steps errs at the same ticks). The readout after every tick is part of the set, so a refit must
agree in every weight, not only in the decisions.

Given: `ops.bin`, `heard.bin`. Settings: `mute` = 5 (the second view), `device` = 60. Kind: `examples` (a reader's
outputs and the readout).

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `ops.bin` | uint8 | 600 | Before the tick: 0 nothing, 1 mute sender 5, 3 unmute it, 4 a press (`n3_examples_wrong`), 5 a night (`n3_examples_night`) |
| `heard.bin` | uint8 | 600 × 3 × 140 | Message slots: the two views' ports messages of the tick, the device's heartbeat of the tick before |
| `out.bin` | uint8 | 600 × 140 | As in reader_v1 |
| `report.bin` | uint8 | 600 × 20 | As in resolver_v1 |
| `readout.bin` | int32 | 600 × 34 | After the tick: the weights (features × classes, row by row), then the biases |

## act_v1

A reader that acts (`arithmetic.md`, 16l; decision 65), as a robot steers by two cameras round a track: two light
sensors, each read by a leaky-bank view on device 40 (senders 4 and 5, view_state_v1's bank, θ = 0, each its own light), and
a reader that acts on both (sender 26, task 1; one group per view, each its own input), range -1000 to 1000, safe 0,
slew 120 a tick, side step 40, the gate's window 2^6 ticks, a target's step 128. Each light repeats a lap of 64 ticks
(the gate's window, as a simulated robot's is a lap) with fresh noise; the wish is four times the first light less the second.
A person drives for 200 ticks (a target every tick, op 6), the device is taught at 200 (op 8), then acts: a target
where it is more than 200 off (at a chance of 0.15 a tick), a side (op 7) where it is more than 80 off (0.3). Both
lights are dimmed by half over ticks 330-429 while the wish stays the undimmed scene's; the second view is muted at
460 and unmuted at 540 (the reader takes each up at once: the muted group's weights come out 0); a reference is asked
at 580 (op 9), and its look of 16 ticks takes the unit's own; at 610 a reference at the second view's input alone
(op 10, value 1, its group), whose look takes that input's own and keeps the first's. 200 targets and 28 sides; after teaching the mean error is 27 against a constant's 122;
the gate is open on 87 % of dim ticks and on no calm tick. The readout after every tick is part of the set.

Given: `ops.bin`, `values.bin`, `heard.bin`. Settings: `mute` = 5 (the second view), `device` = 60. Kind: `acting`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `ops.bin` | uint8 | 640 | Before the tick: 0 nothing, 1 mute sender 5, 3 unmute it (each taken up: `n3_acting_refit`), 6 a target (`n3_acting_target`), 7 a side (`n3_acting_side`), 8 taught (`n3_acting_taught`), 9 a reference (`n3_acting_reference`), 10 a reference at one input (`n3_acting_reference_input`) |
| `values.bin` | int32 | 640 | The op's value: the target, the side (+1 or -1) or the group whose input a reference looks at; 0 otherwise |
| `heard.bin` | uint8 | 640 × 3 × 140 | Message slots: the two views' ports messages of the tick, the device's heartbeat of the tick before |
| `out.bin` | uint8 | 640 × 140 | As in reader_v1 |
| `report.bin` | uint8 | 640 × 20 | As in resolver_v1 (the decision is 0 while a message qualifies, 255 otherwise) |
| `acting.bin` | uint8 | 640 × 8 | After the tick (`n3_acting_tick`): the value (int32), the phase (0 teaching, 1 acting), the gate open, the tick usable, a zero byte |
| `readout.bin` | int64 | 640 × 17 | After the tick: the weights (one per feature), then the bias |

## health_v1

Health on the device (`arithmetic.md`, 16g): the two-lights board, two light sensors (inputs 0 and 1), each read by a
quicker and a slower leaky-bank view (senders 4 and 6: view_state_v1's bank; 5 and 7: shifts 2, 4, 6 and 8, a
jitter at 5).
Days of 600 ticks, two nights of commissioning. The second sensor sticks (reads 128) on day 2 and is named and muted
that night; the first sticks on days 3 and 4 as well: its quicker view's slower means still settle on the first of
them, so one view is damaged and reported alone; the second night both are, and the first sensor is named but not
muted, since nobody would be heard. Two good days hear the second sensor again (night 6), and day 7 is half a day,
so nobody is scored. The set checks the score's arithmetic alone: the codes are given, not the views.

Given: `ops.bin`, `codes.bin`. Settings: `views` = [[sender, input, units], ...] in sender-id order (8 units each),
`day_ticks` = 600, `commissioning_nights` = 2, `mute` = 1. Kind: `health`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `ops.bin` | uint8 | 4508 | 0: a tick, whose codes the event's row holds; 5: a night (its row is zeros) |
| `codes.bin` | int16 | 4508 × 4 × 8 | Per view, its z codes of the tick (`arithmetic.md`, section 7) |
| `report.bin` | int32 | 8 × 4 × 6 | Per night and view: worth, r2(p → y), r2(o → y) (Q16), baseline, severity, flags; -1 for none. Flags: 1 flagged, 2 damaged, 4 muted (after the night), 8 its input named tonight, 16 muted tonight, 32 heard again tonight |
| `windows.bin` | uint8 | 0 × 6 | Empty: the mute is at night, so no window closes |

## health_day_v1

Health within the day (`arithmetic.md`, 16g "Within the day"): two sensors of two views each, as `health_v1`, on a day
of 1000 ticks (W = 250: three windows a day), one night of commissioning. On day 1 input 0's codes are constant from
tick 10, so it is named in the windows closing at events 1251 and 1501 and muted at 1501 within the day; input 1's
codes are constant over ticks 376 to 500 (window 1's score half), so it is named only at 1501 and not muted. Healthy
days hear input 0 again at the fourth night, after two good nights.

Given: `ops.bin`, `codes.bin`. Settings: `views` as `health_v1`, `day_ticks` = 1000, `commissioning_nights` = 1,
`mute` = 2. Kind: `health`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `ops.bin` | uint8 | 4004 | As in `health_v1` |
| `codes.bin` | int16 | 4004 × 4 × 8 | As in `health_v1` |
| `report.bin` | int32 | 4 × 4 × 6 | As in `health_v1` |
| `windows.bin` | uint8 | 12 × 6 | One row per closed window: event index (uint32) and per input its flags (1 named, 2 muted), in health-number order |

## device_v1

The device loop (`arithmetic.md`, 16h) on a device bundle (`bundle.md`, 17): the two-lights project (`tools/vector_projects/n3.toml`) built on
a day of 600 ticks, four leaky-bank views with their samplers (senders 2 to 5, two to a light sensor), two readers
of examples (6: `night-light`, 7: `reading-light`), health after two nights of commissioning. 1,801 ticks: three days and
the tick that runs the third night. The lamp's sensor (`light-lamp`) reads 0 from tick 900 to 1499; the third night
names it and mutes its two views in both readers. `button-1` is pressed before every 97th tick, `button-2` before
every 131st. A runtime opens the bundle, wires the inputs, outputs and feedback sources by name and replays the ticks.

All four device sets are of one kind, `device`, and are replayed alike. Given: `device.n3b`, `readings.bin`,
`presses.bin`, and where a set has them `values.bin`, `calls.bin`, `saves.bin`, `restarts.bin` and `skipped.bin`
(a given array a set does not have means none). Every output file is always written, and may hold no rows. Before each
tick, in this order: a **save** (a local and a copy snapshot, 16i, "A snapshot"); a **restart**, the device opened
again from the bundle: 1 loads the last local snapshot on the same room, 2 loads the last copy on another unit with
nothing of its own; the ticks **skipped**; the feedback sources in order; then the calls. A set may name outputs it
leaves out in its manifest's `settings.empty`: the run computes them, the set stores none and a check skips them,
which keeps the sets within a board's flash partition.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `readings.bin` | int32 | 1801 × 2 | Each input's reading at each tick, inputs in the DEVICE section's order |
| `presses.bin` | uint8 | 1801 × 2 | 1 when the feedback source is pressed before that tick, sources in the DEVICE section's order |
| `decisions.bin` | uint8 | 1801 × 2 | Each output's reader's decision at the tick; 255 before the first |
| `acted.bin` | int32 | 1801 × 2 | What each output was acted on with at the tick: a decision, or an acting output's value; -2^31 when it was not acted on |
| `taken.bin` | uint16 | 1801 × 8 | What the tick took, a bit per source or output in the DEVICE section's order: presses, presses that changed the readout, resets, forgets, targets, sides (per source), taught, references (per output) |
| `acting.bin` | uint8 | 1801 × 2 × 8 | Per output, its acting report as in `act_v1`; zeros for an output that decides |
| `views.bin` | uint8 | 1801 × 4 × 32 | Each view's report of the tick, packed as in `view_v1` |
| `readers.bin` | uint8 | 1801 × 2 × 20 | Each reader's report of the tick, packed as in `resolver_v1` |
| `heartbeat.bin` | uint8 | 1801 × 140 | The device's heartbeat at the tick, as a slot (length byte, bytes, zeros); length 0 when none was due |
| `nights.bin` | int32 | 3 × 4 × 6 | Health's report each night, as in `health_v1` |
| `windows.bin` | uint8 | 0 × 6 | Empty: the mute is at night, so no window closes |
| `local.bin`, `copy.bin` | uint8 | 0 | Empty: the set saves nothing |

## device_day_v1

The device loop with `health.mute = "day"`: the two-lights project as `device_v1` (`tools/vector_projects/day.toml`, which differs
only in the mute) for three days and a tick, the lamp's sensor reading 0 from tick 600. Day 1's windows do not name it
(its slower means still move); day 2's name it at ticks 1450 and 1700 and mute it at 1700, rather than at the third
night, and both readers take it up on that tick. Its views', heartbeat and acting reports are left out
(`settings.empty`), to keep the sets within the board's partition.

Given: `device.n3b`, `readings.bin`, `presses.bin`. Kind: `device`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `readings.bin` | int32 | 1801 × 2 | As in `device_v1` |
| `presses.bin` | uint8 | 1801 × 2 | As in `device_v1` |
| `decisions.bin` | uint8 | 1801 × 2 | As in `device_v1` |
| `acted.bin` | int32 | 1801 × 2 | As in `device_v1` |
| `taken.bin` | uint16 | 1801 × 8 | As in `device_v1` |
| `readers.bin` | uint8 | 1801 × 2 × 20 | As in `device_v1` |
| `nights.bin` | int32 | 3 × 4 × 6 | As in `health_v1` |
| `windows.bin` | uint8 | 6 × 6 | One row per closed window: tick (uint32) and per input its flags (1 named, 2 muted), in device input order |
| `local.bin`, `copy.bin` | uint8 | 0 | Empty: the set saves nothing |

## device_pace_v1

A sensor slower than its device (`arithmetic.md`, 16j, "A sense's own pace"): the two-lights project with `health.mute =
"day"` and the lamp's sensor looked at on one tick in two (`tools/vector_projects/pace.toml`: `every_ms = 200` on a tick of 100),
for a day of 2,400 ticks and a tick more. 7 ticks are skipped before tick 300 and 2 before tick 811, and the lamp's
sensor reads 0 from tick 400. A window is 250 looks: the window's sensor closes one about every 250 ticks and the lamp's
about every 500; the lamp's name it at ticks 1003 and 1503 and mute it at 1503. `readings.bin` holds a reading of the
lamp's sensor at every tick, new each time: a runtime that asked it more often, or on other ticks, would decide
otherwise. Its views', heartbeat and acting reports are left out (`settings.empty`).

Given: `device.n3b`, `readings.bin`, `presses.bin`, `skipped.bin`. Kind: `device`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `readings.bin` | int32 | 2401 × 2 | As in `device_v1` |
| `presses.bin` | uint8 | 2401 × 2 | As in `device_v1` |
| `skipped.bin` | uint32 | 2401 | As in `device_time_v1` |
| `decisions.bin` | uint8 | 2401 × 2 | As in `device_v1` |
| `acted.bin` | int32 | 2401 × 2 | As in `device_v1` |
| `taken.bin` | uint16 | 2401 × 8 | As in `device_v1` |
| `readers.bin` | uint8 | 2401 × 2 × 20 | As in `device_v1` |
| `nights.bin` | int32 | 1 × 4 × 6 | As in `health_v1` |
| `windows.bin` | uint8 | 13 × 6 | As in `device_day_v1`; an input whose window did not close at that tick has 0 |
| `local.bin`, `copy.bin` | uint8 | 0 | Empty: the set saves nothing |

## device_time_v1

The device's time across skipped ticks and a restart (`arithmetic.md`, 16j and 16k): `device_v1`'s bundle, readings
and presses for its first 1,801 ticks, then 1,799 more of new light with the lamp's sensor alive again, 3,600 ticks
run in all. Before some ticks, in this order: the device **saves** a local snapshot, what its readers learnt and its days
(16i, 16k); it **restarts**, opened again from the bundle, wired again, and given back the last local snapshot; and
ticks are **skipped** (`n3_device_missed`). Saves before ticks 601, 1201 and 1801 (after each night), 2000 and 3561;
30 ticks skipped before tick 1900, within day 4; a restart before tick 2050 from the save before tick 2000, so the
night comes 50 ticks later than it would have, and what the readers took in between (a press at tick 2036) is lost with the statistics, then 20 ticks skipped (the time the device was off); 40 ticks skipped
before tick 2980, across day 5's night, which runs at that tick. Six nights: the third names the lamp and mutes its
two views; the fourth, its day's sums lost to the restart, scores no view yet keeps the lamp muted with its baseline;
the fifth and sixth score it well, and the sixth hears it again. The first 1,801 ticks are `device_v1`'s.

Given: `device.n3b`, `readings.bin`, `presses.bin`, `saves.bin`, `restarts.bin`, `skipped.bin`. Kind: `device`.
Left out (`settings.empty`): `views`, `heartbeat`, `acting`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `readings.bin` | int32 | 3600 × 2 | As in `device_v1` |
| `presses.bin` | uint8 | 3600 × 2 | As in `device_v1` |
| `saves.bin` | uint8 | 3600 | 1 when a local and a copy snapshot are saved before that tick |
| `restarts.bin` | uint8 | 3600 | 1 when the device restarts before that tick, after any save, from the last local snapshot |
| `skipped.bin` | uint32 | 3600 | The ticks skipped before that tick, after any restart |
| `decisions.bin` | uint8 | 3600 × 2 | As in `device_v1` |
| `acted.bin` | int32 | 3600 × 2 | As in `device_v1`; a restarted device acts on its first decision again |
| `taken.bin` | uint16 | 3600 × 8 | As in `device_v1` |
| `readers.bin` | uint8 | 3600 × 2 × 20 | As in `device_v1`: their cards carry the device's t, counted again from the restart |
| `nights.bin` | int32 | 6 × 4 × 6 | Health's report each night, as in `health_v1` |
| `windows.bin` | uint8 | 0 × 6 | Empty: the mute is at night, so no window closes |
| `local.bin` | uint8 | 5 × 20236 | The local snapshot at each save (16i, "A snapshot") |
| `copy.bin` | uint8 | 5 × 20128 | The copy snapshot at each save |

## device_label_v1

Labelled presses and confirmations (`arithmetic.md`, 16e and 16h; `bundle.md`, 15 and 17; decisions 63 and 64):
`tools/vector_projects/labels.toml` built on a day of 600 ticks, two leaky-bank views (senders 2 and 3, one to a light sensor), a
reader of examples for `scene` (4: dark, dim, bright) and a reader of steps for `night-light` (5: off, on; not
rebased, so its steps shrink; confirm step 64; its starting readout says on when it is dark, and counts
as one lesson but for the jitter of each light, which it leaves out).
Five feedback sources: `button-dark`, `button-dim` and `button-bright` name their class of `scene`; `button-1` says "wrong" to `night-light`; `button-on`
names its "on". 1,201 ticks: two days and the tick that runs the second night, no health. Before every 37th tick the
button of the window's scene is pressed (below 1000 dark, from 2500 bright, dim between), so most of those presses
come on a right decision and change nothing; `button-1` before every 97th tick; `button-on` before every 61st while the
window is dark, a confirmation when `night-light` is already on. Replayed as `device_v1`.

Given: `device.n3b`, `readings.bin`, `presses.bin`. Kind: `device`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `readings.bin` | int32 | 1201 × 2 | As in `device_v1` |
| `presses.bin` | uint8 | 1201 × 5 | As in `device_v1`, five sources |
| `decisions.bin` | uint8 | 1201 × 2 | As in `device_v1` |
| `acted.bin` | int32 | 1201 × 2 | As in `device_v1` |
| `taken.bin` | uint16 | 1201 × 8 | As in `device_v1` |
| `acting.bin` | uint8 | 1201 × 2 × 8 | As in `device_v1` |
| `views.bin` | uint8 | 1201 × 2 × 32 | As in `device_v1` |
| `readers.bin` | uint8 | 1201 × 2 × 20 | As in `device_v1` |
| `heartbeat.bin` | uint8 | 1201 × 140 | As in `device_v1` |
| `nights.bin` | int32 | 0 × 2 × 6 | Empty: no health |
| `windows.bin` | uint8 | 0 × 6 | Empty: no window closes |
| `local.bin`, `copy.bin` | uint8 | 0 | Empty: the set saves nothing |

## device_act_v1

An output that acts on the device loop (`arithmetic.md`, 16h, 16i and 16l; `bundle.md`, 17 and 18; decisions 65,
67 and 76): `tools/vector_projects/act.toml` built on a day of 600 ticks, act_v1's track on the two-lights board. Two light sensors
(`light-left`, `light-right`), each read by a quicker and a slower leaky-bank view (senders 2 to 5); `steer` acts
(reader 6: range -1000 to 1000, safe 0, slew 120 a tick, side step 40, the gate's window 2^6 ticks, a target's step
128; its reader type hears the two quicker views alone); `night-light` decides on a reader of examples (7); health after
two nights of commissioning. Three feedback sources in this order: `hand` (a target for `steer`), `line` (a side for
`steer`) and `button-1` (a press for `night-light`, before every 97th tick). Each light repeats a lap of 64 ticks with
fresh noise; steer's wish is four times the left light less the right.

2,820 ticks. A person drives until tick 200 (a target every tick), `steer` is taught at 200, then acts: a target where
it is more than 200 off (at a chance of 0.15 a tick), else a side where it is more than 80 off (0.3). Both lights at
40 % over ticks 700-799, the wish still the undimmed scene's (act_v1 dims them by half; on this board half leaves the
gate shut, decision 89). Saves before ticks 601, 1001 and 1201 (a local and a copy snapshot); a **restart** before
tick 1050 on the local snapshot saved before 1001 (the statistics of the reader of examples and steer's rows taken back), so its
nights come 49 ticks later.
The right light reads 0 from tick 1300; the third night, at tick 1849, names it and mutes its two views, and `steer`
takes the mute up at once (it hears one view from then on). Before tick 2100 a **copy**: another unit, with nothing
of its own, takes the copy snapshot saved before 1201, and `steer` is asked its reference there. The copy's right sensor
reads 0.85 x + 150 of what the first unit's read; its days start again, so its first night (at 2700) commissions.
211 targets and 219 sides; after teaching the mean error is 46 against a constant's 80, 97 while dim, 45 on the copy
(a constant's 83); less is better. The gate is open on 57 of the dim ticks, over ticks 727 to 758 and 775 to 814, until
its look 15 ticks after the dim; it opens on no calm tick, and stays closed through the copy's look and after it.

Given: `device.n3b`, `readings.bin`, `presses.bin`, `values.bin`, `calls.bin`, `saves.bin`, `restarts.bin`. Kind:
`device`, as `device_v1` replays it. Left out (`settings.empty`): `views`, `heartbeat`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `readings.bin` | int32 | 2820 × 2 | As in `device_v1` |
| `presses.bin` | uint8 | 2820 × 3 | 1 when the source is given a call of its kind before the tick: a press (`n3_device_press`), a target (`n3_device_target`) or a side (`n3_device_side`) |
| `values.bin` | int32 | 2820 × 3 | The call's value: the target, the side (+1 or -1); 0 for a press and where no call is given |
| `calls.bin` | uint8 | 2820 × 2 | Per output, bits: 1 taught (`n3_device_taught`), 2 a reference (`n3_device_reference`) |
| `saves.bin` | uint8 | 2820 | 1 when a local and a copy snapshot are saved before the tick |
| `restarts.bin` | uint8 | 2820 | Before the tick, after any save: 1 the device opens again and loads the last local snapshot; 2 another unit, with nothing of its own, loads the last copy snapshot (`n3_device_load`) |
| `decisions.bin` | uint8 | 2820 × 2 | As in `device_v1` (an output that acts decides 0 while a message qualifies) |
| `acted.bin` | int32 | 2820 × 2 | What each output was acted on with at the tick: a decision, or an acting output's value; -2^31 when it was not acted on |
| `taken.bin` | uint16 | 2820 × 8 | What the tick took, a bit per source or output in the DEVICE section's order: presses, presses that changed the readout, resets, forgets, targets, sides (per source), taught, references (per output) |
| `acting.bin` | uint8 | 2820 × 2 × 8 | Per output, its acting report as in `act_v1`; zeros for an output that decides |
| `readers.bin` | uint8 | 2820 × 2 × 20 | As in `device_v1` |
| `nights.bin` | int32 | 4 × 4 × 6 | Health's report each night, as in `health_v1` |
| `windows.bin` | uint8 | 0 × 6 | Empty: the mute is at night, so no window closes |
| `local.bin` | uint8 | 3 × 12108 | The local snapshot at each save (16i, "A snapshot"), steer's readout in its acting layout |
| `copy.bin` | uint8 | 3 × 11868 | The copy snapshot at each save |

## device_frame_v1

A frame input and a reading input on one device (`arithmetic.md`, 16h; decision 71): `tools/vector_projects/frame.toml` built
on a day of 600 ticks: one frame input `camera` (8 × 8 × 3, a moving pattern with noise), two graph views of it
(`camera-mean`: `avgpool2` then `sum_space`; `camera-peak`: `maxpool2`, `avgpool2` then `sum_space`), one
leaky-bank view of the light sensor (`light`), and a reader of examples (`scene`) over all three. `button-1` is
pressed before every 61st tick. Left out (`settings.empty`): `views`, `heartbeat`, to keep the set within the
board's partition.

Given: `device.n3b`, `readings.bin`, `presses.bin`, `frames.bin`. Kind: `device`, as `device_v1` replays it.
`readings.bin` holds one reading per input per tick; the frame input's column is 0. `frames.bin` holds every frame
input's bytes per tick, concatenated in the DEVICE section's order (one frame of 8 × 8 × 3 = 192 bytes here).

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `readings.bin` | int32 | 601 × 2 | As in `device_v1`; the frame input's column is 0 |
| `presses.bin` | uint8 | 601 × 1 | As in `device_v1` |
| `frames.bin` | uint8 | 601 × 192 | The camera's frame at each tick, 8 × 8 × 3 in the input's order |
| `decisions.bin` | uint8 | 601 × 1 | As in `device_v1` |
| `acted.bin` | int32 | 601 × 1 | As in `device_v1` |
| `taken.bin` | uint16 | 601 × 8 | As in `device_v1` |
| `acting.bin` | uint8 | 601 × 1 × 8 | As in `device_v1`; zeros: no output acts |
| `readers.bin` | uint8 | 601 × 1 × 20 | As in `device_v1` |
| `nights.bin` | int32 | 0 × 3 × 6 | Empty: no health |
| `windows.bin` | uint8 | 0 × 6 | Empty: no window closes |
| `local.bin`, `copy.bin` | uint8 | 0 | Empty: the set saves nothing |

## device_large_v1

A view larger than one radio frame, on its device (`arithmetic.md`, 11 and 16h; decision 93): `tools/vector_projects/large.toml`
built on a day of 600 ticks: a frame input `camera` (8 × 16 × 1: a bright 3 × 3 patch that jumps about one half of the
frame for 15 ticks, then about the other), one graph view of it (`camera-change`: what each pixel gained and lost against
two leaky pasts, 512 units in one port, whose ports message would be 266 bytes, so it sends none), one leaky-bank view of
the light sensor (`light`), and a reader of steps (`side`) that reads both from the device's memory. `button-1` is
pressed on the tick after each mistake about the half the patch is in: 8 presses, and the reader, which starts empty, is
right on 97 % of the last 60 ticks (more is better; one answer always would be right on half). A runtime that read a view
only through its messages would never see `camera-change`. Left out (`settings.empty`): `views`, `heartbeat`, `acting`;
with them and more ticks the set would not fit the board's partition.

Given: `device.n3b`, `readings.bin`, `presses.bin`, `frames.bin`. Kind: `device`, with the frame input's bytes as in
`device_frame_v1`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `readings.bin` | int32 | 121 × 2 | As in `device_v1`; the frame input's column is 0 |
| `presses.bin` | uint8 | 121 × 1 | As in `device_v1` |
| `frames.bin` | uint8 | 121 × 128 | The camera's frame at each tick, 8 × 16 |
| `decisions.bin` | uint8 | 121 × 1 | As in `device_v1` |
| `acted.bin` | int32 | 121 × 1 | As in `device_v1` |
| `taken.bin` | uint16 | 121 × 8 | As in `device_v1` |
| `readers.bin` | uint8 | 121 × 1 × 20 | As in `device_v1`: `used` is 2 on every tick |
| `nights.bin` | int32 | 0 × 2 × 6 | Empty: no health |
| `windows.bin` | uint8 | 0 × 6 | Empty: no window closes |
| `local.bin`, `copy.bin` | uint8 | 0 | Empty: the set saves nothing |

## device_outcome_v1

A reward for an output that decides (`arithmetic.md`, 16n; `bundle.md`, 19): `tools/vector_projects/outcome.toml` built on a day of 600
ticks, a leaky-bank view (sender 2) of one light sensor and a lamp of three classes (off, dim, full) on a reader of steps, with
the reward `comfort` (a window of 3 ticks) and two buttons, `button-off` and `button-full`, that name their class and weigh 20.
What is liked is full below 1000, off from 2500 and dim between. Before a tick, 8 is felt when what was done two ticks before was the
liked class, −8 when it was another. The lamp is busy on half the ticks, does another class than it decided on one in twenty,
and is told now and then what the liked class would have brought. A button is pressed for the liked class on one tick in fifty; from
tick 1000 on `button-off` is pressed instead, on one tick in ten, where full is liked.

1,201 ticks: saves before ticks 500, 800 and 1090, a restart before 840 on the local snapshot saved before 800, 2 ticks skipped before
700 and 40 before 900, and before 1100 a copy on another unit. A moment that still waits is not in a snapshot, so a runtime that
kept one across the restart would decide otherwise. The lamp chooses the liked class on 69 % of the ticks from 500 to 999, where one
class always would on 43 % (more is better); in the dark of the last hundred ticks it is off on 88 %, as it was told.

Given: `device.n3b`, `readings.bin`, `presses.bin`, `saves.bin`, `restarts.bin`, `skipped.bin`, and what became of its decisions,
`done.bin`, `would.bin` and `felt.bin`, told before the tick after the presses, in that order. Kind: `device`. Left out
(`settings.empty`): `views`, `heartbeat`, `acting`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `readings.bin` | int32 | 1201 × 1 | As in `device_v1` |
| `presses.bin` | uint8 | 1201 × 2 | As in `device_v1` |
| `saves.bin`, `restarts.bin` | uint8 | 1201 | As in `device_act_v1` |
| `skipped.bin` | uint32 | 1201 | Ticks skipped before the tick |
| `done.bin` | uint8 | 1201 × 1 | Per output, of its last decision: 0 nothing is said, so it was done; 255 nothing was done; else the class done, plus 1 |
| `would.bin` | int32 | 1201 × 1 × 2 | Per output: 0, or a class plus 1; and what it would have brought |
| `felt.bin` | int32 | 1201 × 1 | Per reward, what was felt |
| `decisions.bin` | uint8 | 1201 × 1 | As in `device_v1` |
| `acted.bin` | int32 | 1201 × 1 | As in `device_v1` |
| `taken.bin` | uint16 | 1201 × 8 | As in `device_v1` |
| `readers.bin` | uint8 | 1201 × 1 × 20 | As in `device_v1` |
| `nights.bin`, `windows.bin` | int32, uint8 | 0 × 1 × 6, 0 × 5 | Empty: no health |
| `local.bin`, `copy.bin` | uint8 | 3 × 396, 3 × 384 | A local snapshot and a copy at each save (`arithmetic.md`, 16i) |

## reward_v1

The reward critic's own vectors (`spec/critics/reward.md`), for any runtime that offers the critic: per case its
settings and each tick's inputs, and the report it gives from a fresh start. A runtime runs each case in order and
compares every report. The manifest is n³'s, of the kind `reward`; its settings list the cases and their ticks. The
inputs are procedural, so the set is shared under the spec's licence.

| Case | Settings | What it covers |
| --- | --- | --- |
| `declared` | 3 readings, 2 acts, S = 2, declared (act 0 changes readings 0 and 1, act 1 reading 2); 1,200 ticks | readings drifting, acts that lower what they touch, the first good and the second bad, felt 0 to 3 ticks late; two acts on a tick, counts of 2, every direction |
| `learned` | 4 readings, 3 acts, S = 3, learned; 1,500 ticks | the same kind of world, the own effect learned |
| `no-readings` | 0 readings, 1 act, S = 1, declared; 400 ticks | the marks alone |
| `widest` | 30 readings, 1 act, S = 12, declared over all 30; 200 ticks | every input at its bounds or jumping across them, in blocks of 50 ticks |
| `edges` | 2 readings, 2 acts, S = 1, learned; 600 ticks | the bounds again, past the warm-up, so lessons come of them |
| `gaps` | as `learned`; 1,500 ticks | the same kind of world, one tick in eight told of ticks skipped just before it: 1 to 3, 20, 200, or 2^31 − 1 |
| `gaps-edges` | as `edges`; 600 ticks | the bounds, with the same gaps |

Per case, T ticks, R readings and K acts:

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `<case>.settings.bin` | int32 | 4 + K | R, K, S, the own effect (1 declared, 2 learned), then a bit per reading each act declares (0 when learned) |
| `<case>.given.bin` | int32 | T × (2 + R + 2K) | A row a tick: the reward, the readings, the counts, the directions, the ticks skipped just before it |
| `<case>.reports.bin` | int64 | T × 6 | A row a tick: the side, 1 if a verdict was taken, the lessons, the verdict, the surprise δ and the value V (the last three in 2^−20 of the reward's unit) |
