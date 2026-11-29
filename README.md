# n³

A library for local intelligent systems on edge and tiny hardware: small nodes that share one message format,
learn locally and watch their own health. One spec, one bundle format, three implementations (Python reference,
C99 runtime, Rust `no_std` crate). N³ stands for **neuronodal network** (its three n's); in code the name
is `n3`.

Three kinds of part: a **node** perceives (one sensor stream in, one small message out, its own checks); a
**resolver** decides for the network from the messages it hears; a **device** is the hardware that hosts them, with
one radio and one clock, and its **Rhythm Machine** gives them one tick and one heartbeat. A device with one node is
a complete system; the network is an extension (`docs/diagrams.md`, section 2).

Where it is going: [docs/architecture.md](docs/architecture.md) (the direction: n³ starts at the units. A node's
front is a plug-in of any kind under one contract; a project states its inputs, outputs, feedback, timing and
budget; n³ builds and runs the rest: codes, relations, the reader, health, membership and safety). Where
things stand: [docs/ROADMAP.md](docs/ROADMAP.md) (what v0 is for, now and parked) and
[docs/decisions.md](docs/decisions.md) (what was decided and why). Spec sections are labelled stable or experimental.

## Documentation

The rules are in `spec/`, the authority for everything that runs, and [docs/diagrams.md](docs/diagrams.md) draws
them. Measurements and results live in serial-experiments, one series per question. [AGENTS.md](AGENTS.md) is for
anyone working on n³, people or agents: where each kind of knowledge goes, the rules for the spec and the code,
robustness, the layout, and how to run the tests, the simulation and the board.

## Licence

The code, the spec and the documentation are licensed under the [Apache License 2.0](LICENSE), copyright SCOPE
MACHINE. The data in `fixtures/` and `spec/vectors/` is derived from MNIST and from the Free Spoken Digit Dataset and
is shared under CC BY-SA, as those datasets require ([NOTICE](NOTICE), [fixtures/README.md](fixtures/README.md)).
