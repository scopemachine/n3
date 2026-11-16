# n³

A library for local intelligent systems on edge and tiny hardware: small nodes that share one message format,
learn locally and watch their own health. One spec, one bundle format, three implementations (Python reference,
C99 runtime, Rust `no_std` crate). In code the name is `n3`.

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
