# NEXT: towards an engine for local adaptive and intelligent systems

The plan across the roadmap, in stages: in which order n³ moves from what it is to what it is for. `docs/ROADMAP.md`
keeps the v0 architecture's items, what is done and what is parked; the research board (`../board.md`) what is being
done now across the repositories. Every stage keeps `AGENTS.md`'s rules: experiments
decide, spec before implementation, tests first, bit for bit.

## Where n³ stands

Read from the code, n³ today is a spec-first, bit-exact integer runtime and builder for small classifiers on a device
that people correct and that look after their own sensors: up to 4 fixed views and 4 decided outputs a device,
readers that learn from presses at once and at night, health that names a dead sensor and stops listening to it.
Underneath sits the network built first (the protocol, heartbeats, liveness, resolvers that settle who acts), idle
until a second board. The network stays a goal: today's focus on one device is an order of work, not a scope.

What each word of the aim has to earn:

| Word | Earned when | Today |
| --- | --- | --- |
| engine | a second project, outside these repositories, is built from n³'s documents and files alone, its firmware holding no n³ logic | one project (light-habit); no `n3-engine` package yet |
| local | every limit follows from the budget a project states, not from a constant fixed at compile time | the device's limits are compile-time constants (4 nodes, 4 readers, 2 natural readers); FatigueSet's 9 streams met them |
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
- **light-habit, when its n³ pin moves**: `reader_from_bundle` in place of `resolver_from_bundle`, no `parts.canaries`,
  `NO_CLASS` or a report's `cls`, card flags 3 and 4 renamed, `n3_device_press`, its bundle rebuilt past decision 64,
  and its action callback taking an `int32_t` (decision 65).

## v1: one robot that acts, simulated (branch `v1-next`)

Decision 66 (7 Dec 2026, the owner's): v1 is feature-complete when one device drives a simulated robot on n³'s own
runtime through what the lab showed: taught by a demonstration, corrected at once, stepping away from the side it
erred by, a dead sensor muted within the day and taken up, rebased only while the world has moved, and what it learnt
copied to other units made like it. Two worlds prove it: series 06's road (`route`, `reroute`, `detour`) through
`DeviceLoop`, then a Webots world as the final milestone, n³ compiled into the robot's controller as into a firmware.
One device: messages between devices, bodies and readers per mode are v2's. Why this and not the walker: every piece
of v1 already stands on evidence and a decision (34, 38, 39, 40, 41, 65), where the walker needs research first
(series 08: no layout walks without a reader per stride step, and the stride's state is not n³'s yet).

1. **The output that acts, specified and built**: done (`6d5b05d` the spec, `a7e90f2` the build; decision 65,
   `arithmetic.md` 16l, `bundle.md` 18). `act_v1`, `n3_acting.c`, the device loop (`n3_device_target`, `_side`,
   `_taught`, `_reference`; the action takes an `int32_t`; rows in the kept bytes; the saved block; mutes taken up),
   the Python and Rust bindings, the deployment keys and the build, fuzzing; every test passes at both limits. What
   the integers change from the lab, which step 5 re-measures: the gate's statistics are a leaky mean and square over
   2^r ticks in place of a lap's window, and the step, trace and ridge are integer forms.
2. **A copy, through the host** (the owner's aim from 6 Dec 2026: what one device learnt, used by many made like it,
   for mass production; `clone` tested it). The rule is in the spec (`arithmetic.md` 16i, "A copy"): the saved bytes
   and the kept bytes, checked against the bundle, taken back on any device of that bundle and firmware build, then a
   reference day for each output that acts. To build: a host side that saves a taught device's pair, checks it
   against its bundle (fingerprint, lengths, the firmware's limits) and gives it to the next units (in `n3` and the
   Rust binding), and a firmware gesture or command to take one in. **Built** (7 Dec 2026, decision 67, 16i "A
   snapshot"; the owner's calls: a device call, n³'s format over the firmware's link, integrity now and a signature in
   the hardening phase, the same load on any unit): `n3_device_snapshot` and `n3_device_load` (statistics field by
   field, so a copy moves between firmwares of other limits; checked whole, refused with nothing changed),
   `DeviceLoop.snapshot`/`load`, `n3.snapshot` and `n3 snapshot <bundle> <snapshot>` on the host, Rust's
   `Device::snapshot`/`load`; the gesture or command that triggers it is each project's. (owner note, written by him here, ask them when relevant: the idea is to have some snapshot method that gets triggered and sends what should be sent somewhere that receives it (we shall decide what's the most flexible and secure process) and that should be able to be set again on the same device or another)
3. **A device-level golden set with an output that acts**: done (7 Dec 2026). `device_act_v1`, from
   `tools/demo/act.toml`: taught, corrected, gated, restarted, a dead sensor muted and taken up, a copy on another unit
   with its reference day; replayed by Python, C (both limits) and Rust (whose `Device` gained the acting calls and
   save/restore), and fuzzed. Seen in it, for step 5's measurements: the gate opens on calm ticks when a slower view
   still settles while a person drives, and barely under dimming on views made mostly of changes.
4. **Health reports by default; the mute on request** (decisions 41 and 70; architecture 7.1; spec 16g). Settled
   and built: unstated, health reports and mutes nothing; `health.mute = "night"` mutes by the nightly rule, `"day"`
   also scores each window of 250 counted ticks and mutes a sensor named in two windows in a row (06,
   `probes/day_mute.py`: one window named a healthy camera on a still stretch, two in a row none). The DEVICE
   section's mute byte, `n3_health_window` and the device's window report (C, Python, Rust); `health_day_v1` and
   `device_day_v1` (the lamp muted within day 2); the ESP32 vectors partition grown to the flash's end (6.9 MB).
5. **`route`, `reroute` and `detour` on n³'s own runtime**, through `DeviceLoop` instead of the lab's model of it, on
   the rendered lattice: the camera nodes as node types of that project, a reader of about 144 features (above
   today's cap of 64). Bars fixed before the run, against the lab: the composed robot (`reroute`: 0.6 worse events a lap
   against the fixed driver's 8.7), the copy (`clone`), a road of another shape (`detour`). Also measured: the leaky
   gate against the lab's window, the integer step's stability over long lives (architecture 11), a demonstration
   without the lab demonstrator's dither, and copies onto other units, one taken after days of corrections and a copy
   of a copy. The plan found that n³ could not take the robot (one whole number an input, 8 senders, 64 features, sides
   to 255), so the step started with decision 71, done in three stages (8 Dec 2026, built with Muse): (A) the graph's
   blob version 2 and OpsV2 (`avgpool2`, `delay`, `resample`: the lab's nine views as n³ operations exactly;
   `746397a`), (B) frame inputs through the device loop (`7a0b3b5`), (C) every part laid out from its bundle
   (`5a02ebc`; every existing device needs less memory). Left from (C): the parts' sizes are computed apart from
   their layouts, with slack for padding; one function that lays out and measures would keep them from drifting. Then series 06's project (its camera node types, built from
   n³'s operations), probes of the codes against the lab's and of a tick's time, the three jobs with their bars, seed
   0 locally, and the jobs run on the server: **done, read 8 Dec 2026** (series 06 README, "Runs and results"). The
   robot on n³ drives as the lab's model of it (0.31 worse events a lap against 0.48), composes (93 % below the
   fixed driver), its gate and long life hold, copies and a copy of a copy within (bar 7 at the edge: upper end 0.01
   past), a new road -53 %; a demonstration without dither costs on the first dim day, as foreseen. Nothing goes
   into the spec from it.
6. **The final milestone: one robot in Webots** (a new series in serial-experiments). Webots (open source, Cyberbotics;
   R2025a, from a search on 7 Dec 2026: check the version and licence before installing) runs a robot's controller
   in C, so n³ links into it as into a firmware: its block, a local snapshot in a file standing for flash,
   restarts. What it adds to the road: rendering live at any pose (no lattice), several kinds
   of sensor on one device (a camera, proximity, ground and light sensors, an IMU, as on a small teaching robot) and
   health across them, two outputs that act (the wheels, or a turn and a speed), the world's changes from a supervisor
   (the light, obstacles, sensor noise; a stuck or blind sensor injected at the reading), and a fleet: one robot
   taught, its copy given to the others, each with its reference day. Installed in a podman container, run offline (the
   owner's condition, 7 Dec 2026), after a probe of its speed on this machine's CPU and of whether a seed repeats.
   Needs from n³ on the way: several outputs that act on one device, tested (16l allows them); node types for the new
   kinds of sensor, built from n³'s operations in that project, with no change to n³'s source.
   *Under way (8 Dec 2026)*: two outputs that act on one device tested through the device loop, each taught,
   corrected, referenced, restarted and copied on its own (`python/tests/test_acting.py`; no runtime change needed).
   Webots R2025a chosen by the owner over R2027a (5 days old), Apache-2.0, in an image built from the release's .deb
   checked by its sha256 (serial-experiments `series/09-boring-machine-disturbed-sleep`). Its probe: offline only with base nodes (the
   standard objects are fetched from GitHub at load), a run repeats byte for byte by seed, cameras cost the time
   (28 x 28: 66 times real time; off: several hundred).
7. **The release**: light-habit's pin move (the list under "Done"), the documents and the ROADMAP said as v1.

Stability at a border belongs here too: the board's flicker is the decision's form of an actuator's chatter, and a
dead band on a node's code (hysteresis in its quantiser) is a candidate rule for both.

**Not in v1**: messages between devices, bodies and the owner's body graph (v2); readers per mode and a rhythm kept
by the device (series 08); self-motion, needed before a robot acts in the world (v2, before hardware: `route`'s probe
found the robot's own wobble moves its codes little); teaching from nothing (`clone` bar 1); learning from
consequences (rung 4); health taking a sensor back by forecast (the owner's detect-then-decide); the buffer sized from
the bundle; the `n3-engine` package and a second project built from the documents alone.

## v2: a body (after v1)

Research first, in serial-experiments, before anything enters n³. A robot made of devices: the walker (series 08) or a
MuJoCo body (open source, actively released through 2026: bodies with joints and contacts). Devices per part, with
messages between them: the protocol, heartbeats, liveness and the election exist; the device loop's sending and
receiving do not. **The owner's body graph** (7 Dec 2026): each device a node of the body's graph and the body's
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
  project file are the boundary, versioned (the graph's blob and its operation sets already are); the C API inside may
  change.
- *The graph as a verified program.* n³'s graphs are close to the kernel's eBPF: a versioned set of operations, every
  bound checked before the first step, the same program on every chip; its history is a guide for growing the sets.
- *An engine's missing pieces.* A project can bring its fronts but not its learner: an extension point for readers,
  held to the same checks, if n³ is to host others' models; a link layer, so a message's size is the link's (ESP-NOW's
  250 bytes today) and not n³'s; tooling (an inspector of a running device, a cost per operation, recording and replay,
  which bit for bit makes exact); releases on the usual registries with a compatibility policy; a first-project tutorial
  (light-habit could be it); more ports (an RP2040 or STM32, or Zephyr). Hosting deep-learning models: an importer of
  quantised ONNX models into graphs, about two or three stages the size of decision 71's (A), with fully connected,
  depthwise and strided convolutions, a residual add, a clamp, a lookup table, signed zero points; transformers are
  out of reach.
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
- *Going straight to v2.* What v1 still holds: step 6
  (the robot in Webots) and the release; step 5 (the robot on n³'s runtime) held, 8 Dec 2026. Step 6's
  simulator is also what v2's body needs, so it could open v2 instead of closing v1: v1 released after step 5, and the
  Webots robot v2's first body, its devices and messages added there. What it costs: v1 would close without a robot
  live in a simulator (the lattice only), and the release's documents would describe less.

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

v1 on `v1-next` (decision 66): the copy, the device-level set, one block laid out from the bundle and one snapshot
(decisions 68 and 69) done; next held and light-habit moved onto them, then the mute within the day (its
serial-experiments job first), `route`, `reroute` and `detour` on n³'s runtime, then the robot in Webots;
light-habit keeps recording real days. Then v2, the body, research first. What is being done across the
repositories, and what waits, is on the research board (`../board.md`); this file keeps n³'s versions and stages.
