# n³'s architecture: the direction

Written 21 Nov 2026, after a review of where n³ had drifted; rewritten 27 Nov 2026 from what serial-experiments had
settled since. This is the direction, not the spec: `spec/` stays the authority for what runs, and each part below
becomes spec through its experiment, spec first and tests before code. Decisions 24 to 29 (`docs/decisions.md`)
record it in short; the roadmap (`docs/ROADMAP.md`) orders the work. Every part is marked by how it stands:
**settled** (runs agree, under a reader a device could have where accuracy is the claim), **open** (with the
serial-experiments job that decides it) or **parked**.

## 0. Why this document

n³ was meant to be networks of small nodes that perceive, learn and repair themselves, and that together do more than
any of them alone. What it had become, by 21 Nov 2026:

- **A conv classifier with operations around it.** The core was fixed to conv layers, inherited from
  `k-winners-taking-all`, where they did well on digits and sound, and the first sensor that was not an image (the
  photoresistor) was about to be bent into that core as an image of one row.
- **A network that assumes clones.** The receiver averages codes unit by unit (`arithmetic.md` 7), peer deviation
  compares them unit by unit (12) and the shim translates a newcomer into the group's code. All three need every
  sender to share one code space, so different cores looked no better than clones: the architecture, not the
  evidence, kept them cloned.
- **Learning that happens on the host.** Cores, heads, calibrations and projections were all fitted on a PC.
- **Experiments chosen because they were measurable, not because they led somewhere.**

The runs since (27 Nov 2026) moved the centre of gravity further than the first redirect did. The adapting parts of
a colony that survive a reader a device could have are **its reader and its membership**, not its nodes' encoders:
cheap, different, fixed nodes; a reader that rescales what they send and learns from corrections; and a structure
rule that adds and removes whole nodes. So conv is one encoder kind, frozen as it is, and n³'s work goes to what
comes after the units.

**The test for every piece of work** (decision 29):

1. Does it make a node more flexible on its own, or the network more of a whole?
2. Does it run on a device, or end on real data?
3. Is it something nobody else has, or a step that a thing nobody else has needs?
4. Is it measured as a device would read it? A readout refitted every day on hundreds of labels is an oracle; it
   may stand beside a device's reader, never instead of it.

## 1. The claim

> A network of small devices in which every node is a complete perceiver, and whose competence as a whole exceeds
> the sum of its nodes because they **differ** and **relate**. The network adapts by changing **who is in it** and
> **how it is read**, on the devices, with no gradients crossing it and no central trainer.

What would be new, as far as the literature checked on 21 Nov 2026 shows (section 9):

- **Structure decided by relations between physically separate nodes.** A node that its neighbours already explain,
  or that no longer explains itself, leaves; a candidate that adds what the network lacks joins. Growth and pruning
  are known within one network (SET, RigL, Growing Neural Gas); driving them by relations between devices is not.
- **Diversity as a first-class property: degeneracy, not redundancy.** Many nodes that sample one world
  differently, as a fly's ommatidia do. Clones are a special case.
- **A node's published code as a contract.** What a node sends keeps its meaning; something new is learned by a new
  node, not by rewriting a published one (open: `budding`).
- **Prediction error as the one currency** for sending, health and structure.
- **Safety as what makes adaptation on the device possible**: the shadow core, the canaries and rollback.

## 2. Principles

1. **Prediction error is the currency.** A node predicts its own next state and its neighbours' states. Its errors
   decide when it sends, feed its alarms and train its predictors. Every check n³ has is already one of these
   (section 3.4).
2. **The architecture is the project's; the framework starts at the units.** A node's encoder is any kind whose
   integer rule n³ can check. n³ owns what comes after the units: codes, standardisation, predictors, relations,
   alarms, the reader, structure rules, safety, the device and the protocol.
3. **Degeneracy, not redundancy.** Nodes differ in where and how they sample. Combining them keeps what each one
   alone throws away. Codes are averaged only within a declared group of clones (settled: section 5).
4. **Encoders are small and fixed; the colony adapts around them.** A node's encoder needs no training on the device
   (leaky bank, random features) or is trained once on the host (conv), and is fixed once published. What adapts:
   the reader (rebasing, corrections), the predictors and relations (integer LMS), and the membership (nodes added
   and removed). No backpropagation on the device, none through the network (settled: sections 3.5, 4, 5).
5. **Every change can be undone.** A structural step makes a new version, keeps the old one as its shadow, stays
   within the canaries' drift and publishes a calibration update; otherwise it is rolled back. The canaries bound
   how much a change moves the outputs; they do not tell a harmful change from a useful one (settled: section 4).
6. **A node alone is complete.** Every feature works with zero neighbours. Neighbours add relations, which add
   information, diagnosis and structure signals.
7. **Bounded.** Every node has a byte budget and a per-tick operation budget, from its deployment. Growth is paid for
   by pruning. Slow work is spread over ticks, as the canary check already is (decision 14).
8. **Measured on a device's budget.** A claim about accuracy holds when a reader a device could have reads it: fitted
   once, then rebased, corrected by the feedback that exists, or nothing.

## 3. A node

```mermaid
flowchart LR
    world["World"] --> sampler["Sampler: where and how it looks (the node's view)"]
    sampler --> enc["Encoder: any kind with a checked integer rule, fixed once published"]
    enc --> units["Units (declared port)"] --> z["codes, z (standardised)"]
    z --> self["Self predictor: next z"]
    z --> rel["Relation predictors: a neighbour's z, with a delay"]
    heard["Neighbours' messages"] --> rel
    self & rel --> err["Prediction errors"]
    err --> send["Send: when the self error is large"]
    err --> alarms["Alarms: the alarm rule on each error"]
    err --> fast["Fast learning: predictors and relations (integer LMS)"]
    z --> readout["Readouts (optional): the node's own decisions, learnt from corrections"]
    send --> msg[["ports message: codes and a surprise byte"]]
    err --> worth["Its worth to the colony: structured novelty (section 4)"]
```

### 3.1 The sampler: the node's view

What part of the world the node sees and how: its placement, and a transformation (a crop, a blur, a log-polar warp,
one colour channel, a time constant for a scalar stream). The bundle declares it, so a reader and the node's
neighbours know how this node differs from them. **Settled:** the view decides what a node adds (colour views and two
eyes bring what one luminance view cannot: serial-experiments `scaling`). Later the sampler can be active: the fly's
photoreceptors contract to sample finer than their spacing (Juusola 2017) and in mirror image between the eyes to see
depth (Kemppainen 2022).

### 3.2 The encoder: any kind n³ can check, fixed once published

The encoder turns the sampler's bytes into units. It declares its port (units, segments, the largest value of
each), and n³ uses nothing else. **Settled:** cheap kinds compete and none wins everywhere (digits pick prototypes,
sound the leaky bank, glyphs conv: `genomes`); cheap untrained nodes beat trained ones of the same bytes, and
differences scale where numbers do not (`scaling`).

| Kind | Rule | Training | Fits |
| --- | --- | --- | --- |
| leaky bank | integrators `m += (x − m) >> s` at several time constants, and jitter around them | none | scalar streams, counters |
| random features | fixed int8 random projections with ReLU | none | any stream |
| prototype | units are stored prototypes, activation from an integer distance | open: fixed, or move the winner on the device | any vector stream |
| conv | today's layers (`arithmetic.md` 3-4) | on the host, once; frozen as it is | images, spectrograms |

A probe on the board's real light (21 Nov 2026) ran a leaky bank of 8 integrators and 2 jitter measures: 40 bytes of
state, no training, no window buffer. It caught every switch and covering, marked dawn as hours of gradual change
and separated lamp from daylight by its jitter. A probe, not a result: its thresholds were set looking at the data.
It is why the light node is a leaky bank.

### 3.3 Predictors and relations

- **Self predictor:** the node's next z from its present z (and a few past ones): int8 linear, fitted on the device.
  With the predictor "z stays as last sent" its error is today's send-on-change distance (`arithmetic.md` 11), so the
  present rule is the zero-order case.
- **Relation:** a predictor of a neighbour's z from the node's own z, with a delay d (0 for the same moment): int8
  linear, `mean`, `matrix`, `mult`, `shift` as the cross-modal projection already has (12). One primitive for every
  kind of relation:

| Relation | The predictor | Today |
| --- | --- | --- |
| redundant (clones) | identity, d = 0 | peer deviation |
| same event, another view or sense | learned projection into a shared space, d = 0 | cross-modal distance (CCA) |
| linked in time or by cause | learned map, d > 0 | not specified |
| independent | none | the node's own checks |

**Settled:** predicting only its own future teaches a node only what changes slowly (`currency`); signals between
nodes carry what a node alone cannot. Relations, not self-prediction, are the learning signal between nodes.

### 3.4 What the errors do

| Mechanism today | As a prediction error | What it measures (settled) |
| --- | --- | --- |
| send on change | self error against "as last sent" | change |
| novelty | residual of z outside its own subspace | new input structure: it jumps for a view given back, stays flat for a sensor wearing out, and does not move for a kind of thing the node codes like the others (`adapt`, `budding`'s probe). Not damage, not "something new" |
| stuck input | error exactly zero against "as the last input" | a stuck sensor |
| peer deviation | relation error, identity | a clone that departs |
| cross-modal distance | relation error, projection | a sense that departs |
| canaries | error against recorded outputs | how far a change moved the outputs, not whether it hurt (`life`, `adapt`) |
| liveness | error predicting a sender's next gap | silence |

The alarm rule (13) stays as it is and runs on any of them.

### 3.5 Fast learning on the device

- **Readouts from corrections:** mistake-driven, as the perceptron: a correction ("wrong") is a mistake with a known
  right answer, silence is no update. **Settled:** a readout fitted once and corrected on its mistakes, 20
  corrections a task a day, read better than a readout refitted every day on 600 labelled moments a task (`meaning`).
  Feedback goes to the reader first: sent to the nodes it added 0.2 points and drift (`system`).
- **Predictors and relations:** integer least mean squares on z, one step per event, a step size from the deployment,
  bounded and spread over ticks. **Open:** stability in fixed point over months of a stream (measure first).
- **Calibration in place:** as now (decision 4); the receiver's rebasing (section 5) is its counterpart on the side
  that reads.

### 3.6 The message

As now (header, codes, two per byte), plus a surprise byte: the self error, scaled like confidence, as information
a reader may use. When a node's published code changes (a structural step), it publishes a calibration update and
receivers rebuild their tables, as after any core change today (protocol kind 3).

## 4. Structure: membership, not units

The colony's slow time scale. A node's encoder stays as published; the colony changes which nodes it has.

```mermaid
flowchart TB
    night["Night"] --> score["Each node's worth: predicted by its own past, not by its neighbours"]
    score --> due{"A node below the bar two nights running?"}
    due -- yes --> act["Act on it: remove, move, quarantine or resample (open: diagnosis)"]
    due -- no --> grow{"A candidate (another view, another kind) clearly better than the weakest?"}
    grow -- yes --> swap["Grow or swap"]
    grow -- no --> keep["Nothing tonight"]
    act --> step["One step a night, through the shadow and the canaries"]
    swap --> step
```

**Settled:**

- **The rule: structured novelty**, `R²(own past → now) × (1 − R²(neighbours → now))`. With no labels it grew colonies
  4.8 points over a fixed population of the same bytes and 7.4 over random structure, within 1-1.5 of a rule with
  labels, under 10 of 12 settings (`assembly`, `sweep`). It also **repairs**: after a change in the world it kept
  the colony 1.0-2.5 points above itself frozen, and it removed the nodes on a blind camera, a slowly worn one, and
  colour views
  made redundant by grey, with no labels and no detector (`adapt`).
- **One structural step a night**, fixed: one is as good as three, and steps driven by surprise add nothing (`sweep`,
  `adapt`).
- **Links are random and kept** (decision 28): each node relates to k neighbours drawn at random, redrawn when one
  goes. Learned wiring read at or below random in every test, while hearing some sources mattered (`assembly`,
  `sweep`, `adapt`, `audit`).
- **Every step is a core change** (principle 5).

**Open, with the job that decides it:**

- **The scope** of "neighbours": the device's own nodes, or those plus a few relations to other devices; and **the
  action** on a failing node (remove and give its place to another device, quarantine until it scores again, or
  move it to another view): `diagnosis`.
- **Something new by a new node** (a node buds: a copy learns the new thing, the parent keeps its meaning, the rule
  decides who stays), against teaching every node or the reader alone: `budding`. Its trigger is feedback that names
  something never seen, since no label-free signal saw a withheld class in that world.
- **Death by damage** (a node that predicts its next moment worse than its own past did) against the rule's inward
  half doing the same job: `diagnosis`.

**Parked:** growing and pruning units inside a node's encoder; a node whose encoder learns on the device (slow
learning); bundles that divide across devices. They move if `budding`, `gate` or `transfer` show that changing a
published encoder pays on a device.

## 5. The network as a whole

**Relations replace groups (settled).** The receiver averages unit by unit only within a declared group of clones.
Different senders are combined by concatenation, by projection into a shared space (the reserved message kind 4), or
at the level of decisions. Never by averaging codes that mean different things: averaging features across different
nodes cost in every growing colony that tried it (`adapt`).

| Mechanism | Status |
| --- | --- |
| Complementarity: different samplers keep what each invariance drops | **settled**: 32 different cheap nodes 0.665 against 32 siblings 0.521; diversity beyond what complements buys nothing (`scaling`, four series) |
| Relational quantities: depth and motion exist only between views | **settled** for depth from two eyes (`scaling`) |
| Co-learning without labels | **open**: averaging-based forms cost in a growing colony; the relation form (each node predicts its peers' codes) reads as well or better, and adds nothing over a node anchored to its published self (`audit`, `meaning`) |
| Teaching: an elder's outputs as a newcomer's target | **settled** as a cheap start for a newcomer (beats 200 labels, `teaching`); read only by a daily-refitted readout so far |
| Diagnosis by broken relations | **open**: `diagnosis` |

**The reader.** It reads units (and surprise bytes, relation errors and health where they help) and decides. Two
things settled (`meaning`):

- **Rebasing:** it standardises each sender's units by their recent statistics before reading, so a change that
  moves every moment alike (dim light, a sensor's gain) is taken away: with it a readout fitted once read a fixed
  colony as well as a readout refitted daily on thousands of labels, and lost nothing on ordinary days. 32 numbers a
  node.
- **Corrections:** it learns its readout from corrections on its mistakes (3.5); a newcomer gets weights of its own,
  learnt the same way.

**Open:** whether rebasing by running statistics (a device's, trailing a change) holds what rebasing by a day's batch
showed, and **where the reader sits**: one reader of every code, every node voting, or each device reading its own
nodes and the devices voting (`diagnosis`).

**What travels:** codes, surprise, calibrations, decisions, heartbeats, and later bundles (signed, once the security
design exists). Never gradients.

## 6. What stays, what changes, what is parked

| Stays | Changes | Parked |
| --- | --- | --- |
| integer rules, spec first, golden vectors, bit-exact runtimes | the conv core becomes one encoder kind behind a declared port, frozen | encoders that learn on the device |
| codes, z, published calibration, the alarm rule | the head becomes an optional readout on a declared port, learnt from corrections | units grown inside a node |
| shadow, canaries, rollback, the input check | unit-by-unit averaging only within a group of clones | nodes that divide across devices |
| liveness, the device and its Rhythm Machine, the port layer | the reader rebases each sender's units and learns from corrections | training a conv core from scratch on the host |
| deployment files and derived settings (decisions 16, 21, 23) | peer deviation and cross-modal distance become relations; delayed relations join them | |
| a node alone is complete (decision 10) | the colony adapts by membership: nodes added and removed by structured novelty, one step a night; links random and kept | |

## 7. Order of work

Each step is spec, vectors from procedural inputs, Python, C, tests first.

1. **The encoder interface:** a core section that names its kind and declares its port; the head an optional
   readout on a declared port. Conv moves behind it with `node_v1` unchanged bit for bit.
2. **Encoder kinds that need no training:** the leaky bank first (the light node), then random features.
3. **The reader:** rebasing of each sender's units by running statistics, and a readout learnt from corrections.
4. **Relations and the self predictor:** peer deviation and cross-modal distance re-expressed as relations with their
   vectors unchanged; the delay; the surprise byte; send on self error.
5. **Membership:** structured novelty per node, one step a night, through the shadow and the canaries. Its scope and
   actions after `diagnosis`; new nodes for new things after `budding`.
6. **The network:** random links that are kept; where the reader sits after `diagnosis`.

light-habit stays the first real board, the test bed of a node alone: a leaky-bank light node and a reader per LED
learning from presses, on a real stream.

## 8. Open questions

| Question | Decided by |
| --- | --- |
| Where the reader sits: one reader of every code, every node voting, or per-device readers voting | serial-experiments `diagnosis` |
| Rebasing by running statistics on a device, against a day's batch | `diagnosis` |
| The scope of the structure rule (device, device plus relations) and the action on a failing node | `diagnosis` |
| Something new learnt by a new node (budding), by every node, or by the reader alone | `budding` |
| Whether a node should skip learning when the world shifted, and whether node learning pays on a device at all | `gate`, then `transfer` (a world whose new things are new to the nodes) |
| Integer LMS stability over months of a stream | a measurement on recorded streams, before specifying |
| How receivers and relations re-fit after a published code changes | partly answered: anchor to the published self, rebase at the receiver; the rest with membership |
| A unit's use by neighbours, which its node cannot see | redundancy alone (what a node hears) may be enough: the structure rule needs nothing to travel back |
| Budgets: operations of a structure step per tick, flash wear | measured on the board |
| Active sampling: when a jittering sampler pays for its energy | later |

## 9. Prior art and where n³ differs

Checked on 21 Nov 2026; a search, not a survey. Nothing found combined growth and pruning decided by relations
between separate devices, with integer rules and rollback.

| Work | What it does | Where n³ differs |
| --- | --- | --- |
| SET (Mocanu et al. 2018), RigL (Evci et al. 2020) | prune small weights, regrow at random or by gradient, within one network on a host | whole nodes, on the devices, no gradients, decided by neighbours' redundancy |
| Growing Neural Gas (Fritzke 1995) | insert units where accumulated error is largest, on a timer | nodes added where the network lacks something, within a budget, with rollback |
| On-device training under 256 KB (Lin et al. 2022) | sparse backpropagation on a microcontroller, one device | structure, not weights; many devices; no backpropagation |
| Structural plasticity on BrainScaleS-2 (2019) | local rewiring on one analog chip | across devices, with health checks and rollback |
| Deep ensembles (Fort et al. 2019) | diversity from random seeds, outputs averaged centrally | diversity from sampling, combined by relations |
| Co-training (Blum and Mitchell 1998) | two views label each other, one machine | many views, on devices, through relations |
| Xiao et al. 2021 | one backbone, a head per invariance, concatenated | the invariances spread over separate nodes and devices |
| Degeneracy (Edelman and Gally 2001) | different elements, same function, as biology's robustness | taken as a design rule for a network of devices |
| Batch-norm adaptation to a new domain (AdaBN; from memory) | re-estimate normalisation statistics on the new domain's data | the same idea at the reader, per sender, from running statistics on a device |

References: Juusola et al., eLife 6:e26117 (2017); Kemppainen et al., PNAS 119:e2109717119 (2022); Krogh and
Vedelsby, NIPS 7 (1995); Xiao, Wang, Efros and Darrell, ICLR (2021); Fort, Hu and Lakshminarayanan, arXiv:1912.02757;
Padmanabhan and Urban, Nat. Neurosci. 13:1276 (2010); Perez-Nieves et al., Nat. Commun. 12:5791 (2021); Edelman and
Gally, PNAS 98:13763 (2001); Blum and Mitchell, COLT (1998); Mocanu et al., Nat. Commun. (2018); Evci et al., ICML
(2020); Fritzke, NIPS 7 (1995); Lin et al., NeurIPS (2022); Billaudelle et al., arXiv:1912.12047. From memory, not
checked in this session: AdaBN (Li et al.), neural superposition (Kirschfeld 1967), the Hassenstein-Reichardt motion
detector.

## 10. One life, four loops

The mechanisms above form one structure, not a list: **a colony lives through four nested loops, driven by one
currency (prediction error), within one budget (bytes and operations), under one guard (the shadow and the
canaries).**

| Loop | When | What changes | Stands |
| --- | --- | --- | --- |
| tick | every tick | nothing is learnt: nodes perceive, predict themselves and their neighbours, send on surprise | the protocol as it is; relations to come (section 7, 4) |
| day | per event | the reader: rebasing, corrections on mistakes; predictors and relations by LMS | settled for the reader (`meaning`); open for LMS in fixed point |
| night | when idle | the membership: one structural step through the guard | settled for the rule (`assembly`, `sweep`, `adapt`); scope and action open (`diagnosis`) |
| generation | across nodes | newcomers: candidates of other views and kinds, taught by their elders; children for something new | teaching settled as a start; budding open (`budding`) |

A mechanism that adds nothing to the others under several conditions leaves the structure; one that a run shows
pays joins it. The serial-experiments series hold the evidence; this section changes with it.
