# n³ roadmap

One page: what v0 is for, what is being done, what waits. The direction: `docs/architecture.md`; why things are as
they are: `docs/decisions.md`; the rules themselves: `spec/`.

## v0 is ready when the architecture works on a board

The direction is `docs/architecture.md` (decisions 24 to 45). v0 is ready when n³ builds a device on a board from a
project's deployment file alone: nodes whose fronts are plug-ins of more than one kind behind one contract, a reader per
declared output that rebases what it hears, refits each night from its corrections and takes up newcomers and mutes,
nodes that relate instead of being averaged as clones, health on each device (the report; a dead sensor muted and
reinstated), and a membership that grows for coverage under the guard (7.3). light-habit's board (an
ESP32-S3, a photoresistor, two LEDs, two buttons) is the first test bed, for a node alone. A second board, with a camera
or a second sensor, is the test bed for relations, health and membership.

Every item below passes decision 29's test: it makes a node more flexible alone or the network more of a whole, it
runs on a device or ends on real data, it is new or a step something new needs, and it is measured as a device would
read it.

## v1 is ready when one robot acts on n³'s own runtime

Decisions 66 and 72: one device drives a simulated robot through what the lab showed (taught by a demonstration,
corrected at once, the side of its mistakes, a dead sensor muted within the day and taken up, rebased only while the
world has moved, a copy given to other units), proved on series 06's road (`route`, `reroute`, `detour`) through the
device loop on n³'s own runtime. Done: that road, and the acting reader generalised for features that barely varied
in teaching (decision 73), with series 09's Webots pilot lives read and accepted at the edge (12 Dec 2026) and no cost
on the road in the lab's arm. Still to come: light-habit moved onto the release's pin, and the release with its stable
boundary (below).

## Releases and the stable boundary

Pre-alpha (decision 19) ends at 1.0, by decision rather than by drift.

- **Numbers** are iterative, as Linux's are, not semver: 1.0, then 1.1 for the next release whatever it holds. The
  major number changes only for a break of the stable boundary, rarely and announced.
- **The stable boundary**: the bundle, the protocol, the project file and the snapshot, each versioned by a whole
  number of its own; and the calls a firmware makes (`n3_device_*` and the port it fills), as stable as a kernel's system
  calls. A runtime reads every format version since 1.0, so a new release runs an old bundle without a rebuild and
  takes back its snapshot: a board keeps what it was taught across an upgrade. The rest of the C API (nodes, readers
  and parts used on their own) promises nothing.
- **Stable means additive**: a call never changes its meaning. A new need gets a new call (as Linux's `openat2` beside
  `openat`), and a call that may grow options takes a sized struct whose missing fields read as zero, the old
  behaviour (decisions 62, 68 and 75).
- **Two tiers**: each device call and its spec section is stable or experimental, marked `@stable` or `@experimental`
  in `n3.h` (decision 75). An experimental call may change in any 1.x and becomes stable once a project depends on
  it. In 1.0 the acting calls, frame inputs, `_input_shape`, and health with its reads are experimental. The tick
  report holds stable fields only; the experimental facts are read after the tick through calls of their own.

What follows 1.0 is chosen from a set of candidates: the full series 09 Webots job (77-day lives, a fleet of three
given the copy), bodies and messages between devices, and health shaped by what a failure costs.

## Now

1. **The project boundary** (3, 12.2): read and checked, and a node built from it (below, Done); still to come, the
   input kinds a plug-in can serve (`front.md`, 7), n³'s tools building the readers and the device from it, and the
   derivation of the representation and learning settings from stated needs (decision 53: front time constants and
   jitter, the encoding sampler, the corrections step, the rebase time and the heard set), whose formulas stay open
   until the serial-experiments 03 stage 2 job compares hand, derived and oracle views on held out real light.
2. **The standard plug-ins that need no training** (5.2, 12.3): the leaky bank (built, below; the light probe of 21 Nov
   2026 covers both of the light's time scales), then random features, both with `propose`; the standard samplers.
3. **The reader** (6, 12.4): rebasing and corrections on mistakes alone, built from the deployment, are done (below,
   Done), and natural refitted from kept statistics at each correction and each night, taking mutes up (below,
   Done); the readers' state kept across restarts is said (`arithmetic.md` 16i, `n3_device_snapshot`/`n3_device_load`;
   the firmware stores it); still to come, newcomers taken up on their first night (decision 35). Two ways to let a
   familiar behaviour be taught again, both on the device for the firmware to call (decision 55): a reset that keeps
   the past at a day's weight (decisions 45 and 52, `n3_device_reset`) and a forget back to the bundle's readout
   (`n3_device_forget`).
   Outputs that act (decisions 39, 40 and 65): specified in `arithmetic.md` 16l (7 Dec 2026,
   `6d5b05d`): a value every tick within a range, a safe value and a slew; taught by a
   demonstration on the device and ended by `taught`; targets taken at once and kept as rows, sides along a trace;
   rebased only behind the gate; no night, mutes taken up by a refit; a copy (16i) given to other units of the same
   bundle, its gate re-referenced over its first day. Built (7 Dec 2026, `a7e90f2`): `act_v1`, the C
   reader and device loop, the Python and Rust bindings, the deployment keys and the build. The copy, built as a
   snapshot (decision 67), and a device-level golden set, `device_act_v1` (below, Done). Since done in v1: the mute
   within the day (decision 70), `route`, `reroute` and `detour` on n³'s runtime, and the robot's Webots pilot.
   Meant to change outputs: the action
   callback takes an `int32_t`, and the DEVICE section's feedback entries carry a kind (0, a press, for every bundle
   built before); every earlier vector set is unchanged.
4. **Relations, re-expressed** (5.3, 8.2, 12.5): one primitive for every relation; peer deviation (identity) and
   cross-modal distance (the published projection) as relations with d = 0, and the self predictor at its zero-order
   case (z as last sent), so send on self error is today's send on change. A refactor: every output of every vector
   set unchanged bit for bit. Learned relations are parked (below) until a run shows they pay.
5. **Health and membership** (7.1, 7.2, 12.6): the nightly score, the report, the mute and the reinstatement are done
   (below, Done); still to come, the mute within the day where the budget covers it (decision 41, part of v1: its
   window's rule on published codes waits on a serial-experiments job; until then a device mutes at night), the
   score's halves on a daily rhythm and what the mute buys a natural reader (the demo, below), wear's warning
   (decision 37), the classes redundant and unrelated, and the report's place on the wire (the node card is full);
   membership grows for coverage over candidates from `propose`, one step a night, through the safety machinery, no
   swaps. New nodes for new things wait for something new to the nodes, not only to the names.
6. **The network** (8.2, 12.7): links drawn at random and kept; where the reader sits waits for serial-experiments
   `long-life` (a factor).

On the board, in parallel, as each step lands: light-habit built by n³ from its deployment file (its leaky-bank
light node, a reader per LED learning from presses), end to end, logged over USB, with real presses.

**Kept from before:** the FreeRTOS port layer (done: pacemaker, watchdog, missed ticks, ownership; next the radio
queue when a second board needs it); the stuck rule with a stuck time and a rest range (done); the recordings
(light-habit `docs/data.md`); live view and recording over USB.

**The engine: a project's files, the build, the device** (decision 47; architecture 14), in order: node types and
instances (done, below); the device bundle and the device loop with the scalar sampler (done, below); light-habit's
firmware on the device loop (done: the firmware holds no n³ logic, every learning step an n³ call; how a person reaches the device (its gestures, its LEDs' blinks), where what the readers learnt is stored and what the log says stay the project's, as reset and forget are the firmware's to call (decision 55). n³'s port takes only plumbing every firmware repeats and that carries no choice (`n3_bundle_aligned`)); reader types (done, below); a sampler for frames.

**The engine's parts and one runtime** (decision 46). Done: the parts (below, Done), the `n3` command and the C
runtime reached from Python, which reproduces every vector set through the reference's harness, the plug-ins' own
included, and runs the demo and the simulation (below, Done). The Python runtime is retired (below, Done; decision 49): C is the only runtime, reached in Python through `n3.runtime` over the private `n3._native` binding, with the bundle parts in `n3.parts`. Rust binds the same C (decision 49): `rust/n3` is its public face as `n3.runtime` is Python's (errors, bundles,
plug-ins, fronts and a device's loop so far, safe and without allocation; what a part was opened from outlives it,
checked by the compiler), over `rust/n3-sys`, which builds the runtime for the target and generates its
bindings; `rust/n3-check` runs vector cases through `n3`, on the host and on a board; the micro:bit v2 is its first board, where every plug-in set holds bit for bit and every struct is laid
out as the binding expects (`rust/apps/microbit`), and where the first project on it, a device that learns how it is
held, runs its device loop; safe wrappers come as its firmware needs them. Still open: the
fitting helpers that stay builder-side (decision 49). The package `n3-engine`, with the `n3` command installed, when a project
outside this repository needs it; a plug-in's own vectors in its folder, once the board's conformance firmware
gathers sets from more than `spec/vectors`. The package ships no C plug-in sources (decision 51): conv and the leaky
bank ship as Python graph builders, and the runtime offers `graph` alone.

**When a press folds its moment** (planned, the maintainer's, 5 Dec 2026; decision 56's open transient): a deployment
setting, with an instant default for projects like light-habit (fold the pressed moment, then swap it for the moment
a reaction window later) and delayed folds for teaching that knows the process (a robot body). Waits for
serial-experiments 03's fold job.

## Done since the scope was set

**A reader that acts steps on the deviation from its teaching means, and its ridge is a bound** (12 Dec 2026;
decision 73; `arithmetic.md` 16l, `defaults.md`). A target's step and a side's move the readout on each feature's
deviation from the reference's means, giving back from the bias what the weights take at the means; the side's trace
sums the deviations and starts again when a reference day ends; the ridge is α = 1/4 (P_A = 2^18). The device's block
holds each acting reader's deviation (two bytes a feature: `device_act_v1` 90,424 bytes). **A change of outputs:**
`act_v1` (205 targets and 35 sides; the readout's error 54 against a constant's 122, was 85) and `device_act_v1` (202
targets and 241 sides; error 44 against 80, was 39; dim 80, was 76; the copy 50, was 47) regenerated; every other set
identical. Python 653 passed, C both builds, `make analyze` clean, Rust's checks pass. Series 09's pilot lives:
the spin gone in every life; the bar still fails where health muted a healthy camera, and with health
reporting only it was accepted as a fail at the edge (12 Dec 2026).

**One snapshot format, in two scopes** (7 Dec 2026; decision 69; `arithmetic.md` 16i). Snapshot version 2 replaces
saved bytes, days and kept bytes: a copy (the readers, for another unit) and a local snapshot (the readers and the
days, for this unit's own restart), `n3_device_snapshot(scope)` and `n3_device_load` (`DeviceLoop.snapshot`,
`load`; Rust's `Device::snapshot`, `load`), the load checking everything before it changes anything. The natural
statistics, the acting rows and the refit's work area live in the device's block, so `n3_device_open` takes no kept bytes
and the build refuses a device whose largest local snapshot exceeds `devices.kept_bytes` (0 checks nothing). One kind
`device` in the harness, with optional given arrays, `acted` as int32 and a manifest's `settings.empty` for outputs a
set leaves out (the sets stay within the flash partition). **A change of outputs:** `device_time_v1`, reader 0
(`night-light`) after its restart, because a press at tick 2036 falls between the save and the restart and is lost
with the statistics; `device_v1` and `device_label_v1` as before (`acted`'s none is now -2^31), `device_act_v1`
unchanged in every stored output. Every other set unchanged bit for bit.

**A device-level golden set with an output that acts** (7 Dec 2026; v1 step 3). `device_act_v1`
(`spec/vectors/README.md`): `tools/demo/act.toml`, an output that acts beside a natural reader and health, through
teaching, taught, targets and sides, dimming (the gate), a restart on its kept bytes, a dead sensor muted at night and
taken up at once, and a copy on another unit from a snapshot with its reference day; the saved bytes, the snapshots
and the days at each save are part of it. A new kind, `device_act`, in the harness (`run_device_act`); replayed by the C
tests (both limits), and by Rust, whose `Device` gains `target`, `side`, `taught`, `reference`, `save`/`restore`,
`save_days`/`restore_days` and a tick's acting report. `test_robust.c` fuzzes this device's bundle, kept bytes and
snapshots too, with feedback of every kind. Found on the way: a project with an output that acts could not be built
from its files (`ReaderBuild` took classes; fixed, tested). The board's `vectors` partition grows to 6 MB (the sets
held 4.2 MB of 3.9). Seen in the set, for the gate's rule (16l; not changed here): a slower view still settling while a
person drives opens the gate on calm ticks against a reference taken then (with both of act.toml's views, 30 % of calm
ticks), which is why steer hears the quicker views alone; and with the light node's units, mostly changes against
slower means, dimming by half opens the gate only on the last 8 of 100 dim ticks (act_v1's node: 87 %). Every earlier
vector set unchanged.

**A device is laid out in the block its firmware gives it** (7 Dec 2026; decision 68; `deployment.md`, "A device's
block"). `n3_device_needs` says what a bundle needs and `n3_device_open` lays the device out in a block of that (8-aligned,
`N3_DEVICE_BLOCK`), each region sized to the bundle, refusing a short or misaligned block with nothing written; the device is opaque
and bindings read nothing inside it (the report and calls carry what they used to read). Natural statistics, rows, the
refit's work area and health are shapes over caller memory. The limits header, `N3_LIMITS`, `test-limits` and the
fixed array sizes are gone; `devices.bytes` is the block (`n3 build` refuses a device that needs more), and CMake, ESP-IDF
and `n3-sys` define `N3_DEVICE_BYTES` from `N3_PROJECT` and `N3_DEVICE`. The sources build with `-fno-strict-aliasing`, and
the sanitised build guards each region (`N3_DEVICE_GUARDS`). A front plug-in's record still carries its sizes
(`front.md`, 3). No output changes: every vector is byte for byte the same. `device_v1` takes 129,312 bytes, where the
fixed device took 1,656,592 at the host's limits.

**A device takes its natural readers' statistics back after a restart** (6 Dec 2026; decision 61; `arithmetic.md`
16i and 16f). `n3_device_open` marks the kept bytes as the device's (a mark, their length, its bundle's fingerprint)
and takes each natural reader's statistics back when they carry them and lie within what folds and resets give
(`n3_natural_check`); `n3_device_t.resumed` (`DeviceLoop.resumed`) says which; a firmware keeps the first
`N3_DEVICE_KEPT_BYTES` (`DeviceLoop.kept()`, `DeviceLoop(bundle, kept=...)`). The refit refuses a solve whose z or w
reaches 2^36, which real statistics never do. **A change of outputs:** `device_time_v1` after its restart; every
other set unchanged, the fuzz extended to statistics within their bounds.

**A device keeps its days across restarts** (6 Dec 2026; decision 60; `arithmetic.md`
16k). `n3_device_save_days` and `n3_device_restore_days` (`DeviceLoop.save_days`, `restore_days`): the place in the
day, the nights run and health's record (mutes, runs of good nights, last worths, baselines, the commissioning's
worths), bytes of their own beside the readers' (16i, unchanged). Taking them back re-mutes in every reader what
health had muted, refuses bytes of another bundle or with a field health cannot give, and starts the day's sums
empty. New set `device_time_v1` (saves, skipped ticks within a day and across a night, a restart from a save 50
ticks old), replayed in Python and in C; the kept bytes of both kinds are fuzzed. Every other set unchanged bit for
bit. light-habit, when its pin moves: save the days after each night and every so often (its board restarts when the
serial logger connects), and restore them at boot beside the readers' bytes.

**The Rhythm Machine owns a device's time** (6 Dec 2026; decision 59). One now a tick
(the tick, the night, the place in the day, whether the tick before was skipped) for every node, reader and health,
in C and through the binding; the night comes from it in the device loop and in `n3.runtime.Device`. Skipped ticks
now reach every part: freshness, uptime and trace ids count them, health neither observes them nor pairs across them,
and its halves follow the place in the day. The soak app checks trace ids against the device's tick. Every vector set
and the demo's summary unchanged.

**One demonstration: the demo** (6 Dec 2026). The network simulation is gone (its scenario was a multi-device one;
what it found is in serial-experiments' handoff, design debts). The demo's viewer now draws the one board as it works:
the room, the sensors, each node's code and when it speaks, the readers and what they hear, the LEDs against what the
person wants, the presses, and health's verdict each night; a timeline of the twelve days to scrub. The demo's summary
is unchanged.

**A node has no head, no canaries and no shadow** (6 Dec 2026; decision 58). They leave the
format, the runtime, the builder, the tools and the firmware apps; a node sends on change alone, and the header's byte
4 and the node card's bytes 2, 3 and 10 and flags 3 and 4 are reserved, 0. **A change of outputs:** `node_v1`,
`node_state_v1` and `resolver_v1` regenerated; `device_v1` (a node report of 32 bytes); `reader_v1`, `natural_v1`
and `health_v1` in their op codes only; every other set identical. Python 515 passed, C both builds, `make analyze`
silent, `n3 check` 12 of 12; the demo's summary unchanged. The simulation: 3 of its 11 checks no longer hold (camera
2's quarantine and its release, the cameras' cross-modal alarm), since the cameras sent on their head's class too: a
node's checks see a sensor only when it sends. The ESP-IDF apps are updated but not built here.

**A leaky mean carries its remainder** (5 Dec 2026; decision 56). `spec/ops.md` 7.6 and `leaky-bank.md`: the state
is the mean times 2^shift with its remainder, so a mean lands on a steady input from either side at its stated time
constant; a graph whose carry could leave int32 is refused by the builder and by the runtime at open (a leaky bank on
Q8 bytes: shifts to 15). **A change of outputs:** `leaky_bank_v1`, `graph_v1` (its leaky cases and every-operation),
`node_state_v1`, `reader_v1`, `natural_v1`, `health_v1` and `device_v1` regenerated; every other set identical but
for manifest dates. Python 541 passed, C both builds, `make analyze` silent, `n3 check` 12 of 12. The demo: health
names, mutes and reinstates as before in every seed with no false name; the LEDs' figures move both ways within
four seeds. light-habit's bundle needs no rebuild to run (the rule is the runtime's) but its calibration was fitted
on the old means: rebuild it when its pin moves.

**C plug-ins become operations** (3 Dec 2026; decision 51). Conv and the leaky bank are graphs only: every builder
goes through `FrontV1.make()`, and their C sources, components and the standard set's members are deleted; the
runtime offers `graph` alone, kept in `runtime/n3/src`. An operation the set cannot say stays possible as an
operation plug-in, outside C against `n3.h` offered through `n3.runtime.offer` (`front.md`, 8). Only `conv_v1` and
`leaky_bank_v1` blobs changed, into graph blobs with identical units; every other set identical except manifest
dates and draft labels. `make analyze` silent, `n3 check` 12 of 12, the demo and simulation byte-identical.

**One runtime, and Python's three modules** (2 Dec 2026; decision 49). The Python tick code is gone: C is the only
runtime. `n3.runtime` is its public face in Python (bundle bytes in, `from_parts` for builder parts), `n3._native`
the private cffi binding, `n3.parts` the bundle parts; `tools/sweep.py` is removed (a sensitivity sweep over the
simulation's scenario is a measurement, and measurements live in serial-experiments). The demo and the simulation
rerun on C unchanged (the demo's summary and the simulation's trace byte for byte). The fitting helpers the C API
already exposes run on C; the rest stay builder-side (decision 49).

**A node's tick in three calls, and the demo and the simulation on the C runtime** (2 Dec 2026; decision 46). `n3_node_sense`,
`n3_node_listen` and `n3_node_finish` are the tick of `n3_node_step` in the order a device of several nodes needs
(each node senses, then all listen, within the tick), refused out of order; every node set replays the same through
either. Through the binding the C device has the reference's interface (sense, finish, health, its night), and
`tools/demo.py --runtime c` gives the reference's summary byte for byte, about six times faster. The simulation
runs on either runtime too (`tools/simulate.py --runtime c`, the same trace byte for byte): its network builds each
device from its bundles on the runtime it is given and reads listeners from the members' parts. Since the simulation
shows n³ as it is, its bad front update went, with the timed canary checks and the rollback that caught it: nothing
changes a published front on a device (decision 42). Its checks all pass at seed 5.

**Every vector set on the C runtime, through one harness** (2 Dec 2026; decision 46). The slice and the plug-ins'
own sets (`conv_v1`, `leaky_bank_v1`) now go through `check_vectors(folder, runtime)` like the rest: a runtime offers
a plug-in's front opened from its blob, and the slice's steps (front, message, one round of the receiver, the
calibration update's fragments and table). `n3 check --runtime c` passes all eleven sets; the reference's outputs are
unchanged bit for bit.

**Reader types** (2 Dec 2026; decision 48; `deployment.md`, "Reader types"). An output may name a class inheriting
`n3.v1.ReaderV1` (`reader = "module:Class"`, `reader_args`), run only while the project is built: which of its
device's nodes the reader hears, how it learns (`Natural` or `Corrections`, each with its own rebasing) and its readout
before any feedback. A type that overrides nothing is n³'s standard reader, which every output without a type gets:
every vector set, device_v1 included, is unchanged bit for bit. A way of reading is tried here first; once it pays,
its rule enters the spec and the runtimes.

**One bundle per device, and n³'s device loop** (2 Dec 2026; decision 47; `bundle.md` 16 and 17, `arithmetic.md` 16h).
A node built from its type carries its **SAMPLER** (its sample of every reading in its input's range), so a bundle
describes the node from the reading on and a firmware no longer encodes readings. `n3 build` writes one **device
bundle** per device: a DEVICE section (the device id, the tick, the day, the commissioning nights, the parts, and the
inputs, outputs and feedback sources by name) and each part's bundle in its own PART section. The **device loop**
takes the presses, runs the night when the day is over (health, mutes, natural refits), samples the readings, runs
the parts and acts on the outputs that changed: in Python (`n3.device.DeviceLoop`, the reference), in C
(`n3_device_open`, `_input`, `_output`, `_feedback`, `_wrong`, `_tick`, `_missed`; natural readers' statistics in a
caller-placed `n3_device_kept_t`), through the binding (`n3.runtime.DeviceLoop`), and on FreeRTOS
(`n3_device_run`). `device_v1` (the demo, three days of 600 ticks, the lamp's sensor dead for a day and named the
third night) holds on both runtimes; 3,000 damaged device bundles a run are refused or tick safely; the conformance
and soak firmware build for the ESP32-S3 with it. Every other vector set unchanged bit for bit.

**Node types and instances: a project built from its files** (2 Dec 2026; decision 47; `spec/deployment.md`, "Node
types"). `n3.v1` holds the contract: `NodeV1` (what a node reads, its `sample` of a reading, its `front`, optionally
its `experience`), `FrontV1`, `Reading`, `Build`; the leaky bank's front is `n3_leaky_bank.LeakyBank`. The deployment
file lists node instances (`[[nodes]]`: a `module:Class` type, an input, arguments), names an input's recording and an
output's correction step; `n3.project.build_project` loads each type from the project's folder, checks it against its
input, tabulates its sample, fits it, builds a reader per output over its device's nodes and the device's health,
with ids from the file's order; `n3 build n3.toml` writes a folder per device. The demo is a project now
(`tools/demo/n3.toml`, `tools/demo/nodes/light.py`): its bundles equal those it built by hand, byte for byte with the
same ids, and its twelve days come out as before (open: 8.63 against 8.36 % wrong while muted; shorted: 9.18 against
10.01). Until the sampler is in the bundle, a node's build hands its sample table to whoever feeds it.

**n³ as an engine: its parts kept apart, one runtime reached from Python, the `n3` command** (2 Dec 2026; decision
46). The repository is laid out by part: `spec/` (the rules and the vectors), `runtime/` (the C core, ports, tests and
firmware), `plugins/` (conv and the leaky bank, each a folder with its rule, its Python package and its C component,
`n3_conv` and `n3_leaky_bank`; `n3_plugins` the set n³ ships), `python/n3` (the builder, the reference runtime, the
binding, the command). `n3._native` declares `n3.h` to cffi from the header the compiler reads (`make -C runtime
lib`), every struct's size and offsets checked against gcc's, and offers Node, Reader, Device, Health and Liveness;
`n3.conformance` replays a set on either runtime through one harness, and the C runtime reproduces `node_v1`,
`node_state_v1`, `resolver_v1`, `reader_v1`, `natural_v1`, `liveness_v1` and `health_v1`. `n3 derive`, `inspect`,
`check` (`--runtime c`) and `build`. Every output unchanged bit for bit (the vectors regenerated equal).

**The demo: the adopted architecture on one device** (1 Dec 2026; `tools/demo.py`, `tools/demo/`,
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
reader the device hosts, unless nobody would be heard; a muted node is heard again after two good nights (half its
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
`bundle.md`, 15): a reader whose bundle has LEARNING reads its features through running statistics (the rebase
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
`spec/fronts/leaky-bank.md`): n³ holds a front's state with the node's, starts it fresh when the front becomes active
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
`arithmetic.md`. Conv moved out of n³'s source as the first plug-in (`spec/fronts/conv.md`), in C against the public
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
| The change gate | energy measured on boards |
| RL beyond the bandit | after the reader learns from corrections on the board; an outside RL learner enters by the reader extension point, below |
| An importer of quantised ONNX models into graphs, narrow to n³'s operations (decision 72) | a named project brings a front trained outside n³ |
| A reader extension point, held to the front contract's checks (decision 72) | an outside learner shows on a device that it keeps those checks (a planned experiment, n³'s health on outside models); the split itself is the maintainer's |
| The vehicle and server-watcher scenarios | after relations with a delay exist |
| A night aligned to a real clock (an RTC, a gateway's time; `arithmetic.md` 17) | a project with a clock states when its night falls; until then a firmware that knows the time gives it as skipped ticks after a restart (16k) |

**Out of focus** (decision 72), not parked: no trigger brings these back short of restating the focus. General model
hosting; cloud and broker machinery in the product (MQTT export, twins, registries, OTA, fleet dashboards, LLM
labelling: a project's or a host's tooling, since n³'s duty ends at named outputs, the report and snapshot bytes); a
ROS 2 node shipped by n³ (a project's thin wrapper is its own); colony consensus, gossip and federated aggregation
as a system (43). The network built first stays, frozen, until a project whose sensors sit apart states why.

## Hardening backlog

What robustness (`AGENTS.md`) still leaves open. Security findings wait here for the hardening phase unless
they are critical.

| Item | Why | When |
| --- | --- | --- |
| Integrity of the bundle at rest: its signature verified at every start | Damage to a front's blob is caught at open by its digest (decision 32); damage elsewhere in the bundle, and any tampering, only if the structural checks notice it. Messages carry no CRC (E2c); integrity against tampering comes from the security design (signed bundles, authenticated messages) | With the security step; before anything travels over the air |
| A watchdog and the worst-case time of a tick on each board | Firm real-time: a tick that misses its deadline is dropped, a hung one must reset the node | Hardware milestone |
| Authenticated messages and signed bundles | A forged message or bundle is well-formed by construction; only keys tell it apart | Security step |
| What a bundle's signature covers | The whole bundle: the calibration, policy and alarms guard a front too; the front's digest is its identity inside it. Fronts a device proposes itself (`propose`) have no host to sign them, so the design covers them too, for example by the plug-in's identity and the seed, since `propose` is deterministic | Hardening phase, with the security step |
| Coverage of the C runtime (`gcov`, part of GCC) | To see which error paths the tests never reach | When convenient |
| A MISRA C subset, or similar | A recognised rule set for embedded C, if a customer needs it | When a deployment asks for it |
| Fuzzing guided by coverage (libFuzzer or AFL) | Finds deeper paths than random mutation | Needs a toolchain approval |

## Approvals needed

Downloading data for `like-antennas-from-heaven`'s real-video stage, downloading ESP-IDF components (ESP-NN), a camera or
second board, any work in the experiments folder.
