# Golden vectors

Each folder is one vector set. An implementation conforms when, from the bundles and the given arrays alone, it
reproduces every output file byte for byte. `manifest.json` names the set's kind, its settings, the shapes, a
SHA-256 per file and the provenance. `python/n3/conformance.py` (`check_vectors`) is the reference check;
`tools/make_vectors.py` regenerates all sets; `c/tests/` holds the C checks.

All files are raw arrays, C order, little-endian, without headers.

Licence: the inputs of `slice_v1` and `node_v1` are MNIST digits and FSDD clips (through `fixtures/`), so these sets
are shared under CC BY-SA, unlike the rest of the spec (Apache-2.0). Planned: regenerate them from procedural inputs
(the shapes and counting generators), so that the spec can travel under one licence.

## slice_v1

The vertical slice: 64 events, 2 senders (ids 1 and 2) running `node.n3b`; the receiver in `receiver.n3b`
averages them and reads a digit (10 classes). Events 0–55 are MNIST test digits, 56–63 are edge inputs (black,
white, two checkerboards, four noise images). Sender 2 sees each scene shifted by one pixel, with noise.

Given: `inputs.bin`, `present.bin`. E = 64 events, S = 2 senders.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `inputs.bin` | uint8 | E × S × 14 × 14 | The core input of each sender |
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

One imagery node (sender 1) for 360 ticks, with two peers of its kind (senders 2 and 3), a sound partner
(sender 9), canaries and a shadow core (`arithmetic.md`, section 16). The node starts on a disturbed copy of its
core, which the canary check of its first tick catches and rolls back. Scenes stay 1 to 6 ticks; ticks 110–164 are perfectly still; from tick 200 the camera is brighter; from
tick 225 the partner's microphone is dead (silent clips). The still stretch repeats exactly, so it shows the stuck
flag (`arithmetic.md`, section 12b). While the standard is pre-alpha the set keeps its name when the rules change;
it is regenerated with them (last on 18 Nov 2026: novelty and peer deviation on the node's own ports messages, kept
peer messages, the last two ticks, the stuck flag).

Given: `inputs.bin`, `ops.bin`, `heard.bin`. Settings: `mute` = 2.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `inputs.bin` | uint8 | 360 × 14 × 14 | The node's input at each tick |
| `ops.bin` | uint8 | 360 | Before the tick: 0 nothing, 1 check the canaries, 2 roll back, 3 mute the sender in `mute`, 4 recalibrate, 5 unmute the sender in `mute` |
| `heard.bin` | uint8 | 360 × 3 × 140 | Message slots that arrive for the tick: byte 0 = length (0 = none), then the bytes, zero padded. Some are lost, cut short, of another kind, from a stranger, or repeated |
| `out.bin` | uint8 | 360 × 140 | The node's transmission as a slot: a ports message (138), a heartbeat (24) or nothing |
| `report.bin` | uint8 | 360 × 36 | class, confidence, sent kind, valid bits, fired bits, 3 zero bytes; novelty, peer deviation, cross-modal distance (uint32 each); the 16-byte node card |

The alarm rule here is window 20, hold 10, 3 sd, calibrate 100, and 40 for novelty, which takes one value per ports
message (shorter than the default, to keep the stream small).

## liveness_v1

Heartbeats of four senders (links 0, 0, 0, 1; period 2 s, jittered, 1% lost) and a poll every second, for 160 s
on a clock that wraps: sender 3 dies at 60 s and link 0 is down from 100 to 130 s (`arithmetic.md`, section 15).

Given: `events.bin`. Settings: `links`.

| File | Type | Shape | Content |
| --- | --- | --- | --- |
| `events.bin` | uint8 | 384 × 8 | time in ms (uint32), sender index (255 = a poll, nobody heard), the card's heartbeat period in tenths of a second (0 = none), 2 zero bytes |
| `state.bin` | uint8 | 384 × 2 | After the event: a bit per sender for "suspected", and a bit per sender for "link alarm" |
