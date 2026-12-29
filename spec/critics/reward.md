# Rewards: a critic for an output that acts

Status: draft 3 (28 Dec 2026): how a device is told what it did and felt, the rule of the critic n³ ships, `reward`
(decisions 90 and 100), and what skipped ticks are to a critic (109).
**Maturity**: experimental.
The rule changes in place while n³ is pre-alpha (decision 19), and its vectors are regenerated with it. It rests on
an output that acts and its sides, themselves experimental (`arithmetic.md`, the Maturity paragraph before 16b).

**In plain words.** A device that acts can be told how things went: a good or a bad, often late, and never about
what. n³'s reader that acts already learns from one lesson that needs no person, a side: "it erred high" or "it erred
low" (`arithmetic.md`, 16l). This critic turns a late, unlabelled good or bad into that lesson.

- It keeps a guess of how well things are about to go, learned from readings the project chooses and from a mark that
  each of the device's own acts leaves. The mouth marks what it ate, never whether it was good.
- On the first tick an act's mark is seen, the guess's jump says whether that act was good or bad. The jump is read
  from what was felt and from the marks, less the guess's usual level, and less what the act itself changed in the
  readings.
- The firmware knows where the act's object lay with respect to the output. That turns the verdict into a side, which the
  output's reader takes.

A teacher who says "well done" a minute late praises whatever the student is doing by then. A guess that jumps at the
moment of the act praises the act. This is the shape series 10 of serial-experiments confirmed in floats (decision 90
gives its numbers). Here it is in integers, so that every runtime gives the same sides.

## 1. Where it sits

A project states a reward beside its output that acts (`deployment.md`, `[[rewards]]`): what the device does that it may
come to feel, the readings that tell how things stand, how late it is felt. The firmware says what the device did and felt,
as it happens. n³ does the rest: at the start of each tick the device tells the critic what was sensed on it and what was
done and felt since the last, and the output's reader takes the critic's side (`arithmetic.md`, 16h and 16l).

```mermaid
flowchart LR
    F["the firmware<br/>what the device did, and where<br/>its object lay; what it felt"]
    I["the inputs<br/>the readings the reward reads"]
    subgraph D["the device's tick"]
        C["the critic<br/>a value, the marks,<br/>a verdict per tick"]
        R["the reader that acts<br/>takes the side (16l)"]
        C -- "a side, -1, 0 or +1" --> R
    end
    F -- "n3_device_did<br/>n3_device_reward" --> C
    I --> C
```

An output has one reward. It may have a side source of its own as well, as a robot has its line: both move it by the same
step, and on a tick where a verdict moved it the source's side does not count. A person's corrections go through a target
source beside them.

**What judges is the project's choice**: the critic this document gives, which n³ ships and uses when a reward names none,
or one of the project's own (section 11). Neither reads anything of n³'s inside, nor any view's units (decision 90, probe
`marks_floor`).

The C of n³'s critic is `runtime/n3/src/n3_reward.c`, its tests `runtime/tests/test_reward.c` and
`python/tests/test_reward.py`, its vectors `spec/vectors/reward_v1`. It can be run by itself, outside a device: in C by its
own calls (section 9), in Python by `n3e.critics.reward`.

## 2. What a critic is told each tick

The firmware says what happened, when it happens, from any one task or interrupt (`arithmetic.md`, 16d):

- `n3_device_did(device, act, toward)`: the device did the act once. `toward` says where its object lay with respect to the
  output: +1 when a higher value would have done more of it, −1 a lower one, 0 not known.
- `n3_device_reward(device, reward, felt)`: it felt something good (above 0) or bad (below 0).

`n3_device_act_index` and `n3_device_reward_index` give their handles, by the names in the project's file. What comes
between two ticks adds up. At the start of the device's tick t its critic is told, in the order the project states them:

| Told | Type | Bound | What it is |
| --- | --- | --- | --- |
| the readings x[i], i < R | int32 | \|x\| ≤ 2^21 − 1, limited to it | the raw readings the reward reads, as the device reads them at tick t |
| the reward r | int32 | \|r\| ≤ 255, limited to it | the good (above 0) or bad (below 0) felt since the last tick, in the firmware's unit; 0 when nothing was felt. With no promise of when it comes, nor which act it is about. ±1 for a good or a bad is enough |
| the counts c[k], k < K | uint8 | 0 to 255, counted no further | how many times each act was done since the last tick: an act is one of the device's own doings with its object ("ate a kind-a food") |
| the directions s[k], k < K | int8 | −1, 0 or +1 | for an act done, where its object lay: the sign of the sum of the directions given with it, so one done on both sides at once has none. 0 where c[k] = 0 |
| the ticks skipped, n | uint32 | | how many ticks did not run just before this one (`arithmetic.md`, 16j): 0 when none was |

What reaches the critic at tick t is what tick t − 1 did: its acts, and the reward felt since. The critic is run on
every tick, also on ticks with no act and nothing felt, since its value learns on every tick. A tick the device skips is
skipped by the critic too, and the next one says how many were: what was done and felt by then is about what came before
the gap, and only the readings are of after it. What n³'s critic makes of that is in section 6, "After a gap", and one
of a project's own in section 11.

The direction is the firmware's knowledge of its own body (a food smelt more strongly on the left), and only it can
give it. The critic gives the sign of a verdict; the direction says which way that sign moves the output.

## 3. Settings, and what each derives from

A setting either follows from what the project states, through a rule, or is a constant carried from an experiment.
The table says which, for each one. A project states the reward's longest delay, in seconds (`rewards.delay_s`). The tick is
the project's (`devices.tick_ms`). An unstated delay is refused, never defaulted (decision 21).

| Setting | Value | Derived from | How it stands |
| --- | --- | --- | --- |
| the horizon, h = 2^S ticks | S = ⌈log2(2 × max(D, L))⌉, at least 1; refused above 12 | D, the reward's longest delay in ticks, ⌈delay_s ÷ tick⌉; L = 10 ticks, a mark's life (⌈256 ÷ (256 − 230)⌉) | "the smallest power of two at least twice the longest delay" is stage 1c's rule (series 10), and it ran only at h = 128 (delays of 20 to 60 ticks). The mark's life as its floor, for a reward that comes at once, is this rule's choice and untested |
| the value's step, η = 1/(8h) | 2^−(S+3) | the horizon | **a constant from an experiment**: the 8 is series 11's probe `lead` (on a synthetic stream it held from 8 to 32 and failed at 1). Series 10 ran only 8 |
| the centring window, 8h | 2^(S+3) ticks | the horizon | the same 8, from the same probe: features centred over 8 horizons learned a lead on drifting inputs (correlation 0.23 to 0.34 with the true return, against −0.22 to 0.13 left raw; more is better) |
| the habit window, and the warm-up | 2^(S+5) = 32h ticks | the horizon | **a preset, tied to the horizon here**: stage 2b's 3,000-tick habit (series 10), carried into stage 1c and never varied since. It is rounded to the nearest power of two of the horizon (log2 3,000 = 11.55, so 4,096 at h = 128), so that it scales with the horizon. That scaling is untested, and so is 4,096 itself until series 10's check by method runs it |
| a mark's decay | 230/256 a tick | 16l's side trace (`TRACE` = 230) | series 10 took its 0.9 from that trace, and never varied it |
| a mark's step | (256 − 230) × 255 = 6,630, in 1/256 of a byte | so that a mark kept up by one act every tick holds at 255 bytes | a scale only: the critic centres and scales every input |
| the floors | a reading: one count; a mark: one byte, 1/255 of its range | the readings' own step; the marks' own scale | probe `marks_floor` moved the marks' floor from 1 to 0.1 and 0.01 bytes, and no net the bars read changed on 12 seeds. The readings' floor held a smell up on 0.0003 to 0.0005 of ticks, a life's first ticks only (stage 1g) |
| the own effect | a declared list per act (`rewards.changes`), or learned when the project states none | the project's knowledge of what each act changes, or nothing (the learned means step 1/n) | stages 1f and 1g: the two tie; declared is cheaper by 10 words of memory |
| the side's step | `rewards.side_step` | the project, in the output's unit | the output's, not the critic's. Series 10 ran 40 on a range of ±100 |

In short: the horizon follows from what the project states. The step and the centring follow from the horizon by a
constant one probe measured. The habit and the warm-up are a preset given the horizon's scale. The mark's decay is n³'s
trace. Only a second body can say whether these settings carry; series 10 has one. Every value in the table was
fitted on series 10's float critic. The integers of sections 4 to 6 are checked against it by method, on series 10's
lives (decision 90).

## 4. Conventions and constants

As `arithmetic.md`: integers are two's complement, `>>` on a signed value is the arithmetic shift (toward −∞),
`rdiv(n, d)` rounds half away from zero (16e), `div` truncates toward zero (16e), `isqrt` is the integer square root
(13), `clamp(x, lo, hi)` limits x to [lo, hi], `sat(x, M)` is `clamp(x, −M, M)`, and `sign` gives −1, 0 or +1.
`x << n` is x × 2^n, for a negative x too. One more:

```
rsh(x, n) = (x + 2^(n − 1)) >> n        for n ≥ 1: x / 2^n rounded to the nearest, halves up
G(x)      = x − rsh(x, S)               γ × x, with γ = 1 − 2^−S
```

```
UNIT    = 64        a feature's unit: 1/64 of its standard deviation; the bias is one standard deviation (16e's X_BIAS)
PHI_MAX = 2^15      a feature's bound, 512 standard deviations
U_MAX   = 2^21 − 1  a reading's bound, and a mark's
KEEP    = 230       a mark keeps 230/256 of itself a tick (16l's TRACE)
MARK    = 6630      what one act adds to its mark: (256 − KEEP) × 255, in 1/256 of a byte
F_READ  = 256       a reading's floor, one count, in 1/256 of a count
F_MARK  = 65536     a mark's floor, one byte, in 1/256 of a mark's unit
V_MAX   = 2^33      the value's bound, 8,192 of the reward's units, in 2^-20 of them
W_MAX   = 2^42      a weight's bound
E_MAX   = 2^26      a trace's bound
```

The value, the surprise and the verdicts are in 2^−20 of the reward's unit (Q20). A weight is in 2^−40 of the reward's
unit per feature unit, a trace in 2^−30 per feature unit, and the step in 2^−48.

Sizes: K ≥ 1 acts and R ≥ 0 readings, with n = R + K ≤ 31 inputs and d = n + 1 ≤ 32 features (the bias last). These
bound every product below (section 8).

## 5. State

What one critic keeps, in memory its caller gives (aligned to 8, sized from the settings), with a mark, its size and
its settings set when it starts, so that a state never started, or overwritten, is refused:

- **the tick**, t: the calls taken, from 0 (uint32, saturating);
- **the marks**, mark[k] (int32, 0 to U_MAX): a trace of each act;
- **the centring**, per input: a running mean carried with its remainder, a[i] (int64: the mean × 2^C, in 1/256 of the
  input's unit, C = S + 3), and a running deviation squared, q[i] (int64, in 2^−16 of the unit squared);
- **the value**: the weights w[j] (int64), the traces e[j] (int32), the last tick's features φ°[j] (int32), its value
  V and the value before it V° (int64, Q20), and its step α (int64);
- **the habit**: the surprise's running mean carried with its remainder, b (int64: the mean × 2^H, Q20, H = S + 5);
- **the own effect**: declared, a list per act of the readings it changes (a bit per reading); learned, per act a count
  of the ticks it was done alone, n[k] (uint32), and per act and reading the mean change of that reading's feature on
  those ticks, `m[k][i]` (int32, feature units).

In words, for series 10's creature (4 readings, 2 acts, 7 features): about 272 bytes with a declared own effect, 304
with a learned one. In general about 32 n + 4 K + 64 bytes, and 4 K more for a declared own effect or 4 K (R + 1) for
a learned one.

## 6. A tick

In this order. A call refused (section 9) changes nothing.

**1. The marks**, from this tick's counts:

```
mark[k] = min(((mark[k] × KEEP) >> 8) + MARK × c[k], U_MAX)
```

The floor shift lets a mark no act renews fall to 0. A mark kept up by one act every tick holds near 65,280 (255 bytes).

**2. The features.** The inputs are u[i] = x[i] for i < R and u[R + k] = mark[k], each with its floor, F_READ for a
reading and F_MARK for a mark. Each input is centred and scaled by its own running statistics up to the last tick, and
then they take this tick's value:

```
X      = u[i] × 256
first tick: a[i] = X << C;  q[i] = 0
μ      = a[i] >> C                                          (the mean before this tick)
φ[i]   = clamp(div((X − μ) × UNIT, max(isqrt(q[i]), F)), −PHI_MAX, PHI_MAX)
a[i]   = a[i] + X − (a[i] >> C)                              (the mean carries its remainder: decision 56's rule)
q[i]   = q[i] + (((X − (a[i] >> C))² − q[i]) >> C)            (with the new mean, as 16l's running square)
φ[n]   = UNIT                                                (the bias)
```

On the first tick every feature but the bias is 0. The mean carries its remainder, so it reaches a steady input from
either side. The deviation squared takes the floor shift, as 16l's does, and stops short by at most 2^C/2^16 of a
count squared, at most half the floor's square while C ≤ 15.

**3. The first tick** starts the value and does nothing more: e[j] = 0, V° = 0, then *see*. The habit stays at 0,
and t becomes 1. *See* keeps a tick's features, their value and the step they take; every later tick ends with it
(step 8):

```
see(φ):   Σ  = Σ over j of φ[j]²                             (at least UNIT², from the bias)
          α  = rdiv(2^(45 − S), Σ)                           (η / Σφ², in 2^-48)
          V  = clamp(rsh(Σ over j of φ[j] × w[j], 20), −V_MAX, V_MAX)
          φ° = φ
```

**4. The surprise**, on every later tick, from this tick's features φ, the reward r, the weights as they are and V,
the value of the last tick's features:

```
ahead = clamp(rsh(Σ over j of φ[j] × w[j], 20), −V_MAX, V_MAX)     (this tick read with the weights as they are)
δ     = (r << (20 − S)) + G(ahead) − V                              (the surprise: (1 − γ) r + γ V′ − V)
```

**5. The verdict**, on a tick with an act (some c[k] > 0), before the value learns from δ. It reads δ's parts with the
weights as they are, Δφ[j] = φ[j] − φ°[j] for each input:

```
ρ      = r << (20 − S)                                       the reward's part, (1 − γ) r
p[j]   = rsh(w[j] × Δφ[j], 20)                               a mark's part, j = R + k, before γ
o[i]   = Δφ[i] for a reading an act done this tick declares, else 0          (declared)
o[i]   = clamp(Σ over k of c[k] × m[k][i], −2^17, 2^17)                      (learned: the acts' usual change)
κ      = Σ over i < R of rsh(w[i] × (Δφ[i] − o[i]), 20)     the readings' part, less what the acts themselves changed
h      = b >> H                                              the habit: δ's usual level, before this tick's δ
```

One verdict, for every act done this tick:

```
v      = ρ + G(Σ over k of p[R + k] + κ) − h
```

The value's own part, −(1 − γ) V, is the same on any tick and small, and the verdict does not read it. The verdict
reads what was felt and what the marks say. It leaves out what the act did to the readings, either all of a declared
reading's change or a learned reading's usual change at that act. When the mouth eats, the smell it was following
vanishes because it ate. That is no news about the world, and counting it as a loss was what made a good meal read as
bad (series 10, probe `reafference`).

**6. The lessons and the side**, only once t ≥ 2^H (the warm-up). Each act k done this tick with s[k] ≠ 0 gives a
lesson, and the tick's side is the sign of their sum:

```
ℓ[k]   = −sign(v) × s[k]
side   = sign(Σ over k of ℓ[k])
```

A good verdict on an act whose object lay higher (s = +1) says the output erred low (ℓ = −1). n³ then moves the output
up on its recent inputs (16l), towards more of that act. A bad verdict moves it away.

**7. The own effect learns** (learned only), after the verdict has read it, on a tick of exactly one act, k, with
Σ c = 1:

```
n[k]   = min(n[k] + 1, 2^32 − 1)
m[k][i] = m[k][i] + rdiv(Δφ[i] − m[k][i], n[k])              for each reading i
```

So `m[k][i]` is the plain mean of the change, the least-squares fit of an act's one-hot signal with no bias. A tick of
more than one act is predicted as the sum of its acts' means and teaches nothing. Before an act's first time alone it
predicts nothing. The marks are never predicted: the device sets them from its own acts, so they are the act's signal.
The learned means learn from the first act on, the warm-up included.

**8. The value learns** from δ: true online TD(λ) with λ = γ (van Seijen and others, 2016, from memory), as series 11
built it in integers (its A), on the last tick's features, its trace decaying by γλ = γ²:

```
D2     = rdiv((2^S − 1)² × 2^16, 2^(2S))                    γ² in 2^-16
e[j]   = rsh(e[j] × D2, 16)
P      = Σ over j of φ°[j] × e[j]
f      = clamp(2^30 − P, −2^32, 2^32)                        1 − φ°·e, in 2^-30
st[j]  = rsh(α × φ°[j], 18)                                  α φ°, in 2^-30
e[j]   = sat(e[j] + rsh(st[j] × f, 30), E_MAX)
M      = V − V°
w[j]   = sat(w[j] + rsh(e[j] × (δ + M) − st[j] × M, 10), W_MAX)
V°     = ahead
see(φ)
```

**9. The habit** takes this tick's surprise, carrying its remainder: `b = b + δ − (b >> H)`. Then t advances.

The report of the tick gives the side, whether a verdict was taken, how many lessons there were, the verdict, δ and V,
for a firmware's log.

**After a gap.** On a tick told of n > 0 skipped ticks, other than the first, the critic knows what it did and felt, and
not what happened between the last readings and these. The clock went on, and nobody was looking:

```
the marks                as step 1; they are what the verdict reads, with the statistics and weights as they are:
                         φ[R + k] from mark[k], which takes nothing into its statistics yet
the verdict (step 5)     κ = 0: the readings moved in time nobody saw, so their change is no news of this act
the own effect (step 7)  learns nothing
the marks fade           mark[k] over n ticks of KEEP × 2^24
the features (step 2)    of this tick's readings and the faded marks, which now take their place in the statistics
the surprise             δ = (r << (20 − S)) + G(ahead) over n ticks of 2^32 − 2^(32 − S) − V
the value (step 8)       learns from δ, and then its trace fades: e[j] over n ticks of D2 × 2^16
the habit (step 9)       takes nothing: this surprise is no usual one
```

"x over n ticks of q" is `arithmetic.md` 16j's fading toward 0, with q the share kept a tick in 1/2^32. So the value is
that of the time that passed: what comes after a long gap is worth little to what went before it, and a good or a bad
told as the gap ends is still learnt whole by what led to it. Means, spreads, weights and the warm-up stay as they were.
With n = 0 nothing here runs.

**Why.** Series 10's creature, whose meals are felt 20 to 60 ticks late, lived 12 lives of 20,000 ticks with each kind
of gap, and what its critic was told was judged again by each rule: how many verdicts on a single meal were right, good
and bad meals counting the same (more is better; a coin gives 50 %). When each meal ends a try, the clock stands for 100
ticks and the creature goes on elsewhere, a critic that took the next tick for the very next one was right on 94.8 %
with a learned own effect, and on 64.5 % when the project had stated, wrongly, that a meal changes no smell; with this
rule, on every one in both. When one tick in ten overruns by 1 to 3, the verdicts just after went from 98.6 to 98.3 %
learned and from 92.7 to 98.3 % misstated, and the others stayed within 0.1 points, or rose from 91.7 to 93.4 %. With
the own effect declared nothing moved by 0.1 points. Lived again with the critic in the device, the good meals less the
bad ones in 1,000 ticks (more is better) went, misstated, from 3.4 to 12.9 where each meal ends a try, better in each of
the 12 lives, and from 14.4 to 18.1 with the overruns (3.7 more, standard error 1.4); learned from 12.6 to 12.9 and from
17.9 to 18.5, and declared from 13.5 to 12.9 and from 17.7 to 17.5, none of the four beyond what chance does: declared,
the two rules differ on at most one side of some 480 in a life where each meal ends a try, that of a good and a bad meal
eaten at once. Not taken: to learn nothing over the gap, as if the critic had started again, which was as right just
after a gap and fell to 85.8 % on the others where that was 93.4: a device that overruns often would learn from fewer
and fewer of its ticks.

## 7. One side a tick

The reader that acts takes the side at the tick's start, on its trace up to the tick before (16h, 16l), and
the trace holds the inputs that led to the act. A side is ±1 at the reward's stated step; the critic gives no size.

**A second lesson on a tick** does not go as a second side: the critic gives at most one, the sign of the sum of the tick's lessons. Two that agree go as one side, and two that clash
go as none. Nothing waits for a later tick. In series 10's world two lessons fell on one tick 0.15 to 0.28 times a
1,000 ticks, and dropping the clashes cost nothing that could be measured. A queue that sent each a tick late could not
tell on the first bar (stage 1g; decision 90). Two acts on one tick share the one verdict's sign. Their lessons clash
only when their objects lay on opposite sides, and there the verdict cannot tell which act it judged, so it sends
nothing.

## 8. Bounds

Every bound holds for the sizes of section 4 (d ≤ 32), whatever the inputs within section 2's bounds, so every sum and
product is int64. A firmware cannot reach past them: the call refuses an input outside its bound.

- a mark × KEEP < 2^29; a mark < 2^21;
- X < 2^29; a[i] < 2^(29 + C) ≤ 2^44 (C ≤ 15); (X − μ)² < 2^60, so q[i] < 2^60; (X − μ) × UNIT < 2^36;
- |φ| ≤ 2^15 and |Δφ| ≤ 2^16; Σ φ² ≤ 2^35; |w| ≤ 2^42, so Σ φ × w ≤ 2^62 and |V|, |ahead| ≤ 2^33;
- st: since Σ ≥ φ[j]² + UNIT², α|φ[j]| ≤ 2^(45 − S)/64 + 2^14, so |st[j]| < 2^21;
- |δ| ≤ 255 × 2^19 + 2 × 2^33 < 2^35 and |M| ≤ 2^34, so |e × (δ + M)| < 2^62 and |st × M| < 2^55;
- |e × D2| < 2^42; |P| < 2^46 (clamped into f); |st × f| < 2^53;
- |w × Δφ| < 2^58, and each part is shifted before the sum, so a verdict's sum < 2^44; |w × (Δφ − o)| < 2^60;
- |Δφ − m| ≤ 2^17, and a learned mean stays within ±2^16; |Σ c × m| < 2^29 (clamped into o);
- |b| < 2^(35 + H) ≤ 2^52 (H ≤ 17);
- after a gap every number only fades toward 0, so each bound above holds.

The clamps on V, ahead, f, a trace and a weight act only on a value gone far past its use: with |r| ≤ 255, a value
that predicts its reward stays within ±255 of the reward's units, and a trace within 2^19 in its units.

## 9. Its own calls and refusals

What runs the critic, for the device's tick and for a host that studies it by itself. Every call checks its arguments before it computes anything, and a refused call changes nothing (`AGENTS.md`,
"Robustness").

- `n3_reward_bytes(settings, &bytes)`: the state's bytes for these settings. It is refused for a NULL argument
  (`N3_ERR_ARGUMENT`) and for settings out of range (`N3_ERR_UNSUPPORTED`): no act, more than 31 inputs, S outside 1
  to 12, an own effect unstated or unknown, a declared reading at or beyond R, or a declared list for a learned own
  effect or for an act at or beyond K.
- `n3_reward_start(memory, bytes, settings, &critic)`: a critic starts in the caller's memory. It is refused for a NULL
  argument or memory not aligned to 8 (`N3_ERR_ARGUMENT`), for settings out of range (`N3_ERR_UNSUPPORTED`, as
  above), and for memory shorter than the settings need (`N3_ERR_BUFFER`), in that order, with nothing written.
- `n3_reward_step(critic, x, r, c, s, n, &report)`: one tick, section 6; any n is taken. It is refused for a NULL critic
  or report (`N3_ERR_ARGUMENT`), then for a critic never started or overwritten (`N3_ERR_STATE`: its mark, or its sizes
  and settings kept beside the mark, are not what a start wrote). It is also refused (`N3_ERR_ARGUMENT`) for a NULL
  array with its count above 0, a reading or a reward outside its bound, or a direction other than −1, 0 or +1.

**Cost.** A tick takes about 9 d + 2 n multiply-adds, n + 1 divisions and n integer square roots. A tick with an act
takes n more multiply-adds, and a learned own effect R K more and R divisions. For series 10's creature that is 75
multiply-adds, 7 divisions and 6 square roots a tick, and 6 more at a meal (14 and 4 divisions learned). The tick after
a gap takes K more divisions and square roots, K + d + 1 products and at most 96 rounds whatever its length. No heap, no
recursion, and every loop is bounded by n, d, K or those rounds.

**Determinism.** The same settings and the same inputs give the same state and the same reports on every runtime and
binding, bit for bit. The set `spec/vectors/reward_v1` checks it (the kind `reward`, `spec/vectors/README.md`): in C
by `runtime/tests/test_reward`, and in Python by `check_vectors`, as every set there is.

## 10. Not yet

- **Across restarts.** The critic starts again from nothing, warm-up included. Its state as bytes the firmware keeps,
  taken back with checks as n³'s snapshots are (16i), is the next step.
- **A changed world.** After series 10's foods swapped, no critic relearned: nets after the swap were 0.0 to 4.7 meals
  a 1,000 ticks against the plain rule's 3.6 and 0.9 (more is better). What did relearn there, an alarm on the
  creature's own income and a start-over (series 10, stage 2b), has not been tried with the critic.
- **A second body**, to say whether the settings of section 3 carry.
- **A size for a side, or more than one a tick**: series 10 found neither needed (decision 90).

## 11. A project's own critic

A critic of a project's own is written as an intake with a core is (`deployment.md`, "Critics"; `front.md`, 8): a Python
class that inherits `n3e.v1.Critic` and says what its C is told once (`settings`) and keeps (`keeps`), and beside it the C,
one struct with those names, a function, and at the end the line that says it is a critic:

```c
#include "n3_core.h"

typedef struct {
    int32_t waits;                   /* a setting: the ticks after which what was near is forgotten */
    n3_kept_i8s_t near;              /* kept: which way the last thing near lay */
    n3_kept_u32s_t left;             /* kept: the ticks it is still remembered, this one included */
} bumps_t;

static int bumps_judge(const bumps_t *bumps, const n3_told_t *told)
{
    int side;
    uint32_t *left = bumps->left.at;
    if (told->done[0] > 0) {
        bumps->near.at[0] = told->toward[0];
        *left = (uint32_t)bumps->waits + 1u;
    } else if (*left > 0) {
        --*left;
    }
    side = told->felt < 0 && *left > 0 ? bumps->near.at[0] : 0;
    *left -= told->skipped < *left ? told->skipped : *left; /* the clock went on, after what it was told of */
    return side;
}

N3_CRITIC(bumps_t) bumps_critic = {
    .judge = bumps_judge,            /* and .refusal, when some settings cannot run */
};
```

`n3_told_t` is section 2's table: `reads`, `done`, `toward`, `felt`, `skipped`, and how many there are, `n_reads` and
`n_acts`. What the function gives says which way the output erred: above 0 it was too high, below 0 too low, 0 it cannot
say; the output moves the other way, by the reward's `side_step`. It is run on every tick, starts from what the class
states, and keeps nothing across a restart.

**Over skipped ticks** what it keeps fades at the pace its class states in `fades`, as an intake's core does
(`arithmetic.md`, 16j): `{name: seconds}`, 0 for what is gone after a tick, `None` for what stays. It fades after the
tick that tells of the gap has been judged, since what that tick tells was done and felt before it. A count of ticks, as
`left` above, is no echo: it stays (`None`), and the C takes `skipped` into it itself. The numbers and arrays a struct
may hold, and how they are filled, are a core's (`front.md`, 8).

**In plain words, at the end.** The firmware tells the device what it did, where its object lay and what it felt. The
critic keeps a guess of what is coming and its acts' fading marks. At the first tick it sees an act's mark, it judges the act
by the guess's jump, leaving out what the act did to its own readings, and it gives one push a tick, or none. n³ moves its
output on what it was doing just before.
