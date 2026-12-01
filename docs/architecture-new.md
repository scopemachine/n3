# n³'s architecture, rethought: perceive, adapt, keep itself

A proposed replacement for `docs/architecture.md`, written from what the serial-experiments runs and the first board
have shown. It keeps what holds, drops what the evidence did not earn, and says where each piece stands: **settled**
(runs agree, read as a device would read them), **open** (with the job that decides it), **parked** (with what would
bring it back). It becomes the direction only by the owner's decision; until then `docs/architecture.md` is.

## 0. What the evidence changed

n³ began as networks of small nodes, each a perceiver that learns, relates to its neighbours and repairs itself, the
network more than its parts. About forty experiment jobs and a board later, some of that holds and some does not.

| The first design assumed | What the runs showed | So the architecture |
| --- | --- | --- |
| nodes learn their encoders on the device | never paid under a reader a device could have: four tries in closed worlds (`audit`, `meaning`, `gate`, `memory`), none in rendered pictures (`transfer`, -0.1) | fixes the fronts; learning lives in the readers |
| a node is an agent: it learns, wires itself, negotiates | what pays is that nodes **differ** (`scaling`, `transfer`) and that each can be **scored and muted** (`health`); learned wiring reads as random (`assembly`, `sweep`, `adapt`) | makes a node a fixed view of a sensor that can be scored and switched off |
| a colony of devices over radio is the unit | health and readers work per device (decision 34; `diagnosis`); nothing yet needed a radio | makes the **device** the unit of hardware; several devices only where sensors sit apart |
| learning without labels is the thesis | the goal is adaptation on a device's budget; a few corrections beat thousands of labels (`meaning`), a side of a mistake needs no person (`route`) | treats feedback as a budget of kinds: corrections, sides, at once or at night |
| membership churns members by novelty | swaps and stand-ins cost 4 to 16 points in calm (`diagnosis`, `newcomers`, `succession`) | keeps membership for coverage only, and repair for health |
| one way to read for every output | an output that acts (steering) needs feedback at once, and rebasing only while the whole world has moved (`route`, `reroute`) | gives the reader two kinds of output: decisions and actions |

The name stays. What it promises changes: not a network that learns, but **a local system that adapts**.

## 1. The claim

> **n³ builds local adaptive systems sized to their budget.** A project states what it senses, what it must decide or
> do, what feedback it can give, and its budget: memory, operations per tick, storage kept across nights (later energy),
> per device. n³ builds the rest to fit it: many cheap, fixed, different views of each sensor; a reader per output that
> learns fast from little feedback and consolidates at night; and a device that names its broken sensors, stops
> listening to them, and tells its readers so. Everything runs where the sensors are: no cloud, no host training after
> youth, no gradients; integer rules, the same result on every runtime.

What would be new, as far as the literature checked shows (section 11):

- **adaptation after deployment on a feedback budget**: a correction, or only the side of a mistake, taken at once or
  folded into statistics refitted at night, on whatever the budget allows, down to a microcontroller;
- **a health report as a product**: which sensor of which device is dead or wearing, from the codes alone, with no
  labels and no model of the sensor, and the device acting on it;
- **a declaration instead of a training pipeline**: the project states its boundary, n³ builds the inside;
- **degeneracy as the design rule** for perception: many views that differ, chosen once;
- **an open front**: any encoder, by anyone, under one contract, checked at its boundary.

## 2. Three layers

**Figure 1. The whole.** Read left to right: what the project states enters at the left, the three layers are n³'s,
and what comes out (the outputs the project asked for, and the report) leaves at the right. Dotted arrows carry no data:
the budgets shape the readers, and health tells the readers whom they no longer hear.

```mermaid
flowchart LR
    subgraph P["The project states"]
        direction TB
        Pin["inputs<br/>sensors, rates, places"]
        Pfb["feedback<br/>corrections, sides"]
        Pbud["outputs wanted,<br/>budgets per device"]
    end
    subgraph L1["1. Perceive: fixed, different views"]
        direction TB
        F["fronts, plug-ins<br/>sampler and encoder"]
        C["codes<br/>a published contract"]
        F --> C
    end
    subgraph L2["2. Adapt: a reader per output"]
        direction TB
        Q["at once<br/>a step per correction"]
        N["at night<br/>refit from statistics"]
        R["read: decide or act"]
        Q --> R
        N --> R
    end
    subgraph L3["3. Keep itself: health, per device"]
        direction TB
        S["each node scored<br/>every night"]
        REP["the report<br/>which sensor, how bad"]
        M["mute, reinstate"]
        S --> REP --> M
    end
    OUT["outputs<br/>decisions and actions"]
    RPT["the report<br/>to the maintainer"]
    Pin --> F
    Pbud -. "shapes" .-> L2
    C --> R
    C --> S
    Pfb --> Q & N
    R --> OUT
    REP --> RPT
    M -. "take-up: read what is heard" .-> R
```

| Layer | Does | Learns? | Stands |
| --- | --- | --- | --- |
| **1. Perceive** | turns each sensor into many different codes, through fronts chosen once | no: fixed on the device | settled (`scaling`, `genomes`, `transfer`; node learning closed) |
| **2. Adapt** | reads the codes into each output; learns from feedback | yes: fast, and consolidated at night | settled for decisions (`meaning`, `overnight`, `transfer`); for actions settled in part, open in part (`route`, `reroute`) |
| **3. Keep itself** | scores every node, reports, mutes a dead sensor, tells the readers | no weights; it decides whom to hear | settled (`health`, `wear`, `route`) |

Budgets, the clock, the protocol and the guard (versions, shadow, canaries) run under all three (sections 7-8).

## 3. Where learning lives

Learning is real in n³, in one place and at two speeds. The runs agree on where: **the mapping from codes to an
output learns, fast; the codes themselves do not.**

| What | Speed | Stands |
| --- | --- | --- |
| a reader's step on a correction | at once, seconds | settled: 20 corrections a task a day read better than a readout refitted daily on 600 labelled moments (`meaning`); a robot drove best from 25 corrections in 34 days taken at once (`route`); light-habit's LEDs each learn a behaviour of their own from their buttons (the owner's report from the board, 30 Nov 2026, to be recorded) |
| a reader's nightly refit (natural) | nights | settled: names a class youth never showed from 20 corrections a day, costs at most 0.3 where nothing is new (`overnight`, `transfer`); slow on a small budget, about 8 days at 5 a day |
| whom a reader hears (take-up of newcomers and mutes) | the night it happens | settled (`newcomers`, `route`; decisions 35, 38) |
| which nodes exist (growth for coverage) | nights to weeks | open (`long-life`) |
| the fronts and their codes | never on the device | closed for what the senses have shown (above); **open for what they have not**: something new is lost at the code (section 4.3) |

This is the shape of the fast learners in biology (all from memory): the fly's mushroom body expands odours through a
fixed, random layer of Kenyon cells and learns in a trial or two at their output synapses; the cerebellum is a vast
fixed expansion read by plastic Purkinje cells; and complementary learning systems pair fast learning by day with slow
consolidation at night, in part so that the fast learner does not drift. In machine learning the same shape is a
fixed random expansion with a trained linear readout (reservoir computing, extreme learning machines). n³ did not set
out to build it; the runs led there.

## 4. Layer 1: perceive

### 4.1 A node is a fixed view

A node is **a front and its code, scored as one**: a sampler (how bytes become a view: a crop, one colour channel, a
time constant) and an encoder (how a view becomes units), both plug-ins, with the calibration that turns units into
codes. It is published once and keeps its meaning: its code is a contract its readers rely on, which holds because the
front does not change on the device.

What a node is no longer: a learner, a wirer of its own links, an agent that negotiates its place. What it still is,
because the runs pay for it:

- **a unit of diversity**: different views of one sensor add up where copies do not (32 different cheap nodes 0.665
  against 32 siblings 0.521, `scaling`; +2.4 in rendered pictures, `transfer`), and cheap untrained fronts beat
  trained ones of the same bytes (`genomes`, `scaling`);
- **a unit of health**: each node is scored every night, and a sensor is named from its nodes (section 6);
- **a sender**: it sends its code when it changes (send on change), and its heartbeat says it is alive.

**Figure 2. One sensor, many views.** One camera feeds three fronts that see it differently; each publishes a code.
The device hosts them all; nothing here learns.

```mermaid
flowchart LR
    cam["a camera"] --> v1["front: centre<br/>crop, encoder"]
    cam --> v2["front: red<br/>one channel, encoder"]
    cam --> v3["front: motion<br/>frame difference, encoder"]
    v1 --> c1["code"]
    v2 --> c2["code"]
    v3 --> c3["code"]
    c1 & c2 & c3 --> out["to the readers<br/>and to health"]
```

### 4.2 Fronts are plug-ins

Unchanged from decision 30 and `spec/front.md`: a plug-in declares its identity (name, version, hash), what it takes,
its ports and ranges, its sizes and its worst-case cost; it provides `open` and a deterministic integer `step`, its
own golden vectors, and optionally `propose` (a new candidate from a seed). n³ checks it at the boundary and treats
its parameters and state as opaque. The standard set needs no training: the leaky bank, random features, prototypes,
the standard samplers; conv stays as a frozen front for projects that bring one. `learn` (a front moving towards a
target) is **parked** (section 9).

### 4.3 What perception cannot do yet

**Something new to the senses is lost at the code.** A box that appeared on a robot's route was passed by no
controller that read the codes, linear or not, even one fitted mostly on the box's moments: each node's code was
fitted on day 0, before any box, and drops what youth never showed. A controller reading the encoders' raw units
passed it in one seed of two (`reroute`'s probe). The drawn world's new classes, by contrast, were new names over
familiar features, and a reader learnt them (the notice probe, `overnight`). So the one place representation learning
is needed is **a code that can take up what its first day never showed**, without breaking what its readers rely on:
**open**, and the most interesting open question n³ has (section 10).

## 5. Layer 2: adapt

### 5.1 A reader per output, two kinds of output

A reader per declared output reads the codes of the nodes it hears. Outputs come in two kinds, and the runs treat them
differently:

| | An output that decides | An output that acts |
| --- | --- | --- |
| example | an LED on or off; a class | a robot's turn rate |
| when | on change | every tick |
| closes a loop? | no: deciding does not change what is sensed | yes: acting changes what its own nodes sense next |
| rebasing | yes, by the day's moments: a dim day costs a reader 19 points without it in rendered pictures (`transfer`) | only behind a gate, open while every camera's codes have moved together from youth's, mapped back to youth's scale: dim's cost -82 %, nothing lost elsewhere (`reroute`). Always on, it takes its own errors for the world's: +6 to +11 worse events a lap in calm (`route`; decision 40) |
| a correction | on its mistakes, kept as statistics, refitted at night (natural, decision 36) | taken at once (decision 39) |
| feedback without a person | not yet shown | the side it erred on, from its own sensors (-57 % and -74 % worse events, `route`, `reroute`); beside a person's corrections it adds nothing; "worse" alone teaches nothing |

**Figure 3. The reader's two speeds.** Codes reach the reading through rebasing: always for an output that decides,
only through the gate for one that acts. On a correction the reader steps at once; each night it refits from the
statistics kept. Health and newcomers enter only through the take-up.

```mermaid
flowchart LR
    codes["codes heard"] --> kind{"output that<br/>decides?"}
    kind -- yes --> rb["rebase by the<br/>day's moments"] --> read["read: decide or act"]
    kind -- "no: it acts" --> gate{"every camera<br/>moved together?"}
    gate -- yes --> rg["rebase, mapped<br/>to youth's scale"] --> read
    gate -- no --> read
    read --> out["the output"]
    fb["feedback<br/>a correction or a side"] --> step["at once<br/>a bounded step"]
    fb --> kept["kept<br/>as statistics"]
    step --> read
    night(["each night"]) --> refit["refit from the statistics<br/>natural: each class weighs as in youth"]
    kept --> refit --> read
    hm["health mutes or<br/>reinstates a sensor"] --> take["take-up<br/>refit on what is heard"]
    nc["a newcomer node"] --> take
    take --> read
```

### 5.2 Settled

- **Rebasing**, for outputs that decide: each sender's units standardised by the day's moments; a readout fitted once
  read a fixed colony as well as one refitted every day on thousands of labels (`meaning`). Not by the day before's:
  a day's lag cost 1 to 4.4 points (`diagnosis`, `transfer`).
- **Corrections on mistakes**: a correction is a mistake with a known answer; silence is no update. Feedback goes to
  the reader, not the nodes (decision 26).
- **Natural** (decision 36), the default for decisions: statistics of the codes and the corrections, refitted each
  night, each class weighing what it weighed in youth, a new class an even share; no moments kept. Its size, per
  output: classes × (units + 1)² numbers (16,641 a class for 8 nodes of 16 units; 2,401 for one device's 3 nodes).
  A device that cannot keep them across nights reads by corrections alone.
- **Take-ups** (decisions 35 and 38): a newcomer is regressed onto what the colony sent before it, on its first night;
  a muted sensor's nodes are refitted out the night they are muted, and back in when heard again. A muted node read
  as silence cost a robot 7.7 worse events a lap on every calm day it stayed muted (`route`).
- **Outputs that act** learn at once and take sides as feedback (decision 39): 1.4 worse events a lap from 25
  corrections at once, against 6.5 from 137 refitted at night and 2.8 with the right turn at every moment refitted at
  night (`route`); on new seeds -85 % against no feedback, every seed, and the side alone -74 %, adding nothing beside
  corrections (`reroute`). A reader that learns at once takes a mute up by itself.
- **The gate** (decision 40): an output that acts is rebased only while every camera's codes over the last lap sit
  more than 0.6 youth deviations from youth's (a probe found dim at 0.97 to 1.41, every other day at most 0.37). It cut
  dim's cost 82 % in every seed, cost nothing in calm or on faults, and opened on no tick of any other day; its only
  cost is its lag, the lap after a dim while its window still holds dim (`reroute`).
- **The whole robot**: the take-up, a mute within the day, corrections at once and the side: 0.6 worse events a lap
  against the fixed driver's 8.7, every seed (`reroute`).

### 5.3 Open

- **Fast learning that drifts.** Learning at once can move a controller where calm days never test it: in 6 of 34
  lives a controller that learnt only at once turned at its limit when dim came back, never the first time; none of
  7 that also refitted from its statistics each night did, and theirs were the only known changes that got clearly
  cheaper the second time. The price: the night undid some of the day's fixes on faults and needed more corrections
  (`reroute`). Whether the night's consolidation is what keeps fast learning safe, as the biology suggests, needs a
  world where a known change comes back often.
- **The best robot with no person**: the side alone (1.75 a lap) and the gate alone (2.76, no feedback at all) were
  never combined with each other or with the quick hand.
- **Where the reader sits**: one reader of every code leads in calm, each device reading its own and voting leads
  during a sensor fault (`diagnosis`): `long-life`.
- Rebasing's window in a world that changes within a day.

## 6. Layer 3: keep itself

### 6.1 Health is the device's

Settled (decisions 34, 37, 38). Every night each node is scored on its codes alone: does it follow on from itself,
does it say something its device-mates and two far nodes cannot, and does it predict anything they will send. The
scores feed two things:

- **the report**, an output for whoever maintains the devices whether or not the colony acts: a node flagged when its
  worth stays below the bar two nights or is zero, classed *damage*, *redundant* or *unrelated*; a **sensor** named
  when two of its device's nodes are damaged; wear graded by severity, with a warning a week before a sensor is
  useless (Spearman 0.94, `wear`). It names a dead camera the night it fails and raises no false sensor report in calm
  (`health`, `wear`);
- **the remedy**: the device mutes a dead sensor at once and listens to it again when its nodes score again, and every
  reader takes the mute up. +2.5 over a life under every reader a device can have, 10 of 10 seeds (`health`). Wear is
  reported, not muted (decision 37); nobody stands in for a muted sensor, and replacing it is the maintainer's;
- **within the day** (decision 41): the device also scores each window of 250 moments and mutes a sensor at the first
  window in which two of its nodes score zero; it listens again by the nightly rule. A fault's first day fell 83 to
  85 %, halved in every seed, with no false mute; an oracle muting from the first moment took all of it: **a fault's
  whole cost is listening to the dead sensor** (`reroute`). Shorter windows score healthy nodes at zero too. A
  project states `health.mute` as `day` or `night`; unstated, n³ mutes within the day where the budget covers the
  scoring.

**Figure 4. The health loop.** On the codes alone: every night, and within the day on each window of 250 moments,
where the budget covers it (decision 41). The report always goes out; the mute happens only for a dead sensor; the
readers always hear about it.

```mermaid
flowchart LR
    night(["each night, and each<br/>window within the day"]) --> score["score each node<br/>follows on from itself,<br/>says what others cannot,<br/>relevant to them"]
    score --> flag{"flagged?"}
    flag -- no --> fine["nothing"]
    flag -- "yes: damage" --> dev{"two nodes of<br/>one sensor?"}
    flag -- "yes: redundant<br/>or unrelated" --> rep
    dev -- yes --> mute["the device<br/>mutes the sensor"]
    dev -- no --> rep
    mute --> rep["the report<br/>sensor, class, severity"]
    rep --> maint["to the maintainer"]
    mute --> take["readers take<br/>the mute up"]
    score -- "a muted node<br/>scores again" --> back["reinstate"] --> take
```

### 6.2 Open

- **The cost of a mute within the day** on a device's tick, and a cheaper check than the full score for a sensor
  that has gone dead (no variance, no follow-on): measured with health on the board.
- **A report that knows what the colony did**: a node whose neighbour is muted scores lower, so warnings fall on
  healthy sensors (`wear`). Parked until a warning is about to reach a person or something acts on one.
- **Robustness to sudden stress**: no tested design withstands a noise burst or a death better than fixed nodes
  (`architectures`); spare nodes muted until a sensor is muted are the next candidate (`long-life`).

### 6.3 Membership: growth for coverage only

What is left of membership: a node is added when a view or a sensor the colony lacks scores above the grow bar and the
device has room, one step a night, through the guard, from candidates the project's plug-ins `propose`. No swaps of
healthy members, no turnover, no stand-ins: each cost more than it saved, because every newcomer is a node the readers
must learn (`diagnosis`, `newcomers`, `succession`, `health`). Whether growth for coverage pays on a device is **open**
(`long-life`): growth by structured novelty was measured only under the daily oracle readout (`assembly`, `sweep`).

## 7. The device is the unit

A device is one processor with its sensors, its outputs and its feedback inputs: a microcontroller like the first
board's ESP32-S3, or anything stronger the budget allows; n³ asks only for integer arithmetic and the budget it is
given. It hosts many nodes, a reader
per output it serves, its health, its clock and its heartbeat. Every mechanism the runs kept fits inside one device;
a node does not need a chip of its own.

**Figure 5. Inside one device.** Everything a project needs on one board. light-habit is this figure with one sensor
(the light, read through two nodes), two outputs (the LEDs) and two feedback inputs (their buttons).

```mermaid
flowchart TB
    subgraph D["one device: one processor"]
        direction TB
        subgraph IN["sensors and feedback"]
            direction LR
            sen["sensors"]
            fbk["feedback inputs<br/>buttons, line sensor, bumper"]
        end
        subgraph PER["perceive"]
            direction LR
            n1["node"] ~~~ n2["node"] ~~~ n3["node"] ~~~ nk["..."]
        end
        subgraph ADA["adapt"]
            direction LR
            r1["reader, output 1"] ~~~ r2["reader, output 2"]
        end
        subgraph KEEP["keep itself"]
            direction LR
            hl["health: score, report, mute"]
        end
        clk["clock and heartbeat"]
        sen --> PER --> ADA
        PER --> KEEP
        KEEP -. "take-up" .-> ADA
        fbk --> ADA
    end
    ADA --> outs["outputs: pins, motors"]
    KEEP --> log["the report: a log, a light, a message"]
```

**Several devices** are for sensors that sit apart (a camera on each side of a robot, a sensor in each room). Then a
device sends what its neighbours need and nothing more.

**Figure 6. Two devices.** What travels between them, and what never does.

```mermaid
flowchart LR
    subgraph A["device A"]
        na["its nodes"] --> ra["its readers"]
        ha["its health"]
    end
    subgraph B["device B"]
        nb["its nodes"] --> rb["its readers"]
        hb["its health"]
    end
    na -- "codes on change<br/>heartbeats" --> rb
    na -- "codes, for scoring<br/>two far relations" --> hb
    ha -- "its report" --> hb
    ra -- "decisions" --> rb
```

Never sent: gradients, a front's insides, raw sensor data. The runs have not yet needed a radio: whether one reader of
every code or a reader per device and a vote serves best is open (`long-life`), and decides how much travels.

**What a device needs**, so the hardware can be as simple as the design:

| Need | Why | Sized by |
| --- | --- | --- |
| a processor with integer arithmetic | fronts, codes, readers and health are integer rules, the same on every runtime | operations per tick: the board ran 1.65 million ticks over 23 hours with no missed tick, worst tick 75.6 ms with the whole canary check, 27.5 ms with a canary budget of 1 |
| RAM for the nodes, the readers and the stacks | nodes and readers are fixed-size | the conformance sets ran with at least 7,472 of 16,384 bytes of stack free |
| storage kept across nights | natural's statistics, the health baselines | classes × (units + 1)² numbers per output; without it, corrections alone |
| feedback inputs, if the project has feedback | a button for a correction; a line sensor or a bumper for a side | the project |
| somewhere for the report | a log, a light, a message | the project |
| a radio | only for sensors that sit apart | open |

### 7.1 What the budget decides

A project states its budget and n³ fits the system to it, never substituting a default for what is left unstated
(decision 21). The same rules run on a weak device and a strong one; the budget decides how much of each layer there is.

| The budget | Smaller | Larger | Stands |
| --- | --- | --- | --- |
| memory and operations per tick | a few untrained fronts (a leaky bank, random features) per sensor | many views per sensor, frozen conv fronts where a project brings them | n³ derives the count; more different views pay (`scaling`) |
| storage kept across nights | corrections alone: the reader keeps only its readout | natural: statistics refitted each night, classes × (units + 1)² numbers per output | settled (decision 36) |
| nodes per sensor | one: the sensor still serves its readers, but health cannot name it, since a sensor is named when two of its nodes are damaged | two or more: the report names the sensor and the device mutes it | settled (decision 34) |
| readers' scope | a reader per device, its statistics smaller by the square of the share of units it reads | one reader of every code | which reads better where is open (`long-life`) |
| feedback | none after youth; or the side of a mistake from the device's own sensors | a few corrections a day, taken at once or folded | settled for both speeds (`meaning`, `overnight`, `route`) |
| operations for health | the mute waits for the night | a dead sensor muted within the day (decision 41) | settled (`reroute`); its cost on a device to measure |
| spare room | the colony stays as built | growth for coverage when a missing view or sensor arrives | open (`long-life`) |

Fixed fronts also widen what perception can run on: a leaky bank or random projections need no training and little
memory, and could be cheap fixed filters in hardware. Not a plan; a consequence worth keeping in view.

## 8. Clocks, the protocol and the guard

**Figure 7. One life, four clocks.** Each clock does a little; only the night and installs change anything lasting.

```mermaid
flowchart LR
    T["every tick<br/>sense, code, send on change<br/>decide or act<br/>an action's correction at once"]
    DY["through the day<br/>rebase decisions<br/>a decision's corrections kept"]
    NI["each night<br/>refit readers, natural<br/>take-ups, health and the report<br/>growth for coverage"]
    IS["at an install<br/>a new front or plug-in,<br/>through the guard"]
    T --> DY --> NI --> IS
```

| Clock | What changes | Stands |
| --- | --- | --- |
| tick | nothing lasting, except an action's step on a correction | the protocol as it is; decision 39 |
| day | the readers' rebasing; corrections kept | settled (`meaning`, `transfer`) |
| night | readers refitted and take-ups; health, the report, mutes; growth for coverage | settled except growth (open) |
| install | a front, a plug-in or a calibration, through the guard | settled machinery (decisions 5 and 27) |

**The protocol** carries codes on change, heartbeats, decisions and calibration updates; the report needs a place on
the wire (the node card's 16 bytes and 8 flags are full). **The guard** (versions, the shadow, canaries, rollback)
stays as it is: it bounds how far a change moves what a node sends. With fronts fixed on the device, what it guards
is rare (an install, a growth step, an update), and its cost on the tick matters less than when fronts were meant to
learn.

## 9. Parked and closed, and what would bring each back

| Piece | Why it left | Comes back when |
| --- | --- | --- |
| fronts that learn on the device (`learn`) | nothing under a device's reader in four closed worlds and in rendered pictures | `long-life`'s node-learning factor or a real stream shows a gain; or a code that grows (4.3) needs it |
| learned relations (LMS predictors, the delay, the surprise byte) | edges added -0.5 to +1.1 under a device's reader (`adapt`); the fixed relations already serve health | a fault the fixed relations miss, or one caught within the day instead of nights later |
| learned wiring | at or below random in every test (`assembly`, `sweep`, `adapt`, `audit`) | closed; links are random and kept (decision 28) |
| swaps, turnover, stand-ins, successors | each cost more than it saved (`diagnosis`, `newcomers`, `succession`, `wear`) | an outage of weeks makes a stand-in pay (`long-life`) |
| nodes that divide, children for something new | nothing new to the nodes yet in a world a reader could not name | a code that grows (4.3) shows what a new node would carry |
| a colony over radio as the default | no run needed it | sensors that sit apart, and `long-life`'s layout |
| learning from "worse" alone | taught no controller at either step (`route`) | closed for steering; a richer signal is a side or a correction |

## 10. Open questions, in the order of what they unblock

| Question | Unblocks | Decided by |
| --- | --- | --- |
| Is fast learning kept safe by the night's consolidation, and at what price? | outputs that act on a long life | a job where a known change comes back often |
| A code that takes up what its first day never showed, without breaking its readers | the one place representation learning is needed; new nodes for new things | a job on the box: a code that grows units for what it cannot explain, read by a controller |
| Does it hold on real streams? | everything: all evidence before the board is synthetic or rendered | light-habit's recordings and presses as a recorded result; `long-life`'s real tail |
| Growth for coverage, spare nodes for sudden stress, where the reader sits | the multi-sensor device | `long-life` |
| Self-motion: an acting system telling its own motion from a world shift and a fault (rebasing failed in a closed loop for exactly this) | robots | a later closed-loop job: the output as an input to health's relations |
| Rebasing's window in a world that changes within a day | decisions under fast-changing light | a reader job |

## 11. Prior art and where n³ differs

Checked on 21 Nov 2026 for the current architecture (its section 10); the lines marked "from memory" were not checked
in this session.

| Work | What it does | Where n³ differs |
| --- | --- | --- |
| Reservoir computing, extreme learning machines (from memory) | a fixed random expansion and a trained linear readout | the same core shape, on devices, with diversity as a rule, readers that learn at two speeds, and health on top |
| The insect mushroom body, the cerebellum (from memory) | fixed expansion, plastic output synapses, one-trial learning | taken as the design, in integers |
| Complementary learning systems (McClelland, McNaughton and O'Reilly, from memory) | fast learning by day, slow consolidation at night | a reader's step at once and its nightly refit |
| On-device training under 256 KB (Lin et al. 2022) | sparse backpropagation on a microcontroller | no backpropagation; only readouts learn |
| Inference runtimes for microcontrollers (from memory) | a model trained elsewhere, deployed, fixed | adapts after deployment from feedback; built from a declaration |
| Batch-norm adaptation to a new domain (AdaBN, from memory) | re-estimate normalisation statistics | per sender, from running statistics, only for outputs that decide |
| Fault detection and isolation by analytical redundancy (from memory) | residuals against a model of the plant name a faulty sensor | no model: residuals against a node's own past and its neighbours; the device acts on them |
| Degeneracy (Edelman and Gally 2001) | different elements, same function | the rule for perception |

## 12. If this becomes the direction

What would change elsewhere in n³, for the owner to decide:

- **decisions**: a node is a fixed view, and learning lives in the readers (refines 24 and 26); the device is the
  unit of hardware, and several devices are for sensors that sit apart (refines 9 and 34); membership grows for
  coverage only, already decision 34;
- **`docs/architecture.md`** replaced by this document;
- **the roadmap**: the reader's take-ups and natural on the board, health on the device (with a mute within the day,
  decision 41), then outputs that act (decisions 39 and 40); learned relations and the radio stay parked; a recorded
  result from light-habit first;
- **the spec**: nothing changes until each piece is built, spec first, as now.
