# n³ in diagrams

Nine views, from the idea down to the bits. Each level adds detail to the one before it. The spec in `spec/` is
the authority; these diagrams follow it as of 27 Nov 2026.

1. [The idea](#1-the-idea): what a network of n³ nodes does
2. [Framework and front](#2-framework-and-front): what n³ is, what a node's front is, and where conv is still assumed
3. [The library and its projects](#3-the-library-and-its-projects): one spec, one bundle, several implementations,
   projects on top
4. [The network](#4-the-network): devices, nodes, resolvers and what travels between them
5. [Inside a node: one tick](#5-inside-a-node-one-tick), and a device's tick
6. [The integer data path](#6-the-integer-data-path): number formats from sensor to decision
7. [Maintenance](#7-maintenance): detect, roll back, adapt, re-announce
8. [On a board](#8-on-a-board): the FreeRTOS port that paces the ticks
9. [The code](#9-the-code): modules and how they depend on each other

## 1. The idea

Small nodes each sense one thing and share what they sense in one common message format. Each node decides on its
own, checks its own health and learns locally. No gradients cross the network. Neighbours add a second opinion and
pooled decisions, but a node alone still works. A node is data (a bundle), so it can move between devices.

```mermaid
flowchart LR
    subgraph World
        scene["A scene: something seen, heard, or a light level over time"]
    end
    subgraph Nodes["Small nodes, each with its own sense"]
        cam1["Imagery node"]
        cam2["Imagery node"]
        mic["Sound node"]
    end
    subgraph Use["Parts that use the messages"]
        rx["Resolver: decides for the network"]
        obs["Observer: records what the network did"]
    end
    scene --> cam1 & cam2 & mic
    cam1 & cam2 & mic -- "short messages, one shared format" --> rx
    cam1 & cam2 & mic -- "heartbeats with a health card" --> obs
    rx -. "learns locally from its own labels" .-> rx
    cam1 -. "watches its own health, repairs itself" .-> cam1
```

## 2. Framework and front

**What n³ is:** a framework whose contract starts at a node's **port units**. From there on it owns the codes, the
shared message, standardisation, receivers and resolvers, the node's health checks, the device's rhythm, and the
bundle that carries all of it. A node's **front**, which turns the sensor's bytes into port units, is a **plug-in**
(`spec/front.md`): anyone can write one, and a runtime runs it once it offers it, with no change to n³. n³ stores its
parameters as an opaque blob and checks it at the boundary: its identity (name, version, the SHA-256 of its blob), what
it declares (input shape, ports, scratch, cost), and every step's units against their declared ranges.

The plug-ins n³ ships are under `spec/plugins/`. Today there is one, conv: conv layers with ReLU, each optionally
followed by 2 × 2 max pooling, which came from `k-winners-taking-all`, where it did well on images and sound. In the
diagram, the red parts are where conv is still assumed outside its plug-in.

```mermaid
flowchart LR
    sensor["Sensor"] --> fe["Input (the project's): bytes 0..255, an image or a sound"]
    subgraph frontbox["The front: a plug-in (spec/plugins: conv)"]
        plugin["open(blob) -> declarations; step(input) -> units of every port"]
    end
    fe --> plugin
    plugin -- "port units, checked against their declared ranges" --> codes
    plugin -- "the units of the port its bundle names" --> head["Own head: class, confidence"]
    subgraph framework["The framework: from the port units on"]
        codes["codes 0..15, per port segment"] --> z["standardised z: own table, published calibration"]
        z --> policy["send policy"]
        policy --> msg[["ports message"]]
        z --> checks["novelty, peer deviation, cross-modal distance, alarms"]
        msg --> rx["receivers and resolvers: pooled int8 readout"]
        input["input check: stuck, rest range"]
        canary["canaries, shadow rollback"]
        rhythm["device: Rhythm Machine, heartbeats, liveness"]
        bundle[["bundle: FRONT header + blob, tagged sections"]]
    end
    head --> policy
    fe --> input
    canary -. "runs the front on canary inputs, compares the head's probabilities" .-> plugin
    adapt["Host: training and adaptation (JAX, conv trunks)"] -. "a new conv blob, the old scales" .-> plugin
    shim["Host: shared + wide shim (node_v1's layout)"] -.-> codes
    classDef bound fill:#fde2e1,stroke:#c0392b,color:#000
    class adapt,shim bound
```

| Where conv is still assumed | Today | What another plug-in would need |
| --- | --- | --- |
| Host export (`n3.node`) | Builds a node from a float conv trunk with conv's export (`plugins/conv.md`, 7), which also gives the port segments | An export per plug-in: parameters and segments, then the same calibration and codes |
| Training and adaptation (`adapt.py`) | A conv trunk in JAX, requantised with the old per-layer scales | Its own training, or none: `learn` is reserved in the contract |
| Shim (`shim.py`, shared + wide) | One 24 × 24 channel map shared by 9 columnar positions: node_v1's shape | Only kinds that assume no layout (the affine shim already does not) |

**Independent of the front:** the bundle (a FRONT header n³ reads, then a blob only the plug-in reads), the ports
(declared, not defined), the head (it reads the port its bundle names), the C node (it runs whatever plug-in it is
offered), codes, calibration and z, the send policy, novelty, peer deviation, cross-modal distance, the alarm rule,
the input check (it hashes the input bytes), the canaries' comparison (the head's probabilities), receivers,
resolvers, the device and its Rhythm Machine, liveness, and the protocol (message sizes follow the number of units).

## 3. The library and its projects

A node is described as **data** (a bundle), not as code. Python designs, trains and exports it. The C runtime (and
later C++ and Rust) runs the same bundle and must reproduce the golden vectors **bit for bit**.

A **project** lives in its own repository and pins n³ by commit (decision 21). It states what it needs in a
deployment file, from which n³'s tools derive the settings, never substituting a default for what it does not state.
Today the file carries its inputs, its timing and its board; the rest of its boundary (outputs, feedback, budget,
devices, the plug-ins it offers) is planned, and n³ is to build the inside from it (decision 31). The first project is
light-habit.

```mermaid
flowchart TB
    subgraph Project["A project, in its own repository (light-habit)"]
        dep["deployment.toml: board, tick, reaction time, inputs and their rest range"]
        designs["its node designs, training data and scripts"]
        fw["its firmware: front end, device loop, actuators"]
    end
    subgraph Spec["spec/ (the contract)"]
        arith["arithmetic.md: integer rules"]
        proto["protocol.md: messages"]
        bundlemd["bundle.md: a node as bytes"]
        deploymd["deployment.md: what a project states"]
        defaults["defaults.md: every default with its source"]
    end
    subgraph Host["Python, on the host (python/n3)"]
        derive["deployment, derive: settings from what the project states"]
        train["train, adapt, fit: calibration, heads, shims, projections, alarm levels"]
        export["export a node"]
        ref["reference implementation of the integer rules"]
        sim["simulation: real runtimes in a network, a trace for the viewer"]
    end
    bundle[["bundle .n3b: front, ports, calibration, head, policy, checks"]]
    vectors[("spec/vectors/: slice, node, resolver, liveness")]
    subgraph Devices["On the device (c/)"]
        c["c/n3: the runtime, portable C99, no malloc, one library for any chip"]
        port["c/port: n3_port (deadlines, missed ticks, ownership), n3_freertos (pacemaker, clock, watchdog)"]
        apps["c/apps/esp-idf: conformance, bench, soak"]
        cpp["C++ wrapper (planned)"]
        rust["Rust no_std (planned)"]
    end
    dep --> derive --> export
    designs --> train --> export --> bundle
    Spec -. "defines" .-> ref & c
    ref -- "generates" --> vectors
    ref --> sim
    bundle --> c & cpp & rust
    vectors -- "bit-exact checks" --> c & rust
    fw --> c & port
    apps --> c & port
```

## 4. The network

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

A device can also stand alone, with no radio. light-habit's board is to host its light node and a resolver per LED,
which hears the node locally, in the same tick.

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
    i1 -- "calibration update, 3 fragments, when its front changes" --> tables
    i2 -. "peers hear each other: each keeps its peers' last messages (peer deviation)" .-> i1
    s1 -. "cross-modal partner: projection distance" .-> i1
```

| Message | Size | When |
| --- | --- | --- |
| Ports (kind 1) | 8 B header + the codes, two per byte: 138 B for node_v1's 252 units, 126 B for the band template | On a change above θ, or when the node's own class changes |
| Heartbeat (kind 2), from a device | 9 + 18 n B: header, count, then per hosted sender its id, type and card (27 B for one node) | When any sender on the device has been silent for its heartbeat ticks; one for all of them |
| Calibration update (kind 3) | 3 fragments, at most 249 B each | When the node's front changes, or on demand |
| Decision (kind 5), from a resolver | 24 B: header + resolver card (task, decision, role, senders used, uptime, decisions sent, period) | From an active resolver: when its decision changes, when it becomes active |

Sender types: node 1 (2 and 3 retired), device 4, resolver 5; a port's id is the one its front declares, 1 to 254
(`protocol.md`, section 2).

## 5. Inside a node: one tick

What `n3_node_step` (C) and `NodeRuntime.step` (Python) do every tick, in this order (`arithmetic.md`, sections 12,
12b, 14 and 16). A node decides only for itself and sends no heartbeat: those are its device's. Python also runs the
tick in three phases, `sense` (up to the send decision and the novelty alarm), `listen` (the listening steps) and
`finish` (the transmission and the card), so a simulation can deliver what a node sends before its peers listen.
Mermaid reads a semicolon as the end of a line, so the messages below avoid them.

```mermaid
sequenceDiagram
    autonumber
    participant S as Input
    participant R as Counters
    participant C as Front (a plug-in)
    participant H as Head
    participant M as Own checks
    participant L as Listening
    participant P as Send policy
    participant Radio
    opt a canary check is due (first tick, or a peer or cross-modal alarm fired last tick)
        M->>C: run the canaries, compare with their recorded probabilities
        M->>M: drift above 26/255 means canary alarm and rollback to the shadow front at once
    end
    R->>R: tick: trace id = the node's ticks, uptime + 1
    S->>M: input check: FNV-1a of the input bytes, repeats counted unless resting (stuck after stuck ticks)
    S->>C: the input bytes (an image or a spectrogram)
    C->>C: the front's plug-in, to port units, each checked (node_v1, conv: columnar 216 + wide 36)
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
        P->>Radio: ports message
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

**The input check** (`arithmetic.md` 12b): an input whose bytes all lie in the rest range (a photoresistor's dark
floor) never counts as repeating. Any other input identical for `stuck_ticks` ticks is stuck. Both come from the
deployment (`stuck_after_s`, `rest`); with them unset, the rule is the old one (heartbeat ticks, no rest range).

Between ticks a node keeps about 4 KB of state (its counters, three alarm states, its z this tick and last
tick, the z it last sent, the input hash, the listening buffers), plus 254 B for each kept peer message (up to 8 in C,
`N3_MAX_KEPT`).

The node card's flags: bits 0 to 2 the novelty / peer / cross-modal alarm is active, 3 canary alarm, 4 on the shadow
front, 5 novelty still calibrating, 6 input stuck, 7 reserved.

**A device's tick** (`arithmetic.md`, section 16c; `Device.step` in Python, the application's loop over
`n3_rhythm_*`, `n3_node_step` and `n3_resolver_step` in C):

```mermaid
sequenceDiagram
    autonumber
    participant RM as Rhythm Machine
    participant N as Nodes (ascending id)
    participant RS as Resolvers (ascending id)
    participant Radio
    RM->>RM: tick: the device's trace id, advanced by any missed ticks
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

One tick for everything on a device; nodes that need another rate would tick every k device ticks (sub-rhythms, not
specified yet). Entrainment, the Rhythm Machine following other devices' rhythms, waits for the hardware milestone's
measurements of clock skew and radio delay.

## 6. The integer data path

No float on the device. Every step is integer and specified to the bit. The front's part is its plug-in's rule;
shown here is conv's (`plugins/conv.md`), which follows the TensorFlow Lite int8 conventions so ESP-NN and CMSIS-NN
kernels can replace the portable ones. Everything from the port units on is the framework's.

```mermaid
flowchart TB
    px["Input: uint8 0..255 (an image or a spectrogram)"] -->|"q = p − 128"| qin["conv's input: int8, zero point −128, scale 1/255"]
    subgraph front["The front, here the conv plug-in"]
        conv["conv k x k (or 1 x k): int8 weights per channel, int32 accumulator"]
        conv -->|"mbqm: fixed-point multiplier + rounding shift, ReLU clamp"| act["int8 activations, zero point −128"]
        act --> wide["wide-field: int32 sum per channel"]
        act --> poolk["max pool: none or 2x2"]
        poolk -->|"next layer"| conv
        poolk -->|"last layer"| col["columnar: the last map, units 0..255"]
    end
    qin --> conv
    col & wide -->|"code = min(15, (u × mult + round) >> shift)"| codes["int4 codes, one per unit"]
    codes -->|"two per byte, high nibble first"| msg[["v0 message: 8 B header + one section per port"]]
    msg --> std["Receiver: z = (code × gain + offset + 8) >> 4, in 1/64 sd, clamp ±511"]
    cal[["published calibration: mean, spread bytes per unit"]] -->|"POW table, shifts"| tbl["gain uint16, offset int16"]
    tbl --> std
    std --> pool["mean over senders present: floor((2 Σz + n) / 2n)"]
    pool --> lin["readout: int32 logits = bias + Σ int8 w × feature"]
    lin --> dec(["decision: lowest class among the largest logits"])
    classDef bound fill:#fde2e1,stroke:#c0392b,color:#000
    class conv,act,wide,poolk,col bound
```

| Quantity | Type | Unit |
| --- | --- | --- |
| Weights | int8, symmetric, per output channel | scale per channel |
| Activations | int8, zero point −128 | scale per layer, fixed for the node's life |
| Port codes | uint4 | port_scale / 15 |
| Standardised z | int16 within ±511 | 1/64 of a unit's spread |
| Probabilities, confidence, drift, health | uint8 | 1/255 (health: 32 = usual level) |
| Time (liveness) | uint32, wrapping | ms |

## 7. Maintenance

How a node detects a problem, repairs itself, and how an adapted front re-enters the network. Adaptation runs on
the host for now (and only for conv fronts); everything else runs on the device.

```mermaid
stateDiagram-v2
    [*] --> Calibrating: node starts
    Calibrating --> Running: alarm levels known (preset in place, or after 500 values)
    Running --> Calibrating: recalibrate on site
    Running --> Alarmed: novelty, peer deviation or cross-modal alarm fires
    Alarmed --> Running: level drops back (re-armed)
    Alarmed --> Suspect: peer deviation or cross-modal alarm, canaries checked at the next tick, drift above 26/255
    Running --> Suspect: canary check at the first tick or on request, drift above 26/255
    Suspect --> RolledBack: the node rolls back to the shadow front at once (exact)
    RolledBack --> Running
    Running --> Muted: a peer is blamed (quarantine, above the node)
    Muted --> Running: peer alarm rebased to the level for who is still out (also when probation ends and it is unmuted)
    Running --> Stuck: input identical for stuck ticks, outside the rest range (flag bit 6)
    Stuck --> Running: the input changes again

    Adapting: Host - protected adaptation, self-distillation from the shadow
    Exporting: Host - quantise with the old scales, fit the shim on the canaries, fold it into the calibration
    Running --> Adapting: new task, or drift
    Adapting --> Exporting
    Exporting --> Installed: new bundle, the old front as shadow, version + 1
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

## 8. On a board

The runtime never calls the operating system. The application's ticking task calls n³'s port around its n³ calls
(`arithmetic.md` 16d, decision 22). `n3_port` is the pure part, tested on the host: deadline arithmetic, missed ticks,
the ownership check. `n3_freertos` holds the FreeRTOS calls and reaches the chip through three hooks (clock,
watchdog add, watchdog feed), implemented for ESP-IDF in `esp_idf.c`.

```mermaid
sequenceDiagram
    autonumber
    participant T as Ticking task
    participant PM as n3_pacemaker (n3_freertos)
    participant P as n3_pace (n3_port)
    participant RT as n3 runtime (states owned by T)
    participant WD as Task watchdog (hook)
    T->>PM: n3_pacemaker_start(tick_ms): first tick now, task under the watchdog
    loop every tick
        T->>PM: n3_pacemaker_begin
        T->>RT: Rhythm Machine, nodes, resolvers (owner checked in debug builds)
        T->>PM: n3_pacemaker_end
        PM->>P: n3_pace_end: the tick's time, the next start that can make its deadline
        P-->>PM: ticks skipped (firm real time: late ticks are skipped, never queued)
        PM->>WD: feed
        PM-->>T: ticks skipped, for n3_rhythm_missed
        PM->>PM: xTaskDelayUntil the next start
    end
```

Measured on the ESP32-S3 (the soak on this port, two tasks, one per core): 600 ticks a minute, none missed. The
worst tick was 75.6 ms for the golden node, whose first tick of each pass runs a full canary check, and 27.6 ms for the
long-lived node, whose canary check is spread over ticks. A project's tick length comes from its own bundles' worst
case, measured with the bench firmware (decision 13).

## 9. The code

Python (reference and host tools) and C (device runtime and ports). Arrows point from a module to what it uses.

```mermaid
flowchart BT
    subgraph python["python/n3"]
        layout --> front
        front --> plugins_conv["plugins/conv"]
        quant --> plugins_conv
        quant --> message
        message --> calibration
        calibration --> receiver
        front --> node
        plugins_conv --> node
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
        plugins_conv --> adapt
        layout --> bundle
        front --> bundle
        shim --> node
        deployment
        derive
        recorder
    end
    subgraph c["c/n3/src"]
        n3_bundle --> n3_front
        n3_quant --> n3_head
        n3_bundle --> n3_message
        n3_bundle --> n3_receiver
        n3_bundle --> n3_calibration
        n3_front --> n3_node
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
    subgraph cplugins["c/plugins: against n3.h alone"]
        n3_plugins["n3_plugins: the standard set"] --> n3_conv
    end
    n3_conv --> n3_quant
    subgraph cport["c/port"]
        n3_port
        n3_freertos --> n3_port
        esp_idf["n3_freertos/esp_idf.c: the hooks"] --> n3_freertos
    end
    subgraph apps["c/apps/esp-idf"]
        conformance_app["conformance"] --> c
        bench --> c
        soak --> c
        conformance_app --> cplugins
        bench --> cplugins
        soak --> cplugins
        soak --> n3_freertos
    end
    subgraph tools
        make_vectors --> conformance
        adapt_check --> adapt
        accuracy_slice
        simulate --> sim
        simulate --> make_vectors
        serial_log["serial_log: a board's lines, for days"]
        viewer["viewer/index.html"]
    end
    trace[("out/sim/trace.js")]
    simulate -- writes --> trace
    trace -- replayed by --> viewer
    vectors[("spec/vectors")]
    conformance -- writes --> vectors
    vectors -- checked by --> c
```

`adapt` (training) and `recorder` (influence, blame, reports) are host only. `deployment` reads a project's
deployment file, and `derive` turns what it states into settings (the tick, the alarm from a reaction time, the stuck
rule); neither depends on the rest. `liveness` sits on the receiving side and is independent of the node. `sim` runs real `NodeRuntime`s as a
network (tick phases per node, delivery, the receiver, and above the nodes quarantine, probation and the partner
rule); `tools/simulate.py` builds the scenario and the viewer replays it. The C tests (`c/tests`) check the runtime
against every vector set, under the sanitisers too, and `n3_port` on the host.
