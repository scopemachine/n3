# n³ bundle format (v0, core, ports and receiver sections)

Status: draft 2 (15 Nov 2026). A bundle describes a node, a receiver or a resolver as data. C compiles it into `const`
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
| 1 | CORE |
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

Inside a payload, arrays of int32 or int16 start at an offset that is a multiple of 4 or 2 from the start of the
payload; the layouts below include the padding that ensures it.

## 2. CORE (tag 1)

| Size | Field |
| --- | --- |
| 1 | template: 1 = imagery (columnar port = the last map flattened) |
| 1 | number of conv layers L |
| 1 | input height |
| 1 | input width |
| 1 | input channels |
| 1 | input zero point (int8) |
| 2 | reserved = 0 |

Then per layer, in order:

| Size | Field |
| --- | --- |
| 1 | kernel height kh |
| 1 | kernel width kw |
| 1 | input channels ci |
| 1 | output channels co |
| 1 | pool: 1 = a 2 × 2 max pool follows, 0 = none |
| 1 | output zero point (int8) |
| 2 | reserved = 0 |
| 4 × co | multiplier (int32 each) |
| 4 × co | bias (int32 each) |
| co, padded to 4 | shift (int8 each) |
| co × kh × kw × ci, padded to 4 | weights (int8), channel c first: index = ((c × kh + i) × kw + j) × ci + k |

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

| Size | Field |
| --- | --- |
| 1 | classes C |
| 1 | prob_shift |
| 2 | units d |
| 2 | prob_mult (uint16) |
| 2 | reserved = 0 |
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
| 2 | core version |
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
for the network is a resolver's job, section 14). Group 0: peers of its own kind; group 1 (optional): its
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
| 1 | reserved = 0 |
| n × input bytes, padded to 4 | the canary inputs |
| n × C, padded to 4 | recorded probabilities (uint8) |

## 13. SHADOW (tag 12)

The previous core, in the CORE layout.

## 14. RESOLVER (tag 13) *(experimental)*

A **resolver bundle** holds a RECEIVER section with C > 0 classes (whom it listens to, and the readout) and this
section (`arithmetic.md`, section 16b):

| Size | Field |
| --- | --- |
| 1 | sender id |
| 1 | task: resolvers of the same task succeed each other |
| 1 | heartbeat ticks: a sender counts as fresh while heard within twice this many ticks |
| 1 | heartbeat period, tenths of a second |

## 15. Not yet in the format

Several heads, the calibration to publish, the shared + wide shim, liveness and link configuration (a receiver
passes them in code for now), a device's configuration (its id and what it hosts: passed in code), provenance records.
