# n³ front contract (v0, draft)

Status: draft 2 (28 Nov 2026), decisions 30, 32 and 33. A node's **front** turns what it senses into **units**; everything from
the units on is n³'s (`arithmetic.md`, 5 onward). A front is a **plug-in**: anyone can write one, and a runtime runs
it once it is registered, with no change to n³. n³ holds no front in its own rules; the plug-ins it ships (conv, and
later the leaky bank and random features) are registered like any other, each with its rule under `spec/plugins/`
and its vectors under `spec/vectors/` (conv: `conv_v1`).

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
n³ stores, versions, hashes and rolls back the blob without reading it. A front's identity is its plug-in's name and
version and the SHA-256 (FIPS 180-4) of its blob: same identity, same behaviour. The digest also tells a damaged blob
apart (section 4); it is not a signature, which the bundle's security will add.

## 2. What a plug-in declares, for given parameters

| Declaration | Meaning |
| --- | --- |
| input shape | height, width and channels of the unsigned bytes it takes per step (a scalar stream's window, an image), each 1-255 |
| ports | for each port, in ascending port id from 1 to 254 (`protocol.md`, 2): its units (1 or more) and the largest value a unit can take (1 to 2³¹ − 1) |
| scratch bytes | the working memory a step needs, which the runtime provides |
| cost | the worst-case operations of one step, as the plug-in counts them; 0 = not stated (the measured worst tick decides) |

The declarations follow from the parameters alone: the same blob always declares the same.

## 3. What a plug-in provides

- **open(blob) → parameters and declarations.** Reads the blob, refuses one that is malformed or that could break the
  guarantees below (for example an accumulator that could overflow), and gives the declarations of section 2.
- **step(parameters, input, scratch) → units.** For input bytes of the declared shape, the units of every port, in
  declared order. It must be:
  - **deterministic:** the same parameters and input give the same units, in every runtime it claims;
  - **integer at its output:** each unit an integer u with 0 ≤ u ≤ its port's largest value;
  - **bounded:** it writes only to the scratch and the units it is handed, allocates nothing, and keeps no state
    between steps unless its declarations include it (a stateful front is not specified yet: section 6).
- **propose(seed) → blob** (optional): parameters for a new candidate front of this plug-in, from a 32-bit seed, for
  membership to try (`docs/architecture.md`, 6.5). Not specified further until membership is.
- **learn(target, ...)** (optional): reserved; not specified until a run shows that changing a published front pays
  on a device.
- **vectors:** blobs, inputs and the units they must give, in the layout of section 5.

## 4. What n³ checks

| When | Check | On failure |
| --- | --- | --- |
| a bundle is opened | the FRONT section's header (`bundle.md`, 2) names a registered plug-in and version | refused as unsupported, naming the plug-in |
| a bundle is opened | the SHA-256 of the blob equals the header's | refused as damaged |
| a bundle is opened | the plug-in opens the blob, and its declarations equal the header's (input shape, ports, scratch bytes, cost) | refused as damaged |
| a bundle is opened | every declared port fits the runtime's limits (units, ports) | refused as unsupported |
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

The conformance harness opens each blob, runs every input and compares every unit, in each runtime.

## 6. Not yet specified

**Samplers**: a sampler will be a plug-in under this contract whose one output is bytes of a declared shape, the
encoder's input, and the FRONT section will carry its identity (name, version, digest) and blob before the encoder's.
Many samplers keep state (a frame difference keeps the last frame), so they come with stateful fronts.

Stateful fronts (a leaky bank keeps its integrators between steps: its state and how the shadow and canaries treat
it), the input kinds a deployment names (`deployment.md`: which plug-ins can serve an input), `propose` and `learn`.
