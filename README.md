# n³

A library for local intelligent systems on edge and tiny hardware: small nodes that share one message format,
learn locally and watch their own health. One spec, one bundle format, three implementations (Python reference,
C99 runtime, Rust `no_std` crate). N³ stands for **neuronodal network** (its three n's); in code the name
is `n3`.

Three kinds of part: a **node** perceives (one sensor stream in, one small message out, its own checks); a
**resolver** decides for the network from the messages it hears; a **device** is the hardware that hosts them, with
one radio and one clock, and its **Rhythm Machine** gives them one tick and one heartbeat. A device with one node is
a complete system; the network is an extension (`docs/diagrams.md`, section 3).

Where it is going: [docs/architecture.md](docs/architecture.md) (the direction: n³ starts at the units. A node's
front is a plug-in of any kind under one contract; a project states its inputs, outputs, feedback, timing and
budget; n³ builds and runs the rest: codes, relations, the reader, health, membership and safety). Where
things stand: [docs/ROADMAP.md](docs/ROADMAP.md) (what v0 is for, now and parked) and
[docs/decisions.md](docs/decisions.md) (what was decided and why). Spec sections are labelled stable or experimental.

## Documentation

Each kind of knowledge has one home, and nothing in n³ cites anything but the spec.

| What | Where |
| --- | --- |
| The rules, the authority for everything that runs | `spec/` |
| The direction and the design, current only | `docs/architecture.md` |
| What was decided and why, each record complete in itself | `docs/decisions.md` |
| What is being done, what waits | `docs/ROADMAP.md` |
| Views of the spec as it is; the coding rules | `docs/diagrams.md`; `docs/robustness.md` |
| Measurements, runs, failed and null results | serial-experiments, one series README per question |
| History | git |

Code and spec cite spec sections; where the spec says why a rule exists, it names the decision. No notebooks in
n³: a measurement goes to a series, a rule to the spec, a choice to the decisions.

## Layout

```
spec/        arithmetic.md, protocol.md, bundle.md, front.md, plugins/, defaults.md, vectors/
fixtures/    trained cores and data the tools use (2.7 MB; sources and licences in fixtures/README.md)
python/n3/   quant, layout, front, plugins/ (conv), message, calibration, node, receiver, bundle, head, policy,
             rhythm, alarm, monitor,
             liveness, maintain, adapt, shim, recorder, runtime (a node's tick), resolver, device, sim,
             conformance
python/tests/
c/           n3/ (the runtime, portable: include/n3.h, src/, CMakeLists.txt for ESP-IDF and CMake),
             plugins/ (n3_plugins: the front plug-ins n³ ships, against n3.h alone),
             port/ (n3_port: what every OS's port shares; n3_freertos: the FreeRTOS port), tests/, Makefile,
             apps/esp-idf/ (n3's firmware for any ESP chip)
tools/       run.sh (podman, no network), Containerfile, data.py, accuracy_slice.py, adapt_check.py,
             make_vectors.py, make_fixtures.py, simulate.py, viewer/index.html
out/         logs and generated files (not versioned)
```

## Running

Everything runs in a podman image (`localhost/n3-env`: the experiments' image plus gcc and make), without
network; nothing is installed on the host. The repository needs nothing outside itself: the experiments' folder
was only used once, by `tools/make_fixtures.py`.

```
podman build -t localhost/n3-env -f tools/Containerfile tools  # once; the only step that downloads
tools/run.sh tests python -m pytest -q -p no:cacheprovider python/tests
tools/run.sh c_tests make -C c test
tools/run.sh accuracy_slice python tools/accuracy_slice.py     # float against integer, on the fixtures
tools/run.sh adapt_check python tools/adapt_check.py           # protected adaptation against E1c (about 1 min)
tools/run.sh make_vectors python tools/make_vectors.py         # then copy out/vectors/* to spec/vectors/
tools/run.sh simulate python tools/simulate.py                 # a small network for one minute (seed 5; --seed N for another)
tools/run.sh simulate python tools/simulate.py --skew          # the same, each node ticking at its own phase
tools/run.sh simulate python tools/simulate.py --seeds 10      # seeds 1-10 in parallel: mean and spread per phase, checks passed (about 5 min)
```

The simulation (`python/n3/sim.py`, scenario in `tools/simulate.py`) writes `out/sim/trace.js`; open
`tools/viewer/index.html` in a browser to replay it (no server needed; `#t=300&n=2` jumps to a tick and a node).

## Rules

Tests are written before the code. A rule that a device computes is specified in `spec/` before it is
implemented, in integers only. Every default carries its source and whether it was fitted on the float or the
integer pipeline. The code follows the robustness rules in [docs/robustness.md](docs/robustness.md): trust no input,
refuse a caller's mistakes without changing anything, bound every value, and check it all with sanitisers, fuzzing
and static analysis (`make -C c analyze`, `make -C c fuzz`).

## Licence

The code, the spec and the documentation are licensed under the [Apache License 2.0](LICENSE), copyright SCOPE
MACHINE. The data in `fixtures/` and `spec/vectors/` is derived from MNIST and from the Free Spoken Digit Dataset and
is shared under CC BY-SA, as those datasets require ([NOTICE](NOTICE), [fixtures/README.md](fixtures/README.md)).
