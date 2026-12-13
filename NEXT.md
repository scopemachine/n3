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
proved on the series 09 Webots pilot lives; the full Webots job goes to vNext
instead of closing v1. The scope of v1 is one device driving one robot on n³'s
runtime, proved on series 06's road, general across the sensor kinds a project
states, and released against a stated stable boundary.

The fix (decision 73, the owner's go 12 Dec 2026): 16l's steps move the
readout on each feature's deviation from its teaching mean, the side's trace
sums those deviations, and the ridge is a bound (α = 1/4). Series 09 had
shown the reader spin when a sensor kind's levels barely varied in teaching:
the whole-input step turned its first correction into a lasting bias (0.07 to
-0.52 rad/s), and a ridge below almost any feature's spread let a
near-constant feature take a large weight. On the pilot lives, the same seeds
on both rules, every `all` and `levels` life spins on the old rule (31 to 73
worse events a lap on the calm days) and none on the new.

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
   job (77-day lives, bars 1 to 8, the fleet of three) goes to vNext below.
   Done: the rule, its tests and vectors (decision 73), the lab arm
   (serial-experiments 06 `n3-flat`: no cost on the road; the old rule did not
   spin there). Read 12 Dec 2026: the pilot's bar fails on seeds 1 to 3, every
   failing life one where health's day rule (decisions 41 and 70) muted a
   healthy camera on a calm day, on both rules (2 lives in 12 on the old, 7 on
   the new: a robot that drives well gives the day rule more still stretches).
   Why the camera is named (series 09's README, 12 Dec 2026): health's window
   scores its second half about its first half's means, so a straight and then
   its corner score a healthy camera 0 twice running. The pilot again with
   health reporting only (the owner's call; the mute is a project's option):
   no spin, `all` within 1 of `camera` on every seed, and "at most 2 on each
   calm day" failed at the edge on seeds 1 and 3 (2.3 and 3.0, where `camera`
   alone gives 2.7). The owner (12 Dec 2026): accepted, recorded as a fail at
   the edge, as step 5's bars 7 and 11c. What remains of item 1: the step 5
   road run (the server, n³ pinned at the new rule). Health stays experimental
   in 1.0 (item 3; vNext below, "Health by what a failure costs").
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
   - *Numbers*, iterative as Linux's, not semver (the owner, 12 Dec 2026):
     1.0, then 1.1 for the next release whatever it holds; the major only
     for a break of the stable boundary, rare and announced. What follows
     v1 is vNext (the owner, 12 Dec 2026): a set of candidates, below, from
     which the owner chooses the focus and then the release it becomes; the
     "v2" of decisions 66 and 72 is that set.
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
     once a project depends on it. That review is done (decision 75,
     12 Dec 2026): the device calls are marked in `n3.h`, with the acting
     calls (`_target`, `_side`, `_taught`, `_reference`), frame inputs
     (`_frame`), `_input_shape`, the health reads (`_health`, `_window`)
     and `_acting` experimental and the rest stable. The tick report was
     split to match (decision 75): `n3_device_tick` takes the report's
     size and fills only stable fields, and the experimental facts (the
     acting bits and reports, the night's health report and its window)
     are read afterwards through experimental calls of their own, so the
     two tiers never share a struct.
     Health stays experimental in 1.0 (the owner, 12 Dec 2026): its section
     16g, its project keys (`health.*`) and its reads after the tick, so
     its response can be reshaped by what a failure costs in any 1.x.
   - *The project file, before it freezes* (`n3-config-simplify-todo.md`,
     the owner's go, 12 Dec 2026). Its item 1 is done (decision 74): n³
     stops reading `board.target`, `health.report`, `feedback.per_day` and
     `devices.tick_share`, warns where a file still states one and leaves it
     alone; `format` is the file's version, and a builder refuses a newer
     one. Bundles and vectors unchanged. Left: the projects' files (light-habit,
     held, series 07's and series 09's projects) drop the four keys when
     their pins move; light-habit reads its reset weight from a table of
     its own (`[firmware.reset_day]`, 12 Dec 2026, uncommitted there), so its
     pin can pass decision 74. The proposal's items 2 to 4 come after the
     release (the owner, 12 Dec 2026; vNext below).

**Not in v1, and where each item went.**

- The full Webots job (series 09's 77-day lives, bars 1 to 8, wear and restart
  days, a fleet of three given the copy): vNext (below). v1 holds the
  Webots pilot lives under remaining item 1, which is where the series 09
  finding lives; the documents must say which evidence is pilot and which is
  the full job, so neither is overstated.
- Messages between devices, bodies and the owner's body graph: vNext.
- Memory beyond statistics, rows and snapshots; sequences and sub-rhythms;
  readers per mode; a rhythm of the reader's own: research (series 08, board
  M4). Today's memory is natural's statistics, an acting reader's rows, the
  days, and the snapshots. Nothing in v1 redesigns it.
- Noticing the new and acting on it (`foresee`: rung 1 in the lab, rung 2 open):
  research (series 06). A frozen joint predictor with the command notices the
  box at 0.89 to 1.30 m and tells the robot's own push from the world's, but
  surprise opens too late to teach from; passing needed an oracle gate from
  3 m reading the front units, not the codes. Whether a reader may hear front
  units while surprised, or a code may grow, is a vNext architecture question,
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

## vNext: what may follow v1

The candidates after v1 (the owner, 12 Dec 2026): the owner chooses the focus
among them, and that choice names the release. The largest is a body.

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

**Also to consider** (the owner, 7 Dec 2026, from two questions: what kernels teach about many platforms, and what
calling n³ an engine asks of it). Ideas, not decisions; each enters through its own decision when vNext's focus is chosen.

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
- *What a snapshot holds while calls pend* (the owner, 8 Dec 2026, from step 5's pilot). `taught` and a reference day
  pend until the next tick (16h), so a copy snapshotted between `taught` and that tick is a device still teaching; on
  the new unit its reference day is refused with nothing changed (16l) and it holds its last target for good. Series
  06's harness now ticks once before copying; a firmware can fall into the same trap. Ways out: refuse a copy-scope
  snapshot while a `taught` pends, take pending calls into the snapshot, or report the refusal where a firmware sees it.
- *Health by what a failure costs* (the owner, 12 Dec 2026, from series 09's pilot, where health's day mute switched
  off a healthy camera and cost the robot its drive). Where it comes from: mutes have mostly not paid (decision 37:
  muting at a severity cost on calm days; series 05: slower trust after relapses cost; decision 70: the mute opt-in
  because only a robot's dead camera showed a gain), and the false mutes cost a lot (series 08's knee, series 09's
  camera), because a mute is all or nothing and is undone only after two good nights. The owner's idea, whole: weigh
  a doubtful sensor down instead of switching it off, act by how many of the crucial sensors are degraded, and grade
  the response by how much a sensor's failure matters to the project, by analogy with soft, firm and hard real-time
  (an analogy, not those terms): a failure tolerated and reported; attenuated (weights, actions); or critical, where
  the sensor is muted or the system's goal becomes reaching a safe state that risks no one around it or the
  operation. Holistic, since what is acceptable depends on the body: a lamp, a robot, later perhaps vehicles, drones
  or boats (not planes; not a short-term concern). A shape discussed the same day, not decided: the stakes are the
  project's to state (per input and output; n³ cannot know a lamp from a boat), how much an output relies on a
  sensor is measured (its share of the output's value), and how sure health is of a sensor is measured, as a
  confidence that moves both ways within the day; n³ gives weights that follow confidence (a ridge per node, the
  mute its limit), caution on an output (its slew and safe value, 16l) and a mode the device reports (normal,
  degraded, critical), while reaching a safe state is the project's behaviour (land, dock, stop), as the Simplex
  pattern hands a learned controller over to a simple trusted one (from memory); n³'s fixed floor drove a stuck
  camera far better than the lab's (06, step 5). What the stakes set: the evidence health needs before it acts, a
  hair trigger for a critical sensor, patience for a tolerated one; one rule at one operating point is what fails
  today. What it rests on first: a detector that tells a still road from a dead camera (series 09's diagnosis: the
  window's halves are scored about the first half's means). A first job, cheap, on series 06's road: today's mute,
  graded weights, graded with a declared critical tier handing over to a safe stop; measured on calm days' false
  alarms, fault days, time in the safe state and mistakes while degraded. What the release needs from it: health's
  project keys (`health.mute`, `commissioning_s`) and section 16g stay in the experimental tier until this lands
  (item 3, two tiers), so the project file's stable part does not freeze an all-or-nothing mute.
- *The project file, simpler* (`n3-config-simplify-todo.md`, items 2 to 4; the
  owner, 12 Dec 2026: after the release): node and reader defaults in code, so
  a project's `args` override rather than require; the derivations, one key at
  a time, each on its decision 53 job (`outputs.step`, `rebase_s`, the heard
  set); deployments built from code, with a bit-for-bit test against the file.
- *Going straight to vNext: taken, with the pilot kept in v1* (decision 72, 9 Dec
  2026). v1 releases after the road robot on n³'s runtime
  (step 5, held 8 Dec 2026), the series 09 acting-reader fix proved on its
  Webots pilot lives, and light-habit's pin move; the full series 09 job is
  a vNext job, its devices and messages added there. What it costs, stated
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
release with its stable boundary stated. Then vNext, its focus the owner's
choice among the candidates (the full series 09 Webots job, the walker and
body graph as research first, the project file made simpler); memory, sequences and
learning-from-consequences stay in serial-experiments until an experiment pays
for them. light-habit keeps recording real days. What is being done across the
repositories, and what waits, is on the research board (`../board.md`); this file keeps n³'s versions and stages.
