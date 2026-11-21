# n³ deployment file (format 0, draft)

Status: draft 0 (21 Nov 2026), written with the first project (`light-habit`). **Maturity**: experimental (pre-alpha,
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
| `inputs.kind` | text, required | what it is (`photoresistor`, `camera`, ...) | provenance; choosing a node type |
| `inputs.range` | [low, high], whole numbers, required | the raw readings it gives | checking the values below |
| `inputs.rest` | [low, high] within `range` | readings at which the sensor rests and may stay constant while healthy (a photoresistor in the dark) | the stuck rule (`arithmetic.md` 12b) |
| `inputs.stuck_after_s` | number > 0 | how long a constant reading, outside `rest`, means the sensor is stuck | the stuck rule |
| `[resolver]` | table | reserved for n³ (the resolver's learning, experimental); not read yet | |
| `[[nodes]]`, `[[resolvers]]`, `[device]` | tables | reserved for n³: the project's nodes, resolvers and device (below); not read yet | |

## Derived settings

| Setting | From | Rule |
| --- | --- | --- |
| Tick length | `board.tick_ms` | as stated; refused when `worst_tick_ms` is larger |
| Alarm window and hold | `needs.reaction_s`, the event rate measured on site | `defaults.md`, "Deriving settings" (`derive.alarm_for_deployment`) |
| Stuck ticks, rest range | `inputs.stuck_after_s`, `inputs.rest`, the tick length, the node's encoding of the sensor's readings | ticks = ⌈stuck_after_s ÷ tick length⌉ (at least 1, at most 65,535): never sooner than stated; rest mapped into the node's input bytes (`derive.stuck_for_input`) |

## Planned: the project's nodes, resolvers and device

Not read yet: to be specified with the first node a project designs (light-habit's light node, `docs/ROADMAP.md`,
Now, 1). Decision 23: the project designs its node architectures and its device configuration, within what n³
allows, and n³'s tools check them and build the bundles. A sketch of what it is to carry:

```toml
[[nodes]]
name = "light"
type = "scalar-series"            # a node type n³ offers; n³ refuses one it does not
input = "light"                   # an [[inputs]] name
architecture = "nodes/light.toml" # the project's file: input window and encoding, layers of kinds n³ supports;
                                  # trained by the project's own scripts with n³'s Python package

[[resolvers]]
name = "led-1"
task = 1
listens_to = ["light"]            # node names: relations the protocol can carry
corrections = "button-1"          # where its feedback comes from (the resolver's learning, experimental)

[device]
hosts = ["light", "led-1", "led-2"]   # checked against the board's RAM and the tick's budget
```

What n³'s tools are to refuse: a node type, layer kind or relation the spec does not have; a node or device beyond
the board's limits (`N3_MAX_*`, RAM, the measured tick); names that do not resolve.

## Example

The first project's file, abridged (light-habit `deployment.toml`):

```toml
project = "light-habit"
format = 0

[board]
target = "esp32s3"
# tick_ms, worst_tick_ms: to measure with this project's bundles

[needs]
# reaction_s: to state

[[inputs]]
name = "light"
kind = "photoresistor"
gpio = 8                    # the project's own key: n³ leaves it alone
range = [0, 4095]
rest = [0, 5]               # the soak's night read a constant 0 for up to 40 minutes
stuck_after_s = 300         # serial-experiments lift-your-skinny-fingers, stage 1
```
