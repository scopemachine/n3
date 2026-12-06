# n³ bundle format (v0, front, ports and receiver sections)

Status: draft 3 (27 Nov 2026). A bundle describes a node, a receiver or a reader as data. C compiles it into `const`
arrays; Rust embeds the same bytes. Everything is little-endian; every section starts on a 4-byte boundary.

**Maturity** (19 Nov 2026, pre-alpha). **Stable**: needed by the first project (one board, `docs/ROADMAP.md`) and
checked on hardware; a change is recorded and regenerates the vectors in place. **Experimental**: network features
(several nodes or devices) and anything no project uses yet; it may change or go without notice. Experimental
here: PROJECTIONS (section 9), PEERS (10) and RESOLVER (14); everything else is stable.

## 1. Container

| Size | Field |
| --- | --- |
| 4 | magic: the bytes `N3B` and 0 |
| 2 | format version = 1 |
| 2 | number of sections |

Then each section:

| Size | Field |
| --- | --- |
| 2 | tag |
| 2 | reserved = 0 |
| 4 | payload length in bytes (without padding) |
| length | payload, then zero bytes up to the next multiple of 4 |

A reader skips tags it does not know. A tag appears at most once.

| Tag | Section |
| --- | --- |
| 1 | FRONT |
| 2 | PORTS |
| 3 | RECEIVER |
| 4 | HEAD |
| 5 | POLICY |
| 6 | CALIBRATION |
| 7 | NOVELTY |
| 8 | PROJECTIONS |
| 9 | PEERS |
| 10 | ALARMS |
| 11 | CANARIES |
| 12 | SHADOW |
| 13 | RESOLVER |
| 14 | LEARNING |
| 15 | SAMPLER |
| 16 | DEVICE |
| 32-44 | PART 0 to 12 |

Inside a payload, arrays of int32 or int16 start at an offset that is a multiple of 4 or 2 from the start of the
payload; the layouts below include the padding that ensures it.

## 2. FRONT (tag 1)

The node's front (`front.md`): a header that n³ reads, then the plug-in's parameters (the blob), which only the
plug-in reads.

| Size | Field |
| --- | --- |
| 2 | plug-in version (uint16) |
| 1 | name length, 1-24 |
| 1 | reserved = 0 |
| 24 | plug-in name (ASCII letters, digits and `-`), then zero bytes |
| 32 | SHA-256 of the blob (`front.md`, 1) |
| 1 | input height |
| 1 | input width |
| 1 | input channels |
| 1 | number of ports P, 1 or more |
| 4 | scratch bytes (uint32) |
| 4 | cost (uint32; 0 = not stated) |
| 4 | state bytes (uint32; 0 = none: `front.md`, 6) |
| 4 | blob length in bytes |

Then per port, in ascending port id:

| Size | Field |
| --- | --- |
| 1 | port id (`protocol.md`) |
| 1 | reserved = 0 |
| 2 | units (uint16) |
| 4 | the largest value a unit can take (uint32, at most 2³¹ − 1) |

Then the blob, which ends the payload. A runtime refuses a bundle whose plug-in (name and version) it has not
registered as unsupported, and one whose blob does not have its digest, or whose header differs from what the plug-in declares
for the blob, as damaged. n³ ships one plug-in, `graph`, whose blob is a graph (`ops.md`); the fronts its projects build are graphs (`fronts/`).

## 3. PORTS (tag 2)

| Size | Field |
| --- | --- |
| 1 | number of ports |
| 3 | reserved = 0 |

Then per port, in ascending port id:

| Size | Field |
| --- | --- |
| 1 | port id (`protocol.md`) |
| 1 | number of segments |
| 2 | reserved = 0 |

Then per segment (`arithmetic.md`, section 6):

| Size | Field |
| --- | --- |
| 2 | count: units in the segment |
| 2 | mult (uint16) |
| 1 | shift |
| 3 | reserved = 0 |

## 4. RECEIVER (tag 3)

| Size | Field |
| --- | --- |
| 1 | number of senders |
| 1 | number of groups |
| 1 | number of classes C |
| 1 | reserved = 0 |

Then per sender:

| Size | Field |
| --- | --- |
| 1 | sender id |
| 1 | group (0-based) |
| 2 | units d |
| 2 × d | gain (uint16 each) |
| 2 × d, padded to 4 | offset (int16 each) |

Senders of one group have the same d. The number of features F is the sum of d over the groups. Then:

| Size | Field |
| --- | --- |
| 4 × C | bias (int32 each) |
| F × C, padded to 4 | weights (int8), feature first: index = j × C + c |

## 5. HEAD (tag 4)

Optional in a node. A node without a head leaves its decisions to the readers of its codes (decision 26): it has no
class of its own and keeps no canaries, so a bundle with CANARIES and no HEAD is refused (`arithmetic.md`, 10).

| Size | Field |
| --- | --- |
| 1 | classes C |
| 1 | prob_shift |
| 2 | units d |
| 2 | prob_mult (uint16) |
| 1 | port: the id of the port the head reads (`protocol.md`); 0 = the front's first port |
| 1 | reserved = 0 |
| 4 × C | bias (int32 each) |
| d × C, padded to 4 | weights (int8), unit first: index = j × C + c |

## 6. POLICY (tag 5)

| Size | Field |
| --- | --- |
| 1 | sender id |
| 1 | node type |
| 1 | heartbeat ticks |
| 1 | heartbeat period, tenths of a second |
| 4 | change threshold T (uint32) |
| 2 | front version |
| 2 | shadow version |
| 2 | stuck ticks: identical input ticks that mean stuck; 0 = heartbeat ticks (`arithmetic.md`, section 12b) |
| 1 | rest low: the lowest input byte of the rest range |
| 1 | rest high: the highest; rest low > rest high = no rest range (written 255, 0) |

## 7. CALIBRATION (tag 6)

What the node publishes (`arithmetic.md`, section 7b); it derives its own table from it.

| Size | Field |
| --- | --- |
| 2 | units d |
| 2 | reserved = 0 |
| d | mean bytes |
| d, padded to 4 | spread bytes |

## 8. NOVELTY (tag 7)

| Size | Field |
| --- | --- |
| 1 | directions k |
| 1 | reserved = 0 |
| 2 | units d |
| 2 × d, padded to 4 | mean (int16 each) |
| k × d, padded to 4 | basis (int8), direction first: index = k × d + j |

## 9. PROJECTIONS (tag 8) *(experimental)*

`1` count (2: the node's own side, then its partner's side), `3` reserved. Then per projection:

| Size | Field |
| --- | --- |
| 1 | dimensions k |
| 1 | shift (int8) |
| 2 | units d |
| 4 | mult (int32) |
| 2 × d, padded to 4 | mean (int16 each) |
| d × k, padded to 4 | matrix (int8), unit first: index = j × k + dimension |

## 10. PEERS (tag 9) *(experimental)*

Whom the node listens to: the RECEIVER layout with **0 classes** (a runtime rejects PEERS with classes: deciding
for the network is a reader's job, section 14). Group 0: peers of its own kind; group 1 (optional): its
cross-modal partner.

## 11. ALARMS (tag 10)

`1` count (3: novelty, peer deviation, cross-modal distance), `3` reserved. Then per alarm:

| Size | Field |
| --- | --- |
| 1 | shift |
| 1 | window |
| 1 | hold |
| 1 | k_sd |
| 2 | calibrate |
| 1 | number of preset levels L (0 = calibrate on the device) |
| 1 | reserved = 0 |
| 8 × L | per level: usual (uint32), threshold (uint32) |

Level 0 holds with every peer in; level i with the i-th sender of PEERS group 0 left out (quarantine).

## 12. CANARIES (tag 11)

| Size | Field |
| --- | --- |
| 1 | canaries n |
| 1 | classes C |
| 1 | drift threshold |
| 1 | steps per canary L, less one (`arithmetic.md`, 14) |
| n × L × input bytes, padded to 4 | the canary inputs, each canary's L inputs in order |
| n × C, padded to 4 | recorded probabilities (uint8), each canary's after its last input |

L is 1 when the bundle's front keeps no state (`front.md`, 6); a bundle with more is refused.

## 13. SHADOW (tag 12)

The previous front, in the FRONT layout: the same plug-in and version, the same input shape and the same ports with
the same units.

## 14. RESOLVER (tag 13) *(experimental)*

A **reader bundle** holds a RECEIVER section with C > 0 classes (whom it listens to, and the readout) and this
section, the reader's own settings and its task for the resolver role (`arithmetic.md`, section 16b):

| Size | Field |
| --- | --- |
| 1 | sender id |
| 1 | task: readers of the same task succeed each other |
| 1 | heartbeat ticks: a sender counts as fresh while heard within twice this many ticks |
| 1 | heartbeat period, tenths of a second |

## 15. LEARNING (tag 14) *(experimental)*

In a reader bundle, it makes the readout learn from corrections. The readout starts from the RECEIVER section's.

| Size | Field |
| --- | --- |
| 1 | rebase shift r, 0-16: each feature standardised by its running statistics over about 2^r ticks; 0 = not rebased |
| 1 | kind: 0 = corrections, a step on each mistake (`arithmetic.md`, 16e); 1 = natural, a refit from kept statistics (16f) |
| 2 | step (uint16): for corrections 1-256, the share of its error a correction removes, in 1/256; for natural 0 |

A bundle with a shift above 16, a kind above 1, a step outside its kind's range, or a natural reader of more than 128
features is refused.

## 16. SAMPLER (tag 15)

In a node bundle, the node's sampler for a scalar input (`arithmetic.md`, 16h): the front's input byte for each
reading of the input's range, so the node is described from the reading on. A node with a SAMPLER section has a front
whose input shape is 1 × 1 × 1.

| Size | Field |
| --- | --- |
| 4 | low: the reading the table starts at (int32) |
| 4 | n: the readings it covers, 1 to 65,536 (uint32) |
| n | the input byte of readings low to low + n − 1 |

Refused: n out of range, a payload of another length (n, padded to 4), or a SAMPLER in a node whose front's input
shape is not 1 × 1 × 1.

## 17. A device bundle: DEVICE (tag 16) and PART (tags 32 to 44)

A **device bundle** holds everything one device runs (`arithmetic.md`, 16h): a DEVICE section, and a PART section
per part, its payload a whole node or reader bundle, opened in place. PART k has tag 32 + k, for the k-th entry of
the parts table. Names are 1 to 31 bytes of text, then zero bytes to 32: the firmware finds inputs, outputs and
feedback by them.

| Size | Field |
| --- | --- |
| 1 | device id |
| 1 | parts P, 1 to 13 |
| 1 | inputs I, 1 to 16 |
| 1 | outputs O, 0 to 16 |
| 1 | feedback sources F, 0 to 16 |
| 1 | commissioning nights, 0 to 255: 0 = no health |
| 2 | reserved = 0 |
| 4 | tick length, microseconds (uint32, at least 1) |
| 4 | day: ticks from one night to the next (uint32, at least 2) |
| 4 × P | per part, in ascending sender id: kind (1 node, 2 reader), sender id, its input's index (a node) or its output's (a reader), reserved = 0 |
| 32 × I | the inputs' names |
| 32 × O | the outputs' names, each output decided by exactly one reader |
| 36 × F | per feedback source: its name (32), the index of the output it corrects (1), reserved = 0 (3) |

Refused: counts out of range; a part whose kind, input or output index is out of range; sender ids not ascending, or
equal to the device id; a name empty, longer than 31 bytes or not padded with zeros; two inputs, outputs or feedback
sources with one name; an output decided by no reader or by two; a PART section missing, or one that is not a valid
bundle of its kind; a node without a SAMPLER section.

## 18. Not yet in the format

Several heads, the calibration to publish, liveness and link configuration (a receiver passes them in code for now),
a sampler for frames (`docs/architecture.md`, 14.4), provenance records.
