# n³ integer arithmetic (v0, slice scope)

Status: draft 3 (27 Nov 2026). Sections 1–8: the vertical slice (input → front → ports → v0 codes → receiver →
decision). Sections 9–16: the view's own checks and its tick (milestone 4).
**Maturity** (19 Nov 2026, pre-alpha). **Stable**: needed by the first project (one board) and
checked on hardware; a change is recorded and regenerates the vectors in place. **Experimental**: network features
(several views or devices) and anything no project uses yet; it may change or go without notice. Experimental here: peer
deviation and cross-modal distance (section 12), mute and unmute (13), liveness (15) and the reader (16b, until the
first project uses it); everything else is stable.

Every rule here is normative: the Python reference (`python/n3e`), the C runtime and the Rust crate must give the
same integers for the same bundle and input. `spec/vectors/` holds the golden vectors that check it.

Conventions: integers are two's complement; `>>` on a signed value is an arithmetic shift (rounds toward −∞);
`clamp(x, lo, hi)` limits x to [lo, hi]; all multi-byte values in bundles and messages are little-endian.

A view's **front** turns its input into port units by a rule of its own (`front.md`), a graph's (`ops.md`) or a core's,
which is not in this document: n³'s rules start at the units. No float appears on a device anywhere in this document; floats
exist only in the host-side export (section 8).

## 1. The front's input

At each step a sensor delivers unsigned bytes in [0, 255], in the shape the front declares (height × width ×
channels, stored row by row with the channel index varying fastest): a reading sampled to one byte (16h), or a frame
of any shape its project states, as a camera's (decision 71). What the bytes mean is the deployment's
(`deployment.md`); how they become units is the front's.

## 2. Requantisation

`mbqm(x, m, s)` multiplies an int32 x by the real factor `m × 2^(s − 31)`, where m is an int32 in [2³⁰, 2³¹) and
s a signed shift in [−31, 30]:

```
left  = max(s, 0);  right = max(−s, 0)
a     = x × 2^left                                  (must fit int32; guaranteed by the export)
high  = (a × m + 2^30) >> 31                        (64-bit product; if a = m = −2^31 the result is 2^31 − 1)
mask  = 2^right − 1
rem   = high & mask
thr   = (mask >> 1) + (1 if high < 0 else 0)
mbqm  = (high >> right) + (1 if rem > thr else 0)
```

This is TFLite's `MultiplyByQuantizedMultiplier` with double rounding: `SaturatingRoundingDoublingHighMul`
(the `high` line; it rounds halves toward +∞), then `RoundingDivideByPOT` (the last four lines; it rounds halves
away from zero). Example: with the factor 0.5 (m = 2³⁰, s = 0), −1 gives 0 and −3 gives −1; with 0.25 (s = −1),
−2 gives −1.

## 3. The front's rule

The front's own (`front.md`, 1 and 3): a graph's operations (`ops.md`, 7), or a core's C. The fronts n³ ships have their
rules, as graphs, under `fronts/`. No rule below depends on what a view's front runs.

## 4. The front's units at the boundary

At every step n³ checks that each unit u lies in [0, largest] for its port (section 5). A step whose front breaks it
fails: the view's step returns an error and leaves the view's state as the tick found it (section 16), the front's
own state included (`front.md`, 6). A graph, whose ranges are checked when it opens, never breaks it.

## 5. Ports

A front **declares its ports** (`front.md`, 2): for each port, in ascending port id (`protocol.md`, 2), its units and
the largest value a unit can take, at most 2³¹ − 1. Everything after the front uses the units and nothing else of it:
the codes (6), the view's standardised message (9), the checks (12-13) and the messages. A bundle's
PORTS section lists the front's ports, with the same ids and units.

## 6. From a port value to its v0 code

A port is cut into segments of units that share one real scale; the front says which (for conv,
`fronts/conv.md`, 4). Each segment carries `mult` (uint16) and `shift` (1–31):

```
code = min(15, (u × mult + 2^(shift − 1)) >> shift)         (unsigned 32-bit arithmetic)
```

The export guarantees that `u_max × mult + 2^(shift − 1) < 2^32` for the segment's largest possible u.
A receiver reads a code as the real value `code × port_scale / 15`.

## 7. Receiver

Per sender, the receiver keeps a table with one `gain` (uint16) and one `offset` (int16) per unit, both in units
of 1/1024. The table holds the sender's published calibration.

```
z = clamp((code × gain + offset + 8) >> 4, −511, 511)       (int32; z is in units of 1/64 standard deviation)
```

Senders belong to groups. For each group and unit, with n = the number of that group's senders present:

```
feature = floor((2 × Σ z + n) / (2 × n))       if n > 0      (the mean, rounding half up)
feature = 0                                     if n = 0      (0 is the usual level)
```

The features of the groups are concatenated in group order. The readout is

```
logit[c] = bias[c] + Σ over features j of weight[j][c] × feature[j]          (int32; weights int8, bias int32)
decision = the lowest c with the largest logit
```

A runtime rejects a bundle in which a logit could leave int32: `|bias[c]| + features × 511 × 128 ≤ 2^31 − 1`.

## 7b. Published calibration and the sender table

A view publishes two bytes per unit, in message order (`protocol.md`, section 6; bundle section CALIBRATION):

- **mean** m: the unit's usual code in 1/16 of a code step;
- **spread** e: its spread in code steps on a log scale, `s = 2^((e − 128) / 16)` (16 steps per octave, 2⁻⁸ to 2⁸).

A receiver derives that sender's table from them. With `POW[b] = round(2^15 × 2^(b / 16))` for b = 0…15
(32768, 34219, 35734, 37316, 38968, 40693, 42495, 44376, 46341, 48393, 50535, 52773, 55109, 57549, 60097, 62757):

```
q = 128 − e;   a = floor(q / 16);   b = q − 16 × a                         (a in −8…8, b in 0…15)
g = POW[b] << (a − 5)                         if a ≥ 5
g = (POW[b] + 2^(4 − a)) >> (5 − a)           otherwise
gain   = min(g, 65535, floor(524295 / m))       (the last only for m > 0)  (= 1024 / s, saturated)
offset = −((gain × m + 8) >> 4)                                            (= −gain × m / 16, at least −32768)
```

The third bound keeps the offset within its int16 (decision 89). A unit whose usual code lies more than 32 of its
spreads above zero, as a steady sensor's does, is read as if its spread were 1/32 of its usual code: about 0 at its
usual code, and saturated once it moves by more than about a quarter of it. Every other unit is read as its spread says.

A view standardises its own codes with the same table (section 9). Every sender table in a bundle is derived this
way; bundles store the tables, not the calibrations, for the senders a receiver listens to. A **reader** derives its
tables from its views' bytes with each unit's spread byte raised to at least its view's median one (the lower of the
two middle ones of an even count): a unit quieter in the build's recordings than its view's typical unit is not turned
up beyond it (decision 94). A view's own table and the tables it holds for its peers and partner keep the published
bytes, so its alarms hear a unit that seldom moves as loudly as its spread says.

## 8. Export rules (host side)

These produce the integers above from float models. They are normative for the Python exporter (the bundle is the
contract with devices, but two exports of the same model must agree too).

- **The front's blob:** its graph (`ops.md`, 9; for conv, from the trained layers, `fronts/conv.md`, 5) or its core's data
  (`front.md`, 8), with the real value of one unit per segment.
- **Multiplier and shift** for a real factor r (for `mbqm`, section 2): `(f, e) = frexp(r)`,
  `m = floor(f × 2^31 + 0.5)`; if m = 2³¹ then m = 2³⁰ and e = e + 1; `shift = e`.
- **Port code** for a segment with real unit `scale_u` and clipping scale `port_scale`: the real factor is
  `r = scale_u × 15 / port_scale`; `shift` is the largest value in 1–31 for which `mult = round(r × 2^shift)`
  fits uint16 and the bound of section 6 holds.
- **Calibration** (on the integer pipeline's port values, in real units): `port_scale` = 99.9th percentile of the
  port's values; per unit `mean` and `std`; `spread = max(std, 0.01 × median(std))`.
- **Published calibration:** `m = clamp(round(16 × 15 × mean / port_scale), 0, 255)`;
  `e = clamp(round(128 + 16 × log2(15 × spread / port_scale)), 0, 255)`. Tables follow from section 7b.
- **Readout:** fitted in float on `feature / 64`; `scale = max|W| / 127`; `weight = round(W / scale)`;
  `bias = round(64 × b / scale)`.

`round` is to nearest, half away from zero, unless stated otherwise.

## 9. The view's own standardised message

A view derives its own table from the calibration it publishes (section 7b) and standardises its own codes with
the rule of section 7. Below, `z` is that vector, in 1/64 of a unit's spread.

## 11. Send policy

`T = round(θ² × units × 4096)` is exported (θ = 0.85 by default). At each tick:

```
first tick:                               send
D = Σ (z[j] − z_sent[j])²   (int32);     send if D > T
on send:                                  z_sent = z
```

A tick without a ports message is a silent tick; heartbeats are the device's (section 16c). The policy decides what the
radio carries; the readers of the view's own device read the view from the device's memory, not through it (section
16h).

**A view no radio frame carries** *(experimental; decision 93)*. A view **fits a frame** when each of its ports has at
most 255 units (`protocol.md`, 3, whose count is a byte) and its ports message is at most 250 bytes. One that does not
fit sends no ports message. Its policy runs all the same: when D > T, `z_sent = z` and novelty's alarm takes its value
(section 16, step 3), but nothing is transmitted, its sequence number and `messages sent` do not move, and the tick's
report says nothing was sent. Its card goes in the device's heartbeats as any view's. Whether a view fits follows from
its PORTS section alone; nothing in the bundle states it.

## 12. Novelty, peer deviation and cross-modal distance

All three are sums of squares of values in 1/64 units, as uint32.

**Novelty.** With the view's `mean` (int16 per unit) and `basis` (int8, k directions × units, in 1/127):

```
c[j] = z[j] − mean[j]
p[k] = (Σ over j of c[j] × basis[k][j] + 64) >> 7
r[j] = (Σ over k of p[k] × basis[k][j] + 64) >> 7
novelty = Σ over j of clamp(c[j] − r[j], −2047, 2047)²
```

It measures how far a message lies outside the k usual directions, so what it can tell depends on the view, and it is no answer to
"has this device been here before":

- **On a view of k units or fewer** (k = 10 as exported) every direction is usual. What is left is what rounding the basis to
  int8 leaves, which grows with the distance from the mean: a hint, not a measure. Such a view may miss what it never met.
- **A place between two the experience holds** may lie within the directions, and then reads as usual on any view.
- **It counts changes, not time** (section 16): a quiet view is long in calibrating, and a strange scene that stays, sending
  little, may never make the alarm's hold. Once active, the alarm waits for the view's next change to be let go.

**Peer deviation.** The view keeps the last ports message of each sender it listens to (its peers, group 0 of its
listening rule, section 7, and its partner): the first one per sender in a tick that the rule accepts and that fits
one radio frame (250 bytes), with the tick it was heard. Any other accepted message renews the tick: a device
heartbeat (kind 2, `protocol.md` section 5) for every sender it lists, a decision (kind 5) for its reader. A kept
message **expires** when its peer has not been heard for more than `2 × heartbeat_ticks` ticks (a live peer's device
sends at least a heartbeat every `heartbeat_ticks`).

Peer deviation takes a value **only on ticks where the view sends a ports message** (section 16, step 6), and only if
at least one kept message is from a peer that is neither muted nor expired. Then `feature` = the receiver rule over
those kept messages, and `deviation = min(D(z), D(z_prev))` with `D(y) = Σ over j of (y[j] − feature[j])²`, where
`z_prev` is the view's z of the tick before (on the first tick, `z_prev = z`). Otherwise there is no value.

Why: every view's alarm then takes one value per change of what it sees, the event rate the alarm rule was measured
at (E3, E7, E7b). Taking a value whenever a peer is heard let a faulty peer that sends on every tick feed the alarms
of its healthy peers far faster than its own, so the healthy ones fired first and were blamed. Views
do not share a clock, so a peer's message about a change may arrive in the tick of the view's own change or in the
next one: the kept message is simply the peer's latest, and comparing with the closer of the view's last two
messages keeps a late message from reading as a disagreement. A peer that really differs is far from both.

**Cross-modal distance.** A projection has `mean` (int16 per unit), `matrix` (int8, units × k), `mult` and `shift`:

```
v[k] = clamp(mbqm(Σ over j of (z[j] − mean[j]) × matrix[j][k], mult, shift), −8191, 8191)      (1/256 units)
```

The view projects its own z with its own projection, and its partner's z (group 1 of the listening rule, when
present) with the partner-side projection it keeps. `distance = min(E(z), E(z_prev))` with
`E(y) = Σ over k of (v_own(y)[k] − v_partner[k])²`; k ≤ 16, `z_prev` as for peer deviation.

Every `mean` lies within ±511 (the range of z), a projection's `shift` is at most 6 and its units at most 256, and a
view has at most **1,024 units**, so no sum above leaves int32 and novelty stays within uint32; a runtime rejects a
bundle that breaks any of them. The 1,024 is novelty's: its energy is at most 1,024 × 2047² = 4,290,774,016 < 2^32
(1,025 units is the last that holds), and its sum over 16 directions leaves int32 past 1,042. The send policy's D (11)
holds to 2,056. A view with peers or a partner (group 0 or 1 above) fits a frame, since a peer of its units has to.

Export: novelty `mean = round(64 × μ)`, `basis = round(127 × direction)`. Projection (CCA, 10 dimensions,
regularisation 1e-3 × mean variance, on standardised messages): `scale = max|P| / 127`, `matrix = round(P / scale)`,
`(mult, shift)` for the real factor `4 × scale`.

## 12b. Input check (a stuck sensor)

A working sensor always has noise, so its input never repeats exactly, except where the sensor rests: a
photoresistor in the dark reads a constant 0 for many minutes, healthy. Two parameters of the policy (`bundle.md`,
section 6) say so, from what the deployment states (`deployment.md`): `stuck_ticks`, how many identical ticks mean
stuck (0: `heartbeat_ticks`), and the rest range [`rest_low`, `rest_high`] of input bytes (none when
`rest_low` > `rest_high`). An input whose every byte lies in the rest range is resting and never counts as
repeating. At each tick, over the input bytes in their stored order (row by row, channels last):

```
h = 2166136261;  for each byte b: h = (h XOR b) × 16777619 mod 2^32         (FNV-1a, 32 bits)
resting = rest_low ≤ rest_high and rest_low ≤ b ≤ rest_high for every byte b
repeats = (t > 0 and h = h_prev and not resting) ? min(repeats + 1, 65535) : 0;  h_prev = h
stuck   = repeats ≥ (stuck_ticks > 0 ? stuck_ticks : heartbeat_ticks)
```

With the parameters unset (`stuck_ticks` 0, no rest range) this is the rule as it was before 21 Nov 2026.

`stuck` is the view card's flag bit 6 (`protocol.md`, section 5). A view whose input stays identical stops sending
ports messages and sends only heartbeats, so the flag shows in its first heartbeat after it gets stuck. Two
different inputs with the same h (about 1 in 4 × 10⁹) read as one unchanged tick.

## 13. The alarm rule

One state per score. Parameters: `shift`, `window` W (≤ 32), `hold`, `k_sd`, `calibrate` (defaults 20, 50, 3, 500).
For each new score value:

```
x   = min((score + 2^(shift − 1)) >> shift, 65535)         (shift = 0: x = min(score, 65535); 64-bit sum)
the window keeps the last W values of x; n = how many it holds; sum = their sum
run = sum × W / n                                           (integer division; the window scaled to full size)
```

While calibrating (the first `calibrate` values, unless levels were preset): `S1 += run`, `S2 += run²` (uint64).
When the last one is in: `usual = S1 / count`, `threshold = usual + k_sd × isqrt(S2 / count − usual²)`, where
isqrt is the integer square root. No alarm fires while calibrating.

Afterwards: `above = run > threshold`; `streak` counts consecutive values above; a value not above re-arms. The
alarm **fires** when it is armed and `streak ≥ hold`, and is then disarmed until re-armed. It is **active** from
firing until re-armed.

**Rebase** (when the score's reference group changes, as in quarantine): set `usual` and `threshold` (or start
calibrating again if none are known), empty the window, `streak = 0`, armed.

**Mute and unmute** (quarantine and the end of probation, decided above the view). The view leaves a muted sender out
of its listening, or takes it back. When the set of muted peers of its own kind changes, the peer-deviation alarm
rebases to the level for the new set: level 0 with every peer in, level i with only the i-th peer (in the bundle's
order) out, and calibration again otherwise or when no such level is known.

**Recalibrate** (calibration in place, at deployment): every alarm starts calibrating again on its next values, from
the view's own site (its speaker, lighting, noise), ignoring preset levels. Presets stay possible and are recorded
as such in the bundle (`bundle.md`, section 11: the number of preset levels).

**Health byte** (view card): `min(255, (run × 32 + usual / 2) / usual)`, 0 while calibrating: 32 means "as usual".

Note: the experiments let a streak begin during calibration; here it begins when calibration ends.

## 15. Liveness *(experimental)*

Time is in milliseconds, uint32, wrapping; `elapsed = now − last heard` in wrapping arithmetic. Any message from a
sender is an arrival; a device heartbeat is an arrival for the device and for every sender it lists, each with
its card's period (`protocol.md`, section 5). Per sender: `mean` (gap in 1/16 ms), `gaps` (count, at most 100), `period` (ms, from its
card: heartbeat period × 100; until its first card, the period the listener expects: its own device's heartbeat
period unless the deployment says otherwise, since a deployment normally shares one).

```
at an arrival after the first:  gap = min(elapsed, 2^27 − 1);  gaps = min(gaps + 1, 100)
                                mean = mean + (16 × gap − mean) / gaps        (division truncating toward zero)
base      = mean if gaps ≥ 10, else 16 × period;  never suspected while base = 0 or before the first arrival
suspected = elapsed × 4096 > 1957 × base                    (1957 / 256 = Φ × ln 10 with Φ = 3.32; 64-bit)
            and, when the period is known, elapsed > 3 × period      (the quiet limit)
```

Why the quiet limit: a sender that sends on change may stay silent for a whole heartbeat period while its scene is
still, and one heartbeat may be lost, so a silence within 3 periods says nothing about its health, however busy its
rhythm was before. Without it, a view whose scene changed every tick (a mean gap of 100 ms) was suspected 0.8 s into
a still scene, and its link read as down (held-out scenarios; decision 17). Detection takes at
least 3 periods (6 s with a heartbeat every 2 s).

Why an expected period before the first card: a view whose scene changes every tick never falls silent for a
heartbeat, so its card, and its period, may arrive only after its first still scene: too late for the quiet
limit. A listener that joins late misses earlier heartbeats too. The expected period covers both until the card.

The mean is exact for the first 100 gaps and then an exponential average with weight 1/100 (E2b used the last
100 gaps; this keeps the state at a few bytes per sender, as the brief asks. **Not yet compared on E2b's links.**)

**Link alarm** for a suspected sender: among the other senders of the same link with `elapsed ≤ 120,000`, count
the quiet ones: `elapsed > 3 × period` when their period is known, otherwise those that are suspected themselves.
It is a link alarm when there is at least one such sender and at least half of them are quiet.

Why not three mean gaps when the period is unknown: a view that sends on change has sent no heartbeat yet, and its
gaps between ports messages say nothing about its longest silence (the heartbeat period). Three mean gaps (about 2
s for a microphone between utterances) made one quiet neighbour of a dead view look like a link outage.

## 16. The view's tick

In this order: (1) The tick counter t (from 0) gives the trace id `t mod 65536`; uptime becomes t + 1. (2) Front (its
units checked, section 4; a front's state after the step kept only when they pass, `front.md`, 6), codes, z; the input
check (section 12b). (3) Novelty; its alarm takes the value **only on ticks where (5) sends a ports message** (the send
decision depends only on z and the policy's state, so it can be taken first). (4) Listening: the messages heard this
tick update the kept peer messages (section 12); peer deviation (on ticks with a ports message) and cross-modal
distance with their alarms, when they have a value. Muted (quarantined) senders are left out of both. (5) The send
policy: a ports message or nothing; the view's sequence number counts its transmissions (ports messages and
calibration fragments) and `messages sent` counts ports messages. The view card shows the state after (4); the device
carries it in its heartbeat (section 16c). (6) `z_prev = z`.

A view decides nothing and sends no heartbeat of its own: deciding is a reader's job (section 16b), keeping time
the device's (section 16c).

Why novelty only on transmissions: a scene lasts several ticks, so values taken every tick are near copies of each
other; the alarm would learn too small a spread and fire on ordinary scene changes. A ports message marks a real
change, so the values become close to independent, as the events the alarm rule was measured on (E3). Peer
deviation follows the same rule (section 12); cross-modal distance takes a value when the partner is heard.

**Maturity** (device calls, sections 16b to 16n). **Stable**: a device call a project depends on, marked `@stable` in
`n3.h`: it never changes its meaning, and a new need gets a new call. **Experimental**: a device call no project on
hardware depends on yet, marked `@experimental` in `n3.h`: it may change in any release and becomes stable once a
project depends on it. Experimental here: health (16g), with its project keys, its part of the local snapshot (16i) and
of the days it keeps (16k), and the calls that read its last night and window after a tick (16h); a reader that acts
(16l), with its target, side, taught and reference calls, the call that reads its last tick (16h) and the calls that set
its step's gains and read its last readout and deviation (16l); frame inputs, with the call that gives an input's kind
and shape (16h); the calls that give a view's codes and hand them to a reader (16h); what a device shows of its last tick (16m); rewards, of an
output that acts (`critics/reward.md`) or decides (16n), with the calls that tell a device what it did and felt; how an
echo fades over skipped ticks, and a sense's own pace (16j); and readers of examples (16f). No
experimental field sits inside a struct a stable call fills: the tick report (16h) holds stable fields only, and the
experimental parts of a tick are read through experimental calls of their own after it. Everything else in sections 16b
to 16n is stable.

## 16b. The reader

A **reader** decides one output: it listens to senders, pools their latest messages and reads them out. Readers of
one task settle among themselves which of them acts: the **resolver** role, set by the RESOLVER section. A reader is
a component of its own, with its own sender id and bundle (RECEIVER with C > 0 classes, and RESOLVER: `bundle.md`,
section 14), hosted by a device next to its views, or alone (a central receiver is a reader on a device with no
views). It does not perceive: it reads the codes of the device's own views, as it does any sender's, only sooner and on
every tick (sections 16c and 16h).

**State:** the last ports message kept from every sender of its table (as a view keeps its peers', section 12: the
first one per sender per tick that fits one radio frame and has that sender's units), the tick each sender was last
heard (any accepted message, a heartbeat for every sender it lists), the known readers of its task, the muted set,
the decision it last announced, whether it is active, its tick counter, sequence number and decisions sent.

**Its tick**, in this order: (1) the tick counter t gives the trace id `t mod 65536`; uptime becomes t + 1. (2) The
messages heard this tick update the kept messages and the ticks last heard. A view of the reader's own device is not
heard by message: its codes are read from the device's memory (section 16h), and it counts as heard this tick. A sender
becomes a **known reader** of the task when a decision message from it, or a heartbeat entry of sender type 5, carries a
reader card of the same task. (3) **The decision**: the receiver rule of section 7 over the codes of its own device's
views and the kept messages of other senders, those neither muted nor expired (not heard for more than `2 ×
heartbeat_ticks` ticks); `decision` = the lowest class with the largest logit, or 255 (none) when none qualifies. (4)
**Who acts**: the reader is **active** unless a known reader with a lower sender id was heard within `2 ×
heartbeat_ticks` ticks; otherwise it is on standby: it still decides, but sends nothing. So the lowest live id acts, a
standby takes over within `2 × heartbeat_ticks` of the active one falling silent, and two readers that cannot hear each
other (a network split) both act until they hear each other again, when the higher id steps back. (5) **Announcing**: an
active reader with a decision (not 255) sends a decision message (`protocol.md`, section 6) when the decision differs
from the one it last announced, or when it has just become active. It takes a sequence number and counts in `decisions
sent`.

Mute and unmute leave a sender out of the decision and take it back, as at a view (section 13). Calibration updates
are not applied by readers yet (section 17).

**In the report:** the decision (255 = none), the role (bit 0 active), the number of senders used, what was sent
(0 or kind 5), and the reader card after the tick.

## 16c. The device and its Rhythm Machine

A **device** is the hardware that runs n³: one radio, one clock, its actuators. It hosts views and readers (as many
as its memory and its tick hold, each with its own sender id from 1 to 254) and has a sender id of its own. Its **Rhythm Machine** is its sense of
time, with three sides:

- **the pacemaker**, its own rhythm: one tick for everything the device hosts, and the heartbeat;
- **listening**, other senders' rhythms: liveness (section 15), and which device each sender is on, learnt from the
  heartbeats;
- **entrainment**, synchronising with other rhythms: not specified yet (section 17).

**The device's tick**, in this order: (1) The tick counter t (from 0) gives the heartbeat's trace id `t mod 65536`. (2)
Every view, in ascending sender id, runs its tick (section 16) on its sensor's input and on what it heard: the radio
messages that arrived, and what the device sent the tick before: its other components' messages and its heartbeat (so a
reader keeps its own device's silent views fresh, as any listener does). (3) Every reader, in ascending sender id, runs
its tick (section 16b) on the same, and **reads the codes the device's views have this tick** from its memory (section
16h: a reader reads its own device's views without delay). (4) Transmissions, in this order: the views' messages, the
readers' decision messages, then the heartbeat if one is due.

**The heartbeat.** The Rhythm Machine keeps a silent count per hosted sender: 0 after a tick in which that sender
transmitted (a ports message, a calibration fragment or a decision), +1 after any other tick. A heartbeat is due when
any count reaches the device's `heartbeat ticks`, the smallest over its views' POLICY and its readers' RESOLVER
sections. It carries a card for every hosted sender in ascending sender id, each with the device's heartbeat period
(the one that goes with the smallest `heartbeat ticks`) in byte 12, and sets every silent count to 0. Past 13 senders it
goes in several frames (`protocol.md`, 5), all sent in that tick. The device's sequence number counts its heartbeats,
not their frames. With one view, this is the rule of a view that sends its own heartbeats: a
heartbeat after `heartbeat ticks` silent ticks.

Why one heartbeat per device: the views and readers of a device live and die together (one power supply, one
radio, one program), so one proof of life serves them all, and it costs one frame instead of one per sender. A
heartbeat also tells listeners which senders share a device: a correlated failure, as senders sharing a link are.

## 16d. Timing and ownership

**The tick length is the device's, from measurement.** A tick must fit its worst case: every hosted view's and
reader's tick, the night's work and the radio's. The tick length is therefore set per device from the worst-case tick measured on its board with its bundles,
with a margin, not taken as a constant; the application's reaction time then decides which fronts a board can run.
First measurement (ESP32-S3 at 240 MHz, portable kernels, the conv view of `view_v1`): 13.8 ms median per tick.

**Missed ticks (firm real time).** A tick that cannot start by its deadline is skipped, not queued: a late result is
worth nothing, and a queue would make every later tick late too. The device tells its Rhythm Machine how many ticks
it skipped (`missed`): the device's time advances by that many (16j), and every silent count too (so heartbeats stay
on time and listeners do not suspect the device). No sender ticks in a skipped tick. When a heartbeat becomes due this way, the device sends
it at its next tick. The count of missed ticks is to go on the wire with the format of the security step; until
then it is local (logs). A watchdog that resets a hung device belongs to the device, not to this spec.

**Ownership.** The runtime has no global state and allocates nothing; what it reads and what it changes are
separate:
- a **bundle**, and what is opened from it (view, reader, receiver), never changes after it is opened: any number
  of tasks or CPU cores may read it at once;
- a **state** (view, reader, liveness, Rhythm Machine) is changed by its functions and has **one owner at a time**,
  the task that calls them. Ownership may move from task to task between calls; two tasks never call into the same
  state at once. Calls on different states are independent.

Other tasks reach a state through its owner: by message (a new bundle), or by a
copy (a view card). An application that must share a state guards it itself (a mutex); the runtime takes no locks,
so a tick never waits for a task of lower priority. A Rust binding enforces the rule at compile time (a step takes
the state mutably; a state may move between threads but not be shared); in C it is a contract, which a port layer
may check (the owner task recorded, compared at each call, in debug builds).

**Feedback from other tasks** (decision 84). One part of a device's state is handed over rather than owned: what its
feedback calls give. A press, a reset or a forget of a source, a target or a side of a source, what was done of an act and
what was felt of a reward *(experimental)*, and a taught or a
reference of an output may come from any task or interrupt while the device ticks in another, provided each kind of
call for one source or output comes from one task or interrupt at a time (a button's presses from its interrupt and
the same source's resets from a task are two). Each kind of call for a source or output hands over through three
32-bit words: a count and the value the call carries, which its caller alone writes, and the count the tick last took,
which the tick alone writes. A press, a forget and a taught carry no value: the caller adds one to the count with a
release, and the tick reads it with an acquire and takes the call when it is not the count it last took. A reset (its
day), a target, a side and a reference (the input its look is at, 0 for every input) carry one: the caller makes the count odd, writes the value with a release and
makes the count even with a release; the tick reads the count and the value, each with an acquire, then the count
again, and takes the call only when both counts are equal, even and not the one it last took. What was done and felt adds up
in one word instead, so that none of it is lost: the caller adds to it with a release, the tick takes the difference to
what it took last, modulo 2^32, and an act done 255 times since that take is counted no further. So a call is taken by
the next tick to read its count, or by the one after when a call with a value lands while that tick reads it; none is
lost or taken twice, and a value is taken with the count its call gave. What 16h says of calls that pend still holds:
presses of one source between two ticks count once, and the last reset day, target, side and reference count. Every other call
on a device (opening it, the wiring, the tick, `hear`, `missed`, a snapshot and its load, and the reads after a tick)
is the ticking task's.

## 16e. A reader that learns from corrections: by steps

A reader whose bundle has a LEARNING section (`bundle.md`, 15) **learns**: its readout learns from corrections on its
mistakes (decision 26), in the way the section names. By **steps**, this section's, each correction moves the readout that is
there; from **examples** (16f) the reader keeps what each showed and refits from them all. Everything else is section 16b's.

**State**, besides 16b's: the weights W[j][c] and biases B[c] (int32), which start as the RECEIVER readout's
`weight × 2^14` and `bias × 2^14`, saturated to ±W_MAX; when rebased, a running mean m[j] and deviation d[j] per
feature (int32, in 1/256 of a z unit), each kept with r more bits as a[j] and e[j] (int64), and whether they have
started; the input x of its last decision, and that decision; and the count n of the lessons its readout holds (uint32): at
the start 1 when the bundle's readout has a weight or a bias that is not 0, and 0 when it is empty; then one more for each
mistake corrected.

```
W_MAX = 2^22;  T = 2^22 (the target logit);  X_BIAS = 64 (the bias's input: one standard deviation);  D_MIN = 4 × 256
```

**Its input**, each tick, from the features f of section 7 (z units, 1/64 of a standard deviation), before deciding:

```
not rebased (r = 0):   x[j] = f[j]
rebased:               F = f[j] × 256
                       first tick: a[j] = F × 2^r;  e[j] = 64 × 256 × 2^r
                       a[j] = a[j] + F − (a[j] >> r);              m[j] = a[j] >> r
                       e[j] = e[j] + |F − m[j]| − (e[j] >> r);     d[j] = e[j] >> r
                       x[j] = clamp(div((F − m[j]) × 64, max(d[j], D_MIN)), −511, 511)
```

`div` truncates toward zero, as C does. A reader with no qualifying kept message (decision 255) updates nothing.
m and d are running averages over about the last 2^r ticks, of the features and of how far they lie from m, each
kept with the r bits the shift would drop, as `leaky` keeps its integrator (`ops.md`, 7.6), so no rounding gathers
(decision 97): updated in 1/256 alone, as m + ((F − m) >> r), each tick rounded toward −∞, and the mean settled
about 2^(r − 1) below the features' own (half a deviation at r = 14), stopped short of a level it climbed to by up to
2^r, and the deviation likewise. With |F| ≤ 511 × 256 and r ≤ 16, |a| < 2^34 and 0 ≤ e < 2^35.

**Its decision** replaces 16b's step (3) readout: `logit[c] = B[c] + Σ over j of W[j][c] × x[j]` in
int64, and the decision is the lowest c with the largest logit.

**A correction** names the right class k for the reader's last decision; for a two-class output, "wrong" names the
other class. On a mistake, a decision neither k nor 255, it changes the readout by a step of its own size:

```
n    = min(n + 1, 2^32 − 1)
g    = max(0, the largest logit[c] of c ≠ k, less logit[k])           (int64: how far k is from being decided)
S    = Σ over j of x[j]² + X_BIAS²                                   (int64)
F    = Σ over the j left out of x[j]²; 0 when n = 1                   (left out: below)
q    = 256 + rdiv(256 × F, (n − 1) × S);  256 when F = 0
part = rdiv(q, n) when not rebased (r = 0);  isqrt((256 × q) / n) when rebased      (in 1/256; `isqrt` is 13's)
step = min(256, max(part, (256 × g) / (T + g) + 2))                    (in 1/256; `/` drops the fraction)
used = rdiv(step × (n − 1), n);  step when F = 0
D    = rdiv(256 × (step × F + used × (S − F)), step)                  (256 × S when F = 0)
s[j] = step for a j left out, used for any other
e[c] = T × [c = k] − logit[c]                                         (int64, for the last decision's x)
W[j][c] = sat(W[j][c] + rdiv(s[j] × x[j] × e[c], D))                  (sat: to ±W_MAX)
B[c]    = sat(B[c]    + rdiv(used × X_BIAS² × e[c], D))               (the bias: a weight on an input of X_BIAS)
```

`rdiv(n, d)` rounds half away from zero: `sign(n) × ((|n| + d / 2) / d)`. This is a normalised least-mean-squares step
that removes `step / 256` of the error on that moment (mistake-driven, as the perceptron; the readers of
serial-experiments `meaning`).

**The step's size** is n³'s, and no project states it. On a reader that starts empty the first correction removes the
whole error, the second half of its own, the n-th 1/n, so each lesson weighs in the readout as the ones before it and
the last does not undo them: under a step that stays large, a press near a border moves the border past everything else
that was taught. On a rebased reader the n-th removes 1/√n: what its inputs mean moves with its running statistics, so
an older lesson is partly about something else by now and weighs less than a new one, but still counts. And no step is
less than what it takes for the corrected moment to read its right class: a step s leaves k ahead of the others by
`s × T − (1 − s) × g`, above 0 once s > g / (T + g), and the 2 leaves room for the rounding of the weights. So a press turns
the answer at once, but where a weight is held at its bound, and what a person teaches after many lessons is still taken
up.

**A starting readout** counts as one lesson about the inputs it uses, so where a correction is about those the first shares with it (half the
error; 0.71 of it when rebased) and does not drop it. The inputs **left out**, those whose weights in the bundle's readout are all 0 while another weight or a bias
is not, have one lesson fewer: the idea says nothing of them. So a lesson moves each input by one over its own number of lessons, n or n − 1, and what a person
tells of something the idea does not speak of lands on what tells it apart, not on the idea (decision 114). The bias is never left out: 0 there puts the border at the usual, which is
something said. How sure it is, whoever writes it says by its size, place by place: a class ahead by T is
as sure as a lesson makes it, and a readout written smaller gives way sooner. So a guess, or a habit made to be taught
over, is written small, and what should hold until a person insists is written large.

**A confirmation** (decision 64) is a correction naming the class the last decision already was (not 255). It takes
the same change with the reader's confirm step (`bundle.md`, 15) in place of `step`, and with a confirm step of 0 it
changes nothing; it is no lesson on a mistake, and n stays. It moves every logit of the confirmed moment `confirm / 256` of the way to its target, so the
decision stays and its margin to the other classes grows, up to the target's.

**A correction that comes late** *(experimental)*. A person speaks about a second after what they speak of, when a touch
or a clap is already over, and the last decision is then about nothing. A source may say how late it comes, L ticks
(`bundle.md`, 17; 0: not late, the last decision, as above). Its correction is then about the moment that **stood out
most** among the last L ticks, the last one the reader ran included. The reader keeps **moments**, its last H ticks
(H ≥ L; `bundle.md`, 15): of each at which it decided, the input x and

```
S = Σ over j of x[j]² + X_BIAS²
```

The moment is the one of the largest S, the latest of equals, among the ticks t with t_last − L < t ≤ t_last, by the tick
counter, so skipped ticks count as time passed. Its x is the correction's, and its decision is the one the readout gives
at that x now, not the one it gave then: what an earlier word taught about the same moment counts, and "wrong" said twice
goes back. With no tick at which it decided among them, the correction changes nothing.

An input is how far each feature lies from its usual, so the largest S is the moment least like the usual. That is right for
what is brief in a world that is mostly as usual. It is wrong for what lasts: just after a lamp goes out, the moment that
stood out may be the light before, so the sources of such an output are not late. Of two things within L ticks, the word
goes to the one that stood out more. The moments are empty at the start and in no snapshot (16i).

**Bounds.** It reads at most 4,096 features (decision 78). With |x| ≤ 511 and |W| ≤ W_MAX, and a snapshot's B any int32
(16i), every logit and every e then stays below 2^43 in magnitude, S below 2^30, step × x × e below 2^60 and the bias's
step × X_BIAS² × e below 2^63, so every sum and product is int64. A bundle with more is refused.

**A reset** (decisions 45 and 52) forgets with a weight, not wholly: with `m`, a whole number of presses per day
(at least 1), passed by the project's firmware, about how many corrections a day it expects:

```
W[j][c] = rdiv(W[j][c], m)
B[c]    = rdiv(B[c], m)
n       = rdiv(n, m)
```

The rebase means and the last decision are untouched, so the next tick decides from the scaled readout at once.
On a reader that learns by a step, a reset changes no decision by itself (every logit scales alike): it makes the
presses that follow outweigh the past.

**A forget** (decision 55) goes back to the readout the bundle gave: W and B as at the start (16e, the fitted readout
scaled up and saturated, and n: 1, or 0 when it is empty), for a reader of either kind; the statistics of a reader of examples are emptied as at the start
(16f). The rebase means and the last decision are untouched. A reset keeps what was taught at a day's weight (the
studied default, `reteach`), a forget keeps nothing; a device may offer both.

**Not yet:** refusing a burst of presses.

## 16f. A reader that learns from examples: the readout refitted from kept statistics *(experimental)*

A reader whose LEARNING section names the kind **examples** (`bundle.md`, 15) takes no step on a correction (decision
44). It keeps statistics of the corrected moments, per class, and refits its readout from them at once and each night,
as a ridge on the classes' means (decision 36). Its input, decision and rebasing are section 16e's. It reads at most
128 features.

**Its statistics** (kept by a local snapshot, 16i; `deployment.md`: `kept_bytes`), for each class c, over
the rows u = [X_BIAS, x[0], …, x[F − 1]] (d = F + 1 entries, the bias input first):

```
n[c]      the count (uint32)                     0 at the start
s[c][i]   Σ u[i] over its rows (int64)           d entries
G[c][i][l] Σ u[i] × u[l] (int64)                 for i ≤ l: d (d + 1) / 2 entries
```

and the classes' **weighing**: *even* (every class with rows weighs the same) or *counted* (each weighs its count).
A reader starts even. **A reset** (decisions 45 and 52), with `m`, a whole number of presses per day (at least 1),
scales every class's statistics by 1/m (`n`, `s` and `G` by `rdiv(·, m)`), makes the weighing counted, and refits
at once; from then on every moment weighs one, so a day of presses outweighs the past as kept.

**A correction** naming class k, when the last decision was neither k nor 255, folds that decision's input into k's
statistics and refits; one that comes late, the moment's of 16e. A confirmation changes nothing: a reader of examples has no
confirm step (decision 64). A class at N_MAX = 2^31 − 1 rows folds no more (its statistics stay).

```
n[k] += 1;  s[k][i] += u[i];  G[k][i][l] += u[i] × u[l]
```

With |u[i]| ≤ 511, every product is below 2^18, so G stays below 2^49 and s below 2^40.

**The refit**, at each correction and each night. The classes **present** are those with n[c] > 0; with none, nothing
changes. Constants:

```
P = 104858          the ridge: 0.1 × 64^2 × 2^8 (α = 0.1 of one standard deviation squared, in A's units)
Q = 20              L's fraction bits
```

1. **Shares** (Q16): a[c] = 1 (even) or n[c] (counted) for each present class;
   `q[c] = rdiv(a[c] × 2^16, Σ a)`.
2. **The system**, A (d × d, symmetric) and b (d × classes), in 2^-8 of x's units squared and of x's units:

   ```
   A[i][l] = rdiv(Σ over present c of q[c] × rdiv(G[c][i][l] × 2^8, n[c]), 2^16)     for i ≤ l; A[l][i] = A[i][l]
   A[i][i] = A[i][i] + P                                                               for i ≥ 1 (not the bias)
   b[i][c] = rdiv(q[c] × rdiv(s[c][i] × 2^8, n[c]), 2^16)                              present c; 0 for the others
   ```

   Every mean is at most 511^2 × 2^8 < 2^26 (A) or 511 × 2^8 < 2^17 (b), and Σ q ≤ 2^16 + 128, so every sum is below
   2^43.
3. **Factor** A = L D L^T, the bias first, L unit lower triangular in Q20:

   ```
   for j = 0 … d − 1:
       v[k] = rdiv(L[j][k] × D[k], 2^Q)                                      k < j
       D[j] = A[j][j] − Σ over k < j of rdiv(L[j][k] × v[k], 2^Q)
       L[i][j] = rdiv((A[i][j] − Σ over k < j of rdiv(L[i][k] × v[k], 2^Q)) × 2^Q, D[j])     i > j
   ```

   With the bias as the first pivot, every later pivot is a weighted variance plus P: at least P, at most A's
   diagonal. So |L[i][0]| ≤ 511 / 64 and |L[i][j]| ≤ √((2^26 + P) / P) < 26 for j ≥ 1. The refit is **refused**,
   and the readout kept, if D[0] ≤ 0, any later D[j] < P / 2 or any |L| ≥ 2^25 (32 in Q20), or, in the solve below,
   any |z| or |w| reaches 2^36: it cannot happen within these bounds, and is checked all the same (statistics taken
   back after a restart, 16i, may lie within the bounds of each sum and still not be the sums of any rows).
4. **Solve** for each class c, the target T = 2^22 taken as 2^12 before the pivots and 2^10 at them (so every product
   stays below 2^55):

   ```
   z[i] = b[i][c] × 2^12 − Σ over k < i of rdiv(L[i][k] × z[k], 2^Q)
   y[i] = rdiv(z[i] × 2^10, D[i])
   w[i] = y[i] − Σ over k > i of rdiv(L[k][i] × w[k], 2^Q)                     i from d − 1 down to 0
   ```

   |z| ≤ 2^12 × √D[i] × 2^4 < 2^30, since b^T A^-1 b ≤ 2^8 (A holds each class's second moment).
5. **The readout**: `W[j][c] = sat(w[j + 1])` (to ±W_MAX) and `B[c] = w[0] × X_BIAS`; a bias beyond ±(2^31 − 1)
   refuses the refit, and the readout is kept, as at the bounds of step 3. A class not present reads a logit of 0. The
   feature weights are below 2^18 (w^T A w ≤ T^2 × 2^8 and the feature pivots are at least P); the bias, which cancels
   the features' means when they are not rebased, is below 2^31 for up to 128 features, so the refusal cannot happen
   on statistics of real rows.

**Mutes are taken up** (decision 38): a muted view is not read as silence. Every refit runs over the features of the
groups heard, those with a sender not muted (section 16b's muted set); for each feature i of a group whose every
sender is muted, A's row and column are 0 but for A[i][i] = P, and b[i][c] = 0. Its weights then come out exactly 0
and every other weight exactly as a refit without those features, since each term that meets them is 0. So the
night after a mute (or a correction before it) refits the reader without the muted views, and the night after an
unmute with them again. A row folded while a group is muted holds 0 for its features, the level section 7 reads
for a group nobody is present in.

**The night** refits the same way; it changes the readout only once what the reader hears has changed (a mute or an
unmute).

The refit is the ridge of `docs/decisions.md`, 36 and 44 (natural, there) in integers: on statistics of 17 to 128 features it
decides as the float ridge on 99.7-100 % of moments, logits within 0.5 % (the integer refit probe, serial-experiments
05). Its price: d^3 / 6 multiply-adds a refit (about 46,000 for 64 features), and for the kept statistics
classes × (d (d + 1) / 2 + d) int64 and a count (17.7 KB a class for 64 features).

## 16g. Health on the device: the nightly score, the report and the mute *(experimental)*

A device scores every view it hosts each night on the codes the view publishes (decision 34) and names a dead sensor
in its report. Where its project states `health.mute` (decision 70; `bundle.md` 17) it also mutes the sensor's views,
at night or within the day, and reinstates them when they score again; its readers take the mute up (16f, 16l).

**What is scored.** At each look at its input (16j: every tick, unless the input has a pace of its own), a view's z
codes (section 7 through its own table: |z| ≤ 511, 1/64 of a standard deviation; a code beyond it is refused with
nothing changed). A view's **mates** are the device's other views of the same input (a sensor); its **relations** are
the two views of other inputs with the lowest sender ids on the device (fewer when there are fewer). Its **others** are
its mates and relations, their codes concatenated in sender-id order: K units, as many as they send (the device's block
holds their sums, decision 71). A view health scores sends at most 255 units and reads at most 3,060 from its others (K
≤ 3060, what the bounds below are worked out for); a view beyond either is refused. Health runs on every view the device
hosts, however many (decision 80): what it holds per view grows with K²/2 + K × U, so with the views that share a
sensor.

**The day and its halves.** The day runs from one night to the next; it is D ticks long, a deployment's day (86,400 s)
over its tick unless set otherwise. A tick is in the **fit** half while its place in the day (16j) is below D / 2, and
in the **score** half after. A view's first look of the day, and one whose now says that ticks were skipped (16j), have
no previous code and are not counted; skipped ticks are not observed, and the day still ends at D.

**Running sums**, per view and half (int64; n at most 2^24 a half): the count n; for its own code y (U units) the sums Σ
y and Σ ‖y‖²; for its own code at the look before, p: Σ p, Σ p p^T and Σ p y^T; for the others' codes o, as they stand
on that tick: Σ o, Σ o o^T and Σ o y^T. Every product is below 2^18, every sum below 2^42 (Σ ‖y‖², over U units, below
2^50); a half at 2^24 ticks counts no more.

**R² of y from x** (x = p, or x = o) from the two halves' sums, in 2^-8 of z² (means of products) and 2^-8 of z (means),
each `rdiv(sum × 2^8, n)`; a half with fewer than N_MIN = 250 looks counted gives no score that night (the builder
refuses health for an input looked at fewer than 502 times a day: 250 in each half, and the day's first):

```
fit:    mx, my        the fit half's means of x and y
        A[k][l] = E_f[x_k x_l] − rdiv(mx_k × mx_l, 2^8) + R × [k = l]          R = 10486 (0.01 × 64^2 × 2^8)
        G[k][u] = E_f[x_k y_u] − rdiv(mx_k × my_u, 2^8)
        A = L D L^T (16f's factorisation, without a bias: refused at a pivot below R / 2 or at |L| ≥ 2^28)
        per u: z[i] = G[i][u] × 2^6 − Σ k < i rdiv(L[i][k] × z[k], 2^20);  w[i] = rdiv(z[i] × 2^10, D[i]);
               W[i][u] = w[i] − Σ k > i rdiv(L[k][i] × W[k][u], 2^20)                     (W in Q16)
        the solve is refused at |z| ≥ 2^34, at |W| ≥ 2^22 or at a u whose Σ i |W[i][u]| ≥ 2^28
score:  ex, ey        the score half's means of x and y
        H[k][l] = E_s[x_k x_l] − rdiv(mx_k × ex_l, 2^8) − rdiv(mx_l × ex_k, 2^8) + rdiv(mx_k × mx_l, 2^8)
        J[k][u] = E_s[x_k y_u] − rdiv(mx_k × ey_u, 2^8) − rdiv(my_u × ex_k, 2^8) + rdiv(mx_k × my_u, 2^8)
        Y = E_s[‖y‖²] − 2 Σ u rdiv(my_u × ey_u, 2^8) + Σ u rdiv(my_u^2, 2^8)                   (about the fit means)
        V[k][u] = Σ l rdiv(H[k][l] × W[l][u], 2^16)
        residual = Y − 2 Σ k,u rdiv(W[k][u] × J[k][u], 2^16) + Σ k,u rdiv(W[k][u] × V[k][u], 2^16)
        total = E_s[‖y‖²] − Σ u rdiv(ey_u^2, 2^8)                                              (about its own means)
r2 = 0 if total ≤ 0 (a view that says nothing is worth nothing), if the fit is refused or if residual ≥ total;
     2^16 if residual ≤ 0; else 2^16 − rdiv(residual × 2^16, total)
```

**Bounds**, for every U ≤ 255 and K ≤ 3060, in int64. |A| and |G| are below 2^27, |H| and |J| below 2^28 and total
below 2^34. A pivot is A's diagonal less a sum of squares, so at most that diagonal, and a row whose pivot passed has
the sum within it; with |L| < 2^28, Cauchy-Schwarz keeps what the factorisation divides by a pivot below 2^41. The
forward solve runs at 2^6 and the pivots take the other 2^10, so with |z| < 2^34 and |W| < 2^22 every product of the
solve is below 2^62. With Σ i |W[i][u]| < 2^28, |V| < 2^40, every W × V is below 2^62 and |residual| below 2^61. The
ratio scales only a residual below total, to less than 2^50. The solve's limits are checked, not assumed: in exact
arithmetic the ridge keeps |z| ≤ 2^32, |W| ≤ 511 / (2 × √(R / 2^8)) < 40 (the limit, 2^22 in Q16, is 64) and
Σ i |W[i][u]| ≤ √K × 40 (2213 at K = 3060; the limit is 4096), but the means are rounded. Nothing bounds the
residual by total: the score half may hold what the fit half never did.

**The worth** (Q16): `worth = rdiv(r2(p → y) × (2^16 − r2(o → y)), 2^16)`; a view with no others has r2(o → y) = 0:
it follows on from itself (inward), and says what the others cannot (between).

**The night**, in this order; views in sender-id order, inputs in the order of their lowest sender id. A view with
no score tonight is neither flagged nor reinstated, and its last scored night stays "the night before".

- **flagged**: a view not muted is flagged when its worth is 0, or below PRUNE = 3277 (0.05) this night and the night
  before; it is **damaged** when its inward R², r2(p → y), is below PRUNE too;
- **muted**: an input with two or more damaged flagged views is named in the report; on a device that mutes (`night` or
  `day`) all its views are muted, unless that would leave the device with none heard; a view flagged alone is
  reported, not muted;
- **reinstated**: a view muted before tonight scores on; a night it is not damaged and its worth is above 0 and at
  least half its baseline (2 × worth ≥ baseline; worth ≥ GROW = 6554, 0.1, while it has none) is a good night, and
  after two good nights running it is heard again;
- **commissioning**: the nights within the first `health.commissioning_s` record each view's worth; on the last of
  them its **baseline** becomes their lower median (the report of that night carries it);
- every reader the device hosts mutes and unmutes those of the senders it hears (16b), and then each reader of examples
  refits (16f), taking the night's mutes up.

**The report**, each night, per view: sender id, worth, r2(p → y), r2(o → y) (Q16), flagged, damaged, muted, and
**severity** = clamp(rdiv((baseline − worth) × 256, baseline), 0, 255) once a baseline is known (0 when the baseline
is 0); per input, whether it was named. Where it goes is the firmware's: its place on the wire is not yet specified.

**Within the day** (decisions 41 and 70), only on a device that mutes `day`. Each view also keeps a **window**: the
day's counted looks (those with a previous code) taken in runs of W = 250, the first 125 its fit half and the next 125
its score half, with sums as the day's halves. The views of one input are looked at together, so their windows close
together: when the 250th look is counted, each of them not muted is scored on it by the r2 and the worth above, the
window's halves in place of the day's (N_MIN is the day's; a window's halves are always scored). An input is **named in
the window** when two or more of its views score a worth of 0. An input named in this window and in its window before
it, of the same day, has all its views muted, unless that would leave the device with none heard; every reader that
hears them takes the mute up at once (16f, 16l). The window then starts again empty. The night drops an unfinished
window and forgets the window before; so does a restart, since a snapshot keeps no window (16i). A view muted within the
day is reinstated only by the night's rule, and the night's report marks it muted. **The window's report**, on the tick
a window closes: per input whose window closed, whether it was named and whether it was muted then. Why two windows: on
a still stretch a healthy camera's codes stay constant for half a lap, as a stuck camera's do, and one window names it
(decision 70).

Not yet: relations to views on other devices, wear's warning (decision 37), relevance and the classes redundant and
unrelated.

## 16h. The device loop

What a device does with its device bundle (`bundle.md`, 17), so that a firmware only wires: per input a **reading** (a
whole number) or a **frame** (bytes of the input's shape, as a camera's picture; decision 71), an **action** per output
(its decision, on a change; for an output that acts, its value every tick), and per feedback source a **press** ("the
last decision was wrong", or names a class), a **target** ("the value should be this now") or a **side** ("it erred
high", "it erred low"), as the DEVICE section says. With rewards *(experimental; `bundle.md`, 19)*, it also says what the
device **did** and what it **felt**. The device keeps its tick counter t, from 0, and per output the
decision last acted on.

**Sampling.** A view of a reading's input takes one byte, its SAMPLER table's entry for the reading, the reading
first clamped to the table's range: `table[min(max(reading, low), low + n − 1) − low]`. A view of a frame's input
takes the frame's bytes as they are, the front's input of the same shape.

**A tick**, in this order:

0. **The now**, from the Rhythm Machine (16j).
1. **The readings.** Every input is read once: a frame filled once, the same bytes for each of its views. An input with
   a pace of its own *(experimental; 16j)* is read on the ticks of its looks, and between them its reading is the last
   one.
2. **The rewards** *(experimental)*, in the REWARDS section's order. Each reward's critic (`critics/reward.md`) is told
   this tick's readings that it reads, in its order, each limited to ±(2^21 − 1); and, for each of its acts, how many
   times it was done since the last tick, at most 255, and the sign of the sum of the directions given with them; and
   the sum of what was felt since the last tick, limited to ±255; and the ticks skipped just before this one (16j). It
   judges: +1, its output erred high, −1, it erred low, 0, it does not say. A side that is not 0 is taken at once by the
   output's reader, as a side source's is in step 3. A reward for an output that decides has no critic: its reader takes
   what was done, what was felt (limited to ±255 a tick, as above) and what another class would have brought, and judges its open moments (16n).
3. **Presses.** Each feedback source pressed since the last tick, in the DEVICE section's order, corrects its
   output's reader: it names the source's class, or, for a source that names none, says "wrong" (16e; a reader
   of examples folds and refits, 16f), about the last decision, or, for a source that comes late, about what stood out most
   (16e). Presses of one source between two ticks count once.
   **Forgets and resets** likewise, per source in the same order: a forget pends and takes its reader back to its
   bundle's readout (16e's forget); a reset pends with a whole-number day weight and scales its reader to one day of
   presses (16e and 16f's reset); for one source, the forget first, then the reset, then the press. Which gesture
   asks for which is the firmware's. The tick's report says, per feedback source, which presses were taken and which
   changed the readout (a mistake, or a confirmation with a confirm step, 16e), and which forgets and resets were
   taken. An output with a reward takes its presses as 16n says.
   **Targets and sides** likewise, per source in the same order, to an output that acts (16l): the last target given
   since the last tick, and the last side; but the side of an output that a reward has just moved in step 2 is not taken,
   and goes. Then, per output that acts, a pending **taught** (it ends the teaching)
   and a pending **reference** (a copy's unit takes its own, 16l), each refused with nothing changed when
   16l refuses it. A forget or a reset for an output that acts is refused when it is called.
4. **The night,** when the tick's now says it is due (16j), so a night that skipped ticks passed over runs at the
   next tick: health's night (16g) when the device has health, the mutes and unmutes in every reader that hears
   those senders (a reader that acts takes a change up at once, 16l), then the nightly refit of every reader of examples
   (16f).
5. **The parts,** as 16c: every view whose input was read, in ascending sender id, on its sampled reading; health
   observes the code of each that ran (16g); every reader on what the device sent the tick before (other than itself)
   and its views' codes (below); the transmissions; the heartbeat when one is due.
6. **The actions**, in the DEVICE section's order. Each output whose reader decided (not 255) and whose decision
   differs from the one last acted on is acted on; each output that acts is acted on with its value, every tick.
   The action gets an `int32`: a class or a value.
7. t advances by one. Skipped ticks advance it as 16d says; presses, targets and sides wait for the next tick, and so does
   what was done and felt, which adds up. A critic starts again with the device: no snapshot keeps it.

A critic is told what the sensors read, whatever health mutes: a mute says which views a reader hears, and a critic hears
none.

**What a device's own readers read of its views** *(experimental; decision 93)*. A reader reads the views of its own
device from the device's memory, on every tick: for each such view its table names, the view's codes as the view's last
good tick left them (section 16, step 2), standardised by the reader's own table for it (section 7), exactly as if a
ports message of this tick had carried them. The quantisation is the message's: the same 4-bit codes, the same gain and
offset, the same z. A view that has not yet had a good tick gives nothing, as a sender not yet heard. A view read so is
never expired, and nothing of it is kept in the reader's memory; a muted one is left out (16b), and read again on the
tick its mute is lifted. Where sections 16b to 16l speak of a sender's qualifying kept message, a view read so and not
muted has one.

So what a reader reads of its own device does not depend on the send policy (11), on whether the view fits a radio
frame, on a mute that was lifted or on ticks that were skipped (16d): it is what the view senses now. The policy keeps
deciding what the radio carries, and what the device's other views and other devices hear is what was sent. A view's
ports message this tick, when there is one, goes to the radio and to the device's other views the tick after, and not to
its readers.

Why the memory and not a message: a message is what a radio frame can carry (250 bytes) and what a policy lets through,
and neither is a limit of a device that reads itself. Two rules that gave the readers messages the policy withheld
(decisions 83 and 91) mended the second and left the first.

A refused view or reader tick (16, 16b) sends nothing that tick, keeps its card as the state gives it, and leaves the
rest of the tick to run.

**The tick report** (`n3_device_tick`, sized) holds only stable fields: per feedback source the presses taken, which
of them changed a readout, and the resets and forgets taken; whether a night ran; each output's decision; each input's
reading; the counts, senders, per-part reports and tick statuses; and what the device sent (by slot, and in order, the
heartbeat's frames last). Its arrays lie in the device's block, each at the bundle's own count, and hold until the next
tick; per feedback source, what it gave is a byte of bits. A caller gives the report's size as compiled, as `openat2` takes its struct's size: a size below the
report's at 1.0 is refused (`N3_ERR_ARGUMENT`, nothing changed, no tick taken); a size from that up to this runtime's
gets the fields it covers, since a later release adds fields only at the end; a larger one gets every field this
runtime knows and zeros beyond. The per-part reports are frozen: the caller walks arrays of them, so a new fact
about a part goes in an array of the report's own, at its end. The list of
cores (`n3_cores_t`) is not sized: it is compiled with the runtime, from the same folder.

**Experimental reads of the last tick**, valid until the next tick, through calls of their own: the last night's
health report (16g), zero when no night ran at that tick or the device has no health; whether a window closed at
that tick and, if so, its report (16g), zero when none did; the acting bits, a byte per feedback source (target,
side) and per output (acts, taught, referenced, judged: a reward's verdict moved it), with each acting output's report
(16l), zero for outputs that decide; and what each reward's critic said, all of it for n³'s own and for a project's its side.
The device keeps the last
tick's experimental parts in its block until the next tick.

**Messages from other devices** *(experimental; decision 81)*. A reader's table, or a view's peer table, may name a
sender the device does not host: a view of another device of the project, where ids are unique. `n3_device_hear` takes
one radio message that such a device sent, and keeps it when a part here hears its sender: a view's codes under that
sender, a heartbeat frame under the first such sender it lists. A message kept under a sender replaces the one before,
so the last to arrive waits. The next tick's parts hear the kept messages beside what the device itself sent, by the
same rules (16, 16e), and the tick empties them. A message nobody here hears is ignored (`N3_ERR_IGNORED`: a hosted or
unnamed sender, another kind), a malformed one refused. Nothing more is n³'s: what is sent, to whom and when, what is
lost or late, and how two devices' ticks relate are the firmware's. When each tick's frames of one device arrive before
the other's tick, the other decides as the reference's `Device.finish(heard)`. So a far sender expires as any: kept for
2 × the reader's heartbeat ticks, counted in the reader's own, without being heard. Health scores the device's own
views and mutes no far sender. A reader that acts takes each group heard from another device as an input of its own
(16l).

A listener reads a sender's codes with the table its own bundle holds, and nothing in a message says which build the
sender is of: devices that hear each other are built from one project file and flashed together. Ids are a project's, so
two sets of one project within radio reach are told apart by the firmware's transport, not by n³.

**Where a bundle is refused** (decision 86). `n3_device_needs` and `n3_device_open` say where they stopped when they
refuse a bundle, in a refusal record the caller may give (or NULL), sized as the tick report is (its first field the
size as compiled; a size below the record's at 1.0 is refused, `N3_ERR_ARGUMENT`, with nothing done): what was being
checked, in the order checked: the call's own arguments (a NULL, the list of cores, a block too short or not aligned to
8), the bundle's head and its table of sections, the DEVICE section, a part (its row and its PART section), a reward (its
entry and its critic), the reader each output, each feedback source and each reward names, health's settings for the device's views, and the memory the parts need,
laid out; the part, by its row in the DEVICE section, while a part was checked, or the reward, by its place in the REWARDS
section; and the byte of the bundle where what
was checked starts: 0 for the call and the head, the DEVICE section's payload for that section, the wiring, health and
the memory, for a part its PART section's payload, or its row's byte when that section is missing, and for a reward its
entry. A call that
does not refuse writes "nothing" and no part. Both calls give the same record for the same bundle, since
`n3_device_open` checks what `n3_device_needs` checks first. So a firmware that cannot open a bundle can report which
part to look at, and the host's `n3 inspect` and `n3 check` say why in words; the field a check reads is not named.

## 16i. What a device keeps and copies: a snapshot

A device gives what it learnt as one format, the **snapshot**, for its firmware to keep and give back (decisions 67
and 69). It writes one in either of two scopes:

- **local**: what its readers learnt and the unit's own, its days and health's record (16k), for the firmware to
  keep (flash, NVS) and give back after a restart, so a reboot undoes neither the presses (decision 55) nor the nights
  (decision 60);
- **copy**: what its readers learnt alone, for another unit made like it (below, "A copy").

The bytes, little-endian:

| Bytes | Field |
| --- | --- |
| 4 | `n3sn` |
| 1 | version, 2 |
| 1 | the scope: 0 a copy, 1 local |
| 1 | the device's readers |
| 1 | the views health scores (0 without health) |
| 4 | the bundle's fingerprint: the first 4 bytes of the SHA-256 of the device bundle's bytes |
| 4 | the length of every byte before the digest |
| per reader, in the device's order | **its readout**: W (features × classes int32), B (classes int32), the rebase means m and deviations d (features int32 each), whether rebasing started (1 byte, then 3 bytes 0); a reader that acts in its place: the phase (0 teaching, 1 acting), whether the reference is set, whether a look runs, the input it looks at (0 every input, else one more than the first of the reader's groups that hear it) (1 byte each), W and W° (features int32 each), B and B° (int64 each), the reference's M and S (features int32 each) (16l). Then **its statistics**: a reader of examples, whether it is counted and its classes (1 byte each), d (uint16), then per class its count n (uint32), s (d int64) and G by its upper triangle row by row (d(d + 1) / 2 int64); a reader that acts, d (uint16), 2 bytes 0, its rows' count (uint32), s and the cross (d int64 each) and G (d(d + 1) / 2 int32, in the rows' unit, 16l); a reader of steps, the count n of its lessons (uint32; 16e), and, where its output has a reward (16n), then U (features × classes int32), A (classes int64), the usual q (features int32) and whether it has started (1 byte, then 3 bytes 0); its open moments are not kept, so what follows a restart judges nothing chosen before it |
| local only | the device's days (16k) |
| local only | per reader that acts, in the device's order, its unit's **own reference** (16l): whether it is set (1 byte, then 3 bytes 0), its mean M′ and deviation S′ (features int32 each) |
| 32 | the SHA-256 of every byte before it |

**Taking one back** (`n3_device_load`), on any device opened from the same bundle, whole or not at all: first that it
arrived whole, the same in every version (the magic, the version, the length it states and the digest keep their
places): the magic, its length and the length it states, the digest; then its version, every one from 1.0's, 2, up to
the device's own taken and another refused as unsupported (`N3_ERR_UNSUPPORTED`, decision 85); then the scope and the
zeros, the fingerprint of the bundle the device was opened from, its readers and health's views as this device has
them, each readout as 16e can give it (W within ±W_MAX, B any int32 as 16f's refit gives it, m within ±511 × 256, d
within 0 and 2 × 511 × 256, whether rebasing started 0 or 1; taken back, a[j] = m[j] × 2^r and e[j] = d[j] × 2^r, so
what lay below 1/256 of a z unit starts again from 0), each acting reader's block within 16l's bounds (a look's input 0, or, for a look that runs with the reference set,
one more than a group that is the first to hear its input), each
reader's statistics of its shape (its classes and d, a weighing even or counted) and within what folds, resets and
rows give: for each class, n ≤ N_MAX, |s[i]| ≤ 2^9 (n + 2), |G[i][l]| ≤ 2^18 (n + 2) and G[i][i] ≥ 0 (16f); the rows
within 16l's; and, local, the days as 16k checks them and each own reference's flag 0 or 1, its zeros, and its mean
and deviation within 16l's bounds. Otherwise it refuses it and nothing changes. (A fold keeps |s| ≤ 511 n and |G| ≤
511^2 n; a reset's rounding adds at most 2^9 and 2^18 a reset beyond them and divides what came before by m ≥ 2 (with
m = 1 it changes nothing), so the margin of two rows holds for any number of resets.) Taken, the readouts and
statistics replace the readers', and a local snapshot's days are taken as 16k says. A snapshot's digest says it
arrived whole, not who wrote it: a maker's signature comes with the bundle's, in the hardening phase.

**Where a snapshot is refused** (decision 86). `n3_device_load` says where it stopped in the record of 16h: the call's
own arguments (a device not open, a NULL); it did not arrive whole (its seal: the magic, the length it states, the
digest; give it again); its version is not read here; it is another bundle's (its fingerprint, checked first of the
head's fields); the rest of its head does not fit this device (the scope, the length it makes, the readers, health's
views); a reader's readout or statistics (the reader's part, by its row in the DEVICE section); or, local, the days or
the own references; with the byte of the snapshot where that starts: 0 for the call and the seal, else the version's,
the fingerprint's, the scope's, the reader's readout or the days.

**When to save** is the firmware's: a local snapshot after a press, a forget or a reset, after each night (the tick's
report says one ran, 16h), and every so often between, which bounds what a restart loses (16k): the presses and the
ticks since. A device opens with every reader as its bundle gives it and its statistics empty; what it learnt comes
back only by a snapshot.

**A copy** (decision 65) is what one device learnt, given to another device opened from the same bundle: a unit made
like it, as on a production line or a second robot of the same make. The device writes it when its firmware asks, the
firmware carries it over whatever link it has to whatever keeps it, and any number of devices of that bundle take it
back. It is checked against the bundle, never the board, so nothing in it names a unit, and its fields are written one
by one, so it moves between any two firmwares that run the bundle. Health's record and the device's time are not in
it: they are the unit's own (its sensors' nights, its place in the day), and a unit given a copy commissions its own
sensors. Nor is an acting reader's own reference. On a new unit the firmware then asks a reference of every output
that acts (16l), so that the unit reads its sensors on the scale the readouts were taught on and its gate measures
against itself and not the unit it was taught on. A copy goes on learning as any device does: what was taught travels,
and each unit adapts to its own body.

**A copy carried into a bundle that adds views** (decision 95), on the host, for a sensor fitted after a unit learnt:
n³'s builder takes a copy written by a device of the old bundle and gives one that a device of the new bundle takes.
The new bundle has the same outputs, each reader of the same kind, classes, LEARNING and ACT, hearing every view the
old one heard through the same sender table, and perhaps more views; a view is matched by the input it reads and by
its table, a view of another device by its table. Each old feature's values move to the feature's place in the new
reader. Each new feature starts at nothing: its weights (W, and W° for a reader that acts) and its entries in every
row and statistic 0 (s, G and the cross at its index, 16f and 16l); a reader that acts takes its teaching mean M = 0
and deviation `S = floor(16 × 2^((e − 128) / 16) × gain + 1/2)`, in 1/256 of a z unit, with e its view's published
spread byte and gain the reader's table for it (the spread at which the reader reads the build's recordings, 7b); a
rebased reader whose rebasing started takes the running mean 0 and the deviation S. The result carries the new
bundle's fingerprint. Until it learns, the device acts and decides as the old one did: a weight of 0 reads nothing, and
a refit over statistics with zeros at a feature gives every other weight as before (16f, mutes). A gate looks at the
new input as at every input (16l). Refused, with nothing written: a copy of another bundle than the old, a local
snapshot (its days and health's record are the old views'), an output added or taken away, a reader changed in
anything but the views it hears, an old view missing or read through another table, and a view added that the device
does not host (its calibration is not in the bundle).

## 16j. The device's time

The Rhythm Machine owns a device's logical time; no other part keeps a clock. The pacemaker in the port says when a
tick happens in real time (decision 22); the Rhythm Machine says what it is. It keeps the tick counter t (from 0,
skipped ticks included, wrapping at 2^32), the count of ticks skipped, the **place in the day** (from 0) with the
day's length D (none on a device without a day), and the nights run.

**A tick's now.** At each tick the Rhythm Machine hands every part one now, before anything runs:

- **the tick**: t;
- **the night**: due when the place in the day has reached D; the place then goes back by D and the nights run go up
  by one (a gap longer than a day gives one night a tick until the place is back below D);
- **the day**: the tick's place in the day, after the night;
- **the ticks skipped** just before this one: 0 when none was.

After the tick, t and the place advance by one. **Skipped ticks** (16d) advance t and the place by their number, and
the count skipped.

**The parts read the now.** A view's and a reader's tick (16, 16b) take t from it: the trace id is t mod 65536, the
card's uptime t + 1, and a sender heard at tick t is fresh while the tick is at most t + 2 × heartbeat ticks.
Health (16g) takes the place in the day for the halves and whether any tick was skipped. What a skipped tick
means is each rule's:

| Rule | Skipped ticks |
| --- | --- |
| freshness (16, 16b), uptime, trace ids | the time passed: they count |
| silent counts and heartbeats (16c) | they count, so a heartbeat due in the gap goes at the next tick |
| health's day (16g) | they did not happen: not observed, and the tick after them pairs with nothing; the day still ends at D |
| a view's stuck count (12b), alarm windows (12), every running mean (16e, 16l; `ops.md`, 7.6) | they did not happen: the counts are of ticks run |
| a late word's moments (16e) | the time passed: they count |
| what an intake's C keeps, the trace of 16l, a critic's marks and trace *(experimental)* | an echo fades over them (below) |

**Time nobody saw** *(experimental)*. Ticks are skipped because one overran, because a board slept, because a page stood still
between two tries. For what the device holds they are all one case, told by one number, how many, and what a gap does to a
thing follows from what the thing is:

| What the device holds | For example | In a gap |
| --- | --- | --- |
| **an echo** of what just happened | an intake's answer to a flash, the picture before this one, the moments a late word can be about (16e), the trace of an output that acts (16l), the marks a critic has of what the device did | it fades at its own pace, as it would have with nothing more to feed it |
| **what is usual**, gathered from what was seen | a `leaky` mean, a rebased reader's means, a gate's, a critic's, an alarm's levels, health's sums | nothing was seen, so nothing changes |
| **what was learnt** | a readout, its lessons and statistics, a reference, a critic's weights | it stays until it is taught otherwise |
| **a time to keep** | the heartbeat, the night, how old a message is | the clock went on, so it counts |

So a device that slept five seconds has calmed down, knows the room as it did, has kept its lessons, and is five seconds nearer
its night. The Rhythm Machine gives each part the number of ticks skipped just before this one; no part measures it.

**An echo fades** by the share q it keeps a tick, a fraction in 1/2^32 below one. After n skipped ticks, before the tick's own
step, each value v goes toward s, the value it started from:

```
F = 2^32;  p = q                                                   (uint64)
while n > 0:  if n is odd: F = (F × p) >> 32;   p = (p × p) >> 32;   n = n >> 1
v = s + sign(v − s) × ((|v − s| × F) >> 32)                        (the product whole, then shifted)
```

At most 32 rounds whatever the gap, and one product per value. With no skipped tick nothing here runs, and every bit is as it was.
An intake's own C says how fast each thing it keeps fades (`deployment.md`, "Intakes"; `front.md`, 6); the trace of 16l
has q = TRACE × 2^24; n³'s own `delay` takes the change to have come evenly (`ops.md`, 7.11).

**A word given before the gap ends is about what came before it**: the next tick takes it before anything else (16h, step 3), on the
moments and the trace as they were. After that tick a late word reaches back over the gap too, so past L ticks of it finds
only what came since. A page that stands still between two tries therefore says, just before it goes on, how many ticks it
stood, and needs nothing else.

**Why the usual does not fade.** On eleven recorded streams (a room's light over days, a micro:bit's ten sensors over a night), a
mean that went on after a gap was compared with one that started again from the next reading, both against the mean that
never slept. After a gap as long as its memory the one that went on was nearer on all eleven; after 8 memories on six; after 64 still
on five, by 1.5 to 4.7 times. A steady, noisy stream is better known by its old mean than by one new reading, however late, and n³
cannot tell such a stream from one that drifts. So a mean is knowledge, not an echo (decision 107).

**Why an echo does.** An escape reflex taught by a person's words, its clock stopped between meetings (12 lives, the median of the
words it took; fewer is better): 10 words when only the word's reach was cut, and 54 jumps at a meeting's first tick,
since its cells were still answering the last ball; 6 words and no such jump when they had calmed down.

What a firmware owes is the number. One that stood still and cannot know how long says its best guess: too small leaves echoes, too large
only ages what was heard and brings the night nearer.

**What was done and felt before the gap ends is about what came before it** too: a reward's critic judges it on its
marks as they were, takes no change in the readings over the gap for news of an act, and values what comes next by the
time that passed (`critics/reward.md`, 6, "After a gap"); then its marks and its trace fade. A project's own critic is
told how many ticks were skipped, and its class states how fast what it keeps fades (`critics/reward.md`, 11).

**A sense's own pace** *(experimental)*. A sensor may be slower than its device: a camera gives 25 pictures a second to
a device that ticks every 10 ms, a thermometer takes two seconds to measure again. Its project says how often it has
something new (`inputs.every_ms`, `deployment.md`), k ticks, 1 to 256. The device then **looks** at that input on one
tick in k:

- **When.** On the device's first tick, then k ticks after the look before, skipped ticks counted. A look that fell due
  while ticks were skipped comes at the next tick, as the heartbeat and the night do, and the one after it k ticks
  later: a device that wakes looks with every sense that is ready, and no sensor is asked again sooner than it can
  answer. `n3_device_will_read` says beforehand whether the next tick looks at an input, for a sensor whose measurement
  is started ahead of the tick that takes it.
- **On a look** the input is read, or its frame filled, and its views tick, each given a now of its own: the device's t,
  night and place in the day, and as the ticks skipped `max(0, rdiv(s, k) − 1)`, with s the ticks since the look before,
  skipped ones and this one counted.
- **On the other ticks** nobody asks it. Its reading is the last one read, for the report and for a critic; its views do
  not run: they send nothing, and keep their codes, their card and all they hold; and the readers read their codes, as
  they read every view's: as its last good tick left them (16h).

So whatever a view counts in ticks it counts in looks: its stuck count (12b), its alarms' windows and holds (12), its
means and its `delay`, how fast its echoes fade. The builder works each out for a tick of k device ticks, and an intake
is written, and tried, as for a device that ticks as often as its sensor has something new. What is the device's stays
in its ticks: the heartbeat, how fresh a message is, the night, a reader's means and moments. Health compares a view's
look with its look before (16g). With k = 1 nothing differs, bit for bit.

**What it is for.** A device of one pace takes the same picture k times. That is k times the work: the escape reflex
above, at a tick of 10 ms, with eyes that change every 40, computed 4.2 times as much as at a tick of 40; its eyes
looked at at their own pace, it jumped at the same moments in 31 meetings out of 31 and computed 1.2 times as much. And
it is false k − 1 times in k: a picture less the one before says that nothing moves; and health is told by a broken
sensor that it follows on from itself. In a small world of two sensors, the slower one broken so that it read at random,
health gave it a worth of 0.25, 0.56 and 0.64 when it was looked at 2, 4 and 5 times for each new reading, more than
while it was well (0.05 to 0.15), and never named it. Looked at only when it had something new it was worth 0.00, and
named, on the first night, every time. A view whose intake remembers ten looks still follows on from itself, whatever
its sensor does, and was worth about 0.5 there at any pace: only views that keep little of their own tell of such a
sensor (16g; decision 108).

The longest tick is one on which every sense is looked at, as the first is: that is the one a tick's length must hold
(16d).

Not yet: a view with a peer table on an input slower than the device, which would miss what its peers send between its
looks (refused, `N3_ERR_UNSUPPORTED`); and a step longer than a tick (17).

A view or reader on its own (a vector, a test) is given t by its caller, from 0 a tick. With no skipped tick, every
part's counts are the same as when each kept its own.

A restart keeps the place in the day and the nights run, with health's record of them (16k); t starts again from 0.

## 16k. The device's days, kept across restarts

A local snapshot (16i) carries the device's days: the place in the day and the nights run (16j), and what health has
learnt over those nights (16g). A restart then keeps the night where it was and health's commissioning, baselines and
mutes, instead of starting them again (decision 60). The section, little-endian, after the readers':

| Bytes | Field |
| --- | --- |
| 1 | the nights of commissioning (0 without health) |
| 3 | 0 |
| 4 | the place in the day, as the Rhythm Machine has it after the last tick |
| 4 | the nights run |
| per view health scores, in sender-id order | muted, good nights running, the last worth known, the baseline known, the worths commissioning recorded (1 byte each), 3 bytes 0, the last worth, the baseline (4 bytes each, Q16), then one worth per night of commissioning (4 bytes each), 0 past those recorded |

**Taking them back.** A device takes a local snapshot's days only when its nights of commissioning match its own and
every field lies within what 16g can give it: the four marks 0 or 1; good nights running 1 only on a muted view; worths and baselines 0 to 2^16,
and 0 when not known; the worths recorded at most the nights run and the nights of commissioning, the rest 0; a
baseline only once the nights run reach the nights of commissioning, and with worths recorded. Otherwise it refuses
the snapshot and nothing changes. Taking them back:

- sets the place in the day and the nights run, the Rhythm Machine's and health's;
- sets each view's record as the bytes give it;
- starts the day's sums empty, and the next tick pairs with nothing (as after a night): the ticks of the day before
  the restart are not observed (16j), and a night whose fit half then holds fewer than N_MIN ticks gives no score
  (16g);
- mutes, in every reader that hears it, each view the bytes say is muted, and unmutes the others.

What is not kept: t (a restart is a new life: t from 0, so uptime and trace ids start over), the silent counts and
sequence numbers, and the day's sums.

**What a restart loses**, then, is time: the ticks between the last save and the restart, and the time the device
was off. The night comes later by them, unless the firmware knows how long they were (a real clock) and tells the
device after taking the snapshot back, as skipped ticks (16d). A place of D or more (skipped ticks not followed by a
tick yet) is kept as it is: its night runs at the next tick, as 16j says. Saving a local snapshot after each night
and every so often between (16i) bounds how far a restart moves the night.

## 16l. A reader that acts *(experimental)*

A reader whose LEARNING section names the kind **acts** (`bundle.md`, 15) drives an output that acts (decision 65):
its action changes what its own views sense next, as a robot's steering does. It gives a whole value every tick
within its ACT section's range (`bundle.md`, 18), starts by being taught (a person drives), and then acts its
readout, learning at once from targets and sides, rebased only behind the gate (decision 40). Its RECEIVER has one
class and an empty readout; who it hears, its mutes, the known readers and who acts are 16b's. It reads at most 512
features (an arithmetic bound: a step's product for the bias, below, stays under 2^63 at 512 and not at 1,024; decision 71).

```
V = 2^8          the readout's fraction: a value in 1/256 of the output's unit
W_MAX = 2^24;  B_MAX = 2^40;  X_BIAS = 64 (16e's)
P_A = 1049       the ridge: 0.001 × 64^2 × 2^8 (α = 0.001 of one standard deviation squared, in A's units; decision 77)
N_A = 2^24       the rows it keeps at most, and the ticks a reference sums at most
R = 8000         the rows whose G is kept exactly, at a unit of 1; a unit of 2^E serves R × 2^E
BAR = 154        the gate: 0.6 of the reference's deviation, in 1/256
S_MIN = 4 × 256  the least deviation divided by (16e's D_MIN)
TRACE = 230      the side's trace keeps 230/256 of itself a tick
```

**State**, besides 16b's: the **phase**, teaching or acting, and whether a look runs and at which input; the readout W[j]
(int32) and B (int64), and W°[j], B°, the readout as last refitted (what was learnt at once since is W − W°); the
teaching's **rows** (kept by a local snapshot, as the examples' statistics, 16f and 16i): over u = [X_BIAS, x[0], …, x[F − 1]] (d = F + 1)
and a target t, the count n (uint32), s[i] = Σ u[i] and c[i] = Σ u[i] × t (int64), and G[i][l] = Σ u[i] × u[l] for
i ≤ l (int32, in the rows' unit, below); the **gate**: per feature a running mean m[j] (int32, kept with r more bits as a[j], int64, as 16e's) and
square v[j] (int64), the ticks since they started,
and whether it is open; the **reference**, per feature a mean M[j] and deviation S[j] (int32), and whether it is set;
the unit's **own reference**, a mean M′[j] and deviation S′[j] (int32), and whether it is set; a reference's sums, per feature Σ f and Σ f² (int64), and their ticks; the **trace** τ[j] (int32); the last tick's
input x, its deviation δ (int16) and whether it was usable; the last target given; the value last acted, a; the
**gains** of the step, γ[0] the bias's and γ[j + 1] feature j's (uint16, 0 to 256), 256 each at the start, which the
firmware sets and no snapshot keeps.

**A usable tick** is one with a qualifying kept message (16b's step 3; with none, 16b's decision is 255): a tick on
which every group it hears is muted or expired is not. On a tick that is not, nothing below updates, and the reader
acts its safe value (below).

**Its input**, each usable tick, from the features f of section 7 (z units, |f| ≤ 511), with F = f × 256:

```
running:     first tick: a[j] = F × 2^r;  v[j] = 0
             a[j] = a[j] + F − (a[j] >> r);  m[j] = a[j] >> r             (int64, 16e's mean)
             v[j] = v[j] + (((F − m[j])² − v[j]) >> r)                    (int64; with the new m)
closed:      x[j] = f[j]                                                  no own reference
             x[j] = clamp(rdiv(M[j] + d, 256), −511, 511)                 own reference set:
                    d = F − M′[j]                                         when S[j] < S_MIN or S′[j] < S_MIN
                    d = div((F − M′[j]) × S[j], S′[j])                    otherwise
open:        x[j] = clamp(rdiv(M[j] + div((F − m[j]) × S[j], max(isqrt(v[j]), S_MIN)), 256), −511, 511)
```

`>>` is the arithmetic shift (16e's), isqrt the integer square root (13), r the LEARNING section's shift. The mean
keeps its r more bits for 16e's reason (decision 97); the square needs none: what its rounding drops, under 2^r in
(1/256 z)², moves its root by less than 2^r / (2 × S_MIN), an eighth of a z unit at r = 16, where the mean in 1/256
alone lost about 128. Open, each
feature is standardised by its running statistics and put back on the reference's scale, which the readout was taught
on (decision 40). Closed with an own reference, it is standardised by what this unit saw when it looked, so a unit whose
sensors read higher or wider than the taught one's is read as that one would have (decision 76); a feature that hardly
moved in either has no spread to scale by, and is only shifted. Every product is below 2^37.

**Its deviation**, each usable tick, after its input: how far each feature is from its teaching mean, in whole z
units (decision 73):

```
μ[j] = rdiv(M[j], 256) while the reference is set, else 0                  (the teaching means)
δ[j] = x[j] − μ[j]
δ[j] = 0               for a feature of a group with no qualifying kept message (16b): it reads 0
```

so |δ| ≤ 1022. The steps below move the readout on δ, not on x: a feature that hardly varied in teaching has δ near
0 however large its mean, and takes nearly nothing of a step.

**The gate** is looked at every G = 2^max(r − 3, 0) ticks once the running statistics have run 2^r ticks, while the
reference is set and no look runs; otherwise it is closed. It measures this unit against N and T, the own reference's
M′ and S′ when set, else M and S. Looked at, with `shift[j] = div(|m[j] − N[j]| × 256, max(T[j], S_MIN))`, it is open when every **input** the reader hears (its groups' inputs, as the device's parts
table gives them; a sender not on the device is an input of its own) has `Σ shift[j] > BAR × K` over its K features:
every sensor's codes have moved together from the reference by more than 0.6 of its deviation (a dimmed world moves
them all; a broken sensor moves one; the output's own errors move none much).

**The value**, each tick, after its input:

```
y      = B + Σ over j of W[j] × x[j]                                       (int64, |y| < 2^40 + 2^42)
asked  = teaching:       the last target given (the safe value before any)
         acting, usable: clamp(rdiv(y, V), low, high)
         acting, not usable: the safe value
a      = clamp(asked, a − slew, a + slew) when slew > 0, else asked        (a starts at the safe value)
```

So a reader that hears nothing usable moves to its safe value within its slew (decision 65), and the output's
callback gets a, an `int32`, every tick.

**The trace**, each usable tick while acting, after the value: `τ[j] = rdiv(τ[j] × TRACE, 256) + δ[j]`, so |τ| <
2^14. It starts at 0 when acting starts and when a look ends, and fades over skipped ticks first (16j).

**A target** t (a whole number within the range) says "the value should be t now". It is for the input of the value
last acted: the last tick's x, as a press is for the last decision. If that tick was usable, a reader that is teaching
keeps the row (at N_A rows it keeps no more), and one that acts takes a step at once (decision 39, 16e's step on one
output):

```
teaching:  n += 1;  s[i] += u[i];  c[i] += u[i] × t;  G[i][l] as "The rows' unit" says
acting:
S = Σ over j of δ[j]² + X_BIAS²                                            (the last tick's δ; int64, < 2^29)
e = t × V − (B + Σ over j of W[j] × x[j])                                 (the last tick's x, |e| < 2^43)
s[i] = rdiv(step × γ[i], 256)                                              (the step input i takes, in 1/256; input 0 the bias)
W[j] = sat(W[j] + rdiv(s[j + 1] × δ[j] × e, 256 × S))                      (sat: to ±W_MAX)
B    = sat(B − Σ over j of ΔW[j] × μ[j] + rdiv(s[0] × X_BIAS² × e, 256 × S))   (sat: to ±B_MAX)
```

With the gains all 256, as they start, every s[i] is the step and the rule is the one this section had before gains,
bit for bit.

ΔW[j] is what the line above changed W[j] by, after saturation. The step is 16e's on the moment's deviation, the bias an
input of X_BIAS beside it: what the step adds to the weights it takes from the bias at the teaching means, so the value
changes by about Σ ΔW[j] × δ[j] plus the bias's own share, X_BIAS² / S of the step, and a moment at the means changes by
that share alone. With a step of 256 the moment reads t at once, as before. The largest product is the bias's, s[0] ×
X_BIAS² × e < 2^20 × (2^40 + 2^42 + 2^23), below 1.26 × 2^62. A target taken
while acting is not a row: the refit below keeps what was learnt at once, so its row would count it twice (decision 98).

**The rows' unit.** G is most of what a reader that acts keeps, a number for every pair of features, so it is kept in 32
bits, in a unit that grows with the rows. What it stands for is G × 2^E, with E the least whole number from 0 for which
n ≤ R × 2^E, so E follows from n and is not kept. With n the count a row makes:

```
when E(n) = E(n − 1) + 1:   G[i][l] = rdiv(G[i][l], 2)                       every pair, before the row
o = (n × 2654435761 mod 2^32) >> (32 − E)                                    o = 0 at E = 0
G[i][l] += (u[i] × u[l] + o) >> E
```

Up to 8,000 rows (13 minutes of them at 10 a second) G is the exact sum. Past them each product is rounded, down or up by
the offset o, which walks evenly over 0 … 2^E − 1 (the golden ratio's sequence, so no regular movement keeps step with
it): a product that never changes is still summed right, where rounding to the nearest would err the same way on every
row, by up to half a unit, and read a product below that as nothing. On 81,000 rows of a walker's senses no pair's mean
is off by more than 0.04 in x's units squared, where the ridge P_A is 4.1. After N_A rows, E = 12.

With |u| ≤ 511, |G| × 2^E ≤ (511² + 2^E − 1) × n, halving included, so |G| < 2^31 at every n up to N_A.

**The step's gains** *(experimental)*. How much of the step each input takes is the firmware's to say (decision 82):
n³ states no rule for it, and the rules that choose it (a step that follows the squared error, one per feature learnt
from the errors) are tried outside n³ before any becomes a rule here. A gain of 256 takes the step whole, 128 half, and
0 leaves that input out; the sum S stays what it was, so a gain never raises a step, and with every gain the same the
whole correction is that share of the one the step would make (a gain of 128 on all of them is a step of half the
size). It is the firmware's to keep the sum of what it lets through below 1, as the whole step does. A gain is set by
`n3_acting_gains` (the bias's, then each feature's: one more than the reader's features), which refuses with nothing
changed another count and a gain above 256; the gains stay until set again and are not part of any snapshot (a loaded
device takes whole steps until its firmware sets them). To choose them the firmware reads, after a tick,
`n3_acting_input`: the readout y = B + Σ W[j] × x[j] before the range and the slew (what the next target is measured
against) and each feature's deviation δ[j], when the tick was usable. A device has the same two calls by the output's
name (`n3_device_gains`, `n3_device_acting_input`); a gain set between two ticks is the one the target pending for the
next tick is taken with (16h).

**A side** says which way the output erred: +1 too high, −1 too low (a line sensor's side, a bumper's, decision 39).
While acting, with the trace up to the last tick, it moves the output on its recent inputs the other way by the ACT
section's side step σ (in the output's units); while teaching it changes nothing.

```
S = Σ over j of τ[j]² + X_BIAS²                                            (int64, < 2^37)
e = −side × σ × V
W[j] = sat(W[j] + rdiv(τ[j] × e, S));  B = sat(B − Σ over j of ΔW[j] × μ[j] + rdiv(X_BIAS² × e, S))
```

with ΔW and μ as for a target, so a side, as a target, moves the output on the recent
deviations from the teaching means and the bias by its own share.

**Taught** (a device call, the maintainer's choice: decision 65) ends the teaching: refused while acting, with no rows
(n = 0) or when the refit is refused, and then nothing changes. It refits (below), sets W° and B° to the readout,
takes the reference from the sums of the teaching's usable ticks (k of them; with none, the reference is not set and
the gate stays closed), and starts acting:

```
M[j] = rdiv(Σ f × 256, k);  S[j] = isqrt(max(rdiv(Σ f² × 2^16, k) − M[j]², 0))
```

**A reference** (a device call, while acting) is for a copy of a taught device's bytes put to work on another unit of
the same bundle (decisions 65 and 76): the unit looks at its own sensors and takes its own reference. The gate closes,
the own reference is dropped, the sums empty, and for the next L = 2^max(r − 2, 0) ticks run, a quarter of the gate's
window, every usable tick adds to them; then M′ and S′ are taken from them as M and S are at taught, unless no tick was
usable, which leaves it unset. M and S stay, and travel on in the next copy. A reader whose reference is not set has
nothing to read on: what the look saw becomes its M and S instead. The look takes no correction from the unit's drive,
so it should be asked where the unit will work and in its usual conditions: what it sees is what it will take for
normal.

**A reference for one input** (a device call, while acting, with the reference set; decision 96) is for a sensor
replaced on a unit: the look above at that input alone, of the same length. Only the features of the groups that hear
the input are summed, and at the end they take M′ and S′ from the sums; while it runs they read on the teaching's
reference, as during any look (M′ = M and S′ = S, so x = f), and if no tick was usable they stay so. Every other feature
keeps its own reference, or, where none was set, takes the teaching's, which reads it as before; the own reference is
then set. The gate closes while it looks, as for any look. A reference while a look runs starts the new look in its
place, whatever input either names, so one look names one input: for several, look at each in turn, or at every input
with the reference above. Refused, the look not begun: an input the reader does not hear, and a reader whose reference
is not set (there is nothing to read the other inputs on). On the reader alone, an input is named by a group that
hears it.

**The refit**, at taught and, while acting, whenever the reader's muted set changes (a mute or an unmute, 16g and
16k, taken up at once). It is 16f's factorisation and solve with one target, from the teaching's rows:

```
A[i][l] = rdiv(G[i][l] × 2^(8 + E), n)   i ≤ l; A[l][i] = A[i][l];  A[i][i] += P_A for i ≥ 1 (not the bias)
b[i]    = rdiv(c[i] × 2^8, n)
A = L D L^T as 16f's step 3, with P_A in place of P
z[i] = b[i] − Σ over k < i of rdiv(L[i][k] × z[k], 2^20)
y[i] = rdiv(z[i] × 2^8, D[i])
w[i] = y[i] − ((Σ over k > i of L[k][i] × w[k] + 2^19) >> 20)               i from d − 1 down to 0, the sum whole
W°[j] = sat(w[j + 1]);  B° = w[0] × X_BIAS
```

**Each weight is rounded once** (decision 119). A weight is a small whole number, so rounding every term of its sum would err by some
√d / 4 of its units: with 512 features, a teacher that is exactly linear was read 3.3 % off, and 0.34 % with the sum
rounded once. The sum can pass 2^63 where each product is below 2^62, so it is kept in two: Σ (p >> 20), below 2^51, and
Σ (p mod 2^20), below 2^29, which lose nothing; then `Σ (p >> 20) + ((Σ (p mod 2^20) + 2^19) >> 20)`.

The bias takes no ridge, so the refit is the ridge regression of t on the features about their means, whatever the
means. P_A only keeps the solve defined where a feature never varied or two move together: it is far below the spread
of a feature that varies, so what the teaching asks of one is not shrunk, and a feature that hardly varied takes
whatever weight the teaching asks of it (decision 77).

Mutes are taken up as in 16f: a feature of a group whose every sender is muted has A's row and column 0 but for
A[i][i] = P_A, and b[i] = 0, so its weight comes out 0. While acting, what was learnt at once is kept on what is heard:
`W[j] = sat(W°[j] + W[j] − W°_before[j])` for every feature heard and `W°[j]` (0) for the others, `B = sat(B° + B −
B°_before)`; at taught, W = W° and B = B°. So, short of saturation, a mute that comes and goes leaves the bias and the
weights of what was heard all along bit for bit as they were; what the muted input had learnt at once is gone. Bounds:
|u| ≤ 511 and |t| ≤ 2^15, so A's means are at most (511² + 2^E − 1) × 2^8, below 1.02 × 2^26, and b's
below 2^32; b^T A^-1 b ≤ 2^8 E[t²] bounds |z[i]| below 2^19 √D[i] < 2^33, and the pivots, at least P_A, bound |L|
below 256 (in Q20, 2^28). The refit is **refused**, and the readout kept, if D[0] ≤ 0, any later D[j] < P_A / 2, any
|L| ≥ 2^28, any |z| or |w| ≥ 2^34, or |B°| > B_MAX: within these bounds every product stays below 2^63. Its price is
16f's: d^3 / 6 multiply-adds (about 500,000 for 144 features, 22 million for 512).

**No night** (decision 65): a reader that acts takes no refit at night and carries nothing at night; the night
reaches it only through health's mutes. A **forget** or a **reset** is for outputs that decide: a reader that acts
refuses them.

**Across restarts** (16i): the rows travel in a snapshot, as the examples' statistics, taken back under 16i's rule with
these bounds: n ≤ N_A, |s[i]| ≤ 511 n, |G[i][l]| × 2^E ≤ (511² + 2^E − 1) n, G[i][i] ≥ 0, |c[i]| ≤ 511 × 2^15 n. The phase, the readouts W, B,
W°, B° and the reference travel in the bytes 16i gives, and in a local snapshot the own reference, |M′| ≤ 511 × 256 and
0 ≤ S′ ≤ 511 × 256, as M and S. What a restart drops: the running statistics (the gate is closed
until they have run 2^r ticks again), the trace, the last tick's input, deviation and target, and the sums of a teaching
or a look: a restart while teaching keeps its rows and takes the reference over the teaching ticks after it,
and a look that ran starts again, at the input it looked at.

**In the experimental read of the last tick (16h):** the value acted, the phase, whether the gate is open, whether a
target and a side were taken, and whether a refit ran or was refused.

## 16m. Seen from inside *(experimental)*

What a device lets a watcher see of its last tick: what each view gave and keeps, what each of a reader's features
weighed in its output, what a word was about and what it changed. It is for a person, or a tool of theirs, to see why it
did what it did (decisions 106 and 110).

**Watching changes nothing.** A device watched on every tick and one never watched give the same decisions and the same
snapshot, bit for bit. What is there to see lies where the tick left it, so a device nobody watches does nothing more
for it, but for a word: what it was about is noted when it is taken, in 4 bytes per feedback source. What a word changed
is gone once it is taken, and takes more room than a device should give unasked, so whoever wants it kept lends the room
(below).

**What is seen stands until the next tick**, or until what the device learnt is replaced (`n3_device_load`).

**A view** (`n3_device_seen_view`, by its place in ascending sender id): the units its front gave at its last tick,
int32, every port in order, before they are coded (6; of a tick the report says was refused, they mean nothing); and the state its front keeps (`front.md`, 6), as bytes. Of a core's
state, each array starts on a multiple of 8 bytes, in the order of the core's struct (`front.md`, 8), so each can be read by
its name. And whether its input was looked at on that tick (16j): 0 between the looks of a sense with a pace of its own.

**An output** (`n3_device_seen_output`, by its place in the DEVICE section): what each feature of its reader weighed,

```
weighed[j][c] = W[j][c] × x[j]          for each feature j and class c
always[c]     = B[c]
```

with W and B the readout as it is now, and x what the reader decided on: its input (16e, 16l) for a reader that learns, the
features of section 7 for one that does not. An output that acts has one column. In int64, exactly. **They are the whole of
the decision, not an estimate of it**: the sum of a class's column is the logit it was decided by, so the output is the lowest
class of the largest sum; and the sum of an output that acts is 16l's y, its value in 1/256 before its range and its slew
(while it is taught it acts its target instead, and y is what it would do by itself). A feature that weighed 0 changed
nothing. A reader that decided nothing (255) weighed nothing: zeros.

For an output that decides and learns, a sum is measured against T = 2^22 (16e), what a class is taught to reach: a
class ahead by T is as sure as a lesson makes it. A readout that does not learn has no such scale.

**A word** (`n3_device_seen_word`, by its feedback source): for a press taken at the last tick,

| Field | What it says |
| --- | --- |
| took | the report's bits (16h): whether a press was taken, and whether it changed the readout |
| ago | how many ticks before the reader's last tick the moment it was about lies: 0, the last decision; for a source that comes late, the moment 16e picks |
| was | what the readout, as it stood before the word, decides at that moment; 255: no moment to be about, and the word changed nothing |
| named | the class the word named; for "wrong", the other than `was`; 255 when `was` is 255 and it names none |

A press whose `was` is what it named found the reader right already, and changed nothing (or confirmed it, 16e). A source that
took no press, and a target or a side, has `ago` 0, `was` and `named` 255.

**What a word changed** is what the moment it was about weighed just before the word and what it weighs just after:
`weighed` and `always` as an output's above, both with that moment's x, each with the readout then. A watcher lends the
device the room (`n3_device_watch_word`, a press source and 2 × (features + 1) × classes int64: before, then after), and
the device writes it when it takes a press of that source, whatever else happened to the reader on that tick. The sums
before decide `was`. The sums after decide `named` where a mistake was corrected (16e), unless a weight is held at its
bound; a reader of examples (16f) weighs the word among all it was taught, and one need not turn it. A press about no moment
writes zeros. A source nobody lent room does nothing more than note its 4 bytes. The room is the device's to write until
it is taken back (NULL and 0) or the device is opened again.

A correction moves a weight by as much as its feature stood out at that moment (16e), so what read as usual then is as
it was: the word is about what was unusual.

**What a reward taught** an output that decides (`n3_device_seen_reward`, `n3_device_watch_reward`), and the part of an output's
weighings that people said (`n3_device_seen_output_said`): 16n.

**Three readings of these numbers**, the same wherever they are computed (`n3e.seen`, `n3.js`); no device computes them.
They are of a weighing, an output's or a word's before or after, and in whole numbers, like it.

*Why it decided that* sets the class decided, c, against its rival r, the lowest of the other classes with the largest
sum:

```
by         = sum[c] − sum[r]
always     = always[c] − always[r]
by[g]      = Σ over the units j of the name g of weighed[j][c] − weighed[j][r]
without[g] = the lowest class of the largest sum, once what g weighed is taken from every sum
```

`by = always + Σ by[g]`. The names come from the one that weighed most, for or against, to the one that weighed least
(alike: in the order of the names): above 0 it spoke for the class decided, below 0 for its rival. A feature that reads
as usual is 0 (16e), so `always` is what the reader leans to on a moment like any other, and `without[g]` is what it
would have decided on this one had g read as usual. Where that is another class, the decision hung on g. It may hang on
several names, or on none, as when two say the same. An output that acts has no rival: `by` is its y, and `without[g]`
is y less by[g].

*What the word changed* sets the class it named against the one it was, at the same moment, before and after: `by`,
`always` and each `by[g]` twice, the names from the one that moved most to the one that moved least. `by` is at most 0
before a mistake is corrected, and at least 0 after it where the word turned the decision. A word that named what was
decided already is set against its rival before the word.

*What a reward taught* is about one class, the one chosen at the moment judged, so no rival is taken from it: how much more it is
worth there after than before, `sum[c]` after less before, and the same of `always[c]` and of each name, the one that moved
most first. Less than 0: it is worth less than was thought. And where an output has a reward, *why it decided that* says
beside `by`, `always` and each `by[g]` how much of it was said.

**By name.** The bundle names a device's inputs, outputs and feedback sources; its views, what they give and what they keep
are places in it. The names are the host's: `n3 build` writes them beside the bundle (`deployment.md`, "The names of what is
inside"), and a watcher reads the one through the other.

**The whole inside, without sending it.** A device is its bundle, its snapshot and what came to it: its readings, its words and
the ticks it skipped. The same bits come out of the same ones wherever they are run (16h's vectors), so what a small
device cannot send while it runs, a computer gives by playing those again.

Not yet: what is inside n³'s own operations between a graph's input and its units; the statistics of a reader of examples (16f);
health's scores, which the nightly report gives (16g).

## 16n. A reward for an output that decides *(experimental)*

A press says which class was right. A **reward** says only how things went, good or bad, often late, and about nothing
in particular. An output that decides, in a project that states a reward for it (`deployment.md`, `[[rewards]]`), learns
from one what each of its classes is **worth**: how much is felt, in all, in the time after choosing it at a moment like
this one. It then decides the class worth most, what people taught it counted beside.

Without a reward stated nothing in this section runs, and the output decides and learns as 16e says, bit for bit (decision 111).

```
ONE = 2^16       one unit of reward, on the scale of a logit (so 16e's T is 64 units)
RATE = 26        the share of its error a judged moment removes, in 1/256
TOLD = 128       the same, for what another class would have brought
G_MAX = 1023     the most one moment is judged by, good or bad
Q_STEP = 32      how far the usual moves a tick, in 1/256 of an input's unit
O = 8            the moments it holds open at most
W_MAX = 2^24;  B_MAX = 2^40;  X_BIAS = 64 (16e's)
```

**State**, besides 16e's for a reader of steps: the worth's readout U[j][c] (int32) and A[c] (int64), which start
as the RECEIVER readout's `weight × 2^14` and `bias × 2^14`; the readout W and B of what was said, which here starts
empty; the **usual** q[j] (int32, in 1/256 of an input's unit) and whether it has started; and up to O **open moments**,
each with its input x, its class c, its S (below), what was felt since (int32), the ticks since (uint32), whether the
choice was carried out and whether its moment is passing. It reads at most 256 features.

A starting readout is a guess about what is worth choosing, so it is the worth that starts from it: what is felt then
corrects it. It is on the same scale as the reward, so a habit that rewards should be able to undo is written small
beside them.

**Its decision** replaces 16e's: the lowest c with the largest

```
worth[c] = A[c] + Σ over j of U[j][c] × x[j]
said[c]  = B[c] + Σ over j of W[j][c] × x[j]
logit[c] = worth[c] + said[c]                                         (int64)
```

**What was done with it.** The firmware may say, between two ticks, what became of the last decision (`n3_device_done`; the last
call before a tick counts):
the class that was done in its place, since only some could be done or it tried another, or 255, nothing: the output was
not free to choose, because what it chose before was still being carried out. When it says nothing, what was decided was
done. A choice followed by a tick that is 255 was **carried out** (a jump, a move in a game); one that was not is only
**held** (staying).

**Each tick**, in the device's step 2 (16h), with the last tick's input x and what was done, c:

```
(1) when c is not 255 and the reader decided:
      F = x[j] × 256;  q[j] = F the first time, else q[j] + clamp(F − q[j], −Q_STEP, Q_STEP)
      δ[j] = x[j] − rdiv(q[j], 256);   S = Σ over j of δ[j]² + X_BIAS²
      the newest open moment m, when it is only held:
          m.c = c:   S > m.S and not passing:  m is about this tick instead: its x and S, nothing felt, 0 ticks
                     S < m.S / 4:              m is passing
                     (and no moment opens)
          m.c ≠ c:   it changed its mind: m is dropped, not judged
      otherwise, or once m is dropped: a moment opens with x, c, S, nothing felt, 0 ticks; with O open already, the one before
                     the newest of them is dropped first, not judged
    when the firmware said 255: the newest open moment was carried out
(2) what was felt since the last tick is added to every open moment, and the ticks since to its ticks
(3) every moment whose ticks reach the window L is judged, the oldest first, and closes
```

So a moment is about where the choice stood out most, as a late word is (16e); a jump is judged by all that follows it,
even once the device is free to choose again; and staying that ended in a jump is not judged, since what followed was
the jump's.

**More choices in a window than it holds.** Every moment that is judged is judged by the whole of its window. So where more than O
choices fall inside one, the older ones wait for its end and it is the newer that go unjudged: with 20 in a window about 7 are
judged. It learns more slowly, and slower still as more of what is felt after a choice was brought by the others.
The last choice carried out is always among those held, since what another would have brought is said of it.

**A judged moment** moves the worth of its class, at its input, towards what was felt:

```
g = clamp(felt, −G_MAX, G_MAX)
e = g × ONE − worth[c]                                                (at m.x, with the worth as it is now)
move(U, A, m.x, c, e, RATE)

move(R, b, x, c, e, step):
    δ[j] = x[j] − rdiv(q[j], 256);  S = Σ over j of δ[j]² + X_BIAS²                     (the usual as it is now)
    R[j][c] = sat(R[j][c] + rdiv(step × δ[j] × e, 256 × S))                             (sat: to ±W_MAX)
    b[c]    = sat(b[c] + rdiv(step × e, 256) − Σ over j of ΔR[j][c] × x[j])             (sat: A to ±B_MAX, B to ±(2^31 − 1))
```

At its own moment the class moves by exactly its share, whatever the weights' rounding left out: the bias takes what is left,
which at the usual is X_BIAS² / S of the lesson.

What was felt beyond G_MAX counts as G_MAX: "at least this much". A project whose rewards reach it over a window says
them in a larger unit.

**What is always there takes almost none of a lesson.** `move` is 16l's step: a weight moves by how far its feature is
from the usual, not by what it reads. The usual here is the level a feature has **most of the time while the output
chooses**, not its mean: it goes one small step a tick towards the feature, so to its middle value, and a brief event
does not move it however strong. A mean is never quite the level at rest, so the quiet moments teach the weights; and a
usual that also counted the ticks when it could not choose would call its ordinary place unusual, once it is away often.
Without this rule a hit is blamed on the ground it stood on, and a device ends by fearing everything.

**What another class would have brought.** Who avoids a thing never finds out that it has become harmless. When the
firmware knows (the ball the fly jumped from never came), it says so: `n3_device_would`, a class and an amount, what
would have been felt had that class been chosen; the last call before a tick counts. It is about the newest open moment that was carried out, so it must
come within the window; with none, nothing changes. It is taken before (3):

```
e = clamp(amount, −G_MAX, G_MAX) × ONE − worth[class];   move(U, A, m.x, class, e, TOLD)
```

It says a fact about the world, so it moves the worth, and what is felt later can undo it.

**What a person says** is kept apart, in W and B. A press names a class k, or "wrong", which here may be said with any number of
classes: then k is the best of the others by `logit`. It is about the last decision, or the moment 16e picks for a source that
comes late; what was done there does not change that. In place of 16e's step, with w the weight stated for its source, in
units of reward (`feedback.weight`), × ONE, and d what the readout decides at that moment now:

```
k = d:    nothing changes
k ≠ d:    gap = the largest said[c], c ≠ k, less said[k]
          gap ≤ 0 (nothing was said against it there):   lead = w
          gap > 0 (it goes against what was said there):
              n    = min(n + 1, 2^32 − 1)
              g    = logit[d] − logit[k]                              (how far k is from being decided)
              step = min(256, max(rdiv(256, n + 1), (256 × g) / (w + g) + 2))          (in 1/256; `/` drops the fraction)
              want = rdiv(step × (w + g), 256) − g                    (how far ahead of the others k would come to be)
              lead = min(w, want + the largest worth[c], c ≠ k, less worth[k])
          miss = lead + gap
          when miss > 0:   top = said[k] + (miss >> 1);   to[k] = top;   to[c] = min(said[c], top − lead), c ≠ k
                           mean = rdiv(Σ to[c], n_classes)
                           every class c:   move(W, B, x, c, to[c] − mean − said[c], 256)
```

So what was said comes to lead every other class by `lead` at that moment, at once and exactly:

- **It corrects a mistake**, as 16e's: what the output does right already needs no word, and one said there changes nothing.
- **A word about something new counts in full**, w. **One that goes against what was said there shares with those before it**: the
  first that does brings half of what it misses, the n-th 1 / (n + 1), and none less than turns the answer. Two things that look
  alike and are named in turns so settle between them, where whole steps would undo each other for ever.
- **It counts as much as its source weighs**: no word brings what was said at its moment to lead by more than w. So who wins when
  a person and what is felt disagree is the project's to state, in one number. A word that weighs less than what it goes against is not
  obeyed, or gives way as that is felt; one that weighs more holds, also after the person is gone and it has become wrong, until
  someone unsays it. No value is assumed.
- **It only tells the classes apart**: the mean, taken off, changes no difference. However often people change their minds about one
  moment, and whatever is felt meanwhile, no two classes stand more than w apart there by what was said, nor any of them w from
  nothing (w / 2 with two classes); without it they would all sink together, to their bounds.

n is the count of 16e's place, of the words that went against others: 0 at the start whatever the bundle's readout holds, kept in a
snapshot, and back to 0 by a forget.

**A confirm step and a rebase shift** are not used: such an output states no `confirm_step` and no
`rebase_s`, and learns by steps.

**Forgets and resets.** A forget takes U and A back to the bundle's readout and empties W, B and n; the usual stays, the
open moments are dropped. A reset scales W, B and n alone, as 16e's: it makes the words that follow outweigh those before, and what a
class is worth is no word.

**Skipped ticks** pass time for the open moments, so a window that ends within them ends; what was felt across them is
told at the next tick, and counts for every moment still open before it. They do not move the usual. So a firmware ends an episode, a game won or lost, by telling what was
felt and skipping L ticks: every choice of it is judged by its end, and none by the next one's.

**Bounds.** With |x| ≤ 511, |δ| ≤ 1022 and 256 features, |worth| and |said| stay below 2^42, |e| below 2^43, S below
2^29 and `step × δ × e` below 2^61: every sum and product is int64. A readout that reaches a bound takes less of a lesson than
its share; with rewards within G_MAX that needs hundreds of features far from 0 at once.

**Seen from inside** (16m). `weighed` and `always` are of the logit, U + W and A + B, and `n3_device_seen_output_said`
gives the part of them that was said, so "why" can tell what it learnt itself from what it was told. For what a reward
taught (`n3_device_seen_reward`), of the last moment judged at the last tick: how many ticks ago it was, its class, what
was felt, and what that class was thought to be worth there before and after; and how many were judged. Lent the room of
a word (16m), the device also writes what the moment weighed before and after.

**What it rests on.** Tried outside n³ before this was written, in whole numbers as above, on 12 lives not used to
choose anything (mistakes in the last ten balls, fewer is better), in one made-up world played with a fly's own cells'
readings:

| World | It makes | Never learning |
| --- | --- | --- |
| Two choices, food felt late, told when nothing came | 0.2; and 0.0 after the side that hits is swapped | 3.8; and 5.2 |
| The same, told nothing | 0.2; and 2.0 after the swap | |
| Four choices, 320 balls | 2.5 (a perfect fly: about 1.2) | 6.1 |

And tic tac toe with no teacher, three moves in ten at random: 90.6 % of the positions keep their worth after 15,000
games, the worst of three 88.9 (more is better; 58.7 never learning). **On n³ itself**, a player whose intake has a core, asked
and told through the device's own calls, keeps 89.8 % over nine such lives (87.9 to 92.1), where the same rule outside n³ keeps
90.2 on the same nine; and against that rule n³'s C gave the same weights at every one of 120,000 steps at random. A word that weighs half of a hit is obeyed in 6 of 10
balls against it, one that weighs as much or more in all.

By words, on 36 lives of the same fly on n³ itself, with a word that weighs 350 where a hit costs 250: what hits from one side is let touch in
all of 20 balls after 1 to 7 words, the other side still jumped from in 96 %. What comes slowly is harmless and what comes fast is not, which
look much alike: right in 95 and 81 % after about 5 words when it is told after it felt what came of it, and in 80 and 86 % after about 11
when told before (a coin gives 50; words that each take their whole step, 46 to 49 and 57 after 30). Any weight from 300 to 500 gives about the
same, outside n³.

**Not tried:** a real sensor; a feature that rests at two levels; two rewards for one output, which a bundle refuses.
**Known limits:** a word that takes another back at the same moment does little more than turn the answer, so what is felt may turn it
again, and then it is said again; a word said before what followed is judged corrects the same mistake as that will, and both count; by words
alone, with nothing felt of them, two things that look alike are told apart less well than by 16e (72 % against 88, outside n³); a window
much longer than the time between two moments counts the next one's consequences too, and learns more slowly; and left alone, it recovers
slowly from having learnt to avoid what became harmless.

## 17. Not yet specified

The compact projected message. Calibration updates at listening views and readers. A liveness rule for devices (all of a
device's senders silent together: "device down"). **Entrainment**: every message carries its sender's tick counter (the
trace id), so a listener can estimate the phase of every device it hears; aligning ticks to a reference, or to a shared
time base when one is available, waits until the hardware milestone has measured real clock skew and radio delay. **A
night aligned to a real clock** (an RTC, a gateway's time, stated in a project's deployment file): waits for a project
that has one; until then the night comes D ticks after the last (16j), and a firmware that knows the time can move the
place in the day forward with skipped ticks (16k). **A step longer than a tick**: a slow sense's view (16j, "A sense's
own pace") still runs whole within the tick of its look, so the device's tick must hold it. To make the tick shorter
than the step, the step is run beside the ticks, by a task of lower priority or another core, on the picture taken at
its look, and the readers get what it gives at a tick fixed beforehand, a stated number of ticks after the look, whether
it was ready sooner or not: only then does a device give the same bits however fast its processor was that time. A step
not ready by then is late, and is told so. It costs the decision that many ticks of delay, so a project states it; a
sense that does not stays as it is. Waits for a project whose step does not fit the tick it needs. **Outputs that act**
(16l, decision 65): taught from nothing (by targets and sides alone, with no teaching), a reset or a forget, the mute
within the day (41), a value given on a period by an output that does not act, and self-motion (the output as an input
to health's relations).
