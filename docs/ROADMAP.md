# n³ roadmap

What is open and what waits. The design is in `docs/architecture.md`, the reasons in `docs/decisions.md`, the rules in
`spec/`, and what has been done in git.

## 1.0: one robot that acts, on n³'s own runtime

Decisions 66 and 72: one device drives a simulated robot, taught by a demonstration, corrected at once and by the side
of its mistakes, a dead sensor muted within the day and taken up, rebased only while the world has moved, and copied to
other units, all through the device loop.

## Releases and the stable boundary

Pre-alpha (decision 19) ends at 1.0, when n³ passes a stated test rather than by drift (decision 87): a project
outside these repositories, or two of ours in daily use for a month, runs on a 0.N release without a change to the
calls marked stable.

- **Numbers** are iterative, as Linux's are, not semver: 1.0, then 1.1 for the next release whatever it holds. The
  major number changes only for a break of the stable boundary, rarely and announced.
- **Before 1.0** the releases are numbered 0.1, 0.2, 0.3 and on, tagged `v0.3.0` and drafted on GitHub as
  pre-releases. They are unstable and promise nothing: formats change in place, and the stable boundary starts at 1.0
  itself.
- **Branches**: `main` and `next` until 1.0, then `stable` and `next`, and a replaced stable release keeps a branch of
  its own for its fixes, `1.0.y` (`AGENTS.md`, "Branches and releases").
- **The stable boundary**: the bundle, the protocol, the project file and the snapshot, each versioned by a whole
  number of its own; and the calls a firmware makes (`n3_device_*` and the port it fills), as stable as a kernel's system
  calls. A runtime reads every format version since 1.0, so a new release runs an old bundle without a rebuild and
  takes back its snapshot: a board keeps what it was taught across an upgrade. A version it does not read is refused
  as unsupported, not as damaged; 1.0, and each release that changes a version, freezes its formats in
  `spec/frozen/`, which every later runtime is tested against (decision 85). The rest of the C API (views, readers
  and parts used on their own) promises nothing.
- **Stable means additive**: a call never changes its meaning. A new need gets a new call (as Linux's `openat2` beside
  `openat`), and a call that may grow options takes a sized struct whose missing fields read as zero, the old
  behaviour (decisions 62, 68 and 75).
- **Two tiers**: each device call and its spec section is stable or experimental, marked `@stable` or `@experimental`
  in `n3.h` (decision 75). An experimental call may change in any 1.x and becomes stable once a project depends on
  it. In 1.0 the acting calls, frame inputs, `_input_shape`, and health with its reads are experimental. The tick
  report holds stable fields only; the experimental facts are read after the tick through calls of their own.

What follows 1.0 is chosen from a set of candidates: much longer simulated runs of the robot, with a fleet sharing what
one unit learnt; bodies and messages between devices; and health shaped by what a failure costs.

## Open work

- **Derived settings** (decision 53): front time constants and jitter, the encoding sampler, the
  rebase time and the heard set, from the needs a project states. Until then a project states them.
- **Standard parts:** random features and the standard samplers, with `propose`; a sampler for frames; the input kinds
  an intake can serve (`front.md`, 7).
- **Readers:** newcomers taken up on their first night (decision 35); a deployment setting for when a press folds its
  moment (decision 56).
- **One table for outputs taught together** (proposed 30 Dec 2026; the maintainer is open to it, the setting's name is
  theirs to choose). Two motors of one device that hear the same views keep the same sum for every pair of features, twice.
  Only a project can say that they are always taught on the same ticks, which is what makes the two sums equal: a key such as
  `outputs.taught_with = "hip"` on the knee. Then the device keeps one count, one s and one G for them, and a c each: 97 KB
  become 50 for two motors at 150 features, and a refit factors A once for both, half its time. The rule it needs: a row is
  kept on a tick when every output of the group was told, and a target for one alone keeps none and is reported as not taken;
  the teaching ends for all at once. Refused at build: outputs that hear different views, or do not act. The bundle carries the
  group, and the snapshot one table for it, so both change format in place.
- **Relations** (`docs/architecture.md`, 8.2): one primitive for peer deviation, the cross-modal distance and the self
  predictor, a refactor that leaves every vector unchanged.
- **Health and membership:** the score's halves against a daily rhythm, and what a mute buys a reader of examples; wear's
  warning (decision 37); the classes redundant and unrelated; the report's place on the wire; growth for coverage, one
  step a night, through the guard.
- **Several devices:** links drawn at random and kept, and where the reader sits.
- **How n³ comes into a project:** the version a project was built for, stated in its `n3.toml` and checked, and the same
  between the Python package and the crate (`n3 --version` says which n³ is installed; nothing compares them).
- **Engine:** the fitting helpers that stay on the builder's side (decision 49); per-part size
  limits; a port for the micro:bit; safe Rust wrappers for the experimental calls without one, as they become stable.

## Parked

| Item | Moves when |
| --- | --- |
| Fronts that learn on the device (`learn`) | a run shows that changing a published front pays under a device's reader: none did in a closed world (`audit`, `meaning`, `gate`, `memory`) or in rendered pictures (`transfer`); next, `long-life`'s view-learning factor and real streams |
| Learned relations: the self predictor fitted on the device, relations learnt by integer LMS (bounded per tick), the delay, the surprise byte | a serial-experiments run, after `diagnosis`, shows that a learned relation adds to the structure rule's two halves (a fault they miss, or one caught within the day instead of nights later) under a reader a device could have; and integer LMS holds in fixed point over months of a recorded stream (a measurement that can run any time) |
| Views that divide across devices | membership works on two boards, and something new to the views (not only to the names) shows how a new view is learnt |
| Training a conv front from scratch on the host | an experiment needs a conv front that no existing one gives |
| Peers in fast-changing scenes (time alignment) | relations with a delay (learned relations, above) may subsume it; re-check then |
| False-alarm budget (k sd from the calibration values) | false alarms matter on a board |
| The cross-modal miss | re-measured with a learned projection (learned relations, above); the re-expression keeps today's projection, and its miss |
| Radio: ESP-NOW tests, entrainment, device-level liveness, tiers | a second board (the relations test bed) |
| Security and the final wire format | anything travels over the air |
| ESP-NN, Zephyr | a project needs the speed or the vendor |
| The change gate | energy measured on boards |
| RL beyond the bandit | after the reader learns from corrections on the board; an outside RL learner enters by the reader extension point, below |
| An importer of quantised ONNX models into graphs, narrow to n³'s operations (decision 72) | a named project brings a front trained outside n³ |
| A reader extension point, held to the front contract's checks (decision 72) | an outside learner shows on a device that it keeps those checks (a planned experiment, n³'s health on outside models); the split itself is the maintainer's |
| The vehicle and server-watcher scenarios | after relations with a delay exist |
| A night aligned to a real clock (an RTC, a gateway's time; `arithmetic.md` 17) | a project with a clock states when its night falls; until then a firmware that knows the time gives it as skipped ticks after a restart (16k) |

**Out of focus** (decision 72), not parked: no trigger brings these back short of restating the focus. General model
hosting; cloud and broker machinery in the product (MQTT export, twins, registries, OTA, fleet dashboards, LLM
labelling: a project's or a host's tooling, since n³'s duty ends at named outputs, the report and snapshot bytes); a
ROS 2 node shipped by n³ (a project's thin wrapper is its own); colony consensus, gossip and federated aggregation
as a system (43). The network built first stays, frozen, until a project whose sensors sit apart states why.

## Hardening backlog

What robustness (`AGENTS.md`) still leaves open. Security findings wait here for the hardening phase unless
they are critical.

| Item | Why | When |
| --- | --- | --- |
| Integrity of the bundle at rest: its signature verified at every start | Damage to a front's blob is caught at open by its digest (decision 32); damage elsewhere in the bundle, and any tampering, only if the structural checks notice it. Messages carry no CRC (E2c); integrity against tampering comes from the security design (signed bundles, authenticated messages) | With the security step; before anything travels over the air |
| A watchdog and the worst-case time of a tick on each board | Firm real-time: a tick that misses its deadline is dropped, a hung one must reset the view | Hardware milestone |
| Authenticated messages and signed bundles | A forged message or bundle is well-formed by construction; only keys tell it apart | Security step |
| What a bundle's signature covers | The whole bundle: the calibration, policy and alarms guard a front too; the front's digest is its identity inside it. Fronts a device proposes itself (`propose`) have no host to sign them, so the design covers them too, for example by the identity of what proposes and the seed, since `propose` is deterministic | Hardening phase, with the security step |
| Coverage of the C runtime (`gcov`, part of GCC) | To see which error paths the tests never reach | When convenient |
| A MISRA C subset, or similar | A recognised rule set for embedded C, if a customer needs it | When a deployment asks for it |
| Fuzzing guided by coverage (libFuzzer or AFL) | Finds deeper paths than random mutation | Needs a toolchain approval |
| The bounds proved by a model checker (CBMC, or Frama-C) over the device calls | The tests reach each bound at its edge with the worst data; a proof covers every input up to a stated size: no index leaves its buffer, no sum leaves its type | Needs a toolchain approval |
