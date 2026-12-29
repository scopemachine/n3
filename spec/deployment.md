# n³ deployment file (format 0, draft)

Status: draft 0 (21 Nov 2026; the rest of the boundary 29 Nov 2026), written with the first project (`light-habit`). **Maturity**: experimental (pre-alpha,
`bundle.md`): it may change with the next project, without a version bump (decision 19).

A project states what it needs in one file, the deployment file (`n3.toml` by convention), in its own repository; n³'s
tools derive the project's settings and bundles from it (`python/n3e/deployment.py`, `python/n3e/derive.py`). n³ owns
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
- **`format` is the file's version** (decision 74): 0 while pre-alpha, changed in place (decision 19); 1 at the
  release; a later version that adds a key raises it. A builder refuses a file whose format is newer than its own,
  naming both, so that no key it does not know is ignored in silence.

## Keys

| Key | Type | Meaning | Used for |
| --- | --- | --- | --- |
| `project` | text, required | the project's name | provenance |
| `format` | whole number, required: 0 | the file's version (above, "Rules") | refusing a file newer than the builder |
| `needs.reaction_s` | number > 0 | how long a sustained change, or a recovery, may take to be confirmed | the alarm's window and hold (`defaults.md`, "Deriving settings") |
| `[[inputs]]` | table per input | what the device senses | |
| `inputs.name` | text, required, unique | the input's name | finding it |
| `inputs.kind` | text, required | what it is (`photoresistor`, `camera`, ...) | provenance; an intake that takes it must match its kind and range |
| `inputs.shape` | [height, width, channels], whole numbers 1 to 65,535 | a frame input: it gives that many bytes, each 0 to 255, every tick (a camera of 28 × 28 pixels in colour: [28, 28, 3]); not stated, the input gives readings (decision 71) | the DEVICE section's input table (`bundle.md`, 17); an intake that takes it states the same shape |
| `inputs.range` | [low, high], whole numbers; required for an input of readings, refused for a frame input | the raw readings it gives | checking the values below |
| `inputs.rest` | [low, high] within `range`, or within 0 to 255 for a frame input | readings at which the sensor rests and may stay constant while healthy (a photoresistor in the dark) | the stuck rule (`arithmetic.md` 12b) |
| `inputs.stuck_after_s` | number > 0 | how long a constant reading, outside `rest`, means the sensor is stuck | the stuck rule |
| `inputs.every_ms` *(experimental)* | number > 0, a whole number of ticks, 1 to 256 of them; every tick when not stated | how often it has something new to say: a camera at 25 pictures a second, 40; a thermometer that takes two seconds to measure, 2000. The device asks it then, and not between | the input's looks, and all its views count in ticks (`arithmetic.md`, 16j) |
| `inputs.recording` | text: a path, from the file's folder | readings recorded on this sensor, one for each time it is looked at: one whole number within `range` per line, empty lines and lines starting with `#` skipped; for a frame input, its frames as raw bytes, each height × width × channels in the input's order, back to back | what the views that read it are fitted on, unless their type says otherwise |
| `[[outputs]]` | table per output | the decisions the project wants | a reader per output |
| `outputs.name` | text, required, unique | the name n³ hands the decision to the project under | finding it |
| `outputs.classes` | list of 2 to 255 texts, unique; required for an output that decides | the decisions it can take | the reader's classes, in this order |
| `outputs.acts` | true or false; false when not stated | whether the output acts: its action changes what its own views sense next, as a robot's steering does (decision 65) | a reader that acts (`arithmetic.md`, 16l) |
| `outputs.range` | [low, high], whole numbers within ±32,767, low < high; required for an output that acts | the values it gives, in the output's own unit | the ACT section's range |
| `outputs.safe` | whole number within `range`; required for an output that acts | the value it gives before it is taught and whenever it hears nothing usable (a turn of 0, motors stopped) | the ACT section's safe value |
| `outputs.slew_per_s` | number > 0 | the most the value may move in a second; not stated, no limit | the ACT section's slew, ⌊slew_per_s × tick length⌋ a tick, at least 1 |
| `outputs.rebase_s` | number ≥ 0 | about how long a level must last for the reader to take it as the new usual: slower changes are taken away, faster ones read; 0 when the level itself is what the output answers (not rebased). For an output that acts, more than 0: the gate's window, about how long the world must have moved before the reader rebases (a simulated robot: a lap) | the reader's rebase shift (`arithmetic.md`, 16e and 16l) |
| `outputs.learns` *(experimental)* | "examples" or "steps"; when not stated, examples where its device keeps bytes and steps where it keeps none; for an output that decides | how it learns from presses (below, "Examples or steps") | the kind of its reader (`arithmetic.md`, 16e and 16f) |
| `outputs.step` | number, 0 < step ≤ 1; required for an output that acts, and refused for one that decides, whose reader sizes its steps itself (`arithmetic.md`, 16e) | the share of its error a target removes at once (a simulated robot: 0.5) | the reader's step, round(step × 256) in 1/256, at least 1 (`arithmetic.md`, 16l) |
| `outputs.confirm_step` | number, 0 ≤ confirm_step ≤ 1; 0 when not stated | the share of the error a press removes when the decision already was the class it names, for a reader that learns by steps; 0: such a press changes nothing | the reader's confirm step, round(confirm_step × 256) in 1/256, at least 1 when not 0 (`arithmetic.md`, 16e); refused on a reader of examples (decision 64) |
| `outputs.reader` | text: a type's file (below, "Naming a type"), `readers/reflexes` | the output's reader type (below, "Reader types"); n³'s standard reader when not stated | building its reader |
| `outputs.reader_args` | table | the arguments the reader type takes, by name | building its reader |
| `[[feedback]]` | table per source of corrections | what corrects which output | how its reader learns |
| `feedback.output` | text, required: a stated output | the output it corrects | |
| `feedback.from` | text, required | the name n³ receives the corrections from the project under (a button) | |
| `feedback.kind` | `press`, `target` or `side`; `press` when not stated | what the source gives: a press, to an output that decides; a target ("the value should be this now", a person driving or taking the wheel) or a side ("it erred high" or "low", from the device's own sensors, as a line sensor's side), to an output that acts (decision 65) | the DEVICE section's feedback kind (`arithmetic.md`, 16h and 16l) |
| `feedback.side_step` | number > 0, in the output's unit; required for a side source | how far a side moves the output on its recent inputs (a simulated robot: a twentieth of its range) | the ACT section's side step, rounded, at least 1 |
| `feedback.class` | text: one of its output's classes | what a press from this source says: "it should be this class now"; not stated, a press says "wrong", which names the other class of an output of two | the correction a press makes (`arithmetic.md`, 16h) |
| `feedback.delay_s` *(experimental)* | number ≥ 0; 0 when not stated | the longest a press comes after what it is about (a person speaks about a second after a touch or a clap: 2). It is then about what stood out most in that time. For things that are brief: where a condition lasts, as the dusk does, leave it out | how far back a press reaches, and what the reader keeps for it (`arithmetic.md`, 16e) |
| `feedback.weight` *(experimental)* | whole number, 1 to 1,023, in units of reward; required for a press on an output with a reward, refused elsewhere | how much what this source says counts against what is felt. Less than what it may go against: what is felt wins in time. More: the word holds until it is unsaid, also once it is wrong | the most that what was said comes to lead by at its moment (`arithmetic.md`, 16n) |
| `[[rewards]]` *(experimental)* | table per reward | what the device feels about an output, good or bad, late and about nothing in particular: which way one that acts erred (`critics/reward.md`), or what each class of one that decides is worth (`arithmetic.md`, 16n) | how that output learns without a person |
| `rewards.name` | text, required, unique | the name the firmware gives it by (`n3_device_reward`) | finding it |
| `rewards.output` | text, required: a stated output, with no other reward | the output it is about. For one that decides, state `name`, `output` and `delay_s` alone | |
| `rewards.side_step` | number > 0, in the output's unit, required for an output that acts | how far one verdict moves the output on its recent inputs; the same as its side source's, when it has one | the ACT section's side step, rounded, at least 1 |
| `rewards.acts` | list of 1 to 255 texts, unique over the device's rewards, required for an output that acts | what the device does that it may come to feel ("ate", "near"), by the names the firmware tells them by (`n3_device_did`) | its critic's acts, in this order |
| `rewards.reads` | list of the device's inputs of readings, each once, of a range within ±(2^21 − 1); none when not stated | what tells how things stand, and so what is coming | its critic's readings, in this order |
| `rewards.delay_s` | number ≥ 0; above 0 and required for an output that decides | the longest it is felt after the act; for an output that decides, the time over which a choice is judged by all that is felt: long enough for its consequences to come, and shorter than the usual time from one moment to the next. With more than 8 choices in it only some are judged, and it learns more slowly | the horizon of n³'s critic (`critics/reward.md`, 3), which needs it; the window (`arithmetic.md`, 16n) |
| `rewards.changes` | table: per act, the list of the readings of `reads` that it changes itself, `[]` for none | what is no news about the world, since the device did it (what was eaten smells no more); not stated, n³'s critic learns it | the own effect (`critics/reward.md`, 3) |
| `rewards.critic` | text: a type's file (below, "Naming a type"), `critics/bumps` | what judges it (below, "Critics"); n³'s own critic when not stated | building it |
| `rewards.critic_args` | table | the arguments a project's critic takes, by name | building it |
| `health.mute` | `"night"` or `"day"` | whether the device mutes a dead sensor, and when: at night, or also within the day on two windows in a row; not stated, health reports and mutes nothing (decision 70). Under an output that acts, state it where faults last: the night mute comes after the fault's day, and costs if the sensor is well again by then (decision 70) | the mute (`arithmetic.md`, 16g; `bundle.md` 17); `day` doubles health's memory per view |
| `health.commissioning_s` | number > 0 | for how long after installation the sensors are known to be good | the nights of commissioning that set each view's baseline, against which the report measures severity (`arithmetic.md`, 16g; not derived yet) |
| `[[devices]]` | table per device | which board senses and decides what, within what budget | where views and readers run |
| `devices.name` | text, required, unique | the device's name | finding it |
| `devices.inputs`, `devices.outputs` | lists of stated inputs and outputs | what this device senses and decides | where views and readers run |
| `devices.tick_ms` | number > 0 | the device's tick length, chosen from the measured worst case with a margin (`arithmetic.md` 16d). Devices of one project may tick at different lengths | every setting counted in ticks, each in the ticks of the device it runs on |
| `devices.worst_tick_ms` | number > 0 | the worst-case tick measured on the board with the project's bundles (the `bench` firmware) | checking that `tick_ms` holds it |
| `devices.bytes` | whole number > 0 | the block n³ gets on this device: its parts' states, statistics and scratch | refused when what the device's bundle needs is more (below, "A device's block") |
| `devices.kept_bytes` | whole number ≥ 0 | what the firmware keeps for n³ across restarts (flash): a local snapshot (`arithmetic.md`, 16i) | how its readers learn (decision 36): from examples with some, by steps with 0; a device whose largest local snapshot does not fit is refused; with 0 the build checks none, and what the firmware keeps (the readout of a reader of steps, the days) is its own |
| `[[views]]` | table per view | the views n³ builds, each an instance of an intake (below, "Intakes") | the device's views |
| `views.name` | text, required, unique among views, outputs and devices | the view's name, and its bundle's | finding it |
| `views.intake` | text, required: an intake's file (below, "Naming a type"), `intakes/light` | how the view reads its input | building the view |
| `views.input` | text, required: a stated input | what the view reads; the view runs on that input's device | building and placing the view |
| `views.intake_args` | table | the arguments the intake takes, by name | building the view |

**Refused**, besides a key stated with the wrong type or out of range: a name stated twice among inputs, outputs or
devices; an output while no input is stated (nothing could serve it); feedback for an output that is not stated, or
naming a class its output does not have, or with no class for an output of more than two classes; an output that
acts without `range`, `safe` or a `rebase_s` above 0, or with `classes` or `confirm_step`; `range`, `safe` or
`slew_per_s` on an output that decides; a press on an output that acts, a target or a side on one that decides; a
side without `side_step`, two sides for one output, or `class` or `delay_s` on a target or a side; a reward for an output that is not
stated, a second one for an output, one for an output that decides with any key but `name`, `output` and `delay_s`, or whose output states `rebase_s` above 0,
a `confirm_step` or `learns = "examples"`, a press on such an output without `weight`, `weight` on any other, one whose `side_step` is not its output's side source's, one that reads
a frame, another device's input or a range too wide, an act stated twice, `changes` that leaves an act out or names what the
reward does not read, or `critic_args` without a `critic`; an output that acts
on a device that keeps no bytes for its rows (16l keeps them, decision 65); a
device's input or output that is not stated; an input or an output on two devices, or, once devices are stated, on
none. A view whose front runs a core the runtime was not built with is refused when its bundle is opened
(`front.md`, 4). A view's name stated twice, or also an output's or a device's; a view on an input that is not
stated; a type that names no file. When a project is built (`n3e.project`): a file that is not there, or holds no
intake (no reader type), or several and no class named; an instance whose intake does not take its input's kind and
range; a sample outside 0 to 255.

## Naming a type

A type is named by its file: the path from the deployment file's folder, with `/` between the names and no `.py`
(`intakes/light`). The file holds one class of the kind; when it holds several, the class follows (`intakes/light:Quick`);
one whose name starts with `_` does not count. `module:Class` (`intakes.light:Quick`) is read as well. Which folders a
project has, and what they are called, is the project's choice. A place that starts with `n3/` is n³'s own
(`n3/intakes/leaky_bank`), whatever the project's folder holds.

## Derived settings

| Setting | From | Rule |
| --- | --- | --- |
| Tick length, per device | `devices.tick_ms` | as stated; refused when `worst_tick_ms` is larger. What is counted for an input or an output is counted in the ticks of the device that senses or decides it |
| An input's looks | `inputs.every_ms`, the tick length | one tick in k = every_ms ÷ tick_ms, refused when that is not a whole number, or beyond 256 (`derive.look_ticks`). **What is counted in ticks and is a view's is counted in its input's looks**, k ticks long: its stuck ticks, its alarm's window and hold, the `tick_s`, `shift_for` and `fades` of its intake. Health is refused for an input looked at fewer than 502 times a day (16g) |
| Alarm window and hold | `needs.reaction_s`, the event rate measured on site | `defaults.md`, "Deriving settings" (`derive.alarm_for_deployment`) |
| Stuck ticks, rest range | `inputs.stuck_after_s`, `inputs.rest`, the tick length, the view's encoding of the sensor's readings | ticks = ⌈stuck_after_s ÷ tick length⌉ (at least 1, at most 65,535): never sooner than stated; rest mapped into the view's input bytes (`derive.stuck_for_input`) |
| How an output's reader learns | `outputs.acts`, `outputs.learns`, the `kept_bytes` of the device that decides it | an output that acts: a reader that acts, its rows in the kept bytes (`arithmetic.md`, 16l: a count and the sums of its rows, their gram and their products with the target), refused when they do not fit; an output that decides: as `outputs.learns` states, and when it states nothing, from examples when they are more than 0 (16f: per class a count and the sum and gram of its rows), by steps at 0 (decision 36; `derive.reader_learning`). `n3 derive` says which, and that `outputs.learns` chooses when it was not stated |
| An output's rebase shift | `outputs.rebase_s`, the tick length | r = round(log2(rebase_s ÷ tick length)), so that the running statistics' time constant, 2^r ticks, is about rebase_s; refused unless 1 ≤ r ≤ 16 (`bundle.md`, 15); 0 when rebase_s is 0 (`derive.rebase_shift`); for an output that acts, the gate's window |
| How far back a press reaches | `feedback.delay_s`, the tick length | ⌈delay_s ÷ tick length⌉ ticks, refused beyond 255; its output's reader keeps the most its sources reach (`arithmetic.md`, 16e: per tick, two bytes a feature and eight more) (`derive.late_ticks`) |
| An output that acts | `outputs.range`, `safe`, `slew_per_s`, the `side_step` of its side source or its reward, the tick length | the ACT section (`bundle.md`, 18): the range and safe value as stated, the slew a tick, the side step rounded (0 with neither); the reader starts empty and teaching (16l) |
| A reward's window, for an output that decides | `rewards.delay_s`, the tick length | ⌈delay_s ÷ tick length⌉ ticks, refused beyond 65,536; its reader learns by steps whatever its device keeps, and needs no feedback source (`arithmetic.md`, 16n) |
| A reward's critic, n³'s own | `rewards.delay_s`, `reads`, `acts`, `changes`, the tick length | the horizon, the smallest power of two at least twice the longest delay in ticks, and the own effect (`critics/reward.md`, 3; `n3e.critics.reward.derive`); refused beyond 31 readings and acts together, or a horizon of 4,096 ticks |
| A reader's bundle, per output | `outputs.classes`, the rebase shift, how the reader learns, the feedback that corrects the output, the tick length; from the project: the views it hears | an empty readout over the views' units (one group per view, in the order given), learning from corrections on its mistakes, by steps: refused while the output has no feedback; from examples where its device keeps bytes (a refit from kept statistics, no step), refused when its statistics do not fit them; the heartbeat period from the tick; the task, the output's place among the outputs, from 1 (`build.reader_parts`) |
| A device's health | `health.commissioning_s`, `health.mute`, the tick length; from the project: the input each view it hosts reads | the day, 86,400 s in ticks (a simulation may shorten it); the nights of commissioning, ⌈commissioning_s ÷ 86,400⌉, at least 1 (a shortened day keeps their number); the mute as stated, none when not; the views of one device only (`arithmetic.md`, 16g; `derive.day_ticks`, `derive.commissioning_nights`, `build.health_settings`) |
| Ids | the devices, `[[views]]` and `[[outputs]]`, in the file's order | from 1, for each device: the device, then its views in the order of `[[views]]`, then a reader per output it decides in the order of `[[outputs]]`; refused beyond 254 (`project.assign_ids`) |
| The views a reader hears | its device's views, its reader type | the views its type's `hears` names, one group each in that order; by default every view on its device, in ascending sender id (`project.build_project`). A type may also name views of the project's other devices *(experimental)*, heard by message (`arithmetic.md`, 16h) |
| A view's input bytes | the intake's `sample`, `inputs.range`, `inputs.shape` | for readings, the sample of every reading in the range, each a whole number 0 to 255, as a table; the view's experience and stuck rest range are sampled through it (`project.sample_table`); for a frame, its bytes as they are, with no table |
| A view's bundle, per input | the input's stated keys, the tick length, `needs.reaction_s`; from the project: the front, its encoding of a reading into the front's input bytes, and its recorded experience | codes and calibration fitted on the experience, the stuck rule and rest range above, the heartbeat period from the tick, the alarm's window and hold from the reaction time and the rate the view sends at on its experience (or an alarm the builder chooses knowingly); the readers decide (`build.view_parts`) |
| A view's send threshold θ | the devices; from the project: the views each reader type hears | 0 on a project of one device (decision 55) and for a view that a reader of another device hears (decision 88); n³'s default elsewhere (`defaults.md`); set once every reader type has said what it hears, before the alarm's rate is measured (`derive.send_theta`, `project.build_project`) |
| Front time constants and jitter count | `needs.reaction_s`, tick, device `bytes` | for a leaky bank, the slowest capped at the reaction window and no jitter (decisions 54 and 55; `n3e.intakes.leaky_bank.derived_shifts`), when its instance states none; other fronts open (`defaults.md`, Deriving settings) |
| Encoding sampler | `inputs.range`, the recorded experience | open (decision 53): candidate encodings scored on the experience within the budget; today stated in the intake's `sample()` |
| The size of a step | the lessons so far, a starting readout as one for the inputs it uses, how far the right class is from being decided | the device's own, at each correction (`arithmetic.md`, 16e) |
| Rebase time | whether the output decides or acts, the world rate on the experience | open (decision 53): 0 or the shift from `rebase_s`, behind the gate where the output acts; today stated in `outputs.rebase_s` |
| Heard set | device `bytes`, view units, relevance on the experience | open (decision 53): all views by default today (`project.build_project`); pruning by scored relevance awaits the 03 stage 2 job |

**Warned of** (`build.UnitAtCeiling`): a unit that the view's own table (`arithmetic.md`, 7b) reads at the end of its
scale, ±511, on more than 1 tick in 32 of the view's own recording. A value lies 8 of its spreads from its mean on at most
1 tick in 64, whatever its distribution, so past twice that the unit is not read as its spread says, and what it does is
hardly heard. It is how a steady sensor read before decision 89. The bundle is written all the same.

## A device's block

n³ holds a device in one block of memory its firmware gives it, with no heap (decision 68): `n3_device_open` lays the
device out in the block from its bundle, each part sized to its own needs (a view's front, a reader's statistics or
rows at its features and classes, health at its views and nights of commissioning, the scratch the largest of them
needs). The device is opaque: a firmware reaches it only through n³'s calls, so no layout of n³'s reaches the
firmware's compiler. Nothing is allocated after the device opens.

**The block's length** is the one number a firmware needs when it compiles. `n3_device_needs` gives what a bundle
needs, and `n3 build` reports it and refuses a device whose needs exceed its `devices.bytes`. A firmware declares the block with `N3_DEVICE_BLOCK(name, bytes)` (aligned to 8), or sets memory
aside at start; n³'s build integrations read `devices.bytes` from the project, so a firmware states nothing of its
own: ESP-IDF's component, n³'s CMake library and the Rust binding's build script define `N3_DEVICE_BYTES` from the
`device.toml` of the folder a build wrote (below), or, when they compile n³ from a checkout, from the project's file and
device that `N3_PROJECT` and `N3_DEVICE` name. A block too small for the bundle is refused when the device opens
(`N3_ERR_BUFFER`), with nothing written; one larger than needed leaves the rest unused, so one firmware runs any
bundle its block holds.

**What still fixes a limit** (decision 71): every part is laid out from its bundle (a front's state, the senders a view
or reader keeps, a receiver's senders and groups, a reader's features, classes and readout, the units health scores and
their others, a frame input's bytes), so what limits a project's sizes is its block and its tick, and else only a format
or an arithmetic bound, each with its reason: the formats' (ids 1 to 254, so 253 parts a device beside its own; a view
that other devices or views hear, within one radio frame; names of 31 bytes; 255 inputs, outputs and feedback sources;
255 nights of commissioning; a shape's sides and channels to 65,535), novelty's arithmetic (1,024 units a view),
health's (on a device that has it, a view of at most 255 units whose mates and relations send at most 3,060 together)
and the readers' (4,096 features for a reader of steps, 128 for a reader of examples, 256 for one that acts). A device
beyond them does not open: `N3_ERR_BUNDLE`, or `N3_ERR_UNSUPPORTED` for a view of more units than it takes.

## What a build writes

`n3 build` writes one folder per device, `out/<device>/` beside the project's file, or `<DIR>/<device>/` with
`--firmware DIR`. **It holds all of n³ that the device's firmware compiles**, so a firmware names this folder and nothing
else of n³'s:

| In the folder | What it is |
| --- | --- |
| `n3/`, `ports/`, `n3_flags.cmake` | n³'s C as the runtime's own tree lays it out: ESP-IDF finds its components there, CMake its library, the Rust binding its sources |
| `n3/cores/<name>/` | the core of an intake the device runs (`front.md`, 8), or a critic of the project's that judges a reward of its, `<name>.c`, with the headers of the project's that it includes, in a folder for each. Under its own C the build writes what runs it on n³ |
| `n3/cores/cores.c` | `n3_cores`, the list of those above, which the firmware opens its bundle with (`&n3_cores`); empty when the device runs no C of the project's own |
| `<device>.n3b` | the device's bundle |
| `<device>.json` | the names of what is inside it (below) |
| `device.toml` | the device's name and `bytes`, for `N3_DEVICE_BYTES`; not written when the project states no `bytes` |
| `LICENSE`, `NOTICE` | n³'s |
| `written-by-n3.txt` | the files n³ wrote here, and the `.wasm` compiled from them for a page |

- **A build is whole or not at all**: a project one of whose devices cannot be written has none written.
- **The folder is n³'s to rewrite, and only what n³ wrote in it.** A build replaces the files its list names, writes only
  those that changed (a firmware compiles again only what is newer) and removes those no longer needed. A file of the project's
  in there stays; where one stands in the place of a file to be written, the build is refused.
- **ESP-IDF** compiles it with the folder and its `ports` in `EXTRA_COMPONENT_DIRS`; any other CMake build with
  `add_subdirectory(<folder>/n3)`; the Rust binding when the environment variable
  `N3_BUILT` holds the folder's absolute path.
- **`--out DIR` writes the bundles alone**, `DIR/<device>.n3b`, for a firmware that has n³'s C by other means.
- **`--pack DIR` writes each device's pack**, below, for a firmware built by someone who has none of the project.

### A device's pack *(experimental)*

One file with what a project adds to its device's folder, for whoever builds the firmware without the project:
`n3 build --pack DIR` writes `DIR/<device>.n3p`, and `n3 unpack <file> [--firmware DIR]` writes from it the folder above,
`DIR/<device>/` (default: `out`, beside the pack), byte for byte as a build writes it. Unpacking needs no Python, recording
or file of the project's, and compiles and runs nothing. A device with no C of its project's needs no pack where the
firmware has n³'s C: its bundle is enough (`--out`).

A pack is a zip archive of stored entries:

| In the pack | What it is |
| --- | --- |
| `pack.json` | `format`, 1; `device`, its name; `n3`, the version of the n³ that wrote it; `n3_c`, a SHA-256 over n³'s own files as that n³ would write them into the folder |
| `<device>.n3b`, `<device>.json` | the bundle, as `--out` writes it, and its names |
| `device.toml` | as in the folder |
| `n3/cores/` | the cores, the critics and their list; nothing when the project has no C of its own |

- **It is unpacked by the same n³.** The n³ that unpacks writes its own C beside the pack's files, so it refuses a pack
  whose `n3_c` is not that of its own C: the firmware would compile other C than was tried.
- **A pack is read as a stranger's.** It writes the files above into `DIR/<device>/` and nothing else. A device's or a
  file's name that is not one file's own (no `/`, `\` or `:`, no leading dot), any other entry, a compressed one, or
  entries longer together than the archive, and the whole pack is refused with nothing written. A build refuses to pack
  such a name, so what it packs unpacks.
- **Its C is compiled into the firmware as it is**, and may do all that C may: a pack is taken only from whom source would be.
- The same build packs to the same bytes. `--web` does not go with `--pack`: a page is built where the project is.

### The names of what is inside *(experimental)*

A bundle names a device's inputs, outputs and feedback sources, and n³'s C knows the rest by place. `<device>.json` gives those
places their names, for a person or a tool to read what a device shows (`arithmetic.md`, 16m); no device reads it. It holds:

| Key | What it holds |
| --- | --- |
| `format`, `device`, `tick_us` | 1; the device's name; its tick |
| `inputs` | each `name`, its `shape` for a frame, null for a reading, and `every`, how many ticks from one look at it to the next |
| `views` | in ascending sender id: `name`, `sender`, `input`; `gives`, `[name, how many units]` in order, as the intake's `runs` or `gives` states them; `keeps`, for each thing a core keeps its `name`, `at` which byte of the state, `count`, `type` (`u8` to `i64`) and `fades_s` (null: it stays). What n³'s own operations keep has no name |
| `outputs` | in the bundle's order: `name`, whether it `acts`, its `columns` (its classes, or `value` alone), and what its reader `hears`: the features in order, for each view, or views read as one, its `views` and what each `gives` |
| `feedback`, `acts`, `rewards` | the names by which each is told, with the `output` it is about and a source's `kind` |
| `paces` | how long everything in it lasts, shortest first: `what`, in words, `kind` (`echo`, `usual` or `time`, 16j) and `seconds`: the tick, a look at each input slower than it, each echo an intake keeps, how far back each late source reaches, the trace of an output that acts, the marks and the trace of a reward's critic, what is usual to it and how surprised it usually is, or what a project's own keeps that fades, each output's usual where it is rebased, the heartbeat, the day. What was learnt has no pace. For a person to see at a glance what a pause of a given length takes from the device, and what it leaves |

In Python, `n3e.seen.names` gives it from a build, and `n3e.seen.record(loop, names)` a device's last tick in those
names. Of an output in that record, `n3e.seen.why` says what weighed most in its decision, and against which other
class; of a word, `n3e.seen.changed` says what it changed, on a loop told to keep that (`loop.watch()`, before the
word). Of a reward of an output that decides, `n3e.seen.taught` says what its last moment judged taught, on such a loop.

### What a page serves *(experimental)*

`n3 build --web` adds two folders to the device's: **`page/` is the device for a web page, whole**, and `web/` what made it.

| In `page/` | What it is |
| --- | --- |
| `<device>.wasm` | n³'s C and the project's own that the device runs, the same a board compiles, for WebAssembly |
| `<device>.n3b`, `<device>.json` | its bundle and its names |
| `n3.js` | `Device`: opened with `await Device.from("<device>")`, ticked with every input's reading, told and asked by the names in `n3.toml`; `seen()` gives what `n3e.seen.record` gives, after `watch()` with what each word changed and each reward taught; and `why`, `changed` and `taught`, as in Python. One module that loads nothing else |

- **The `.wasm` is compiled where `clang` and `wasm-ld` are**; elsewhere the build says so, and `sh web/compile.sh` does it on a
  machine that has them. One of an older build never stays beside a newer bundle.
- **`node web/check.mjs` says whether the page's device is the one that was built.** The build plays a life of 600 ticks to the
  device here, stretches of what its views were fitted on and readings at random, every kind of feedback its file states, a restart and a long sleep, and keeps
  (`web/check.json`) a digest of each tick: what it did and sent, all that is inside (16m), and every 50 ticks what it had learnt. The
  check plays the same life to the page's device and names the first tick at which the two part.
- **A page keeps what its person taught it** with `snapshot()` and `load()`, as a firmware does with `n3_device_snapshot`.

## Intakes

**An intake is how a project takes in what a sensor says**: what it takes, what it computes of it, and what it grows up on.
It is a Python class (decision 47; `docs/architecture.md`, 14.3) that inherits `n3e.v1.Intake`, and all a project adds to n³
for a new kind of view. It runs while the project is built, never on a device. n³ creates one object per instance, with
the view's `intake_args`, and reads:

| Member | Required | What it gives |
| --- | --- | --- |
| `takes` | yes | the input it accepts: `Reading(kind, range)`, equal to its instance's input's `kind` and `range`, or `Frame(kind, shape)`, equal to its `kind` and `shape` (decision 71). `Reading` or `Frame` alone: any its input gives, which n³ then sets, so `self.takes.range` or `self.takes.shape` is the input's |
| `sample(reading)` | for a `Reading`, yes; none for a `Frame` | the byte it computes on for one reading, a whole number 0 to 255 |
| `runs(self, x, build)` | yes, or `core` | its computation from n³'s operations (`ops.md`), composed on `x`, the input's bytes: the values it gives, by name, one port each in that order |
| `core` | yes, or `runs` | its computation in C of the project's own: the name of the C file beside the class (`front.md`, 8) |
| `gives` | with a `core` | `{name: how many units}`, for each name the core gives. The units of a name share a scale, which runs to the most any of them gave on the experience; past it they read the same highest. A name whose units stay at 0 throughout is refused |
| `settings` | when the core has some | `{name: a whole number, or an array of them}`: what it is told once |
| `keeps` | when the core has some | what it keeps from one tick to the next: `{name: how many}`, each from 0, or `{name: an array}`, from its values |
| `fades` *(experimental)* | with `keeps` | how fast each thing it keeps fades when the device skips ticks (`arithmetic.md`, 16j): `{name: seconds}`, the time in which what is left of it falls to about a third (1/e); 0, it is gone after one skipped tick, as the picture before this one; `None`, it stays, as a count or a mean of what is usual. Every name `keeps` has is stated: n³ cannot tell an echo from what is usual, and guesses neither |
| `experience(build)` | no | what it is fitted on: readings, a sequence of whole numbers within the range, or frames, an array of the input's shape per frame (uint8); by default the input's recording (`build.recording()`) |

`takes`, `core`, `gives`, `settings`, `keeps` and `fades` are attributes, of the class or set by its `__init__`; the last four may
be methods of `build` instead. An intake that states both `runs` and `core`, or neither, is refused.

`build` (`n3e.v1.IntakeBuild`) offers what an intake may depend on: `tick_s`, how long from one of its ticks to the next (its
input's looks, when that has a pace of its own), `reaction_s` (`needs.reaction_s`, `None` when not stated), the
instance's `input` and `recording()`; `shift_for(seconds)`, the `shift` of `ops.leaky` whose memory is nearest to that
time; and `file(name)`, a file its arguments name, from the project's folder. For a project's own tests, `try_on(inputs,
tick_s)` gives what the intake answers, by name, on readings or frames run in order from the start.

What an intake computes is the view's front (`front.md`). A core is found by the intake that names it: a project lists and
registers nothing.

### The intakes n³ ships

Named from `views.intake` as a project's own are, with their arguments in `views.intake_args`; a project that uses one writes no
Python for it.

| `intake` | Takes | Arguments | What it computes |
| --- | --- | --- | --- |
| `n3/intakes/leaky_bank` | any reading, on a linear scale of its range | `time_constants_s`, seconds, fastest first; when not stated, derived from `needs.reaction_s` (below, "Derived settings"), refused without it. `jitter_s`, seconds; none when not stated | the level, how far it stands above and below its slower means, its jitter (`fronts/leaky-bank.md`) |
| `n3/intakes/conv` | any frame of one channel | `trunk`, required: the file of the trained layers (`n3e.intakes.conv.save_trunk`). `pools`, a 2 × 2 max pool after each layer or not, `[true, true]` when not stated. `act_percentile`, 100 when not stated (`fronts/conv.md`, 5) | the last layer's map and each layer's sums (`fronts/conv.md`) |

One that is nearly what a project needs is inherited: `class Dark(LeakyBank)` with a `sample` of its own keeps the rest.

## Reader types

A reader type is a Python class (decision 48; `docs/architecture.md`, 14.3b) that inherits `n3e.v1.Reader`, in a
file of the project that an output's `reader` names. It runs while the project is built, never on a device, and
configures a reader whose rule the runtimes have (`arithmetic.md`, 16e and 16f). Every member is optional; `Reader`
itself is n³'s standard reader.

| Member | What it gives | By default |
| --- | --- | --- |
| `hears(build)` | the names of the views it reads, each once, at least one: its device's, and *(experimental)* those of the project's other devices | `build.views`: every view on its device, in ascending sender id |
| `learning(build)` | `Examples(rebase_s)` or `Steps(rebase_s, confirm_step)`: refused when the output has no feedback, when `outputs.learns`, `outputs.rebase_s` or `outputs.confirm_step` states another, and for a reader of examples whose statistics do not fit its device's `kept_bytes` | `build.standard_learning()`: as `outputs.learns` states, or examples with kept bytes and steps without (decision 36), rebased by `outputs.rebase_s` |
| `readout(build)` | `(weights, bias)`: int8 features × classes and, per class, a whole number of -256 to 256, its readout before any feedback; a bias beyond that is refused, since the reader would start with it cut (`arithmetic.md`, 16e). Refused with a reader of examples: its first refit, at the first press, is from its statistics alone and would drop it | empty |

`build` (`n3e.v1.ReaderBuild`) offers `tick_s`, the output's `name` and `classes`, its device's `views` by name, the
`other_views` of the project's other devices, each view's `units`, `standard_learning()`, and `features(view,
readings)`: what a reader hears of a view over ticks, given what the view's input reads (or its frame) at each, run in
order from a fresh state, one row per tick and one number per unit (of an input with a pace of its own only the readings
at its looks are taken, and what the view gave then stands between them; `arithmetic.md`, 16j), in 1/64 of the unit's
usual spread, before any rebasing (`arithmetic.md`, 7b); refused for a view of a device whose tick is another. A type works its starting readout out from them. `n3 derive`
asks a type how it learns without fitting its views: one that looks at their units or features to choose is said to
choose when it is built. A reader's rebase shift comes from `rebase_s` as `outputs.rebase_s` does. For an output that
acts, a reader type chooses only the views it hears (`hears`): its reader is n³'s reader that acts (`arithmetic.md`,
16l; decision 65), built from the output's keys.

### Examples or steps

Both learn from the same presses, on mistakes alone, and either can be right for an output. What tells them apart:

| | Examples (`arithmetic.md`, 16f) | Steps (16e) |
| --- | --- | --- |
| What a press does | is kept with every one before it, and the readout is worked out again from all of them | moves the readout that is there, always enough to turn the answer, and by less as presses add up (more slowly so with a `rebase_s` above 0) |
| Reads better | when few presses cover several situations, or a class appears that was never taught | when the wish changes, or a press is sometimes a slip |
| A changed wish | is outvoted by the presses before it, until a reset (16f) | is taken up by the presses alone |
| A starting readout | dropped at the first press, so refused | counts as one lesson for the inputs it uses, and is moved from there |
| Needs | `kept_bytes` for its statistics (they grow with the square of the features), at most 128 features | a count, and at most 4,096 features |

A reader of steps that starts empty learns only from the moments it was pressed at. Where a person presses only as a slow
reading crosses their limit, those are all alike, with opposite answers, and the last can turn the answer everywhere: on a made-up
room and its fan, 16 of 48 devices ended below 80 % right, and none of those that learn from examples (`docs/guide.md`). Give it a starting
readout ("Reader types"), or let it learn from examples.

**What the starting readout speaks of, its weights say.** An input whose weights it leaves at 0 is one it says nothing about, and there the person's first lesson
counts whole. So give a weight only to what the idea is about.

**How sure the starting readout is, its size says**, and no key does. Where it puts a class 256 ahead of the others it holds as
a lesson does, and the first press shares with it; written smaller it gives way sooner. Write large what whoever makes the
device knows to be about right for most people, and small, a quarter of that, a guess, or a habit the device is there to be
taught over.

`n3 try` ("Trials") plays an output's own world to either.

## Critics

*(experimental)* A critic judges a reward: from what was sensed, done and felt, which way its output erred
(`critics/reward.md`). A reward that names none has n³'s own. One of the project's own is a Python class that inherits
`n3e.v1.Critic`, in a file that `rewards.critic` names, with its computation in C beside it (`critics/reward.md`, 11).
The class runs while the project is built, never on a device; n³ creates it with the reward's `critic_args`, and reads:

| Member | Required | What it gives |
| --- | --- | --- |
| `core` | yes | the name of the C file beside the class, which declares an `N3_CRITIC` |
| `settings`, `keeps` | when the C has some | as an intake's |
| `fades` | with `keeps` | as an intake's: how fast each thing it keeps fades over skipped ticks, once the tick that tells of them has been judged |

`build` (`n3e.v1.CriticBuild`) offers what they may depend on: `tick_s`, and what the reward states: `reads`, each reading's
range by its name, `acts`, `delay_s` and `changes` (`None` where not stated).

## Trials

*(experimental)* `n3 new <folder>` writes a small project that builds and tries as it is; `n3 try [n3.toml]` plays a trial to a
project's device on a computer, on n³'s own runtime. A trial is a Python class that inherits `n3e.v1.Trial`, in a file of the
project's, `trial.py` unless `--trial` names another. It takes no key in the project's file and nothing of it reaches a device:

| Member | Required | What it gives |
| --- | --- | --- |
| `play(tick_s, rng)` | yes | two tables of as many ticks each: per input of the device what it senses, a reading or a frame a tick; per output the class that is right, `None` on a tick where any will do. It is asked once to teach and once to ask, with another `rng` |
| `notice_s` | no (2) | for how long an answer is wrong before the person presses |

Each run (three, or `--runs`) is a new device, in worlds of its own (`--seed`), and says of each output:

- how much of the asked time it was right **before** it was taught;
- how many **presses** taught it: a press comes when the output has been wrong for `notice_s` on end, and again after as long; it is
  the source that names the right class, or else the one that says "wrong";
- how much it is right **after**, in a world it has not met and with no presses, for each class and beside the best single answer
  given always: a device no better than that has learnt nothing of its sensors, however high the figure;
- the same after a **restart**, from its local snapshot where the device keeps bytes, and from nothing where `kept_bytes` is 0.

Each input with a `stuck_after_s` is then **held** at one value outside its `rest`, and the trial says how long n³ took to say that it is
stuck, or that it did not in twice the time stated. `--json` gives every run by itself.

A trial's world does not answer the device, so an output that acts is refused: what it does changes what it senses next. A project of
more than one device is refused too.

## Planned: the rest of the project's boundary

Decision 31: a project states its boundary and n³ builds the inside: the views (each from its intake), a
reader per output, the links, health and the membership; a project may design intakes (above), and n³ derives
the rest of each view, gives the parts their ids and wires them. Still to come, each with the part of n³ that uses
it, and each key it needs entering the file with it (decision 74):

- the derivation of the representation and learning settings from stated needs (decision 53): front time constants and jitter, the encoding sampler, the rebase time and the heard set; each formula waits on the serial-experiments 03 stage 2 job, and until then the project still states them explicitly;
- the input kinds an intake can serve, and refusing an input that no intake takes (`front.md`, 7);
- outputs that are values given on a period by an output that does not act (an output that acts gives its value
  every tick: `outputs.acts`, decision 65);
- feedback sources of a third kind, a reset: "forget what I taught you about this output"; the reset itself is
  specified in `arithmetic.md` 16e and 16f (decisions 45 and 52), its weight passed by the firmware; what remains
  is naming its source in the file, for the device to call it;
- refusing a device whose budget cannot hold one view and its reader, once fronts and readers declare their sizes;
- a tick budget per device, with the candidates fitted within it;
- the corrections expected a day, with the size of a step derived from them.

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

[[feedback]]
output = "led-2"
from = "button-2"

[health]
mute = "night"                    # not stated: health reports, mutes nothing
commissioning_s = 604800          # the first week after installation

[[devices]]
name = "board-a"
inputs = ["light"]
outputs = ["led-1", "led-2"]
bytes = 65536
kept_bytes = 131072               # above 0, so the readers learn from examples; at 0, by steps
```

## Example

The first project's file, abridged (light-habit `deployment.toml`):

```toml
project = "light-habit"
format = 0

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

# led-2 and button-2: the same

[[devices]]
name = "smart-lights"
inputs = ["light"]
outputs = ["led-1", "led-2"]
tick_ms = 100               # a press shows on its LED within 100 ms
kept_bytes = 0              # its readers learn by steps

[resolver]                  # the project's own table: n³ leaves it alone
checkpoint_after_s = 172800
```
