# Changelog

What each release brings to someone who uses n³, the newest first. Written only when a release is prepared (`AGENTS.md`, "The changelog").

## 0.5.0

0.5 is the first n³ to install as a package, `n3e`, in Python and in Rust. A project can be started, tried and taught on a computer before there is a board. It is unstable, like every release before 1.0: formats and calls still change, so pin the version you use.

```
pip install n3e
n3 new lamp            # a small project: a lamp that learns when you want it on
n3 try lamp/n3.toml    # right before teaching, after, and after a restart, and in how many presses
```

### New

- **Packages.** `pip install n3e` and `cargo add n3e`. On Linux (x86-64 and 64-bit ARM) the Python package needs no compiler. The command is still `n3` and the project file still `n3.toml`.
- **`n3 new` and `n3 try`** (experimental). Start a project that works as it is, and see how its device does before it is taught, after, in a world it has not met, after a restart and with each sensor stuck.
- **[A guide](https://github.com/scopemachine/n3/blob/main/docs/guide.md)** from a sensor to a board, enough alone for a first project.
- **Readers size their own steps** (experimental). An output that decides no longer needs a `step`, and `outputs.learns` says how it learns: from examples it keeps, or by steps.
- **Rewards for an output that decides** (experimental). A choice is judged by what the device felt after it, and what a person says still counts, by the weight you give it.
- **A device seen from inside** (experimental). What each input weighed in a decision, what the device would have decided without it, and what a correction changed.
- **`n3 build --web`** (experimental) writes the device for a web page, with the same results bit for bit.
- **Skipped ticks count as time.** After a sleep or a late tick, what fades has faded, and what was learnt stays.
- **A sensor may be slower than its device**, with `inputs.every_ms` (experimental).
- **In Rust, everything stable in the C API**: a reset, the messages a device sends, what each view and reader did, and where a bundle or a snapshot was refused. `Device::as_ptr` reaches the experimental calls that have no wrapper.

### Fixed

- A device built with a starting idea lost it at the first correction.
- When an output made more choices than a reward's window could hold, none of them was ever judged. The older ones now are.
- In Python and in a web page, a reading or a reward that is not a whole number was changed without a word: 0.5 became 0, and a sensor that failed was read as 0, which the device then learnt from. It is now refused, and the tick is not lived.
- A recording given to `build_project` in Python had the same fault: a camera's 300 was read as 44, and pictures from 0 to 1 became black.
- A `rebase_s` or a `confirm_step` in `n3.toml` was ignored, without a word, when the project's own reader type chose another. The two are now refused together, with which to leave out, as `learns` was.
- `n3 derive` and `n3 inspect` could say the wrong thing about how a reader learns.
- In Rust, `Device::frame` accepted a closure that did not live as long as the device.

### Moving from 0.4

- Python: `import n3e` in place of `n3`. In `n3e.v1`, `ReaderV1` is `Reader` and `Build` is `IntakeBuild`.
- Rust: the crates `n3` and `n3-sys` are one, `n3e`, with the C in `n3e::sys`. `Device::open`, `needs` and `load` give a `Refusal`; `?` still turns it into an `Error`.
- A node is now a view, in every name. In `n3.toml`, `[[nodes]]` is `[[views]]`, with `intake` and `intake_args` in place of `type` and `args`. Look for an `args` left behind: it is ignored without a warning.
- `tick_ms` and `worst_tick_ms` move from `[board]` to each `[[devices]]`, and `[board]` is gone.
- `outputs.learns` takes `"examples"` or `"steps"`. Remove `outputs.step` from outputs that decide.
- An intake or a critic with C of its own that keeps something says how fast it fades, in `fades`.
- In Python and in a web page, a `read()` that fails, or gives a fraction, a NaN or nothing, now stops the tick with an error. Decide what your project does then: on a device with several sensors, giving the last good reading again lets the others go on.
- `tools/demo.py` is gone; `n3 try` takes its place.
- Build the bundles again with this release.

Checked on an ESP32-S3 and a BBC micro:bit v2.

## 0.4.0

0.4 opens n³ to what a project brings: its own way of taking in a sensor, and its own way of judging a reward. It is unstable, like every release before 1.0: formats and calls still change.

### New

- **Intakes and cores.** A project says how a sensor becomes units in one Python class, and, where n³'s operations are not enough, in one C file beside it. `n3 build` writes one folder per device with everything its firmware compiles. Nothing in n³ is edited.
- **Rewards** (experimental). A project states what its device can feel, good or bad, in `[[rewards]]`. The device works out which of its actions brought it, with the critic n³ ships or the project's own.
- **Late words** (experimental). With `feedback.delay_s`, a correction that comes a moment late goes to what stood out most in that time, not to whatever is happening when it arrives.
- **Larger nodes** (experimental). A node may have up to 1,024 units. A device's own readers read it from memory, so it no longer has to fit one radio frame.
- **Outputs that act** (experimental). A firmware can set how much of a lesson each input takes, and take a new reference for one input after its sensor is replaced.
- **`n3 carry`** takes what a device learnt into a bundle that adds nodes, for a sensor fitted later.
- **A guide to several devices**, `docs/multi-device.md`: which device should hear which.

### Fixed

- After 2^32 ticks without a restart (1.4 years at 10 ms), an output that acts stopped checking whether what it senses had shifted.
- A sender heard on the very tick where that counter starts over read as silent for a moment, which could send an output to its safe value.
- A correction to an output that acts was counted twice once a sensor had been muted.
- A unit that was quiet in the recordings a device was built from could be turned up until it drowned the others.
- A reader could miss that a node had returned to a value it had sent before.

### Moving from 0.3

- Plug-ins are gone. In the firmware, pass `&n3_cores` to `n3_device_open` and `n3_device_needs` in place of the plug-in list, and drop the `n3_plugins` component and its header.
- In `n3.toml`, a type is named by its file: `intakes/light:LightLog`, not `nodes.light:LightLog`.
- A front written in C against the old plug-in interface becomes a core (`runtime/n3/include/n3_core.h`; `docs/architecture.md`, 14.3).
- Build the bundles again with this release.
- In the C API below the device, `n3_reader_correct`, `n3_reader_wrong` and the natural reader's calls take one more argument, `late`; 0 keeps the old meaning.

Checked on an ESP32-S3 and a BBC micro:bit v2.

## Before 0.4.0

The [releases](https://github.com/scopemachine/n3/releases) and their commits.
