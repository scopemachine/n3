# n³ decisions

Short records: what was decided, when, and why. Details and measurements are in `docs/N3_Beyond.md` (the notebook,
cited by section) and the rules in `spec/`. Newest last.

1. **The simulation drives the real runtime** (17 Nov 2026). The bytes and alarms it shows are a device's, so what it
   teaches transfers to hardware. Notebook 1.
2. **Each node ticks at its own phase in the simulation** (18 Nov). Real devices share no tick; a change made to fix a
   simulation artifact would be paid on every device. Notebook 2.0.
3. **Alarms take values on the node's own transmissions, not every tick** (18 Nov). E3 fitted the rule on events;
   per-tick values made near-copies and false alarms. Notebook 2.2, 2.6.
4. **Calibration counts values and can run in place** (19 Nov). A score's level depends on where the node is; values
   arrive at the event rate, not the tick rate. Notebook 2.3.
5. **Canaries are checked on a core change and when the network notices**, not on a timer (19 Nov). Canary drift is
   reliable but not early; peers notice first. Notebook 2.4.
6. **A stuck input is flagged by the node itself** (18 Nov): identical raw input for a heartbeat's worth of ticks. A
   real sensor always has noise; held on the board's photoresistor in normal light. Notebook 2.1, 9.
7. **Blame by E7b's first-alarm rule only** (19 Nov). The "standout" alternative was slower and is removed. Notebook 2.6.
8. **The resolver is a component of its own**, with its own id and bundle, hosted by a device; per task the lowest id
   acts (19 Nov). A node perceives, a resolver decides; a role that can move. Notebook 3.2.
9. **A device has one tick and one heartbeat for everything it hosts** (19 Nov). Its senders live and die together.
   Notebook 3.3.
10. **The fog tier accelerates and is never a dependency; a node alone is complete** (17 Nov). "No central server" is
    what n³ is. Notebook 4.5, 6.1.
11. **No CRC; protection decided per transport; security before anything goes over the air** (18 Nov). A MAC drops a
    whole message on one flipped bit. Notebook 5.
12. **Firm real time** (19 Nov): a late result is dropped, an occasional miss is tolerated; not safety-critical.
    Notebook 6.2.
13. **The tick length comes from the board's measured worst case**, and a late tick is skipped, not queued (19 Nov).
    On the ESP32-S3 a full canary check took 61 of 100 ms. `arithmetic.md` 16d; notebook 9.
14. **The canary check is split into a pure measurement and a short decision, with a per-node budget** (19 Nov). Its
    cost can go where the device has time; the soak's worst tick fell from 76 to 27 ms. `arithmetic.md` 14.
15. **Bundles are shared read-only; each state has one owner; the runtime takes no locks** (19 Nov). No priority
    inversion; enforced by the Rust binding, checked by the port layer in C. `arithmetic.md` 16d.
16. **Settings are derived from what a deployment states** (reaction time, detection delay, board), not fixed (19 Nov).
    The sweep showed each fixed setting breaks where it meets the events, the core or the sensor. `defaults.md`;
    notebook 10.
17. **Liveness never treats a silence within 3 heartbeat periods as evidence, and expects the listener's own period
    until a sender's first card** (19 Nov). Send-on-change traffic follows the scene, not the sender's health.
    `arithmetic.md` 15; notebook 10.
18. **FreeRTOS (ESP-IDF) through a thin port layer; Zephyr later** (19 Nov). ESP-NOW and ESP-NN live there; the port
    layer keeps the choice cheap. Notebook 9.1.
19. **Pre-alpha: no version bumps**; vectors are regenerated in place (18 Nov). Spec sections are labelled stable or
    experimental instead (19 Nov).
20. **v0 is scoped to the light-habit project, one board** (19 Nov): each LED on/off, light only, learning on the
    board. Everything else is parked until a project needs it. `docs/ROADMAP.md`.
21. **n³ owns rules and their parameters; a project owns its values** (21 Nov). A project lives in its own
    repository, pins n³ by commit and states what it needs in a deployment file (`spec/deployment.md`); n³'s tools
    derive its settings and bundles from that file, and never substitute a default for what it does not state. A
    finding from one project enters n³ only as a general rule whose parameters a deployment sets, with n³'s present
    behaviour when they are unset; the project's numbers stay in the project. Why: the stuck rule needed values only
    a photoresistor has (serial-experiments `lift-your-skinny-fingers`), and n³ has to carry the next project without
    carrying light-habit's numbers. First project: `light-habit`, in its own repository.
22. **The C runtime is one portable library; platform code goes per platform, never per chip** (21 Nov). `c/n3/`
    builds as an ESP-IDF component named n3 on any ESP chip (the chip from `set-target`) and as a static library for
    any other CMake build; Zephyr joins the same file when needed (18). Firmware and port layers are organised by
    platform (`c/apps/esp-idf/`, `c/port/n3_freertos/`; folders named `n3_*`, since a project's ESP-IDF component
    named `freertos` would replace FreeRTOS), with chip and board settings in ESP-IDF's
    `sdkconfig.defaults.<target>`. Why: a folder per chip does not scale, and a project should use n³ the same way
    on any chip it picks. Checked: the runtime builds for the ESP32-S3 (Xtensa) and the ESP32-C3 (RISC-V).
23. **Projects design their own nodes and device configuration, within n³'s spec** (21 Nov). Beyond its values
    (21), a project owns its node architectures (layers, input window and encoding, from the kinds n³'s arithmetic
    supports), their training data and training (its own scripts, with n³'s Python package), and its device
    configuration: which nodes and resolvers a device hosts and who listens to whom. n³ owns the building blocks,
    the limits and the tools that check, quantise and export, and refuses what its spec does not allow (an
    unsupported layer, a node too large for the board, a relation the protocol cannot carry). Architectures and the
    device are data in the project, so they can be checked; training is code. First use: light-habit's light node
    (roadmap, Now, 1), from serial-experiments `lift-your-skinny-fingers`, stage 2.
