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

## Stage 1: outputs that act (next)

The largest gap, where the evidence is strongest: decisions 39 and 40 stand on layer 05 (`route`, `reroute`,
`detour`: -85 % on new seeds, the gate -82 % on dim days, the whole robot 0.6 worse events a lap against the fixed
driver's 8.7), and the runtime has no output that acts (an output gets a `uint8_t` decision). Acting is also where
"adaptive" becomes "intelligent".

1. **Spec**: committed 7 Dec 2026 (`6d5b05d`; decision 65; `arithmetic.md` 16l, `deployment.md`, `bundle.md` 18). The results it waited on are in: `clone` (one day of a person driving is enough, teaching from
   nothing is not yet, a copy drives once its gate measures against its own first day), `ungated` (the gate is
   insurance: 1 runaway in 6 without it) and `nights` (with the gate none in 36, so no nightly refit and no carry).
   The owner's calls: a device call (`taught`) ends the demonstration, and an output that hears nothing goes to its
   safe value. What the integers change from the lab, which step 3 re-measures: the gate's statistics are a leaky
   mean and square over 2^r ticks in place of a lap's window, and the step, trace and ridge are integer forms.
2. **A copy, through the host** (the owner's aim from 6 Dec 2026: what one device learnt, used by many made like it,
   for mass production; `clone` tested it). The rule is in the spec (`arithmetic.md` 16i, "A copy"): the saved bytes
   and the kept bytes, checked against the bundle, taken back on any device of that bundle and firmware build, then a
   reference day for each output that acts. Still to build: a host side that saves a taught device's pair, checks it
   against its bundle (fingerprint, lengths, the firmware's limits) and gives it to the next units (in `n3` and the
   Rust binding), and a firmware gesture or command to take one in. Measured only for an output that acts, copied at
   the end of teaching onto one unit; for outputs that decide (light-habit, the micro:bit), for a copy taken later in
   a life (carrying the first unit's own corrections), and for a copy of a copy, not yet: step 4 adds the first and
   the second to its runs.
3. **Vectors and C, through the bindings**: built 7 Dec 2026, uncommitted, for the owner's review. `act_v1` (a reader
   that acts on two light nodes: taught, corrected, sides, a dim, a mute, a reference day; the C reproduces it bit
   for bit), `n3_acting.c`, the device loop (`n3_device_target`, `_side`, `_taught`, `_reference`; the action takes
   an `int32_t`; rows in the kept bytes; the saved block; mutes taken up), the Python and Rust bindings, the
   deployment keys and the build, fuzzing; every C, Python and Rust test passes, at both limits. Still to come: a
   device-level golden set with an output that acts (Python tests cover the loop today), and the copy's host side
   (step 2).
4. **`route` and `reroute` again, on n³'s own runtime** through `DeviceLoop` instead of the lab's model of it: the
   05 evidence moved onto the product, and the integer step's stability over long lives measured with the real rule
   (architecture 11). Also measured here: the leaky gate against the lab's window, a demonstration without the
   lab demonstrator's dither (a person driving may waver less), and a copy through the host onto other units,
   including one taken after days of corrections.
5. **Before a robot acts in the world**: self-motion (the output as an input to health's relations). Teaching from
   nothing stays open (`clone` bar 1).

Stability at a border belongs here too: the board's flicker is the decision's form of an actuator's chatter, and a
dead band on a node's code (hysteresis in its quantiser) is a candidate rule for both.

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

  **Settled: a generated header** (6 Dec 2026, the owner's call; decision 62; `deployment.md`, "A device's limits").
  `n3 build` writes `<device>.limits.h` sized to the bundle, measures n³'s memory there and refuses a device beyond
  its `bytes`; a firmware compiles n³ with it (`N3_LIMITS`), unnamed the defaults stand; the host library holds any
  device a bundle can describe (`runtime/lib.limits.h`), and every C test also runs at those limits
  (`make -C runtime test-limits`). The limit is in parts, and a bundle that grows past them needs the firmware
  rebuilt. The micro:bit v2 is the first board that needs it: at the defaults one `n3_device_t` takes 118,776 of its
  131,072 bytes of RAM (a 32-bit layout). Next: light-habit's firmware names its header when its pin moves.

  **Later: a buffer sized from the bundle's bytes**, when a project changes its bundle's shape without rebuilding
  firmware. The firmware gives `n3_device_open` one static buffer, which the runtime lays the device out in from the
  bundle: a limit in bytes, the budget itself, and one firmware for any bundle that fits. It keeps the deployment
  keys, the needs and the check, and replaces the header. What it costs besides that work, and what it gains:
  - *Speed*: about nothing. The layout is made once, when the device opens; in a tick an array is reached through a
    pointer, one load beside a node's work or a refit's solve, and loops already run to the bundle's counts. The
    board's `bench` before and after would confirm it.
  - *Testing*, the real cost: one buffer hides an overflow from one part's region into the next, since that memory
    is still valid; AddressSanitizer and the compiler's bounds no longer see it. A test build would place each region
    apart, or leave guard bytes between them and check them.
  - *Robustness*: opening computes sizes from a bundle's counts, so that arithmetic must refuse overflow, and the
    fuzzing of `n3_device_open` covers the layout. The counts stay bounded by the format (13 parts, 16 names, 255
    nights), but a layout bug corrupts a neighbouring part instead of failing visibly.
  - *A C rule*: treating a declared byte array as typed parts is, strictly read, undefined in C99 (strict aliasing);
    embedded libraries do it widely (FreeRTOS's static allocation, lwIP's pools). n³ would state its rule: a
    declaration macro that aligns the buffer, and a layout within what the rule allows, or `-fno-strict-aliasing`.
    MISRA allows it, nothing being allocated after start, though reviewers look at it closer.
  - *One number at compile time*: a static buffer still needs its size when the firmware compiles; the build writes
    the bytes the bundle needs, or the firmware takes its stated budget. The header shrinks to one optional number.
  - *Gains beyond one firmware for any bundle that fits*: each part sized to its own bundle once per-part limits come
    (with a header every part gets the largest's), and kept bytes laid out by the bundle alone, so they move between
    any two firmwares that run it (with the header only between those compiled with the same limits).

  What either leaves: per-part limits (a node's units, a reader's features), and a tick's work against the tick
  length. The micro:bit v2 shows why per-part limits matter: at 64 reader features one natural reader's statistics
  take 70,744 bytes, and the kept bytes at the default two 170,472, more than its 131,072 bytes of RAM; its readers
  learn from corrections alone until a reader's features follow its bundle.
- The `n3-engine` package.
- A second project built from the documents alone: the test of "engine", and a list of what the documents still
  leave unsaid.

## Order

Stage 1 now: the acting output's spec (committed), `act_v1` and C (built, for review), then `route` and `reroute` on n³'s runtime, while light-habit keeps
recording real days. Then the one-board robot (stage 3 needs the owner's approval). What is being done across the
repositories, and what waits, is on the research board (`../board.md`); this file keeps n³'s stages.
