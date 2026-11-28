# Robustness in N³

How N³ is written so that it can be trusted: what the rules are, how they are checked, and what is still open.
Adopted 19 Nov 2026. It applies to every implementation (Python reference, C runtime, the Rust crate to come) and to
the spec. The rules follow the classic principles of robust programming (M. Bishop, "Robust Programming"), adapted
to a runtime that lives on small devices, listens to a radio and runs bundles it did not build.

## Principles

1. **Paranoia: trust nothing the code did not produce itself.** Radio messages, bundles, node cards and a caller's
   arguments can all be wrong, damaged or forged. Every one is checked before it is used.
2. **Assume the caller makes mistakes.** NULL pointers, a count without its array, calls in the wrong order, a state
   that was never started: each is refused with an error, never followed.
3. **No dangerous implements.** What a caller can corrupt is checked before use (the node state carries a mark set
   by `n3_node_start`). Arrays the caller owns have their sizes passed and checked.
4. **"Can't happen" is handled anyway.** Every value that could leave its range (an int32 sum, a counter, a length)
   is bounded by the spec, enforced at the boundary (when a bundle is opened, when a message is read), saturated
   or wrapped deliberately where the spec says so.
5. **Fail safe, and fail whole.** A refused call changes nothing (a refused tick leaves the node as it was). A
   damaged bundle is refused, not half-loaded. A failed canary check rolls back to the shadow front.
6. **Bounded resources.** No dynamic memory in the device runtime: every buffer is the caller's or fixed in size,
   and every loop is bounded by a size the bundle declared and the runtime checked.
7. **Determinism.** Integer arithmetic only on devices, the same result in every implementation, checked bit for
   bit against golden vectors.

## How they are applied

| Where | What is checked |
| --- | --- |
| Bundles (`n3_*_open`, `n3.bundle.read_bundle`) | Magic, version, section lengths, alignment, shapes that fit together, limits of the runtime (`N3_ERR_UNSUPPORTED`), means within the range of z, projection shifts, and **every bias against its accumulator**: an int32 sum cannot overflow (`arithmetic.md`, sections 7, 10, 12) |
| Fronts (`n3_front_open`, `n3_front_run`, `n3.front`) | A plug-in the runtime offers (`N3_ERR_UNSUPPORTED` otherwise), a well-formed name, the blob's SHA-256, a header equal to what the plug-in declares for the blob, declarations within the contract; at every step, each unit within its port's declared range: a plug-in that breaks it fails the step (`N3_ERR_FRONT`), never the runtime, and the node's card flags the front until the node changes front (`front.md`, 4) |
| Messages (`n3_message_check`, `n3_receiver_hear`, `n3_calibration_read`) | Length, kind, port sections, unit counts against the sender's table; anything malformed is `N3_ERR_MESSAGE`, anything unusable `N3_ERR_IGNORED`. Functions that walk a message check it first themselves |
| The tick (`n3_node_step`, `NodeRuntime.step`) | Arguments before anything changes; buffer sizes; the state's start mark; NULL slots in the heard list are skipped; the frame's shape and type (Python) |
| Maintenance (`check_canaries`, `rollback`, `mute`, `unmute`, `recalibrate`, `publish`) | Arguments and state; senders the node does not listen to (`N3_ERR_MISSING`) |
| Heartbeats (`n3_heartbeat_check`, `n3.rhythm.parse_heartbeat`) | Kind, a count of 1 to 13, the exact length 9 + 18 n, no sender listed twice; a node or resolver reads entries only from a checked heartbeat |
| The resolver (`n3_resolver_open`, `n3_resolver_step`, `Resolver`) | A RECEIVER section with classes and a RESOLVER section (heartbeat ticks ≥ 1); at most `N3_MAX_KEPT` senders; arguments and the state's start mark, as for a node; at most 4 known resolvers, kept in a fixed array |
| The device's Rhythm Machine (`n3_rhythm_start`, `RhythmMachine`, `Device`) | 1 to 13 hosted senders in ascending order, none with the device's id, heartbeat ticks ≥ 1; a sender it does not host is refused; one card per hosted sender for a heartbeat |
| Errors (`n3.h`) | `N3_ERR_BUNDLE`, `UNSUPPORTED`, `MISSING`, `BUFFER`, `MESSAGE`, `IGNORED`, `ARGUMENT` (a NULL pointer or a count without its array), `STATE` (a state never started, or overwritten), `FRONT` (a front's step failed or broke its ranges). Functions that return nothing do nothing when given NULL |

## How they are checked

Every change runs these, and a new rule comes with its test first (the project's rule: tests before code).

| Check | Command | What it catches |
| --- | --- | --- |
| Golden vectors | `make -C c test`, `pytest python/tests` | Any difference from the reference, bit for bit |
| Sanitisers | `make -C c test` builds every C test twice, the second time with AddressSanitizer and UndefinedBehaviorSanitizer | Out-of-bounds access, overflow of signed integers, misaligned or NULL access |
| Misuse tests | `c/tests/test_robust.c`; `python/tests` | NULL arguments, blank states, wrong frames: refused, nothing changed |
| Fuzzing, short | `c/tests/test_robust.c`, in every test run | 3,000 damaged node bundles, 3,000 forged fronts (the blob changed and its digest recomputed, so the plug-in's parser and kernels are reached), 3,000 damaged resolver bundles, and 20,000 damaged, random or heartbeat-shaped messages heard by a node and a resolver, deterministic |
| Fuzzing, long | `make -C c fuzz` (`FUZZ_SEEDS="..."` to choose the seeds) | 20,000 bundles of each kind and 60,000 messages per seed |
| Static analysis | `make -C c analyze` (GCC `-fanalyzer`) | Leaks, NULL dereferences, use of uninitialised values, on every path |
| Warnings | every C build: `-Wall -Wextra -Wpedantic -Wshadow -Wstrict-prototypes -Wcast-qual -Werror` | Questionable code does not build |

All of it runs in the project's podman image, without network (`tools/run.sh`).

## Rules for new code

- Check every pointer, length and count at the public boundary; return an error, never crash, never half-change.
- A new int32 sum gets a bound in the spec and a check where its inputs enter (bundle or message).
- Nothing walks bytes it has not checked; every index comes from a size that was checked.
- New error cases get a test before the code; new parsers get fuzzed (add them to `test_robust.c`).
- No dynamic memory, no recursion, no unbounded loops in the device runtime.
- Keep `make -C c analyze` silent; a finding is fixed, or explained in the code where it is suppressed.

## First audit (19 Nov 2026)

Fuzzing and the sanitisers found three defects, all fixed with tests:

| Defect | Cause | Fix |
| --- | --- | --- |
| `n3_message_codes` could read past a malformed message | It assumed the caller had run `n3_message_check` | It checks the message itself first |
| A damaged bundle could overflow an int32 accumulator (core, head, readout): undefined behaviour in C | Biases were not bounded | The spec bounds every bias against its sum; bundles that break it are refused in C and Python |
| `n3_node_check_canaries` took a member's address through a NULL node | The address was computed in a declaration before the argument check | Computed after the check |

Added the same day with devices and resolvers (`arithmetic.md`, sections 16b and 16c): the heartbeat check, the
resolver's open and step under the same rules as a node's, and both in the fuzzing.

Also new: `N3_ERR_ARGUMENT` and `N3_ERR_STATE`, argument checks on every public node function, the state's start mark,
NULL slots in the heard list, the frame check in Python, `make analyze` and `make fuzz`.

## Open

| Item | Why | When |
| --- | --- | --- |
| Integrity of the bundle at rest: its signature verified at every start, before the canary check | Damage to a front's blob is caught at open by its digest (decision 32); damage elsewhere in the bundle, and any tampering, only if the structural checks or the canaries notice it (`arithmetic.md` 14). Messages carry no CRC (E2c); integrity against tampering comes from the security design (signed bundles, authenticated messages) | With the security step; before anything travels over the air |
| A watchdog and the worst-case time of a tick on each board | Firm real-time: a tick that misses its deadline is dropped, a hung one must reset the node | Hardware milestone |
| Authenticated messages and signed bundles | A forged message or bundle is well-formed by construction; only keys tell it apart | Security step |
| A plug-in's buffers: `open` is handed the parameters buffer without its size | Plug-ins are code linked into the firmware, so this guards against a programming mistake, not an attacker; conv checks its own size at compile time, a plug-in that forgets would write into the node | Hardening phase, or with stateful fronts (`front.md`, 6), which change the contract anyway |
| What a bundle's signature covers | The whole bundle: the head, calibration, policy and canaries guard a front too; the front's digest is its identity inside it. Fronts a device proposes itself (`propose`) have no host to sign them, so the design covers them too, for example by the plug-in's identity and the seed, since `propose` is deterministic | Hardening phase, with the security step |
| Coverage of the C runtime (`gcov`, part of GCC) | To see which error paths the tests never reach | When convenient |
| A MISRA C subset, or similar | A recognised rule set for embedded C, if a customer needs it | When a deployment asks for it |
| Fuzzing guided by coverage (libFuzzer or AFL) | Finds deeper paths than random mutation | Needs a toolchain approval |
