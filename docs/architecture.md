# n³'s architecture: perceive, adapt, keep itself

n³'s one design document: the design and the direction, written from what the serial-experiments runs and the first
board have shown. `spec/` stays the authority for what runs, and each part becomes spec through its experiment, spec
first and tests before code. Decisions 24 to 45 (`docs/decisions.md`) record it in short; the roadmap (`docs/ROADMAP.md`) orders the work. Every
part is marked by how it stands: **settled** (runs agree, read as a device would read them), **open** (with the job
that decides it) or **parked** (with what would bring it back).

## 0. What the evidence changed

n³ began as networks of small nodes, each a perceiver that learns, relates to its neighbours and repairs itself, the
network more than its parts. About forty experiment jobs and a board later, some of that holds and some does not.

| The first design assumed | What the runs showed | So the architecture |
| --- | --- | --- |
| nodes learn their encoders on the device | never paid under a reader a device could have: four tries in closed worlds (`audit`, `meaning`, `gate`, `memory`), none in rendered pictures (`transfer`, -0.1) | fixes the fronts; learning lives in the readers (decision 42) |
| a node is an agent: it learns, wires itself, negotiates | what pays is that they **differ** (`scaling`, `transfer`) and that each can be **scored and muted** (`health`); learned wiring reads as random (`assembly`, `sweep`, `adapt`) | makes it a **view**: a fixed way of seeing a sensor, that can be scored and switched off |
| a colony of devices over radio is the unit | health and readers work per device (decision 34; `diagnosis`); nothing yet needed a radio | makes the **device** the unit of hardware; several devices only where sensors sit apart (decision 43) |
| learning without labels is the thesis | the goal is adaptation on a device's budget; a few corrections beat thousands of labels (`meaning`), a side of a mistake needs no person (`route`) | treats feedback as a budget of kinds: corrections, sides, at once or at night |
| membership churns members by novelty | swaps and stand-ins cost 4 to 16 points in calm (`diagnosis`, `newcomers`, `succession`) | keeps membership for coverage only, and repair for health |
| one way to read for every output | an output that acts (steering) needs feedback at once, and rebasing only while the whole world has moved (`route`, `reroute`) | gives the reader two kinds of output: decisions and actions |

What n³ promises is not a network that learns but **a local system that adapts**. The name reads as "n cubed".

## 1. The claim

> **n³ builds local adaptive systems sized to their budget.** A project states what it senses, what it must decide or
> do, what feedback it can give, and its budget: memory, operations per tick, storage kept across nights (later energy),
> per device. n³ builds the rest to fit it: many cheap, fixed, different views of each sensor; a reader per output that
> learns fast from little feedback and consolidates at night; and a device that names its broken sensors, stops
> listening to them, and tells its readers so. Everything runs where the sensors are: no cloud, no host training after
> youth (the build, where each view is fitted on recorded experience), no gradients; integer rules, the same result on every runtime.

Its focus is small and medium systems (decision 72): a single device sized to its budget, or a robot or body made of
a few such devices. An item joins the plan only when a project of that size needs it.

What would be new, as far as the literature checked shows (section 13):

- **adaptation after deployment on a feedback budget**: a correction, or only the side of a mistake, taken at once or
  folded into statistics refitted at night, on whatever the budget allows, down to a microcontroller;
- **a health report as a product**: which sensor of which device is dead or wearing, from the codes alone, with no
  labels and no model of the sensor, and the device acting on it;
- **a declaration instead of a training pipeline**: the project states its boundary, n³ builds the inside;
- **degeneracy as the design rule** for perception: many views that differ, chosen once;
- **an open front**: any encoding, by anyone, composed of n³'s operations or in C, checked at its boundary.

## 2. Three layers

n³ draws one line and holds it: **it starts at the units.** How a view turns what it senses into units is the
project's business, its intake's; everything from the units on is n³'s, in three layers.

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
        F["fronts, from intakes<br/>sampler and encoder"]
        C["codes<br/>a published contract"]
        F --> C
    end
    subgraph L2["2. Adapt: a reader per output"]
        direction TB
        Q["at once<br/>a refit or a step<br/>per correction"]
        N["at night<br/>refit from statistics"]
        R["read: decide or act"]
        Q --> R
        N --> R
    end
    subgraph L3["3. Keep itself: health, per device"]
        direction TB
        S["each view scored<br/>every night"]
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
| **1. Perceive** | turns each sensor into many different codes, through fronts chosen once | no: fixed on the device | settled (`scaling`, `genomes`, `transfer`; view learning closed) |
| **2. Adapt** | reads the codes into each output; learns from feedback | yes: fast, and consolidated at night | settled for decisions (`meaning`, `overnight`, `transfer`); for actions settled in part, open in part (`route`, `reroute`) |
| **3. Keep itself** | scores every view, reports, mutes a dead sensor, tells the readers | no weights; it decides whom to hear | settled (`health`, `wear`, `route`, `reroute`) |

| Party | Owns | Through | n³ checks |
| --- | --- | --- | --- |
| **n³** | the three layers, the guard, the protocol, the clock | its spec, its runtimes (Python, C), its golden vectors | itself, bit for bit across runtimes |
| **An intake's author** | how a reading becomes bytes (a sampler) or bytes become units (an encoder): a leaky bank, random features, prototypes, conv, anything | an **intake** (14.3) under the front contract (5.2), without changing n³ | its behaviour at the boundary: declared ports and ranges, budget, determinism, its own vectors |
| **A project** | what is sensed, decided or done, what feedback exists, how fast, within what budget, on which devices | the **deployment file** (section 3) | the file: stated, in range, within the boards' limits |

The clock and the protocol run under all three (section 9); the guard joins them with growth (7.3).

## 3. What a project states

The deployment file is the project's whole interface to n³. Rules as now (`spec/deployment.md`): TOML, times in
seconds, never ticks; what is not stated is absent, never defaulted; n³ reads only its own keys.

| The project states | For example | n³ derives |
| --- | --- | --- |
| **inputs**: kind, range, rate, rest range, placement | a photoresistor, 0-4095, 10 Hz, on board A | which samplers and encoders can serve it; the stuck rule |
| **outputs**: each decision or action wanted, its classes or range, when it is needed, where it goes; where the health report goes | LED 1 on or off, on change, to its pin; a turn rate every tick; the report to the USB log | a reader per output, of the kind it needs (6.1); the report (7.1) |
| **feedback**: which sources exist, for which output, of which kind (a correction, or only the side of a mistake), about how often, how late | button 1 corrects LED 1, a few presses a day; a person says "stay" a second or two after the touch it is about; a line sensor gives the side for the steering | how the reader learns: at night, at once, or both (section 6) |
| **commissioning**: when its sensors are known to be good | the first 7 days after installation | each view's healthy baseline, against which the report measures severity (7.1) |
| **health**: whether a dead sensor is muted, `night` or `day` | `day` | the mute at night, or within the day too (7.1); unstated, health reports and mutes nothing |
| **timing**: reaction time | confirm a change within 30 s | alarm windows |
| **budget**, per device: bytes, operations per tick (later energy), bytes kept across nights | 64 KB, 20 ms of 100, 128 KB of flash | how many views, which candidates fit; readers that keep examples, or that step alone; the mute within the day (8.1) |
| **devices**: which board has which inputs, outputs and feedback, and its tick | board A: light, LED 1, LED 2, two buttons; ticks of 100 ms | where views and readers run; every count of ticks, step budgets |

A project may design intakes (section 14): what a view takes in, its sampler and what it computes. n³
derives everything after the units, gives the parts their ids and wires them. The keys not built yet are listed in `spec/deployment.md`, "Planned".

## 4. Where learning lives

Learning is real in n³, in one place and at two speeds. The runs agree on where: **the mapping from codes to an
output learns, fast; the codes themselves do not** (decision 42).

| What | Speed | Stands |
| --- | --- | --- |
| a reader's refit or step on a correction | at once, seconds | settled: 20 corrections a task a day read better than a readout refitted daily on 600 labelled moments (`meaning`); refitted from the examples' statistics at each press, the new classes' first days read 4.1 points better as the day is lived, the night unchanged (`awake`); a robot drove best from 25 corrections in 34 days taken at once (`route`), -85 % on new seeds (`reroute`); light-habit's LEDs each learn a behaviour of their own from their buttons (the maintainer's report from the board, 30 Nov 2026, to be recorded) |
| a reader's nightly refit (from examples) | nights | settled: names a class youth never showed from 20 corrections a day, costs at most 0.3 where nothing is new (`overnight`, `transfer`); slow on a small budget, about 8 days at 5 a day |
| whom a reader hears (take-up of newcomers and mutes) | the night it happens | settled (`newcomers`, `route`; decisions 35, 38) |
| which views exist (growth for coverage) | nights to weeks | open (`long-life`) |
| the fronts and their codes | never on the device | closed for what the senses have shown (above); **open for what they have not**: something new is lost at the code (5.4) |

This is the shape of the fast learners in biology (all from memory): the fly's mushroom body expands odours through a
fixed, random layer of Kenyon cells and learns in a trial or two at their output synapses; the cerebellum is a vast
fixed expansion read by plastic Purkinje cells; and complementary learning systems pair fast learning by day with slow
consolidation at night, in part so that the fast learner does not drift. In machine learning the same shape is a
fixed random expansion with a trained linear readout (reservoir computing, extreme learning machines). n³ did not set
out to build it; the runs led there.

## 5. Layer 1: perceive

### 5.1 A view is fixed

A view is **a front and its code, scored as one**: a sampler (what of the sensor it takes: a crop, one colour channel, a
time constant) and an encoder (how that becomes units), both the intake's, with the calibration that turns units into
codes. It is published once and keeps its meaning: its code is a contract its readers rely on, which holds because the
front does not change on the device (decision 42).

What a view is not, though the first design's node was: a learner, a wirer of its own links, an agent that negotiates
its place. (The decisions up to 112 and the experiments' records say "node" for what is a view here.) What it still is,
because the runs pay for it:

- **a unit of diversity**: different views of one sensor add up where copies do not (32 different cheap views 0.665
  against 32 siblings 0.521, `scaling`; +2.4 in rendered pictures, `transfer`), and cheap untrained fronts beat
  trained ones of the same bytes (`genomes`, `scaling`); views differ by default (decision 25);
- **a unit of health**: each view is scored every night, and a sensor is named from its views (7.1);
- **a sender**: it sends its code when it changes, and its heartbeat says it is alive.

**Codes.** Units become codes by the view's published calibration (decision 4): standardised, packed two per byte, sent
as now. The calibration is part of the view's published contract; it changes only when a front is installed, with a
calibration update so receivers rebuild their tables.

**A view alone** is complete (decision 10): with a reader over its own codes it perceives and decides, with its own
checks (5.3) and its guard (7.3). Neighbours add relations (8.2), which serve health.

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

### 5.2 The front contract

A view's front is what turns bytes into units, under one contract (decisions 30, 32 and 99, `spec/front.md`). It runs one of
two things: a **graph** of n³'s operations, which every runtime runs (14.4), or a **core**, C of a project's own compiled
with the runtime (14.3). A project writes neither as such: it writes an intake, and n³ makes the front.

**A front declares:** its identity (the name and version of what it runs, and the hash of its parameters: a published
front is a contract, same identity, same behaviour); the shape of what it takes; what it gives, its **ports** (units per
port, the largest value of each); its sizes (scratch and state bytes, fixed); its cost (operations per step, worst case).
All of it follows from its parameters, so nobody writes it.

**A front guarantees** a step that is deterministic, integer at its output and within the declared ranges, uses only the
buffers n³ hands it and allocates nothing. `propose(seed) → parameters`, a new candidate of its kind for growth (7.2: a
leaky bank's time constants, random features' projections; a trained conv only the variants it shipped with), waits for
membership. `learn` (a front moving towards a target) is **parked** (section 10).

**n³ checks**, at the boundary: a conformance harness runs a front on its vectors in every runtime, bit for bit; at run
time an output outside its declared range is an error, never a crash, and the view's card flags the front until it
changes front (decision 33); the worst tick is measured with the front in place; parameters and state are **opaque** to
the rest of n³, which versions, signs, stores and rolls them back without reading them.

In the bundle a front is a generic header (what it runs, ports, sizes, cost) and an opaque blob; a runtime built without
its core refuses the bundle.

**The standard fronts** (all settled as worth having, none as best everywhere: `genomes`, `scaling`), each a graph
of the operations (14.4):

| Name | Front | Trained | `propose` |
| --- | --- | --- | --- |
| leaky bank | integrators `m += (x − m) >> s` at several time constants, and jitter | none | time constants from a seed |
| random features | fixed int8 random projections with ReLU | none | projections from a seed |
| prototype | integer distance to stored prototypes | open | prototypes drawn from recent input |
| conv | layers frozen as exported | once, on a host | variants it shipped with |
| standard samplers | crop, blur, one colour channel, log-polar, frame difference; for a scalar stream, time constants and differences | none | parameters from a seed |

A probe on the board's light (21 Nov 2026) ran a leaky bank of 40 bytes with no training that caught every switch and
covering; light-habit now reads its light through two such views.

**What the split costs.** n³ promises bit-exact runtimes and robustness for its own side, and for a core only what
the boundary enforces: declared ranges, n³'s buffers, a measured budget. A careless core can still overrun a tick; the
watchdog and the measured worst tick catch it, nothing prevents it outright. Nor does
the boundary see whether a front describes what matters: on people's wearables, fronts of raw-waveform statistics gave
the readers nothing that held to the next day, while the heart and breathing rates went unused (`reports`). Fronts
derived from what a project states (decision 53) are the remedy. That is the price of an open front, and the reason
the standard set ships with n³.

### 5.3 A view's own checks

A view watches its own codes and its input, on the device, with no labels. Each is a prediction error, and the alarm
rule (`arithmetic.md`, 13) runs on any of them, unchanged.

| Check | The error | What it measures (settled) |
| --- | --- | --- |
| send on change | its code against "as last sent" | change |
| novelty | residual of its code outside its own subspace | new input structure: it jumps for a view given back, stays flat for a sensor wearing out and for a kind of thing coded like the others (`adapt`, `budding`'s probe) |
| stuck input | identical input for the stuck time, outside the rest range | a stuck sensor (decision 6) |
| peer deviation | its code against its clone group's | a clone that departs (8.2) |
| cross-modal distance | its code against another sense's, through a published projection | a sense that departs (8.2) |
| liveness | a sender's next gap | silence |

Predicting only its own future teaches only what changes slowly (`currency`); what a view alone cannot see, its
neighbours' scores do (7.1).

**What the checks are for.** They watch a view's sensor and its input, not the world: an alarm says a view went
wrong, came back, stuck or went quiet. A change in the world is the readers' to learn (section 6) and a front's to
describe; a novelty that stays quiet while the world changes is doing its job. On people's wearables it fired once in
24 sessions of 8 views, following a sensor put back on, not the person's state (`notice`).

### 5.4 What perception cannot do yet

**Something new to the senses is lost at the code.** A box that appeared on a robot's route was passed by no
controller that read the codes, linear or not, even one fitted mostly on the box's moments: each view's code was
fitted on day 0, before any box, and drops what youth never showed. A controller reading the encoders' raw units
passed it in one seed of two (`reroute`'s probe). The drawn world's new classes, by contrast, were new names over
familiar features, and a reader learnt them (the notice probe, `overnight`). So the one place representation learning
is needed is **a code that can take up what its first day never showed**, without breaking what its readers rely on:
**open**, and the most interesting open question n³ has (section 11).

## 6. Layer 2: adapt

### 6.1 A reader per output, two kinds of output

A reader per declared output reads the codes of the views it hears. Outputs come in two kinds, and the runs treat them
differently:

| | An output that decides | An output that acts |
| --- | --- | --- |
| example | an LED on or off; a class | a robot's turn rate |
| when | on change | every tick |
| closes a loop? | no: deciding does not change what is sensed | yes: acting changes what its own views sense next |
| rebasing | yes, by the day's moments: a dim day costs a reader 19 points without it in rendered pictures (`transfer`) | only behind a gate, open while every camera's codes have moved together from youth's, mapped back to youth's scale: dim's cost -82 %, nothing lost elsewhere (`reroute`). Always on, it takes its own errors for the world's: +6 to +11 worse events a lap in calm (`route`; decision 40) |
| its first readout | empty, taught by presses | a demonstration on the device: a person drives, every tick a row, then a refit; one day is enough, taught from nothing is not yet (`clone`; decision 65) |
| a correction | on its mistakes, kept as statistics, the readout refitted from them at once and each night (examples, decisions 36 and 44) | a target, taken at once by a step; only the teaching's targets are rows (decisions 39, 65 and 98) |
| the night | refits from the statistics | none: the gate keeps learning at once safe, the night bought nothing and carry cost on dim days (`nights`; decision 65); mutes are taken up at once |
| a reset | the class's past kept as a day of presses, every moment weighing one after it: a changed habit +29.1, the rest +0.6 (`reteach`; decision 45) | none yet: it learns at once |
| a copy on another unit | its bytes | its bytes, read on the teacher's scale after a short look at its own sensors (experimental; decision 76) |
| feedback without a person | not yet shown | the side it erred on, from its own sensors (-57 % and -74 % worse events, `route`, `reroute`); beside a person's corrections it adds nothing; "worse" alone teaches nothing |

**Figure 3. The reader's two speeds.** Codes reach the reading through rebasing: always for an output that decides,
only through the gate for one that acts. On a correction a reader of decisions refits at once from the statistics
kept, and one that acts takes a bounded step; each night the reader refits from the statistics. A reset scales the
output's statistics down to a day of presses. Health and newcomers enter only through the take-up.

```mermaid
flowchart LR
    codes["codes heard"] --> kind{"output that<br/>decides?"}
    kind -- yes --> rb["rebase by the<br/>day's moments"] --> read["read: decide or act"]
    kind -- "no: it acts" --> gate{"every camera<br/>moved together?"}
    gate -- yes --> rg["rebase, mapped<br/>to youth's scale"] --> read
    gate -- no --> read
    read --> out["the output"]
    fb["feedback<br/>a correction or a side"] --> step["at once<br/>decides: a refit<br/>acts: a bounded step"]
    fb --> kept["kept<br/>as statistics"]
    rs["a reset"] --> kept
    step --> read
    night(["each night"]) --> refit["refit from the examples' statistics<br/>each class weighs as in youth"]
    kept --> refit --> read
    hm["health mutes or<br/>reinstates a sensor"] --> take["take-up<br/>refit on what is heard"]
    nc["a newcomer view"] --> take
    take --> read
```

### 6.2 Settled

- **Rebasing**, for outputs that decide: each sender's units standardised by the day's moments (32 numbers a view); a
  readout fitted once read a fixed colony as well as one refitted every day on thousands of labels (`meaning`). Not by
  the day before's: a day's lag cost 1 to 2.3 points over a life in the drawn world, 4.4 in rendered pictures, 3 on a
  change's first day (`diagnosis`, `transfer`).
- **Corrections on mistakes**: a correction is a mistake with a known answer, as the perceptron's; silence is no
  update. Feedback goes to the reader, not the views: sent to the views it added little and moved them (decision 26). A
  correction moves the readout by less as they add up (more slowly when rebased), and always enough to turn the answer; what a starting
  readout says nothing of has one lesson fewer than what it speaks of (`arithmetic.md`, 16e, decision 114).
- **From examples** (decision 36, which calls it natural, as the experiments do; `arithmetic.md`, 16f), the default for
  decisions: statistics of the codes and the corrections, refitted at each correction and each night (decision 44), each
  class weighing what it weighed in youth, a new class an even share; no moments kept. Refitted at each press, a press
  shows the same day: the new classes' first days read 4.1 ± 1.3 points better as lived, nothing lost elsewhere, within
  0.1 after the night; a step at once instead loses 9 points all day at a full step and barely moves at a tenth
  (`awake`). Its size, per output: classes × (units + 1)² numbers (16,641 a class for 8 views of 16 units; 2,401 for one
  device's 3 views). A device that cannot keep them across nights learns by steps alone.
- **The reset** (decision 45): a third kind of feedback, from a source the project states (light-habit's long press).
  Examples weigh each class as in youth, so a day's presses cannot outweigh youth's moments, and in a toy no reader
  without one taught a changed habit again and kept it. On a reset the output keeps each class's statistics scaled to
  weigh a day of presses (the firmware's count of them), and every moment weighs one afterwards. Two familiar classes given a
  new answer read 29.1 points better after the night, the rest of their tasks +0.6; a reset given by mistake costs the
  rest 4.1 for the rest of the life. Kept as one moment or dropped, the past taught a little faster but cost the rest
  4.4 and 5.8 and a slip 9.7 and 11.2; the board's full step at once costs 9 to 10 everywhere else (`reteach`).
  Beside it, **a forget** (decision 55) goes back to the readout the bundle gave; both are device calls and the
  firmware chooses which gesture asks for which (light-habit: held 2 s a reset, held 6 s a forget). What the readers
  learnt is kept across restarts as bytes the firmware stores (`arithmetic.md` 16i).
- **Take-ups** (decisions 35 and 38): a newcomer is regressed onto what the colony sent before it, its class meaning
  taken from the reader's own decisions that night, on its first night (being told the truth adds 1.3 at most,
  `newcomers`); a muted sensor's views are refitted out the night they are muted, and back in when heard again. A muted
  view read as silence cost a robot 7.7 worse events a lap on every calm day it stayed muted (`route`).
- **Outputs that act** learn at once and take sides as feedback (decision 39): 1.4 worse events a lap from 25
  corrections at once, against 6.5 from 137 refitted at night and 2.8 with the right turn at every moment refitted at
  night (`route`); on new seeds -85 % against no feedback, every seed, and the side alone -74 %, adding nothing beside
  corrections (`reroute`). It takes a mute up by a refit from its rows on what is heard, keeping what it learnt
  at once (decision 65).
- **The gate** (decision 40): an output that acts is rebased only while every camera's codes over the last lap sit
  more than 0.6 youth deviations from youth's (a probe found dim at 0.97 to 1.41, every other day at most 0.37). It cut
  dim's cost 82 % in every seed, cost nothing in calm or on faults, and opened on no tick of any other day; its only
  cost is its lag, the lap after a dim while its window still holds dim (`reroute`).
- **The whole robot**: the take-up, a mute within the day, corrections at once and the side: 0.6 worse events a lap
  against the fixed driver's 8.7, every seed (`reroute`); with the gate as well, 71 to 97 % fewer than fixed in every
  seed, nothing lost in calm (`clone`).
- **No night for outputs that act** (decision 65): learning at once drifted in 6 of 34 lives before the gate
  (`reroute`), 1 in 6 without it (`ungated`), and in none of 36 with it (`nights`); a nightly refit had nothing to stop
  and bought nothing, and keeping on top of it what was learnt at once made dim days dearer. The gate, not the night,
  keeps learning at once safe. Its price: about 0.07 worse events a lap in calm (`ungated`).
- **The first readout and its copies** (decision 65): one day of a person driving teaches as well as three; corrections
  or a held wheel from nothing do not yet, losing on dim days where a readout taught on little meets a rebased light. A
  taught unit's bytes drive another unit of the same bundle: the new unit looks at its own sensors for a quarter of the
  gate's window and from then on reads them on its teacher's scale (decision 76). A copy carrying its teacher's
  reference alone takes the unit's difference for a moved world, and one that never adapts keeps a standing offset
  (`clone`). Copying a driver is experimental: it can still lose control, most of all when the new unit looked in poor
  light.

### 6.3 Open

- **Teaching from nothing.** A driver taught only by corrections or a held wheel loses on dim days; without the gate
  it handles them far better on most seeds and runs away on the others (`clone`, `ungated`). What would let an
  output that acts start empty is open.
- **The best robot with no person**: the side alone (1.75 a lap) and the gate alone (2.76, no feedback at all) were
  never combined with each other or with the quick hand.
- **Where the reader sits**: one reader of every code leads in calm, each device reading its own and the devices
  voting leads during a sensor fault, a broken camera being one vote of three (`diagnosis`); a reader per device also
  keeps the examples' statistics smaller by the square of the share of units it reads: `long-life`.
- **Rebasing's window** in a world that changes within a day; every world so far changes once a day.
- **Examples on a small budget**: at 5 corrections a day a new class takes about 8 days to read at half a daily
  refit's level (`transfer`).
- **A reset undone**: a reset given by mistake costs 4.1 points on what the output knew, for good (`reteach`). A
  second reset the same day could restore what the first dropped; it needs the dropped statistics kept until the
  night, and a test.
- **A take-up undone**: a reader that took up a stand-in lost 2.4 to 3.3 points for days after it left (`wear`); with
  no stand-ins newcomers come only with growth, but the take-up should still be reversible.

## 7. Layer 3: keep itself

### 7.1 Health is the device's

Settled (decisions 34, 37, 38, 41). A sensor fault hits every view of a device at once, so its evidence and its remedy
live at the device. Every night each view is scored on its codes alone, by the rule's two halves and its relevance:
does it follow on from itself, does it say something its device-mates and two far views cannot (8.2), and does it
predict anything they will send. The scores feed:

- **the report**, an output for whoever maintains the devices whether or not the colony acts: a view is flagged when
  its worth stays below the bar two nights or is zero, and classed *damage* (it no longer follows on from itself),
  *redundant* (it repeats its neighbours: the world changed, as when colour goes) or *unrelated* (it tells its
  neighbours nothing: relational, not damage); a **sensor** is named when two of its device's views are damaged;
  severity is how far a view's worth fell below its own first week, so **wear** is graded, with a warning (severity
  at a level two nights running) a week before a sensor is useless (Spearman 0.94, `wear`). It names a dead camera the
  night it fails, raises no false sensor report in calm, clears the night it is repaired, and names a flickering one
  on every bout (`health`, `wear`);
- **the remedy**, where the project asks for it (decision 70): the device mutes a dead sensor at once and listens to it again when its views score again, and every
  reader takes the mute up. +2.5 over a life under every reader a device can have, 10 of 10 seeds; waiting two nights
  loses most of it (`health`). Wear is reported, not muted (decision 37); nobody stands in for a muted sensor
  (stand-ins, successors and swaps cost more than they saved, `health`, `wear`, `succession`, `newcomers`), and
  replacing it is the maintainer's. A relapse is trusted again as quickly, since each is named the night it begins;
- **within the day** (decisions 41 and 70): the device also scores each window of 250 moments and mutes a sensor
  named in two windows in a row; it listens again by the nightly rule. Muted after one window in the lab, a fault's
  first day fell 83 to 85 %, halved in every seed; an oracle muting from the first moment took all of it: **a fault's
  whole cost is listening to the dead sensor** (`reroute`). On published codes one window also names a healthy camera
  on a still stretch, which looks frozen for half a lap; two in a row named none (06, `day_mute`). Shorter windows
  score healthy views at zero too.
- **reported by default, muted on request** (decision 70): health's first use is the report, for whoever repairs the
  device, where a few false suspicions cost little; the mute paid on a robot's dead camera, and a project states
  `health.mute` as `night` or `day` where it wants one. Unstated, the device reports and mutes nothing. Under an output
  that acts the night mute has a cost: a simulated road robot whose camera was stuck for one day had it held off once it
  was well again, 12.9 worse events a lap from then on against 4.0 with no mute (fewer is better; decision 70).

Muting by the device beat muting view by view, a little: +0.2 to +0.4, every seed but one (`health`). The alarm rule,
liveness, the stuck rule, quarantine and blame stay as specified, on codes and gaps (5.3).

**Figure 4. The health loop.** On the codes alone: every night, and within the day on each window of 250 moments
where the project mutes `day` (decision 70). The report always goes out; the mute happens only for a dead sensor on a
device that mutes; the readers always hear about it.

```mermaid
flowchart LR
    night(["each night, and each<br/>window within the day"]) --> score["score each view<br/>follows on from itself,<br/>says what others cannot,<br/>relevant to them"]
    score --> flag{"flagged?"}
    flag -- no --> fine["nothing"]
    flag -- "yes: damage" --> dev{"two views of<br/>one sensor?"}
    flag -- "yes: redundant<br/>or unrelated" --> rep
    dev -- "yes, and the<br/>project mutes" --> mute["the device<br/>mutes the sensor"]
    dev -- no --> rep
    mute --> rep["the report<br/>sensor, class, severity"]
    rep --> maint["to the maintainer"]
    mute --> take["readers take<br/>the mute up"]
    score -- "a muted view<br/>scores again" --> back["reinstate"] --> take
```

### 7.2 Membership: growth for coverage only

The colony's slow time scale, and what is left of membership: a view is added when it sees what the colony does
not, or reads a sensor the colony lacks, scores above the grow bar and the device has room, one step a night (`sweep`,
`adapt`), through the guard (7.3), from candidates the project's intakes `propose` within the device's budget. No swaps of healthy members, no turnover, no
stand-ins: replacing a healthy member with a slightly better candidate cost 4 to 16 points in calm under every reader a
device can have, half of it newcomers the reader did not know, half the churn itself (`diagnosis`, `newcomers`,
`succession`; decision 34).

The rule is **structured novelty**, `R²(own past → now) × (1 − R²(neighbours → now))` on codes, gated by relevance (a
view that predicts nothing of its neighbours' next codes is worth nothing, `succession`); its scope is a view's
device-mates and two relations to other devices, which score as well as every view (`diagnosis`). The same scores are
health's evidence (7.1). With no labels the rule grew colonies 4.8 points over a fixed population of the same bytes
and 7.4 over random structure, within 1 to 1.5 of a rule with labels, under 10 of 12 settings (`assembly`, `sweep`);
but those colonies were read by a readout refitted daily on labels, so whether growth for coverage pays on a device is
**open** (`long-life`).

### 7.3 Safety: the guard

Nothing changes a published front on the device, so a view carries no guard (decision 58): a new front comes in a
new bundle. The guard comes with growth (7.2): every change to what a view sends on the device makes a new version,
keeps the old one as its shadow, stays within the drift of canaries that record codes and publishes a calibration
update, or it is rolled back (decisions 5 and 27). A front installed in place of another keeps its unit scales, so
rollback restores the view exactly; a front's parameters and state are opaque blobs, so the machinery is the same for
every front. **Settled:** canaries bound how far a change moves what a view sends; telling a harmful change from a
useful one is a separate question (`diagnosis`).

### 7.4 Open

- **The cost of a mute within the day** on a device's tick, and a cheaper check than the full score for a sensor
  that has gone dead (no variance, no follow-on): measured with health on the board.
- **A report that knows what the colony did**: a view whose neighbour is muted scores lower, so warnings fall on
  healthy sensors (3.6 warnings per 100 calm device-days on a colony that never acts, 11 to 15 where it mutes; sensor
  reports stay at zero, `wear`). A severity against a baseline of the same scope, and listening again as soon as a
  sensor's report clears (the wait costs the first good day after each breakdown): parked until a warning is about to
  reach a person, something acts on one, or faults recur often enough that the first good day's cost adds up.
- **Robustness to sudden stress**: no tested design withstands a noise burst or a death better than fixed views
  (`architectures`); spare views muted until a sensor is muted are the next candidate (`long-life`).
- **Outages of weeks**, where a stand-in's shrinking cost might turn (learning from examples, -2.3 on an outage's third day,
  -0.8 on its tenth, `wear`): `long-life`.

## 8. The device is the unit

A device is one processor with its sensors, its outputs and its feedback inputs: a microcontroller like the first
board's ESP32-S3, or anything stronger the budget allows; n³ asks only for integer arithmetic and the budget it is
given (decision 43). It hosts many views, a reader per output it serves, its health, its clock and its heartbeat
(decision 9). Every mechanism the runs kept fits inside one device; a view does not need a chip of its own.

**Figure 5. Inside one device.** Everything a project needs on one board. light-habit is this figure with one sensor
(the light, read through two views), two outputs (the LEDs) and two feedback inputs (their buttons).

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
            n1["view"] ~~~ n2["view"] ~~~ n3["view"] ~~~ nk["..."]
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
        na["its views"] --> ra["its readers"]
        ha["its health"]
    end
    subgraph B["device B"]
        nb["its views"] --> rb["its readers"]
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
| a processor with integer arithmetic | fronts, codes, readers and health are integer rules, the same on every runtime | operations per tick: 13.8 ms median for `view_v1`'s conv view on the ESP32-S3, 1.65 million ticks over 23 hours with no missed tick; the worst tick is to be measured again |
| RAM for the views, the readers and the stacks | views and readers are fixed-size | the conformance sets ran with at least 7,472 of 16,384 bytes of stack free |
| storage kept across nights | the examples' statistics, the health baselines | classes × (units + 1)² numbers per output; without it, steps alone |
| feedback inputs, if the project has feedback | a button for a correction; a line sensor or a bumper for a side | the project |
| somewhere for the report | a log, a light, a message | the project |
| a radio | only for sensors that sit apart | open |

### 8.1 What the budget decides

A project states its budget and n³ fits the system to it, never substituting a default for what is left unstated
(decision 21). The same rules run on a weak device and a strong one; the budget decides how much of each layer there is.

| The budget | Smaller | Larger | Stands |
| --- | --- | --- | --- |
| memory and operations per tick | a few untrained fronts (a leaky bank, random features) per sensor | many views per sensor, frozen conv fronts where a project brings them | n³ derives the count; more different views pay (`scaling`) |
| storage kept across nights | steps alone: the reader keeps only its readout | examples: statistics refitted each night, classes × (units + 1)² numbers per output | settled (decision 36) |
| views per sensor | one: the sensor still serves its readers, but health cannot name it, since a sensor is named when two of its views are damaged | two or more: the report names the sensor, and the device mutes it where the project asks | settled (decisions 34, 70) |
| readers' scope | a reader per device, its statistics smaller by the square of the share of units it reads | one reader of every code | which reads better where is open (`long-life`) |
| feedback | none after youth; or the side of a mistake from the device's own sensors | a few corrections a day, taken at once or folded | settled for both speeds (`meaning`, `overnight`, `route`, `reroute`) |
| operations for health | the mute waits for the night | a dead sensor muted within the day, on two windows in a row (decisions 41, 70) | settled (`reroute`); its cost on a device to measure |
| spare room | the colony stays as built | growth for coverage when a missing view or sensor arrives | open (`long-life`) |

Fixed fronts also widen what perception can run on: a leaky bank or random projections need no training and little
memory, and could be cheap fixed filters in hardware. Not a plan; a consequence worth keeping in view.

### 8.2 Relations and links

Different senders are combined by concatenation, by projection into a shared space, or at the level of decisions;
codes are averaged unit by unit only within a declared group of clones, never across views that mean different things
(averaging features across different views cost in every growing colony that tried it, `adapt`). Each view relates to
k neighbours drawn at random (k = 2 to start), kept, and redrawn when one leaves: learned wiring read at or below random
in every test, while hearing some sources mattered (decision 28; `assembly`, `sweep`, `adapt`, `audit`). Relations are
of fixed kinds: identity within a clone group (peer deviation), a published projection between senses (cross-modal
distance), and a view's own code as last sent (send on change); they serve the view's checks (5.3) and health's score
(7.1). Learned relations are **parked** (section 10).

## 9. Clocks and the protocol

**Figure 7. One life, four clocks.** Each clock does a little; only the night and installs change anything lasting.

```mermaid
flowchart LR
    T["every tick<br/>sense, code, send on change<br/>decide or act<br/>an action's correction at once"]
    DY["through the day<br/>rebase decisions<br/>a decision's corrections kept<br/>a dead sensor muted"]
    NI["each night<br/>refit readers from examples<br/>take-ups, health and the report<br/>growth for coverage"]
    IS["at an install<br/>a new front,<br/>through the guard"]
    T --> DY --> NI --> IS
```

| Clock | What changes | Stands |
| --- | --- | --- |
| tick | nothing lasting, except a reader's refit or step on a correction, or a reset | the protocol as it is; decisions 39, 44 and 45 |
| day | the readers' rebasing; corrections kept; a dead sensor muted within the day, where the project asks | settled (`meaning`, `transfer`, `reroute`) |
| night | readers refitted and take-ups; health, the report, mutes and reinstatements; growth for coverage | settled except growth (open) |
| install | a front or a calibration, through the guard | settled machinery (7.3) |

**The protocol** carries codes on change, surprise, calibration updates, decisions and heartbeats, and later bundles
(signed, once the security design exists); never gradients, never a front's insides. The report needs a place on the
wire: the view card's 16 bytes and 8 flags are full, so a view's class and severity and a sensor's state need fields of
their own or an entry for the device in its heartbeat. **The clock** is the device's: its Rhythm Machine gives one
tick and one heartbeat to everything it hosts, and looks at a sensor slower than that only when it has something new;
entrainment between devices comes when radios join.

## 10. Parked and closed, and what would bring each back

A mechanism that adds nothing to the others under several conditions leaves the structure; one that a run shows pays
joins it.

| Piece | Why it left | Comes back when |
| --- | --- | --- |
| fronts that learn on the device (`learn`) | nothing under a device's reader in four closed worlds and in rendered pictures | `long-life`'s view-learning factor or a real stream shows a gain; or a code that grows (5.4) needs it |
| learned relations (the self predictor fitted on the device, relations learnt by integer LMS, the delay, the surprise byte) | edges added -0.5 to +1.1 under a device's reader (`adapt`); the fixed relations already serve health | a fault the fixed relations miss, or one caught within the day instead of nights later, and integer LMS stable in fixed point over months of a stream |
| learned wiring | at or below random in every test (`assembly`, `sweep`, `adapt`, `audit`) | closed; links are random and kept (decision 28) |
| swaps, turnover, stand-ins, successors | each cost more than it saved (`diagnosis`, `newcomers`, `succession`, `wear`) | an outage of weeks makes a stand-in pay (`long-life`) |
| views that divide, children for something new | nothing new to the views yet in a world a reader could not name | a code that grows (5.4) shows what a new view would carry |
| a colony over radio as the default | no run needed it | sensors that sit apart, and `long-life`'s layout |
| learning from "worse" alone | taught no controller at either step (`route`) | closed for steering; a richer signal is a side or a correction |
| training a conv front from scratch on the host | no experiment needs one that existing fronts do not give | one does |

## 11. Open questions, in the order of what they unblock

| Question | Unblocks | Decided by |
| --- | --- | --- |
| Does it hold on real streams? | everything: all evidence before the board is synthetic or rendered | light-habit's recordings and presses as a recorded result; `long-life`'s real tail |
| A code that takes up what its first day never showed, without breaking its readers | the one place representation learning is needed; new views for new things | a job on the box: a code that grows units for what it cannot explain, read by a controller |
| Growth for coverage, spare views for sudden stress, where the reader sits | the multi-sensor device | `long-life` |
| The cost of health on a device's tick, within the day and at night | health on the board | measured with health on the board |
| A reader's step at once, in integers, stable over months of a stream | outputs that act on a device | a measurement on recorded streams |
| Self-motion: an acting system telling its own motion from a world shift and a fault (rebasing failed in a closed loop for exactly this) | robots | a later closed-loop job: the output as an input to health's relations |
| Rebasing's window in a world that changes within a day | decisions under fast-changing light | a reader job |
| Time: prediction over sequences, not one frame back | events in order, sub-rhythms | serial-experiments native time (05, planned) |
| Whether the standard samplers and encoders give enough views on real streams | perception without a trained front | light-habit's board; `long-life` |
| How a core states its worst case so n³ can budget before measuring; a growth step's operations per tick, flash wear | budgets stated before the board | with the first cores; measured on the board |

## 12. Order of work

The roadmap (`docs/ROADMAP.md`) holds it.

## 13. Prior art and where n³ differs

Checked on 21 Nov 2026, a search, not a survey; the lines marked "from memory" were not checked.

| Work | What it does | Where n³ differs |
| --- | --- | --- |
| Reservoir computing, extreme learning machines (from memory) | a fixed random expansion and a trained linear readout | the same core shape, on devices, with diversity as a rule, readers that learn at two speeds, and health on top |
| The insect mushroom body, the cerebellum (from memory) | fixed expansion, plastic output synapses, one-trial learning | taken as the design, in integers |
| Complementary learning systems (McClelland, McNaughton and O'Reilly; from memory) | fast learning by day, slow consolidation at night | a reader's step at once and its nightly refit |
| On-device training under 256 KB (Lin et al. 2022) | sparse backpropagation on a microcontroller, one device | no backpropagation; only readouts learn |
| Inference runtimes for microcontrollers, and their operator registries (from memory) | a model trained elsewhere, deployed and fixed; kernels registered into one model's interpreter | adapts after deployment from feedback; whole fronts registered, checked at their boundary, versioned and rolled back; built from a declaration |
| Batch-norm adaptation to a new domain (AdaBN; from memory) | re-estimate normalisation statistics on the new domain | per sender, from running statistics, for outputs that decide; behind a gate for outputs that act |
| Fault detection and isolation by analytical redundancy (control engineering; from memory) | residuals against a model of the plant name a faulty sensor | no model: residuals against a view's own past and its neighbours; the device acts on them and reports them |
| Degeneracy (Edelman and Gally 2001) | different elements, same function, as biology's robustness | the rule for perception |
| Deep ensembles (Fort et al. 2019) | diversity from random seeds, outputs averaged centrally | diversity from sampling, combined by a reader, never averaged across meanings |
| Co-training (Blum and Mitchell 1998) | two views label each other, one machine | many views on devices; feedback goes to the reader |
| SET (Mocanu et al. 2018), RigL (Evci et al. 2020), Growing Neural Gas (Fritzke 1995) | prune and regrow weights or units within one network on a host | whole views, on the devices, no gradients, grown only for coverage |
| Structural plasticity on BrainScaleS-2 (2019) | local rewiring on one analog chip | no rewiring: links random and kept; health decides whom to hear |

References: Juusola et al., eLife 6:e26117 (2017); Kemppainen et al., PNAS 119:e2109717119 (2022); Krogh and
Vedelsby, NIPS 7 (1995); Fort, Hu and Lakshminarayanan, arXiv:1912.02757; Padmanabhan and Urban, Nat. Neurosci.
13:1276 (2010); Perez-Nieves et al., Nat. Commun. 12:5791 (2021); Edelman and Gally, PNAS 98:13763 (2001); Blum and
Mitchell, COLT (1998); Mocanu et al., Nat. Commun. (2018); Evci et al., ICML (2020); Fritzke, NIPS 7 (1995); Lin et
al., NeurIPS (2022); Billaudelle et al., arXiv:1912.12047. From memory, not checked: AdaBN (Li et al.), operator
registries such as TensorFlow Lite Micro's, fault detection and isolation by analytical redundancy, reservoir
computing and extreme learning machines, the mushroom body and the cerebellum as fixed expansions with plastic
readouts, complementary learning systems, neural superposition (Kirschfeld 1967), the Hassenstein-Reichardt motion
detector.

## 14. The engine: a project's files, the build, the device

**In plain words.** A game engine lets a team describe a game in files (scenes, assets, scripts against the engine's
classes), builds them into a package and runs that package on any machine, while the team's own code only connects the
controls. n³ does the same for local adaptive systems. A project describes how it takes in its sensors as Python classes and its
wiring in one file; `n3 build` turns them into bundles; one runtime runs them on any board; the project's firmware
connects sensors, outputs and buttons to names and lets n³ keep time. This section is the design (decision 47); each
part becomes spec as it is built.

### 14.1 Who owns what

| Part | What it holds | Written in |
| --- | --- | --- |
| a project's intakes | how it takes in what a sensor says (`Intake`): what it takes, its sampler, what it computes, what it is fitted on | Python, run at build time only |
| an intake's core | a computation n³'s operations cannot say | C, one file |
| a project's reader types | how an output's reader is set up (`Reader`): what it hears, how it learns | Python, run at build time only |
| a project's critics | what judges a reward (`Critic`), where n³'s own is not enough | Python, run at build time only, and C, one file |
| a project's trial | what its device meets when it is tried (`Trial`; `n3 try`) | Python, on a computer only |
| a project's `n3.toml` | the boundary (section 3) and the wiring: which view instances read which input, on which device | TOML |
| a project's firmware | compiles the folder the build wrote (14.6); a reading per input, an action per output, a press per feedback source, what was done and felt; then n³'s device loop | the project's language |
| n³ | the operations (`OpsV1`), everything after the units, the build, the runtime, the device loop | C, reached from other languages through bindings |

An intake is the project's design (decision 23); the view's codes, calibration, alarms, send policy, sender id and
heartbeat are n³'s, derived (decision 31). Nothing of an intake's Python runs on a device: it describes, `n3 build`
compiles, `n3 inspect` shows what came out.

### 14.2 A project's files

```
my-project/
  n3.toml                 the deployment file (spec/deployment.md), with view instances
  intakes/                how it takes in its sensors
    light.py                an intake of n³'s operations
    nerves.py               an intake with a core in C,
    nerves.c                  the core,
    nerves.json               and the data it is made from
    tests/test_nerves.py
    specs/nerves.md         the core's rule, in words
  readers/                reader types, where the standard one is not enough
  critics/                what judges a reward, where n³'s own is not enough
    bumps.py                a critic,
    bumps.c                   and its C
  recordings/             what intakes are fitted on
  tests/                  the whole project's
  main/                   the firmware: wiring only
  out/board/              written by `n3 build`: all of n³ the firmware compiles (14.6)
```

**The name of a file is what joins it to its others**: an intake, its core and its data share one, and stand together in
the folder's order. `n3.toml` names an intake by its file (`intake = "intakes/nerves"`), and its class names its core. Nothing
is declared elsewhere: no `__init__.py`, no list, no registration. n³ finds nothing by looking and loads only what
`n3.toml` names, with the project's folder on the Python path; helpers are imported as usual, and a project's tests import
its intakes as any other code (`from intakes.nerves import Nerves`). The folders' names, and how deep they go, are the
project's choice.

### 14.3 An intake: `Intake`

An intake says what it takes, computes in one of two ways, and says what it grows up on. Most compose n³'s operations:

```python
from math import log2
from n3e.v1 import Intake, Reading, ops

class LightLevel(Intake):
    """The light's level, and how far it stands above and below its level of the last seconds."""

    takes = Reading(kind="photoresistor", range=(0, 4095))

    def __init__(self, over_s, knee):
        self.over_s, self.knee = over_s, knee

    def sample(self, reading):
        return round(255 * log2(1 + reading / self.knee) / log2(1 + 4095 / self.knee))

    def runs(self, x, build):
        level = ops.scale(x, 8)                                    # fixed point, 8 fractional bits
        before = ops.leaky(level, shift=build.shift_for(self.over_s), start="input")
        return {"level": level, "change": ops.concat([ops.positive(ops.sub(level, before)),
                                                      ops.positive(ops.sub(before, level))])}
```

A computation n³'s operations cannot say is a **core**, C of the project's own. The class says how many and which:

```python
class Holds(Intake):
    """How hard each pad is pressed, and for how long it has been held."""

    takes = Frame("touch", (1, 4, 1))
    gives = {"pressure": 4, "held": 4}
    keeps = {"ticks": 4}
    fades = {"ticks": 1}             # seconds: over ticks the device skips, a third of it is left after one
    core = "holds.c"

    def __init__(self, longest_s):
        self.longest_s = longest_s

    def settings(self, build):
        return {"longest": round(self.longest_s / build.tick_s)}
```

and `holds.c`, beside it, has the same names in its struct, whose types say what each is, does one tick, and says at its end
that it is a core:

```c
#include "n3_core.h"

typedef struct {
    int32_t longest;                 /* a setting */
    n3_kept_u16s_t ticks;            /* kept from one tick to the next */
    n3_units_t pressure, held;       /* given */
} holds_t;

static void holds_step(const holds_t *holds, const n3_frame_t *takes)
{
    uint32_t k;
    for (k = 0; k < takes->count; k++) {
        if (takes->at[k] == 0) {
            holds->ticks.at[k] = 0;
        } else if (holds->ticks.at[k] < holds->longest) {
            holds->ticks.at[k]++;
        }
        holds->pressure.at[k] = takes->at[k];
        holds->held.at[k] = holds->ticks.at[k];
    }
}

N3_CORE(holds_t) holds_core = {
    .step = holds_step,              /* and .refusal, when some settings cannot run */
};
```

| Member | Required | What it gives |
| --- | --- | --- |
| `takes` | yes | the input it accepts: a kind and a range, or a kind and a shape; `n3 build` refuses an instance on any other input |
| `sample(reading)` | yes, for a scalar input | the byte it computes on for one reading; n³ tabulates it over the whole range into a table sampler, so any Python function can be a view's encoding and the device runs one integer lookup |
| `runs(x, build)` | yes, or `core` | its computation, composed of n³'s operations |
| `core`, with `gives`, `settings`, `keeps` and `fades` | yes, or `runs` | its computation in C, and by name what the C gives, is told and keeps, and how fast what it keeps fades over ticks the device skips |
| `experience(build)` | no | what the view is fitted on; by default the recordings of its input, sampled |

The sampler belongs to the view: the view's codes and calibration are fitted on sampled readings, so a view is built
from one kind of data, and the bundle describes it from the reading on. What varies from one project or sensor to
another (a range, a knee, a scale) is an argument of the intake. The firmware's part ends at a reading within the range
`n3.toml` states.

`Intake` is the contract as it stands until it is frozen (decision 19); once frozen, a change of its meaning comes beside
it, and intakes written before keep theirs.

### 14.3b A reader type: `Reader`

A reader decides one output (section 6). n³ builds one per output; a project may give an output a reader type of its
own, to try another way of reading, as it gives a view an intake. A reader type is a class inheriting `Reader`;
every member is optional, and a type that overrides none is n³'s standard reader (decision 36: from
examples where its device keeps bytes, by steps alone where it keeps none).

```python
from n3e.v1 import Reader

class SlowViews(Reader):
    """Decides from the slower views only."""

    def hears(self, build):
        return [name for name in build.views if name.endswith("-slow")]
```

| Member | What it gives | By default |
| --- | --- | --- |
| `hears(build)` | the names of the views it reads, each a group of its own, among its device's (experimental: and other devices') | every view on its device |
| `learning(build)` | how it learns: `Examples(rebase_s)` or `Steps(rebase_s, confirm_step)` | from `outputs.learns`, or else `kept_bytes`, and `outputs.rebase_s` |
| `readout(build)` | its readout before any feedback: weights (features × classes) and biases, as strong as a lesson at most | empty |

`build` offers `tick_s`, the output's name and classes, its device's views by name, the other devices'
(`other_views`), each view's units, n³'s own choice of learning (`standard_learning()`), and what the reader will hear of a
view for given readings (`features(view, readings)`), from which a starting readout is worked out. In `n3.toml` an output names
its type and arguments (`reader = "readers/slow_views"`, `reader_args = {...}`). A reader type configures a reader
whose rule the runtime has (`spec/arithmetic.md`, 16e and 16f). A new way of reading is tried first where only Python
runs it (the demo); once an experiment shows it pays, its rule enters the spec in integers and the
runtimes, and reader types can name it.

### 14.3c A reward, and what judges it: `Critic`

An output that acts may learn from what the device feels, with no person: a good or a bad, often late, and about nothing in
particular (`spec/critics/reward.md`). The project states what the device does that it may come to feel, and the readings
that tell how things stand:

```toml
[[rewards]]
name = "bumper"
output = "turn"
side_step = 30                      # how far one verdict moves the turn
delay_s = 3                         # the longest a bump is felt after what led to it
reads = ["range", "touch-left", "touch-right"]
acts = ["near"]
```

and the firmware says what happened, when it happens. What to make of it is n³'s, on each tick:

```c
n3_device_did(device, near, +1);        /* something was near, on the side a higher turn goes to */
n3_device_reward(device, bumper, -1);   /* a bump: which of the things done it is about, nobody says */
```

What judges is n³'s critic, unless the reward names one of the project's own (`critic = "critics/bumps"`): a class that
says what its C keeps, how fast that fades over ticks the device skips, and what it is told, and the C beside it, as an
intake with a core has (14.3), which ends in `N3_CRITIC`.

**An output that decides learns from a reward too**, and needs no critic: each choice is judged by all that was felt in the time
after it, so the project states less (`spec/arithmetic.md`, 16n):

```toml
[[rewards]]
name = "comfort"
output = "lamp"
delay_s = 3                         # a choice is judged by what is felt in the three seconds after it
```

The firmware gives what was felt with the same call, and says when a choice was not what was done, for the output was busy
(`n3_device_done`), or what another would have brought, where it came to know (`n3_device_would`). A person's press still counts, for as
much as the project says its word weighs (`feedback.weight`), and what a device shows of itself keeps the two apart: what it
felt, and what it was told.

### 14.4 The operations

What an intake `runs` (14.3) is traced by `n3 build` into a graph of n³'s operations, and the graph, with its constants,
goes into the bundle as data. The C runtime implements each operation once and runs any graph; a new front needs no C.
The ports are the returned names, in order.

**What n³ ships has the same shape.** Its leaky bank and its conv are intakes in `n3/intakes/`, named from `n3.toml` as a
project's own are (`spec/deployment.md`, "The intakes n³ ships"), so a light read by a bank takes no Python at all:

```toml
[[views]]
name = "window"
intake = "n3/intakes/leaky_bank"
input = "light-window"
```

It takes any reading its input gives, on a linear scale of its range, and remembers as far back as the project must react
within. A project that needs a part of it otherwise inherits the rest:

```python
from math import log2
from n3e.intakes.leaky_bank import LeakyBank

class Dark(LeakyBank):
    """n³'s bank on a scale with detail in the dark."""

    def sample(self, reading):
        low, high = self.takes.range
        return round(255 * log2(1 + reading - low) / log2(1 + high - low))
```

A computation that several intakes share is a function of `x` that composes the operations, as `runs` does, and returns
its values. The front's identity is the SHA-256 of its graph and constants (`spec/front.md`, 1).

**`OpsV1`, the operation set.** Each operation is an integer rule in `spec/arithmetic.md`, with its range rule (the
range of its output from its inputs' ranges), its state and scratch bytes, its cost and its own vectors. A first set,
from what the standard fronts need:

| Operation | Rule | State |
| --- | --- | --- |
| `table` | a reading (uint16) looked up in a table of bytes: the scalar sampler | none |
| `scale`, `sub`, `absdiff`, `positive`, `concat` | shift left; difference; absolute difference; max(0, x); join | none |
| `leaky(shift, start)` | `m += (x − m) >> s`, starting at the first input or at 0 | one int32 per unit |
| `conv2d` | conv's rule (`spec/fronts/conv.md`, 2): int8 weights per channel, int32 accumulator, `mbqm`, fused ReLU | none |
| `maxpool2`, `centre`, `sum_space`, `flatten` | 2 × 2 max pool; `q − zero_point`; a channel summed over space; row-major flattening | none |

Because a graph is made of known operations, n³ derives what a front declares (input shape, ports and their
largest values, scratch, state, cost) and checks every accumulator's bound from the ranges, instead of trusting the
declarations and checking the outputs. The test of the set: conv and the leaky bank, written as graphs, reproduce
`conv_v1` and `leaky_bank_v1` bit for bit.

**Versions.** The operation set has a version of its own, apart from the contracts of view, front and reader types,
as ONNX's operator sets are apart from its model format: a set only grows (a new operation, or a changed rule as a new
operation), a graph names the set version it needs, and a runtime states the highest it runs and refuses a graph that
needs more. `OpsV1` is the first set; an intake keeps its meaning whichever set its graph uses.

**The escape hatch.** A computation outside the set is the core of an intake (14.3; `spec/front.md`, 8): one struct, a
function for a tick, and the line that names them. The build runs it on the builder's machine and puts it in the
firmware's folder (14.6), so a project packs no bytes, registers nothing and lists nothing. A new kind of computation needs
C once; a new front never does.

### 14.5 `n3.toml`

The deployment file (section 3, `spec/deployment.md`) keeps its keys and gains the view instances:

```toml
[[views]]
name = "window-quick"
intake = "intakes/light"
input = "light-window"
intake_args = { over_s = 1.6, knee = 40 }
```

An output may name a reader type the same way (`reader`, `reader_args`; 14.3b). An instance names its type
by its file, the input it reads and the arguments its type takes; its device is its
input's. n³ assigns sender ids, on each device the views first and then the readers, in the file's order. An input
with no instance is left to n³, to fill from the intakes offered, once membership (7.2) builds views on its own.

### 14.6 The build and the device bundle

`n3 build` reads `n3.toml`, loads each instance's type, samples and fits it (section 5), builds a reader per output
(section 6) and the device's health (7.1), and writes **one bundle per device**: its parts (views and readers) and a
DEVICE section with what the device loop needs (the tick, the hosted senders, each input's, output's and feedback
source's name and the parts they reach, health's day and commissioning). One file to embed in a firmware, opened in
place. `n3 inspect` shows it, and `n3 check` replays a project's own recordings through it on any runtime.

**The firmware takes one folder.** Beside the bundle the build writes everything of n³'s that the device's firmware
compiles: n³'s C, the cores of its intakes, the critics of its rewards and their list, the bytes its block has (`spec/deployment.md`, "What a build
writes"). ESP-IDF, CMake and the Rust binding each take that folder as it is, so a new intake changes nothing in the
firmware's build, and what was built and what is compiled cannot come from two versions of n³.

### 14.7 The device API

The device loop that each firmware used to write (light-habit's `habit.c`: opening the bundles, the order of a tick,
the Rhythm Machine, delivery between parts, nights) is n³'s (`spec/arithmetic.md`, 16h). In C, with every buffer the
caller's:

```c
N3_DEVICE_BLOCK(block, N3_DEVICE_BYTES);            /* the device's block: devices.bytes, from the project's file */
n3_device_t *board;
n3_refusal_t refusal = {N3_REFUSAL_SIZES};          /* where a refusal stopped, for the firmware's log (16h, 16i) */
n3_device_open(block, sizeof block, board_n3b, board_n3b_len, &n3_cores, &board, &refusal);
n3_device_load(board, kept, kept_len, &refusal);    /* the last local snapshot: readouts, statistics, its days */
n3_device_input(board, "light-window", read_window, NULL);      /* int32_t read(void *context) */
n3_device_output(board, "night-light", show_night_light, NULL); /* void act(void *context, int32_t value) */
button_1 = n3_device_feedback(board, "button-1");   /* a handle, pressed from any one task or interrupt (16d) */
n3_device_run(board, log_tick, NULL);               /* ticks, heartbeats and nights on n³'s FreeRTOS port */
```

The block holds the whole device, laid out when it opens, each region sized from the bundle (decision 68):

```
block (the firmware's, aligned to 8)        every size from the bundle; none from a constant a project sets
+------------------------------+
| the device                   |  counts, names, wiring, the Rhythm Machine, where each region below starts
+------------------------------+  [guard: test builds only]
| views, in ascending id       |  each: the view, its state, its sampler
+------------------------------+  [guard]
| readers, in ascending id     |  each: the reader, its state; the statistics of a reader of examples at its d and classes,
|                              |  a reader that acts: its 16l state and rows at its d
+------------------------------+  [guard]
| health                       |  per view it scores: its record and its day's sums at its units and its others'
+------------------------------+  [guard]
| what it sent                 |  this tick's frames and the tick before's
+------------------------------+  [guard]
| scratch                      |  the most a view's tick, a refit or a night needs
+------------------------------+
```

Across a restart a firmware keeps a local snapshot (`n3_device_snapshot` with `N3_SNAPSHOT_LOCAL`: what the readers
learnt and the unit's days, after a press, after a night and every so often) and gives it back with `n3_device_load`;
a snapshot of another bundle is refused, and the device starts as its bundle gives it (`spec/arithmetic.md`, 16i,
16k; decision 69). What one unit learnt reaches others as a copy (`N3_SNAPSHOT_COPY`, decision 67), written when the
firmware asks (a gesture or a command of its own) and carried over whatever link it has; `n3_device_load` takes it
back whole on any unit of the bundle, then a reference (`n3_device_reference`) on a new unit; `n3 snapshot` checks one against its bundle
on the host. A sensor fitted after a unit learnt means a new bundle; `n3 carry` carries the old bundle's copy into it on
the host, every learnt value kept and the new sensor's weights 0, so the unit goes on from what it knew (16i, decision
95). A sensor replaced on a unit takes a reference at its input alone (`n3_device_reference_input`), every other input
read as before (16l, decision 96).
Names are resolved once, when the firmware wires them; a tick takes the presses since the last one, runs the night
when the day is over, reads each input once, samples it for each view, runs the parts in their order and calls each
output on a change. `n3_device_tick(&board, &report, sizeof report)` runs one tick for a firmware that keeps its own
loop, and the report says what the tick did (decisions, cards, frames), for a log or a radio; the last night's health
report, a closed window, what an output that acts did and what a reward's critic said are experimental and read after the
tick, through `n3_device_health`, `n3_device_window`, `n3_device_acting` and `n3_device_rewards` (arithmetic.md, 16h;
decision 75). Python offers the
same through the binding (`n3e.runtime.DeviceLoop`), and so will any
other language's binding.

### 14.8 The demo board, as a project

The demo (`tools/demo.py`) is the worked example: `tools/demo/n3.toml`, the boundary and four instances, each light sensor
read by a quick and a slow leaky bank of n³'s own (`n3/intakes/leaky_bank`), with no Python of the board's. Its bundles equal
those it once built by hand, byte for byte with the same ids. `frame.toml` beside it adds a camera, with intakes of its own.

A firmware on the device loop holds no n³ logic: it wires its inputs, outputs and feedback by name and calls n³ for
every learning step. How a person reaches the device (light-habit's presses and holds, its LEDs' blinks), where what
the readers learnt is stored (`n3_device_snapshot` gives the bytes and the report says when they changed) and what its
log says stay the project's: they are its interface and its storage, not n³'s. n³'s ports take only plumbing every
firmware repeats and that carries no choice, such as placing an embedded bundle where n³ reads it
(`n3_bundle_aligned`).

### 14.9 What stays open

A view built this way decides nothing: its readers do, and health watches its sensor (decisions 48 and 58).

Open: a sampler for frames (a crop, a channel, a frame difference), from the operations, and how an intake's `train`
records its provenance (the data, the seed).
