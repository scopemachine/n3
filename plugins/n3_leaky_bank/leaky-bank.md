# `leaky-bank`, version 1, as a graph

A front n³'s projects build (decision 51): leaky integrators of a scalar stream at several time constants, and
how much the stream jitters around the fastest of them, with no training, written as a graph of n³'s operations
(`spec/ops.md`) by `LeakyBank` and run on the `graph` plug-in. It came from serial-experiments
`lift-your-skinny-fingers`: on the board's real light, a bank of 8 integrators and 2 jitter measures (40 bytes, no
labels) marked switches, coverings, a lamp and dusk as sudden or gradual and raised nothing in steady scenes (a probe,
one session and one day). It is the first front that keeps a state between steps (`spec/front.md`, 6). Its rule is this
document's; n³'s rules start at its units (`spec/arithmetic.md`, 5).

## 1. Its rule

One input byte b per step. Values are fixed point with 8 fractional bits: `x = b × 256`, so every value below lies in
0 to 65,280. The state is a flag `started`, the means `m[0]` to `m[K − 1]` and the jitters `j[0]` to `j[J − 1]`, each
int32.

**Start:** `started = 0`.

**Step:**

```
if started = 0:  m[k] = x for every k;  j[k] = 0 for every k;  started = 1
m[k] = m[k] + ((x − m[k]) >> s[k])              for k = 0 … K − 1
d    = |x − m[0]|                               (m[0] as just updated)
j[k] = j[k] + ((d − j[k]) >> t[k])              for k = 0 … J − 1
```

`>>` is an arithmetic shift (rounds toward −∞, `spec/arithmetic.md`, conventions). A step moves a mean towards x, and a
jitter towards d, by at most the distance between them and never past it, so no value leaves 0 to 65,280. A shift s
gives a time constant of about 2^s steps.

## 2. Its ports

- **Level** (port 1): `m[0]`, 1 unit, largest value 65,280.
- **Change** (port 2): `max(0, m[0] − m[k])` for k = 1 … K − 1, then `max(0, m[k] − m[0])` for k = 1 … K − 1:
  2 × (K − 1) units, largest value 65,280. How far the fastest mean is above each slower one, then below it: n³'s
  codes count from zero (`spec/arithmetic.md`, 6), so each direction of a change is a unit of its own.
- **Jitter** (port 3, when J ≥ 1): `j[k]` for k = 0 … J − 1, J units, largest value 65,280.

For codes (`spec/arithmetic.md`, 6) each port is one segment, and the real value of one unit is 1/256 of an input step.

## 3. Its declarations

Input shape 1 × 1 × 1. Scratch bytes 0. State bytes `4 × (1 + K + J)`. Cost `K + J + 1` (one update per mean and
jitter, and the deviation).

No `propose` yet (`spec/front.md`, 7).

## 4. Its blob

| Size | Field |
| --- | --- |
| 1 | K, the number of means, 2-16 |
| 1 | J, the number of jitters, 0-4 |
| 2 | reserved = 0 |
| K | the means' shifts `s[k]`, each 0-16, k = 0 first |
| J | the jitters' shifts `t[k]`, each 0-16 |

Then zero bytes to a multiple of 4. `open` refuses a blob of another length, K or J out of range, a shift above 16
(the step of a larger one is only 0 or −1, so its mean could only fall) and reserved or padding bytes that are not 0.

## 5. Choosing its parameters (host side)

For a stream sampled every T seconds, a time constant of τ seconds is the shift `round(log2(τ / T))`, at least 0. The
probe's bank on the board's light, at T = 0.1 s: means at τ = 0.2, 1.6, 6.4, 25.6, 102, 410, 1,640 and 6,550 s (shifts
1, 4, 6, 8, 10, 12, 14 and 16) and jitters at 6.4 and 102 s (shifts 6 and 10): 17 units, 44 bytes of state.
