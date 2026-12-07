# n³ deployment file (format 0, draft)

Status: draft 0 (21 Nov 2026; the rest of the boundary 29 Nov 2026), written with the first project (`light-habit`). **Maturity**: experimental (pre-alpha,
`bundle.md`): it may change with the next project, without a version bump (decision 19).

A project states what it needs in one file, the deployment file (`n3.toml` by convention), in its own repository; n³'s
tools derive the project's settings and bundles from it (`python/n3/deployment.py`, `python/n3/derive.py`). n³ owns
the rules and their parameters; the project owns the values (decision 21). The device never reads this file: it gets
the results, in its bundles.

## Rules

- **TOML**, UTF-8. Times in seconds (`_s`) or milliseconds (`_ms`), never in ticks: ticks are derived per device.
- **Not stated is absent.** A value the project has not decided is left out (a comment saying "to state" is the
  convention). A tool that needs it refuses, naming the key and what needs it (`NotStated`); it never substitutes a
  default. Whoever builds the bundle may then keep n³'s default behaviour, knowingly.
- **n³ reads only the keys below.** Every other table and key belongs to the project (its pins, LEDs, buttons, its
  own settings) and n³ leaves it alone. A key below that is stated wrongly (wrong type, out of range) is refused.
- **Each value should say where it comes from** (a measurement, an experiment, a decision), in a comment.

## Keys

| Key | Type | Meaning | Used for |
| --- | --- | --- | --- |
| `project` | text, required | the project's name | provenance |
| `format` | 0, required | this format | refusing a file of another format |
| `board.target` | text, required | the chip, as ESP-IDF names it (`esp32s3`) | the device build |
| `board.tick_ms` | number > 0 | the device's tick length, chosen from the measured worst case with a margin (`arithmetic.md` 16d) | every setting counted in ticks |
| `board.worst_tick_ms` | number > 0 | the worst-case tick measured on the board with the project's bundles (the `bench` firmware) | checking that `tick_ms` holds it |
| `needs.reaction_s` | number > 0 | how long a sustained change, or a recovery, may take to be confirmed | the alarm's window and hold (`defaults.md`, "Deriving settings") |
| `[[inputs]]` | table per input | what the device senses | |
| `inputs.name` | text, required, unique | the input's name | finding it |
| `inputs.kind` | text, required | what it is (`photoresistor`, `camera`, ...) | provenance; a node type that reads it must match its kind and range |
| `inputs.range` | [low, high], whole numbers, required | the raw readings it gives | checking the values below |
| `inputs.rest` | [low, high] within `range` | readings at which the sensor rests and may stay constant while healthy (a photoresistor in the dark) | the stuck rule (`arithmetic.md` 12b) |
| `inputs.stuck_after_s` | number > 0 | how long a constant reading, outside `rest`, means the sensor is stuck | the stuck rule |
| `inputs.recording` | text: a path, from the file's folder | readings recorded on this sensor: one whole number within `range` per line; empty lines and lines starting with `#` skipped | what the nodes that read it are fitted on, unless their type says otherwise |
| `[[outputs]]` | table per output | the decisions the project wants | a reader per output |
| `outputs.name` | text, required, unique | the name n³ hands the decision to the project under | finding it |
| `outputs.classes` | list of 2 to 255 texts, unique; required for an output that decides | the decisions it can take | the reader's classes, in this order |
| `outputs.acts` | true or false; false when not stated | whether the output acts: its action changes what its own nodes sense next, as a robot's steering does (decision 65) | a reader that acts (`arithmetic.md`, 16l) |
| `outputs.range` | [low, high], whole numbers within ±32,767, low < high; required for an output that acts | the values it gives, in the output's own unit | the ACT section's range |
| `outputs.safe` | whole number within `range`; required for an output that acts | the value it gives before it is taught and whenever it hears nothing usable (a turn of 0, motors stopped) | the ACT section's safe value |
| `outputs.slew_per_s` | number > 0 | the most the value may move in a second; not stated, no limit | the ACT section's slew, ⌊slew_per_s × tick length⌋ a tick, at least 1 |
| `outputs.rebase_s` | number ≥ 0 | about how long a level must last for the reader to take it as the new usual: slower changes are taken away, faster ones read; 0 when the level itself is what the output answers (not rebased). For an output that acts, more than 0: the gate's window, about how long the world must have moved before the reader rebases (the lab's robot: a lap) | the reader's rebase shift (`arithmetic.md`, 16e and 16l) |
| `outputs.step` | number, 0 < step ≤ 1 | the share of the error a correction removes, for a reader that learns from corrections alone; for an output that acts, the share a target removes at once (the lab's robot: 0.5) | the reader's step, round(step × 256) in 1/256, at least 1 (`arithmetic.md`, 16e and 16l) |
| `outputs.confirm_step` | number, 0 ≤ confirm_step ≤ 1; 0 when not stated | the share of the error a press removes when the decision already was the class it names, for a reader that learns from corrections alone; 0: such a press changes nothing | the reader's confirm step, round(confirm_step × 256) in 1/256, at least 1 when not 0 (`arithmetic.md`, 16e); refused on a natural reader (decision 64) |
| `outputs.reader` | text: `module:Class` | the output's reader type (below, "Reader types"), found from the file's folder; n³'s standard reader when not stated | building its reader |
| `outputs.reader_args` | table | the arguments the reader type takes, by name | building its reader |
| `[[feedback]]` | table per source of corrections | what corrects which output | how its reader learns |
| `feedback.output` | text, required: a stated output | the output it corrects | |
| `feedback.from` | text, required | the name n³ receives the corrections from the project under (a button) | |
| `feedback.kind` | `press`, `target` or `side`; `press` when not stated | what the source gives: a press, to an output that decides; a target ("the value should be this now", a person driving or taking the wheel) or a side ("it erred high" or "low", from the device's own sensors, as a line sensor's side), to an output that acts (decision 65) | the DEVICE section's feedback kind (`arithmetic.md`, 16h and 16l) |
| `feedback.side_step` | number > 0, in the output's unit; required for a side source | how far a side moves the output on its recent inputs (the lab's robot: a twentieth of its range) | the ACT section's side step, rounded, at least 1 |
| `feedback.class` | text: one of its output's classes | what a press from this source says: "it should be this class now"; not stated, a press says "wrong", which names the other class of an output of two | the correction a press makes (`arithmetic.md`, 16h) |
| `feedback.per_day` | number > 0 | about how many corrections a day are expected; never a promise | a reset's weight: the past a reset leaves weighs one day of presses (decisions 45 and 52; times `arithmetic.md` 16e and 16f's reset), carried into the generated header by a project's build tool |
| `health.report` | text | the name n³ hands the health report to the project under | the report (`arithmetic.md`, 16g; its place on the wire not yet specified) |
| `health.commissioning_s` | number > 0 | for how long after installation the sensors are known to be good | the nights of commissioning that set each node's baseline, against which the report measures severity (`arithmetic.md`, 16g; not derived yet) |
| `[[devices]]` | table per device | which board senses and decides what, within what budget | where nodes and readers run |
| `devices.name` | text, required, unique | the device's name | finding it |
| `devices.inputs`, `devices.outputs` | lists of stated inputs and outputs | what this device senses and decides | where nodes and readers run |
| `devices.bytes` | whole number > 0 | memory for n³ on this device: its parts' states, a tick's report and its natural readers' statistics | refused when what the device's bundle needs is more (below, "A device's limits") |
| `devices.tick_share` | number, 0 < share ≤ 1 | the share of each tick n³ may use | which candidates fit (not derived yet) |
| `devices.kept_bytes` | whole number ≥ 0 | what n³ may keep across nights (flash): its readers' statistics | how its readers learn (decision 36): natural with some, corrections alone with 0; a natural reader whose statistics do not fit is refused |
| `[[nodes]]` | table per node | the nodes n³ builds, each an instance of a node type (below, "Node types") | the device's nodes |
| `nodes.name` | text, required, unique among nodes, outputs and devices | the node's name, and its bundle's | finding it |
| `nodes.type` | text, required: `module:Class` | the node type, a class in a module of the project, found from the file's folder | building the node |
| `nodes.input` | text, required: a stated input | what the node reads; the node runs on that input's device | building and placing the node |
| `nodes.args` | table | the arguments the node type takes, by name | building the node |

**Refused**, besides a key stated with the wrong type or out of range: a name stated twice among inputs, outputs or
devices; an output while no input is stated (nothing could serve it); feedback for an output that is not stated, or
naming a class its output does not have, or with no class for an output of more than two classes; an output that
acts without `range`, `safe` or a `rebase_s` above 0, or with `classes` or `confirm_step`; `range`, `safe` or
`slew_per_s` on an output that decides; a press on an output that acts, a target or a side on one that decides; a
side without `side_step`, two sides for one output, or `class` or `per_day` on a target or a side; an output that acts
on a device that keeps no bytes for its rows (16l keeps them, decision 65); a
device's input or output that is not stated; an input or an output on two devices, or, once devices are stated, on
none. A node whose front needs a plug-in the runtime does not offer is refused when its bundle is opened
(`front.md`, 4). A node's name stated twice, or also an output's or a device's; a node on an input that is not
stated; a type that is not
`module:Class`. When a project is built (`n3.project`): a type that is not a node type, an instance whose type does
not read its input's kind and range, a sample outside 0 to 255.

## Derived settings

| Setting | From | Rule |
| --- | --- | --- |
| Tick length | `board.tick_ms` | as stated; refused when `worst_tick_ms` is larger |
| Alarm window and hold | `needs.reaction_s`, the event rate measured on site | `defaults.md`, "Deriving settings" (`derive.alarm_for_deployment`) |
| Stuck ticks, rest range | `inputs.stuck_after_s`, `inputs.rest`, the tick length, the node's encoding of the sensor's readings | ticks = ⌈stuck_after_s ÷ tick length⌉ (at least 1, at most 65,535): never sooner than stated; rest mapped into the node's input bytes (`derive.stuck_for_input`) |
| How an output's reader learns | `outputs.acts`, the `kept_bytes` of the device that decides it | an output that acts: a reader that acts, its rows in the kept bytes (`arithmetic.md`, 16l: a count and the sums of its rows, their gram and their products with the target), refused when they do not fit; an output that decides: natural when they are more than 0 (16f: per class a count and the sum and gram of its rows, `build.natural_bytes`), corrections on mistakes alone at 0 (decision 36; `derive.reader_learning`) |
| An output's rebase shift | `outputs.rebase_s`, the tick length | r = round(log2(rebase_s ÷ tick length)), so that the running statistics' time constant, 2^r ticks, is about rebase_s; refused unless 1 ≤ r ≤ 16 (`bundle.md`, 15); 0 when rebase_s is 0 (`derive.rebase_shift`); for an output that acts, the gate's window |
| An output that acts | `outputs.range`, `safe`, `slew_per_s`, its side source's `side_step`, the tick length | the ACT section (`bundle.md`, 18): the range and safe value as stated, the slew a tick, the side step rounded (0 without a side source); the reader starts empty and teaching (16l) |
| A reader's bundle, per output | `outputs.classes`, the rebase shift, how the reader learns, the feedback that corrects the output, the tick length; from the project: the nodes it hears and the step a correction takes | an empty readout over the nodes' units (one group per node, in the order given), learning from corrections on its mistakes: refused while the output has no feedback; natural where its device keeps bytes (a refit from kept statistics, no step), refused when its statistics do not fit them; the heartbeat period from the tick; the task, the output's place among the outputs, from 1 (`build.reader_parts`) |
| A device's health | `health.commissioning_s`, the tick length; from the project: the input each node it hosts reads | the day, 86,400 s in ticks (a simulation may shorten it); the nights of commissioning, ⌈commissioning_s ÷ 86,400⌉, at least 1 (a shortened day keeps their number); the nodes of one device only (`arithmetic.md`, 16g; `derive.day_ticks`, `derive.commissioning_nights`, `build.health_settings`) |
| Ids | the devices, `[[nodes]]` and `[[outputs]]`, in the file's order | from 1, for each device: the device, then its nodes in the order of `[[nodes]]`, then a reader per output it decides in the order of `[[outputs]]`; refused beyond 254 (`project.assign_ids`) |
| The nodes a reader hears | its device's nodes, its reader type | the nodes its type's `hears` names, one group each in that order; by default every node on its device, in ascending sender id (`project.build_project`) |
| A node's input bytes | the node type's `sample`, `inputs.range` | the sample of every reading in the range, each a whole number 0 to 255, as a table; the node's experience and stuck rest range are sampled through it (`project.sample_table`) |
| A node's bundle, per input | the input's stated keys, the tick length, `needs.reaction_s`; from the project: the front, its encoding of a reading into the front's input bytes, and its recorded experience | codes and calibration fitted on the experience, the stuck rule and rest range above, the heartbeat period from the tick, the alarm's window and hold from the reaction time and the rate the node sends at on its experience (or an alarm the builder chooses knowingly); the readers decide (`build.node_parts`) |
| Front time constants and jitter count | `needs.reaction_s`, tick, device `bytes` and `tick_share` | for a leaky bank, the slowest capped at the reaction window and no jitter (decisions 54 and 55; `n3.plugins.leaky_bank.derived_taus`), when the node type states none; other fronts open (`defaults.md`, Deriving settings) |
| Encoding sampler | `inputs.range`, the recorded experience | open (decision 53): candidate encodings scored on the experience within the budget; today stated in the node type `sample()` |
| Corrections step | told learning kind (`kept_bytes`), `feedback.per_day` | open (decision 53): natural default; step derived only for the corrections fallback; today stated in `outputs.step` |
| Rebase time | whether the output decides or acts, the world rate on the experience | open (decision 53): 0 or the shift from `rebase_s`, behind the gate where the output acts; today stated in `outputs.rebase_s` |
| Heard set | device `bytes`, node units, relevance on the experience | open (decision 53): all nodes by default today (`project.build_project`); pruning by scored relevance awaits the 03 stage 2 job |

## A device's limits

n³ holds a device in fixed memory, with no heap: its parts' states sit in arrays sized when the firmware compiles
(decision 62). `n3 build` writes, beside each device's bundle `<device>.n3b`, a header `<device>.limits.h` sizing
them to exactly what that bundle holds; each value at least 1, since C has no empty arrays:

| Constant | The device's |
| --- | --- |
| `N3_DEVICE_MAX_NODES` | nodes |
| `N3_DEVICE_MAX_READERS` | readers |
| `N3_DEVICE_MAX_NATURAL` | natural readers (statistics kept) |
| `N3_DEVICE_SCRATCH` | the largest scratch one of its nodes needs, in bytes |
| `N3_MAX_HEALTH_NODES` | nodes health scores: all of them, none without health |
| `N3_MAX_COMMISSIONING` | nights of commissioning |
| `N3_DEVICE_MAX_NAMES` | the most of its inputs, outputs or feedback sources |

A firmware compiles n³ with it by naming it: `-DN3_LIMITS='"board.limits.h"'`. Every file that includes `n3.h` must
see the same header, since a device's layout follows it: n³'s CMake library (ESP-IDF's component included) takes the
header's absolute path (`-DN3_LIMITS=<path>`) and passes it to whatever links it. A file that saw other limits still
cannot corrupt a device: `n3_device_open` passes the sizes its caller compiled the device and the kept bytes at, and a
device whose sizes are not the runtime's is refused (`N3_ERR_UNSUPPORTED`) before one byte of either is written.
Unnamed, n³'s defaults stand (4 nodes,
4 readers, 2 natural readers, 4096 bytes of scratch, 4 nodes for health, 32 nights, 16 names). The values are read
from the device the runtime opens from the bundle, so they are what it holds, not an estimate.

The limits are upper limits. A bundle beyond those its firmware was compiled with is refused when it opens
(`N3_ERR_UNSUPPORTED`), so a firmware that flashes its bundle apart from itself is rebuilt when the bundle grows. They
change how much memory a device holds, never what it computes: every vector is the same at any limits that hold its
bundle (the C tests run at the defaults and at the host library's limits). The kept bytes (`arithmetic.md`, 16i)
are laid out by `N3_DEVICE_MAX_NATURAL`, so a device takes back only those a device of the same limits left, as a
second unit of one project does; the readers' saved bytes and the days (16i, 16k) are formats, and move between any.

The build measures the memory n³ takes at these limits: the device's state, a tick's report and, with natural
readers, their statistics and refit work, as the host's C compiler lays them out (a 32-bit target's, with smaller
pointers and sizes, is about the same or smaller). It refuses the project, writing nothing, when that is more than the
device's `bytes`; `kept_bytes` is checked against the readers' statistics as before. The host's own library holds
room for any device a bundle can describe (13 parts, 16 names, 255 nights), so the Python side runs every project.

Still fixed in n³: what the formats fix (13 parts a device, ids to 254, names of 31 bytes, a heartbeat per 250-byte
frame) and the limits of one part (a node's units, a reader's features and classes, health's units), not yet
derived from the bundle. A device laid out at run time in memory the firmware gives it, one firmware for any bundle
that fits a budget in bytes, is the later step (decision 62).

## Node types

A node type is a Python class (decision 47; `docs/architecture.md`, 14.3) that inherits `n3.v1.NodeV1`, in any module
of the project. It runs while the project is built, never on a device. n³ creates one object per instance, with the
instance's `args`, and reads:

| Member | Required | What it gives |
| --- | --- | --- |
| `reads` | yes, a class attribute | `Reading(kind, range)`: the input it accepts, equal to its instance's input's `kind` and `range` |
| `sample(reading)` | yes | the front's input byte for one reading, a whole number 0 to 255 |
| `front(build)` | yes | a `FrontV1`: the front and its parameters |
| `experience(build)` | no | the readings it is fitted on, a sequence of whole numbers within the range; by default the input's recording (`build.recording()`) |

`build` (`n3.v1.Build`) offers what a type may depend on: `tick_s`, the instance's `input` and `recording()`. A front
is a `FrontV1`: a graph of n³'s operations, traced by `FrontV1.make` (`spec/ops.md`); the leaky bank's is
`n3.plugins.leaky_bank.LeakyBank(time_constants_s, jitter_s, tick_s)`. There is no list of fronts to offer
(decision 52 removed the `plugins` key): a node type's front is the front, and a front a type makes by a plug-in of
its own (`FrontV1.make`) needs a runtime that offers it, refused at bundle open.

## Reader types

A reader type is a Python class (decision 48; `docs/architecture.md`, 14.3b) that inherits `n3.v1.ReaderV1`, in any
module of the project, named by an output's `reader`. It runs while the project is built, never on a device, and
configures a reader whose rule the runtimes have (`arithmetic.md`, 16e and 16f). Every member is optional; `ReaderV1`
itself is n³'s standard reader.

| Member | What it gives | By default |
| --- | --- | --- |
| `hears(build)` | the names of the nodes it reads, among its device's, each once, at least one | `build.nodes`: every node on its device, in ascending sender id |
| `learning(build)` | `Natural(rebase_s)` or `Corrections(step, rebase_s)`: refused when the output has no feedback, a natural reader whose statistics do not fit its device's `kept_bytes`, a step outside 0 < step ≤ 1 | `build.standard_learning()`: natural with kept bytes, corrections with `outputs.step` without (decision 36), rebased by `outputs.rebase_s` |
| `readout(build)` | `(weights, bias)`: int8 features × classes and int32 per class, its readout before any feedback | empty |

`build` (`n3.v1.ReaderBuild`) offers `tick_s`, the output's `name` and `classes`, its device's `nodes` by name, each
node's `units`, and `standard_learning()`. A reader's rebase shift comes from `rebase_s` as `outputs.rebase_s` does.
For an output that acts, a reader type chooses only the nodes it hears (`hears`): its reader is n³'s reader that acts
(`arithmetic.md`, 16l; decision 65), built from the output's keys.

## Planned: the rest of the project's boundary

Decision 31: a project states its boundary and n³ builds the inside: the nodes (fronts from their node types), a
reader per output, the links, health and the membership; a project may design node types (above), and n³ derives
the rest of each node, gives the parts their ids and wires them. Read today
and not yet used to build anything: `health.report` and the devices' budgets other than `kept_bytes`. Still to come,
each with the part of n³ that uses it:

- the derivation of the representation and learning settings from stated needs (decision 53): front time constants and jitter, the encoding sampler, the corrections step, the rebase time and the heard set; each formula waits on the serial-experiments 03 stage 2 job, and until then the project still states them explicitly;
- the input kinds a plug-in can serve, and refusing an input that no node type reads (`front.md`, 7);
- outputs that are values given on a period by an output that does not act (an output that acts gives its value
  every tick: `outputs.acts`, decision 65);
- feedback sources of a third kind, a reset: "forget what I taught you about this output" — the reset itself is
  specified in `arithmetic.md` 16e and 16f (decisions 45 and 52), with `feedback.per_day` its weight; what remains
  is naming its source in the file, for the device to call it;
- refusing a device whose budget cannot hold one node and its reader, once fronts and readers declare their sizes;
- what `feedback.per_day` sets;
- `health.mute`, `day` or `night` (decision 41): when a dead sensor is muted; unstated, n³ derives it from the
  device's budget of operations. Until a job settles the within-day window's rule on published codes, a device mutes
  at night (`arithmetic.md`, 16g), whatever is stated.

The boundary as a whole, for one board (the keys above; the project's own keys left out):

```toml
[[inputs]]
name = "light"
kind = "photoresistor"
range = [0, 4095]

[[outputs]]
name = "led-1"
classes = ["off", "on"]
rebase_s = 0                      # on when dark: the light's level itself is what it answers

[[outputs]]
name = "led-2"
classes = ["off", "on"]
rebase_s = 0

[[feedback]]
output = "led-1"
from = "button-1"                 # a press: "this decision was wrong"
per_day = 3                       # a few a day; never a promise

[[feedback]]
output = "led-2"
from = "button-2"
per_day = 3

[health]
report = "usb-log"
commissioning_s = 604800          # the first week after installation

[[devices]]
name = "board-a"
inputs = ["light"]
outputs = ["led-1", "led-2"]
bytes = 65536
tick_share = 0.2
kept_bytes = 131072               # 0: the readers learn from corrections alone
```

## Example

The first project's file, abridged (light-habit `deployment.toml`):

```toml
project = "light-habit"
format = 0

[board]
target = "esp32s3"
tick_ms = 100               # n³'s default tick: a press shows on its LED within 100 ms

[needs]
# reaction_s: to state

[[inputs]]
name = "light"
kind = "photoresistor"
range = [0, 4095]
rest = [0, 5]               # the soak's night read a constant 0 for up to 40 minutes
stuck_after_s = 300         # serial-experiments lift-your-skinny-fingers, stage 1

[[outputs]]
name = "led-1"
classes = ["off", "on"]
rebase_s = 0                # on when dark: the light's level itself is what it answers

[[feedback]]
output = "led-1"
from = "button-1"           # its pin is the firmware's, not n³'s
# per_day: to state

# led-2 and button-2: the same

[[devices]]
name = "smart-lights"
inputs = ["light"]
outputs = ["led-1", "led-2"]
kept_bytes = 0              # corrections on mistakes alone

[resolver]                  # the project's own table: n³ leaves it alone
checkpoint_after_s = 172800
```
