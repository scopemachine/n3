# n³'s architecture: the direction

Rewritten 27 Nov 2026 around one split: **n³ starts at the units.** How a node turns what it senses into units is a
plug-in's business; everything from the units on is n³'s. This is the direction, not the spec: `spec/` stays the
authority for what runs, and each part becomes spec through its experiment, spec first and tests before code.
Decisions 24 to 41 (`docs/decisions.md`) record it in short; the roadmap (`docs/ROADMAP.md`) orders the work. Every
part is marked by how it stands: **settled** (runs agree, under a reader a device could have where accuracy is the
claim), **open** (with the serial-experiments job that decides it) or **parked**.

## 0. Why this document

n³ was meant to be networks of small nodes that perceive, adapt and repair themselves, and that together do more
than any of them alone. It is still shaped by its first implementation: a conv classifier from
`k-winners-taking-all`. Its kinds of encoder are written into n³'s source and spec, so a new kind of node means
changing n³. Projects were to design and train their nodes, and ship them as bundles n³ checks layer by layer. Every
node carries a head of its own, and nodes are typed by what the first ones were (imagery, sound).

Nothing n³ does after the encoder needs any of that. The reader rescales and reads **units**; the structure rule
scores **units**; relations predict **units**; the alarms, the stuck rule and the canaries watch **units**. The runs
since 21 Nov say the same from the other side: the parts of a colony that adapt and hold up on a device are its
reader and its membership, never the inside of its encoders. So n³ draws its line at the units, and holds it.

**The test for every piece of work** (decision 29): does it make a node more flexible alone or the network more of a
whole; does it run on a device or end on real data; is it something nobody else has, or a step that such a thing
needs; is it measured as a device would read it.

## 1. The claim

> A network of small devices in which every node is a complete perceiver, and whose competence as a whole exceeds
> the sum of its nodes because they **differ** and **relate**. The network adapts on the devices, with no gradients
> crossing it and no central trainer: **how it is read** follows the world, **whom it listens to** follows the health
> of its sensors, and **what it covers** grows when a sensor or a view it lacks arrives. **Any way of sensing can
> join**, because n³ asks of a node only what it sends.

What would be new, as far as the literature checked on 21 Nov 2026 shows (section 10):

- **Health and structure decided by relations between physically separate nodes**: a node that no longer follows on
  from itself, or tells its neighbours nothing, is named, and its device stops listening to it until it recovers; a
  candidate that covers what the network lacks joins.
- **A health report as a product**: which sensor of which device is dead or wearing, from the nodes' own codes, with
  no labels and no model of the sensor; useful to whoever maintains the devices whether or not the colony acts on it.
- **Degeneracy, not redundancy**: many nodes that sample one world differently, as a fly's ommatidia do.
- **An open front**: encoders of any kind, by anyone, under one contract, in one colony.
- **A node's published code as a contract**: what it sends keeps its meaning.
- **Prediction error as the one currency** for sending, health and structure.
- **Safety as what makes adaptation on the device possible**: versions, the shadow, the canaries and rollback.

## 2. The split

```mermaid
flowchart LR
    subgraph PROJECT["A project states: its deployment file"]
        IN["inputs: kind, range, rate, place"]
        OUT["outputs: the decisions it wants, when, where"]
        FB["feedback: corrections, for which output"]
        TB["timing and budget, per device"]
    end
    subgraph FRONT["Plug-ins, by anyone: a node's front"]
        SA["sampler: bytes to bytes (a view)"]
        EN["encoder: bytes to units (a declared port)"]
    end
    subgraph N3["n³: everything from the units on"]
        Z["codes: standardised, rebased"]
        PR["predictors and relations: the errors"]
        HE["health, per device: the report, mute and reinstate;<br/>alarms, stuck, liveness"]
        RE["the reader: decisions from codes, learnt from feedback"]
        ME["membership: grows for coverage"]
        SF["safety: versions, shadow, canaries, rollback"]
        PC["protocol and clock"]
    end
    IN --> SA --> EN --> Z
    Z --> PR & HE & RE & ME
    PR --> HE
    FB --> RE
    RE --> OUT
    HE -- "the report" --> OUT
    HE -. "mutes and reinstates" .-> RE
    ME -. "proposes nodes" .-> EN
    TB -. "budgets" .-> ME
```

| Party | Owns | Through | n³ checks |
| --- | --- | --- | --- |
| **n³** | standardisation, codes, rebasing, predictors and relations, health, the reader, membership, safety, the protocol, the clock | its spec, its runtimes (Python, C), its golden vectors | itself, bit for bit across runtimes |
| **A plug-in author** | how bytes become a view (a sampler) or units (an encoder): conv, a leaky bank, random features, prototypes, anything | the **front contract** (section 4), registered without changing n³ | its behaviour at the boundary: declared port and ranges, budget, determinism, its own vectors |
| **A project** | what is sensed, what is decided, what feedback exists, how fast, within what budget, on which devices | the **deployment file** (section 3) | the file: stated, in range, within the boards' limits |

**Settled** that n³'s side needs nothing but units: every mechanism the runs kept reads codes alone (sections 5-6).
What a plug-in can and cannot be trusted to do is the price of the split (section 4, "What the split costs").

## 3. What a project states

The deployment file is the project's whole interface to n³. Rules as now (`spec/deployment.md`): TOML, times in
seconds, never ticks; what is not stated is absent, never defaulted; n³ reads only its own keys.

| The project states | For example | n³ derives |
| --- | --- | --- |
| **inputs**: kind, range, rate, rest range, placement | a photoresistor, 0-4095, 10 Hz, on board A | which samplers and encoders can serve it; the stuck rule; rebasing's window |
| **outputs**: each decision wanted, its classes or values, when it is needed, where it goes; where the health report goes | LED 1 on or off, on change, to its pin; the report to the USB log | a reader per output; the report (6.3) |
| **feedback**: which corrections exist, for which output, how often | button 1 corrects LED 1, a few presses a day | how the reader learns |
| **commissioning**: when its sensors are known to be good | the first 7 days after installation | each node's healthy baseline, against which the report measures severity (6.3) |
| **timing**: reaction time, tick | confirm a change within 30 s; 100 ms ticks | alarm windows, step budgets |
| **budget**: bytes, operations per tick (later energy), and bytes kept across nights, per device | 64 KB, 20 ms of 100, 128 KB of flash | how many nodes, which candidates fit; natural or corrections (6.2) |
| **devices**: which board has which inputs and outputs | board A: light, LED 1, LED 2 | where nodes and readers run |
| **plug-ins** offered | `leaky-bank`, `random-features` | the candidates membership may try |

A project does not design nodes, wire them or train them. It may offer a plug-in of its own (an encoder trained on
its data, say) as one more candidate; n³ treats it as any other.

## 4. The front contract: samplers and encoders as plug-ins

A node's front is a sampler and an encoder. Both are plug-ins under one contract; n³ ships a standard set under the
same contract and holds no kind in its own source.

**A plug-in declares:**

- its identity: a name, a version, and the hash of its parameters (a published front is a contract: same identity,
  same behaviour);
- what it takes: an input kind (scalar stream, vector, image, sound) and shape;
- what it gives: a sampler, bytes of a declared shape; an encoder, its **ports** (units per port, the largest value
  of each);
- its sizes: parameter bytes and state bytes, fixed;
- its cost: operations per step, worst case.

**A plug-in provides:**

- `open(parameters)`; `step(input, state) → output`: deterministic, integer at its output, within the declared
  ranges, using only the buffers n³ hands it, no allocation;
- optionally `propose(seed) → parameters`: a new candidate of its kind, so membership can try nodes on the device (a
  leaky bank's time constants, random features' projections; a trained conv can only offer variants it shipped with);
- optionally `learn(target, input, state, parameters)`: move towards a code n³ supplies. Used only if budding or
  teaching show they pay (section 6.5); n³ decides when and towards what, the plug-in how;
- its own golden vectors: inputs and the outputs they must give.

**n³ checks**, at the boundary:

- a conformance harness runs the plug-in on its vectors in every runtime it claims, bit for bit;
- at run time, an output outside its declared range is an error, never a crash, and the node's card flags the front
  until it changes front (decision 33);
- the worst tick is measured with the plug-ins in place, as now;
- parameters and state are **opaque**: n³ versions, signs, stores and rolls them back without reading them.

In the bundle, a node's front is a generic header (identity, ports, sizes, cost) and an opaque blob; a runtime that
lacks the plug-in refuses the bundle, naming it. In C a plug-in is a table of functions linked in, and a runtime offers
its set when it opens a node; in Python a registration call. No plug-in needs a change to n³.

**The standard set** (n³ ships them; all **settled** as worth having by the runs, none as best everywhere: `genomes`,
`scaling`):

| Plug-in | Front | Trained | `propose` |
| --- | --- | --- | --- |
| leaky bank | integrators `m += (x − m) >> s` at several time constants, and jitter | none | time constants from a seed |
| random features | fixed int8 random projections with ReLU | none | projections from a seed |
| prototype | integer distance to stored prototypes | open | prototypes drawn from recent input |
| conv | today's layers, frozen as they are | once, on a host | variants it shipped with |
| standard samplers | crop, blur, one colour channel, log-polar, frame difference; for a scalar stream, time constants and differences | none | parameters from a seed |

**Settled** for fronts: cheap untrained fronts beat trained ones of the same bytes, and differences scale where
numbers do not (32 different cheap nodes 0.665 against 32 siblings 0.521, `scaling`); the view decides what a node
adds (`scaling`). A probe on the board's light (21 Nov 2026) ran a leaky bank of 40 bytes with no training that
caught every switch and covering; a probe, not a result.

**What the split costs.** n³ promised bit-exact runtimes and robustness for every kind because it owned every rule.
Now it promises them for its own side, and for a plug-in only what the boundary enforces: declared ranges, n³'s
buffers, a measured budget, the plug-in's own vectors. A careless plug-in can still overrun a tick; the watchdog and
the measured worst tick catch it, nothing prevents it outright. That is the price of an open front, and the reason
the standard set ships with n³.

## 5. A node, as n³ sees it

```mermaid
flowchart LR
    front["Front (plug-ins): sampler and encoder"] --> units["Units (declared ports)"]
    units --> z["Codes, z: standardised by the published calibration"]
    z --> self["Self predictor: next z"]
    z --> rel["Relation predictors: a neighbour's z, with a delay"]
    heard["Neighbours' codes"] --> rel
    self & rel --> err["Prediction errors"]
    err --> send["Send when the self error is large"]
    err --> alarms["Alarms: the alarm rule on each error"]
    z --> msg[["Message: codes and a surprise byte"]]
    z --> worth["Its worth to the colony (section 6.5)"]
```

### 5.1 Codes

Units become codes by the node's published calibration (decision 4): standardised, packed two per byte, sent as now.
The calibration is part of the node's published contract; it changes only through a structural step, with a
calibration update so receivers rebuild their tables.

### 5.2 Predictors and relations

- **Self predictor:** the node's next z from its present z: int8 linear, fitted on the device. With "z stays as last
  sent" its error is today's send-on-change distance (`arithmetic.md` 11), its zero-order case.
- **Relation:** a predictor of a neighbour's z from the node's own z, with a delay d: int8 linear (`mean`, `matrix`,
  `mult`, `shift`, as the cross-modal projection has, 12). One primitive for every relation:

| Relation | The predictor | Today |
| --- | --- | --- |
| redundant (clones) | identity, d = 0 | peer deviation |
| same event, another view or sense | learned projection into a shared space, d = 0 | cross-modal distance |
| linked in time or by cause | learned map, d > 0 | not specified |
| independent | none | the node's own checks |

**Settled:** predicting only its own future teaches only what changes slowly (`currency`); signals between nodes
carry what a node alone cannot. Predictors learn by integer LMS, one step per event, bounded per tick; **open**: its
stability in fixed point over months (a measurement before the spec), and whether a learned predictor adds to what
the fixed ones and the structure rule already catch (section 9). Until both are answered, relations are the fixed
kinds (identity, a published projection, d = 0) and the self predictor its zero-order case.

### 5.3 What the errors do

| Mechanism | As a prediction error | What it measures (settled) |
| --- | --- | --- |
| send on change | self error against "as last sent" | change |
| novelty | residual of z outside its own subspace | new input structure: it jumps for a view given back, stays flat for a sensor wearing out and for a kind of thing coded like the others (`adapt`, `budding`'s probe) |
| stuck input | error exactly zero against "as the last input" | a stuck sensor |
| peer deviation | relation error, identity | a clone that departs |
| cross-modal distance | relation error, projection | a sense that departs |
| canaries | error against recorded codes | how far a change moved what a node sends, not whether it hurt (`life`, `adapt`) |
| liveness | error predicting a sender's next gap | silence |

The alarm rule (13) runs on any of them, unchanged.

### 5.4 A node alone

Every feature works with zero neighbours (decision 10): a node with a reader over its own codes is a complete
perceiver, with its self predictor, its alarms and its safety. Neighbours add relations, which add information,
diagnosis and structure signals.

## 6. The colony, as n³ runs it

A colony has four levels, and each mechanism the runs kept lives at one of them. A sensor fault hits every node of a
device at once, so its evidence and its remedy live at the device: the level decision 9 already made one for time
(one tick, one heartbeat; its senders live and die together) is the one health uses.

| Level | Does | Stands |
| --- | --- | --- |
| **node** | publishes its code, a contract (5.1); predicts itself; is scored by its own past and through its relations | settled (`meaning`, `diagnosis`) |
| **device** | owns its sensors, its clock and its heartbeat; names a dead sensor from its nodes' flags, mutes it and listens again when it recovers (6.3); hosts readers | settled for health (`health`: muting the device's sensor beat muting node by node, +0.2 to +0.4, every seed but one) |
| **colony** | links drawn at random and kept (6.1); grows for coverage (6.5); keeps no hiring rule for health | settled (`succession`, `health`); growth for coverage open |
| **reader** | rebases, refits from corrections, takes up newcomers (6.2); one reader of every code, or one per device and a vote | settled; where it sits open (9) |

### 6.1 Relations replace groups (settled)

The receiver averages codes unit by unit only within a declared group of clones. Different senders are combined by
concatenation, by projection into a shared space, or at the level of decisions. Never by averaging codes that mean
different things: averaging features across different nodes cost in every growing colony that tried it (`adapt`).
Links are drawn at random (k neighbours, 2 to start), kept, and redrawn when one leaves: learned wiring read at or
below random in every test, while hearing some sources mattered (`assembly`, `sweep`, `adapt`, `audit`).

### 6.2 The reader: outputs from codes, learnt from feedback

A reader per declared output reads the codes of the nodes it hears and decides. **Settled** (`meaning`):

- **rebasing**: it standardises each sender's units by their recent statistics before reading, so a change that
  moves every moment alike (dim light, a sensor's gain) is taken away; with it a readout fitted once read a fixed
  colony as well as one refitted every day on thousands of labels, and lost nothing on ordinary days. 32 numbers a
  node;
- **corrections**: it learns from corrections on its mistakes (mistake-driven, as the perceptron: a correction is a
  mistake with a known right answer, silence is no update); 20 corrections a task a day read better than a readout
  refitted daily on 600 labelled moments a task. **Feedback goes to the reader first**: sent to the nodes, it added
  little and moved them;
- **newcomers** (decision 35): a node the reader has never heard is taken up on its first night: its code is
  regressed on what the colony sent before it (no labels), and its class meaning is taken from the reader's own
  decisions on that night's moments; corrections then refine it. Learning a newcomer from corrections alone, or
  reading it through the slot of the node it replaced, cost a changing colony 3 points more (`newcomers`); being told
  the truth adds 1.3 at most;
- **mutes** (decision 38): when its device mutes a sensor, the reader refits from its statistics without the muted
  nodes the same night, and with them when they are heard again. Read as silence, a muted camera cost a robot's
  controller 7.7 worse events a lap on every calm day it stayed muted; refitted, the day after each fault cost
  nothing (`route`);
- **natural** (decision 36), the default: each night the readout is refitted from running statistics of the codes and
  the corrections, each class weighing what it weighed in youth and a new class an even share, no moments kept. It
  names a class youth never showed from 20 corrections a task a day (+19 to +21 on the new classes) and costs at
  most 0.3 where nothing is new, in drawn and rendered worlds (`overnight`, `transfer`). A device that cannot keep
  those statistics across nights is configured for corrections alone. They are, per output, a gram per class over the
  units the reader hears: classes × (units + 1)² numbers, 16,641 a class for 8 nodes of 16 units, 2,401 for one
  device's 3 nodes.

**Outputs that act** (decisions 39 and 40): an output whose action changes what its own nodes sense next, such as a
robot's steering, a turn rate every tick read from the codes. It learns from a correction the tick it comes: a robot
made 1.4 worse events a lap from 25 corrections taken at once, 6.5 from 137 refitted at night, 2.8 with the right
turn given at every moment and refitted at night; on new seeds corrections at once cut worse events 85 % (`route`,
`reroute`). Its device's own sensors can be feedback that needs no person: the side it erred on (a line sensor, a
bumper) cut worse events by 57 % and 74 %, while "worse" alone taught nothing; beside a person's corrections the side
adds nothing. Rebased all the time by its own recent codes, which are statistics of its own driving, it lost 6 to 11
worse events a lap in calm; behind a gate that opens only while every camera's codes have moved together from youth's,
mapped back to youth's scale, rebasing cut dim's cost 82 % in every seed, cost nothing elsewhere, and the gate opened
on no other day (`route`, `reroute`). A reader that learns at once takes a mute up by itself. **Open:** learning at
once can drift where calm days do not test it: in 6 of 34 lives a controller that learnt at once turned at its limit
on a returning dim, never the first; none of 7 that also refitted at night did, at the price of some of the day's
fixes (`reroute`); how often a known change must come back for the night's fold to pay.

**Settled against:** rebasing by the day before's moments (a device's running statistics trailing the world by a
day) cost 1 to 2.3 points over a life in the drawn world and 4.4 in rendered pictures against the day's own moments,
3 on a change's first day (`diagnosis`, `transfer`). **Open:** how short the window must be; every world so far changes
once a day, so one that changes within a day decides it. **Where the reader sits**: each
device reading its own nodes and the devices voting leads during a sensor fault (a broken camera is one vote of
three), one reader of every code leads in calm (`diagnosis`); a layout that uses the devices' vote while a device's
codes leave their range is a candidate; a reader per device also keeps natural's statistics smaller by the square of
the share of units it reads. Natural is slow on a small budget: at 5 corrections a day a new class takes about 8 days
to read at half a daily refit's level (`transfer`). A take-up is not undone when its newcomer leaves: stand-ins that
came and went cost a reader that took them up 2.4 to 3.3 points for days after they left, natural without take-ups
nothing (`wear`); with no swaps and no stand-ins newcomers come only with growth, but the take-up should still be
reversible.

### 6.3 Health

The alarm rule on every error (5.3), liveness, the stuck rule, quarantine and blame as specified, all on codes and
gaps. Health is an output too: events and a health card, for the project and for the colony.

**Health is the device's** (decision 34). Each night every node is scored by the membership rule's two halves (6.5)
and by its relevance (does it predict anything its neighbours will send?):

- **the report**: a node is flagged when its worth stays below the bar two nights, or is zero; its class is *damage*
  (it no longer follows on from itself), *redundant* (it repeats its neighbours: the world changed, as when colour
  goes) or *unrelated* (it tells its neighbours nothing: relational, not damage; a healthy sensor that sees what no
  neighbour sees would score so); a **sensor** is reported when two or more of its device's nodes are flagged as
  damage; severity is how far a node's worth fell below its own first week. The report names a dead camera on its
  device the night it fails, raises no false report in calm, clears the night it is repaired, and names a flickering
  one on every bout (`health`, `wear`). **Wear** is graded, not flagged: a sensor's severity follows its noise
  (Spearman 0.94), and a **warning** (severity at a level two nights running) comes a week before the sensor is
  useless, where no flag ever comes (`wear`). The report is an output for the project (which sensors to replace)
  whether or not the colony acts on it;
- **the remedy**: the device mutes a dead sensor (its nodes stop sending) at once, on a zero, and listens to it again
  when its nodes score again, and every reader takes the mute up (decision 38); no node is hired for health. The mute
  comes within the day, at the first window of 250 scored moments in which two of a sensor's nodes score zero, where
  the budget covers it (decision 41): a fault's first day fell 83 to 85 % (`reroute`). +2.0 to +2.6 over a life under every reader a device can
  have, on short and ten-day outages and a flickering sensor alike; waiting two nights loses most of it; stand-ins,
  successors and swaps cost more than they save, because every newcomer is a node the readers must learn, and a
  ten-day outage is not long enough to change that (`health`, `wear`, `succession`, `newcomers`). **Wear is not
  muted** (decision 37): on the warning it cost in calm, and at a severe level it gained 0.6 on the worst days for 0.5
  lost in calm. A sensor that relapses is trusted again as quickly, since each relapse is named the night it begins.

**Open:** the report reads the colony's own mutes as damage: a node whose neighbour is muted scores lower, so the
warning falls on healthy sensors (on a colony that never acts 3.6 warnings per 100 calm device-days, most inside the
commissioning week its baseline is drawn from; 11 to 15 where the colony mutes; sensor reports stay at zero). A severity
measured against a baseline of the same scope, and a baseline closed before it is used, then muting severe wear again:
parked while nothing acts on a warning (section 9 names when they come back). Listening again as soon as a sensor's
report clears goes with them: the wait costs the first good day after each breakdown (6 to 9 points that day). Outages
of weeks, where a stand-in's shrinking cost might turn (under natural, -2.3 on an outage's third day, -0.8 on its
tenth).

### 6.4 Safety

Every change to what a node sends (a new front, a new calibration, a structural step) makes a new version, keeps the
old one as its shadow, stays within the canaries' drift and publishes a calibration update, or it is rolled back. A
front's parameters and state are opaque blobs, so the machinery is the same for every plug-in. **Settled:** the
canaries bound how far a change moves what a node sends; telling a harmful change from a useful one is a separate
question, between nodes (`diagnosis`).

### 6.5 Membership: the colony chooses its nodes

The colony's slow time scale: a node's front stays as published; the colony changes which nodes it has.

```mermaid
flowchart TB
    night["Night"] --> score["Each node's worth: predicted by its own past, not by its neighbours;<br/>and its relevance"]
    score --> health["Health (6.3): the report; a dead sensor muted by its device, reinstated when it scores again"]
    score --> grow{"A view or sensor the colony lacks, above the grow bar, with room?"}
    grow -- yes --> add["Grow: one node, through the safety machinery"]
    grow -- no --> keep["Nothing tonight"]
```

**Candidates** are fronts the colony could add: a sampler and an encoder from the plug-ins the project offers, with
parameters from `propose`, within the device's budget.

**Settled:**

- **The rule, structured novelty:** `R²(own past → now) × (1 − R²(neighbours → now))`, on codes. With no labels it grew
  colonies 4.8 points over a fixed population of the same bytes and 7.4 over random structure, within 1-1.5 of a
  rule with labels, under 10 of 12 settings (`assembly`, `sweep`). It also **sees faults**: it dropped the nodes of a
  blind camera, of a slowly worn one, and colour views made redundant by grey, with no labels and no detector, and
  kept the colony 1.0-2.5 points above itself frozen after a change (`adapt`). On a device its scores are health's
  evidence (6.3): acting on them by replacing nodes cost more than it saved (`diagnosis`, `succession`, `transfer`).
- **One structural step a night**, fixed (`sweep`, `adapt`).
- **The scope**: a node's device-mates and two relations to other devices score as well as every node, within a
  night for every fault (`diagnosis`).
- **Repair is health's, not membership's** (decision 34): a failing node is muted and reinstated (6.3), not removed
  and replaced. **No swaps**: replacing a healthy member with a slightly better candidate cost 4 to 16 points in calm
  under every reader a device can have, half of it newcomers the reader did not know, half the churn itself
  (`diagnosis`, `newcomers`, `succession`). Membership grows for coverage only: a view or a sensor the colony lacks.
- **Relevance gates the worth**: a node that predicts nothing of its neighbours' next codes (structured junk, which
  the two halves rank first) is worth nothing; the gate sits below every healthy node (`succession`).

**Open:** growth for coverage, a sensor that arrives (`long-life`, then real streams); something new is the reader's
first: a reader that names a class it never saw from a few corrections exists (natural, decision 36), and whether a
new node then adds anything waits for something the nodes themselves have not seen (the notice probe found the drawn
world's new classes to be new names over familiar features).

**Parked:** fronts that learn on the device (`learn`): changing a published front added nothing under a device's
reader in four tries in a closed world (`audit`, `meaning`, `gate`, `memory`) nor in rendered pictures (`transfer`);
its next chance is an open life (`long-life`'s node-learning factor) and real streams. Nodes that divide across
devices.

### 6.6 Protocol and clock

What travels: codes, surprise, calibrations, decisions, heartbeats, and later bundles (signed, once the security
design exists). Never gradients, never a front's insides. The device and its Rhythm Machine keep the clock: one tick
per device, sub-rhythms for nodes with other time windows later, entrainment between devices when radios join.

## 7. What stays, what changes, what is parked

| Stays | Changes | Parked |
| --- | --- | --- |
| integer rules on n³'s side, spec first, golden vectors, bit-exact runtimes | encoder kinds leave n³'s source: fronts are plug-ins under one contract; conv is the first, frozen | fronts that learn on the device |
| codes, z, published calibration, the alarm rule | the per-node head becomes a reader over one or more nodes' codes, one per declared output | nodes that divide across devices |
| shadow, canaries, rollback, the input check, now over opaque blobs | the project states its boundary (outputs, feedback, budget, devices); n³ builds the inside | training a conv front from scratch on the host |
| liveness, the device and its Rhythm Machine, the port layer | peer deviation and cross-modal distance become relations; delayed relations join them | |
| deployment files and derived settings (decisions 16, 21) | the reader rebases each sender's units, refits each night from its corrections and takes up newcomers | |
| a node alone is complete (decision 10) | health is the device's: a report, and a dead sensor muted and reinstated; membership grows for coverage, one step a night; links random and kept | |

## 8. Order of work

Each step is spec, vectors, Python, C, tests first.

1. **The front contract and its registry:** the contract, the generic front header and opaque blob in the bundle,
   the conformance harness; conv moved out of n³'s source behind it as the first plug-in, its units unchanged bit
   for bit.
2. **The project boundary:** the deployment file's outputs, feedback, budget and devices; n³'s tools build a node,
   its reader and its device from it.
3. **The standard plug-ins that need no training:** leaky bank and random features, with `propose`; the standard
   samplers.
4. **The reader:** rebasing by running statistics over a window far shorter than a day (6.2), natural refitted each
   night (decision 36; corrections on mistakes
   as the setting without cold storage), newcomers taken up on their first night (decision 35), one reader per
   declared output. In the
   runtimes it grows from the receiver, not from the per-node head: a sender's gain and offset tables already
   standardise its codes unit by unit, and rebasing changes only what fills them (running statistics instead of a
   published calibration).
5. **Relations, re-expressed:** peer deviation and cross-modal distance as relations (identity and the published
   projection, d = 0), and the self predictor at its zero-order case (z as last sent), so send on self error is
   today's send on change; every vector unchanged. **Learned relations wait** (the self predictor fitted on the
   device, relations learnt by integer LMS, the delay, the surprise byte): for a run that shows a learned predictor
   adds to the structure rule, and for integer LMS's stability in fixed point (section 9).
6. **Health and membership:** the device's health report and its mute and reinstatement (decisions 34 and 37), on the
   membership rule's scores over a node's device-mates and two relations; the spec's mute and unmute (today
   "decided above the node") become the device's, decided from the report. The report needs a place on the wire:
   the node card's 16 bytes and 8 flag bits are all taken, so a node's class and severity, and a sensor's state,
   need fields of their own or an entry for the device in its heartbeat. Membership grows for coverage over
   candidates from `propose`, one step a night, through the safety machinery, no swaps.
7. **The network:** random links that are kept; the reader central or per device (`long-life` decides the layout).

light-habit stays the first board: one input, its leaky-bank node, a reader per LED learning from presses, all built
by n³ from light-habit's deployment file.

## 9. Open questions

| Question | Decided by |
| --- | --- |
| Where the reader sits: per device leads in sensor faults, one reader of every code in calm (`diagnosis`); a layout using both | serial-experiments `long-life` (a factor) |
| Rebasing's window: a day's lag costs 1 to 4.4 points (`diagnosis`, `transfer`); how short is short enough | a reader job in a world that changes within a day |
| Robustness to sudden stress (a sensor dies, a noise burst): no tested design withstands it better than fixed nodes (`architectures`); muting cuts a dead sensor's cost once it is named | serial-experiments `long-life` (spare nodes, muted until a sensor is muted) |
| A health report that knows what the colony did: warnings in calm fall on sensors whose neighbour was muted (`wear`); a severity against a baseline of the same scope; listening again as soon as a sensor's report clears | serial-experiments, the report's third round; **parked** until its warnings are about to reach a person, something would act on a warning, or faults recur often enough that the first good day's cost adds up |
| Replacing a sensor's nodes for an outage of weeks (not paid at ten days) | serial-experiments `long-life` |
| Something new: natural names a class it never saw (decision 36), slowly at 5 corrections a day; whether a new class is noticed without labels (an unnamed concept in the codes): not in the drawn world, where the new classes are new names over familiar features (the notice probe); and whether a new node then adds anything. In a closed loop, something new to the nodes is lost at the code: a box that appeared on a robot's route was passed by no controller reading the codes (fitted on day 0, before any box), linear or not, and by one reading the encoders' raw units in one seed of two (`reroute`'s probe) | the notice probe on rendered objects; a code that can take up what its first day never showed |
| Whether changing a front pays on a device at all: not in a closed world (four tries, the last `memory`), nor in rendered pictures (`transfer`: -0.1 under a device's reader) | real streams (`long-life`'s tail) |
| Whether a learned relation (fitted on the device by integer LMS, with a delay) adds to the structure rule's two halves: a fault they miss, or one caught within the day instead of nights later. Hearing other nodes helped only nodes that decide alone; under a reader of codes that a device could have, edges added -0.5 to +1.1 (`adapt`) | serial-experiments, a relations job after `diagnosis` |
| Outputs that act (6.2, decisions 39 and 40): whether the night's fold keeps learning at once from drifting (6 of 34 lives that learnt only at once spun on a returning dim, 0 of 7 that folded), and at what price; and what the deployment file states for them (a value every tick, its range, its feedback sources and their kind, a gate for rebasing) | a job that brings a known change back often; the deployment keys with the reader |
| A mute within the day (decision 41): its cost on a device's tick, and a cheaper check than the full score for a zero (a sensor that sends nothing new: no variance, no follow-on) | measured with health on the board |
| Self-motion: a colony whose outputs move its own sensors must tell its own motion from a world shift and from a fault (membership would prune it); an efference copy, the output as an input to the relations. Rebasing failed in a closed loop for exactly this: it took the robot's own error for the world's (`route`) | a later closed-loop job |
| Time: prediction over sequences, not one frame back | serial-experiments native time (05, planned) |
| Whether the standard samplers and encoders give membership enough to choose from on real streams | light-habit's board; `transfer` |
| Integer LMS stability over months of a stream | a measurement on recorded streams |
| How a plug-in states its worst case so n³ can budget before measuring | with the first plug-ins beside conv |
| Budgets: a structure step's operations per tick, flash wear | measured on the board |

## 10. Prior art and where n³ differs

Checked on 21 Nov 2026; a search, not a survey.

| Work | What it does | Where n³ differs |
| --- | --- | --- |
| SET (Mocanu et al. 2018), RigL (Evci et al. 2020) | prune small weights, regrow at random or by gradient, within one network on a host | whole nodes, on the devices, no gradients, decided by neighbours' redundancy |
| Growing Neural Gas (Fritzke 1995) | insert units where accumulated error is largest, on a timer | nodes added where the network lacks something, within a budget, with rollback |
| On-device training under 256 KB (Lin et al. 2022) | sparse backpropagation on a microcontroller, one device | structure, not weights; many devices; no backpropagation |
| Structural plasticity on BrainScaleS-2 (2019) | local rewiring on one analog chip | across devices, with health checks and rollback |
| Deep ensembles (Fort et al. 2019) | diversity from random seeds, outputs averaged centrally | diversity from sampling, combined by relations |
| Co-training (Blum and Mitchell 1998) | two views label each other, one machine | many views, on devices, through relations |
| Degeneracy (Edelman and Gally 2001) | different elements, same function, as biology's robustness | taken as a design rule for a network of devices |
| Batch-norm adaptation to a new domain (AdaBN; from memory) | re-estimate normalisation statistics on the new domain | at the reader, per sender, from running statistics on a device |
| Operator registries in embedded inference runtimes (from memory) | kernels registered into one model's interpreter | whole fronts registered into a colony, checked at their boundary, versioned and rolled back |
| Fault detection and isolation by analytical redundancy (control engineering; from memory) | residuals between a model of the plant and its measurements name the faulty sensor | no model of the plant: the residuals are each node against its own past and against its neighbours, and the report and the mute run on the devices |

References: Juusola et al., eLife 6:e26117 (2017); Kemppainen et al., PNAS 119:e2109717119 (2022); Krogh and
Vedelsby, NIPS 7 (1995); Fort, Hu and Lakshminarayanan, arXiv:1912.02757; Padmanabhan and Urban, Nat. Neurosci.
13:1276 (2010); Perez-Nieves et al., Nat. Commun. 12:5791 (2021); Edelman and Gally, PNAS 98:13763 (2001); Blum and
Mitchell, COLT (1998); Mocanu et al., Nat. Commun. (2018); Evci et al., ICML (2020); Fritzke, NIPS 7 (1995); Lin et
al., NeurIPS (2022); Billaudelle et al., arXiv:1912.12047. From memory, not checked in this session: AdaBN (Li et
al.), operator registries such as TensorFlow Lite Micro's, fault detection and isolation by analytical redundancy,
neural superposition (Kirschfeld 1967), the Hassenstein-Reichardt motion detector.

## 11. One life, four loops

**A colony lives through four nested loops, driven by one currency (prediction error), within one budget (bytes and
operations), under one guard (versions, the shadow and the canaries)**, and none of them looks inside a front.

| Loop | When | What changes | Stands |
| --- | --- | --- | --- |
| tick | every tick | nothing is learnt: fronts sense, nodes predict themselves and their neighbours, send on surprise; the stuck rule and liveness watch | the protocol as it is; relations to come |
| day | per event | the readers rebase and keep their corrections | settled (`meaning`, `transfer`); learned predictors parked |
| night | when idle | the readers refit (natural) and take up newcomers; health (the report; a dead sensor muted by its device, reinstated); membership (growth for coverage, one step through the guard) | settled: the reader (`overnight`, `newcomers`, `transfer`), the rule and its scope (`assembly`, `sweep`, `adapt`, `diagnosis`), health (`health`), no swaps (`succession`) |
| generation | across nodes | candidates proposed by the plug-ins; newcomers; children for something new | candidates by `propose` to build; children wait for something new to the nodes, not only to the names (`budding`, the notice probe) |

A mechanism that adds nothing to the others under several conditions leaves the structure; one that a run shows
pays joins it. The serial-experiments series hold the evidence; this section changes with it.
