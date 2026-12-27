# n³ front contract (v0, draft)

Status: draft 4 (3 Dec 2026), decisions 30, 32, 33 and 51; state between steps (section 6). A node's **front** turns
what it senses into **units**; everything from the units on is n³'s (`arithmetic.md`, 5 onward). A front is a
**plug-in**: anyone can write one, and a runtime runs it once it is registered, with no change to n³. n³ holds no
front in its own rules; the front it ships is `graph` (spec/ops.md), and any other front is an **operation plug-in**,
outside C code against `n3.h` alone, which a project brings as the core of an intake (section 8). The fronts n³'s
projects build, conv and the leaky bank, are graphs of its operations, built by their Python packages and documented
in `fronts/`, their rule countersigning the graph in `spec/ops.md` terms.

A front is a **sampler** and then an **encoder**: the sampler turns the sensor's bytes into the view the node sees (a
crop, one colour channel, a frame difference), the encoder turns the view into units, and the two are chosen
separately. This draft specifies the encoder; until samplers are specified (section 6), a front is its encoder and
reads the sensor's bytes as they come.

This document says what a plug-in must declare, provide and guarantee, and what n³ checks. It is normative for every
runtime and every plug-in.

## 1. What a plug-in is

A plug-in is identified by its **name** (ASCII letters, digits and `-`, 1 to 24 characters) and its **version** (a
uint16). Two plug-ins with the same name and version are the same rule: a plug-in that changes what any parameters
give takes a new version.

A node's front is one plug-in with its **parameters**: a byte string (the blob) whose meaning is the plug-in's alone.
n³ stores, versions and hashes the blob without reading it. A front's identity is its plug-in's name and
version and the SHA-256 (FIPS 180-4) of its blob: same identity, same behaviour. The digest also tells a damaged blob
apart (section 4); it is not a signature, which the bundle's security will add.

## 2. What a plug-in declares, for given parameters

| Declaration | Meaning |
| --- | --- |
| input shape | height, width and channels of the unsigned bytes it takes per step (a scalar stream's window, an image), each 1 to 65,535 |
| ports | for each port, in ascending port id from 1 to 254 (`protocol.md`, 2): its units (1 or more) and the largest value a unit can take (1 to 2³¹ − 1) |
| scratch bytes | the working memory a step needs, which the runtime provides |
| cost | the worst-case operations of one step, as the plug-in counts them; 0 = not stated (the measured worst tick decides) |
| state bytes | the memory the front keeps from one step to the next, which the runtime holds for it (section 6); 0 for a front that keeps none |

The declarations follow from the parameters alone: the same blob always declares the same.

## 3. What a plug-in provides

- **open(blob) → parameters and declarations.** Reads the blob, refuses one that is malformed or that could break the
  guarantees below (for example an accumulator that could overflow), and gives the declarations of section 2. A
  runtime that holds parameters in a fixed room (C) tells open its size, and open refuses parameters beyond it. The
  parameters may point into the blob, which outlives the front, but never into themselves: a runtime may move an
  opened front (Rust does).
- **start(parameters, state)** (a front with state bytes): writes a fresh state (section 6).
- **step(parameters, input, scratch, state before, state after) → units.** For input bytes of the declared shape,
  the units of every port, in declared order, and, for a front with state bytes, the state after the step. It must
  be:
  - **deterministic:** the same parameters, state and input give the same units and state, in every runtime it
    claims;
  - **integer at its output:** each unit an integer u with 0 ≤ u ≤ its port's largest value;
  - **bounded:** it writes only to the scratch, the state after and the units it is handed, allocates nothing, and
    keeps nothing between steps but the state it declares.
- **propose(seed) → blob** (optional): parameters for a new candidate front of this plug-in, from a 32-bit seed, for
  membership to try (`docs/architecture.md`, 7.2). Not specified further until membership is.
- **learn(target, ...)** (optional): reserved; not specified until a run shows that changing a published front pays
  on a device.
- **vectors:** blobs, inputs and the units they must give, in the layout of section 5.
- **the plug-in list's size** (C): `n3_plugins_t` starts with its size as compiled (`N3_PLUGINS_SIZES`, the same
  precedent as the record's sizes below), and a runtime refuses a list whose size is below the list's at 1.0
  with `N3_ERR_ARGUMENT`, changing nothing; a larger list's known fields are read at their offsets when the rest
  is zero, and refused with `N3_ERR_UNSUPPORTED` otherwise, since it asks for what this runtime cannot honour (as
  `openat2` refuses with `E2BIG`).
- **its record's sizes** (C): a plug-in is compiled apart from the runtime, against an `n3.h` that may be older or
  newer. Its record starts with the size of the record and of the declarations as it was compiled
  (`N3_FRONT_PLUGIN_SIZES`), and these two stay first in every version of `n3.h`, so any runtime can read them. A
  runtime offers only a plug-in whose sizes are its own: one compiled against another layout is refused as not
  offered (`N3_ERR_UNSUPPORTED`), never read at the wrong offsets. The record's other fields are set by name, so a
  field added at its end leaves a plug-in's source valid.

## 4. What n³ checks

| When | Check | On failure |
| --- | --- | --- |
| a bundle is opened | the FRONT section's header (`bundle.md`, 2) names a registered plug-in and version | refused as unsupported, naming the plug-in |
| a bundle is opened | the SHA-256 of the blob equals the header's | refused as damaged |
| a bundle is opened | the plug-in opens the blob, and its declarations equal the header's (input shape, ports, scratch bytes, cost, state bytes); for `graph`, n³ checks each stated value's shape, range, storage, scratch and state offsets against its own derivation (`ops.md`, 5) instead of trusting declarations | refused as damaged |
| a bundle is opened | every declared port fits the runtime's limits (units, ports); the state is held in memory sized by its bytes (`deployment.md`, "A device's block") | refused as unsupported |
| a bundle is opened | a plug-in that declares state bytes provides `start` | refused as unsupported |
| every step | every unit lies within its port's declared range | an error for that step, never a crash: the step changes nothing else, and the node's card flags the front in use until the node changes front (`protocol.md`, 5) |
| before a plug-in is trusted | its vectors give their units bit for bit in every runtime it claims (the conformance harness) | the plug-in is not registered in that runtime |
| on the board | the worst tick, measured with the plug-ins in place (`arithmetic.md`, 16d) | the deployment is refused (`deployment.md`) |

What n³ cannot check, it does not promise: a careless plug-in can still overrun a tick. The watchdog and the measured
worst tick catch it; nothing prevents it outright.

## 5. A plug-in's vectors

A directory with:

- `manifest.json`: the plug-in's name and version, and per case its blob file, its inputs file and its units file;
- per case, the blob; the inputs, n × the input shape's bytes; the units, n × the total units across ports, int32
  little-endian, ports in declared order.

The conformance harness opens each blob, runs a case's inputs in order from one fresh state (section 6) and compares
every unit, in each runtime.

## 6. State

A front may keep a state between steps (a leaky bank keeps its integrators). The state is the node's: n³ holds it with
the node's other state (`arithmetic.md`, 16d), in buffers of the declared size, and never reads it. It is not part of
the bundle and never travels.

- **A fresh state** is the plug-in's `start`, written when a front becomes the node's active front: when the node
  starts, and when a new bundle brings a new front.
- **A step is committed whole.** The plug-in reads the state before and writes the state after into a second buffer;
  n³ keeps the state after only when the step's units pass (section 4). A failed step leaves the state as it was, as
  it leaves the rest of the node.

A front with no state declares 0 state bytes and has no `start`; nothing above applies to it.

## 7. Not yet specified

**Samplers**: a sampler will be a plug-in under this contract whose one output is bytes of a declared shape, the
encoder's input, and the FRONT section will carry its identity (name, version, digest) and blob before the encoder's.
Many samplers keep state (a frame difference keeps the last frame), as section 6 allows.

The input kinds a deployment names (`deployment.md`: which plug-ins can serve an input), `propose` and `learn`.

**Carrying a state over** instead of starting fresh, at no cost per tick: at a boot, the state restored from flash
within the device's `kept_bytes` when the front is the same. Additive: a declaration and a rule, no change to the
state's layout.

## 8. Operation plug-ins, and cores

A computation n³'s operations cannot say stays possible as an **operation plug-in**: outside C code against `n3.h`
alone. It provides `open`, `start` and `step` exactly as section 3 states; n³ runs it through the same checks
(section 4) and the same conformance (section 5). n³ ships none and keeps no C plug-in sources.

**A project writes only the computation, a core**: one C file that includes `n3_core.h`, named by the intake that runs it,
`core = "<name>.c"` (`deployment.md`, "Intakes"). It says at its end what it is, once, as `<name>_core`:

```c
N3_CORE(holds_t) holds_core = {
    .step = holds_step,
    .refusal = holds_refuses,
};
```

- **Its data is one struct**, the one `N3_CORE` names, `typedef struct { ... } holds_t;`, of at most 32 members, whose types say
  what each is:

| Type | What it is |
| --- | --- |
| `int8_t` to `uint32_t` | a setting, a number |
| `n3_i8s_t` to `n3_u32s_t` | a setting, an array: `at`, `count` |
| `n3_kept_i8s_t` to `n3_kept_u64s_t` | an array it keeps from one tick to the next |
| `n3_units_t` | units it gives, whole numbers from 0 up, 0 where it writes nothing; 1 to 16 names, each with a scale of its own, 4 to a port |

- **`.step`**, `void (const holds_t *, const n3_frame_t *takes)`: one tick, on the input's bytes.
- **`.refusal`**, when some settings cannot run, `const char *(const holds_t *, const n3_frame_t *takes)`: asked before the first
  tick with every count but nothing yet in what it takes, keeps and gives: NULL, or what is wrong, in words.

The struct and the functions have the names their author gives. There is no blob to read, no state to lay out and no version
to state. n³ does the rest:

- **It holds the two sides to each other**: a name one has and the other lacks, a value its number does not hold, a member
  of another type, are refused by name when the project is built.
- **It runs the core as a plug-in** of the file's name (`-` for `_`), whose version is the first two bytes of the SHA-256 of its
  files, so that C that changed is another plug-in and no firmware runs a bundle built for other C than its own. The blob
  holds the format, what is kept, taken, given and set, in the struct's order (`runtime/n3/src/n3_core.c`). The struct is filled
  from it before every tick; what is kept lies in the front's state, each array on a multiple of 8 bytes. A unit past its
  name's largest is given as the largest; a unit below 0 fails the step (section 4).
- **On the builder's machine** it compiles the core, from its own file and the headers beside it that it includes, with that
  machine's C compiler (`CC`, else `gcc`) under the warnings n³'s own C has (AGENTS.md, "How they are checked"), as
  errors, so that what the build took a firmware's compiler takes too.
- **For the firmware** it copies the files as they were compiled and lists the core beside n³'s own set (`deployment.md`,
  "What a build writes").

**A plug-in made by hand** (a blob its own code reads, a host side of its own) is compiled by whoever made it, offered
through `n3.runtime.offer` and registered with `n3.front.register`; a firmware lists it in an `n3_plugins_t` of its own.
