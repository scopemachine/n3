<p align="center"><img src="artwork/n3-logo.svg" alt="n³" width="96"></p>

<p align="center">
  <a href="https://github.com/scopemachine/n3/actions/workflows/ci.yml?query=branch%3Amain"><img src="https://github.com/scopemachine/n3/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI on main"></a>
  <!-- <a href="https://pypi.org/project/n3e/"><img src="https://img.shields.io/pypi/v/n3e?label=PyPI" alt="n3e on PyPI"></a>
  <a href="https://crates.io/crates/n3e"><img src="https://img.shields.io/crates/v/n3e?label=crates.io" alt="n3e on crates.io"></a> -->
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-Apache--2.0-blue" alt="Licence: Apache 2.0"></a>
</p>

# n³

A flexible and efficient engine for local adaptive systems.

**[The project's page](https://labs.scopemachine.com/projects/n3)** on ScopeMachine Labs says what it is for, how it works and
what has been measured.

A project states what it senses, what it must decide or do, what feedback it can give and what each device may spend.
n³ builds the rest:

- **many cheap, fixed views** of each sensor;
- **a reader per output** that learns on the device from a little feedback, at once and again each night;
- **a health report** naming a broken sensor and, where the project asks, a mute that stops listening to it.

Everything runs in integers where the sensors are, with no cloud and no gradients. There is one runtime, in portable
C99, used from Python and Rust through bindings, and the same bundle gives the same result everywhere, bit for bit.
n³ is for small and medium systems: a single device, or a robot or body made of a few. It reads as "n cubed"; its
name in code is `n3`: the command, `n3.toml`, the C. Only the packages are called `n3e` (the engine), to install and to import,
since `n3` is another project's on PyPI and on crates.io.

## How it fits together

```mermaid
flowchart LR
    P["project file<br/>and intakes"] -->|"n3 build"| B["one bundle<br/>per device"]
    B --> R["C runtime<br/>on a board or a host"]
    F["feedback on site"] --> R
```

- A **view** perceives: one sensor stream in, one small message out, with its own checks.
- A **reader** decides one output, or drives it, from the messages it hears, and learns from feedback.
- A **device** is the hardware that hosts them, with one clock. A device with one view is already a complete system.

## Quick start

You need Python 3.11 or newer. Start a project, a lamp that learns from a button when you want it on, and try it on your
computer:

```
pip install n3e
n3 new lamp                     # n3.toml, the trial it is played, a made-up recording
n3 try lamp/n3.toml             # is it right before teaching, after, and after a restart; in how many presses
```

**[docs/guide.md](docs/guide.md) builds a whole project step by step**, from a sensor to a device that learns, survives a restart
and says when its sensor is broken. It is the one to read first, and enough alone for a first project, for a person or for a
language model asked to use n³.

To look inside n³, from its source, with `gcc` and `make`:

```
git clone https://github.com/scopemachine/n3 && cd n3
python -m venv .venv && . .venv/bin/activate
pip install numpy cffi
export PYTHONPATH=python

python -m n3e check                        # the golden vectors, on your machine
python -m n3e derive python/n3e/starter/n3.toml    # what n³ derives from a project's file
```

## A project

A project is an `n3.toml` and the files it names. An **intake** is how it takes in what a sensor says: a Python class
inheriting `n3e.v1.Intake`, run only while the project is built, which says what it takes and what it computes, from n³'s
operations or in a C file of its own beside it, its core:

```python
class Holds(Intake):                                # intakes/holds.py, which n3.toml names: intake = "intakes/holds"
    takes = Frame("touch", (1, 4, 1))
    gives = {"pressure": 4, "held": 4}
    keeps = {"ticks": 4}
    fades = {"ticks": 1}                            # over ticks the board skips: a third of it is left after 1 s
    settings = {"longest": 60}
    core = "holds.c"                                # one struct with these names, and a function that does a tick
```

n³ ships two, which a project names in the same way and with no Python of its own: `n3/intakes/leaky_bank`, for a sensor's
readings, and `n3/intakes/conv`, for frames through layers trained elsewhere.

An output may also name a reader type, inheriting `n3e.v1.Reader`. `n3 build` fits each view on its experience
(`inputs.recording`, or what the intake gives) and writes one folder per device with the device's bundle and all the C its
firmware compiles, n³'s and the project's; ESP-IDF, CMake and Rust each take that folder as it is.
[`docs/guide.md`](docs/guide.md) makes one step by step;
[`python/tests/outside/project/`](python/tests/outside/project) is the smallest with a core;
[`spec/deployment.md`](spec/deployment.md) specifies the file, the types and the folder.

```
n3 new     folder                     a small project to start from
n3 try     [n3.toml]                  its trial played to its device on this computer (--json, --runs, --trial)
n3 derive  n3.toml                    what n³ derives from a project's file
n3 build   [n3.toml]                  a folder per device in out/: its bundle and the C its firmware compiles
                                      (--firmware DIR: elsewhere; --out DIR: the bundles alone;
                                      --web: also the device for a web page)
n3 inspect view.n3b                   what a bundle holds
n3 check   [set ...]                  the golden vectors on the C runtime
n3 snapshot bundle.n3b snapshot.bin   whether a device of the bundle takes a snapshot
n3 carry   old.n3b new.n3b copy.bin --out carried.bin
                                      a copy carried into a bundle that adds views (a sensor fitted later)
```

Installed, the `n3` command is on PATH and works with no checkout beside it. The package has a wheel for Linux (glibc, x86-64
and 64-bit ARM), n³'s C library compiled inside; elsewhere, installing compiles it from the source, with `gcc` and `make`, which
is not tested. It carries n³'s C sources too, which `n3 build` writes into the firmware's folder. A project with C of its own
needs `gcc`, and `n3e.receiver.fit_readout` needs scipy (the `fit` extra).

In a checkout, `n3` is `python -m n3e` and the library is built on first use under `out/`. `N3_LIB_DIR` names a folder holding a
built one (`libn3.so`, `n3_api.h`, `n3_defines.h`) instead.

## What it costs

| Firmware | Flash | RAM |
| --- | --- | --- |
| ESP32-S3, a board learning two lights from button presses: n³'s runtime and bundle | 52 KB and 10 KB | 12 KB, everything learnt included |
| BBC micro:bit v2, a whole firmware, n³ and the app together | 91 KB of 512 KB | 18 KB of 128 KB |

No heap. [docs/runtimes.md](docs/runtimes.md) has the measurements and how they were taken.

## Status

Unstable until 1.0: the 0.N releases promise nothing, and formats change in place. Health, rewards, late presses,
messages between devices and the calls for outputs that act are experimental, as marked in
[`n3.h`](runtime/n3/include/n3.h). Nothing travels over the air yet ([SECURITY.md](SECURITY.md)).

## The repository

| Part | What it is |
| --- | --- |
| `spec/` | the rules every runtime follows, and the golden vectors in `spec/vectors/` |
| `runtime/` | the C runtime (`n3/`, with `n3.h`), its ports, tests and ESP firmware |
| `python/` | the builder, the `n3` command and the Python binding (`n3e.runtime`) |
| `rust/` | the Rust binding, safe and `no_std`, and the micro:bit firmware |
| `tools/` | vector generation, the checks |

## Documentation

| To | Read |
| --- | --- |
| see what n³ is for, with pictures and results | [its page on ScopeMachine Labs](https://labs.scopemachine.com/projects/n3) |
| build a first project | [docs/guide.md](docs/guide.md) |
| understand the design | [docs/architecture.md](docs/architecture.md) |
| know the exact rules | [spec/](spec) |
| see the boards, bindings and ports | [docs/runtimes.md](docs/runtimes.md) |
| know why something is as it is | [docs/decisions.md](docs/decisions.md) |
| see what is open | [docs/ROADMAP.md](docs/ROADMAP.md) |
| contribute | [CONTRIBUTING.md](CONTRIBUTING.md), and [AGENTS.md](AGENTS.md) for the working rules |

The spec and the decisions cite experiments by name. Those runs live in a research repository that is not public yet,
so each decision states the results it rests on.

## Licence

The code, the spec and the documentation are licensed under the [Apache License 2.0](LICENSE), copyright SCOPE
MACHINE. The data in `fixtures/` and `spec/vectors/` is derived from MNIST and from the Free Spoken Digit Dataset and
is shared under CC BY-SA, as those datasets require ([NOTICE](NOTICE), [fixtures/README.md](fixtures/README.md)).
