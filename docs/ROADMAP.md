# n³ roadmap

One page: what v0 is for, what is being done, what waits. The direction: `docs/architecture.md`; why things are as
they are: `docs/decisions.md`; the rules themselves: `spec/`.

## v0 is ready when the architecture works on a board

The direction is `docs/architecture.md` (decisions 24 to 45). v0 is ready when n³ builds a device on a board from a
project's deployment file alone: nodes whose fronts are plug-ins of more than one kind behind one contract, a reader per
declared output that rebases what it hears, refits each night from its corrections and takes up newcomers and mutes,
nodes that relate instead of being averaged as clones, health on each device (the report; a dead sensor muted and
reinstated), and a membership that grows for coverage through the shadow and the canaries. light-habit's board (an
ESP32-S3, a photoresistor, two LEDs, two buttons) is the first test bed, for a node alone. A second board, with a camera
or a second sensor, is the test bed for relations, health and membership.

Every item below passes decision 29's test: it makes a node more flexible alone or the network more of a whole, it
runs on a device or ends on real data, it is new or a step something new needs, and it is measured as a device would
read it.

## Now

1. **The project boundary** (3, 12.2): read and checked, and a node built from it (below, Done); still to come, the
   input kinds a plug-in can serve (`front.md`, 7), and n³'s tools building the readers and the device from it.
2. **The standard plug-ins that need no training** (5.2, 12.3): the leaky bank (built, below; the light probe of 21 Nov
   2026 covers both of the light's time scales), then random features, both with `propose`; the standard samplers.
3. **The reader** (6, 12.4): rebasing and corrections on mistakes alone, built from the deployment, are done (below,
   Done), and natural refitted from kept statistics at each correction and each night, taking mutes up (below,
   Done); still to come, the reader's state kept across restarts (n³ says how it is saved and restored, the port or
   project stores it), a reset that lets a familiar behaviour be taught again (decision 45), and newcomers taken up on
   their first night (decision 35).
   After light-habit, outputs that act (decisions 39 and 40): a value every tick, corrections taken at once, a source
   that gives only a side, no rebasing by its own codes except behind a gate that opens only while every sensor's
   codes have moved together.
4. **Relations, re-expressed** (5.3, 8.2, 12.5): one primitive for every relation; peer deviation (identity) and
   cross-modal distance (the published projection) as relations with d = 0, and the self predictor at its zero-order
   case (z as last sent), so send on self error is today's send on change. A refactor: every output of every vector
   set unchanged bit for bit. Learned relations are parked (below) until a run shows they pay.
5. **Health and membership** (7.1, 7.2, 12.6): the nightly score, the report, the mute and the reinstatement are done
   (below, Done); still to come, the mute within the day where the budget covers it (decision 41: its window's rule on
   published codes waits on a serial-experiments job; until then a device mutes at night), the score's halves on a
   daily rhythm and what the mute buys a natural reader (the demo, below), wear's warning (decision 37), the classes
   redundant and unrelated, and the report's place on the wire (the node card is full); membership grows for coverage over candidates from `propose`, one step a night, through the safety
   machinery, no swaps. New nodes for new things wait for something new to the nodes, not only to the names.
6. **The network** (8.2, 12.7): links drawn at random and kept; where the reader sits waits for serial-experiments
   `long-life` (a factor).

On the board, in parallel, as each step lands: light-habit built by n³ from its deployment file (its leaky-bank
light node, a reader per LED learning from presses), end to end, logged over USB, with real presses.

**Kept from before:** the FreeRTOS port layer (done: pacemaker, watchdog, missed ticks, ownership; next the radio
queue when a second board needs it); the stuck rule with a stuck time and a rest range (done); the recordings
(light-habit `docs/data.md`); live view and recording over USB.

**Planned (the owner's, a weekend): the C runtime reached from Python.** Two implementations stay for what the spec
defines and a device computes, since their agreement on the vectors is the check (a binding alone would make the
vectors check themselves); what is duplicated without being a check is the C replay harnesses per kind of set, and a
simulation that can only run the Python runtime. A spike: a cffi binding generated from `n3.h` (caller-owned structs,
no allocation, so nothing to annotate), checked against the header; `check_vectors` run on both runtimes, so C keeps
only what needs C (sanitisers, misuse, the board); `tools/simulate.py` able to run on either. Then a decision on what
is implemented twice, Python alone (host tooling: build, deployment, bundles) and C alone (the port), and where the
Rust crate would sit. Already in place: `python/tests/test_constants.py` checks that each constant both runtimes
write down agrees.

## Done since the scope was set

**The demo: the adopted architecture on one device** (1 Dec 2026; `tools/demo.py`, `tools/demo/deployment.toml`,
`tools/viewer/demo.html`): one board built by n³ from a project's file (`build.node_parts`, `build.reader_parts`, and
now `build.health_settings`, the day and the nights of commissioning derived): two light sensors, each read by a quicker
and a slower leaky-bank node, and two LEDs, each a natural reader of all four nodes corrected by its button, over twelve
compressed days; the lamp sensor fails open (reads 0) or shorted (4095) on day 4 and is repaired on day 8, and every
day is lived with health and without. Over four seeds, both faults: health names the sensor the night after it fails
(a sensor failing after midday is not named that night: its slower node's code still settles through the scored half),
mutes its nodes in both readers, hears them again two nights after the repair, and names nothing falsely. What it does
not show is a gain: while muted the LEDs are wrong about as often as without health (8.6 against 8.4 % of the day open,
9.2 against 10.0 shorted), and after the repair more often (7.2 against 5.6 open), since a reader that refits each
night absorbs a sensor gone constant much as a bias, while the mute keeps a repaired sensor out for two nights and
leaves the rows folded while muted with zeros in its place. And the score's halves meet a daily rhythm: the fit half
(midnight to noon) never sees the evening lamp, so R² from the others comes out 0 for every node and only the inward
R² judges. Both are open questions for the experiments (serial-experiments handoff).

**Health on the device, the nightly path** (1 Dec 2026, Architecture 7.1; `arithmetic.md`, 16g; decision 34): each
night a device scores every node it hosts on the codes it published that day, from running sums over the day's two
halves: how well its code follows on from itself (inward) times how much of it its mates and two relations cannot say
(between), each a held-out ridge R² in integers. A node is flagged at worth 0, or below 0.05 two nights running, and
damaged when its inward score is low too; a sensor with two damaged nodes is named and its nodes muted in every
resolver the device hosts, unless nobody would be heard; a muted node is heard again after two good nights (half its
commissioning baseline). The night then refits the device's natural readers, which take the mute up. Python
(`health.py`, `Device.night`) and C (`n3_health_*`, the caller's state and scratch, about 10 KB a node at the default
limits) bit for bit on `health_v1`: two light sensors, two nodes each, one sensor dead and back, both dead (named, not
muted), a half day unscored. A stuck sensor scores 0 the day it sticks when it sticks from the day's start; one that
sticks mid-history can keep a little worth on its first day while its slower means settle, and is named the next.

**Natural: the reader refitted from the statistics it keeps** (1 Dec 2026, Architecture 6; `arithmetic.md`, 16f;
`bundle.md`, 15; decisions 36 and 44): LEARNING names its kind, corrections (a step, 16e) or natural. A natural reader
keeps per class the count, sum and gram of its corrected rows [X_BIAS, x] and refits its readout from them at each
correction and each night: natural's ridge in integers, LDL^T with the bias as the first pivot (so every later pivot
is at least the ridge and every factor has a proved bound), checked and refused when a bound fails; classes weigh
evenly until a reset. Python and C bit for bit, the readout after every tick in `natural_v1`; C keeps the statistics
in a caller's `n3_natural_t` (the device's kept bytes, 17.7 KB a class at 64 features) and refits in a caller's
scratch. `build.reader_parts` builds a natural reader where the device keeps bytes, and refuses one whose statistics
do not fit them. It takes mutes up (decision 38): every refit runs over the groups heard, a muted group's features
left with the ridge alone, so their weights come out exactly 0 and the rest exactly as without them; `natural_v1` is
the demo's shape, two sensors' nodes and one reader, with a mute and an unmute. Nothing earlier changed: every other
vector set is the same bit for bit.

**The reader, learning from corrections on its mistakes** (30 Nov 2026, Architecture 6; `arithmetic.md`, 16e;
`bundle.md`, 15): a resolver whose bundle has LEARNING reads its features through running statistics (the rebase
shift, 0 for none) and corrects its readout on a mistake only, by a normalised step of the error toward the right
class, in integers, Python and C bit for bit (`reader_v1`). A press says "wrong" to an output of two classes.
`build.reader_parts` builds a reader per output from the deployment: its classes, its rebasing from `outputs.rebase_s`
(0: not rebased), an empty readout over the nodes it hears; the step is the project's. A device's components now
hear its heartbeat the tick after (16c), so a reader on its node's device keeps a silent node fresh; every earlier
vector set is unchanged.

**A node built from a deployment file, and a node without a head** (30 Nov 2026, Architecture 3; `deployment.md`,
"Derived settings"; `bundle.md`, 5): `build.node_parts` builds a node for a stated input from the front, encoding and
experience its project gives: codes and calibration, the stuck rule, the heartbeat period from the tick, the alarm from
the reaction time (or one the builder chooses knowingly). A node's head is optional: without one it has no class,
sends on change alone and keeps no canaries, and the readers of its codes decide. On the board: light-habit's light
node, built so from its file and recordings, runs on n³'s runtime every 100 ms.

**Fronts that keep a state, and the leaky bank** (29 Nov 2026, Architecture 5.2, 12.3; `front.md`, 6;
`plugins/leaky-bank.md`): n³ holds a front's state with the node's, starts it fresh when the front becomes active
(node start, install, rollback), keeps the state after a step only when its units pass, and runs a canary of such a
front as L inputs from a fresh state of its own. The leaky bank in Python and in C against `n3.h` alone, with its own
vectors (`leaky_bank_v1`) and a light node whose front keeps a state (`node_state_v1`: canary checks that leave the
state alone, a rollback to a shadow that starts fresh). Any front exports as a node from the segments its plug-in
gives; conv's export lives with conv. The C plug-in contract gained `start`, a step from one state buffer into
another and, from the hardening backlog, the size of the parameters' room at `open`. The C harness runs any
plug-in's vectors (`test_plugins`) and any node set (`test_node`) by folder. Every output of the earlier sets is
unchanged bit for bit; only the node bundles' bytes changed (decision 19). On the ESP32-S3
(`out/hw/conformance_3.log`): 8 of 8 test sets pass with the host's checks, at least 7,472 of 16,384 bytes of stack
left free.

**The project boundary, read** (29 Nov 2026, Architecture 3; `deployment.md`, Keys): outputs and their classes,
feedback per output, the health report's name and a commissioning period, devices with their inputs, outputs and
budgets (bytes, a share of the tick, bytes kept across nights) and the plug-ins offered, each refused when stated
wrongly or when its names do not resolve; `derive` says how each output's reader learns (decision 36) and refuses
a plug-in the runtime does not offer. Nothing is built from them yet.

**The front contract and its registry** (27 Nov 2026, Architecture 5.2, 12.1; decisions 30 and 32): `spec/front.md`; the
FRONT section, a header n³ reads and a blob only the plug-in reads (`bundle.md`, 2); no front rule left in
`arithmetic.md`. Conv moved out of n³'s source as the first plug-in (`spec/plugins/conv.md`), in C against the public
header alone; the conformance harness and conv's own vectors (`conv_v1`). Every output of every vector set is
unchanged bit for bit; only the bundles' bytes changed (decision 19). Still open: input kinds (with the project
boundary), `propose` and `learn`.

**The conformance firmware on the board with the new sets** (29 Nov 2026, `out/hw/conformance_2.log`): 7 of 7 test
sets pass on the ESP32-S3, front, liveness, node, resolver, the fuzzing test, slice and port; the deepest left at
least 7,808 of the main task's 16,384 bytes of stack free. The first try aborted: one vector's path,
`/conv_v1/three-layers.inputs.bin`, was one character past SPIFFS's default name length, and the image builder
does not refuse it. The firmware's limit is now 64, and a host test keeps every vector path within it.

**A wire for any front** (28 Nov 2026, decision 33): a node's sender type is 1 whatever its front, a port's id is the
one its front declares (1 to 254), and receivers read every port section; a front step that breaks its contract sets
flag bit 7 of the node's card until the node changes front. The tick lends its units to the canary check, so the two
no longer stack (about 1 KB less at the deepest point). Only the inputs of `node_v1` and `resolver_v1` changed (the
partner's sender type, 2 before); every output is unchanged bit for bit.

**The soak on the board** (19-20 Nov 2026, 23 hours, `tools/soak_report.py out/hw/soak_1.log`): 1.65 million ticks
on two cores, no error, no missed tick, no reset. Worst ticks 75.6 ms for the golden stream (the whole canary check
each time) and 27.5 ms for the long-lived node (canary budget 1), both set in the first hour and never exceeded, through
32.8-37.8 °C inside the chip; free stack and heap did not creep; the trace id wrapped 12 times without error. Its light
log is the day of light of serial-experiments `lift-your-skinny-fingers`.

## Parked

| Item | Moves when |
| --- | --- |
| Fronts that learn on the device (`learn`) | a run shows that changing a published front pays under a device's reader: none did in a closed world (`audit`, `meaning`, `gate`, `memory`) or in rendered pictures (`transfer`); next, `long-life`'s node-learning factor and real streams |
| Learned relations: the self predictor fitted on the device, relations learnt by integer LMS (bounded per tick), the delay, the surprise byte | a serial-experiments run, after `diagnosis`, shows that a learned relation adds to the structure rule's two halves (a fault they miss, or one caught within the day instead of nights later) under a reader a device could have; and integer LMS holds in fixed point over months of a recorded stream (a measurement that can run any time) |
| Nodes that divide across devices | membership works on two boards, and something new to the nodes (not only to the names) shows how a new node is learnt |
| Training a conv front from scratch on the host | an experiment needs a conv front that no existing one gives |
| Peers in fast-changing scenes (time alignment) | relations with a delay (learned relations, above) may subsume it; re-check then |
| False-alarm budget (k sd from the calibration values) | false alarms matter on a board |
| The cross-modal miss | re-measured with a learned projection (learned relations, above); the re-expression keeps today's projection, and its miss |
| Radio: ESP-NOW tests, entrainment, device-level liveness, tiers | a second board (the relations test bed) |
| Security and the final wire format | anything travels over the air |
| ESP-NN, Zephyr | a project needs the speed or the vendor |
| MQTT export, the change gate | a gateway; energy measured on boards |
| RL beyond the bandit | after the reader learns from corrections on the board |
| The vehicle and server-watcher scenarios | after relations with a delay exist |

## Hardening backlog

What robustness (`AGENTS.md`) still leaves open. Security findings wait here for the hardening phase unless
they are critical.

| Item | Why | When |
| --- | --- | --- |
| Integrity of the bundle at rest: its signature verified at every start, before the canary check | Damage to a front's blob is caught at open by its digest (decision 32); damage elsewhere in the bundle, and any tampering, only if the structural checks or the canaries notice it (`arithmetic.md` 14). Messages carry no CRC (E2c); integrity against tampering comes from the security design (signed bundles, authenticated messages) | With the security step; before anything travels over the air |
| A watchdog and the worst-case time of a tick on each board | Firm real-time: a tick that misses its deadline is dropped, a hung one must reset the node | Hardware milestone |
| Authenticated messages and signed bundles | A forged message or bundle is well-formed by construction; only keys tell it apart | Security step |
| What a bundle's signature covers | The whole bundle: the head, calibration, policy and canaries guard a front too; the front's digest is its identity inside it. Fronts a device proposes itself (`propose`) have no host to sign them, so the design covers them too, for example by the plug-in's identity and the seed, since `propose` is deterministic | Hardening phase, with the security step |
| Coverage of the C runtime (`gcov`, part of GCC) | To see which error paths the tests never reach | When convenient |
| A MISRA C subset, or similar | A recognised rule set for embedded C, if a customer needs it | When a deployment asks for it |
| Fuzzing guided by coverage (libFuzzer or AFL) | Finds deeper paths than random mutation | Needs a toolchain approval |

## Approvals needed

cffi in the n3 image, for the C runtime reached from Python (planned, above).

Downloading data for `like-antennas-from-heaven`'s real-video stage, downloading ESP-IDF components (ESP-NN), a camera or
second board, any work in the experiments folder.
