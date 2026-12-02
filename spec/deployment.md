# n³ deployment file (format 0, draft)

Status: draft 0 (21 Nov 2026; the rest of the boundary 29 Nov 2026), written with the first project (`light-habit`). **Maturity**: experimental (pre-alpha,
`bundle.md`): it may change with the next project, without a version bump (decision 19).

A project states what it needs in one file, `deployment.toml`, in its own repository; n³'s tools derive the
project's settings and bundles from it (`python/n3/deployment.py`, `python/n3/derive.py`). n³ owns the rules and
their parameters; the project owns the values (decision 21). The device never reads this file: it gets the results,
in its bundles.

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
| `inputs.kind` | text, required | what it is (`photoresistor`, `camera`, ...) | provenance; which plug-ins can serve it |
| `inputs.range` | [low, high], whole numbers, required | the raw readings it gives | checking the values below |
| `inputs.rest` | [low, high] within `range` | readings at which the sensor rests and may stay constant while healthy (a photoresistor in the dark) | the stuck rule (`arithmetic.md` 12b) |
| `inputs.stuck_after_s` | number > 0 | how long a constant reading, outside `rest`, means the sensor is stuck | the stuck rule |
| `plugins` | list of plug-in names (`front.md`, 1), unique | the fronts n³ may build nodes from, a project's own among them | the candidates (`derive.check_plugins`: refused when the runtime offers no version of one) |
| `[[outputs]]` | table per output | the decisions the project wants | a reader per output |
| `outputs.name` | text, required, unique | the name n³ hands the decision to the project under | finding it |
| `outputs.classes` | list of 2 to 255 texts, required, unique | the decisions it can take | the reader's classes, in this order |
| `outputs.rebase_s` | number ≥ 0 | about how long a level must last for the reader to take it as the new usual: slower changes are taken away, faster ones read; 0 when the level itself is what the output answers (not rebased) | the reader's rebase shift (`arithmetic.md`, 16e) |
| `[[feedback]]` | table per source of corrections | what corrects which output | how its reader learns |
| `feedback.output` | text, required: a stated output | the output it corrects | |
| `feedback.from` | text, required | the name n³ receives the corrections from the project under (a button) | |
| `feedback.per_day` | number > 0 | about how many corrections a day are expected; never a promise | how the reader learns (not derived yet) |
| `health.report` | text | the name n³ hands the health report to the project under | the report (`arithmetic.md`, 16g; its place on the wire not yet specified) |
| `health.commissioning_s` | number > 0 | for how long after installation the sensors are known to be good | the nights of commissioning that set each node's baseline, against which the report measures severity (`arithmetic.md`, 16g; not derived yet) |
| `[[devices]]` | table per device | which board senses and decides what, within what budget | where nodes and readers run |
| `devices.name` | text, required, unique | the device's name | finding it |
| `devices.inputs`, `devices.outputs` | lists of stated inputs and outputs | what this device senses and decides | where nodes and readers run |
| `devices.bytes` | whole number > 0 | memory for n³ on this device: nodes, readers, shadows | how many nodes fit (not derived yet) |
| `devices.tick_share` | number, 0 < share ≤ 1 | the share of each tick n³ may use | which candidates fit (not derived yet) |
| `devices.kept_bytes` | whole number ≥ 0 | what n³ may keep across nights (flash): its readers' statistics | how its readers learn (decision 36): natural with some, corrections alone with 0; a natural reader whose statistics do not fit is refused |

**Refused**, besides a key stated with the wrong type or out of range: a name stated twice among inputs, outputs or
devices; an output while no input is stated (nothing could serve it); feedback for an output that is not stated; a
device's input or output that is not stated; an input or an output on two devices, or, once devices are stated, on
none. A plug-in the runtime does not offer is refused by `derive.check_plugins`, which needs the runtime's registry.

## Derived settings

| Setting | From | Rule |
| --- | --- | --- |
| Tick length | `board.tick_ms` | as stated; refused when `worst_tick_ms` is larger |
| Alarm window and hold | `needs.reaction_s`, the event rate measured on site | `defaults.md`, "Deriving settings" (`derive.alarm_for_deployment`) |
| Stuck ticks, rest range | `inputs.stuck_after_s`, `inputs.rest`, the tick length, the node's encoding of the sensor's readings | ticks = ⌈stuck_after_s ÷ tick length⌉ (at least 1, at most 65,535): never sooner than stated; rest mapped into the node's input bytes (`derive.stuck_for_input`) |
| How an output's reader learns | the `kept_bytes` of the device that decides it | natural when it is more than 0 (`arithmetic.md`, 16f: per class a count and the sum and gram of its rows, `build.natural_bytes`), corrections on mistakes alone at 0 (decision 36; `derive.reader_learning`) |
| An output's rebase shift | `outputs.rebase_s`, the tick length | r = round(log2(rebase_s ÷ tick length)), so that the running statistics' time constant, 2^r ticks, is about rebase_s; refused unless 1 ≤ r ≤ 16 (`bundle.md`, 15); 0 when rebase_s is 0 (`derive.rebase_shift`) |
| A reader's bundle, per output | `outputs.classes`, the rebase shift, how the reader learns, the feedback that corrects the output, the tick length; from the project: the nodes it hears and the step a correction takes | an empty readout over the nodes' units (one group per node, in the order given), learning from corrections on its mistakes: refused while the output has no feedback; natural where its device keeps bytes (a refit from kept statistics, no step), refused when its statistics do not fit them; the heartbeat period from the tick; the task, the output's place among the outputs, from 1 (`build.reader_parts`) |
| A device's health | `health.commissioning_s`, the tick length; from the project: the input each node it hosts reads | the day, 86,400 s in ticks (a simulation may shorten it); the nights of commissioning, ⌈commissioning_s ÷ 86,400⌉, at least 1 (a shortened day keeps their number); the nodes of one device only (`arithmetic.md`, 16g; `derive.day_ticks`, `derive.commissioning_nights`, `build.health_settings`) |
| A node's bundle, per input | the input's stated keys, the tick length, `needs.reaction_s`; from the project: the front, its encoding of a reading into the front's input bytes, and its recorded experience | codes and calibration fitted on the experience, the stuck rule and rest range above, the heartbeat period from the tick, the alarm's window and hold from the reaction time and the rate the node sends at on its experience (or an alarm the builder chooses knowingly); no head, the readers decide (`bundle.md`, 5; `build.node_parts`) |

## Planned: the rest of the project's boundary

Decision 31: a project states its boundary and n³ builds the inside: the nodes (fronts from the plug-ins offered), a
reader per output, the links, health and the membership; a project does not design, wire or train nodes. Read today
and not yet used to build anything: `feedback.per_day`, `health.report`, the devices' budgets other than `kept_bytes`, and the plug-ins (above). Still to come, each with
the part of n³ that uses it:

- the input kinds a plug-in can serve, and refusing an input that no offered plug-in takes (`front.md`, 7);
- outputs that are values or come on a period, not only classes decided on change, and outputs that act (their
  action changes what their own nodes sense next): that they act, their range, and feedback sources of a second kind,
  which say only which way the output erred (decisions 39 and 40);
- feedback sources of a third kind, a reset: "forget what I taught you about this output" (decision 45), and what
  `feedback.per_day` sets for it, the weight a class's past keeps after a reset;
- refusing a device whose budget cannot hold one node and its reader, once fronts and readers declare their sizes;
- what `feedback.per_day` sets;
- `health.mute`, `day` or `night` (decision 41): when a dead sensor is muted; unstated, n³ derives it from the
  device's budget of operations. Until a job settles the within-day window's rule on published codes, a device mutes
  at night (`arithmetic.md`, 16g), whatever is stated.

The boundary as a whole, for one board (the keys above; the project's own keys left out):

```toml
plugins = ["leaky-bank"]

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
plugins = ["leaky-bank"]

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
