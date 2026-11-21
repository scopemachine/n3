# n³ in diagrams

Seven views, from the idea down to the bits. Each level adds detail to the one before it. The spec in `spec/` is
the authority; these diagrams follow it as of 19 Nov 2026.

1. [The idea](#1-the-idea): what a network of n³ nodes does
2. [The library](#2-the-library): one spec, one bundle, several implementations
3. [The network](#3-the-network): devices, nodes, resolvers and what travels between them
4. [Inside a node: one tick](#4-inside-a-node-one-tick), and a device's tick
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
        sim["simulation: real runtimes in a network, a trace for the viewer"]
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
    ref --> sim
    bundle --> c & cpp & rust
    vectors -- "bit-exact checks" --> c & rust
```

## 3. The network

Three kinds of part (`arithmetic.md`, sections 16 to 16c):

- a **device** is the hardware: one radio, one clock, its actuators. Its **Rhythm Machine** gives one tick to
  everything it hosts and sends one heartbeat for all of it;
- a **node** perceives: one sensor stream in, one small message out, its own checks;
- a **resolver** decides for the network: it pools the messages it hears and reads them out. It sits on any device,
  next to nodes or alone; a central receiver is a resolver on a device with no nodes.

```mermaid
flowchart LR
    subgraph D1["device 101 (link 0)"]
        n1["node 1: camera"]
        r21["resolver 21 (task 1): active"]
        n1 -- "same tick, locally" --> r21
    end
    subgraph D3["device 103 (link 1)"]
        n3["node 3: camera"]
        r23["resolver 23 (task 1): standby"]
        n3 -- "same tick, locally" --> r23
    end
    subgraph D9["device 109 (link 1)"]
        n9["node 9: microphone"]
    end
    subgraph HUB["hub device: no nodes"]
        rx["receiver: a resolver, plus supervision"]
    end
    n1 & n3 & n9 -- "ports messages" --> rx
    n1 -- "ports" --> r23
    n3 -- "ports" --> r21
    r21 -- "decision 24 B" --> r23
    D1 & D3 & D9 -- "one heartbeat per device, a card per sender" --> rx
```

Redundant nodes see the same scene. A receiver averages each group's messages and reads them out with its own
weights; no gradients cross the network. The devices' heartbeats feed liveness on the listening side.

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
    i1 & i2 & i3 & s1 -- "their devices' heartbeats: 27 B for a device with one node" --> live
    i1 -- "calibration update, 3 fragments, when its core changes" --> tables
    i2 -. "peers hear each other: each keeps its peers' last messages (peer deviation)" .-> i1
    s1 -. "cross-modal partner: projection distance" .-> i1
```

| Message | Size | When |
| --- | --- | --- |
| Ports (kind 1) | 138 B (imagery), 126 B (band) | On a change above θ, or when the node's own class changes |
| Heartbeat (kind 2), from a device | 9 + 18 n B: header, count, then per hosted sender its id, type and card (27 B for one node) | When any sender on the device has been silent for 20 ticks; one for all of them |
| Calibration update (kind 3) | 3 fragments, at most 249 B each | When the node's code changes, or on demand |
| Decision (kind 5), from a resolver | 24 B: header + resolver card (task, decision, role, senders used, uptime, decisions sent, period) | From an active resolver: when its decision changes, when it becomes active |

## 4. Inside a node: one tick

What `n3_node_step` (C) and `NodeRuntime.step` (Python) do every tick, in this order (`arithmetic.md`, sections 12,
12b, 14 and 16). A node decides only for itself and sends no heartbeat: those are its device's. Python also runs the tick in three phases, `sense` (up to the send decision and the novelty alarm),
`listen` (the listening steps) and `finish` (the transmission and the card), so a simulation can deliver what a node
sends before its peers listen. Mermaid reads a semicolon as the end of a line, so the messages below avoid them.

```mermaid
sequenceDiagram
    autonumber
    participant S as Sensor
    participant R as Counters
    participant C as Core (int8)
    participant H as Head
    participant M as Own checks
    participant L as Listening
    participant P as Send policy
    participant Radio
    opt a canary check is due (first tick, or a peer or cross-modal alarm fired last tick)
        M->>C: run the canaries, compare with their recorded probabilities
        M->>M: drift above 26/255 means canary alarm and rollback to the shadow core at once
    end
    R->>R: tick: trace id = the node's ticks, uptime + 1
    S->>M: input check: FNV-1a of the frame, repeats counted (stuck after heartbeat ticks)
    S->>C: 14 x 14 unsigned bytes
    C->>C: conv, ReLU, pool, twice: columnar 216 + wide 36 units
    C->>M: int4 codes, then z = standardised (own table)
    C->>H: columnar units
    H-->>P: class, confidence (head margin)
    M->>M: novelty of z
    P->>P: decide: ports message if first tick, change above threshold or class changed
    opt a ports message this tick
        P->>M: novelty alarm takes the value (one value per real change)
    end
    Radio->>L: messages heard since the last tick
    L->>L: keep each peer's last ports message, renewed by any message from it (a device heartbeat that lists it too)
    L->>M: partner z, if the partner was heard
    M->>M: cross-modal distance (closer of this tick's and last tick's z), alarm rule
    opt a ports message this tick
        L->>M: mean of the peers' kept messages (not muted, heard within 2 x heartbeat ticks)
        M->>M: peer deviation (closer of this tick's and last tick's z), alarm rule
    end
    alt a ports message
        P->>Radio: ports message 138 B
    else
        P->>P: a silent tick (the device counts it)
    end
    M->>M: last tick's z = this tick's z
    opt a peer-deviation or cross-modal alarm fired
        M->>M: a canary check is due at the next tick
    end
```

Peer deviation takes a value only when the node itself sends, so every node's alarm samples at its own event rate: a
faulty node that chatters cannot feed its healthy peers' alarms faster than its own. Comparing with the closer of
the node's last two messages keeps a peer message that arrives a tick late (nodes share no clock) from reading as a
disagreement.

Between ticks a node keeps about 4 KB of state (its counters, three alarm states, its z this tick and last
tick, the z it last sent, the input hash, the listening buffers), plus 254 B for each kept peer message (up to 8 in C,
`N3_MAX_KEPT`).

The node card's flags: bits 0 to 2 the novelty / peer / cross-modal alarm is active, 3 canary alarm, 4 on the shadow
core, 5 novelty still calibrating, 6 input stuck, 7 reserved.

**A device's tick** (`arithmetic.md`, section 16c; `Device.step` in Python, the application's loop over
`n3_rhythm_*`, `n3_node_step` and `n3_resolver_step` in C):

```mermaid
sequenceDiagram
    autonumber
    participant RM as Rhythm Machine
    participant N as Nodes (ascending id)
    participant RS as Resolvers (ascending id)
    participant Radio
    RM->>RM: tick: the device's trace id
    Radio->>N: messages heard, and what the device's other parts sent last tick
    N->>N: each node's tick (above)
    N->>RS: this tick's ports messages, locally, at once
    Radio->>RS: messages heard
    RS->>RS: decide over the fresh kept messages, active unless a lower id of the task was heard
    N->>Radio: ports messages
    RS->>Radio: decisions that are due (24 B)
    RM->>RM: silent count per hosted sender (0 after it sent, else + 1)
    opt any sender silent for heartbeat ticks
        RM->>Radio: one heartbeat with a card for every hosted sender, the device's period in each
    end
```

One tick for everything on a device; nodes that need another rate would tick every k device ticks (not specified
yet). Entrainment, the Rhythm Machine following other devices' rhythms, waits for the hardware milestone's
measurements of clock skew and radio delay.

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
    Calibrating --> Running: alarm levels known (preset in place, or after 500 values)
    Running --> Calibrating: recalibrate on site
    Running --> Alarmed: novelty, peer deviation or cross-modal alarm fires
    Alarmed --> Running: level drops back (re-armed)
    Alarmed --> Suspect: peer deviation or cross-modal alarm, canaries checked at the next tick, drift above 26/255
    Running --> Suspect: canary check at the first tick or on request, drift above 26/255
    Suspect --> RolledBack: the node rolls back to the shadow core at once (exact)
    RolledBack --> Running
    Running --> Muted: a peer is blamed (quarantine, above the node)
    Muted --> Running: peer alarm rebased to the level for who is still out (also when probation ends and it is unmuted)
    Running --> Stuck: input identical for heartbeat ticks (flag bit 6)
    Stuck --> Running: the input changes again

    Adapting: Host - protected adaptation, self-distillation from the shadow
    Exporting: Host - quantise with the old scales, fit the shim on the canaries, fold it into the calibration
    Running --> Adapting: new task, or drift
    Adapting --> Exporting
    Exporting --> Installed: new bundle, the old core as shadow, version + 1
    Installed --> Suspect: canary check at its first tick fails
    Installed --> Running: canaries pass, calibration update sent, receivers rebuild their tables
```

Resolvers of one task settle among themselves who acts, with no supervisor: the lowest sender id among those heard
within 2 x heartbeat ticks, from their decisions or their devices' heartbeats (`arithmetic.md`, section 16b).

```mermaid
flowchart LR
    decide["every resolver decides each tick"] --> lower{"a known resolver of its task with a lower id heard within 2 x heartbeat ticks?"}
    lower -- yes --> standby["standby: decides, sends nothing (its device's heartbeat still lists it)"]
    lower -- no --> active["active: announces its decision (kind 5) when it changes or on becoming active"]
```

Above the nodes, a supervisor (the simulation plays it) decides what no single node can see:

```mermaid
flowchart LR
    first["first peer-deviation alarm to fire (E7b), as long as two cameras stay in"] --> q["quarantine: every listener and the receiver mute it"]
    q --> probation{"its own peer-deviation level at or below its threshold for hold values?"}
    probation -- yes --> release["release: unmute everywhere"]
    probation -- no --> q
    cross["most of a partner's listeners: cross-modal alarm on, own novelty and peer alarms quiet"] --> out["the receiver leaves the partner out (listeners keep comparing)"]
    out --> back{"no listener's cross-modal alarm active?"}
    back -- yes --> in["the receiver takes it back"]
    back -- no --> out
```

On the listening side, liveness runs alongside:

```mermaid
flowchart LR
    hb["any message from a sender"] --> learn["update its mean gap: running mean over up to 100 gaps"]
    learn --> check{"silent for more than 7.6 x its mean gap?"}
    check -- no --> ok["alive"]
    check -- yes --> sus["suspected"]
    sus --> link{"at least half of the link's other recent senders quiet too? (quiet: over 3 heartbeat periods, or suspected while its period is unknown)"}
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
        receiver --> resolver
        rhythm --> resolver
        bundle --> resolver
        runtime --> device
        resolver --> device
        rhythm --> device
        liveness --> conformance
        device --> conformance
        device --> sim
        liveness --> sim
        adapt
        shim --> node
        recorder
    end
    subgraph c["c/n3/src"]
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
        n3_receiver --> n3_resolver
        n3_rhythm --> n3_resolver
        n3_liveness
    end
    subgraph tools
        make_vectors --> conformance
        adapt_check --> adapt
        accuracy_slice
        simulate --> sim
        simulate --> make_vectors
        viewer["viewer/index.html"]
    end
    trace[("out/sim/trace.js")]
    simulate -- writes --> trace
    trace -- replayed by --> viewer
    vectors[("spec/vectors")]
    conformance -- writes --> vectors
    vectors -- checked by --> c
```

`adapt` (training) and `recorder` (influence, blame, reports) are host only. `liveness` sits on the receiving side
and is independent of the node. `sim` runs real `NodeRuntime`s as a network (tick phases per node, delivery, the
receiver, and above the nodes quarantine, probation and the partner rule); `tools/simulate.py` builds the scenario and
the viewer replays it.
