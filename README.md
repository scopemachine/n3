<p align="center"><img src="artwork/n3-logo.svg" alt="n³" width="96"></p>

# n³

n³ is an engine for local adaptive systems: it builds them sized to their budget. A project states what it senses,
what it must decide or do, what feedback it can give and its budget per device; n³ builds the rest: many cheap, fixed
views of each sensor, a reader per output that learns fast from a little feedback, and a device that names its broken
sensors and, where the project asks, stops listening to them. One spec and one bundle format; nodes and readers
built once, by n³'s builder, into bundles; one runtime, in portable C99, that runs them on any board and is reached
from other languages through bindings (Python's and Rust's). N³ reads as "n cubed"; in code the name is `n3`.

It is built for small and medium systems: a single device sized to its budget, or a robot or body made of a few such
devices. What that costs, measured in two real firmwares: in light-habit, an ESP32-S3 board that learns two lights
from button presses, n³'s runtime is 52 KB of flash built for size, its bundle 10 KB, and the whole device, all it has
learnt included, lives in one 12 KB block of RAM the firmware hands it, with no heap. On a BBC micro:bit v2, held, a
device that learns how it is held, takes 91 KB of the 512 KB of flash and 18 KB of the 128 KB of RAM for its whole
firmware, n³ and the app together. For that, a device gets several views of each sensor, a reader per output that
learns on the device, a nightly health report and a clock that survives restarts.
[docs/runtimes.md](docs/runtimes.md) has the measurements.

Three kinds of part: a **node** perceives (one sensor stream in, one small message out, its own checks); a
**reader** decides one output from the messages it hears and learns from feedback (readers of one task settle which
of them acts: the resolver role); a **device** is the hardware that hosts them, with one radio and one clock, and its
**Rhythm Machine** gives them one tick and one heartbeat. A device with one node is a complete system; the network is
an extension (`docs/architecture.md`, section 8).

Where it is going: [docs/architecture.md](docs/architecture.md) (the direction, in three layers: perceive, fixed
and different views of each sensor through fronts that are plug-ins under one contract; adapt, a reader per output
that learns from feedback at once and at night; keep itself, health per device, a report and a dead sensor muted).
Where things stand: [docs/ROADMAP.md](docs/ROADMAP.md) (what v0 is for, now and parked) and
[docs/decisions.md](docs/decisions.md) (what was decided and why). Spec sections are labelled stable or experimental.

## The parts

| Part | What it is |
| --- | --- |
| `spec/` | the rules, the bundle, the protocol, the plug-in contract and the operations; `spec/fronts/`, the rules of the fronts n³ ships as graphs (conv, the leaky bank); `spec/vectors/`, the golden vectors every runtime must reproduce |
| `runtime/` | the engine: the C runtime (`n3/`, with `n3.h`), the plug-in set it ships (`n3_plugins/`: `graph`), its ports (FreeRTOS), its tests and n³'s firmware for ESP chips |
| `python/n3` | the builder (a project's file to bundles), the runtime's public face in Python (`n3.runtime`, over the private `n3._native` binding to the C runtime), the bundle parts (`n3.parts`) and the `n3` command |
| `tools/` | the demo and its viewer, vector generation, the image |

```
n3 derive  deployment.toml                       what n³ derives from a project's file
n3 inspect node.n3b                              what a bundle holds
n3 check   [set ...]                             the golden vectors on the C runtime
n3 build   n3.toml [--out build]                 a project's device bundles, one file per device
```

A project's node types are Python classes inheriting `n3.v1.NodeV1`, and its `n3.toml` names an instance of one per
node (`spec/deployment.md`, "Node types"; `tools/demo/` is an example); an output may name a reader type, a class
inheriting `n3.v1.ReaderV1` ("Reader types"). In this repository the command runs as
`python -m n3` in n³'s image (`AGENTS.md`, Running). Installed (`pip install` of a checkout or of a release's source
archive; the package is not on PyPI), it is `n3-engine` and the `n3` command is on PATH: every command, `derive`,
`inspect`, `build`, `snapshot` and `check`, then works in the project with no checkout, container or `N3_LIB_DIR` to
wire up, because installing compiles the C library from `runtime/` (`make -C runtime lib`) into the package. The
installing machine needs gcc and make for that build, and the install says so when they are missing. A project's
own C plug-in builds against the headers the install carries (`n3._native.include_flags`) and is offered through
`n3.runtime.offer`, with no checkout either. From a checkout the library is still built on first use under `out/`,
and `N3_LIB_DIR` still names a folder holding a built library (`libn3.so`, `n3_api.h`, `n3_defines.h`) instead.
Only `n3.receiver.fit_readout` needs scipy, as the `fit` extra (`n3-engine[fit]`); no command reaches it.
Nothing publishes the package for you: see the release workflow.

## Documentation

The rules are in `spec/`, the authority for everything that runs, and [docs/architecture.md](docs/architecture.md)
says the design and draws it. Measurements and results live in serial-experiments, one series per question.
serial-experiments is ScopeMachine's research lab and is not public yet: the series and job names cited in the spec
and the decisions name its experiments, and each decision states the results it rests on, so the numbers are here
even where the runs behind them are not.
[AGENTS.md](AGENTS.md) is for anyone working on n³, people or agents: where each kind of knowledge goes, the rules for
the spec and the code, robustness, the layout, and how to run the tests, the demo and the board.

## Licence

The code, the spec and the documentation are licensed under the [Apache License 2.0](LICENSE), copyright SCOPE
MACHINE. The data in `fixtures/` and `spec/vectors/` is derived from MNIST and from the Free Spoken Digit Dataset and
is shared under CC BY-SA, as those datasets require ([NOTICE](NOTICE), [fixtures/README.md](fixtures/README.md)).
