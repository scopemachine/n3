# Golden vectors

Each folder is one vector set. An implementation conforms when, from the bundles and the given arrays alone, it
reproduces every output file byte for byte. `manifest.json` names the set's kind, its settings, the shapes, a
SHA-256 per file and the provenance. `python/n3/conformance.py` (`check_vectors`) is the reference check;
`tools/make_vectors.py` regenerates all sets; `c/tests/` holds the C checks.

All files are raw arrays, C order, little-endian, without headers.

Licence: the inputs of `slice_v1`, `node_v1` and `conv_v1` are MNIST digits and FSDD clips (through `fixtures/`), so these sets
are shared under CC BY-SA, unlike the rest of the spec (Apache-2.0). Planned: regenerate them from procedural inputs
(the shapes and counting generators), so that the spec can travel under one licence.

## slice_v1

The vertical slice: 64 events, 2 senders (ids 1 and 2) running `node.n3b`; the receiver in `receiver.n3b`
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

Message headers: node type 1, kind 1, confidence 0, sequence number = (65530 + event) mod 65536,
trace id = (event × 257) mod 65536. A sender's message is built even when the receiver does not hear it.

## node_v1

One imagery node (sender 4) for 360 ticks on a device of its own (device 40: `arithmetic.md`, section 16c), with two
peers of its kind (senders 2 and 3, on device 30), a sound partner (sender 9), canaries and a shadow front
(`arithmetic.md`, section 16). The node starts on a disturbed copy of its front, which the canary check of its first
tick catches and rolls back. Scenes stay 1 to 6 ticks; ticks 110–164 are perfectly still; from tick 200 the camera is
brighter; from tick 225 the partner's microphone is dead (silent clips). The still stretch repeats exactly, so it shows
the stuck flag (`arithmetic.md`, section 12b). The peers' device sends a heartbeat listing both every 20 ticks (slot 3).
While the standard is pre-alpha the set keeps its name when the rules change; it is regenerated with them (last on
29 Nov 2026: the front's state bytes and the canaries' steps, with every output unchanged).

Given: `inputs.bin`, `ops.bin`, `heard.bin`. Settings: `mute` = 2, `device` = 40.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `inputs.bin` | uint8 | 360 × 14 × 14 | The node's input at each tick |
| `ops.bin` | uint8 | 360 | Before the tick: 0 nothing, 1 check the canaries, 2 roll back, 3 mute the sender in `mute`, 4 recalibrate, 5 unmute the sender in `mute` |
| `heard.bin` | uint8 | 360 × 4 × 140 | Message slots that arrive for the tick (peer 2, peer 3, the partner, the peers' device heartbeat): byte 0 = length (0 = none), then the bytes, zero padded. Some are lost, cut short, of another kind, from a stranger, or repeated |
| `out.bin` | uint8 | 360 × 140 | The device's transmission as a slot: the node's ports message (138), the device's heartbeat (27) or nothing |
| `report.bin` | uint8 | 360 × 36 | class, confidence, sent kind, valid bits, fired bits, 3 zero bytes; novelty, peer deviation, cross-modal distance (uint32 each); the 16-byte node card |

The alarm rule here is window 20, hold 10, 3 sd, calibrate 100, and 40 for novelty, which takes one value per ports
message (shorter than the default, to keep the stream small).

## resolver_v1

One resolver (sender 24, task 1) for 360 ticks on a device of its own (device 60: `arithmetic.md`, sections 16b and
16c). It listens to whom node_v1's node listens to (senders 2 and 3, the partner 9) with a random 10-class readout,
and hears node_v1's slots 0–2. Slot 3 carries resolver 20 of the same task: its decisions at ticks 150–159 and a
heartbeat of its device listing it at tick 190, so resolver 24 stands by from 150 to 230 (40 ticks after it last heard
20), and acts otherwise. Sender 2 is muted at 250 and unmuted at 310.

Given: `ops.bin`, `heard.bin`. Settings: `mute` = 2, `device` = 60.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `ops.bin` | uint8 | 360 | Before the tick: 0 nothing, 3 mute the sender in `mute`, 5 unmute it (6, a press, is reader_v1's) |
| `heard.bin` | uint8 | 360 × 4 × 140 | Message slots, as in node_v1; slot 3 holds resolver 20's messages where it has one, else the peers' device heartbeat |
| `out.bin` | uint8 | 360 × 140 | The device's transmission as a slot: a decision (24), the device's heartbeat (27) or nothing |
| `report.bin` | uint8 | 360 × 20 | decision (255: none), role (1: active), senders used, sent kind; the 16-byte resolver card |

## liveness_v1

Heartbeats of four senders (links 0, 0, 0, 1; period 2 s, jittered, 1% lost) and a poll every second, for 160 s
on a clock that wraps: sender 3 dies at 60 s and link 0 is down from 100 to 130 s (`arithmetic.md`, section 15).

Given: `events.bin`. Settings: `links`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `events.bin` | uint8 | 384 × 8 | time in ms (uint32), sender index (255 = a poll, nobody heard), the card's heartbeat period in tenths of a second (0 = none), 2 zero bytes |
| `state.bin` | uint8 | 384 × 2 | After the event: a bit per sender for "suspected", and a bit per sender for "link alarm" |

## conv_v1

The conv plug-in's own vectors (`front.md`, 5; `plugins/conv.md`): blobs, inputs and the units they give, with no
bundle around them, for any runtime that offers the plug-in. A runtime runs each blob through the plug-in alone and
compares every unit. Unlike the sets above, the manifest is the plug-in vectors' own (`front.md`, 5).

| Case | Inputs | What it covers |
| --- | --- | --- |
| `imagery` | 20 × 14 × 14 × 1: 12 MNIST test digits and the 8 edge inputs of slice_v1 | node_v1's front (the developed imagery trunk) |
| `sound` | 8 × 14 × 14 × 1: FSDD clips | the fixtures' sound trunk |
| `three-layers` | 8 × 9 × 7 × 3: random bytes | random parameters: three input channels, 3 × 1 and 1 × 1 kernels, a third layer (the scratch's other side) |

Per case: `<case>.blob`; `<case>.inputs.bin`, uint8, n × height × width × channels; `<case>.units.bin`, int32, n × the
units of every port, ports in declared order.

## leaky_bank_v1

The leaky bank's own vectors (`front.md`, 5; `plugins/leaky-bank.md`), as conv_v1 is conv's. Each case's inputs run
in order from one fresh state, so its units also check the state carried from step to step.

| Case | Inputs | What it covers |
| --- | --- | --- |
| `probe` | 800 × 1 × 1 × 1: a procedural light (levels switched on or changed slowly, some flickering, noise) | the probe's bank at 0.1 s (`plugins/leaky-bank.md`, 5): 8 means up to shift 16 and 2 jitters, 17 units |
| `two-means` | 64: 255, 0, 255, 0 and 128, held 8, 24, 16, 4 and 12 steps | the smallest bank, shifts 0 and 16, no jitter: a mean that follows at once, one that can only fall, the largest value 65,280 |
| `widest` | 300 random bytes | the largest bank: 16 means and 4 jitters at random shifts, 84 bytes of state |

Per case, the files of conv_v1.

## node_state_v1

One light node (sender 4) whose front keeps a state, for 360 ticks on a device of its own (device 40): a leaky bank
with means at shifts 1, 3, 5 and 7 and a jitter at 4 (8 units, 24 bytes of state), and a head on its change port
that reads steady, brighter or darker. Its four canaries are 16 steps each (a lamp switched on, then off, steady
light, a dusk), each run from a fresh state of its own (`arithmetic.md`, 14). The checks at the first tick and at
tick 100 pass and leave the front's state alone; tick 200 rolls back to the shadow (shifts 2, 4, 6 and 8, a jitter
at 5), which starts fresh (`front.md`, 6); tick 250 checks through the shadow. The node listens to nobody: the ports
messages of a stranger (sender 77) arrive every seventh tick and are ignored. The inputs are procedural, so the set
is shared under the spec's licence.

Given: `inputs.bin`, `ops.bin`, `heard.bin`. Settings: `mute` = 77 (no tick mutes), `device` = 40.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `inputs.bin` | uint8 | 360 × 1 × 1 | The light at each tick |
| `ops.bin` | uint8 | 360 | Before the tick, as in node_v1: 1 at ticks 100 and 250, 2 at tick 200 |
| `heard.bin` | uint8 | 360 × 1 × 140 | One message slot, as in node_v1: the stranger's ports message at ticks 3, 10, 17 … |
| `out.bin` | uint8 | 360 × 140 | The device's transmission as a slot: the node's ports message, the device's heartbeat or nothing |
| `report.bin` | uint8 | 360 × 36 | As in node_v1 |

## reader_v1

One reader (sender 25, task 1: a resolver that learns, `arithmetic.md`, 16e) of a light node, for 600 ticks. The
node is node_state_v1's leaky bank without a head (sender 4), built on this set's own light. The reader starts from an
empty two-class readout, rebases its input at shift 8 and takes half steps (128 of 256). It was run on the node's
device (40), so it heard the node's ports messages the same tick and the device's heartbeat the tick after (16c),
which keeps the node fresh while it is silent. The presses are a user's who wants the LED on (class 1) while the
light is below 100: when the reader was wrong, a press came before the next tick with a chance of 0.2. The reader
reads "off" until the first press at tick 10, and is right on every tick of the last third. The inputs are
procedural, so the set is shared under the spec's licence.

The replay runs the reader on a device of its own (60) and gives it what it heard on device 40.

Given: `ops.bin`, `heard.bin`. Settings: `mute` = 4 (no tick mutes), `device` = 60.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `ops.bin` | uint8 | 600 | Before the tick: 0 nothing, 6 a press ("wrong" to the last decision: `n3_resolver_wrong`) |
| `heard.bin` | uint8 | 600 × 2 × 140 | Message slots, as in node_v1: the node's ports message of the tick, the node's device heartbeat of the tick before |
| `out.bin` | uint8 | 600 × 140 | The device's transmission as a slot: a decision (24), the device's heartbeat (27) or nothing |
| `report.bin` | uint8 | 600 × 20 | As in resolver_v1 |

## natural_v1

The demo's shape (`arithmetic.md`, 16f): two light sensors, each read by a leaky-bank node without a head on device 40
(senders 4 and 5, node_state_v1's bank; the second light is the first with its own noise), and a **natural** reader of
both (sender 25, task 1; one group per node), starting empty and rebasing at shift 8. The user wants the LED on while
the first light is below 100 and presses as in reader_v1: a press folds the input of the last decision into the right
class and refits at once. The second node is muted at tick 220 and unmuted at 400 (decision 38: the next refit runs
without its features, whose weights come out 0, then with them again); nights (op 7) at 150, 300 and 450 refit too.
10 presses, the first at tick 3; right on 85 % of the last third (the light ramps slowly through the wish's threshold,
where a reader that steps errs at the same ticks). The readout after every tick is part of the set, so a refit must
agree in every weight, not only in the decisions.

Given: `ops.bin`, `heard.bin`. Settings: `mute` = 5 (the second node), `device` = 60. Kind: `natural` (a resolver's
outputs and the readout).

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `ops.bin` | uint8 | 600 | Before the tick: 0 nothing, 3 mute sender 5, 5 unmute it, 6 a press (`n3_reader_wrong`), 7 a night (`n3_reader_night`) |
| `heard.bin` | uint8 | 600 × 3 × 140 | Message slots: the two nodes' ports messages of the tick, the device's heartbeat of the tick before |
| `out.bin` | uint8 | 600 × 140 | As in reader_v1 |
| `report.bin` | uint8 | 600 × 20 | As in resolver_v1 |
| `readout.bin` | int32 | 600 × 34 | After the tick: the weights (features × classes, row by row), then the biases |

## health_v1

Health on the device (`arithmetic.md`, 16g): the demo's device, two light sensors (inputs 0 and 1), each read by a
quicker and a slower leaky-bank node without a head (senders 4 and 6: node_state_v1's bank; 5 and 7: its shadow's).
Days of 600 ticks, two nights of commissioning. The second sensor sticks (reads 128) on day 2 and is named and muted
that night; the first sticks on days 3 and 4 as well: its quicker node's slower means still settle on the first of
them, so one node is damaged and reported alone; the second night both are, and the first sensor is named but not
muted, since nobody would be heard. Two good days hear the second sensor again (night 6), and day 7 is half a day,
so nobody is scored. The set checks the score's arithmetic alone: the codes are given, not the nodes.

Given: `ops.bin`, `codes.bin`. Settings: `nodes` = [[sender, input, units], ...] in sender-id order (8 units each),
`day_ticks` = 600, `commissioning_nights` = 2. Kind: `health`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `ops.bin` | uint8 | 4508 | 0: a tick, whose codes the event's row holds; 7: a night (its row is zeros) |
| `codes.bin` | int16 | 4508 × 4 × 8 | Per node, its z codes of the tick (`arithmetic.md`, section 7) |
| `report.bin` | int32 | 8 × 4 × 6 | Per night and node: worth, r2(p → y), r2(o → y) (Q16), baseline, severity, flags; -1 for none. Flags: 1 flagged, 2 damaged, 4 muted (after the night), 8 its input named tonight, 16 muted tonight, 32 heard again tonight |

## device_v1

The device loop (`arithmetic.md`, 16h) on a device bundle (`bundle.md`, 17): the demo project (`tools/demo`) built on
a day of 600 ticks, four leaky-bank nodes with their samplers (senders 2 to 5, two to a light sensor), two natural
readers (6: `night-light`, 7: `reading-light`), health after two nights of commissioning. 1,801 ticks: three days and
the tick that runs the third night. The lamp's sensor (`light-lamp`) reads 0 from tick 900 to 1499; the third night
names it and mutes its two nodes in both readers. `button-1` is pressed before every 97th tick, `button-2` before
every 131st. A runtime opens the bundle, wires the inputs, outputs and feedback sources by name and replays the ticks.

Given: `device.n3b`, `readings.bin`, `presses.bin`. Kind: `device`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `readings.bin` | int32 | 1801 × 2 | Each input's reading at each tick, inputs in the DEVICE section's order |
| `presses.bin` | uint8 | 1801 × 2 | 1 when the feedback source is pressed before that tick, sources in the DEVICE section's order |
| `decisions.bin` | uint8 | 1801 × 2 | Each output's reader's decision at the tick; 255 before the first |
| `acted.bin` | uint8 | 1801 × 2 | The decision each output was acted on with at the tick; 255 when it was not |
| `nodes.bin` | uint8 | 1801 × 4 × 36 | Each node's report of the tick, packed as in `node_v1` |
| `readers.bin` | uint8 | 1801 × 2 × 20 | Each reader's report of the tick, packed as in `resolver_v1` |
| `heartbeat.bin` | uint8 | 1801 × 140 | The device's heartbeat at the tick, as a slot (length byte, bytes, zeros); length 0 when none was due |
| `nights.bin` | int32 | 3 × 4 × 6 | Health's report each night, as in `health_v1` |
