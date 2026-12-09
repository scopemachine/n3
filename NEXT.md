# NEXT: towards an engine for local adaptive and intelligent systems

The plan across the roadmap, in stages: in which order n³ moves from what it is to what it is for. `docs/ROADMAP.md`
keeps the v0 architecture's items, what is done and what is parked; the research board (`../board.md`) what is being
done now across the repositories. Every stage keeps `AGENTS.md`'s rules: experiments
decide, spec before implementation, tests first, bit for bit.

## Where n³ stands

**The focus is small and medium systems** (decision 72): one device sized by a stated budget, no heap, working with
no network; then one robot or one body of a few such devices, a device per part only where sensors sit apart, units
made in copies. An item joins the plan only when a named small or medium project needs it, inside its budget, with
its experiment or its measured tick in hand. Out of focus: general model hosting, cloud and broker machinery in the
product, a ROS 2 node shipped by n³, colony consensus. Outside models enter as frozen fronts or slow supervisors; an
ONNX importer and a reader extension point are conditional, each on its trigger (decision 72), and the split for
outside models stays the owner's.

Read from the code, n³ today is a spec-first, bit-exact integer runtime and builder for devices that decide and act,
that people correct and teach, and that look after their own sensors: every part laid out from its bundle (decisions
68 and 71), readers that learn from presses at once and at night and outputs that act from a demonstration, health
that names a dead sensor and reports it, muting it where the project asks. Underneath sits the network built first
(the protocol, heartbeats, liveness, resolvers that settle who acts), idle and frozen until a project whose sensors
sit apart states why.

What each word of the aim has to earn:

| Word | Earned when | Today |
| --- | --- | --- |
| engine | a second project, outside these repositories, is built from n³'s documents and files alone, its firmware holding no n³ logic | one project (light-habit); no `n3-engine` package yet |
| local | every limit follows from the budget a project states, not from a constant fixed at compile time | a project's sizes are its own (decision 71); what still fixes a limit is a format's (13 parts to a heartbeat, 16 inputs and outputs) or an arithmetic bound's |
| adaptive | decisions and actions keep improving, or hold, on real streams, from little feedback | decisions in simulation and on one board; actions in simulation only |
| intelligent | it acts in a closed loop, tells its own motion from a shift of the world and from a fault, works over time (sequences), and takes up what is new to its senses | open (`docs/architecture.md`, 5.4 and 11) |

Until the closed loop and self-motion hold, "adaptive and self-maintaining" is the honest description.

## Done: stages 0 and 0.5 (6 Dec 2026)

- **Stage 0, the current state said accurately**: reader and resolver as two concepts (a refactor); heads, canaries
  and the shadow removed from nodes (decision 58); one design document; the scope of a node's own checks
  (architecture 5.2-5.3); stale instructions fixed. Left open from it: a covered camera that falls silent is left to
  liveness, the stuck rule and health, and whether that is enough across devices is a stage 3 question.
- **Stage 0.5, the device's time**: the Rhythm Machine owns time (decision 59), days kept across restarts (60), natural
  statistics taken back after a restart (61).
- **light-habit moved with the pin** (light-habit `43acc80`, pinned at `bc1af46`): the reader parts, `n3_device_press`,
  the action callback taking an `int32_t` (decision 65), one local snapshot through `n3_device_snapshot`/`load`.

## v1: one robot that acts on n³'s own runtime (branch `v1-next`)

Decisions 66 and 72: steps 1 to 5 stand as done and are collapsed below; the
acting reader's generality fix comes first (the price of the control claim),
proved on the series 09 Webots pilot lives; the full Webots job opens v2
instead of closing v1. The scope of v1 is one device driving one robot on n³'s
runtime, proved on series 06's road, general across the sensor kinds a project
states, and released against a stated stable boundary.

Why the fix comes first: series 09 (board inbox, 9 Dec 2026) showed the acting
reader spins when a sensor kind's levels barely varied in teaching (the
whole-input-normalised step turns its first correction into a lasting bias,
0.07 to -0.52 rad/s, and the ridge lets a near-constant feature take a large
weight). "One robot acts" is only proved for the views already tried until
16l's step and ridge are per feature. Both are uncentred: the step divides by
Σ x² and the refit ridges G / n, so a feature with a large mean and little
spread dominates both and acts as a second bias. That is a known problem of
adaptive filters (from memory: a large mean spreads the input's eigenvalues),
whose usual cure is to centre the inputs and give the bias a step of its own:
engineering, not research. Candidates: a step on the features' deviation from
their teaching means (the usual cure), or one local to the state; a ridge per
feature, or features weighed by their spread in teaching, or a bound on each
feature's influence (its weight times its code's span within a stated share of
the output's range, in the manner of 16l's other bounds). It changes outputs
and vectors and refines decision 65, so the choice gets a decision of its own.
Spec first (16l), tests first, the affected vectors regenerated and named in
the commit.

**Done: steps 1 to 5.**

- The output that acts, specified and built (`6d5b05d`, `a7e90f2`; decision 65,
  `arithmetic.md` 16l): demonstration, targets, sides, the gate, no night,
  rows, a copy with its reference day. Two outputs that act on one device tested
  through the device loop (`9a8f1ba`).
- The copy as a snapshot (decision 67), one snapshot format in two scopes
  (decision 69), one block laid out from the bundle (decision 68), a project's
  sizes of its own with frame inputs and OpsV2 (decision 71; `746397a`,
  `7a0b3b5`, `5a02ebc`).
- Device-level golden sets `device_act_v1`, `health_day_v1`, `device_day_v1`;
  health reports by default, the mute on request (decision 70).
- `route`, `reroute` and `detour` on n³'s own runtime (step 5, read 8 Dec 2026):
  the robot drives as the lab's model (0.31 worse a lap against 0.48), composes
  (93 % below the fixed driver), gate and long life hold, copies and a copy of
  a copy within (bar 7 at the edge), a new road -53 %; 11 of 14 bars passed
  (bar 5, a demonstration without dither, failed as foreseen on the first dim
  day; bars 7 and 11c failed at the edge). Nothing entered the spec from it.

**Remaining, in order.**

1. **The acting reader generalised, proved in Webots** (above). The spin was
   found closed-loop in series 09 (Webots), so the fix is proved there, not
   only on the lattice: the unit and vector tests (16l, both readers) and a
   lab arm with near-constant features are necessary, the series 09 pilot
   lives are sufficient. Done when the pilot (6-day lives, seeds 0 to 3, arms
   `camera`, `all`, `levels`) passes its bar in calm: `all` at most 2 worse
   events a lap on each calm day and within 1 of `camera`'s second, with no
   spin; and the step 5 road robot run again on the new rule, every step 5 bar
   that passed still passing (a bar fixed before the run). The full series 09
   job (77-day lives, bars 1 to 8, the fleet of three) opens v2 below.
2. **light-habit moved onto the v1 pin.** Its calls already moved (`43acc80`,
   at `bc1af46`); what is left is its bundle rebuilt past decision 71 (the
   graph's blob version 2). A rebuilt bundle has another fingerprint, so the
   board's snapshot is not taken back and its wish is taught again: move it
   once, on the release's pin, after item 1.
3. **The release, with its boundary stated.** Pre-alpha (decision 19) ends
   here by decision, not by drift; the documents and this file said as v1.
   The policy that decision writes is the owner's call (9 Dec 2026, from "I
   can see that scaling fast, but each device call would need to be as
   stable as syscalls"):
   - *Numbers*, iterative as Linux's: 1.0, then 1.1 for the next release
     whatever it holds; the major only for a break of the stable boundary,
     rare and announced. Milestones are named by what they hold ("the
     body"), not "v2"; the "v2" of decisions 66 and 72 and of this file is
     renamed with them at the release.
   - *The stable boundary*: the bundle, the protocol, the project file and
     the snapshot, each versioned by a whole number of its own (the graph
     blob and its operation sets already are); and the calls a firmware
     makes (`n3_device_*`, and the port it fills), as stable as a kernel's
     system calls. A runtime reads every format version since 1.0, so a new
     release runs an old bundle without a rebuild, takes back its snapshot,
     and a board keeps what it was taught across a pin move. The rest of the
     C API (nodes, readers and parts used on their own) promises nothing.
   - *Stable means additive*: a call never changes its meaning; a new need
     gets a new call (as Linux's `openat2` beside `openat`), and a call that
     may grow options takes a sized struct whose missing fields read as zero,
     the old behaviour (decisions 62 and 68).
   - *Two tiers*, as decision 19 already labels spec sections: a device call
     and its spec section are stable or experimental, marked in `n3.h` and
     the spec. An experimental one may change in any 1.x and becomes stable
     once a project depends on it. Today every device section (16b to 16l)
     is experimental, so before 1.0 one review of the 21 device calls says
     which become stable; the acting calls (`_target`, `_side`, `_taught`,
     `_reference`) and frame inputs (`_frame`), days old and used only by
     the robot's series, are candidates to stay experimental.

**Not in v1, and where each item went.**

- The full Webots job (series 09's 77-day lives, bars 1 to 8, wear and restart
  days, a fleet of three given the copy): v2's first job (below). v1 holds the
  Webots pilot lives under remaining item 1, which is where the series 09
  finding lives; the documents must say which evidence is pilot and which is
  the full job, so neither is overstated.
- Messages between devices, bodies and the owner's body graph: v2.
- Memory beyond statistics, rows and snapshots; sequences and sub-rhythms;
  readers per mode; a rhythm of the reader's own: research (series 08, board
  M4). Today's memory is natural's statistics, an acting reader's rows, the
  days, and the snapshots. Nothing in v1 redesigns it.
- Noticing the new and acting on it (`foresee`: rung 1 in the lab, rung 2 open):
  research (series 06). A frozen joint predictor with the command notices the
  box at 0.89 to 1.30 m and tells the robot's own push from the world's, but
  surprise opens too late to teach from; passing needed an oracle gate from
  3 m reading the front units, not the codes. Whether a reader may hear front
  units while surprised, or a code may grow, is a v2 architecture question,
  not a v1 feature.
- Readers beyond the linear readers: no v1 work. The one flexible shape with
  evidence is the gated second readout of `foresee`, and it waits on its
  experiment like the rest.
- Teaching an acting reader from nothing; learning from consequences (rung 4);
  self-motion as a crossed-device relation: open research (`clone`, board M5,
  architecture 11). Youth for an output that acts means a day of demonstration
  fitted over its rows as a distribution, before any correction steps it; that
  is why corrections alone from empty lose on dim days. It is not decision 54's
  youth batch for decisions, which decision 55 removed: a person's presses
  teach a capped front, and a device keeps what they taught.
- Radio, signed bundles and authenticated messages: the hardening backlog.
  An ONNX importer and a reader extension point for outside models (the way
  an RL learner would enter): conditional, each on its trigger (decision 72),
  and the board's split question, the owner's. Nothing travels over the air
  in v1.
- Stability at a border (the board's flicker, an actuator's chatter): a dead
  band on a node's code is a candidate rule for both; it enters through an
  experiment if a board project needs it. Not committed in v1.
- How a copy snapshot is carried to the unit that receives it, and set again
  there (the owner's note under the old step 2): an open process decision,
  for the owner to settle flexibly and securely. The runtime half stands
  (decision 67); the gesture and the link stay the project's.

## v2: a body (after v1)

Research first, in serial-experiments, before anything enters n³. Its first
job is the full series 09 Webots job (series 09, `boring-machine-disturbed-sleep`):
77-day lives on n³ in its C controller, several sensor kinds, two outputs that
act, faults injected at the reading, bars 1 to 8 fixed 8 Dec 2026, and a fleet
of three given one robot's copy; v1 holds only its 6-day pilot lives (above).
Then devices per part. A robot made of devices: the walker (series 08) or a
MuJoCo body (open source, actively released through 2026: bodies with joints and contacts). Devices per part, with
messages between them: the protocol, heartbeats, liveness and the election exist; the device loop's sending and
receiving do not. **The owner's body graph** (7 Dec 2026; research first, as the rest of the body, decision 72):
each device a node of the body's graph and the body's
junctions its edges, an edge carrying weight, since what happens below a junction moves what is above it: a damaged
leg is felt first by its direct neighbours, which balance it out (more force, a different balance), and the whole
body coordinates over the graph. With it: readers per mode and a rhythm the device keeps itself (series 08,
`remember`), self-motion, relations and health across devices.

**To consider for v2** (the owner, 7 Dec 2026, from two questions: what kernels teach about many platforms, and what
calling n³ an engine asks of it). Ideas, not decisions; each enters through its own decision when v2 is planned.

- *A port contract.* What a firmware wires today by hand (the clock, a snapshot's saving and loading, the radio,
  the log) as one written contract with generic fallbacks, each platform a port of it (ESP-IDF, the micro:bit, a
  host, Webots), as a kernel keeps a thin layer per architecture. A Zephyr module would reach its boards at once.
- *A board as data.* As a device tree lets one kernel boot many boards: which pin is which input, stated in the
  project, so one firmware serves a family of chips (68 already lets one firmware run any bundle its block holds).
- *Input kinds as classes.* A reading and a frame (decision 71) are the first; next, a stream faster than the tick
  (an IMU, audio windows) and an event (a button, an interrupt), with several rates on one device (series 08's
  sub-rhythms).
- *Reference kernels and fast ones.* The C operations stay the reference; kernels per chip (the ESP32-S3's vector
  instructions, CMSIS-NN on a Cortex-M) behind the same call, proved by the golden vectors bit for bit.
- *What stays stable.* As a kernel never breaks its programs: from the release on, the bundle, the protocol and the
  project file are the boundary, versioned (the graph's blob and its operation sets already are). Moved into v1's
  release (item 3), with the question this bullet left out: a kernel may change its insides because its drivers live
  in its tree, while n³'s firmwares live outside it and call the device calls directly.
- *The graph as a verified program.* n³'s graphs are close to the kernel's eBPF: a versioned set of operations, every
  bound checked before the first step, the same program on every chip; its history is a guide for growing the sets.
- *An engine's missing pieces.* In focus: a link layer, so a message's size is the link's (ESP-NOW's
  250 bytes today) and not n³'s; tooling (an inspector of a running device, a cost per operation, recording and replay,
  which bit for bit makes exact); releases on the usual registries with a compatibility policy; a first-project tutorial
  (light-habit could be it). Conditional (decision 72), each on its trigger: more ports (an RP2040 or STM32, or
  Zephyr), one named project at a time; an importer of quantised ONNX models into graphs, narrow to n³'s operations,
  when a named project brings a front trained outside n³ (about two or three stages the size of decision 71's (A),
  with fully connected, depthwise and strided convolutions, a residual add, a clamp, a lookup table, signed zero
  points; transformers are out of reach); an extension point for readers, held to the front contract's checks
  (declared state and bounds, a safe value, refused whole, vectors), when an outside learner shows on a device that
  it keeps them (the board's "Health on outside models"). Until then outside models enter as frozen fronts or slow
  supervisors; whether n³ needs a split for them is the owner's.
- *An acting reader and features that never varied in teaching* (series 09, 9 Dec 2026, building step 6). With the
  camera and ground sensors the robot drives; adding a new kind of sensor as raw levels (light, range, wheel speeds),
  each alone, makes it spin. Those levels barely moved while the demonstrator taught, and the reader's ridge (16l, a
  fixed amount in codes' units) lets such a feature take a large weight; wheel speeds and the turn rate also teach the
  reader to repeat its own turn (self-motion). The owner's call: fixed in the project first (code-like node types,
  self-motion kept from the turn), the raw levels kept as a measured arm; whether 16l should scale its ridge per
  feature, or weigh a feature by its spread in teaching, was left open. Later the same day: the project fix did not
  hold (seeds 1-3, two calm days: `camera` about 2 worse events a lap, `fixed` on every sensor 8-33, `all` 39-54 with
  110-160 rescues), and a wider spread floor in the node types changed nothing (n³ standardises features itself). The
  spin comes from 16l's target step: it is normalised over the whole input, so when most features barely change
  from one state to the next, a correction (step 0.5) moves the output by nearly as much everywhere and stays as a
  bias (the turn jumps from 0.07 to -0.52 rad/s at the first correction and holds). A step of 0.03 softens it but
  does not reach `camera`. The owner (9 Dec 2026): both, the ridge and the step, are for v1, addressed before series
  09 runs. Candidates: a step on the features' deviation from their teaching means, or one local to the state (a
  kernel); a ridge per feature, or features weighed by their spread in teaching.
- *What a snapshot holds while calls pend* (the owner, 8 Dec 2026, from step 5's pilot). `taught` and a reference day
  pend until the next tick (16h), so a copy snapshotted between `taught` and that tick is a device still teaching; on
  the new unit its reference day is refused with nothing changed (16l) and it holds its last target for good. Series
  06's harness now ticks once before copying; a firmware can fall into the same trap. Ways out: refuse a copy-scope
  snapshot while a `taught` pends, take pending calls into the snapshot, or report the refusal where a firmware sees it.
- *Going straight to v2: taken, with the pilot kept in v1* (decision 72, 9 Dec
  2026). v1 releases after the road robot on n³'s runtime
  (step 5, held 8 Dec 2026), the series 09 acting-reader fix proved on its
  Webots pilot lives, and light-habit's pin move; the full series 09 job is
  v2's first job, its devices and messages added there. What it costs, stated
  in v1's release: the physical-world evidence is pilot lives (6 days, calm
  bars), not the full 77-day job with its fault, wear, restart and fleet bars.

## Stage 2: real streams, chosen for what n³ claims

- light-habit's days and presses recorded as a result (layer 06).
- A second real kind of sensor, chosen for a claim: real sensor faults with a known truth for health; a process
  people really correct for the readers.
- The fronts derived from what a project states (decision 53), so that fronts which describe nothing are caught at
  the build, not found in a series.

## Stage 3: the network, with actuators

The second board is a robot. One board first (sensors and motors on one device: stage 1 on hardware), then split
into a sensing device and a driving device over ESP-NOW. One test bed then answers, in order: relations across
devices, health's two far relations, where the reader sits (`long-life`), and the resolver role as failover for one
actuator. The protocol, heartbeats, liveness and the election exist; security leaves the backlog here, since
messages travel over the air. Needs the owner's approval (a board, motors). A device's limits reach its firmware as a
generated header ("Throughout: the engine"), so the robot compiles n³ to a budget of its own.

## Stage 4: the intelligent part

Research through the evidence ladder (serial-experiments first, nothing in the engine until it pays): native time
(sequences, sub-rhythms), a code that takes up what its first day never showed (architecture 5.4, the box), spare
nodes for sudden stress.

## Throughout: the engine

- Device limits derived from the budget at build time: `n3 build` writes what a bundle needs, the runtime checks it,
  in place of fixed constants. Today about 25 compile-time constants in `n3.h` (4 nodes and 4 readers a device, 2
  natural readers, 64 reader features, 32 commissioning nights...) set every project's limits from n³'s source: a
  9-stream wearable was refused (serial-experiments 07, `notice`), and an S3 with 8 MB of PSRAM gets a small chip's
  caps. Agreed with the owner (6 Dec 2026): **the project states each device's budget** in the deployment file
  (memory for n³, bytes kept across restarts, the tick), and **`n3 build` derives what each device needs** from its
  bundle and refuses, with the reason, a project that does not fit. Still no heap, and always an upper limit.

  **Settled: one block laid out from the bundle** (7 Dec 2026, the owner's go; decision 68; `deployment.md`, "A
  device's block"). The firmware gives `n3_device_open` one aligned block; n³ lays the device out in it, each part
  sized to its own bundle, and `n3 build` refuses a device whose needs exceed its `bytes`. The build integrations
  read that number from the project's file, so a firmware handles no header; a test build checks guard bytes between
  the regions. The demo's devices need 43 to 129 KB on a 64-bit host, against 1.66 MB at the old host limits. The
  caps for one part go with decision 71 (step 5): only formats and the readers' arithmetic fix a limit.
- The `n3-engine` package.
- A second project built from the documents alone: the test of "engine", and a list of what the documents still
  leave unsaid.

## Order

v1 on `v1-next` (decisions 66 to 72): steps 1 to 5 done (the acting reader,
the copy, one block and one snapshot, the road robot on n³'s runtime); next,
the acting reader generalised for near-constant features, proved on series
09's Webots pilot lives, light-habit moved onto the release's pin, then the
release with its stable boundary stated. Then v2, opened by the
full series 09 Webots job as its first body,
the walker and body graph as research first; memory, sequences and
learning-from-consequences stay in serial-experiments until an experiment pays
for them. light-habit keeps recording real days. What is being done across the
repositories, and what waits, is on the research board (`../board.md`); this file keeps n³'s versions and stages.
