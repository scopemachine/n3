# AGENTS.md: n³

For anyone working on n³, people and agents alike. It says where each kind of knowledge goes, the rules for the
spec and the code, and how to run things. The README says what n³ is.

## Read first

1. **`README.md`**: what n³ is, its three kinds of part.
2. **`docs/architecture.md`**: the direction: three layers (perceive, adapt, keep itself), from the units on.
3. **`docs/decisions.md`**: what was decided and why. Before changing a rule, read the decision the spec names for it.
4. **`docs/ROADMAP.md`**: what is open, and what is parked and what it waits for.
5. **`spec/`**: the rules. Everything that runs must agree with them.

## Where each kind of knowledge goes

Each kind of knowledge has one home.

| What | Where |
| --- | --- |
| The rules, the authority for everything that runs | `spec/` |
| The design and the direction, with their diagrams, current only | `docs/architecture.md` |
| What was decided and why, each record complete in itself | `docs/decisions.md` |
| What is being done, what waits | `docs/ROADMAP.md` |
| How to work on n³: these rules, robustness, running | `AGENTS.md` |
| How to build a first project, step by step, complete (its files and outputs are played by `tools/guide.py`) | `docs/guide.md` |
| How to build a kind of project with n³ (a guide for project authors; what is experimental is marked, and what it rests on is stated in numbers) | `docs/multi-device.md` and the guides beside it |
| Measurements, runs, failed and null results | serial-experiments, one series README per question (not public yet) |
| History | git |

- Code and spec cite only spec sections. Where the spec says why a rule exists, it names the decision, and a decision
  names the experiment job it rests on. Nothing in n³ cites a notebook.
- serial-experiments is not public yet, so a citation names a job and the decision states its result in numbers: a
  reader of n³ alone must find what was measured, never only a pointer to a run they cannot open.
- No notebooks in n³: a measurement goes to a series, a rule to the spec, a choice to the decisions.
- Documents describe the current state. Git keeps the history, so they carry no version notes.
- **Plans read top down.** A document that plans (`docs/ROADMAP.md`, and any working plan beside it) puts open work
  first and finished work last, under a heading of its own, so its top answers where things are and what is next. When
  something is done it moves down with its result in a line, and an item that is part done keeps only its open part in
  its lane. A log by design (`docs/decisions.md`) keeps its order.
- `docs/architecture.md` is the one design document: there are no separate views of the spec, and its diagrams
  change in place when part of the direction becomes spec.

## Open to parts from outside

Someone must be able to write their own part and use it with n³ without changing n³'s source. This is decision 30's
split: how a sensor is read is the project's, and n³ starts at the units. **What a project adds is an intake: a class, and
beside it, when n³'s operations are not enough, a core in C of the same name** (`docs/architecture.md`, 14.2 and 14.3).
There is no other way in: what a part would need besides (packing its settings, laying out its state, compiling, listing it
in the firmware) is `n3 build`'s work, and nothing is registered.

- Before adding code to base n³ (`python/n3e/`, `runtime/n3/` or `spec/`), ask whether it names one intake. If it does, it
  belongs in that intake's own file or in the project that uses it. Example: conv's trunk export and its activation
  scales live in `n3e.intakes.conv`, not in `n3e.view`.
- A project's own source never names a file that the build has yet to write, nor states a thing twice where n³ can read it
  once. `python/tests/outside/project` is a project as one outside n³ would be.
- What n³ ships has the shape a project's own has: its intakes are files of `python/n3e/intakes/`, which a project names as
  `n3/intakes/<name>`. Theirs are of n³'s operations (decisions 51, 57 and 99), with their rule in `spec/fronts/<name>.md`.
- A new interface is tested with a part defined in the test itself, built as an outside one would be:
  `python/tests/outside/project`, whose intake has a core, in `test_core.py`, `test_firmware.py` and
  `rust/n3e/tests/built.rs`, and `python/tests/outside/driver`, whose reward has a critic, in `test_rewards.py`. Those tests show an outside part gets through the build, the bundle and the firmware's folder,
  and answers there as the builder said.
- Vector sets are found by their folder. Python checks every set in `spec/vectors`; in C, `test_ops <vectors root>
  <set>` runs any front's own vectors, `test_view <vectors root> <set>` any view set and `test_reward <vectors root>
  <set>` any set of the reward critic's.

## Rules for the spec and the code

- **Tests before code.** Every new rule, error case and parser gets its test first.
- **A test says what a rule is for, not the rule again.** Every formula has a test of what its result must mean, worked
  out without the formula: a case whose answer is known, exact arithmetic, or something any right rule gives (a unit
  at its usual value reads as usual, a flat picture stays flat, a running mean is its inputs' mean). A test that writes
  the spec's formula out again, and a golden vector, which the runtime itself recorded, show only that the code follows
  the spec: both passed while the spec was wrong (decisions 89 and 97). An expected value comes from the spec section
  the test names, never from what the code gives today.
- **A mended defect is looked for in its siblings**, before the fix is committed: the same formula, clamp or sentinel
  elsewhere in the code, and on the other long-lived branch. One that stays open gets a test marked as an expected
  failure that names its decision (`pytest.mark.xfail(strict=True, reason=...)`), which fails on the day it is mended
  and so cannot be forgotten. A sentence is not enough: decision 56 wrote one, and decision 97 mended the same defect
  three weeks later.
- **A property is tested at every level that keeps it**, not only where a defect showed it: a life across the tick
  counter's wrap for a reader, a view and a whole device; a mute that comes and goes for every kind of reader the
  spec promises it for. Decision 98's test asked the second of the reader that acts alone, and `test_age.py` the
  first of a reader and a view.
- **A change says what it touches.** Before a fix or a decision is merged, it lists the vector sets and the results
  that rest on the rule it changes, and the projects and experiments built on that rule, running ones included,
  each with a line: read again, or unaffected and why. Decision 98 took away rows that a running experiment refitted
  from. A decision takes its number when it is merged, not as a draft: two drafts were both 94.
- **Two tiers for what a firmware calls.** Every device call and port function in `n3.h` ends its line with
  `/* @stable */` or `/* @experimental */` (`spec/arithmetic.md`, the Maturity paragraph before 16b), and the Rust
  and Python faces mark their experimental methods `@experimental`. A new device call starts experimental and
  becomes stable once a project depends on it; a stable one never changes its meaning (decision 75). What is stable is in
  the Rust crate's safe face whole, whether or not a firmware of ours uses it, and what is experimental is at least within
  reach through `n3e::sys` (decision 118).
- **Spec before implementation.** A rule that a device computes goes into `spec/` before anyone implements it, in
  integers only.
- **Bit for bit.** Every runtime and binding gives the same result for every input, checked against the golden vectors
  in `spec/vectors/`. The one runtime is the C runtime; Python reaches it through `n3e.runtime`
  (the private binding `n3e._native` underneath), and the harness is `check_vectors(folder, runtime)`.
- **Pre-alpha, no version bumps** (decision 19). Formats change in place, and the vectors are regenerated in place.
  - A refactor leaves every output unchanged bit for bit. To check one, regenerate the vectors into `out/` and compare
    with `spec/vectors/`: only the manifests' dates and draft labels may differ.
  - A change that is meant to change outputs says so in its commit and in a decision.
- **n³ owns rules, a project owns its values** (decision 21). A project states what it needs in its deployment file
  (`spec/deployment.md`). n³ derives the rest, and it never substitutes a default for something left unstated. A
  finding from one project enters n³ only as a general rule whose parameters a deployment sets.
- **Every default carries its source** (`spec/defaults.md`), and whether it was fitted on the float or the integer
  pipeline.
- **Experiments decide.** A consequential choice (a rule, a threshold, a weight) rests on a serial-experiments
  result named in a decision. Work passes decision 29's four questions before it starts.
- **Security waits for the hardening phase** unless a finding is critical. A finding that is not critical goes into
  the roadmap's hardening backlog.

## Robustness

How n³ is written so that it can be trusted. These rules apply to the C runtime, its
bindings and the spec. They follow the classic principles of robust programming
(M. Bishop, "Robust Programming"), adapted to a runtime that lives on small devices, listens to a radio and runs
bundles it did not build.

### Principles

1. **Paranoia: trust nothing the code did not produce itself.** Radio messages, bundles, view cards and a caller's
   arguments can all be wrong, damaged or forged. Each one is checked before it is used.
2. **Assume the caller makes mistakes.** A NULL pointer, a count without its array, calls in the wrong order or a
   state that was never started is refused with an error, never followed.
3. **No dangerous implements.** Anything a caller can corrupt is checked before use: the view state carries a mark
   set by `n3_view_start`. When the caller owns an array, its size is passed and checked.
4. **"Can't happen" is handled anyway.** Every value that could leave its range (a sum or product, a counter, a length)
   has a bound in the spec, and that bound is enforced at the boundary, when a bundle is opened or a message is read.
   Where the spec says so, a value saturates or wraps on purpose.
5. **Fail safe, and fail whole.** A refused call changes nothing: a refused tick leaves the view as it was. A
   damaged bundle is refused, not half loaded.
6. **Bounded resources.** The device runtime uses no dynamic memory: every buffer is the caller's or has a fixed
   size. Every loop is bounded by a size that the bundle declared and the runtime checked.
7. **Determinism.** Devices use integer arithmetic only. Every implementation gives the same result, checked bit for
   bit against the golden vectors.

### Rules for new code

- Check every pointer, length and count at the public boundary. Return an error: never crash, never change half of
  anything.
- Check arguments before computing anything from them, even an address.
- A function that walks a message or a bundle checks it itself, rather than trusting that its caller did.
- An integer sum or product that could leave its type, an int64 one too, gets a bound in the spec that names the
  sizes it holds for (units, features, classes, views). A size that a bundle or a message brings is checked against it
  there; a size that a constant fixes stops the build (`#error`) when it outgrows it. The bound is tested at its edge,
  with the worst data, not typical data.
- A bound keeps a value in its type, not right. Each clamp, and each counter that stops or wraps, says in the spec what
  the value means from there on, and whoever reads it is tested there: the offset at its cut, the tick counter across
  2^32. No value a count or a time can take also means "none" or "never": that is kept apart.
- Changing or lifting a size means working out again every bound that rests on it, on 32-bit targets too.
- Nothing walks bytes it has not checked. Every index comes from a size that was checked.
- New error cases get a test before the code. New parsers get fuzzed (add them to `test_robust.c`).
- The device runtime has no dynamic memory, no recursion and no unbounded loops.
- Keep `make -C runtime analyze` silent. A finding is fixed, or explained in the code where it is suppressed.

### Where the checks are

| Where | What is checked |
| --- | --- |
| Bundles (`n3_*_open`, `n3e.bundle.read_bundle`) | Magic, version, section lengths, alignment, shapes that fit together, the runtime's limits (`N3_ERR_UNSUPPORTED`), means within the range of z, projection shifts, and **every bias against its accumulator**, so that no int32 sum can overflow (`arithmetic.md`, sections 7 and 12); a view of at most 1,024 units, for the same reason, and one no radio frame carries (section 11) without peers |
| Fronts (`n3_front_open`, `n3_front_run`, `n3e.front`) | It runs n³'s operations or a core the runtime was built with (`N3_ERR_UNSUPPORTED` otherwise), a well-formed name, the blob's SHA-256, a header equal to what the blob declares, declarations within the contract (including state bytes). At every step, each unit must lie within its port's declared range. A front that breaks this fails the step (`N3_ERR_FRONT`), never the runtime. The view's card then flags the front until the view changes front (`front.md`, 4) |
| A core and its intake (`n3e.core`, `n3_core.c`, `n3e.firmware`) | One `N3_CORE` declared under the file's name, a struct whose every member is of a type n³ fills, and a `.step`; the same names in the class and the struct, each value one its number holds; settings the core does not refuse; it compiles from its own file and headers under n³'s warnings. In C: a blob read within its length, sizes a device has, no unit below 0. The folder for a firmware: every device's whole before any is written, no file the build did not write overwritten, nothing outside the folder removed whatever its list says |
| Messages (`n3_message_check`, `n3_receiver_hear`, `n3_calibration_read`) | Length, kind, port sections, unit counts against the sender's table. Anything malformed is `N3_ERR_MESSAGE`, anything unusable `N3_ERR_IGNORED`. Functions that walk a message check it first themselves |
| The tick (`n3_view_step`, or `n3_view_sense`, `_listen` and `_finish`; `ViewRuntime`) | Arguments before anything changes; buffer sizes; the state's start mark; the three calls in their order, a tick opened once and finished once (`N3_ERR_STATE`); NULL slots in the heard list are skipped; the frame's shape and type (Python) |
| Maintenance (`mute`, `unmute`, `recalibrate`, `publish`) | Arguments and state; senders the view does not listen to (`N3_ERR_MISSING`) |
| Heartbeats (`n3_heartbeat_check`, `n3e.rhythm.parse_heartbeat`) | Kind, a count of 1 to 13, an exact length of 9 + 18 n bytes, no sender listed twice. A view or reader reads entries only from a checked heartbeat |
| A device bundle (`n3_device_needs`, `n3_device_open`, `n3e.bundle.read_device_bundle`) | The block the caller gives: shorter than the bundle needs (`N3_ERR_BUFFER`) or not aligned to 8 (`N3_ERR_ARGUMENT`), refused with nothing written and `*device` unchanged; counts within the format's limits (`N3_ERR_UNSUPPORTED` beyond them), names of 1 to 31 bytes padded with zeros and distinct, parts in ascending sender id and none the device's, every output decided by exactly one reader, every PART a valid bundle of its kind and its sender, every view with its SAMPLER; the refusal record, when given, says what was checked, the part and the byte (16h) |
| A snapshot (`n3_device_snapshot`, `n3_device_load`, `DeviceLoop.snapshot`, `DeviceLoop.load`, `n3e.snapshot`) | A scope of 0 or 1 and an `out` long enough (`N3_ERR_ARGUMENT`). A load of either scope checks, before anything is taken: the length, the SHA-256 of the whole, the magic, the version, the scope, the reader and view counts, the bundle's fingerprint, every readout's weights, biases and rebasing within their ranges and its zeros, every reader's statistics of their shape and within 16f's and 16l's bounds, and for a local snapshot every field of the days within what health's record can give (`arithmetic.md`, 16i and 16k). A refused snapshot changes nothing, and the refusal record, when given, says which check stopped it (16i). The statistics a device refits from live in the device, empty at open; the refit refuses a solve that leaves its bound (16f) |
| The device loop (`n3_device_tick`, `DeviceLoop`) | Every input wired before a tick (`N3_ERR_STATE`); a feedback handle within range, and of the call's kind (a press, a target or a side); `taught` and a reference only for an output that acts, a reference at one input only at an input its reader hears; a feedback source of the wrong kind for its output in the DEVICE section (`N3_ERR_BUNDLE`); a refused part's tick sends nothing and the rest of the tick runs; an acting reader's block within 16l's bounds, or the whole load is refused |
| A reader that acts (`n3_acting_*`, `n3_rows_check`, `Reader`) | An ACT section only beside LEARNING's kind acts, with a gate's window, one class, an empty readout and at most 256 features; a range within ±32,767, a safe value within it, a slew and a side step within it (`N3_ERR_BUNDLE`); a target within the range, a side of ±1, taught only while teaching and with rows, a reference only while acting, at one input only with the reference set and at a group it has; kept rows of its shape and within what folds give (`arithmetic.md`, 16l), or they start empty; a refit that leaves its bounds is refused and the readout kept |
| The reader (`n3_reader_open`, `n3_reader_step`, `n3_reader_step_own`, `Reader`) | A RECEIVER section with classes, and a RESOLVER section with heartbeat ticks ≥ 1; its senders and their kept messages in memory its caller gives, sized by `n3_reader_state_bytes`; arguments and the state's start mark, as for a view; a view's codes from memory only for a sender of its table with as many units; at most 4 known readers, kept in a fixed array; a reader of steps reads at most 4,096 features, a natural one 128 (`N3_ERR_BUNDLE`) |
| The device's Rhythm Machine (`n3_rhythm_start`, `RhythmMachine`, `Device`) | 1 to 253 hosted senders in ascending order, none with the device's id, and heartbeat ticks ≥ 1, in memory its caller gives (`N3_RHYTHM_BYTES`). A sender it does not host is refused. A heartbeat gets one card per hosted sender and goes in frames of at most 13 |
| Errors (`n3.h`) | `N3_ERR_BUNDLE`, `UNSUPPORTED`, `MISSING`, `BUFFER`, `MESSAGE`, `IGNORED`, `ARGUMENT` (a NULL pointer or a count without its array), `STATE` (a state never started, or overwritten), `FRONT` (a front's step failed or broke its ranges). A function that returns nothing does nothing when given NULL |

### How they are checked

Every change runs these checks, the C and Python ones in the project's podman image without network (`tools/run.sh`),
the Rust ones and the page's on the host. `tools/check.sh` runs them all and prints a line for each, its log in `out/logs`
(`tools/check.sh quick` leaves out the long fuzz and the micro:bit build). It has three parts, `c`, `python` and `rust`:
CI runs each on a machine of its own, and `tools/check.sh c` runs one here. The fixtures are committed; only
`tools/make_fixtures.py` regenerates them, from a folder of trained cores named by `N3_EVIDENCE`.

| Check | Command | What it catches |
| --- | --- | --- |
| Golden vectors | `make -C runtime test`, `pytest python/tests` (the C runtime, directly and through the binding) | Any difference from the vectors, bit for bit |
| The binding | `python/tests/test_binding.py` | A struct cffi lays out otherwise than gcc, a constant that is not the header's |
| The Rust binding | `cargo test` in `rust/` | A struct bindgen lays out otherwise than the C compiler, a constant that is not the header's, a front's set that differs through the binding, a call or a field of a tick marked `@stable` that the safe face lacks |
| The Rust crate | `rust_package` in `tools/check.sh` | A crate that does not build from its published files alone: `n3e` carries the runtime's C (`include` in its manifest) |
| The firmware's folder | `python/tests/test_firmware.py`; `built` and `rust_built` in `tools/check.sh` | A folder `n3 build` writes that does not compile with nothing else at hand, in C and through the Rust binding, or whose device decides otherwise than the builder's runtime |
| A page's device | `tools/web.sh`; `web_build` and `web` in `tools/check.sh` | n³ in WebAssembly that does, sends, learns or holds inside anything other than n³ here, on four projects' lives and the device loop's golden vectors; a reading or a word that is no whole number, taken as another |
| The guide | `python/tests/test_guide.py`; `tools/guide.py --write` puts in what its commands print now, to be read before it is kept | A step of `docs/guide.md` that no longer builds, prints something else or no longer shows what it claims |
| Device guards | `make -C runtime test` builds every test also with `-DN3_DEVICE_GUARDS` (the sanitised build): 64 guard bytes between a device's regions and after the last, looked at by every `n3_device_*` call, which aborts on damage | A write past a region of the device's block (decision 68) |
| Sanitisers | `make -C runtime test` builds every C test twice, the second time with AddressSanitizer and UndefinedBehaviorSanitizer; `tools/test_sanitised.sh` runs the Python tests against a library built with both | Out-of-bounds access, use after free (also of memory the binding owns), signed integer overflow, misaligned or NULL access |
| Feedback from other tasks | `make -C runtime test` runs `runtime/tests/test_handoff.c` a third time under ThreadSanitizer: a thread gives every kind of feedback call at random moments while `device_act_v1` ticks, and the handoff alone takes 200,000 calls given as fast as they come, and adds up as many | A race on what a feedback call hands over; a call lost or taken twice, or a value taken with another call's count (16d) |
| Frozen formats | `python/tests/test_frozen_formats.py`; before a stable release, `tools/freeze_formats.py --check` (`release.yml`) | A runtime that no longer runs a frozen release's vector sets, takes back their snapshots as written or reads its project files; a stable release whose format versions are not frozen (decision 85) |
| Meaning and age | `python/tests/test_meaning.py`, `test_running_mean.py`, `test_age.py`, `test_reader_examples.py`'s mute that comes and goes; `runtime/tests/test_device.c`, every device set again with its tick counter wrapping mid-life | A rule its formula's tests pass and that gives a wrong value; a device that behaves otherwise once its tick counter wraps |
| Misuse tests | `runtime/tests/test_robust.c`; `python/tests` | NULL arguments, blank states and wrong frames are refused, with nothing changed |
| Fuzzing, short | `runtime/tests/test_robust.c`, in every test run | Deterministic: 3,000 damaged view bundles, 3,000 forged fronts (blob changed, digest recomputed, so the graph's parser and kernels are reached), 3,000 damaged reader bundles of each kind (an acting one ticked, given targets and sides, taught and refitted), for two devices (`device_v1`'s, and `device_act_v1`'s with an output that acts), each given presses, targets, sides, taught and references between ticks: 3,000 damaged device bundles (half in the DEVICE section) opened and ticked, 3,000 damaged snapshots of each scope (half resealed, so a good digest hides the damage, a third of the local ones damaged in the days alone) taken back or refused with nothing changed; 300 sets of examples' statistics within their bounds but of no rows taken back through a snapshot and refitted, and 20,000 damaged, random or heartbeat-shaped messages heard by a view and a reader |
| Fuzzing, long | `make -C runtime fuzz` (`FUZZ_SEEDS="..."` to choose the seeds) | 20,000 bundles of each kind and 60,000 messages per seed |
| Static analysis | `make -C runtime analyze` (GCC `-fanalyzer`) | Leaks, NULL dereferences, uninitialised values, on every path |
| Warnings | every C build: `-Wall -Wextra -Wpedantic -Wshadow -Wstrict-prototypes -Wcast-qual -Wconversion -Werror` (the address and undefined-behaviour builds without `-Wsign-conversion`, which their instrumentation misfires) | Questionable code does not build, such as a value narrowed unsaid (an explicit cast is not looked at). Where someone else compiles it, installing the Python package or using the Rust crates, a warning stops nothing (`setup.py`, `rust/.cargo/config.toml`) |

## Running

Everything runs in a podman image (`localhost/n3-env`: a public Python image plus a C toolchain and
`tools/requirements.txt`), without network. Without podman, run the same commands directly, with `PYTHONPATH=python`
and Python (numpy, cffi, pytest, scipy), gcc and make. `tools/run.sh` puts `python/` on the Python path; `n3e._native`
builds the shared library it loads (`make -C runtime lib`, into
`out/`) on first use.

```
podman build -t localhost/n3-env -f tools/Containerfile tools  # once; the only step that downloads
tools/check.sh                                                 # every check below and the Rust ones, a line each
tools/run.sh tests tools/test_python.sh                        # the Python tests, N3_JOBS files at a time (4)
tools/run.sh tests python -m pytest -q -p no:cacheprovider python/tests/test_reader.py   # one file of them
tools/run.sh sanitised tools/test_sanitised.sh                 # the same tests, the C library under the sanitisers
tools/run.sh web_build tools/web.sh build && tools/web.sh check # n³ in WebAssembly; the check needs clang, wasm-ld and node
tools/run.sh c_tests make -C runtime -j4 -O test               # also: make -C runtime analyze, make -C runtime fuzz
tools/run.sh check python -m n3e check                          # the vectors on the C runtime, through the binding
tools/run.sh derive python -m n3e derive python/n3e/starter/n3.toml   # what n³ derives from a project's file
tools/run.sh accuracy_slice python tools/accuracy_slice.py     # float against integer, on the fixtures
tools/run.sh make_vectors python tools/make_vectors.py         # then copy out/vectors/* to spec/vectors/
```

The Rust crates build on the host, as ESP-IDF does, with the toolchain `rust/rust-toolchain.toml` pins (rustup fetches
it), into `out/rust`: `cd rust && cargo test`.

### On the board

ESP-IDF v6.0.2 runs on the host, not in the image. The firmware in `runtime/apps/esp-idf` runs on any ESP chip;
`N3_APP` chooses which one to build:

- `conformance`: the C tests on the board, against the vectors in its `vectors` partition: the sets those tests read,
  listed as `N3_BOARD_SETS` in `main/CMakeLists.txt` (`test_conformance.py` checks the list against the tests and the
  partition). Each result line starts `n3-conformance:` and gives the least free stack.
- `bench`
- `soak`: logged with `tools/serial_log.py` and summarised with `tools/soak_report.py`, both on the host.

```
B=out/esp32s3-conformance
idf.py -C runtime/apps/esp-idf -B $B -D SDKCONFIG=$PWD/$B/sdkconfig set-target esp32s3
idf.py -C runtime/apps/esp-idf -B $B -D SDKCONFIG=$PWD/$B/sdkconfig -D N3_APP=conformance build
idf.py -C runtime/apps/esp-idf -B $B -D SDKCONFIG=$PWD/$B/sdkconfig -p /dev/ttyACM0 flash
```

The BBC micro:bit v2's firmware (`rust/apps/microbit`, Rust over the same C) runs the fronts' sets from flash, checks
every struct's layout as the board's compiler gives it, and times each step; `probe-rs` flashes it, prints its
`n3-conformance:` lines and returns its exit code. `N3_SETS="<set> ..."` chooses the sets (all of the fronts'
fit its flash):

```
cd rust/apps/microbit && cargo run --release
```

Vector paths (folder and name) must stay within the 64 characters the firmware allows SPIFFS. The image builder
accepts a longer path, but the board cannot read it, so `test_conformance.py` checks every path.

## Layout

```
spec/        arithmetic.md, protocol.md, bundle.md, front.md (the front's contract), ops.md, deployment.md, defaults.md,
             fronts/ (the rules of the fronts n³ ships as graphs: conv, leaky-bank), critics/ (the rules of the
             critics n³ ships: reward), vectors/ (the golden vectors every runtime reproduces)
runtime/     the C runtime: n3/ (include/n3.h, include/n3_core.h for a project's cores and critics, src/, cores/, empty here and a
             device's in the folder n3 build writes, CMakeLists.txt for ESP-IDF and CMake), ports/ (n3_port: what every
             OS's port shares; n3_freertos), web/ (a device for a web page: n3.js, what compiles the C for it, its check), tests/, Makefile, n3_flags.cmake, apps/esp-idf/ (n³'s firmware for any ESP chip)
python/n3e/   the builder: v1 (Intake, Reader, Critic), project (a project built from its files, its device bundles),
             intakes/ (the intakes n³ ships: conv, leaky_bank, which a project names as n3/intakes/<name>; their rules in
             spec/fronts/), critics/ (reward, n³'s own critic by itself and its settings, its rule in spec/critics/),
             deployment, derive, build, view, bundle, quant, layout, front, message, calibration; core (C of a
             project's own, a core or a critic: read, compiled, run), firmware (the folder a build writes for a device), pack (a device's pack);
             the public runtime and its private binding: runtime, _native; the bundle parts: parts;
             the builder's constituents: receiver, policy, rhythm, alarm, monitor, reader, health; the command: cli (python -m n3e); the harness: conformance
python/tests/
rust/        the Rust binding over the C runtime: n3e (the public face, as n3e.runtime is in Python: safe, no
             allocation; n3e::sys underneath, as n3e._native: the runtime built for the target, with the device's block from N3_PROJECT and
             N3_DEVICE, its bindings generated from n3.h), n3e-check (vector cases through n3e, no allocation, host and boards; not published),
             apps/microbit (the BBC micro:bit v2's conformance firmware)
fixtures/    trained cores and data the tools use (2.7 MB; sources and licences in fixtures/README.md)
tools/       run.sh (podman, no network), check.sh, test_python.sh, test_sanitised.sh, web.sh (with web_vectors.py and .mjs), Containerfile, data.py, accuracy_slice.py, make_vectors.py,
             make_fixtures.py, vector_projects/ (the projects the device's vectors are built from, which the tests build too),
             serial_log.py, soak_report.py; set_version.py (a release number in every place that states it,
             each in its tool's notation); release_notes.py (a release's notes, from CHANGELOG.md); freeze_formats.py (a release's formats kept for every later runtime,
             spec/frozen/); build_wheel.sh (a release's wheel, for the machine's processor) and
             check_installed.sh (the package, installed), and release_tarball.sh
             with check_tarball.sh (the release's source tarball)
out/         logs and generated files (not versioned)
```

## Branches and releases

Two long-lived branches, as Linux has its mainline and `linux-next`:

| Branch | What it is | What lands there |
| --- | --- | --- |
| `main` | the release line: the 0.N releases, then 1.0 and what follows | fixes, release work and the release's tags; every commit passes CI |
| `next` | where the release after the one on `main` is put together | features and research that enter n³ for that release, each from a branch of its own |

- A branch of work starts from `next` (or from `main` for a fix) and merges with `git merge --no-ff`, so that the commit
  that brings in a decision stays one commit in the history. The branch is deleted once merged.
- A fix lands on `main` first and is merged into `next`, so that `next` never lags. A feature never lands on `main`
  until its release is cut.
- A release is cut when `next` merges into `main` and `main` is tagged; the next `next` starts from that tag. Release
  numbers follow `docs/ROADMAP.md`, "Releases and the stable boundary": 0.N until 1.0 (decision 87). A release is
  named by what it holds, so the branch is named `next`, not by a number.
- A tag drafts the release (`release.yml`): its notes from `CHANGELOG.md`, wheels, sources, checksums. Publishing the draft starts `publish.yml`, which sends
  the same files to PyPI once a reviewer of the environment `pypi` approves. A version sent there is never replaced: a mistake
  is yanked, and the next number released. The Rust crate goes to crates.io from the tag, by hand:
  `cd rust && cargo publish -p n3e`.
- At 1.0, `main` becomes `stable`. When a stable release is replaced, the one before keeps a branch of its own for its
  fixes, named by its number (`1.0.y`, as Linux's stable trees are), and the documents call it `oldstable`.
- CI runs on pushes to `main` and `next`, except a push that only changes documents (`paths-ignore` in `ci.yml`), and on
  every pull request. Nothing of the experimental tier moves to the stable boundary except by a release.
- An experimental part (a call or a key marked `@experimental`) lands on `next` like any other; whether it becomes
  stable is decided at the release that holds it.

### The changelog

`CHANGELOG.md` is for someone who uses n³ and never read its code. **It is changed only when a release is being prepared, when the
maintainer asks for it**, never along with a change: a commit says what it did in its own message, and `docs/decisions.md` why. The
release's section is then written at the top, whole, from the commits and decisions since the last tag (`git log <tag>..next`),
keeping what a user would notice; a fix that comes in before the tag is added to it. The sections of releases already out
stay as they are. A section has, in this order:

- **What the release is**, in a sentence or two: what it lets someone do that they could not, and how far it can be relied on.
- **New**: the name, *(experimental)* when it is, then what a person can now do with it, not how it is built.
- **Fixed**: what went wrong as they would have met it, a wrong value above all, and what happens now. Not the cause.
- **Moving from** the release before: what to change, where, old name and new, an item each, with what is silently ignored if
  it is left; and whether the bundles are to be built again. What a fix now refuses is here too.
- **The boards** it was checked on.

No decision numbers, no experiments, no commit lists, and no word that only n³'s documents explain. Whole links, since the same
text is the release's page.

## Commits and writing

- Commit messages are conventional (`feat:`, `fix:`, `docs:`).
- Never commit `.vscode/` or `out/`.
- **Writing**:
  - no em-dashes;
  - lowercase file names;
  - literature cited from memory is marked as such.
- **Comments**: delete any that restate the code, and keep the rest to one or two dense lines.
