# n³ operations (OpsV1, OpsV2) and the graph front

Status: draft 2 (7 Dec 2026), decisions 50 and 71. A front composed in Python (`docs/architecture.md`, 14.4) is a
**graph**: a list of n³'s operations, each an integer rule below, applied in order to the input and to what earlier
operations gave. n³ traces the composition into the graph once, on the host; a runtime implements each operation once and
runs any graph, so a new front needs no C. In a bundle the graph and its constants are the front's blob, and its digest the
front's (`front.md`, 1; `bundle.md`, 2).

Everything a front declares follows from its graph: its input shape, its ports and their largest values, its scratch,
its state and its cost. Each value's range follows from its inputs' ranges, so every bound is checked when a bundle is
opened, before the first step, instead of on the units after it.

This document is normative for every runtime. Conventions are `arithmetic.md`'s.

## 1. Values

A graph has values numbered from 0. Value 0 is the **input**: the front's input bytes, of the input shape, each in 0
to 255. Value k (1 to N) is what operation k gives. Every value has:

- a **shape**: height, width and channels, each 1 to 65,535, its elements stored row by row with the channel index
  varying fastest (as the input, `arithmetic.md`, 1); a flat value is 1 × 1 × n;
- a **range** [lo, hi], two int32 that bound every element: the input's is [0, 255], an operation's follows from its
  inputs' by the operation's range rule (section 7);
- a **storage**, the smallest that holds its range, in this order: u8 for [0, 255], i8 for [−128, 127], u16 for
  [0, 65535], i16 for [−32768, 32767], i32 otherwise; one, one, two, two and four bytes per element.

An operation computes in integers wide enough for its stated intermediates; a graph in which a range or an
intermediate (section 7) leaves int32 is refused.

## 2. Scratch and state

**Scratch.** Values 1 to N live in the scratch: value k's bytes are its elements in its storage, little-endian,
starting at its **offset**, a multiple of 4. A value is **live** from its operation to the last operation that reads it,
or to the end of the step if a port reads it. The scratch bytes a graph declares are the largest offset plus bytes of
any value. Two values live at the same operation may not share a byte; nothing else constrains the offsets, which the
graph states (section 4). n³'s builder places each value, in order, at the lowest offset that keeps that rule (first
fit), so the same graph gets the same blob.

**State.** A graph with a stateful operation keeps a state between steps (`front.md`, 6): 4 bytes, `started` (int32, 0
or 1), then each stateful operation's state in order, at its **state offset**. A graph with none keeps no state.
**Start:** every byte 0. After every step `started` is 1.

## 3. What a graph declares

A front that runs a graph names `graph`, version 2 (`front.md`, 1). Its blob is section 4's. It declares:

| Declaration | From the graph |
| --- | --- |
| input shape | the header's |
| ports | port k + 1 for the graph's port k, in order; its units the value's elements, its largest value the value's hi |
| scratch bytes | section 2 |
| state bytes | 4 plus every stateful operation's state, or 0 if there is none |
| cost | the sum of the operations' costs (section 7) |

A port's value must have lo ≥ 0, hi ≥ 1 and at most 65,535 elements. A port's units are its value's elements in
storage order, as int32.

## 4. Its blob

All fields little-endian; every record and list ends on a multiple of 4 bytes, padded with zero bytes.

**Header** (12 bytes):

| Size | Field |
| --- | --- |
| 2 | the operation set it needs (uint16): 1 for OpsV1, 2 for OpsV2 |
| 2 | number of operations N, 1 to 65,535 |
| 2 | input height |
| 2 | input width |
| 2 | input channels |
| 1 | number of ports P, 1 to 4 |
| 1 | reserved = 0 |

**Operations**, N records in order. Each:

| Size | Field |
| --- | --- |
| 1 | operation code (section 7) |
| 1 | number of inputs |
| 1 | storage: 0 u8, 1 i8, 2 u16, 3 i16, 4 i32 |
| 1 | reserved = 0 |
| 2 | height |
| 2 | width |
| 2 | channels |
| 2 | reserved = 0 |
| 4 | attribute bytes A (uint32), a multiple of 4 |
| 4 | offset in the scratch (uint32) |
| 4 | state offset (uint32): 0 for an operation with no state |
| 4 | lo (int32) |
| 4 | hi (int32) |

then its inputs' value numbers (uint16 each, each below its own number), padded to 4, then its A attribute bytes.

**Ports**: P value numbers, uint16 each, padded to 4. The blob ends there.

Shape, storage, state offset, lo and hi are what the rules derive; the graph states them so that a runtime runs a step
from the blob alone, and a runtime checks each against its own derivation when it opens the blob.

## 5. What `open` checks

A runtime refuses a blob as malformed (`front.md`, 4: damaged) unless:

- its layout is section 4's, to the last byte, with reserved and padding bytes 0;
- it needs an operation set no higher than the runtime's (OpsV2: 2); a higher one is refused as unsupported;
- every operation code is in that set, with the number of inputs, attribute bytes and attributes its rule allows;
- every input numbers an earlier value, and every port a value 1 to N;
- each operation's shape, range, storage and state offset equal its rule's, and no range or intermediate leaves int32;
- every value fits the scratch it declares, offsets are multiples of 4, and no two values live at the same operation
  share a byte;
- every port's value has lo ≥ 0, hi ≥ 1 and at most 65,535 elements, and the cost fits a uint32.

## 6. A step

For input bytes of the input shape and the state before: each operation in order reads its inputs' elements and writes
its value's (stateful ones reading their state before and writing their state after, with `started` from the state
before); then each port's value is read out as its units; then `started` is 1 in the state after. Every element an
operation writes lies within its value's range, by the range rules, so a graph's units always lie within its ports'
declared ranges.

## 7. OpsV1 and OpsV2

Each operation: its code, inputs, attributes, the shape and range [lo, hi] of what it gives (from inputs a and b with
ranges [alo, ahi] and [blo, bhi]), the intermediates that must fit int32, its state, its cost, and its rule per element.

| Code | Operation | Inputs | Attributes (A bytes) |
| --- | --- | --- | --- |
| 1 | `scale` | 1 | bits, 0 to 30; 3 reserved (4) |
| 2 | `sub` | 2 | none (0) |
| 3 | `absdiff` | 2 | none (0) |
| 4 | `positive` | 1 | none (0) |
| 5 | `concat` | 2 to 255 | none (0) |
| 6 | `leaky` | 1 | shift, 0 to 30; start, 0 = the input, 1 = zero; 2 reserved (4) |
| 7 | `conv2d` | 1 | section 7.7 |
| 8 | `maxpool2` | 1 | none (0) |
| 9 | `sum_space` | 1 | none (0) |
| 10 | `avgpool2` | 1 | none (0); OpsV2 |
| 11 | `delay` | 1 | none (0); OpsV2 |
| 12 | `resample` | 1 | section 7.12; OpsV2 |

**7.1 `scale`**: `y = x × 2^bits`. Shape a's; range [alo × 2^bits, ahi × 2^bits]. Cost: its elements.

**7.2 `sub`**: `y = a − b`, a and b of one shape. Range [alo − bhi, ahi − blo]. Cost: its elements.

**7.3 `absdiff`**: `y = |a − b|`, a and b of one shape. Range [0, max(ahi − blo, bhi − alo)]. Cost: its elements.

**7.4 `positive`**: `y = max(0, x)`. Range [max(0, alo), max(0, ahi)]. Cost: its elements.

**7.5 `concat`**: every input's elements in storage order, the inputs in order: shape 1 × 1 × the sum of their
elements, at most 65,535. Range [the least lo, the greatest hi]. Cost: its elements.

**7.6 `leaky`**: a leaky integrator per element, at a time constant of 2^shift steps, that carries the remainder of
each step (decision 56). State: one int32 per element, c, the mean times 2^shift plus what the shift has not yet
paid out. Before the first step (`started` 0), c is the input's element times 2^shift (start 0) or 0 (start 1); then

```
c = c + (x − (c >> shift))          y = c >> shift
```

Shape a's. Range [alo, ahi] for start 0, [min(0, alo), max(0, ahi)] for start 1; call it [lo, hi]. State: c within
[lo × 2^shift, hi × 2^shift + 2^shift − 1]; a graph in which that leaves int32 is refused (for bytes in Q8, [0,
65,280], shifts up to 15). Intermediate: `x − (c >> shift)`, within [alo − hi, ahi − lo]. With c in its bound, y =
c >> shift is in [lo, hi], and the new c = y × (2^shift − 1) + (c − y × 2^shift) + x stays in its bound, since
0 ≤ c − y × 2^shift < 2^shift and x is in [lo, hi]. A step moves y towards x and never past it; a constant x is
reached exactly, from above as from below, in the same time. Cost: its elements.

**7.7 `conv2d`**: conv's convolution with fused ReLU (`fronts/conv.md`, 2) on any input: stride 1, SAME
padding, positions outside the input contributing 0, odd kernels. For output channel c at (y, x):

```
acc = bias[c] + Σ over (i, j, k) of x[y + i − ph][x + j − pw][k] × weight[c][i][j][k]
y   = clamp(mbqm(acc, multiplier[c], shift[c]), 0, 255)
```

with `ph = (kh − 1) / 2`, `pw = (kw − 1) / 2` and `mbqm` as `arithmetic.md`, 2. Attributes:

| Size | Field |
| --- | --- |
| 1 | kernel height kh (odd) |
| 1 | kernel width kw (odd) |
| 1 | output channels co, 1 or more |
| 1 | reserved = 0 |
| 4 × co | multiplier (int32 each, 0 or more) |
| 4 × co | bias (int32 each) |
| co, padded to 4 | shift (int8 each, −31 to 30) |
| co × kh × kw × ci, padded to 4 | weights (int8), channel c first: index = ((c × kh + i) × kw + j) × ci + k |

where ci is the input's channels. Shape: the input's height and width, co channels; range [0, 255]. Intermediate:
`acc × 2^max(shift[c], 0)`, for every channel within `(|bias[c]| + Σ |weight[c]| × max(|alo|, |ahi|)) ×
2^max(shift[c], 0)` (`mbqm`'s left shift). Cost: height × width × co × kh × kw
× ci. On input bytes this is conv's layer exactly: conv's input and activations, minus their zero point −128, are 0 to
255 (`conv.md`, 1).

**7.8 `maxpool2`**: 2 × 2 windows, stride 2, no padding (an odd trailing row or column is dropped): the largest of the
four. Shape: half the height and width, rounded down, each at least 1; range a's. Cost: its input's elements.

**7.9 `sum_space`**: per channel, the sum over space. Shape 1 × 1 × channels; range [h × w × alo, h × w × ahi] for
an input h × w. Cost: its input's elements.

**7.10 `avgpool2`**: 2 × 2 windows, stride 2, no padding (an odd trailing row or column is dropped), per channel: the
mean of the four, rounded half up, `y = (a + b + c + d + 2) >> 2`. Shape: half the height and width, rounded down,
each at least 1; range a's. Intermediate: the sum plus 2. Cost: its input's elements.

**7.11 `delay`**: the input as it was one step before: a frame difference is `sub(x, delay(x))`. State: one int32 per
element, the last input. On the first step (`started` 0) y is the input itself; then y is the state c, and the state
becomes the input. After n skipped ticks (`arithmetic.md`, 16j) the input is taken to have gone evenly from c to x, so that a
difference is still what one tick changed: `y = x − rdiv(x − c, n + 1)`, which for n = 0 is c. On the recorded streams of
16j that is nearer the true change of the last tick than the whole difference at every gap tried, from 1 tick to 4,096 (in
the median 0.83 to 0.31 of its error; less is better). Shape and range a's. Cost: its elements.

**7.12 `resample`**: each element a fixed weighted sum of the input's elements, then rounded down by a shift: a crop,
a mix of channels, a mean over a window, a sampling on any grid (a log-polar fovea, bilinear: four taps). For output
element e (in storage order) with taps k = 0 to K − 1:

```
acc = Σ over k of weight[e][k] × x[index[e][k]]          y = (acc + r) >> shift,   r = shift > 0 ? 2^(shift − 1) : 0
```

where `index` counts the input's elements in storage order. Attributes:

| Size | Field |
| --- | --- |
| 2 | height |
| 2 | width |
| 2 | channels |
| 1 | shift, 0 to 30 |
| 1 | reserved = 0 |
| 4 | taps K (uint32), 1 or more |
| 4 × E × K | index (uint32 each, below the input's elements), element first: entry e × K + k |
| 2 × E × K, padded to 4 | weight (int16 each), in the same order |

where E is height × width × channels. Shape: the one stated. Range: per element, acc lies within [Σ min(w × alo,
w × ahi), Σ max(w × alo, w × ahi)] over its taps; the range is the least of those lows and the greatest of those
highs, each plus r and shifted. Intermediate: per element, Σ |w| × max(|alo|, |ahi|) + r. A tap of weight 0 adds
nothing (a shorter element pads with them). Cost: E × K.

## 8. Versions

The operation set grows and never changes: a new operation, or a changed rule as a new operation, makes a new set
(OpsV2 holds OpsV1 and more), and a graph names the lowest set that holds its operations. A runtime states the
highest set it runs: OpsV2 today. The version of `graph` changes only when the blob's layout does: version 2 since
decision 71 (sides, channels, operations and concat to 65,535), which every runtime runs instead of version 1.

## 9. Host side: tracing a front

Not normative for runtimes. An intake's `runs(x, build)` (`deployment.md`, "Intakes") composes `n3e.ops` on the input
value `x` and returns its ports by name, in order. Each value carries, on the host, the real value of one of its units
(the input's is 1; `scale` divides it by 2^bits; `conv2d` is given its own; the others keep their input's, `resample`
too, as a crop or a mean whose weights add up to 2^shift does; and `sub` and `absdiff` take inputs with the same one).
A port's segments (`arithmetic.md`, 6) are its value's: one per value, and a `concat` joins its inputs' segments,
merging neighbours with the same real unit and the same largest value.
