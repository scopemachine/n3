# n³'s runtimes

n³ has **one runtime, written in C**, and reaches it from other languages through **bindings**. Python and Rust bind
it today; the ESP32-S3 and the BBC micro:bit v2 run it on a board. Whatever runs a bundle, the golden vectors in
`spec/vectors` say what it must produce, bit for bit (decisions 46 and 49).

This page is the map: what exists, how each piece works, how it is checked, and what to read before changing one or
adding another.

## What exists

| Piece | Where | What it is | Runs on |
| --- | --- | --- | --- |
| The C runtime | `runtime/n3` | n³'s operations and every rule after the units: fronts, views, readers, health, liveness, the Rhythm Machine, the device loop | Anything with a C99 compiler and integer arithmetic |
| The port layer | `runtime/ports/n3_port` | What every OS shares: the pacemaker's deadlines and missed ticks, the ownership check | With the runtime |
| The FreeRTOS port | `runtime/ports/n3_freertos` | FreeRTOS's clock and waiting, and its watchdog, over `n3_port` | ESP-IDF |
| The Python binding | `python/n3e/runtime.py` over `python/n3e/_native.py` | `n3e.runtime`, the public face; `n3e._native` loads the C library through cffi | The host |
| The Rust binding | `rust/n3e` | `n3e`, the public face, safe and without allocation, over `n3e::sys`; its build script builds the C for the target and generates its bindings | The host and boards (`no_std`) |
| The page's device | `runtime/web` | `n3.js`, `Device` by the names in `n3.toml`, over the C compiled to WebAssembly with a project's own; `n3 build --web` writes it (experimental) | A browser, a worker, View |
| ESP firmware | `runtime/apps/esp-idf` | n³'s own firmware for any ESP chip: `conformance`, `bench`, `soak` | ESP32-S3 (checked), ESP32-C3 (builds) |
| micro:bit firmware | `rust/apps/microbit` | n³'s conformance firmware: the fronts' sets, every struct's layout, each step timed | BBC micro:bit v2 (nRF52833) |

Python is n³'s builder and one binding, not a second implementation: two implementations by the same hands mostly agree
on the same misreadings (decision 49).

**On boards today:** an ESP32-S3 firmware through ESP-IDF, and a BBC micro:bit v2 firmware through Rust.

## The C runtime

Its rules come from the spec (`arithmetic.md`, `protocol.md`, `bundle.md`, `front.md`), and its code cites the
sections it implements. About 12,000 lines of C99.

**How it holds memory.** The runtime has no heap and calls no OS. Every state is a struct the caller places (a
static, PSRAM, the stack) and hands in. A device is laid out at run time in one block the firmware gives it
(decision 68, `deployment.md`, "A device's block"):
- `n3_device_needs` gives the bytes a bundle needs; `n3_device_open` lays the device out in a block of at least that
  (aligned to 8, `N3_DEVICE_BLOCK`), each region sized to the bundle, and refuses a short block (`N3_ERR_BUFFER`) or a
  misaligned one (`N3_ERR_ARGUMENT`) with nothing written. The device is opaque (`n3_device_t`); a firmware reaches it
  by calls alone.
- A project's `devices.bytes` is the block's length: `n3 build` refuses a device that needs more, and the CMake library
  and ESP-IDF component (`N3_PROJECT`, `N3_DEVICE`) and the Rust crate's build script (the same environment variables) define
  `N3_DEVICE_BYTES` from it, or from the folder `n3 build` wrote, with none of these set.
- The shapes that hold statistics, rows, a refit's work area and health are structs over memory the caller gives, each
  with a `*_bytes` function. The sources build with `-fno-strict-aliasing`, since they lay these over a block.
- The sanitised build adds `N3_DEVICE_GUARDS`: 64 guard bytes between the device's regions and after the last, looked
  at by every `n3_device_*` call, which aborts on damage. `n3_device_needs` counts them in that build.

**How it reads a bundle.** In place, at a 4-byte aligned address, without copying. Whatever opened from a bundle
points into it, so the bundle must outlive it. Every reader of a bundle or a message checks what it reads itself,
since it trusts nothing it did not produce (AGENTS.md, "Robustness").

**Its parts**, by file in `runtime/n3/src`:

| Part | Files | Spec |
| --- | --- | --- |
| Fronts: n³'s operations, and a project's cores | `n3_front.c`, `n3_graph.c`, `n3_core.c` | `front.md`, `ops.md` |
| A view: sampler, front, codes, calibration, send policy, novelty, stuck input, alarm | `n3_view.c`, `n3_sampler.c`, `n3_quant.c`, `n3_calibration.c`, `n3_monitor.c`, `n3_alarm.c` | `arithmetic.md` 1 to 13, 16 |
| Messages and bundles | `n3_message.c`, `n3_bundle.c`, `n3_sha256.c` | `protocol.md`, `bundle.md` |
| Readers | `n3_receiver.c`, `n3_reader.c`, `n3_examples.c`, `n3_acting.c` | `arithmetic.md` 7, 7b, 16b, 16e, 16f, 16l |
| Health and liveness | `n3_health.c`, `n3_liveness.c` | `arithmetic.md` 16g, 15 |
| Time | `n3_rhythm.c` | `arithmetic.md` 16c, 16d, 16j |
| A device opened: its bundle checked whole, its block laid out, its parts started | `n3_device_open.c` | `bundle.md` 17, `deployment.md` "A device's block" |
| The device loop: the tick, and what other devices sent | `n3_device_tick.c` | `arithmetic.md` 16h |
| A device's rewards: their section, what a critic is told, and the critic, n³'s own or a project's | `n3_device_reward.c`, `n3_reward.c`, `n3_core.c` | `critics/reward.md`, `arithmetic.md` 16h, `bundle.md` 19 |
| What each class of an output that decides is worth, learnt from a reward | `n3_outcome.c` | `arithmetic.md` 16n |
| What a device keeps and copies: the snapshot and the days | `n3_device_snapshot.c` | `arithmetic.md` 16i, 16k |
| What a device shows of its last tick: seen from inside | `n3_device_seen.c` | `arithmetic.md` 16m |
| The device's other calls: wiring, feedback, the reads after a tick | `n3_device.c` | `arithmetic.md` 16h |

**The device loop** is what a firmware calls (`n3.h`, `n3_device_*`):
1. It opens a device bundle in a block (`n3_device_needs`, `n3_device_open`), and gets an opaque `n3_device_t`.
2. The firmware wires inputs and outputs by name, as callbacks with a context, and takes a handle per feedback source.
3. Each tick it reads every input, takes the presses that came since the last tick, steps every view and reader, and
   acts on new decisions.
4. What the readers learnt and the device's days come out as bytes the firmware keeps across restarts.

**A core** is C of a project's own (`n3_core.h`; `front.md`, 8), which `n3 build` copies into the runtime's `n3/cores/` in the
folder it writes for a firmware (`deployment.md`, "What a build writes"), with their list, `n3_cores`. A firmware hands
that list to `n3_device_open`; n³'s own checkout has it empty. A project's critic, what judges a reward, is C in the same
way and stands in the same list (`critics/reward.md`, 11). The runtime keeps no list of its own, so it holds no
global state.

**Sizes are checked at the boundary,** after Linux's sized structs:
- `n3_device_open` takes the block's length, and a block shorter than `n3_device_needs` says is refused before
  anything is written.
- A refusal record (`n3_refusal_t`) starts with its own size, and a tick report's size is given with it.
- A core needs none: it is compiled with the runtime, from the same folder.

**Errors** are `N3_ERR_*` codes. A call that reads a bundle or a snapshot (`n3_device_needs`, `n3_device_open`,
`n3_device_load`) also says where it stopped, in a refusal record the caller may give: what was checked, the part and
the byte where that starts (`arithmetic.md`, 16h and 16i). A function that returns nothing does nothing when given
NULL.

## Ports

The runtime never waits and never reads a clock. A port does both, around the runtime's calls:
- **`n3_port`**, plain C shared by every OS: the pacemaker (`n3_pace_start` and `n3_pace_end`) turns a tick's end
  time into the ticks to skip (skipped, not queued, `arithmetic.md` 16d), which the firmware passes to the device
  (`n3_device_missed`). It also holds the ownership check for debug builds.
- **A sensor that takes longer than a tick to measure** states how often it has something new (`inputs.every_ms`). The
  runtime asks for it only then, and `n3_device_will_read` says before a tick whether it will, so that the port or the
  firmware starts the measurement in time.
- **`n3_freertos`** supplies FreeRTOS's clock and its waiting, and puts the ticking task under the watchdog.
- **Between devices** *(experimental)* n³ has no transport: a firmware sends the frames a tick reports, and hands the
  device what arrived with `n3_device_hear`, from the ticking thread (here, in the callback after each tick).
- **On the micro:bit** there is no port yet. The firmware paces itself with a periodic hardware timer, and an overrun
  tick is logged but not yet passed to the device as missed. The next step is `n3_pace_*` through `n3e::sys`, which
  leaves a port of about 20 lines (the timer as a clock, and the wait).

## Bindings

A binding replaces `n3e._native`, never `n3e.runtime`'s API (decision 49). Its public face reads like its language
and mirrors `n3e.runtime`'s names. Underneath, it calls the same C. Where its language would hand a fraction, a NaN or
nothing over as another whole number, it refuses it instead: a reading so refused stops the tick before the device lives
it, since a sensor that gave nothing, read as 0, is a sensor in the dark that the device learns from.

**Python** (`n3e.runtime` over `n3e._native`):
- `make -C runtime lib` builds `libn3.so`. `n3e._native` declares `n3.h` to cffi in ABI mode, as
  the compiler reads it (the preprocessor's output, its constants evaluated), and loads the library.
- `n3e.runtime` gives the classes: `View`, `Reader`, `DeviceLoop`, `Front`, `Health`, `Liveness`, `Rhythm`,
  `N3Error`. Each opens with the cores and the critics this process has built (`n3e.core`).
- `test_binding.py` checks that every struct cffi lays out is gcc's, and every constant the header's.

**Rust** (`n3e` over `n3e::sys`):
- The crate's build script compiles the runtime and `n3_port` with the `cc` crate. bindgen then generates the bindings from `n3.h`. With `N3_PROJECT` and `N3_DEVICE` set it also exposes the device's `bytes` as `N3_DEVICE_BYTES`. With
  `N3_BUILT` naming the folder `n3 build` wrote, it compiles that folder instead: n³'s C, the cores of the device's
  intakes, the critics of its rewards and the block's bytes. What `n3e` opens always runs the cores it was built with, so no call takes them. Published, the crate carries n³'s C itself:
  `rust/n3e/runtime` is a link to `runtime/`.
- It also generates a layout probe per struct, so a test (or a board's firmware) checks that the C compiler and
  bindgen agree on every size and offset.
- `n3e` is the safe face, `no_std` and without allocation, so a board's firmware and a host tool write the same code:
  - `Error`, `Bundle` (aligned bytes; `include_bundle!` puts one in the firmware's image).
  - `Front` with `Room` and `Run`, to run a front on inputs.
  - `Device` with `DeviceRoom` and `Kept`: the device loop. Inputs are set before each tick, outputs and feedback
    sources are handles, and a tick returns a `Tick`: what each output, view and reader did, and the messages to send.
    `hear` takes another device's message (experimental).
  - `Refusal`, where a bundle or a snapshot was refused: what was checked, and the byte where it starts.
- What a part was opened from must outlive it, and the borrow checker holds it to that: a compile-fail doctest shows
  it.
- The memory a part runs in is a type the caller owns (`Room`, `DeviceRoom`), a static on a board, so nothing large
  moves or lands on the stack.
- The safe face has every call and every field of a tick that `n3.h` marks `@stable` (decision 118): a test reads the
  header and names what is missing. An experimental call has a wrapper once a firmware has asked for one, and at the latest
  when it becomes stable; until then `Device::as_ptr` gives the device to `n3e::sys`. Without one today: health's night, the
  gains, a reference at one input, what an acting output read, what a reward judged, what is seen from inside. A view and a
  reader on their own are in `n3e::sys` alone, as nothing of them is stable.
- `n3e-check` runs vector cases through `n3e` on the host and on a board.

**JavaScript** (`runtime/web`, experimental):
- `compile.sh` compiles the folder `n3 build --web` wrote with clang for `wasm32`, with the five functions of C's library that n³
  calls (`libc.c`) and one file of its own (`n3_web.c`): an input's place in memory, and where a tick's report lies.
  `n3.js` makes every other call of `n3.h` directly.
- `Device` is the device loop alone, by names: what a page needs. The module asks the browser for memory once, as the bundle
  needs, and imports nothing.
- `web/check.mjs` compares a project's own device with the one that was built, and `tools/web.sh` that and the vectors
  (`spec/deployment.md`, "What a page serves").

## Boards

**ESP32-S3** (ESP-IDF v6.0.2 on the host, FreeRTOS):
- `runtime/n3` builds as an ESP-IDF component on any ESP chip, with platform code per platform, never per chip
  (decision 22).
- `runtime/apps/esp-idf` holds three apps:
  - `conformance`: the C tests against the vectors in a flash partition.
  - `bench`: the worst tick.
  - `soak`: long runs, logged on the host.
- The conv view of `view_v1` takes 13.8 ms a tick (median). 1.65 million ticks over 23 hours ran with no missed tick.
- What n³ costs in a real firmware, a board learning two lights from button presses (13 Dec 2026,
  `idf.py size-components`): the runtime (`libn3.a`) is 52,884 bytes of flash built for size (`-Os`) and 62,045 at
  ESP-IDF's debug level (`-Og`, as that firmware ships), with no static RAM of its own; the port and FreeRTOS glue add
  332 bytes. The bundle is 9,824 bytes of flash, and the device, all it has learnt included, lives in the block the
  firmware gives it: 12,064 bytes needed, 13,312 given. No heap.

**BBC micro:bit v2** (nRF52833: Cortex-M4F at 64 MHz, 512 KB flash, 128 KB RAM; Rust, no OS):
- `rust/apps/microbit` runs every front's set from flash, bit for bit, and checks every struct's layout as the board's
  compiler gives it. `probe-rs` flashes it and returns its exit code.
- Timings: a conv step takes 57.7 ms, a leaky-bank probe step 3.2 ms.
- A device takes the block its bundle needs: 98,432 bytes for `device_v1` and 90,424 for `device_act_v1` on the host's
  layout (`n3_device_report_t` is 1,848 bytes, apart).
- The statistics of a reader of examples (70,744 bytes at 64 features) do not fit, so readers there learn by steps
  alone until per-part limits exist.
- A whole firmware, n³ and the app together (13 Dec 2026, release build, `arm-none-eabi-size`): 93,608 bytes of
  flash (`.text` 74,768, `.rodata` 18,840) of 512 KB, and 18,080 bytes of RAM (`.data`, `.bss`, `.uninit`) of
  128 KB, its device block (15,360 bytes given) included; its bundle is 15,024 bytes.

## How a runtime is checked

Every runtime and binding answers to the same vectors. The full list of checks is in AGENTS.md, "How they are
checked". The ones that matter when touching a runtime:

| Check | Catches |
| --- | --- |
| `make -C runtime test` (also with sanitizers) | Any vector the C gets wrong; out-of-bounds, overflow, misaligned access |
| `make -C runtime test`, also with `N3_DEVICE_GUARDS` | A write past a region of a device's block |
| `pytest python/tests` | The vectors through the Python binding; struct layouts and constants against gcc |
| `cargo test` in `rust/` | The vectors through the Rust binding (the fronts' sets; `device_v1`, `device_label_v1`, `device_outcome_v1` and `device_act_v1` replayed tick by tick); layouts against the C compiler; a stable call or field the safe face lacks |
| `tools/web.sh` | The device loop's vectors in WebAssembly, and four projects' devices compared with this computer's after every tick, over all that is inside |
| Board conformance (`N3_APP=conformance`, `rust/apps/microbit`) | The same vectors on the board's compiler and CPU |
| Fuzzing and misuse tests (`test_robust.c`, `make -C runtime fuzz`) | Damaged bundles, forged fronts, damaged snapshots of both scopes, hostile messages, refused with nothing changed |

## Adding a binding, a board or a port

**A binding for another language:**
1. Bind `n3.h` as the compiler reads it. Never copy struct layouts by hand.
2. Check every struct's size and offset against the C compiler, and every constant against the header, as
   `test_binding.py` and `n3e::sys`'s layout probes do.
3. Give a public face that mirrors `n3e.runtime`'s names and reads like the language. Open from bundle bytes alone,
   and keep the bundle alive while what opened from it lives.
4. Run the vectors through it: at least the fronts' sets, `device_v1` and `device_act_v1`.

**A board:**
1. Compile the runtime with `-fno-strict-aliasing`, and give the device a block of the project's `devices.bytes`
   (`N3_DEVICE_BYTES`, from `N3_PROJECT` and `N3_DEVICE`); check it against `n3_device_needs` at start.
2. Run the fronts' sets and the layout check on the board before any project does (the conformance firmware).
3. Measure the worst tick with the project's own bundle, and state the device's `tick_ms` from it.
4. Pace the ticks through `n3_port`, so missed ticks reach the device.

**A port for another OS:** supply the clock and the wait around `n3_pace_*`, and the ownership check's task ids. The
runtime itself does not change (decision 22).

**A second implementation of the rules** (not a binding) is ruled out for now (decision 49): it would be checked
against the vectors only, and would double the cost of every rule.

## Open work

- **Per-part limits:** a view's units, a reader's features, sized to the bundle. They decide whether a reader
  of examples fits the micro:bit.
- **The micro:bit's port:** `n3_pace_*` from Rust, and missed ticks passed to the device.
- **Rust:** a safe wrapper for each experimental call that has none (above, "Bindings"), when it becomes stable or a firmware
  asks for it.
- **Candidates**, each waiting on a project that needs it:
  - Zephyr (decision 22 says it joins the same CMake file).
  - A C++ face (`n3.h` already carries C++'s `extern "C"` guards).

## References

**In this repository:**
- `spec/arithmetic.md` (the rules a runtime computes), `spec/bundle.md`, `spec/front.md` (the front's contract),
  `spec/deployment.md` ("A device's block"), `spec/vectors/README.md`.
- `docs/decisions.md`: 22 (one portable library), 30 and 32 (fronts), 46 (one engine, many languages), 49 (C is the
  only runtime), 62 (limits; sized structs), 68 (a device laid out in the block its firmware gives it).
- AGENTS.md: robustness principles, the checks, running on the boards.

**Elsewhere:**
- M. Bishop, "Robust Programming": the principles the runtime's robustness rules follow.
- The Linux kernel's sized structs (`copy_struct_from_user`, as used by `openat2` and `clone3`) and its refusal of
  modules built for another configuration (module versioning): the model for the size checks.
- Rust for Linux (https://rust-for-linux.com): safe abstractions over C, each with a user.
- cffi (https://cffi.readthedocs.io): ABI mode, `cdef`, callbacks.
- bindgen (https://rust-lang.github.io/rust-bindgen/) and the `cc` crate (https://docs.rs/cc).
- The Embedded Rust Book (https://docs.rust-embedded.org/book/) and the Embedonomicon
  (https://docs.rust-embedded.org/embedonomicon/): `no_std`, linker scripts, interrupts.
- probe-rs (https://probe.rs) and defmt (https://defmt.ferrous-systems.com): flashing, logs and exit codes on Arm
  boards.
- nrf-rs/microbit (https://github.com/nrf-rs/microbit): the micro:bit's board crate.
- ESP-IDF (https://docs.espressif.com/projects/esp-idf/) and FreeRTOS (https://www.freertos.org).
- TensorFlow Lite Micro (https://github.com/tensorflow/tflite-micro): prior art for kernels registered into an
  interpreter on a microcontroller, where n³ compiles whole cores in and checks them at their boundary
  (`docs/architecture.md`, 13).
