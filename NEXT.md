# NEXT: towards an engine for local adaptive and intelligent systems

The plan across the roadmap, in stages. `docs/ROADMAP.md` keeps what is being done now and what is parked; this file
says in which order n³ moves from what it is to what it is for. Every stage keeps `AGENTS.md`'s rules: experiments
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

## Stage 0: the current state, said accurately

Small, and mostly with no output changed.

- **The reader and the resolver, two concepts** (done, a refactor: every vector, the demo and the simulation
  unchanged bit for bit). The part is a reader everywhere: `n3_reader_t` and `n3_reader_*` in C, `Reader`,
  `ReaderParts`, `reader_to_bundle` in Python, sender type 5 a reader on the wire. A natural reader's calls on its
  statistics are `n3_natural_*`. "Resolver" now names only the role (readers of one task settle which of them acts,
  `arithmetic.md` 16b), its RESOLVER section and the `resolver_v1` set, whose data keys keep their spelling.
  light-habit's `tools/test_build_node.py` imports `resolver_from_bundle`: rename it to `reader_from_bundle` when its
  n³ pin moves.
- **Heads, canaries and the shadow on nodes: removed** (done, the owner's call, decision 58; a change of outputs).
  Nodes built by the engine carried neither (decision 48); now nothing does. Gone: the HEAD, CANARIES and SHADOW
  parts of a node bundle, a node's class and confidence, the canary check and rollback, `n3.head` and `n3.maintain`,
  and the old build path that fitted them. `node_v1`, `node_state_v1` and `resolver_v1` regenerated, the node report
  and the op codes of the sets changed with them. **Found on the way:** the simulation's covered camera was seen
  only because its head's class flickered on the dark noise and made it send; on change alone it falls almost
  silent and its peer alarm and quarantine no longer come; with fewer sends from every camera, their cross-modal
  alarm on the wrong sound does not fire either. A node's checks see a sensor only when it sends: a sensor that goes
  quiet is left to liveness, the stuck rule and health. Whether that is enough, or the scenario should change, is
  open. light-habit, when its n³ pin moves: `tools/test_build_node.py` reads `parts.canaries`, `NO_CLASS` and a
  report's `cls`, and `tools/night_report.py` names card flags 3 and 4.
- **One design document** (done). `docs/diagrams.md` removed: it drifted from the code and repeated the spec.
  `docs/architecture.md` is the only design document, and its diagrams change in place as parts become spec.
- **The scope of a node's own checks** (done, architecture 5.3 and 5.2): novelty and the alarms watch a node's sensor
  and its input, not changes in the world; the open front's cost includes fronts that describe nothing (FatigueSet,
  serial-experiments 07: raw-waveform fronts, while heart and breathing rates went unused).
- **Stale instructions** (done): `AGENTS.md` ran `n3 check`, the simulation and the demo with `--runtime c`, a flag
  that left with the Python runtime.

## Stage 0.5: the device's time

Before acting outputs, since an actuator ticking every 100 ms under load is where missed ticks stop being rare.

**Found.** The pacemaker in the port says when a tick happens in real time, and the runtime what a tick means: that
split is right (decision 22) and stays. Inside the runtime, logical time has no single owner. The device counts ticks
and nights, the Rhythm Machine its own ticks, missed ticks and silences, health its own tick and nights, every node and
reader its own counters, and liveness milliseconds of wall time. Two consequences:

1. **Missed ticks reach some clocks only.** `n3_device_missed` advances the device and the Rhythm Machine, not health
   nor the nodes' and readers' counters. The night still comes by the device's count, so health's day holds fewer
   ticks than D and its score half shrinks (under 250 ticks, no score that night); nodes judge a peer's message fresh
   in ticks that stopped; their trace ids and the device's drift apart.
2. **A restart moves the night.** The night is D ticks after boot, and what a restart keeps (`arithmetic.md` 16i) is
   the readers only: the night, health's day, its nights and its commissioning and baseline all start again.
   light-habit's board restarts whenever the serial logger connects.

**To do.** The Rhythm Machine becomes the one owner of a device's logical time, and hands every part one "now" a
tick: the tick and the ticks missed, the place in the day and whether the night is due, the windows within the day,
whether a heartbeat is due. Parts read time from it and keep no clock of their own. Each rule says in the spec what a
missed tick means for it (health: those ticks did not happen and the day still ends; freshness: the time did pass).
The rhythm's place in the day is kept across restarts with the readers' bytes, and health's nights, commissioning and
baseline with it. A project may align the night to a real clock it has (an RTC, a gateway's time); unstated, the night
stays D ticks after the last (decision 21). Liveness stays in milliseconds, the only clock two devices share, with the
rhythm owning how its ticks relate to them. Sub-rhythms, entrainment between devices and native time get their home
here.

Spec first: a section on the device's time, a decision, and a vector set that lives a day with missed ticks and a
restart. With no missed tick and no restart every vector stays the same bit for bit; with them the change is meant,
and said so in the commit and the roadmap.

**Part 1 done** (6 Dec 2026; decision 59; `arithmetic.md` 16j): the Rhythm Machine owns t, the place in the day and
the nights, and hands every node, reader and health one now a tick; skipped ticks reach each part as its rule says.
Every vector and the demo's summary are unchanged. **Part 2 done** (6 Dec 2026; decision 60; `arithmetic.md` 16k):
a restart keeps the place in the day, the nights run and health's record (commissioning, baselines, mutes, which the
readers take up again), saved as bytes of their own beside the readers'; health's sums of the day are not kept, so a
restart costs at most that night's score. `device_time_v1` lives six nights with skipped ticks and a restart. A night
aligned to a real clock is parked until a project has a clock (the roadmap). Then (decision 61) a device
opened again on the kept bytes it left takes its natural readers' statistics back.

## Stage 1: outputs that act

The largest gap, where the evidence is strongest: decisions 39 and 40 stand on layer 05 (`route`, `reroute`,
`detour`: -85 % on new seeds, the gate -82 % on dim days, the whole robot 0.6 worse events a lap against the fixed
driver's 8.7), and the runtime has no output that acts (an output gets a `uint8_t` decision). Acting is also where
"adaptive" becomes "intelligent".

1. **Spec.** An output kind that acts in `deployment.md`: a range, a value every tick, a slew limit, a safe value.
   In `arithmetic.md`: the step at once in integers (decision 39), a source that gives only the side of a mistake
   (a device call such as `n3_device_side`), the gate (decision 40), and what an acting output does when health mutes
   its sensors (hold, the safe value, or go on with what is still heard). The output callback takes an `int32_t`.
2. **Vectors** (`act_v1`), then C, through the binding.
3. **`route` and `reroute` again, on n³'s own runtime** through `DeviceLoop` instead of the lab's model of it: the
   05 evidence moved onto the product, and the integer step's stability over long lives measured with the real rule
   (architecture 11).
4. **Two questions before a robot acts in the world**, jobs first: whether the night's refit keeps learning at once
   safe (a hint so far: 6 of 34 lives drifted, 0 of 7 with the night), and self-motion (the output as an input to
   health's relations).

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

Stage 0, then 0.5, then stage 1's spec and `route` on n³'s runtime while light-habit keeps recording real days, then
the one-board robot. Stages 0 to 1 need nothing new; stage 3 needs the owner's approval.
