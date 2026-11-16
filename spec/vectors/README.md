# Golden vectors

Each folder is one vector set. An implementation conforms when, from the two bundles and `inputs.bin` /
`present.bin` alone, it reproduces every other file byte for byte.

## slice_v1

The vertical slice: 64 events, 2 senders (ids 1 and 2) running `node.n3b`; the receiver in `receiver.n3b`
averages them and reads a digit (10 classes). Events 0–55 are MNIST test digits, 56–63 are edge inputs (black,
white, two checkerboards, four noise images). Sender 2 sees each scene shifted by one pixel, with noise.

All files are raw arrays, C order, little-endian, without headers. E = 64 events, S = 2 senders.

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

Message headers: node type 1, kind 1, confidence 0, sequence number = (65530 + event) mod 65536,
trace id = (event × 257) mod 65536. A sender's message is built even when the receiver does not hear it.

`manifest.json` holds the shapes, a SHA-256 per file and the provenance. `python/n3/conformance.py`
(`check_vectors`) is the reference check; `tools/make_vectors.py` regenerates the set.
