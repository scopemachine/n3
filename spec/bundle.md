# n³ bundle format (v0, front, ports and receiver sections)

Status: draft 3 (27 Nov 2026). A bundle describes a view, a receiver or a reader as data. C compiles it into `const`
arrays; Rust embeds the same bytes. Everything is little-endian; every section starts on a 4-byte boundary.

**Maturity** (19 Nov 2026, pre-alpha). **Stable**: needed by the first project (one board) and
checked on hardware; a change is recorded and regenerates the vectors in place. **Experimental**: network features
(several views or devices) and anything no project uses yet; it may change or go without notice. Experimental
here: PROJECTIONS (section 9), PEERS (10) and RESOLVER (14); everything else is stable.

## 1. Container

| Size | Field |
| --- | --- |
| 4 | magic: the bytes `N3B` and 0 |
| 2 | format version = 1 |
| 2 | number of sections |

**Versions** (decision 85). A runtime reads every format version from 1.0's, 1, up to its own, and refuses a bundle
of another as unsupported (`N3_ERR_UNSUPPORTED`), not as damaged, so that a firmware can tell it needs another
runtime. The magic and the version keep their places in every version.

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
| 5 | POLICY |
| 6 | CALIBRATION |
| 7 | NOVELTY |
| 8 | PROJECTIONS |
| 9 | PEERS |
| 10 | ALARMS |
| 13 | RESOLVER |
| 14 | LEARNING |
| 15 | SAMPLER |
| 16 | DEVICE |
| 17 | ACT |
| 18 | REWARDS |
| 32-44 | PART 0 to 12 |

Inside a payload, arrays of int32 or int16 start at an offset that is a multiple of 4 or 2 from the start of the
payload; the layouts below include the padding that ensures it.

## 2. FRONT (tag 1)

The view's front (`front.md`): what it runs and what it declares, then its parameters (the blob).

| Size | Field |
| --- | --- |
| 2 | version of what it runs (uint16) |
| 1 | name length, 1-24 |
| 1 | reserved = 0 |
| 24 | name of what it runs (ASCII letters, digits and `-`), then zero bytes: `graph` for n³'s operations, or a core's |
| 32 | SHA-256 of the blob (`front.md`, 1) |
| 2 | input height (uint16, 1 or more) |
| 2 | input width (uint16, 1 or more) |
| 2 | input channels (uint16, 1 or more) |
| 1 | number of ports P, 1 or more |
| 1 | reserved = 0 |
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

Then the blob, which ends the payload: a graph's (`ops.md`, 4) or a core's (`front.md`, 8). A runtime refuses as
unsupported a bundle whose front runs neither n³'s operations, at the version it has, nor a core it was built with; and
as damaged one whose blob does not have its digest, or whose header differs from what the blob declares.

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

A port has 1 to 4 segments and at least 1 unit, and a view at most 1,024 over all its ports (`arithmetic.md`, 12; `N3_ERR_UNSUPPORTED`
beyond). A view with a port of more than 255 units, or whose ports message is longer than a radio frame's 250 bytes, is
read by its own device's readers only (`arithmetic.md`, 11 and 16h; decision 93); with a PEERS section it is refused
(`N3_ERR_BUNDLE`).
The format is version 1's: no field changes, and a runtime from before this rule refuses such a bundle whole.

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

## 6. POLICY (tag 5)

| Size | Field |
| --- | --- |
| 1 | sender id |
| 1 | sender type |
| 1 | heartbeat ticks |
| 1 | heartbeat period, tenths of a second |
| 4 | change threshold T (uint32) |
| 2 | front version |
| 2 | reserved = 0 |
| 2 | stuck ticks: identical input ticks that mean stuck; 0 = heartbeat ticks (`arithmetic.md`, section 12b) |
| 1 | rest low: the lowest input byte of the rest range |
| 1 | rest high: the highest; rest low > rest high = no rest range (written 255, 0) |

## 7. CALIBRATION (tag 6)

What the view publishes (`arithmetic.md`, section 7b); it derives its own table from it.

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

`1` count (2: the view's own side, then its partner's side), `3` reserved. Then per projection:

| Size | Field |
| --- | --- |
| 1 | dimensions k |
| 1 | shift (int8) |
| 2 | units d |
| 4 | mult (int32) |
| 2 × d, padded to 4 | mean (int16 each) |
| d × k, padded to 4 | matrix (int8), unit first: index = j × k + dimension |

## 10. PEERS (tag 9) *(experimental)*

Whom the view listens to: the RECEIVER layout with **0 classes** (a runtime rejects PEERS with classes: deciding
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

In a reader bundle, it makes the readout learn from corrections, or makes the reader act. The readout starts from
the RECEIVER section's.

| Size | Field |
| --- | --- |
| 1 | rebase shift r, 0-16: each feature standardised by its running statistics over about 2^r ticks; 0 = not rebased; for acts 1-16, the gate's window |
| 1 | kind: 0 = steps, one on each mistake, of a size it works out (`arithmetic.md`, 16e); 1 = examples, a refit from the statistics kept of them (16f); 2 = acts, an output that acts (16l) |
| 2 | step (uint16): for acts 1-256, the share of its error a target removes, in 1/256; otherwise 0 |
| 2 | confirm step (uint16): for steps 0-256, the share of its error a confirmation removes, in 1/256; otherwise 0 |
| 1 | moments H *(experimental)*: how many of its last ticks it keeps for corrections that come late (`arithmetic.md`, 16e), 0-255; 0 for acts |
| 1 | reserved = 0 |

A bundle with a shift above 16, a kind above 2, a step or confirm step outside its kind's range, moments for a reader that
acts, a reserved byte not 0,
a reader of steps of more than 4,096 features, or a reader of examples of more than 128 is refused; so is a reader
that acts with a shift of 0, without an ACT section, with other than one class or with more than 256 features, and an
ACT section in any other bundle.

## 16. SAMPLER (tag 15)

In a view bundle, the view's sampler for a scalar input (`arithmetic.md`, 16h): the front's input byte for each
reading of the input's range, so the view is described from the reading on. A view with a SAMPLER section has a front
whose input shape is 1 × 1 × 1.

| Size | Field |
| --- | --- |
| 4 | low: the reading the table starts at (int32) |
| 4 | n: the readings it covers, 1 to 65,536 (uint32) |
| n | the input byte of readings low to low + n − 1 |

Refused: n out of range, a payload of another length (n, padded to 4), or a SAMPLER in a view whose front's input
shape is not 1 × 1 × 1.

## 17. A device bundle: DEVICE (tag 16) and PART (tags 32 to 44)

A **device bundle** holds everything one device runs (`arithmetic.md`, 16h): a DEVICE section, and a PART section
per part, its payload a whole view or reader bundle, opened in place. PART k has tag 32 + k, for the k-th entry of
the parts table. Names are 1 to 31 bytes of text, then zero bytes to 32: the firmware finds inputs, outputs and
feedback by them.

| Size | Field |
| --- | --- |
| 1 | device id |
| 1 | parts P, 1 to 253 |
| 1 | inputs I, 1 to 255 |
| 1 | outputs O, 0 to 255 |
| 1 | feedback sources F, 0 to 255 |
| 1 | commissioning nights, 0 to 255: 0 = no health |
| 1 | mute: 0 none (health reports only), 1 at night, 2 within the day too (`arithmetic.md` 16g; decision 70) |
| 1 | reserved = 0 |
| 4 | tick length, microseconds (uint32, at least 1) |
| 4 | day: ticks from one night to the next (uint32, at least 2) |
| 4 × P | per part, in ascending sender id: kind (1 view, 2 reader), sender id, its input's index (a view) or its output's (a reader), reserved = 0 |
| 32 × I | the inputs' names |
| 8 × I | per input: its kind (1: 0 a reading, 1 a frame), the ticks it lets pass between two looks *(experimental)* (1: 0, it is looked at on every tick, to 255; `arithmetic.md` 16j), its height, width and channels (uint16 each: 1, 1, 1 for a reading) |
| 32 × O | the outputs' names, each output decided by exactly one reader |
| 36 × F | per feedback source: its name (32), the index of the output it corrects (1), what a press names (1: 0 for "wrong", c + 1 for the output's class c; 0 for a target or a side), its kind (1: 0 a press, 1 a target, 2 a side), how late it comes, in ticks (1: a press 0 to its output's reader's moments, section 15; otherwise 0) |

Refused: counts out of range; a mute above 2, or a mute without health; a part whose kind, input or output index is out
of range; sender ids not ascending, or equal to the device id; a name empty, longer than 31 bytes or not padded with
zeros; two inputs, outputs or feedback sources with one name; an output decided by no reader or by two; a source that
names a class its output's reader does not have, or says "wrong" to an output of more than two classes; a source's kind
above 2; a press on an output whose reader acts, a target or a side on one whose reader decides, a side on one whose ACT
section has no side step, a target or a side that names a class; a PART section missing, or one that is not a valid
bundle of its kind; a view without a SAMPLER section of a reading's input; an input's kind above 1, a reading of another
shape than 1 × 1 × 1, a frame with a side or its channels 0; a view of a frame with a SAMPLER section, or whose front's
input shape is not its frame's (decision 71). A view with a PEERS section on an input that is not looked at on every
tick is refused as `N3_ERR_UNSUPPORTED` (`arithmetic.md` 16j). Health on a view of more than 255 units, or on one whose
mates and relations send more than 3,060 units together, is refused too (`N3_ERR_UNSUPPORTED`; `arithmetic.md` 16g).

A reader's table, or a view's peer table, may name a sender that no part of the device has: a view of another device,
heard by message *(experimental; `arithmetic.md` 16h)*. Nothing else in the bundle says which.

## 18. ACT (tag 17) *(experimental)*

In the bundle of a reader that acts (LEARNING kind 2): the value it gives (`arithmetic.md`, 16l; decision 65).

| Size | Field |
| --- | --- |
| 4 | low: the least value (int32) |
| 4 | high: the largest value (int32) |
| 4 | safe: the value it gives when it hears nothing usable, and before it is taught (int32) |
| 4 | slew: the most the value moves in a tick (uint32); 0 = no limit |
| 4 | side step: how far a side, or a reward's verdict, moves the value on its recent inputs (uint32); 0 = it takes neither |

Refused: low not below high, or either beyond ±32,767; safe outside low to high; a slew or a side step above high −
low.

## 19. REWARDS (tag 18) *(experimental)*

In a device bundle whose project states rewards, and only there: what the device feels about its outputs, and, for one that acts, the
critic that judges it (`critics/reward.md`; `arithmetic.md`, 16h). A runtime that does not read it opens the rest.

| Size | Field |
| --- | --- |
| 1 | rewards W, 1 to 255 |
| 3 | reserved = 0 |

Then each reward:

| Size | Field |
| --- | --- |
| 32 | its name |
| 32 | its critic's name: `reward`, n³'s own, or that of a project's critic; for an output that decides `outcome`, which is no critic but the rule of `arithmetic.md`, 16n |
| 2 | the critic's version (uint16): 1 for n³'s own; of a project's, its C as it stood when it was built (`front.md`, 1) |
| 1 | the index of the output it judges |
| 1 | the readings it reads, R, 0 to 255 |
| 1 | its acts, K, 1 to 255; 0 for `outcome` |
| 3 | reserved = 0 |
| 4 | the settings' length L, a multiple of 4 (uint32) |
| R, padded with zeros to a multiple of 4 | the index of each input it reads, in the order its critic is told them |
| 32 × K | its acts' names |
| L | the critic's settings |

**The settings of n³'s own critic** (`critics/reward.md`, 3): the horizon S (1), the own effect (1: 1 declared, 2 learned),
reserved = 0 (2), and, when it is declared, a uint32 per act whose bit i says that the act changes reading i. Those of a
project's critic are what a core's are (`front.md`, 8), without what it takes and gives: what it keeps, then its settings.

**The settings of `outcome`**, version 1, which reads nothing and has no acts: the window L in ticks (uint32, 1 to 2^16), then, for each feedback source of its output,
in the DEVICE section's order, how much its word weighs (uint32, 1 to 1,023).

Refused: no reward; a name empty, too long or not padded with zeros; two rewards, or two acts of the device, with one name;
two rewards of one output; an output the device does not have, or whose ACT section has no side
step; `outcome` for an output that acts, or any other for one that decides; `outcome` with a reader that learns from examples, is rebased, has a confirm step, has one class or
reads more than 256 features, or with a window or a weight out of range; an input the device does not have, a frame's, or one read twice; no act, but for `outcome`; a reserved byte that is not 0; settings the
critic refuses. A critic the device does not have, by its name and version, is refused as unsupported
(`N3_ERR_UNSUPPORTED`).

## 20. Not yet in the format

The calibration to publish, liveness and link configuration (a receiver passes them in code for now),
a sampler for frames (`docs/architecture.md`, 14.4), provenance records.
