# n³

A library for local intelligent systems on edge and tiny hardware: small nodes that share one message format,
learn locally and watch their own health. One spec, one bundle format, three implementations (Python reference,
C99 runtime, Rust `no_std` crate). In code the name is `n3`.

The brief and the experiments behind every default are in the evidence folder (`k-winners-take-all/n3.md`).

## State (15 Nov 2026)

Milestones 1 and 2 of the brief: the spec and the Python reference for the **vertical slice**
(input → int8 core → ports → v0 message bytes → receiver → decision).

| Part | Where | State |
| --- | --- | --- |
| Integer arithmetic (TFLite int8 conventions) | `spec/arithmetic.md` | draft 1, slice scope |
| Wire protocol, v0 ports message | `spec/protocol.md` | draft 1 |
| Bundle format: core, ports, receiver | `spec/bundle.md` | draft 1 |
| Golden vectors for the slice | `spec/vectors/slice_v1/` | 64 events, 2 senders |
| Python reference | `python/n3/` | 54 tests |
| C99 runtime, C++ wrapper, Rust crate | – | next (milestones 3 and 5) |

Measured on the integer pipeline (`out/accuracy_slice.md`): the int8 core and the integer receiver change
accuracy by −0.3 to +0.6 points against the experiments' float core with v0 messages, on six tasks.

## Layout

```
spec/        arithmetic.md, protocol.md, bundle.md, vectors/
python/n3/   quant, core, message, node, receiver, bundle, conformance
python/tests/
tools/       run.sh (podman, no network), accuracy_slice.py, make_vectors.py
out/         logs and generated files (not versioned)
```

## Running

Everything runs in the podman image of the experiments (`localhost/neuronodal-env`), without network; nothing
is installed on the host.

```
tools/run.sh tests python -m pytest -q -p no:cacheprovider python/tests
tools/run.sh accuracy_slice python tools/accuracy_slice.py     # needs the evidence folder (N3_EVIDENCE)
tools/run.sh make_vectors python tools/make_vectors.py         # then copy out/vectors/slice_v1 to spec/vectors/
```

## Rules

Tests are written before the code. A rule that a device computes is specified in `spec/` before it is
implemented, in integers only. Every default carries its source and whether it was fitted on the float or the
integer pipeline.
