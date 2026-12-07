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
   of a copy.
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
  the regions. The demo's devices need 43 to 129 KB on a 64-bit host, against 1.66 MB at the old host limits. Still
  fixed: n³'s caps for one part (a node's units 256, a reader's features 64 and weights 256), raised when a project
  needs more.
- The `n3-engine` package.
- A second project built from the documents alone: the test of "engine", and a list of what the documents still
  leave unsaid.

## Order

v1 on `v1-next` (decision 66): the copy, the device-level set, one block laid out from the bundle and one snapshot
(decisions 68 and 69) done; next held and light-habit moved onto them, then the mute within the day (its
serial-experiments job first), `route`, `reroute` and `detour` on n³'s runtime, then the robot in Webots;
light-habit keeps recording real days. Then v2, the body, research first. What is being done across the
repositories, and what waits, is on the research board (`../board.md`); this file keeps n³'s versions and stages.
