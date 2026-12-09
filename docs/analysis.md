# n³, re-analysed: where intelligence and control live, and why n³ still earns its place

An improved analysis, replacing the first version of this file. It is not a
rule. The rules live in `spec/`, the design in `docs/architecture.md`, the
decisions in `docs/decisions.md`, the order of work in `docs/ROADMAP.md`
and `NEXT.md`. Where this file disagrees with the first version, section 1
says what changed and why.

## 0. Verdict in one paragraph

The direction makes sense. The claim as first written does not. The first
version placed n³ between a brain (AI) and a controller (robotics) as if
both always existed outside it. On the small systems n³ is actually built
for, there is no outside brain and no outside controller: a reader per
output *is* the decision, and a reader that acts *is* the policy, bounded
by a range, a safe value and a slew. As systems grow, intelligence and
control do not leave n³ all at once. They separate by timescale. The fast,
deterministic, fault-aware loop stays on the device. Planning, training
and fleet coordination move out, and they were never in the tick loop to
begin with. n³ justifies itself at every size, but for different reasons,
and at the largest size it must honestly admit when it adds little. The
right frame is not "bridge between brain and control". It is a
kernel-like contract with an engine-like build pipeline, running inside
a project's own OS and firmware, that owns everything from the units on
(decision 30). Sections 2 to 5 make that precise. Section 6 tests it
against operating systems, kernels and engines. Section 7 tests it
against the roadmap. Section 8 states when n³ stops being worth it.

## 1. Audit of the first version

What it got right, and what to keep:

- Non-opposition. Deep learning, ROS, classical control and cloud sync
  are neighbours, not rivals (old sections 1, 3 to 11). Keep this.
- The build plane, the firmware boundary and persistence were missing
  from architecture figure 5 and the first version drew them (old
  section 2). Keep, updated to decisions 59, 68 and 69 below.
- Only codes, heartbeats, decisions and reports travel; gradients and
  front internals never do. Keep. It is still true in `spec/protocol.md`
  and architecture section 8.

What was wrong or stale, in order of damage:

1. **One fixed placement for every size (old sections 1 and 13).** The
   "missing link between brain and control" diagram assumes a large
   model above and a planner-controller below, always. The spec says
   otherwise. An output that decides is taken on change by its reader;
   an output that acts produces a value every tick, taught by a
   demonstration, corrected at once, rebased only behind a gate
   (`arithmetic.md` 16l, decision 65). On one device that reader is the
   intelligence and the control policy at the same time. The bridge
   picture is only the largest case, and even there the controller must
   not sit inside the tick (section 3).
2. **An integration catalogue with no status (old sections 3 to 11).**
   ROS 2, MQTT, federated learning, gossip consensus, LLM labelling,
   digital twins and RL are all listed as integrations, as if shipped.
   Most are parked, future, or speculation: radio and security wait for
   a second board and the hardening phase (`docs/ROADMAP.md`, Parked and
   Hardening backlog), RL beyond the bandit is parked, the Webots robot
   is `NEXT.md` v1 step 6 and still running, and no LLM labelling or
   ONNX importer exists in the spec. A reader cannot tell a proved
   boundary from a wish. Worse, a long shallow catalogue is exactly the
   part an LLM can regenerate in an hour. It dilutes the part that is
   hard to copy (section 8).
3. **The swarm came first (old section 7).** A colony over radio was the
   original design. The runs retired it as the default: health and
   readers work per device, several devices only where sensors sit
   apart (decisions 34 and 43, architecture section 0). The fleet
   mechanism that actually exists today is not gossip. It is the
   snapshot: one unit's learnt readers, taken back whole on any unit of
   the same bundle, then a reference day (decisions 67 and 69). The old
   section 7 never mentioned it.
4. **Limits were absent.** The first version never mentioned that
   fronts are fixed on the device and something new to the senses is
   lost at the code (architecture 5.4, the box), that teaching an acting
   reader from nothing does not yet work (decision 65), that the walker
   needs a memory n³ does not have (board M4), or that near-constant
   features currently make the acting reader spin (series 09, board
   inbox, 9 Dec 2026). Without the limits, "brain to device" and
   "control loop" read as general claims. They are not yet general.
5. **Signed bundles and OTA were drawn as present (old sections 7, 9).**
   Bundles carry a front digest, not a signature. There is no CRC on
   messages. Signing and authentication sit in the hardening backlog,
   before anything travels over the air. Drawing them as shipping
   hides a real boundary of the system today.
6. **"Sidecar" understated the small case (old section 1).** A sidecar
   can be removed. On a light-habit class device, removing n³ removes
   the behaviour. Placement is conditional on size, and the analysis
   must say so.

None of this makes the first version worthless. Its non-opposition
thesis and its boundary diagrams survive. What follows keeps both and
rebuilds the placement argument underneath them.

## 2. The corrected thesis: placement follows size and timescale

n³ starts at the units (decision 30). Everything before the units
(samplers, encoders, trained fronts) is a plug-in's business, shipped
today as graphs of n³'s operations (decisions 51 and 57). Everything
after the units is n³'s: codes, readers, health, time, persistence.
That line, not a position between two other boxes, is the design.

Where "intelligence" and "control" sit depends on how large the system
is and how fast it must react. Four sizes cover what the roadmap
actually builds:

| Size | Intelligence lives | Control lives | n³'s job there |
| --- | --- | --- | --- |
| One small device (light-habit) | in n³: one reader per output | in n³: the output itself | everything after the units |
| One robot, one device (v1) | in n³ at tick rate; in a human or host at teaching time | the acting reader every tick; any planner slower, outside the tick | perception, policy, health, copy |
| A body of devices (v2) | per device for reflexes; a centre only to coordinate | per part, at its own rate; the centre sets modes and goals | per-device loops plus codes, heartbeats, snapshots between them |
| A large, rich system (cloud, fleet, big models) | mostly outside: training, planning, language | mostly outside: stacks such as ROS 2, SLAM, MPC | the edge loop only, where its guarantees pay |

Two rules generate the table. First, **timescale separates before size
does.** A tick is bounded, integer, deterministic and never waits. A
night consolidates. An install changes fronts. Those are architecture
section 9's four clocks, and they already sort the work: whatever must
answer this tick, on this device, with no network, cannot be delegated
to a brain or a controller elsewhere without giving up the deadlines
and the fault behaviour. Whatever can wait a night or a release does
not belong in the tick, and n³ does not put it there.

Second, **feedback decides who teaches.** If a person presses a button,
a demonstrator drives, or the device's own sensors report the side it
erred on, the teacher is at the device and the reader is the learner.
If labels come from a large model in a lab, that teacher is at build
time and its product arrives as a frozen front. Both are in the spec.
Neither needs a live brain.

```mermaid
flowchart TB
    subgraph S1["1. One device: n3 is the system"]
        A1["sensors"] --> B1["fronts, codes"] --> C1["readers"] --> D1["outputs"]
        H1["health: name, report, mute"] -.-> C1
    end
    subgraph S2["2. One robot: n3 is the fast loop"]
        P2["planner or person<br/>slow, outside the tick"] -->|"goals, demonstration,<br/>targets, sides"| C2["acting reader<br/>every tick"]
        A2["sensors"] --> B2["codes"] --> C2 --> D2["motors, bounded"]
        H2["health"] -.-> C2
        C2 -->|"reports, recordings"| P2
    end
    subgraph S3["3. A body: n3 per part, centre coordinates"]
        C3["readers per device"] <-->|"codes, heartbeats,<br/>snapshots"| C4["centre: modes,<br/>coordination, fleet"]
        C3 -->|"actions"| B3["parts of the body"]
    end
```

Read the four sizes as one system growing, not four products. A v2 body
is size 2 repeated per part, with a centre added for coordination.
A large system is size 3 where the centre happens to be a cloud stack.
In every case the per-device loop is the same loop. That is why the
roadmap can do one device, then one robot, then a body, in that order
(`NEXT.md` stages 0 to 3), without redesigning the unit.

## 3. The brain relation, restated

Call the brain whatever reasons, plans, speaks or trains with large
compute: a foundation model, a planner, a host training pipeline, or a
person. n³'s relation to it changes with size, in three distinct modes.
The first version blurred them into one arrow.

**Mode A, the brain is the teacher at build time.** This is the mode
that exists. A model trains a front on a host, the front is quantised
and exported as a graph, and the device runs it frozen while its reader
absorbs what changed after deployment (architecture 5.2). Distillation
and LLM labelling fit here, as offline labelling of recorded moments.
Nothing large runs on the device, and nothing needs to. The claim to
make is narrow: n³ gives a frozen front a plastic readout and a health
report, which a plain inference runtime does not.

**Mode B, the brain is a slow supervisor at run time.** For a robot or
a body, a planner may set goals, choose modes, or read health reports
and decide to repair, reroute or stop. That supervisor must stay
outside the tick. It receives summaries: decisions, actions taken,
which sensor is dead, what was learnt. It sends back goals, targets and
sides, which the acting reader takes at once and soundly (bounded step,
safe value). The moment a supervisor is needed to stabilise this tick's
steering, the design has put a network and a large model inside a hard
loop, and n³'s answer is that the acting reader, taught by
demonstration, is that loop's policy (decision 65). Its limits are real
and belong in the claim: it is linear in the codes, it cannot yet be
taught from nothing, and it currently needs the ridge and step fixes
for features that barely varied in teaching (section 7).

**Mode C, there is no brain.** On the smallest systems this is the
normal case, not a missing part. A photoresistor, two LEDs and two
buttons have no model above them and need none. The repository's own
board work is the evidence: light-habit and held run whole behaviours
on one MCU with presses as the only teaching. An analysis that starts
from a brain will misdescribe these systems and undervalue the thing
n³ actually proved there.

What n³ must never claim in any mode: representation learning on the
device, language understanding, or planning. Front learning on the
device is parked because four attempts paid nothing under a device
reader (decision 42). A code that takes up what its first day never
showed is the named open problem (architecture 5.4), not a feature.
The walker shows the boundary from the other side: with a rhythm of its
own given, it walks; without one, today's readers fall (board M4).
Sequences and sub-rhythms are stage 4 research (`NEXT.md`), and they
enter the engine only when an experiment pays for them.

## 4. The control relation, restated

Robotics splits into two control problems, and n³ sits differently in
each. Conflating them was another weakness of the first version.

**Fast control (the tick loop).** Steering, balance and stabilisation
need a bounded answer every tick while sensors fail. Here the acting
reader is a controller: a linear policy over codes, taught by
demonstration, corrected by targets and by the side of its own errors,
gated so it rebases only while the whole world has moved, and safe
because an output is clamped to a stated range with a stated safe value
and slew (16l). Health is part of control here, not a dashboard beside
it: a dead sensor is muted within the day where the project asks, and
every reader refits on what it still hears the same night or at once
(decisions 38, 41, 70). The lab numbers are the warrant: on n³'s own
runtime the road robot drives at 0.31 worse events a lap against the
same runtime's fixed driver's 4.49 (the lab's model 0.48 and 8.56), gates
and long life holding, 11 of 14 bars passed (`NEXT.md` v1 step 5).
The counterweight is series 09: add a sensor kind whose levels barely
moved while the demonstrator drove, and the same reader spins, because
a whole-input-normalised step turns its first correction into a lasting
bias. Until the step and ridge are fixed per feature, "n³ is the fast
controller" is true only for the sensor kinds already proved. That
fix is owner-assigned to v1, before series 09 runs, and this analysis
counts it as the price of the control claim.

**Slow control (planning, mapping, optimisation).** Trajectory
planning, SLAM, kinematics and model predictive control belong to the
robot stack, on the host or the centre. n³'s offer there is inputs, not
replacement: codes instead of raw readings, a named fault instead of a
silent wrong reading, and a reader that keeps adapting under the
planner from sides and targets. A planner that consumes raw sensors
and assumes them sound is exactly the system that drives on a dead
camera. n³'s contribution is to make the perception it plans from
honest, scored and muted. ROS 2 fits here as a slow-stack neighbour:
wrap the device loop as one node, publish decisions and reports. That
wrapper is thin and easy to write, which is why it proves little. The
Webots milestone (`NEXT.md` v1 step 6) matters more, because it links
the same C into a live simulator controller as into firmware, with
several sensor kinds and two outputs that act. It is the control claim
tested where a sceptic would test it.

The practical rule for integrators: **if it must react this tick when
a sensor is dead and the network is down, it belongs in n³ or in code
of the same discipline beside n³. If it can wait, plan or train, it
belongs outside, and n³ will feed it.** A system that needs both is
normal. That is size 3 in section 2, not a failure of the split.

## 5. Why n³ still justifies itself as systems grow

The first version asserted justification. This section derives it by
size, and states where it runs out.

**Small: there is no alternative on the budget.** A microcontroller
with no heap, a few presses a day and a sensor that wears out cannot
run a training pipeline, a planner or a large model. The alternatives
are a hand-written firmware that hard-codes today's behaviour, or a
fixed inference model that cannot learn from corrections and cannot
name its dead sensor. n³ exists to build the second kind of system
without hand-tuning per behaviour: the project states inputs, outputs,
feedback and budget, and the builder derives fronts, readers and health
(decisions 31 and 53). The justification is the derivation plus the
proved learning rules, not the runtime alone.

**Medium: locality is the fault tolerance.** One robot or one body
part per device means a dead sensor is muted where it sits, a learnt
driver is copied to the next unit as a checked snapshot (decisions 67
and 69), and the whole keeps working with the centre or the network
down. A centralised design must ship raw data up and decisions down
every tick, and must still answer what happens when the link dies. n³'s
loop answers by construction: codes on change, heartbeats, snapshots
when a firmware asks. The justification is degraded operation and
manufacturing (teach one, copy to many), which a pure software stack
does not give.

**Large: n³ becomes one edge component among many, and must earn rent.**
With abundant compute, reliable networks and sound sensors, plain deep
learning plus a control stack is simpler and stronger, and n³'s linear
readers and fixed fronts are the wrong tool for perception and
planning. What still pays at that size is narrower: deterministic
integer behaviour replayable bit for bit on any runtime, a health
report a fleet can act on, offline operation at the edge, and a copy
mechanism for what a unit learnt in the field. If a project has none
of those needs, the honest advice is to not use n³ there. A scoped
tool that states its exit condition is more credible, and more useful,
than a universal bridge. Section 8 returns to this.

The growth story is therefore not "n³ scales up to replace the brain
and the controller". It is "the same device loop stays at the edge
while everything around it grows, and its share of the system shrinks
to exactly the part that must be local, bounded and honest about its
sensors". The board's milestones say the same thing in order: a device
keeps itself (M1), learns from a person (M2), acts (M3), then bodies
and consequences (M4 to M6) as research, not as engine features.

## 6. Three references: operating systems, kernels, engines

The owner names three conceptual references. Each teaches n³ something
concrete, and each has a point where copying it would wreck n³'s scope.
The table states both. The paragraphs after it draw the consequence.

| Reference | Borrow | Refuse |
| --- | --- | --- |
| Operating system | A thin port per OS, never per chip (decision 22); sized, versioned structs checked at the boundary (decisions 62 and 68, after Linux's `copy_struct_from_user`) | Processes, preemptive scheduling, memory protection, generic drivers, userspace. n³ takes no locks (decision 15), allocates nothing, and runs inside the project's firmware, which may itself run on FreeRTOS, Zephyr or bare metal |
| Kernel (Linux and peers) | A stable boundary that programs survive: bundle, protocol and project file versioned from release on, C API free to move (`NEXT.md` v2 considerations); reference kernels everywhere, fast kernels per chip behind the same golden vectors; verified programs, as graphs of operations with every accumulator bound checked before the first step (decision 51, after eBPF's lesson) | A general syscall surface, loadable general code, and hardware enablement as n³'s job. Boards are data (the deployment file), not kernel drivers n³ maintains |
| Computing engine (game engines, ML runtimes) | The content model of architecture section 14: a project describes its system in files and Python types, `n3 build` compiles it into bundles, one runtime runs them anywhere, firmware only wires pins to names. Tools, an inspector, recording and exact replay | Becoming a general model host. The moment n³'s selling point is "run any ONNX model", it competes with TFLite Micro and ONNX Runtime on their ground, for their reasons, and loses the plot |

Three consequences follow.

**n³ is engine-shaped and kernel-disciplined, and is neither an OS nor
a general engine.** The game engine analogy is already the design
(decision 47): scenes and scripts correspond to node types and the
deployment file, the package corresponds to the device bundle, the
player corresponds to the C runtime. The kernel analogy supplies the
discipline that keeps that engine honest across chips and languages:
ports per platform, sizes checked from the bundle, one C runtime with
bindings that must never fork the rules (decisions 22, 46 and 49). The
OS analogy mostly supplies warnings. An operating system's value is
abstraction over hardware for many unrelated programs. n³'s value is
the opposite: one narrow, proved semantics for adaptive devices,
refusing everything outside it. Chasing OS generality would rebuild
Zephyr badly. Chasing engine generality would rebuild an inference
runtime badly. The scope that survives is the intersection: a verified
adaptive layer with a content pipeline.

**The stable boundary is the format, not the code.** Kernels keep
programs running across versions because the syscall interface is the
contract. n³'s equivalents already exist and are already versioned:
the bundle sections, the protocol, the deployment file, the graph
blob and its operation sets (OpsV1 first, OpsV2 from decision 71). The C API inside is explicitly free to change (`NEXT.md`, "What
stays stable"). This should become a stated release policy at v1, not
an `NEXT.md` consideration for v2. Pre-alpha (decision 19) is the
right policy now. It is the wrong policy to still be citing when a
second project depends on a bundle.

**Fast paths must prove themselves against the reference.** The v2
consideration list already names reference kernels in C with vendor
kernels (ESP-NN, CMSIS-NN) behind the same call, proved bit for bit by
the golden vectors. That is the correct order and it should stay that
order. A fast kernel that cannot replay the vectors is not an
optimisation. It is a second runtime, which decision 49 retired for
good reason.

## 7. Parallel with the roadmap, NEXT and the board

Measured against its own plans, the direction is coherent. The gaps
are specific, and two of them are blockers for the claims in sections
3 and 4.

| Plan | What it proves for this analysis | Gap it exposes |
| --- | --- | --- |
| v0: one device on a board from a deployment file (`docs/ROADMAP.md`) | Mode C: a whole adaptive system with no brain and no controller outside n³ | Real-stream evidence is still thin: decisions settle in simulation and on light-habit, actions in simulation (architecture 11) |
| v1 steps 1 to 5: acting reader, copy, device set, day mute, road robot on n³'s runtime (`NEXT.md`) | Fast control in section 4, copy semantics in section 5; step 5 passed 11 of 14 bars on n³'s runtime (0.31 against 0.48 in the lab model; bar 5 failed as foreseen, bars 7 and 11c at the edge) | Step 6 (Webots, several sensor kinds, two outputs that act) and step 7 (light-habit pin move, release) are still open. The control claim is proved on a lattice, not yet in a live simulator |
| Series 09 inbox item (board, 9 Dec 2026) | The boundary of the acting reader: near-constant features plus a whole-input step make it spin | Owner-assigned fix (per-feature step or ridge) is owed before series 09 runs. Until then, do not generalise the control claim past proved sensor kinds |
| v2 considerations: port contract, board as data, input kinds as classes, reference and fast kernels, stable formats, verified graphs (`NEXT.md`) | Section 6's kernel column, already written by the project | These are considerations, not decisions. The port contract is the one to promote first: it is the integration surface firmwares actually repeat by hand |
| Throughout: `n3-engine` package, second project from documents alone (`NEXT.md`) | The test of "engine": another project builds with no n³ logic in its firmware | Neither exists. Until they do, "engine" is a shape, not an earned word (`NEXT.md`, "Where n³ stands") |
| Board M4, M5, M7 and the split question in "Waiting on you" | Research frontiers: memory for sequences, learning from consequences, noticing novelty, and where outside models plug in | Each is correctly kept in serial-experiments. The risk is engine work (readers per mode, RL hooks, general model hosting) starting before its experiment pays |

Two alignments deserve stating plainly, because they answer the
owner's scale question from the project's own documents.

First, the order device, then robot, then body is the scale argument
of section 2, already decided. The network waits because nothing yet
needed a radio (decision 43), and bodies wait for research (`NEXT.md`
v2, research first). An analysis that talks about swarms and fleets
before the second board exists is ahead of its evidence.

Second, health reports by default and mutes on request (decision 70)
settle the brain and control relation for faults. The report is for
whoever maintains the system, brain or human. The mute, which changes
control behaviour, is opt-in per project. That is the correct default
for a layer that other systems build on: inform always, intervene
where asked.

What does not yet align: the engine's missing pieces list in `NEXT.md`
(an extension point for readers, a link layer, tooling, an ONNX
importer, releases) mixes earned needs with scope risks. A reader
extension point and an ONNX importer both answer the board's split
question ("whether n³ needs a split for outside models") in the
direction of hosting other people's models. Section 9 recommends
deciding that split narrowly and late, not building it because it is
listed.

## 8. What is hard to replicate, and where n³ earns nothing

The owner does not want a thing people can easily replicate, even with
an LLM, nor a rebuild of what exists. That is a design constraint, and
it sorts n³'s parts cleanly.

**Easy to replicate, so easy it should not be the pitch.** A ROS 2
wrapper, an MQTT exporter, a PyTorch-to-graph export script, an LLM
labelling job, a dashboard over health reports. Each is days of work
for a competent engineer and hours for a model with the spec in
context. Building ten of them (the first version's catalogue) produces
ten replicable things and no moat. They may still be worth building
for a named project. They are not a reason n³ exists.

**Already exists, so n³ must interoperate rather than rebuild.**
Inference runtimes and kernel libraries (TFLite Micro, CMSIS-NN,
ESP-NN), robot stacks (ROS 2, planners, SLAM), RTOS and board support
(FreeRTOS, ESP-IDF, Zephyr), training frameworks (PyTorch), and cloud
fleet machinery (OTA, registries, twins). n³'s spec already adopts the
right posture to each: int8 quantisation follows the TFLite
multiplier scheme, vendor kernels are contemplated behind the graph's
operation call (section 6), ports sit under the runtime per OS, and
signed rollout belongs to the fleet, not the tick, once signing lands.

**Hard to replicate, because it is proved, not written.** This is the
defensible core, and every item costs experiments or cross-runtime
discipline rather than code volume:

- One integer spec giving bit-identical results on a host, in Python
  through cffi, in Rust through bindgen, and on two boards, checked by
  golden vectors and by layout probes against each compiler
  (`docs/runtimes.md`, decisions 46 and 49).
- Parsers trusted with hostile input: bundles, fronts, messages and
  snapshots of both scopes fuzzed in every test run, refused whole
  with nothing changed (AGENTS.md, Robustness).
- Learning rules with proved bounds and measured behaviour: natural
  refits with a bounded solve (16f), an acting reader behind a gate
  with a safe value (16l), take-ups for mutes and newcomers
  (decisions 35 and 38), a reset that reteaches without erasing
  (decision 45).
- Health that names a sensor from codes alone and a copy semantics
  that moves what one unit learnt to another unit of the same bundle
  as checked bytes (decisions 34, 67 and 69).
- A builder that derives fronts, readers and sizes from a stated
  boundary and budget, and refuses what does not fit (decisions 31,
  53 and 68).

An LLM can draft any one of these. It cannot produce the evidence:
forty experiment jobs, a 23-hour soak, board timings, and vectors that
three toolchains must reproduce. That asymmetry is the answer to the
replication concern. Invest in the proved core and its evidence, keep
the integrations thin enough that replicating them does not matter,
and publish the spec and vectors as the asset others build on.

**Where n³ earns nothing.** Where compute, power, network and sensor
truth are all abundant, and perception needs representation learning
or planning needs search, n³'s fixed fronts and linear readers are
strictly weaker than the standard stack. Where a project needs a
general OS, n³ is the wrong layer. Where a project needs to host
arbitrary third-party models under their own learning rules, n³ today
correctly refuses: an outside model enters as a frozen front or as a
host-side supervisor, and its reader stays n³'s until an experiment
shows another reader pays on a device. Stating these exits is part of
the product. A tool for small adaptive systems should say so.

## 9. Recommended direction: keep the aim, narrow the claim

No new direction is needed. A narrower statement of the existing one
is. Suggested claim, replacing both the first version's bridge and any
universal reading of the current one:

> n³ is a verified adaptive layer for devices: a project states what
> it senses, decides or does, what feedback exists and its budget;
> n³ builds fixed different views of each sensor, a reader per output
> that learns from little feedback at once and at night, and a device
> that names its broken sensors and stops listening to them. It runs
> in integers on a microcontroller, inside the project's own firmware,
> and integrates upward by codes, reports and snapshots, never by
> moving the tick off the device.

Priorities, in the roadmap's own order, with the additions this
analysis defends:

1. **Pay the control claim's price first.** Fix the acting reader's
   step and ridge for features that barely varied in teaching
   (series 09), with tests before code in the usual order. Add nothing
   to the fast-control story until a new sensor kind no longer spins
   the robot.
2. **Close v1 as scoped.** Webots step 6, light-habit's pin move, and
   the release (step 7). At release, state the stable boundary
   (bundle, protocol, project file) and the versioning policy, per
   section 6. Pre-alpha ends by decision, not by drift.
3. **Earn "engine" with a second project.** Promote the port contract
   (clock, snapshot storage, radio, log, with generic fallbacks) from
   v2 consideration to spec, ship the `n3-engine` package, and build
   one project outside these repositories from the documents alone.
   This is also the replication test that matters: if a stranger with
   the documents cannot build it, the documents, not the stranger,
   are the defect.
4. **Decide the outside-model split narrowly.** Recommended answer to
   the board's open question: outside models enter as frozen fronts
   (graphs of operations, offered plug-ins beside the standard set)
   or as slow supervisors outside the tick. No general reader
   extension point until an experiment shows a foreign reader paying
   under n³'s budgets, bounds and vectors. The ONNX importer waits
   behind that decision, and behind item 3. It is two or three
   decision-71-sized stages (`NEXT.md`) and it pulls n³ toward
   general model hosting, which section 6 refuses.
5. **Keep research in serial-experiments.** Memory and sequences
   (M4, native time), learning from consequences (M5, rung 4), a code
   that grows (5.4), detect-then-decide health. Each enters the spec
   through its experiment, per AGENTS.md. The engine does not grow a
   mode, a rhythm of its own, or an RL hook on a consideration list.

Explicit non-goals, to protect the scope: no OS services, no planner,
SLAM or kinematics, no cloud or LLM in the tick loop, no general model
hosting, no radio or fleet claims before signing and authentication
land in the hardening phase. Each non-goal is a place where an
existing system is stronger and n³'s integration duty is to feed it,
not to become it.

Decisions this analysis asks the owner to take, each already open in
the documents: the outside-model split (item 4); how a snapshot is
carried and set again on a device or another unit, flexibly and
securely (`NEXT.md` v1 step 2 note); and the freeze point and
compatibility policy at v1 release (item 2). On the fourth open point,
whether the Webots robot closes v1 or opens v2, the reorganisation in
section 11 takes the second as the default: step 5 already proved the
robot on n³'s runtime, and Webots is also what v2's body needs. If v1
releases after step 5, its documents must say plainly that the
live-simulator robot is v2's first body, so the control claim's
evidence level is not overstated.

## 10. The first version's diagrams, kept where true

The non-opposition picture and the build plane diagram from the first
version remain correct at the largest size. What changes is their
caption. They describe sizes 2 to 4 of section 2, with a slow
supervisor outside the tick, not the universal shape of n³. On size 1
there is no outside box to draw. On every size, the arrows that cross
the device boundary are codes, decisions, actions, reports, targets,
sides and snapshots. Gradients, raw streams in the tick loop, and live
edits to published fronts never cross it. That sentence was true in
the first version. It is the whole integration story, and it fits in
one line.

## 11. The owner's four highlights, answered; v1 reorganised (9 Dec 2026)

The owner marked four limits as crucial. Each already has evidence or a
named job. None belongs in v1 as a feature, and saying so is what
settles v1's scope.

**Something new to the senses is lost at the code.** Partly answered by
the prediction tests, in the lab only. `foresee` rung 1 (a frozen joint
predictor of the next codes, given the command) notices the box at
0.89 to 1.30 m, earlier than n³'s novelty check (0.58 to 0.64 m), and
separates the robot's own push from an outside push (gusty over
dithered 1.76 and 1.41, against about 1 without the command). But
surprise opens about a metre out, patchily, and from there nothing
taught a reflex to pass; only an oracle gate from 3 m, reading the
nodes' front units rather than their codes, passed in both seeds.
Grown code units (64 a node, from surprised moments) improved without
reaching the front units. So the recipe is known in outline: notice
earlier, gate by situation, read more detail than the code while
gated. No form of it is in n³ today. It stays research (series 06),
and its architectural form, a reader hearing front units while
surprised or a code that grows, is a v2 question.

**Memory.** What exists is proved and should be named as the whole of
v1's memory: leaky fronts (short memory, capped at the reaction window,
decision 54), a natural reader's statistics, an acting reader's rows,
the days, and the two snapshot scopes. What does not exist is sequence
memory: the walker falls in every layout tried, and the five fixed
body memories of `remember` (none, posture kinds, last foot down,
leaky averages, an echo network) walked in none, because the step is a
rhythm with its own state (board M4). Memory in that sense is the
research frontier, not a v1 redesign.

**Readers beyond the linear default.** The one flexible shape with
evidence is not a nonlinear reader. It is a second, gated readout,
silent in calm and taught only while a gate is open (`foresee`'s
reflex). It is also the shape that answers the sign-at-a-junction
sketch on the board (a sign matters only at a junction, which no
single linear readout can express). Gate signals exist in n³ today
only for rebasing (decision 40). A general gated readout enters
through its experiment, in series 06 and 08, not through a v1
extension point.

**Teaching from nothing, and why youth seemed strange.** Two things
called youth are conflated in the notes, and separating them dissolves the
strangeness. For decisions, youth was a labelled batch folded into the
readout at build time. Decision 55 removed it: with a person's press
protocol the capped front holds from about four presses, and a youth
readout on the board left presses unable to flip an LED until a
reset. For an output that acts, youth is a day of a person driving,
fitted as a ridge over that day's rows. It works because it sees the
whole distribution at once, including states no correction singles
out, and it sets the gate's reference. Corrections or a held wheel
from an empty readout give only sparse, biased moments, stepped
online, so the fit chases the last mistake and loses on dim days where
a distribution-fit survives (`clone`). Youth in the second sense is
not a label file. It is the initial distribution, and it is also why
a demonstration, not corrections, is the acting reader's first
teacher in decision 65.

**v1 reorganised accordingly** (written into `NEXT.md`, v1, and
`docs/ROADMAP.md`): steps 1 to 5 stand done and are collapsed. What
remains is the acting reader generalised for near-constant features,
light-habit moved onto the current pin, and the release with its
stable boundary stated (bundle, protocol and project file versioned
from release on, C API free to change, per section 6). On Webots the
split is finer than v1 against v2 (section 12): series 09 already is
the Webots series, with bars fixed 8 Dec 2026, and the spin was found
there, so the fix is proved on its 6-day pilot lives inside v1, while
the full 77-day job with bars 1 to 8 and the fleet opens v2. After v1:
v2's port contract
and input kinds as classes; the second project from the documents
alone and the `n3-engine` package; signing before any radio; and, in
serial-experiments, memory and sequences, `foresee`'s second rung,
teaching from nothing, learning from consequences, and
detect-then-decide health, each entering the spec only when its
experiment pays.

## 12. Surprise per moment, and where Webots sits in v1 (9 Dec 2026)

The owner's objection, kept: the predictor may not be surprised by the
box at all. It may know the place, from the view, and fire where the
track usually becomes hard, which is what an oracle gate at a fixed
distance would also do, better and dishonestly. The probe already
contains the beginnings of the answer, and the records to settle it
can be rebuilt. What exists and what does not:

- **Saved:** only summaries. The probe's output files
  (`probes/foresee/20261206-seeds0-1/foresee_seed{0,1}.txt`) hold
  first-crossing distances, AUC against calm ticks at the same place,
  dim shares and gusty over dithered ratios. No per-tick surprise was
  written anywhere.
- **Recomputable:** the whole life, deterministically, on one machine
  (a life repeats exactly only on one machine and thread count, as
  series 06's replay notes). `probes/foresee.py`'s `live(seed)` keeps
  every tick's features, codes, command, pose (`s`), distance ahead to
  the box, day and hit flag in memory, and each signal is a pure
  replay over those ticks. The trajectory (`s, d, psi, turn, flags,
  day` a tick) is the same record `sim/replay.py` renders into video
  from a unit's `trajectory.npz`.
- **Already suggestive:** the oracle's detectability (the box's change
  over sensor noise, knowing the frame without it at the exact pose)
  is 9 at 2.9 m and 41 at 1.6 m, while every signal crosses only where
  it is 55 to 190, and at 1.6 m the box moves 10 of 588 sampled pixels
  by twice the noise. That is consistent with the owner's suspicion
  in one direction: the hint is in the cameras early, but buried in
  ordinary view change, so a predictor of codes may cross late for
  reasons of signal-to-variation, not for lack of pixels. It is also
  consistent with place familiarity. The summaries cannot separate
  the two. The per-tick curves can.

The reconstruction to run (research, series 06, not v1): re-run
`live(seed)` for seeds 0 and 1 (then 37 to 42 if the pilot is clean)
and save, per tick and per seed, an `.npz` beside the summaries:
`ahead` (metres to the box, inf when absent), `s`, `day`, the smoothed
surprise of the joint predictor with the command (frozen), of novelty
and of dropped energy, and the calm-day threshold. Then read it three
ways against the same ticks:

1. **By distance bin** (3.0 down to 0.5 m): mean surprise on box passes
   against calm passes at the same `s`. If the curves separate only
   inside about 1 m, the hint is buried until then. If box-day
   surprise rises at the same place on calm days too, the predictor
   knows the place, not the box.
2. **Counterfactual, same poses, no box:** re-render the box day's
   frames at the recorded poses with the box removed, run the frozen
   predictor over them, and subtract. The difference is the box's own
   contribution per tick, with pose, command and place held equal.
   This is the clean form of the owner's test, and the `reroute` box
   probe already rendered frames with and without the box at a pose.
3. **As a moment the owner can watch:** write the probe life's
   trajectory in the unit format (`trajectory.npz`) and replay the box
   day with `sim/replay.py`, marking the tick where each surprise
   crosses. The video answers "what was there to see" at that distance;
   the curve answers "what the predictor made of it".

A range sensor changes the question rather than answering it. In
series 09 the robot already carries 8 range sensors, and bar 4 there
tests slowing before the box. A lidar-like channel would put the
box's hint at 2 to 3 m directly in the features. Whether the surprise
then opens in time is the same joint predictor over richer views,
which is rung 1 with a better instrument, still research.

**Where Webots sits.** Series 09 is the Webots series
(`boring-machine-disturbed-sleep`): its world, C controller linking
n³, node types per sensor kind, arms (`camera`, `all`, `fixed`,
`levels`) and bars 1 to 8 were fixed 8 Dec 2026, and the spin was
found in its 6-day pilot lives. The acting-reader fix therefore
cannot be proved without Webots, and `NEXT.md` v1 now says so: unit
and vector tests plus a lab arm with near-constant features are
necessary, and the pilot bar (`all` at most 2 worse events a lap on
each calm day, within 1 of `camera`'s second, seeds 0 to 3) is the
sufficient evidence inside v1. What opens v2 is the rest of that
series: the full 77-day lives, the fault, wear and restart bars, and
the fleet of three given the copy. v1's claim then reads honestly:
the robot acts on n³'s runtime on the lattice road, and in a physical
world on pilot lives, with the full physical job still to run.




## 13. The focus, stated: small and medium systems (9 Dec 2026)

The owner's statement, adopted: **the focus is small and medium systems.**
Larger uses are not denied. They are not what the design optimises for,
and no roadmap item is justified by them. Wherever a plan, a stage or
this analysis speaks of scale, read it under this focus first.

Small means one device: one processor with integer arithmetic, no heap,
a few sensors and outputs, feedback from a person or the device's own
senses, sized by a stated budget, working with no network at all.
Medium means one robot or one body made of a few such devices, a device
per part only where sensors or actuators sit apart, at most one centre
coordinating slowly, and units manufactured in copies of what one unit
learnt. The two quoted justifications are the focus in miniature. At
small size there is no alternative on the budget, so the builder derives
fronts, readers and health from a stated boundary instead of hand-tuning
per behaviour (decisions 31 and 53). At medium size locality is the
fault tolerance: a dead sensor is muted where it sits, a learnt driver
is copied unit to unit as a checked snapshot, and the whole works with
the centre or the network down (decisions 67 and 69).

Audited against that focus, the inventory sorts into three verdicts.
"In focus" means a small or medium project, as defined above, needs it
now or at the v1 and v2 steps already scoped. "Conditional" means it
enters only when a named project at that size states the need, through
the usual spec, experiment and decision gates. "Out of focus" means
deliberately not pursued: an existing system does it better, or it
pulls n³ toward large-system generality. Out of focus is not parked
with a trigger. It stays out until the focus itself is restated.

| Item | Verdict | Why |
| --- | --- | --- |
| Device loop, bundle, one block from the bundle (68), Rhythm Machine | In focus | the small system itself |
| Readers: natural, corrections, acting with gate (65), reset and forget | In focus | the proved learning rules; derivation formulas still owed (53) |
| Health: report always, mute on request, within the day (70) | In focus | named faults at small size; the mute is the medium case |
| Fronts as graphs (51, 71): leaky bank, conv frozen, samplers, frames | In focus | fixed views sized to budget, no training pipeline |
| Snapshots, local and copy (67, 69); days across restarts (60, 61) | In focus, medium for the copy | persistence at small size, manufacturing at medium |
| Real boards: light-habit, held, ESP32-S3 and micro:bit conformance | In focus | the evidence the focus rests on |
| Road robot on n³'s runtime; series 09 Webots pilot lives | In focus | one robot, several sensor kinds, `NEXT.md` v1 |
| Derivation of settings from stated needs (53, 54) | In focus, the open half | hand-tuned fronts are the small-size failure this focus exists to remove |
| Port contract (clock, snapshot store, radio, log) as one spec | Conditional, promote in v2 | firmware plumbing every medium project repeats; generic fallbacks first |
| Second board, radio, codes between devices; reader-sits question | Conditional | only where sensors sit apart (43); no radio work before that project |
| Growth for coverage (7.2), spare nodes for stress | Conditional, research first | fits a stated budget, but its payoff on a device is still open (`long-life`) |
| Readers per mode, sub-rhythms, a rhythm of the reader's own | Conditional, research first | a body may need them (series 08); no engine work before the experiment pays |
| Vendor kernels (ESP-NN, CMSIS-NN) behind the graph call | Conditional | only when a stated board's measured worst tick demands them; reference kernels stay the proof |
| A new port (Zephyr, RP2040, STM32) | Conditional, one named project at a time | a port with no user is dead code (the Rust binding's rule, `docs/runtimes.md`) |
| Signing bundles, authenticated messages | Conditional, trigger already set | only when anything travels over the air or by copy-link; hardening backlog until then |
| Full series 09 job: 77-day lives, fleet of three (bars 1 to 8) | In focus as v2's first job, medium | manufactured copies and fault days at robot size, not a cloud fleet |
| Body graph with weighted edges and whole-body compensation | Conditional, research first (v2) | neighbours compensating a damaged part over weighted edges is local, and medium by this section's own definition; it enters the engine when a body project proves the need and the rule |
| Walker and MuJoCo bodies as engine targets | Out of focus as engine scope | research testbeds (series 08); n³ earns nothing by owning a body |
| General model hosting | Out of focus | rebuilds an inference runtime badly (section 6) |
| ONNX importer, narrow to n³'s operations | Conditional | interoperation, not hosting: how a front trained in PyTorch becomes the frozen graph section 9 says outside models enter as; when a named project brings one (decision 72) |
| Reader extension point for outside learners (the way an RL learner would enter) | Conditional | held to the front contract's checks (declared state and bounds, a safe value, refused whole, vectors), when an outside learner shows on a device that it keeps them; the split question stays the owner's (decision 72) |
| MQTT, cloud twins, registries, OTA machinery, fleet dashboards, LLM labelling in the product | Out of focus | project and host tooling; n³'s duty ends at named outputs (decisions, actions, the report) and snapshot bytes |
| ROS 2 node shipped by n³ | Out of focus as core; thin project wrapper allowed | the Webots C link already proves embedding; a topic wrapper is replicable glue (section 8) |
| Colony consensus, gossip, federated aggregation, swarm voting as a system | Out of focus | retired as the default by the runs (43); medium means devices per part, not a distributed system |
| MISRA subset, coverage-guided fuzzing toolchains, WASM viewer, C++ face | Out of focus until a deployment asks | each already carries its trigger in the roadmap; none is a focus item |
| Fronts learning on the device, learned relations, learned wiring, swaps and stand-ins | Out of focus, already parked or closed | experiments closed them (42, architecture 10); triggers stand as written |

Two existing assets need explicit disposition under the focus. The
network machinery built first (protocol, heartbeats, liveness,
resolver) is idle, bit-exact and already paid for. It stays, frozen:
no new network features until a sensors-apart project states why.
Freezing is not deleting. The same applies to the resolver
failover idea in stage 3: conditional on that project, not a stage
goal in itself.

The rule that follows, for every future "consideration": an item joins
the focus only if a named small or medium project needs it, inside a
stated budget, with its experiment or its measured tick already in
hand. "Useful for large systems eventually" is not a reason. It is
how a scoped device layer drifts into a general platform, and section
6 already refused that twice, against the OS and against the general
engine.

## 14. The review: whose pain n³ removes (9 Dec 2026)

A second model's check of sections 0 to 13 before the owner's go. Its
amendments are in decision 72: the ONNX importer and a reader extension
point are conditional on their triggers rather than out of focus (an
importer is how section 9's frozen fronts get in, and AGENTS.md keeps
parts from outside open, "a front plug-in today, others later"), the body
graph is v2 research as the rest of the body is, and the split for outside
models stays the owner's. What the sections above do not answer is the
owner's first question: whose engineering pain does n³ remove?

No single algorithm in n³ is new, and architecture section 13 says so: a
fixed expansion with a linear readout is reservoir computing, the step is
a normalised LMS, rebasing is close to AdaBN, health is fault detection
without a model of the plant. What does not exist as a product is the
combination under guarantees. An engineer with a device that must adapt
chooses today between a frozen model that adapts only by retraining
elsewhere and an update over the air, research code for training on the
device with no bounds and no determinism, fault detection built by hand for
each machine, or thresholds tuned by hand for each unit and site. The pains
n³ can claim:

1. **Units and sites differ.** Teach one, copy it, a reference day on each
   unit: calibration in manufacturing (decisions 65, 67, 69).
2. **Sensors drift and wear** in the field, with no pipeline elsewhere.
3. **A sensor fails silently** under a controller: named, reported, muted
   where the project asks (decision 70).
4. **Adaptive behaviour nobody can reproduce or bound.** A learning rule
   written in integers, an output clamped with a safe value and a slew,
   damaged input refused whole, and any recorded life replayed bit for bit
   on a host. That is what someone debugging an adaptive device, or arguing
   for its safety, lacks. It does not make n³ certified (decision 12: not
   safety-critical); it makes the argument possible. Section 5 counts it as
   rent at the largest size; it is the strongest claim at every size.

The evidence so far is simulation and two boards, every project built by
the owner and agents. The second project of section 9's item 3 is the test
of usefulness as well as of the documents: chosen for a real pain (real
sensors that drift or fail; the micro:bit's real faults are the nearest),
and built, if possible, by someone else.
