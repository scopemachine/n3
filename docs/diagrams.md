# n³ in diagrams

Seven views, from the idea down to the bits. Each level adds detail to the one before it. The spec in `spec/` is
the authority; these diagrams follow it as of 16 Nov 2026.

1. [The idea](#1-the-idea): what a network of n³ nodes does
2. [The library](#2-the-library): one spec, one bundle, several implementations
3. [The network](#3-the-network): nodes, receivers and what travels between them
4. [Inside a node: one tick](#4-inside-a-node-one-tick)
5. [The integer data path](#5-the-integer-data-path): number formats from sensor to decision
6. [Maintenance](#6-maintenance): detect, roll back, adapt, re-announce
7. [The code](#7-the-code): modules and how they depend on each other

## 1. The idea

Small nodes each sense one thing and share what they sense in one common message format. Each node learns
locally and checks its own health. The network notices faults and repairs itself without a central server.

```mermaid
flowchart LR
    subgraph World
        scene["A scene: something seen and heard"]
    end
    subgraph Nodes["Small nodes, each with its own sense"]
        cam1["Imagery node"]
        cam2["Imagery node"]
        mic["Sound node"]
    end
    subgraph Use["Nodes that use the messages"]
        rx["Receiver: decides what is happening"]
        obs["Observer: records what the network did"]
    end
    scene --> cam1 & cam2 & mic
    cam1 & cam2 & mic -- "short messages, one shared format" --> rx
    cam1 & cam2 & mic -- "heartbeats with a health card" --> obs
    rx -. "learns locally from its own labels" .-> rx
    cam1 -. "watches its own health, repairs itself" .-> cam1
```

## 2. The library

A node is described as **data** (a bundle), not as code. Python designs, trains and exports it. The C runtime (and
later C++ and Rust) runs the same bundle and must reproduce the golden vectors **bit for bit**.

```mermaid
flowchart TB
    subgraph Spec["spec/ (the contract)"]
        arith["arithmetic.md: integer rules"]
        proto["protocol.md: messages"]
        bundlemd["bundle.md: a node as bytes"]
        defaults["defaults.md: every default with its source"]
    end
    fixtures[("fixtures/: trained cores and data")]
    subgraph Host["Python, on the host"]
        train["train, adapt, fit: calibration, heads, shims, projections, alarm levels"]
        export["export a node"]
        ref["reference implementation of the integer rules"]
    end
    bundle[["bundle .n3b: int8 weights, ports, calibration, head, checks"]]
    vectors[("spec/vectors/: golden vectors")]
    subgraph Devices["Runtimes, on the device"]
        c["C99: no malloc, fixed buffers"]
        cpp["C++ wrapper (planned)"]
        rust["Rust no_std (planned)"]
    end
    fixtures --> train --> export --> bundle
    Spec -. "defines" .-> ref & c
    ref -- "generates" --> vectors
    bundle --> c & cpp & rust
    vectors -- "bit-exact checks" --> c & rust
```

## 3. The network

Redundant nodes see the same scene. A receiver averages each group's messages and reads them out with its own
weights; no gradients cross the network. Each sender's heartbeats feed liveness on the listening side.

```mermaid
flowchart LR
    subgraph Imagery["Imagery group: same scene, different cameras"]
        i1["Node 1"]
        i2["Node 2"]
        i3["Node 3"]
    end
    s1["Sound node"]
    subgraph Receiver
        tables["Per-sender tables: gain, offset from published calibration"]
        mean["Mean over the senders present, per group"]
        readout["Local readout: int8 weights"]
        live["Liveness: phi accrual per sender, grouped by link"]
    end
    decision(["Decision"])
    i1 & i2 & i3 -- "ports message, 138 B, on change or surprise" --> tables
    s1 -- "ports message" --> tables
    tables --> mean --> readout --> decision
    i1 & i2 & i3 & s1 -- "heartbeat 24 B after 20 silent ticks" --> live
    i1 -- "calibration update, 3 fragments, when its core changes" --> tables
    i2 -. "peers hear each other: peer deviation" .-> i1
    s1 -. "cross-modal partner: projection distance" .-> i1
```

| Message | Size | When |
| --- | --- | --- |
| Ports (kind 1) | 138 B (imagery), 126 B (band) | On a change above θ, or when the node's own class changes |
| Heartbeat (kind 2) | 24 B: header + node card | After 20 ticks without any transmission |
| Calibration update (kind 3) | 3 fragments, at most 249 B each | When the node's code changes, or on demand |

## 4. Inside a node: one tick

What `n3_node_step` (C) and `NodeRuntime.step` (Python) do every tick, in this order (`arithmetic.md`, section 16).

```mermaid
sequenceDiagram
    autonumber
    participant S as Sensor
    participant R as Rhythm Machine
    participant C as Core (int8)
    participant H as Head
    participant M as Own checks
    participant L as Listening
    participant P as Send policy
    participant Radio
    R->>R: tick: trace id = ticks, uptime + 1
    S->>C: 14 x 14 unsigned bytes
    C->>C: conv, ReLU, pool, twice: columnar 216 + wide 36 units
    C->>M: int4 codes, then z = standardised (own table)
    C->>H: columnar units
    H-->>P: class, confidence (head margin)
    M->>M: novelty of z, alarm rule
    Radio->>L: messages heard since the last tick
    L->>M: peer mean, partner z
    M->>M: peer deviation, cross-modal distance, alarm rules
    alt first tick, or change above threshold, or class changed
        P->>R: transmitted (ports message)
        P->>Radio: ports message 138 B
    else silent for heartbeat ticks
        R-->>P: heartbeat due
        P->>Radio: heartbeat 24 B with node card
    else
        P->>R: stayed silent
    end
```

Between ticks a node keeps about 3.5 KB of state: the Rhythm Machine, three alarm states, its last z and the z it
last sent, and the listening buffers.

## 5. The integer data path

No float on the device. Every step is integer and specified to the bit, following the TensorFlow Lite int8
conventions, so ESP-NN and CMSIS-NN kernels can replace the portable ones.

```mermaid
flowchart TB
    px["Sensor: uint8 0..255"] -->|"q = p − 128"| qin["Core input: int8, zero point −128, scale 1/255"]
    qin --> conv1["conv 3x3 x12: int8 weights per channel, int32 accumulator"]
    conv1 -->|"mbqm: fixed-point multiplier + rounding shift, ReLU clamp"| a1["int8 activations, zero point −128"]
    a1 --> wide1["wide-field: int32 sum per channel"]
    a1 --> pool1["2x2 max pool"] --> conv2["conv 3x3 x24"]
    conv2 -->|"mbqm, ReLU"| a2["int8 activations"]
    a2 --> wide2["wide-field: int32 sums"]
    a2 --> pool2["2x2 max pool"] --> col["columnar: 216 units 0..255"]
    col & wide1 & wide2 -->|"code = min(15, (u × mult + round) >> shift)"| codes["252 int4 codes"]
    codes -->|"two per byte, high nibble first"| msg[["v0 message: 8 B header + 2 sections = 138 B"]]
    msg --> std["Receiver: z = (code × gain + offset + 8) >> 4, in 1/64 sd, clamp ±511"]
    cal[["published calibration: mean, spread bytes per unit"]] -->|"POW table, shifts"| tbl["gain uint16, offset int16"]
    tbl --> std
    std --> pool["mean over senders present: floor((2 Σz + n) / 2n)"]
    pool --> lin["readout: int32 logits = bias + Σ int8 w × feature"]
    lin --> dec(["decision: lowest class among the largest logits"])
```

| Quantity | Type | Unit |
| --- | --- | --- |
| Weights | int8, symmetric, per output channel | scale per channel |
| Activations | int8, zero point −128 | scale per layer, fixed for the node's life |
| Port codes | uint4 | port_scale / 15 |
| Standardised z | int16 within ±511 | 1/64 of a unit's spread |
| Probabilities, confidence, drift, health | uint8 | 1/255 (health: 32 = usual level) |
| Time (liveness) | uint32, wrapping | ms |

## 6. Maintenance

How a node detects a problem, repairs itself, and how an adapted core re-enters the network. Adaptation runs on
the host for now; everything else runs on the device.

```mermaid
stateDiagram-v2
    [*] --> Calibrating: node starts
    Calibrating --> Running: alarm levels known (preset or after 500 events)
    Running --> Alarmed: novelty, peer deviation or cross-modal alarm fires
    Alarmed --> Running: level drops back (re-armed)
    Running --> Suspect: canary drift > 26/255
    Alarmed --> Suspect: canary check
    Suspect --> RolledBack: rollback to the shadow core (exact)
    RolledBack --> Running
    Running --> Muted: a peer is blamed (quarantine)
    Muted --> Running: peer alarm rebased to the level without that peer

    Adapting: Host - protected adaptation, self-distillation from the shadow
    Exporting: Host - quantise with the old scales, fit the shim on the canaries, fold it into the calibration
    Running --> Adapting: new task, or drift
    Adapting --> Exporting
    Exporting --> Installed: new core, old core as shadow, version + 1
    Installed --> Running: calibration update sent, receivers rebuild their tables
```

On the listening side, liveness runs alongside:

```mermaid
flowchart LR
    hb["any message from a sender"] --> learn["update its mean gap: running mean over up to 100 gaps"]
    learn --> check{"silent for more than 7.6 x its mean gap?"}
    check -- no --> ok["alive"]
    check -- yes --> sus["suspected"]
    sus --> link{"at least half of the link's other recent senders quiet too?"}
    link -- yes --> outage["link alarm: an outage, not N dead nodes"]
    link -- no --> dead["this sender is down"]
```

## 7. The code

Python (reference and host tools) and C (device runtime). Arrows point from a module to what it uses.

```mermaid
flowchart BT
    subgraph python["python/n3"]
        quant --> core
        quant --> message
        message --> calibration
        calibration --> receiver
        core --> node
        head --> node
        monitor --> node
        alarm --> node
        policy --> node
        maintain --> node
        receiver --> node
        node --> runtime
        rhythm --> runtime
        bundle --> runtime
        liveness --> conformance
        runtime --> conformance
        adapt
        shim --> node
        recorder
    end
    subgraph c["c/src"]
        n3_bundle --> n3_core
        n3_bundle --> n3_message
        n3_bundle --> n3_receiver
        n3_bundle --> n3_calibration
        n3_core --> n3_node
        n3_message --> n3_node
        n3_receiver --> n3_node
        n3_calibration --> n3_node
        n3_head --> n3_node
        n3_alarm --> n3_node
        n3_monitor --> n3_node
        n3_rhythm --> n3_node
        n3_liveness
    end
    subgraph tools
        make_vectors --> conformance
        adapt_check --> adapt
        accuracy_slice
    end
    vectors[("spec/vectors")]
    conformance -- writes --> vectors
    vectors -- checked by --> c
```

`adapt` (training) and `recorder` (influence, blame, reports) are host only. `liveness` sits on the receiving side
and is independent of the node.
