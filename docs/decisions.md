# n³ decisions

Short records: what was decided, when, and why, each complete in itself. The rules are in `spec/`, the direction in
`docs/architecture.md`. Newest last.

1. **The simulation drives the real runtime** (17 Nov 2026). The bytes and alarms it shows are a device's, so what it
   teaches transfers to hardware.
2. **Each node ticks at its own phase in the simulation** (18 Nov). Real devices share no tick; a change made to fix a
   simulation artifact would be paid on every device.
3. **Alarms take values on the node's own transmissions, not every tick** (18 Nov). E3 fitted the rule on events;
   per-tick values made near-copies and false alarms.
4. **Calibration counts values and can run in place** (19 Nov). A score's level depends on where the node is; values
   arrive at the event rate, not the tick rate.
5. **Canaries are checked on a core change and when the network notices**, not on a timer (19 Nov). Canary drift is
   reliable but not early; peers notice first.
6. **A stuck input is flagged by the node itself** (18 Nov): identical raw input for a heartbeat's worth of ticks. A
   real sensor always has noise; held on the board's photoresistor in normal light.
7. **Blame by E7b's first-alarm rule only** (19 Nov). The "standout" alternative was slower and is removed.
8. **The resolver is a component of its own**, with its own id and bundle, hosted by a device; per task the lowest id
   acts (19 Nov). A node perceives, a resolver decides; a role that can move.
9. **A device has one tick and one heartbeat for everything it hosts** (19 Nov). Its senders live and die together.
10. **The fog tier accelerates and is never a dependency; a node alone is complete** (17 Nov). "No central server" is
    what n³ is.
11. **No CRC; protection decided per transport; security before anything goes over the air** (18 Nov). A MAC drops a
    whole message on one flipped bit.
12. **Firm real time** (19 Nov): a late result is dropped, an occasional miss is tolerated; not safety-critical.
13. **The tick length comes from the board's measured worst case**, and a late tick is skipped, not queued (19 Nov).
    On the ESP32-S3 a full canary check took 61 of 100 ms. `arithmetic.md` 16d.
14. **The canary check is split into a pure measurement and a short decision, with a per-node budget** (19 Nov). Its
    cost can go where the device has time; the soak's worst tick fell from 76 to 27 ms. `arithmetic.md` 14.
15. **Bundles are shared read-only; each state has one owner; the runtime takes no locks** (19 Nov). No priority
    inversion; enforced by the Rust binding, checked by the port layer in C. `arithmetic.md` 16d.
16. **Settings are derived from what a deployment states** (reaction time, detection delay, board), not fixed (19 Nov).
    The sweep showed each fixed setting breaks where it meets the events, the core or the sensor. `defaults.md`.
17. **Liveness never treats a silence within 3 heartbeat periods as evidence, and expects the listener's own period
    until a sender's first card** (19 Nov). Send-on-change traffic follows the scene, not the sender's health.
    `arithmetic.md` 15.
18. **FreeRTOS (ESP-IDF) through a thin port layer; Zephyr later** (19 Nov). ESP-NOW and ESP-NN live there; the port
    layer keeps the choice cheap.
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
22. **The C runtime is one portable library; platform code goes per platform, never per chip** (21 Nov). `runtime/n3/`
    builds as an ESP-IDF component named n3 on any ESP chip (the chip from `set-target`) and as a static library for
    any other CMake build; Zephyr joins the same file when needed (18). Firmware and port layers are organised by
    platform (`runtime/apps/esp-idf/`, `runtime/ports/n3_freertos/`; folders named `n3_*`, since a project's ESP-IDF
    component named `freertos` would replace FreeRTOS), with chip and board settings in ESP-IDF's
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
24. **The engine starts at the units, prediction error is its currency, and a node's encoder is fixed once
    published** (21 Nov, rewritten 27 Nov). A node is a sampler, an encoder of any kind whose integer rule n³ can
    check (conv is one kind, beside a leaky bank, random features and prototypes), its declared port, and predictors:
    of its own next state, and of its neighbours' states with a delay (relations). The errors decide sending, feed
    the alarms and train the predictors. What a node sends keeps its meaning: its encoder needs no training on the
    device (leaky bank, random features) or is trained once on the host (conv), and is fixed once published. Today's
    checks are special cases of prediction errors: send on change, novelty, the stuck input, peer deviation,
    cross-modal distance, canaries, liveness. Why: the core had been fixed to the conv network of
    `k-winners-taking-all`, and the first scalar sensor was about to be bent into it; the light probe of 21 Nov
    covered the light with a leaky bank of 40 bytes and no training. In serial-experiments, cheap untrained nodes
    beat trained ones of the same bytes (`scaling`), and node learning has not paid under a reader a device could
    have (`audit`, `meaning`). `docs/architecture.md`, 2 and 5.
25. **Degeneracy, not redundancy: nodes differ by default** (21 Nov). Nodes declare their view (placement and
    transformation), and the receiver averages codes unit by unit only within a declared group of clones. Different
    senders are concatenated, projected into a shared space, or combined at their decisions. Why: averaging codes
    needs one code space, so the receiver, peer deviation and the shim forced clones. Checked since: 32 different
    cheap nodes read 0.665 against 0.521 for 32 siblings (`scaling`), and averaging features across different nodes
    cost in every growing colony that tried it (`adapt`). Peer deviation stays for clone groups.
    `docs/architecture.md`, 5.1 and 8.2.
26. **The colony adapts through its reader and its membership** (27 Nov). Per event, the reader standardises each
    sender's units by their recent statistics (rebasing) and learns its readout from corrections on its mistakes;
    predictors and relations learn by integer LMS. Per night, the colony adds and removes whole nodes by structured
    novelty (predicted by its own past, not by its neighbours), one step a night. Feedback goes to the reader first.
    Encoders that learn on the device are parked until a run shows they pay there; a node that learns distils
    towards its published self, and the shadow serves rollback. Why: in serial-experiments, under readers a device
    could have, a fixed colony read through a rebased readout fitted once matched a readout refitted daily on
    thousands of labels, and 20 corrections a task a day beat it on 14 times fewer labels; node learning gained on
    conditions that came back, lost where the whole world shifted, about zero overall, and drifted out of every
    reader when anchored to last night's self (`audit`, `meaning`). Structured novelty grew colonies 4.8 points over a
    fixed population and 7.4 over random structure, and removed nodes on blind and worn sensors with no labels
    (`assembly`, `sweep`, `adapt`). `docs/architecture.md`, 4, 6 and 7.2.
27. **Every change can be undone; the canaries bound change** (21 Nov, rewritten 27 Nov). A structural step makes a
    new version, keeps the old one as its shadow, stays within the canaries' drift and publishes a calibration
    update, or it is rolled back. The canaries bound how far a change moves the outputs; telling a harmful change from
    a useful one is a separate question, between nodes. Why: the maintenance machinery is what makes changing
    structure safe on a device nobody watches; the canary guard measured change, not harm (`life`, `adapt`).
    `docs/architecture.md`, 7.3.
28. **Links are random and kept** (27 Nov). Each node relates to k neighbours drawn at random (k = 2 to start), kept,
    and redrawn when one leaves. Why: learned wiring read at or below random in every test, while hearing some
    sources mattered (two random sources 3.4 points over none) (`assembly`, `sweep`, `adapt`, `audit`).
    `docs/architecture.md`, 8.2.
29. **Work is chosen by what leads somewhere new, and measured as a device would read it** (21 Nov, rewritten
    27 Nov). Every step and every series answers four questions before it starts: does it make a node more flexible
    alone or the network more of a whole; does it run on a device or end on real data; is it something nobody else
    has, or a step that such a thing needs; is it read by a reader a device could have, beside any oracle. Supersedes
    20's scope: v0 is the architecture of 24 to 28 working on a board, with light-habit as the test bed of a node
    alone. Why: experiments had been chosen because they were easy to measure, and every accuracy before
    serial-experiments `audit` came from a readout refitted daily on hundreds of labels, under which most of node
    learning's gain was found that a device could not read.
30. **A node's front is a plug-in; n³ starts at the units** (27 Nov). How a node turns what it senses into units (a
    sampler, then an encoder) is a plug-in under one contract: it declares its identity (name, version, the hash of
    its parameters), its input kind, its ports (units, largest value), its sizes and its worst-case cost; it provides
    `open` and `step` (deterministic, integer at its output, within its declared ranges, in buffers n³ hands it),
    optionally `propose` (a candidate from a seed) and `learn` (towards a code n³ supplies), and its own golden
    vectors. n³ checks it at the boundary (a conformance harness in every runtime it claims, ranges at run time, the
    measured worst tick) and treats its parameters and state as opaque blobs that it versions and rolls back. No kind
    is written into n³'s source or spec: conv, the leaky bank, random features and prototypes are plug-ins n³ ships.
    Refines 24: n³ checks a front's behaviour, not its rule. Why: with kinds in n³'s source, every new kind of node
    meant changing n³, and its first implementation kept shaping the whole; nothing n³ does after the encoder reads
    anything but units, and every mechanism the experiments kept (the reader, the structure rule, relations, health)
    works on codes alone. `docs/architecture.md`, 2 and 5.2.
31. **A project states its boundary; n³ builds the inside** (27 Nov). A project's deployment file states its inputs
    (kind, range, rate, placement), the outputs it wants (decisions, classes or values, when, where), the feedback that
    exists (which corrections, for which output), its timing, its budget per device, its devices, and the plug-ins it
    offers. n³ builds the nodes, the readers (one per declared output, over one or more nodes' codes, in place of a
    head per node), the links and the membership. A project may offer a plug-in of its own as one more candidate.
    Supersedes 23. Why: a node is no longer an artifact a project designs, trains and ships: the colony chooses its
    members among candidates with no labels (within 1-1.5 points of a rule with labels: serial-experiments
    `assembly`), cheap untrained fronts beat trained ones of the same bytes (`scaling`), and a reader learns from
    corrections what a project used to train (`meaning`). The boundary is what a project knows; the inside is what
    the experiments keep changing, so fixing the boundary early leaves the inside free to follow them.
    `docs/architecture.md`, 3.
32. **A runtime offers its plug-ins; a front is held by its digest and its ranges** (27 Nov). A front's identity is
    its plug-in's name and version and the SHA-256 of its blob, which also tells a damaged blob apart at open; it is
    not a signature, which the security step adds over the bundle, and the digest is what it will cover. Decision 11
    stands for messages: E2c measured that discarding a damaged message loses more than reading an int4 value a
    little off. A bundle has no such middle ground (it opens or it is refused), and an identity of 32 bits would
    collide within a colony's lifetime of candidates (about 1% at 10,000 fronts). A runtime runs only the plug-ins
    it offers: the C runtime takes them as a set when it opens a node, so it keeps no global state (`arithmetic.md`,
    16d); Python registers the ones it ships on import.
    A front's units are int32 on every port, and a step whose units leave their declared ranges fails whole: an
    error that leaves the node as it was, but for the card's flag of decision 33. The plug-ins' own vectors sit with the others in `spec/vectors`,
    so the board's conformance firmware runs them too. Why: a registry inside the runtime would be shared state on a
    device, and a step that broke its ranges and went on would hand the codes, the head and the checks values their
    bounds were never checked for. `spec/front.md`, 4.
33. **The wire names no kind of front; a front that breaks its contract shows on the card** (28 Nov). A node's sender
    type is 1, whatever its front; 2 and 3, which named kinds of node, are retired. A port's id is the one its front
    declares, 1 to 254 (255 marks an extension), and receivers read every port section, in the order sent. A front
    step that breaks its contract sets flag bit 7 of the node's card, which stays until the node changes front
    (a rollback, an installed front, a restart); nothing else changes. A front is a sampler and then an encoder,
    chosen separately; v0 specifies the encoder, and the FRONT section will carry a sampler's identity before the
    encoder's. Refines 30 and 32. Why: with conv's port ids and kinds of node in the protocol, a second plug-in could
    not open in a node or be heard, yet a colony mixes kinds by design (`genomes`: the kind follows the input) and its
    reader reads units per sender, never what a port means. A front is deterministic, so one that broke its contract
    once is faulty, and the card is where the colony's diagnosis looks; what to do about it (rollback, quarantine,
    resampling) stays with `diagnosis`. Views and encoders are chosen separately because what a node sees decides
    what it adds (`scaling`) and turnover's gain was a new view (`audit`). `protocol.md`, 2 and 5; `front.md`, 1, 4
    and 6.
34. **Health is the device's: the colony's score is a report, and a dead sensor is muted and reinstated, not
    replaced** (29 Nov). Each night every node is scored by the membership rule and by its relevance; the report flags
    a node (worth below the bar two nights, or zero), classes it (damage, redundant, or unrelated: relational, not
    damage), names a sensor when two of its device's nodes are damaged, and keeps each node's severity. The device
    mutes a dead sensor's nodes at once and listens to them again when they score again. Membership no longer swaps
    healthy members, and grows for coverage only. Refines 6 and 33 (the card is where the report shows). Why: muting
    at once and reinstating read +2.5 over a life under every reader a device can have, 10 of 10 seeds, with nothing
    lost in calm; the report named a dead camera the night it failed and never raised a false report (`health`,
    local, 10 seeds). Replacing failing or weaker members cost a changing colony 4 to 16 points in calm, half for
    newcomers the reader did not know and half for the churn, and stand-ins cost what newcomers cost (`diagnosis`,
    `newcomers`, `succession`, `health`). `docs/architecture.md`, 7.1 and 7.2.
35. **A reader takes a newcomer up on its first night** (29 Nov). Its code is regressed on what the colony sent before
    it (no labels needed), and its class meaning is taken from the reader's own decisions on that night's moments;
    corrections refine it afterwards. A node back from a mute is no newcomer. Why: read through the slot of the node
    it replaced, or learnt from corrections alone, a newcomer cost a changing colony 3 points more; the reader's own
    decisions come within 1.3 of being told the truth (`newcomers`, local, 10 seeds). `docs/architecture.md`, 6.
36. **Natural is the reader by default; corrections are a setting for a device that cannot keep its statistics** (29
    Nov). Each night the reader refits its readout from running statistics of the codes and of the corrections it
    has had, each class weighing what it weighed in youth and a class it never saw an even share; no moments are
    kept. A device without cold storage for those statistics across nights is configured to learn from corrections
    on its mistakes instead (26), and loses what natural adds where something is new. Refines 26. Why: where a class
    appears that youth never showed, natural names it from 20 corrections a task a day (+19 to +21 points on the new
    classes, +2.3 to +2.6 on their tasks whole, against corrections, 6 of 6 seeds), and where nothing is new it costs
    at most 0.3 (+0.8 while an eye is blind), in a drawn world and in rendered pictures alike (`overnight`, 10 seeds;
    `transfer`, 6 seeds, paired). At 5 corrections a day it names a new class in about 8 days. `docs/architecture.md`,
    6.
37. **Wear is reported, not muted; replacing a sensor is its maintainer's; a relapse is trusted again as quickly**
    (29 Nov). The report grades each sensor's wear by its severity and warns when severity stays at a level two nights
    running; the device mutes only a dead sensor (34), never on a warning. No node stands in for a muted sensor: the
    report names which sensor to replace, and replacing it is for whoever maintains the devices. A sensor muted again
    after a relapse is listened to again as soon as the first time. Refines 34. Why: severity followed a wearing
    sensor's noise (Spearman 0.94) and warned a week before the sensor was useless, where no flag ever came; muting on
    the warning cost 2.2 points in calm under natural, and muting at a severe level gained 0.6 on the worst days and
    lost 0.5 in calm, by muting healthy sensors whose neighbour had been muted; stand-ins for a ten-day outage cost 1.1
    to 1.7 under every reader a device can have; waiting longer after each relapse cost 0.2 to 0.9 on its days, since
    each relapse was named the night it began (`wear`, local, 10 seeds). `docs/architecture.md`, 7.1.
38. **A reader takes a mute up, as it takes a newcomer up** (30 Nov). When its device mutes a sensor (34), a reader
    refits its readout from its running statistics without the muted nodes, the same night, and with them again when
    they are heard again; a muted node is not read as silence. Refines 34 and 35. Why: a robot's controller that read
    a muted camera's nodes as zeros drove worse on every calm day the mute lasted (7.7 worse events a lap, against
    0.05 on days with nothing muted), and over its life muting bought nothing against never muting; refitted without
    them, the day after each fault cost nothing (a blind camera's second day 0.0 worse events a lap, against 13.1),
    calm cost nothing, and the gain came only on days with a node muted (+0.00 on the others) (`route`, server, 6
    seeds). On six new seeds the take-up cut worse events over the life by 1.9 a lap against never muting, every seed
    (`reroute`, local). The fault windows fell by about half (a stuck camera -60 % and -51 %, a blind one -49 %), every
    seed or all but one, with intervals that did not clear. Beside corrections taken at once (39) it made no difference:
    a reader that learns at once takes a mute up by itself (`reroute`). For a reader of classes it is untested: the
    readers in `health` gained from a mute without it. A reader configured for corrections alone keeps no statistics
    to refit from. `docs/architecture.md`, 6 and 7.1.
39. **An output that acts learns from its feedback at once, and its device's own consequences are feedback** (30
    Nov). An output that acts (its action changes what its own nodes sense next, as a robot's steering does) takes a
    correction the tick it comes, not at night. A project may also state a source that says only which way the output
    erred (a line sensor's side, a bumper's), and the reader steps the other way; beside a person's corrections it adds
    nothing, without one it is the best feedback there is. A source that says only that things got worse is not
    enough. Refines 26 and 36 for outputs that act. Why: a robot driving a band while its cameras failed and its lamp
    dimmed made 1.4 worse events a lap over its life from 25 corrections taken at once, against 6.5 from 137
    corrections folded and refitted at night, and 2.8 with the right steering given at every moment and refitted at
    night; the side alone, with no person, cut worse events by 57 % against no feedback, every seed; learning from
    "worse" alone, at either step size, did not (+73 %, and -12 % with an interval that did not clear) (`route`,
    server, 6 seeds). On six new seeds: corrections at once -85 % against none, every seed; the side alone -74 %;
    both together no better than corrections alone (`reroute`, local). Folding the corrections into a nightly refit as
    well cost a little and needed more corrections. **Open**: learning at once can drift where calm days do not test
    it: in 6 of 34 lives a controller that learnt at once turned at its limit on a returning dim, never the first;
    none of 7 that also refitted at night did, and theirs were the only known changes that got clearly cheaper the
    second time (`reroute`). `docs/architecture.md`, 6.
40. **An output that acts is rebased only while the world has moved** (1 Dec). Rebasing (26) stands for
    outputs that decide on what is sensed. An output that acts is rebased only while a gate is open, and the gate
    opens only while every sensor's codes over a recent window have moved together from youth's (a dimmed world moves
    them all; a broken sensor moves one; the output's own errors move none much); rebased, codes are mapped back to
    youth's scale, which the readout was fitted on. Refines 26. Why: rebased all the time, an output that acts takes
    its own errors for the world's: by the last lap, by the last lap while centred, or by the day before, each cost a
    robot 6 to 11 worse events a lap on calm days, and after an upset the window held the robot's off-centre view as
    normal for days (`route`, server, 6 seeds). Behind the gate, dim's cost fell 82 % in every seed with nothing lost in
    calm or on camera faults, and the gate opened on no tick of any other day, only for a lap after each dim while its
    window still held dim (`reroute`, local, 6 seeds; the gate's threshold set by a full-size probe, dim 0.97 to 1.41
    youth deviations, every other day at most 0.37). `docs/architecture.md`, 6.
41. **A dead sensor is muted within the day** (1 Dec). Besides its nightly score, the device scores its nodes over
    each window of scored moments during the day and mutes a sensor at the first window in which two of its nodes
    score zero; it listens again by the nightly rule (34). The window is n³'s parameter, 250 scored moments, the
    shortest at which the score still judges. A project may state `health.mute` as `day` or `night`; left unstated,
    n³ mutes within the day when the device's budget of operations covers scoring a window, and at night otherwise.
    Refines 34. Why: a robot's dead camera cost its whole first day while the score waited for the night; muted after
    the first window instead (half a lap), a fault's first day fell 83 to 85 %, halved in every seed, with no false
    mute and nothing lost in calm; muting from the fault's first moment (an oracle) took all of it, so a fault's
    whole cost is listening to the dead sensor (`reroute`, local, 6 seeds; the blind camera's interval did not clear).
    Over shorter windows (50 or 100 moments) healthy nodes scored zero too; over 250 every dead camera was found and
    no healthy one in two probe seeds (`reroute`'s probe). `docs/architecture.md`, 7.1.
42. **A node is a fixed view; learning lives in the readers** (1 Dec). A node's front and its code do not change on
    the device: no front learns there (`learn` stays reserved), and its relations to other nodes are of fixed kinds
    (identity within a clone group, a published projection, its own code as last sent). What learns is each output's
    reader, at once on a correction and at night from its statistics; whom a reader hears (the take-ups of 35 and
    38); and, open, which nodes a device has (growth for coverage, 34). The self predictor fitted on the device and
    relations learnt by integer LMS (26) are parked with learned relations. Refines 24 and 26. Why: changing a
    published front never paid under a reader a device could have, in four closed worlds (`audit`, `meaning`,
    `gate`, `memory`) or in rendered pictures (-0.1, `transfer`); learned wiring read at or below random (`assembly`,
    `sweep`, `adapt`, `audit`), and learned edges added -0.5 to +1.1 under a device's reader (`adapt`). Readers
    learnt fast instead: 20 corrections a task a day beat a daily refit on 14 times fewer labels (`meaning`), and a
    robot drove best from 25 corrections taken at once (`route`), -85 % against none on new seeds (`reroute`). The one
    place a code may yet need to learn is what its first day never showed: a box new to a robot's route was passed by
    no controller reading codes fitted before any box (`reroute`'s probe). `docs/architecture.md`, 4 and 5.
43. **The device is the unit of hardware** (1 Dec). A device is one processor with integer arithmetic, as small or
    as large as its project's budget, with its sensors, its outputs and its feedback inputs; it hosts many nodes, a
    reader per output it serves, its health, its clock and its heartbeat. A node needs no chip of its own. Several
    devices are for sensors that sit apart, and a radio joins only then; between devices travel codes, heartbeats,
    reports and decisions, never gradients, a front's insides or raw sensor data. Refines 9 and 34. Why: every
    mechanism the runs kept works within one device: health's evidence and remedy are the device's (34; `health`,
    `diagnosis`), a reader can read its own device or every code (`diagnosis`), and the nodes that pay are many
    different views of one sensor (`scaling`); no run has needed a radio. One ESP32-S3 ran n³ for 1.65 million ticks
    over 23 hours with no missed tick (the soak, 19-20 Nov). `docs/architecture.md`, 8.
44. **A reader of decisions refits at each correction as well as each night** (1 Dec). A correction to an output that
    decides is kept in its class's statistics (36) and the readout is refitted from them at once, the same refit the
    night does; the night still refits for what only it does (the take-ups of 35 and 38). Such a reader takes no step
    at once. Refines 36. Why: on budding's frozen life, a reader refitted at each correction read the new classes'
    first days 4.1 ± 1.3 points better as the day is lived [10/10], lost nothing elsewhere (+0.2), and read as natural
    within 0.1 after the night, at 20 and at 5 corrections a task a day (+2.3 ± 0.9 on the new classes' first days);
    a full step at once lost 9 points all day on what the reader knew, and a tenth of one barely moved (`awake`,
    local, 10 seeds). Its price is a solve per correction, the solve the night needs anyway. `docs/architecture.md`,
    6.
45. **A reset lets a familiar behaviour be taught again** (1 Dec). A reset is a third kind of feedback, beside
    corrections and sides: a person says "forget what I taught you about this output", from a source the project
    states (light-habit's long press). The output's reader then keeps each class's statistics scaled to weigh one
    day of presses (the output's `feedback.per_day` moments, its gram, sum and count alike), and from then on every
    moment of that output weighs one: the presses that follow are its new youth. It touches only the output it names.
    For outputs that decide (natural, 36 and 44); outputs that act learn at once and need none yet. Refines 36. Why:
    natural weighs each class as in youth, so a day's presses cannot outweigh youth's hundreds of moments: in a toy,
    no reader without a reset taught a changed habit again and kept it (`reteach`'s probe). Two familiar classes given a new answer
    read 29.1 ± 5.5 points better after the night with the reset [10/10], at +0.6 on the rest of their tasks; a reset
    given by mistake cost the rest of the reset task 4.1 ± 1.7 for the rest of the life. Keeping the past as one
    moment, or nothing, taught the change a little faster but cost the rest 4.4 and 5.8, and a slip 9.7 and 11.2; the
    board's full step at once reteaches 5 points less and costs 9 to 10 elsewhere (`reteach`, local, 10 seeds, at 20
    and at 5 presses a day). An undo the same day (a second reset restoring what the first dropped) is open.
    `docs/architecture.md`, 6.
46. **n³ is an engine for local adaptive systems: one runtime, reached from any language, and its parts kept apart**
    (2 Dec). The maintainer's idea: n³ is an engine as browsers and games have engines, a structure that
    works, not a library to build on; what matters is using it from different languages and projects, not having
    kinds of runtime. A project's nodes and readers are built once, by n³'s builder (Python), into bundles; one
    runtime runs them, the C runtime; other languages reach it through bindings (Python's is `n3.c_runtime`, cffi
    over `n3.h` as the compiler reads it, its struct layouts checked against gcc's). The golden vectors are the
    contract for any runtime: a bundle and its inputs give exactly these bytes, whichever runtime reads them. The
    parts: `spec/` (the rules and the vectors), `runtime/` (the C core `n3/`, its ports, tests and firmware),
    `plugins/` (one folder per plug-in with its rule, its Python and its C, a package and a component named
    `n3_<name>`; `n3_plugins` is the set n³ ships), `python/n3` (the builder, the binding, the `n3` command; the
    package is `n3-engine`). Refines 22 and 30: a plug-in's rule lives in its folder, no longer under `spec/`. The
    Python runtime stays the reference until the binding carries what the simulation and the experiments use;
    retiring it is its own decision. This step tested the binding: the C runtime reproduces the node, resolver,
    reader, natural, liveness and health sets through it; slice and plug-in sets still run on the reference alone,
    and the C tick has no phases, which the simulation needs to deliver within a tick. Why: written twice, every rule
    costs twice and an outside plug-in ships its kernel twice, and two runtimes written by the same hands agreeing
    mostly catches porting slips, not a misreading of the spec.
47. **A project describes its nodes in Python classes and its wiring in one file; n³ builds one bundle per device and
    runs its loop** (2 Dec). The maintainer's idea, refining 46: n³ should be used as an engine, flexible,
    transparent and professional. A node type is a Python class inheriting `NodeV1`, in any module of the project:
    what it reads, its sampler (any Python function of a reading, tabulated by n³), its front, what it is fitted on;
    it runs at build time only. Fronts and samplers are classes inheriting `FrontV1` and `SamplerV1` whose `build`
    composes n³'s integer operations (`OpsV1`); the graph goes into the bundle as data, and the C runtime implements
    each operation once, so a new front needs no C; an operation outside the set is a C plug-in under the contract of
    30. Base classes carry their contract's version, as the vector sets do. `n3.toml` (the deployment file) lists node
    instances: a type (`module:Class`), an input, arguments; n³ finds nothing by folder or file name. `n3 build`
    writes one bundle per device with a DEVICE section, and the device loop is n³'s (`n3_device_open`, `_input`,
    `_output`, `_feedback`, `_run`), in C and through bindings. Refines 23 (a project designs node types, as classes
    against n³'s contract), 30 (a front is a graph of operations; the function table remains for operations) and 31
    (n³ derives everything after the units, assigns ids and wires the parts). The sampler belongs to the node, since
    its codes are fitted on sampled readings. Why: a node was assembled by each project in its own code, its encoding
    written twice outside the bundle, every plug-in written in two languages, and every firmware wrote the device loop
    itself. `docs/architecture.md`, 14.
48. **Readers get a class of their own; the operation set is versioned apart; a node without a head carries no
    canaries** (2 Dec). The maintainer's answer to the open questions of 47: readers will be experimented
    on, so an output may name a reader type, a class inheriting `ReaderV1` whose members (what it hears, how it
    learns, its starting readout) are optional, a type overriding none being n³'s standard reader; a reader type
    configures a reader whose rule the runtimes have (16e, 16f), and a new way of reading enters the spec once an
    experiment shows it pays. The operations have a set version of their own (`OpsV1` first), apart from the node,
    front and reader contracts, as ONNX's operator sets are apart from its model format: a set only grows, a graph
    names the version it needs, a runtime refuses a graph that needs more. A node without a head carries no canaries:
    they guard a change n³ makes to a node (27), and nothing changes a published front on the device (42, a damaged
    blob caught at open by its digest), while a broken sensor is health's (34; named and muted in the demo); the guard
    returns, its canaries recording codes, with growth (7.2). Why: a contract and the operations change at different
    paces, and a runtime must say plainly which graphs it can run; canaries on headless nodes would guard what cannot
    happen. `docs/architecture.md`, 14.3b and 14.4.
49. **The Python runtime is retired: C is the only runtime, and Python is the builder and one binding** (2 Dec). The
    maintainer's cut, refined: front, node, resolver, reader, health, liveness, rhythm and the device loop
    run only in C. In Python, `n3.runtime` is the public face (`Node`, `Resolver`, `Device`, `DeviceLoop`, `Health`,
    `Liveness`, `Rhythm`, `Front`, `offer`, `N3Error`, the report types and the `N3_*` constants), `n3._native` is
    private (finding and building `libn3.so`, the cffi declarations from `n3.h` as the compiler reads it, error
    checks), and `n3.parts` holds the bundle parts builder-side (`NodeParts`, `ResolverParts`, their bundle read and
    write). A runtime object is opened from bundle bytes alone; parts reach it only through `from_parts`, so passing
    parts where bytes are meant is a TypeError, never a silent dispatch. Another language's binding replaces
    `n3._native`, not `n3.runtime`'s API. The rule tests that compared Python with C now check the C runtime against
    hand-worked spec formulas, and the coverage the cut dropped (health's sums at 2^24 rows, the natural refit's
    internal factor bounds, the rhythm counters' wrap) is rewritten as C tests. The builder's fitting helpers split:
    float host math (percentiles, SVD and CCA, readout fitting) stays in the Python builder, where numpy belongs;
    the integer helpers the C API already exposes (`n3_calibration_table`, `n3_novelty`, `n3_project`) are called, not
    reimplemented; array-wide integer helpers with no C entry point (encoding codes, standardising, pooling over an
    experience) stay builder-side, their fitted bundles verified by opening them on the C runtime. No new host-only
    C API is added for fitting. Refines 46 (the Python runtime no longer stays even as a reference; the golden
    vectors are the contract, checked through `n3.conformance` on the C runtime alone).
50. **A graph travels as the blob of one front plug-in, its layout stated and checked, its storage set by its ranges**
    (2 Dec). How 47's graphs reach a bundle, the maintainer having left the operations' form open ("whatever makes
    more sense"): a graph is the blob of a front plug-in every runtime offers, `graph`, so the FRONT section, the
    plug-in contract (30) and a front's identity (32) stay as they are, and a C plug-in stays possible beside it (the
    escape hatch of 14.4). Each value's range follows from its inputs', which sets its storage (u8 to i32, so conv's
    activations keep one byte each) and refuses at open any graph whose arithmetic could leave int32. The blob states
    what open derives (each value's shape, range, storage, scratch and state offsets) and a runtime checks it, so a
    step runs from the blob alone and a runtime keeps no table per graph (a C front holds 256 bytes of parameters);
    offsets are the builder's (first fit), held only to no two live values sharing a byte. Why: one front plug-in
    keeps every format and check n³ already has, and ranges known before the first step are what lets n³ derive what
    plug-ins declare by hand today. `spec/ops.md`.
51. **C plug-ins become operations** (3 Dec). Conv and the leaky bank exist only as Python graph fronts
    (`ConvGraph`, `LeakyBank.build`); the C runtime offers `graph`, and the C plug-in sources go away. A front the
    operations cannot say stays possible as an operation plug-in: outside C code against `n3.h` alone, offered to the
    runtime through `n3.runtime.offer`, restating architecture 14.4's escape hatch for operations. The vectors'
    `conv_v1` and `leaky_bank_v1` blobs become graph blobs, their units unchanged bit for bit. Why: every front n³
    ships is a graph already, giving its plug-in's units bit for bit, so the C kernels carry each rule twice and an
    outside plug-in would ship its kernel twice; one interpreter runs any front, and a new front needs no C.
52. **The deployment file names no plug-ins, and a reset scales both kinds of reader to one day of presses** (3 Dec).
    `graph` is the only front n³ ships and every front a node type makes is a graph of its operations, so the
    `plugins` list only checked that a name sat in the registry; the file drops the key, project-owned keys aside
    (`deployment.md` leaves unknown keys alone). What need be offered in advance is refused at bundle open instead
    (`front.md`, 4). Decision 45's reset (statistics scaled to weigh one day of presses) is extended to the
    corrections reader: its readout scales by the same 1/per_day, so a day of fresh presses outweighs the past the
    same way in both kinds, and `feedback.per_day` becomes the reset's weight. `arithmetic.md` 16e and 16f now state
    it; the reset is a runtime call, not a bundle section, so no vector changes. Naming a reset source in the file
    (for the device to call it) stays open. Why: a key that cannot change what n³ builds is ceremony, and corrections
    with a full step could not let go of a changed habit (`docs/architecture.md`, 6, the reset). `spec/deployment.md`,
    `spec/arithmetic.md`.
53. **A project states needs; n³ derives the representation and the learning settings** (3 Dec 2026). What a project states is the boundary of decision 31: inputs, outputs and classes, feedback kind and expected rate, reaction time, tick and budget per device including kept bytes. Everything after that which a device computes from the boundary plus measured quantities (worst tick, event rate on the recorded experience, budget) is derived, not stated per behaviour: the front parameters (for a leaky bank its time constants and jitter count, for any front whatever its plug-in declares, chosen among the plug-in candidates that fit the budget), the sampler encoding, the corrections step, the rebase time and which nodes a reader hears. A project may still name a node type, a sampler function, an encoding and a reader type explicitly; where it does, n³ builds what it named and checks it against the budget, and the derivation is refused as not stated for that part. Where the budget cannot hold the derived setting, the builder reports the setting it can give and refuses the rest, as it already does for the alarm window. Refines 16, 21 and 31. Why: light-habit's board could learn two steps and could not keep three without retuning taus and step for each wish; that tuning lives in the front, which is fixed once published (42), so the reader inherited drift it could not remove. The experiments settled that what learns is the readout and whom it hears (26, 42), that different fixed views add (`scaling`, `genomes`, `transfer`), that fixed expansions with plastic readouts are the convergent design (the fly, the cerebellum, reservoir computing, extreme learning machines, all from memory, `docs/architecture.md`, 4), and that in-front adaptation never paid under a device reader (`audit`, `meaning`), but they did not settle a formula for front parameters from stated needs that holds across front kinds, domains and scales. The formulas stay open until a job in serial-experiments 03 stage 2 compares hand, derived and oracle candidates across front kinds and sensor domains by presses, time wrong and flips in steady light, including a domain where the derived cap is predicted to lose. `spec/defaults.md`, Deriving settings; `spec/deployment.md`, Derived settings. `docs/architecture.md`, 3. Part settled by decision 54 below.
54. **Front memory is capped at the reaction window; youth consolidation is what holds it** (3 Dec 2026). Refines decision 53. The derive job (serial-experiments 03 stage 2, `derive`: 96 local units, 16 arms x 6 seeds) compared hand vs capped leaky banks (8 taus plus jitter vs 4 taus with the slowest at 25.6 s capped at the 30 s reaction window) and hand vs capped window means (300 vs 30 ticks long), with clean protocol (settled teaching only, fresh noise reversed blocks) on light steady blocks and shared-base steady/ramp windows. Without youth, both readers (mistake-driven NLMS and press-folded natural) fail to hold the capped leaky front: the last taught block overwrites earlier ones. With a youth batch (one hour per scene, every minute sampled into natural statistics, refit as a batch ridge) the capped front holds the two-step wish with 0% wrong and no steady flips on both families. Reader-side rebasing and in-front gain both lose on this level task. The ramp loss is as predicted, so the cap is a default for keeping a decided wish, not a universal compressor for gradual tasks. Closed here: per-wish tuning of taus and jitter. Open: the corrections step, the sampler encoding, the rebase time and the heard set. Why it generalizes: the cap is front-agnostic (memory capped at the stated reaction window, no per-kind numbers), and youth consolidation is the clutch that carries across wishes without retuning. `spec/defaults.md`, Deriving settings; `spec/deployment.md`, Derived settings.
55. **The cap stays, youth goes: a person's presses teach a capped front, and a device keeps what they taught** (5 Dec
    2026). Refines 54 and 52. The derive job re-run with a person's protocol (press whenever an LED is wrong, at most
    once per 30 s, two teaching days; serial-experiments 03, `derive`, 102 local units): the capped leaky bank holds
    the two-step wish with 0% wrong and no flips in steady light after about 4 presses, while the hand bank, whose
    slowest means take hours, is wrong 11% of the time and flips about 80 times, the board's night of 3 Dec in small.
    54's run taught each scene once and its natural reader regularised the bias instead of the first feature, so even
    the level alone failed; its conclusion that youth consolidation is what holds a capped front does not stand. So
    the cap stays as the derived default for a leaky bank (`derived_taus`), and `outputs.youth` (a labelled file
    folded into the readout at build time) and `n3 record` go: labels a person must make before the device runs are
    not the local path, and on the board a youth readout left presses unable to flip the LED until a reset. Three
    steps (on, off, on as the light rises) are a level code, not memory: one-hot bands of the level, equal steps of
    the encoded byte, held the three-step wish in every seed with about 6 presses; they are a project's front, built
    from OpsV1 (two `conv2d` steps and a `sub`), not n³'s. With them: **a forget** beside the reset, both device calls
    the firmware chooses between (`n3_device_forget` back to the bundle's readout; `n3_device_reset` keeping the past
    at a day's weight, which `reteach` found the better default, and which on a step reader changes no decision by
    itself but lets the next presses win); and **the readers' state kept across restarts** as bytes the firmware
    stores and gives back, refused when the bundle changed (`arithmetic.md` 16e, 16h, 16i). Why: on 3 Dec every
    serial connection rebooted the board and every reboot undid the presses. And **a lone device sends every change
    of its codes** (θ = 0, `derive.send_theta`): θ saves the radio, and a deployment of one device has none to save,
    while on the board's simulation a reader with θ = 0.85 held a level sent mid-change (the rest of the change stayed
    under the threshold), so a steady light read differently by the side it came from, and a one-unit band change
    was never sent at all. The demo, one device, with it: health names and mutes as before; before the fault the LEDs
    wrong 4.5% of the time instead of 6.0% and flip 0.2 times a day instead of 1.5 (`device_v1` regenerated). A leaky
    bank's change units keep a residual that depends on the side the light came from (a mean rising stalls short of
    its input by up to 2^shift − 1 units), which calibration magnifies; a readout taught in a transient leant on them
    (light-habit's three-step simulation: 29-43% wrong with them, 0% without), so light-habit's readers hear levels
    and bands. Open: natural readers that start empty
    never learn from presses when their first answer is one of the classes (only the other is ever pressed); the
    window families fail in the dark under presses, so the cap's claim to be front-agnostic is untested.
56. **A leaky mean carries its remainder** (5 Dec 2026). Refines 51 and 55. The `leaky` operation keeps, per element,
    the mean times 2^shift with what the shift has not yet paid out, `c = c + (x − (c >> shift))`, and gives
    `c >> shift` (`spec/ops.md`, 7.6); before, it added `(x − m) >> shift` and dropped the remainder. Why: rounding
    each step toward −∞ made a mean stop short of a rising input by up to 2^shift − 1 while landing on a falling one,
    so a steady light's change units depended on the side it came from; its time constant depended on the direction
    too (at shift 12, 39 % slower rising and 21 % faster falling), and at shift 16 a rising mean never moved. The
    rounding job (serial-experiments 03, `rounding`, 145 local units: floor, nearest, toward and carry, alone and on
    the board's lives at 0.1 s through n³'s codes and calibration) found the carry alone exact both ways at every
    shift, at its stated time constant; on the hand bank (shifts to 16) the step reader went from 119 steady flips
    and 2.5 % wrong to none; on the capped bank, whose residual is a tenth of a code, no rule showed. Its bar that no
    rule costs anything on the capped bank failed only on a natural reader hearing change units, which is 67 %
    wrong under every rule (below); the maintainer adopted the carry on that reading. The price: the state holds the
    mean times 2^shift, so a graph whose carry could leave int32 is refused at build and at open, which bounds a leaky
    bank on bytes in Q8 at shift 15 (the light probe's 6,550 s mean at 0.1 s no longer fits; the bank n³ ships for it
    stops at 3,280 s). Every vector set with a leaky operation was regenerated (a change of outputs). The same job
    found what decision 55's "calibration magnifies" was: not the residual but the transient. A person presses in
    the first seconds of a new light, standardised change units are then at about ±8 standard deviations, and a
    natural reader folds that row for good: a job of its own. Open: the readers' rebasing (`arithmetic.md`, 16e)
    keeps its running mean and deviation with the same floor shift.
57. **The rules of the fronts n³ ships live in the spec; the standard set lives with the runtime** (5 Dec 2026, the
    maintainer's call). Refines 51 and 46. Since 51 the fronts n³ ships (conv, the leaky bank) are graphs: their
    folders under `plugins/` held one rule document each, and `plugins/n3_plugins` the C set that offers `graph`. A
    rule is the spec's, so their documents moved to `spec/fronts/` (`conv.md`, `leaky-bank.md`); the set moved to
    `runtime/n3_plugins` beside the rest of the C, and `plugins/` left the tree and the Python path. Their builders
    stay `python/n3/plugins/<name>.py`. An outside plug-in keeps the folder AGENTS.md describes, in its own
    repository or project. No rule, format or output changed. A project that names n³'s component path (light-habit's
    `CMakeLists.txt`) changes it when its pin moves.
58. **A node has no head, no canaries and no shadow** (6 Dec 2026, the maintainer's call). Refines 48; closes 5 and 27
    until growth. Since 48 nodes built by the engine carried neither a head nor canaries; heads, canaries, the shadow
    front and rollback lived on only in nodes built the old way (`node_v1`, `node_state_v1`, the simulation). They
    leave the format, the runtime, the builder and the tests: the HEAD, CANARIES and SHADOW sections, a node's class
    and confidence, the canary check, budget and measurement, rollback, `n3.head` and `n3.maintain`. A node sends on
    change alone. The header's byte 4 and the node card's bytes 2, 3 and 10 and flags 3 and 4 are reserved and 0:
    the header's length and the card's are shared with every message kind and the reader card. Alarm recalibration
    and calibration updates stay. `node_v1`, `node_state_v1` and `resolver_v1` were regenerated, the node report
    lost its class and confidence (`device_v1`), and the op codes of the vector sets were renumbered. With no class
    to send on, the simulation's covered camera falls almost silent and its peer alarm and quarantine no longer
    come, and with fewer sends the cameras' cross-modal alarm on the wrong sound does not fire either: a node's checks
    see a sensor only when it sends. Why: deciding is
    the readers' (26, 42), nothing changes a published front on the device (42), and a broken sensor is health's
    (34); kept beside them, heads and canaries were a second way to decide and a guard for what cannot happen,
    carried by every reader of the code. The guard comes with growth, its canaries recording codes
    (`docs/architecture.md`, 7.3).

59. **The Rhythm Machine owns a device's time** (6 Dec 2026). Every part read its own clock:
    the device and the Rhythm Machine counted skipped ticks, health and the nodes and readers did not, so health's day
    shrank, freshness stopped in a gap and trace ids drifted. Now the Rhythm Machine hands each part one now a tick (the
    tick, the night, the place in the day, whether the tick before was skipped), and each rule says what a skipped tick
    means for it (`arithmetic.md`, 16j). Refines 21 and 22: the pacemaker still says when, the night still comes D ticks
    after the last. Restarts keep the place in the day in the stage's second part.
60. **A device keeps its days across restarts, in bytes of their own** (6 Dec 2026, the maintainer's call).
    After a restart the night came D ticks after boot, and health's nights, commissioning, baselines and
    mutes started again, so a muted sensor was heard again by every reader; light-habit's board restarts whenever the
    serial logger connects. Now a device gives its days (the place in the day, the nights run, and per node health's
    mute, run of good nights, last worth, baseline and commissioning record) as bytes beside its readers' (16i), and
    taking them back re-mutes in every reader the nodes health had muted (`arithmetic.md`, 16k). Bytes of their own,
    since they change at another pace: the place moves every tick and is worth saving every so often and after each
    night, while the readers' bytes (up to 6.6 KB) change with presses, and light-habit's saving of them stays as it
    is. Health's sums of the day are not kept (up to 10 KB a node, too large to write often): the ticks before a
    restart are not observed, as skipped ticks are not, so a restart costs at most that night's score, and a night
    with no score neither flags nor reinstates. t is not kept: a restart is a new life to its listeners. The time
    between the last save and the restart, and the time off, are lost unless the firmware knows them and gives them as
    skipped ticks. A night aligned to a real clock waits for a project that has one (`arithmetic.md`, 17). Refines 55
    and 59.
61. **A device takes its natural readers' statistics back after a restart** (6 Dec 2026, the maintainer's call). Since
    36 a natural reader's statistics were the device's kept bytes, which the caller places, yet `n3_device_open`
    started them empty, so a restart lost every press a natural reader had folded (the readout came back with 16i's
    bytes, but the next refit forgot it). Now opening marks the kept bytes with the device's mark, their length and
    its bundle's fingerprint, and takes each natural reader's statistics back when they carry them and lie within what
    folds and resets can give; otherwise that reader starts empty, as before (`arithmetic.md`, 16i). The device says
    which readers it took back. The bounds of each sum do not make statistics the sums of real rows, so the refit's
    solve now also refuses |z| or |w| at 2^36, which real rows never reach (16f): no output of real statistics
    changes, and damaged ones cannot overflow. The kept bytes are what precedes the refit's work area in
    `n3_device_kept_t` (`N3_DEVICE_KEPT_BYTES`), so a firmware keeps those alone. `device_time_v1` regenerated: after
    its restart the natural readers keep their statistics. Refines 36 and 55.
62. **A device's limits are its project's, written by the build** (6 Dec 2026, the maintainer's call).
    n³ holds a device in fixed memory with no heap, in arrays sized when the firmware
    compiles, and those sizes were n³'s own constants (4 nodes, 4 readers and 2 natural readers a device): every
    project got the same, a 9-stream wearable was refused (serial-experiments 07, `notice`) and an S3 with 8 MB of
    PSRAM got a small chip's caps. Now a project states each device's budget (`devices.bytes`, `devices.kept_bytes`),
    `n3 build` writes beside each device bundle a limits header sized exactly to it and refuses a device whose state
    does not fit its bytes, and a firmware compiles n³ with that header (`deployment.md`, "A device's limits"). Unnamed,
    n³'s defaults stand. The limits stay upper limits counted in parts: a bundle beyond those a firmware was compiled
    with is refused when it opens, as before, so a firmware that flashes bundles apart from itself is rebuilt when its
    bundle grows. They change how much memory a device holds, never what it computes: every vector is the same at any
    limits that hold its bundle. A device laid out at run time in memory the firmware gives it (one firmware for any
    bundle that fits, a budget in bytes rather than in parts) is the later step, for a project that changes its
    bundle's shape without rebuilding firmware; the deployment file and the build's checks stay as they are for it.
    Per-part limits (a node's units, a reader's features and classes) are not yet derived. Since a firmware's files
    could see other limits than the runtime it links, the library passes the header to whatever links it, and a
    device opened at sizes that are not the runtime's is refused before anything is written (the maintainer's
    decision, 6 Dec 2026, after Linux's sized structs and its refusal of modules built for another configuration).
    Refines 36 and 53.
63. **A press names its class** (6 Dec 2026, the maintainer's decision; the micro:bit's `held`). A project may state
    the class a feedback source's press names (`feedback.class`): the press says "it should be this class now", and
    corrects the output's reader as a correction naming that class does (`arithmetic.md` 16e and 16f), so a button per
    class teaches an output of any number of classes, as a word's label will. A source that names none says "wrong",
    for an output of two classes only, as before; a "wrong" source on more classes, or a class its reader lacks, is
    refused when the deployment loads and when the bundle opens. The DEVICE section carries it in a byte that was
    reserved, 0 for "wrong", so every bundle built before reads as it did. The device call becomes `n3_device_press`:
    what a press means is the bundle's, not the call's. Unchanged: a press on a decision that was already its class
    changes nothing (both kinds of reader learn from mistakes). Why: the rule was specified and measured at the reader
    (26, 36 and 44: corrections that name the right class, 20 a task a day), and the device loop only lacked the
    wiring, since light-habit's outputs have two classes. Open: whether a press that confirms a right decision should
    teach (55's empty natural reader never learns the class it already shows; 44's full step at once cost 9 points on
    what the reader knew), to be tried on the board before any series. Refines 31 and 55.
64. **A press may confirm a right decision, by a step of its own** (6 Dec 2026, the maintainer's decision; the
    micro:bit's `held`). The maintainer's idea, from `held`: teach the right position, not only say "wrong". Since 63
    a press names its class, but on a decision that already was that class it changed nothing. A reader of corrections
    now takes a confirmation with its own confirm step (`outputs.confirm_step`, 0 when not stated): the same
    normalised step as a mistake's, so on the confirmed moment the decision stays and its margin grows. 0 keeps every
    reader as it was, and every bundle built before is rebuilt (19: the LEARNING section grows by the confirm step and
    two reserved bytes). A natural reader takes no confirm step: a confirmation folded into its statistics would weigh
    the class it already shows, which nothing has measured. Why: 63 left it open, with evidence both ways (55's empty
    natural reader never learns the class it already shows; 44's full step at once cost 9 points on what the reader
    knew). A step of its own lets the board try a small one without touching the mistake's. What it tests: on `held`,
    whether confirming presses keep a taught way of holding from flipping near its edges, and at what step (the
    micro:bit's `held`). Open: a series only if the board shows the problem and no step can be chosen from it; a
    natural reader's confirmation. Refines 63.
65. **An output that acts is taught by a demonstration on the device, then learns at once behind the gate, with no
    night** (7 Dec 2026; the maintainer's calls: a device call ends the demonstration, and an output that hears
    nothing goes to its safe value). An output may act: a whole value every tick within a range
    the project states, with a safe value and, if stated, a slew limit (`arithmetic.md` 16l). It starts **teaching**:
    a person drives, the firmware hands the device a target each tick, the device acts it and keeps the tick as a row
    of statistics; a device call ends the teaching, the readout is refitted from the rows (a ridge on the target) and
    the gate's reference is taken from the codes the teaching saw. Then it **acts** its readout: a person's target is
    taken at once (39's normalised step) and kept as a row, and a side source moves the output on its recent inputs
    the other way (39). It has no nightly refit and no carry at night; a mute or an unmute (34, 38) is taken up by a
    refit from the rows on what is heard, keeping what was learnt at once. It is rebased only behind the gate (40). A
    copy of a taught device's bytes may be given to another unit of the same bundle, whose gate then takes its
    reference again over its first day there. When nothing it hears is usable, it goes to its safe value. Why: put
    together for the first time, this design drove 71 to 97 % fewer worse events than a fixed driver in every seed, at
    no cost in calm; one day of demonstration was within three (bar 3); taught from nothing by corrections or a held
    wheel it was not (bar 1, four arms), so a demonstration made on the device is the start, and none made on the host
    before it runs (55's line: the maintainer, 6 Dec 2026); a copy whose gate measured against its own first day drove
    within a unit taught itself, while a copy carrying its teacher's reference took the other unit for a moved world
    and rebased on most calm ticks (bars 4 and 5; `clone`, server, 6 seeds). The gate is insurance: without it five
    seeds drove as well and one ran away for days (`ungated`, local, 6 seeds). With it no life ran away in 36, so a
    nightly refit had nothing to stop and bought nothing, and carry at night made dim days dearer (`nights`, server,
    12 seeds: bar 7 null, bar 8 failed). **What the integers change, and step 3 re-measures** (`route` and `reroute`
    on n³'s runtime): the gate's running statistics are a leaky mean and deviation over about 2^r ticks in place of
    the lab's window of a lap's codes, which a device cannot hold; the step, the trace and the ridge are integer forms
    of the lab's; and the lab's demonstrator wavered on purpose (its dither), which a person driving may not.
    **Open**: teaching from nothing, a reset or forget for an output that acts, the mute within the day (41), and
    self-motion (the output as an input to health's relations). Refines 26, 36, 39, 40 and 55.
66. **v1 is one robot that acts, simulated, on n³'s own runtime** (7 Dec 2026; the maintainer's scope, after 20 set
    v0's). v1 is feature-complete when one device drives a simulated robot through what the lab showed: taught by a
    demonstration on the device, corrected at once, stepping away from the side it erred by (39), rebased only while
    the world has moved (40), a dead sensor muted within the day (41) and taken up (38), what it learnt copied to other
    units of its bundle (65). Two worlds prove it: series 06's road (`route`, `reroute`, `detour`) through the device
    loop, then a robot in Webots as the final milestone, n³ linked into its controller in C as into a firmware, with
    several kinds of sensor, two outputs that act, restarts and a fleet given one robot's copy; each against bars fixed
    before its run. Messages between devices, bodies (the walker, the maintainer's body graph), readers per mode and
    self-motion are v2's. Why: every piece of the one robot stands on evidence at layer 05 and a decision, so v1
    moves evidence onto the product without research on its path, but for one rule (41's window on published codes,
    a serial-experiments job first); the walker needs research first (series 08: no layout walks without a reader
    per stride step, and no fixed memory of the body keeps the stride, `remember`). Webots over the other worlds
    considered (series 08's table): a controller in C tests the path a robot maker takes, not a binding; MuJoCo's
    strength is bodies, kept for v2; Gymnasium's worlds hold no real sensor kinds; MiniGrid tests memory; Godot's
    physics is less exact; PyBullet is no longer actively released. The list and its order: `docs/ROADMAP.md`, v1.
67. **What a device learnt travels as a snapshot it writes on a device call** (7 Dec 2026; the maintainer's calls,
    from their aim for a copy: "some snapshot method that gets triggered and sends what should be sent somewhere that
    receives it, and that should be able to be set again on the same device or another"). The firmware asks for a
    snapshot by a device call (`n3_device_snapshot`), mapped to a gesture or command of its own, as `taught`, reset
    and forget are; n³ defines the snapshot's bytes and their checks, and the firmware carries it over whatever link it
    has (USB serial now, a network later), as gestures, storage and logs are the project's (55). A snapshot holds the
    saved bytes and the readers' statistics, written field by field, and a SHA-256 of the whole: it arrived whole, but
    nothing says who wrote it; a maker's signature comes with the bundle's in the hardening phase. Taking one back
    (`n3_device_load`) is the same on the unit it came from and on another: the firmware starts a reference day on a
    new unit (65), and nothing in a snapshot names a unit. Health's record and the device's time stay out: they are
    the unit's own. Why field by field and not the kept bytes as they lie: the kept bytes are laid out by a firmware's
    limits header (62), so a copy of them moves only between firmwares built alike, and checking them where they lie
    would read a struct out of a byte buffer; written by field, a copy moves to any firmware that runs the bundle, and
    the device checks it whole before anything changes. The host checks a snapshot against its bundle by taking it
    back on a device opened from that bundle in the host library: one runtime (49). `arithmetic.md` 16i.
68. **A device lives in one block of memory, laid out from its bundle** (7 Dec 2026; the maintainer's decision, after
    the v1 review; refines 62). The firmware gives `n3_device_open` one block (an aligned static array, or memory
    it sets aside at start) and its length; n³ lays the device out in it from the bundle when it opens: each node, each
    reader and its statistics or rows, health and the scratch, each sized to its own part (a reader's features and
    classes, a node's units and state, health's nodes) rather than to the largest any project could have. The device is
    opaque to the firmware; nothing is allocated after it opens, and a block too small for the bundle is refused with
    the bytes it needs. The one number left when a firmware compiles is the block's length, the deployment file's
    `devices.bytes`; n³'s build integrations (the ESP-IDF component and CMake, `n3-sys`'s build script) read it from the
    project, so nobody handles a header. The limits header and its defaults go; the budget, the build's check and the
    refusal stay. What it costs: an overflow from one part's region into the next stays inside valid memory, so a test
    build places guard bytes between regions and checks them after every call, under the sanitisers; the layout's
    arithmetic refuses overflow and is fuzzed with `n3_device_open`; reading parts out of the block is outside C99's
    strict aliasing rule, so n³'s sources build with `-fno-strict-aliasing` (embedded libraries' common practice:
    FreeRTOS's static allocation, lwIP's pools, from memory). What it gains: one firmware for any bundle that fits its
    block; RAM to what the bundle needs (the demo's natural readers need about 4 kB of statistics each, not 70.7 kB);
    and a struct layout that no longer reaches the firmware, so no limits can disagree. Why not another language or a
    compiler at run time: sizes are needed before the firmware links whatever the language, and n³'s rules (49:
    one runtime, checked bit for bit) favour keeping the one C runtime; Zig's compile-time code could size types from a
    bundle, but would mean rewriting that runtime, and its support for the ESP32-S3's Xtensa core is not official
    (from memory, to check). Node and reader states keep n³'s caps for one part (a node's units, a reader's features) until they too are sized
    by the bundle. `deployment.md`, "A device's block".
69. **What a device keeps, and what it copies, is a snapshot** (7 Dec 2026; the maintainer's decision, from their
    question after the v1 review: "should save be just a kind of local snapshot?"; refines 55, 60, 61 and 67). A
    device writes one format, the snapshot, in two scopes: a **local** snapshot holds what its readers learnt
    (readouts, statistics, rows) and the unit's own (its days and health's record), for the firmware to keep across
    restarts; a **copy** leaves the unit's own out, for another unit (67). `n3_device_load` takes either back, checked
    whole; a local one restores the days and health's record as well. The saved bytes, the days as bytes of their own
    and the kept bytes that lived across restarts in place go, and with them the kept bytes' mark, length and
    fingerprint and their take-back on open (61): statistics are working memory in the device's block (68), and a
    restart gets them back from the last local snapshot. Why: three things to keep (saved bytes, days, kept bytes in
    memory that survives a restart) asked a firmware for memory it seldom has (an ESP32's memory that survives a
    restart is a few kB, from memory); light-habit keeps its saved bytes and days in NVS and loses its natural
    statistics at every power cycle. With parts sized to the bundle (68) the statistics are small enough to write
    (11.9 kB for `device_act_v1`'s whole snapshot), and one format has one check path. What it costs: a save writes
    the statistics too, not only the readouts (812 B for `device_act_v1`), so the firmware's cadence (after a press,
    after a night, every few minutes for the days) writes more flash; NVS levels its wear. `arithmetic.md` 16i and
    16k.
70. **Health reports by default; a project opts in to the mute** (7 Dec 2026; the maintainer's call, from the probe of
    the mute within the day). Health's first use is the report: what seems wrong, for whoever repairs the device,
    where a few false suspicions cost little; its second is adapting, the rest of a body working around a failing part
    (v2). A device with health scores its nodes and reports every night and mutes nothing unless its project states
    `health.mute`: `night` mutes by 34's rule; `day` also scores each window of 250 counted ticks within the day,
    reports the sensors each window names, and mutes a sensor named in two windows in a row. Refines 34 and 41: 41's
    window of 250 stays, its single window becomes two in a row, and its default, derived from the budget, is gone.
    Why: the mute became the default where it paid, a robot's dead camera (`reroute`), and nothing says it pays
    elsewhere. On published codes one window names a healthy camera on a still stretch of road, which looks frozen for
    half a lap (2 windows in 2 lives, alternate half-laps); two windows in a row, or one of 500 ticks, named none and
    named every dead camera after one lap instead of half of one; the units before rounding, or only the ticks whose
    code moved, named the same healthy windows (06, `probes/day_mute.py`, the fixed driver's life, 2 seeds). Waiting
    the second window costs, by timing alone, a third of a fault's first day instead of a sixth; v1's step 5 measures
    it on n³'s runtime. The window's sums double health's memory per node, so only a project that asks pays them.
    **What the night mute costs an output that acts** (26 Dec 2026; serial-experiments series 09, job `doubt`, a
    simulated road robot; worse events a lap, fewer is better): the camera was stuck for one day, so the mute, which
    comes the night after, held off a camera that was well again: 17.8 against 0.4 on that calm day, and 12.9 against
    4.0 over the twelve days from it, of other faults and dim light too; no robot was lost with it or without. Six
    lives each, not paired: those with no mute ran on an earlier `next`. While the camera stays stuck, off is the
    better, 13.6 against 44.3. So the night mute is for faults that last; `day` was not tried there. `arithmetic.md`
    16g, `deployment.md`, `bundle.md` 17.
71. **A project's sizes are its own: an input may be a frame, and only formats and arithmetic fix a limit** (7 Dec 2026;
    the maintainer's decision, from v1 step 5's plan, which found that the robot's cameras could not reach n³'s device
    loop: "part of wanting to see n³ actually being used in the experiments, and in the light project, and real
    hardware is to see where n³ is failing to generalize ... input size also shouldn't be a restriction of n³, should
    be of the project and its budget, computational resources, etc, as with any other limits"). Three parts. (1) An
    input gives a **reading**, a whole number sampled through its node's SAMPLER as before, or a **frame**: height ×
    width × channels bytes in the shape its project states; a node of a frame input takes the frame as its front's
    input, of the same shape, and every node of that input reads the same bytes that tick. (2) What a node or a reader
    holds is laid out from its bundle, as 68 laid out the parts: a front's state, the senders a node or reader keeps,
    a receiver's senders and groups, a reader's features, classes and readout, the units health scores and their
    others; n³'s caps for one part (256 bytes of front state, 8 senders kept, 16 senders and 4 groups a receiver, 64
    features, 256 weights, 32 classes, 8 units scored and 24 of others) go. (3) A shape's sides and channels, a
    concat's elements and a graph's operations go up to 65,535 (FRONT's header and the graph's blob, version 2), and
    OpsV2 adds three operations that cameras need, each a general rule: `avgpool2` (the mean of each 2 × 2), `delay`
    (the value one step before: a frame difference) and `resample` (each element a fixed weighted sum of input
    elements: a crop, a colour's mix, a log-polar fovea, a mean over any window). What still fixes a limit is a
    format's (a radio frame's 250 bytes, which bound a node's units; 13 parts to a heartbeat; ids; names; 16 inputs,
    outputs and feedback sources) or an arithmetic bound that keeps a rule exact (a natural reader's 128 features, a
    reader that acts' 256): each one a rule with its reason, to widen when a project needs it. Why: the robot of step
    5 has three cameras of 28 × 28 × 3 bytes, nine nodes, and a reader of 144 features; n³ took one whole number an
    input, kept 8 senders and read 64 features, so the lab's robot could not run on it, and a real camera (320 × 240)
    would not fit a side of 255. With the views as n³ operations exactly rather than approximations, the robot on n³
    differs from the lab's only by n³'s integers, which is what step 5 measures. What it costs: a standalone node or
    reader takes its memory from its caller, sized by n³ (as rows already did, 16l), and every bundle and graph is
    built again (FRONT's header and the graph's blob change layout); a frame input costs its bytes in the device's
    block. `arithmetic.md` 1 and 16h, `bundle.md` 2 and 17, `ops.md`, `front.md` 2, `deployment.md`.
72. **The focus is small and medium systems; v1 closes on the road, with its acting reader made general on series 09's
    pilot lives, and the full Webots job opens v2** (9 Dec 2026; the maintainer's decision, from an analysis
    of n³'s direction and its review). Two parts. (1) **The focus.** Small is one device: one
    processor with integer arithmetic, no heap, a few sensors and outputs, feedback from a person or the device's own
    senses, sized by a stated budget, working with no network. Medium is one robot or one body of a few such devices,
    a device per part only where sensors or actuators sit apart (43), at most one centre coordinating slowly, units
    made in copies of what one unit learnt (67, 69). An item joins the plan only when a named small or medium project
    needs it, inside its budget, with its experiment or its measured tick in hand; use by larger systems is neither
    denied nor a reason. Out of focus, not parked: general model hosting; cloud and broker machinery in the product
    (MQTT, twins, registries, OTA, fleet dashboards: n³'s duty ends at named outputs, the report and snapshot bytes);
    a ROS 2 node shipped by n³ (a project's thin wrapper is its own); colony consensus as a system (43). The network
    built first stays, frozen, until a project whose sensors sit apart states why. Outside models enter today as
    frozen fronts or as slow supervisors outside the tick. Two entry points are conditional, each on its trigger: an
    importer of quantised ONNX models into graphs, narrow to n³'s operations, when a named project brings a front
    trained outside n³; and a reader extension point, held to the front contract's checks (declared state and bounds,
    a safe value, refused whole, vectors; `front.md`), when an outside learner shows on a device that it keeps those
    guarantees (a planned experiment, n³'s health on outside models). Whether n³ needs a split for outside models
    stays the maintainer's. The maintainer's body graph is v2 research, as the rest of the body is. (2) **v1.** 66's
    road stands done (step 5, read 8 Dec 2026: 11 of 14 bars, 0.31 worse events a lap against the lab model's 0.48).
    What remains: the acting reader made general for features that barely varied in teaching (16l's step and ridge, by
    a decision of its own when chosen), proved by its tests and vectors, a lab arm with such features, series 09's
    6-day pilot lives (seeds 0 to 3: `all` at most 2 worse events a lap on each calm day and within 1 of `camera`'s
    second, no spin) and the road robot run again with every step 5 bar that passed still passing; light-habit moved
    onto that pin; and the release, with its stable boundary stated. The full series 09 job (77-day lives, bars 1 to
    8, the fleet of three) is v2's first job. Refines 66: its Webots milestone moves to v2, but for the pilot lives.
    Why: the spin was found closed-loop in Webots (series 09: a rescued robot gives no correction that undoes the
    bias), so the fix is proved there or not at all; step 5 already put the robot on n³'s runtime; and Webots is also
    v2's first body. What it costs, stated at the release: v1's evidence in a physical world is pilot lives in calm,
    not the full job with its fault, wear, restart and fleet bars. Why a focus: a device layer drifts into a general
    platform when "useful for large systems eventually" counts as a reason.
    `docs/ROADMAP.md`, v1.

73. **A reader that acts steps on the deviation from its teaching means, and its ridge is sized as a bound** (9 Dec
    2026; the maintainer's decision, 12 Dec 2026, on the lab arm and the pilot lives below). Two
    rules in 16l, both the textbook cure for an adaptive filter fed inputs of large mean and little spread (from
    memory: such inputs spread the input's eigenvalues, and a least-mean-squares step spent on them is a bias in
    disguise). (1) **The step.** A target's step and a side's move the readout on each feature's deviation from its
    teaching mean (the reference's M, which taught already takes), δ = x − μ, with the bias an input of X_BIAS beside
    it; what a step adds to the weights it takes back from the bias at the means, so a moment at the means changes
    only by the bias's share, and a moment away from them by its deviation. The side's trace sums δ. A feature with
    no kept message has δ = 0. The readout's stored form, its value, the rows and the snapshot are unchanged; with a
    step of 256 a moment still reads its target at once. Before, the step spread over x: features that barely moved
    but sat far from 0 took most of a correction, and series 09's first correction became a lasting turn (0.07 to
    -0.52 rad/s) that no later correction undid, as the rescued robot never left the line. (2) **The ridge.** The
    bias takes no ridge, so the refit was already the ridge regression about the features' means; what let a
    near-constant feature take a large weight was the ridge's size, α = 0.001 of a standard deviation squared, below
    the spread of almost any feature. α = 1/4 (P_A = 2^18) bounds the weights, Σ w² ≤ Var(t) / (4λ): a move of the
    whole input by one standard deviation moves the refitted value by at most one standard deviation of the
    teaching's targets, and a feature that varied by less than half a standard deviation in teaching is weighed down
    rather than stretched. What it costs: a feature alone in its direction with a full standard deviation of spread
    is shrunk by a fifth at the refit (the steps after it adapt); features that move together, as a camera's do, are
    hardly touched. Considered and not taken: a cap on each weight times its code's span (a second bound beside the
    ridge, with a share to choose, and harsher on a lone informative feature than on the near-constant one it is
    for); a step on the deviation standardised by its teaching spread (it stretches exactly the features that barely
    varied). Not changed: 16e's readers, which step on a class's mistake and which light-habit relies on; whether
    they need the same waits for a project that shows it; and a group that falls silent still reads 0 in the value
    (16b). Rests on: serial-experiments 06's lab arm with features that barely varied in teaching (`n3-flat`,
    12 Dec 2026, seeds 43-48 paired: the new rule costs the road nothing, `design` new - old -0.00 [-0.14, +0.14]
    worse events a lap, and takes the still features, `flat - design` +0.04 [-0.15, +0.22]; the old rule did not spin
    there either, so 1/16 was not needed and the proof of the cure is series 09's) and series 09's pilot lives (12
    Dec 2026, seeds 0 to 3, each life on both rules: on the old rule every `all` and `levels` life spins from its
    first calm day, 31 to 73 worse events a lap; on this one none does, and every life that keeps its camera drives
    as `camera` does, 0 to 2.7). The pilot's bar still fails, on seeds 1 to 3, and only in lives where health's day rule
    (41, 70) muted a healthy camera on a calm day, on both rules: that is health's, and v1 waits on it (72); so does
    step 5's road run again with every bar that passed still passing. Refines 65. `arithmetic.md` 16l; `defaults.md`.
74. **The project file keeps what the builder uses, and its format is its version** (12 Dec 2026, the maintainer's
    call; `docs/ROADMAP.md`, "Releases and the stable boundary"). The runtime never reads the deployment file; the
    builder does. A key belongs in it when the builder uses it or every build must agree on it. n³ stops reading four
    keys: `board.target`, the chip, which the firmware's own build chooses (ESP-IDF's `set-target`, a CMake toolchain,
    a Cargo target); `health.report`, where the report goes, a firmware's sink (a log, an LED, a radio);
    `feedback.per_day`, whose one use was a reset's weight, which the firmware passes to `n3_device_reset` as its
    `day`; and `devices.tick_share`, which nothing used. A file that still states one is not refused: by the file's
    own rule every key n³ does not read is the project's, so the builder leaves it alone and warns, naming where it
    belongs now. Bundles and vectors do not change. **The format is the file's version**: 0 while pre-alpha, changed
    in place (19); 1 at the release; a later version that adds a key raises it, and a builder refuses a file whose
    format is newer than its own, naming both. Without that, an older builder would ignore the new key and build a
    device that behaves otherwise than its file says. Refines 31 and 53: the expected rate of corrections and the
    tick's share leave what a project states, and each comes back, by a raise of the format, with the derivation that
    uses it (the corrections step for a device that keeps nothing; candidates fitted within a tick). Why now: the
    release makes the file stable, and a key frozen before anything uses it freezes a meaning nobody tested.
    Considered and not taken: refusing a removed key (it breaks the rule that every other key is the project's, and
    every pinned project with it); keeping `per_day` as a stated need for the corrections step to come (the
    maintainer's call: the firmware owns the number until that derivation exists). Rests on no experiment: no output
    changes. `deployment.md`, Rules and Keys.
75. **The tick report holds only stable fields, and it is sized** (12 Dec 2026; the maintainer's decision). Before
    1.0, in one pass, `n3_device_tick` takes the size of the report it fills, as Linux's `openat2` takes its struct's
    size: a size below the report's at 1.0 is refused (`N3_ERR_ARGUMENT`, nothing changed, no tick taken), one from
    that up to this runtime's gets the fields it covers (a later release adds fields only at the end), and a larger
    one gets every field this runtime knows and zeros beyond. The report keeps only stable fields (presses, learnt,
    resets, forgets, the night flag, decisions, readings, the per-part reports and statuses, and what was sent). The
    experimental parts move out and are read through experimental calls of their own after the tick, valid until the
    next: the acting bits and each acting output's report (16l), the last night's health report and the window that
    closed with its report (16g). The device keeps those parts of its last tick in its block. The plug-in list
    `n3_plugins_t`, which `n3_device_needs` and `n3_device_open` take, gets its size as compiled as its first field,
    following `n3_front_plugin_t`'s precedent, with the same refusal below the 1.0 size; a longer list from a newer
    firmware is read when what this runtime does not know is zero and refused otherwise (`N3_ERR_UNSUPPORTED`, as
    `openat2`'s `E2BIG`), so a request it cannot honour is never dropped in silence. The per-part reports inside the
    tick report (`n3_report_t`, `n3_reader_report_t`, the node and reader APIs' own) are stable and frozen there:
    arrays of them cannot grow without moving what follows, so a new fact about a part goes in a field of the report's
    own, at its end. The two tiers then never share a struct. Why: stable means additive, and a sized struct can grow
    only at its end, so an experimental field carried in the middle of the report (the acting bits and `acting[]`,
    health's report and window) would move every stable field after it if a 1.x reshaped it. Considered and not taken:
    keeping the experimental fields at the report's end, where a reshape would still move stable fields the report
    already had after them in a caller's buffer and would freeze an experimental layout into the stable one; a size
    field inside the report struct rather than a size argument (the argument, as `openat2` takes it, lets a newer
    firmware's larger struct be refused or zero-filled without the runtime trusting a field only it can set, and a
    field inside would be writable by any caller between calls). No output changes bit for bit: this is a refactor of
    the API, not of any rule. Refines 19, 62 and 68. `arithmetic.md` 16g, 16h, 16l; `front.md`, 3;
    `runtime/n3/include/n3.h`.
76. **A copy's unit looks at its own sensors and reads on its teacher's scale** (14 Dec 2026; the maintainer's
    decision: the matching goes into n³ with its strengths and its weaknesses, and copying a driver ships as
    experimental). A copy of a taught reader that acts carries its teacher's reference, M and S. A reference on the new
    unit (`n3_device_reference`) now gives that unit its own beside it, M′ and S′: the reader looks for
    L = 2^max(r − 2, 0) ticks, a quarter of the gate's window, and from then on a closed gate reads each feature
    standardised by what this unit saw and put back on the teaching's scale (moved only, where either deviation is
    under 16l's floor). The gate measures against the own reference, so it watches for this unit's world to move. M and
    S stay and travel on; the own reference is kept in a local snapshot and is never in a copy. The call takes no day.
    Before, it replaced the reference over the unit's first day, and the unit read its own codes on a readout taught on
    another unit's. Why: a sensor that reads differently on a unit (shifted, bent, exchanged, stuck) looks to the
    readout like a world it was never taught, and matching each feature's level and spread to the teaching's takes no
    target. A teacher on top needs nothing from n³: its lessons are targets, which leave the references alone. It is
    optional. Considered and not taken: moving each feature by its mean alone (on a patched copy of the runtime it was
    not told apart from standardising at that size: with a sensor difference 15 copies drove, 4 were a bit off and 2
    lost control, against 15, 3 and 3); keeping the teacher's reference and leaving the unit to its gate (65: such a
    copy took the other unit for a moved world and rebased on most calm ticks). The look's length is a convention: no
    other length was tried. Rests on:
    serial-experiments 09's copy grid (14 Dec 2026, local, exploratory: a taught driver copied to two further units in
    turn; a life drove under 20 worse events a lap on the worse of the two and lost control from 50, lines drawn after
    seeing the data; a day with under half of the teaching days' laps counts as at least 50, since a robot that stands
    still makes no mistakes on the road). With other senses or wheels on the copies, 1 of 21 lives drove and 20 lost
    control before; with this rule 17 drove, 3 were a bit off and 1 lost control, and with a teacher's lessons on top
    all 21 drove. What it costs and where it is weak: on copies identical to the first unit all 6 lives drove, at a
    median 0.9 and 1.7 worse events a lap on the two units against 0.2 and 0.0 before (one life 13.6; with a teacher
    0.2 and 0.0); a look taken in dim light drove in 1 of 3 lives, the other two turning in circles and then standing
    still, one of them from its third day on, and in all 3 with a teacher.
    On serial-experiments 06's road robot, whose units differ a little in cameras and wheels (`n3-clone`, 14 Dec 2026,
    local, seeds 43-48 paired): a copy against teaching the unit itself +0.19 [-0.08, +0.47] worse events a lap and a
    copy of a copy +0.30 [+0.11, +0.49], both within the bars a copy is held to, with no day of turning in circles;
    the rule before failed them (+1.24, +7.43, and 10 such days). **Open**: a look taken in unusual light,
    and a gate that asks every input to have moved. Refines 65 and 67. `arithmetic.md` 16h, 16i, 16l; `defaults.md`;
    `runtime/n3/include/n3.h`.
77. **A reader that acts keeps its small ridge; 73's step stays** (14 Dec 2026; the maintainer's decision, held
    against the road run again on 15 Dec). α is 0.001 of a standard deviation squared once more (P_A = 1049), in place
    of 73's 1/4. Why: the larger ridge shrinks the refit, so a driver that takes no corrections drives worse on a road
    it was not taught on, and 1.0 keeps every bar that passed before (72). On serial-experiments 06's road (local, 13
    Dec 2026), on the two new roads, the fixed driver was 0.97 and 1.42 worse events a lap than the lab's model of it
    with the larger ridge, 0.25 and 0.07 with the small one. Nor is the larger ridge what cures the spin: on series
    09's pilot lives (13 Dec 2026, health reporting only, seeds 0 to 3) it spins alone, 69 to 220 rescues on the calm
    days, and the step alone passes the whole bar on all four seeds. What it gives up: the bound on what a barely
    varying feature learns, so one takes whatever weight the teaching asks of it. On n³'s own `act_v1` set the mean
    error after teaching is 98 with the small ridge and 54 with the larger, against a constant's 122 (85 before 73's
    step). Run again on the server with 76 and this ridge (15 Dec 2026, serial-experiments 06's `n3-route`,
    `n3-clone`, `n3-detour` and `n3-flat`, seeds 43-48 paired, worse events a lap, a 95 % interval): every bar that
    passed before 73 passes again but one. The fixed driver on a new road is 0.17 and 0.28 worse than the lab's model
    of it, what it was before 73 (road c's upper end, 1.0025, is 0.0025 over its bar as it was then); the driver that
    adapts is 56 % and 53 % better than the fixed one there, within the lab's reach, and its gate stays shut on both
    roads. A copy against teaching the unit itself is +0.21 [+0.05, +0.37], within, and a copy after days of
    corrections is within too. A copy of a copy is +0.52 [+0.13, +0.91] a lap and +0.59 [+0.29, +0.89] on calm days,
    over its bar's mean of 0.5, so that bar **fails at the edge** (+0.11 before 73), recorded as failed and accepted
    for now by the maintainer: the same twelve lives run locally gave +0.41 and +0.39 with this ridge and +0.30 and +0.40 with
    the larger, so the ridge did not move it, the machine did (one life moves 0.7 a lap with the BLAS thread count).
    Sensors that barely varied in teaching (`n3-flat`): +0.28 [-0.33, +0.89], within, one life in six carrying the
    spread (2.01 a lap against 0.55, 11 rescues), the cost this ridge was expected to bring back; no day of turning in
    circles in any arm. Considered and not taken: keeping the larger ridge and recording the new road's bar as failed;
    a ridge between the two (none tried). Refines 73. `arithmetic.md` 16l; `defaults.md`.
78. **A reader that learns from corrections reads at most 4,096 features** (17 Dec 2026; the maintainer's decision,
    from an audit of the limits 71 removed). A bundle that gives such a reader more is refused when it opens
    (`N3_ERR_BUNDLE`), and so is a device bundle that holds it. 71 took n³'s caps out and left the arithmetic bounds
    that keep a rule exact; for this reader none was checked: 16e vouched for int64 up to 512 features, while the
    runtime opened any readout whose int32 logits fit (section 7), up to 32,832 features. A correction's largest
    product is the bias's, step × X_BIAS² × e, with step at most 2^8, X_BIAS² = 2^12 and, once the weights reach W_MAX
    = 2^22 and with |x| ≤ 511, |e| below F × 2^31 over F features: int64 holds it up to F = 4,096, the last power of
    two before it ends, and at 8,192 features with the weights at their bound a correction overflowed under the
    sanitisers. Why: a signed overflow is undefined behaviour in C, so what a device had learnt would depend on its
    compiler. Considered and not taken: 512, the figure 16e stated, which refuses readers the arithmetic holds. What it
    costs: a corrections reader of more than 4,096 features, which ran while its weights stayed small, no longer opens;
    raising the limit means taking the bias's step another way, when a project needs it. No accepted bundle gives
    another output, so no vector changes. Rests on no experiment: it is arithmetic. Refines 71. `arithmetic.md` 16e;
    `bundle.md` 15; `deployment.md`.
79. **A device's parts and names are bounded by its memory and its tick, not by a radio frame** (17 Dec 2026; the
    maintainer's decision, for beta.2). A device hosts up to 253 parts (sender ids 1 to 254, its own among them) and
    has up to 255 inputs, outputs and feedback sources. A heartbeat of more than 13 senders goes in several frames of
    one sequence number and trace id, and the tick report points into the device's block instead of holding tables of
    13 and 16. Why: 13 was what one 250-byte frame lists, and the loop's fixed tables carried it into every device,
    radio or not; a robot with more sensors than a small board had no way in. What it costs: the report changes shape
    before 1.0 (its arrays hold until the next tick, and what a feedback source gave is a byte of bits);
    `n3_rhythm_start` takes memory for the hosted senders and `n3_rhythm_heartbeat` a frame's number; a device of more
    than 13 senders beats in more than one frame. Health kept a limit of 13 nodes here; 80 lifts it. On the vector sets' devices (64-bit host) the block is 0.5 to 5.5 % smaller than
    before, the report the caller holds is 120 bytes against 1,368, and no vector changes. A device of 30 parts and 22
    outputs decides as each output would on a device of its own (`test_device_limits.py`). Rests on no experiment: it
    is the formats' arithmetic. Refines 71 and 75. `bundle.md` 17; `protocol.md` 5; `arithmetic.md` 16c, 16h.
80. **Health runs on every node of a device; what is bounded is what one node reads** (17 Dec 2026; the maintainer's
    decision, for beta.2). A node health scores reads at most 3,060 units from its mates and relations, and sends at
    most 255; a device is no longer refused for its number of nodes. Why: 13 was never the arithmetic's: 16g's sums are
    bounded per node, by what it reads, and the count of 13 was what keeps 255-unit nodes under that bound, carried
    into fixed tables. Every device of 13 nodes or fewer is within it, so none that opened is refused and no vector
    changes. What it costs: health's report and window point into the device's block instead of holding tables of 13
    (health is experimental); health's memory grows with the square of what a node reads, so many nodes on one sensor
    are dear; past 3,060 units the device is still refused, and lifting that means working 16g's bounds again, or
    taking mates differently, which changes scores. A node among 30 scores bit for bit as beside only its mates and
    relations (`test_health.py`). Rests on no experiment: it is arithmetic. Refines 71 and 79. `arithmetic.md` 16g;
    `bundle.md` 17; `deployment.md`.
81. **A device takes what another device sent** (17 Dec 2026, for beta.2, experimental; the maintainer's request: an
    experimental door for relations between devices, to try which way is best). `n3_device_hear` keeps a radio message
    whose sender a part's table names and the device does not host, and the next tick's parts hear it. A project's
    reader type may name the nodes of its other devices (`build.other_nodes`); the standard reader still hears its own.
    Why so small: what differs between ways of relating devices (who sends what to whom, how often, what is lost, how
    clocks agree) stays outside n³, in a firmware or a plug-in of the owner's, so a way is tried without changing n³;
    a reader's table already says what it hears, so no format changes, and a device that hears no one opens and behaves
    as before. Considered and not taken: a body graph or a send schedule in n³ (nothing measured says which yet); the
    far node's input in the bundle (only the acting gate would read it). What it costs: two radio frames of the block
    per far sender; a reader that acts takes each far group as an input of its own; a far sender expires by the
    listener's ticks; devices that hear each other are one project's, flashed together, and nothing checks it yet. Not
    yet: a vector set and a check on two boards. Tested: two devices on a perfect link decide bit for bit as the
    reference (`test_multi_device.py`), hearing and its refusals in C, Rust and the fuzz. Rests on no experiment.
    `arithmetic.md` 16h; `bundle.md` 17; `deployment.md`.
82. **How much of the step each input takes is the firmware's, through gains** (18 Dec 2026, in 0.4,
    experimental; held on the branch `acting-step-gains` until the maintainer takes it). A reader that acts keeps a gain
    per input, the bias's and each feature's, from 0 to 256 and 256 at the start; a target's step takes that share of
    itself on each. The firmware sets them (`n3_acting_gains`, `n3_device_gains`) and reads, after a tick, the readout
    and each feature's deviation (`n3_acting_input`, `n3_device_acting_input`). Why: the step of 16l is one number a
    project states, and whether a step that follows the errors in use (a squared-error rule, a step per feature learnt
    by gradient descent, its normalised form) walks better and survives a change is a question of rival rules to be
    tried side by side on n³'s own step, with a night, before any becomes n³'s. The firmware can imitate a scalar step
    by handing the reader a shrunken target, but it sees only the clipped value the reader acted, not its readout,
    and a night that refits from the kept rows would read the shrunken targets; it cannot imitate a step per feature
    at all. Considered and not taken: the three rules inside n³ now (code and per-feature state in integers, vectors
    and a port each, for rules two of which will lose); a device call that only sets a scalar step (no per-feature
    rules). What it costs: two bytes per feature of every output that acts, and a call or two a tick for a firmware
    that adapts; the gains are in no snapshot, so a loaded device takes whole steps until its firmware sets them. A
    gain never raises the step, so no gains can make it unstable. Whole gains are the rule as it was, bit for bit (the
    vectors do not change; `test_acting_gains.py`), the rest is mirrored in integers and the refusals are tested in
    C. Not yet: a vector set with gains; the Rust face; the rule that wins, which is then written into 16l and these
    calls stay for the next to try. Rests on no experiment yet: the job it serves is R2e of serial-experiments' series
    10 (a step that finds itself). `arithmetic.md` 16l.
83. **A device's own readers hear every change of its nodes, whatever the send policy** (22 Dec 2026, in 0.4,
    experimental; the maintainer took it into `next` the same day). A node whose policy withheld its
    ports message, but whose standardised message moved since the last it sent, gives the readers of its own device the
    message a send would have given (`n3_node_withheld`); the radio, the tick's frames, the node's counters, card and
    alarms, and what other nodes hear stay the policy's. Why: R3 of serial-experiments' series 10 found that in a
    project of several devices (theta 0.85 by default) a device's own reader hears its node only when the change passes
    theta, so a fast change of the device's own output is lost, and theta 0 at build restores it by spending the radio.
    The lamp of `test_multi_device.py` decides, at the default theta, as the same lamp alone, tick for tick, with the
    radio sending what it sent. Considered and not taken: theta 0 for every node with a reader of its own device (it
    spends the radio, and a node with no such reader pays for nothing); a reader that reads the node's units from
    memory (a node larger than one radio frame would be read, a limit it keeps for now). What it costs: a message a
    withheld tick builds in the node's own slot of the block, and one length per node there; a reader keeps a message
    on more ticks. Outputs of a project with several devices change by intent, and nothing else does: a device of one
    project (theta 0), or whose nodes have no reader of their own, is as before bit for bit (the vectors do not change). Not
    yet: a vector set for several devices; the arm of R3 rerun on this build, to give the beat's share kept (0.91 to
    0.93 of the time in turn at theta 0; more is better). Rests on a test, and on R3's finding.
    Refines 81. `arithmetic.md` 11, 16h; `n3.h`.
84. **A feedback call may come from any one task or interrupt** (22 Dec 2026, for beta.3; numbered after 82 and 83,
    which are in 0.4; the maintainer's request, from an outside review). A press, reset, forget, target, side,
    taught or reference may come from another task or an interrupt while the device ticks, one task or interrupt for
    each kind of call and source or output. Each hands over through a count its caller writes, the value it carries,
    and the count the tick took last; the tick takes the call when the count has moved (16d). Why: `n3.h` promised a
    press from any task because it wrote one byte, but the tick read that byte and cleared it, so a press landing
    between the two was lost; a target and its flag could be read half written; and C calls both a data race, whose
    behaviour is undefined. light-habit had worked around it by pressing from its tick task. Now what a call carries
    is ordered by release and acquire, and a value is taken with its own call's count: without the tick's second read
    of the count, a target landing while the tick reads would be taken twice. Plain loads and stores, no
    read-modify-write: the ESP32-S3 cannot compare-and-set in PSRAM, where a device's block may live. Considered and
    not taken: a lock (a tick would wait on a task of lower priority, which 16d rules out); the count and the value in
    one word (64-bit atomics need a lock on a 32-bit board). What it costs: 24 bytes of the block per output and per
    feedback source (0.1 to 0.9 % on the vector sets' devices); a call with a value that lands while the tick reads it
    waits one tick; a port to a compiler without GCC's and Clang's atomic builtins supplies four macros. No vector
    changes and no call changes. Tested: `test_handoff.c` gives every kind of call from a second thread at random
    moments of `device_act_v1`'s ticks, each taken once and never after the first tick that starts once the call
    returns, and 200,000 calls as fast as they come taken whole and in order; under ThreadSanitizer, which reports the
    old code's race; and on the ESP32-S3, the second thread on the board's other core. Rests on no experiment.
    `arithmetic.md` 16d; `n3.h`.
85. **Every format version since 1.0 stays readable, and one not read is unsupported** (22 Dec 2026, for beta.3; the
    maintainer's request, from an outside review). A bundle, a snapshot and a message state their version where every
    version keeps it: a bundle's bytes 4 and 5, a snapshot's byte 4 behind its digest, and a message's byte 4, which
    was reserved and becomes the protocol's version, 0. A runtime reads every version from 1.0's up to its own and
    refuses another as unsupported (`N3_ERR_UNSUPPORTED`), not as damaged, so that a firmware can tell it needs
    another runtime; the graph blob already read its operation sets so. The promise is tested: at 1.0, and at each
    release that changes a format's version, `tools/freeze_formats.py` copies the vector sets and the demo project
    files into `spec/frozen/<release>/`, and `test_frozen_formats.py` runs every corpus on today's runtime, takes each
    of its snapshots back and writes it again byte for byte while its version is today's, and reads its project files.
    An output a later decision changes on purpose is named in the corpus's `changed.json` with that decision, and a
    stable tag is refused while a version today's files carry is frozen nowhere. Why: the roadmap promised that a new
    release runs an old bundle and takes back its snapshot, but nothing would have noticed a release that broke it; a
    bundle or a snapshot of another version was refused as damaged, which a firmware cannot act on; and the protocol
    had no version, so a receiver could not tell a newer message from a broken one. Considered and not taken: a corpus
    at every release (only a release that changes a version adds one, 5.5 MB today); a version byte before the header
    (every message would change, while the reserved byte was always 0, so no byte changes). What it costs: from 1.0 a
    runtime that changes a format keeps the code that reads the old one; a message of a newer protocol is dropped by
    an older receiver. No vector changes. Tested: newer versions refused as unsupported in C (a bundle, a snapshot
    behind a good digest and a damaged one still damaged, a message, a heartbeat, a device's `hear`) and through the
    fuzz; the freezing, its check and the corpus checks on today's files, frozen into a temporary tree. Rests on no
    experiment. `bundle.md` 1; `protocol.md` 1; `arithmetic.md` 16i; `docs/ROADMAP.md`.
86. **A call that refuses a bundle or a snapshot says where it stopped** (22 Dec 2026, for beta.3; the maintainer's
    request, from an outside review, and the maintainer's choice to put it in the calls themselves before 1.0).
    `n3_device_needs`, `n3_device_open` and `n3_device_load` take a last argument, a refusal record or NULL, sized by
    its first field as the plug-in list is. Refused, they write what was being checked (the call's own arguments; a
    bundle's head, its DEVICE section, a part, the wiring, health's settings, the memory laid out; a snapshot's seal,
    version, fingerprint, the rest of its head, a reader, the days), the part by its row, and the byte where that
    starts; not refused, nothing. Why: a refused bundle or snapshot came back as one status for dozens of checks, so a
    firmware in the field could not tell a damaged copy from another bundle's, nor say which part to look at; the
    host's tools say why in words, but a device has no host beside it. In the call, not in a second call that
    explains: the record is what that call saw, with no second read of a snapshot that may be gone from its buffer,
    and before 1.0 the stable calls can still change, where after it each would need a second version. Considered and
    not taken: a call that explains after the refusal (built first, then dropped for the reasons above); an error code
    for each kind (the codes a stable call returns would grow, and a code says less than a place); the byte of the
    very field a check reads (every reader of a bundle would have to report it, and the section and the part narrow it
    enough for `n3 inspect`). What it costs: one argument more on three stable calls, NULL for a caller that does not
    care; light-habit's three calls take it when it next takes n³ (its copy is beta.2's); the Rust crate keeps its
    signatures. No vector and no format changes. Tested: in C, each place in both calls on `device_v1` (the head, a
    version, the DEVICE section, part 1, the wiring, a block too short) and on its snapshots (the seal, the version,
    the fingerprint said before the scope, the scope, the first reader, the days), and a record sized as compiled or
    larger taken, one too short refused; in the fuzz, every damaged bundle refused alike by both calls with the same
    record, and every refused snapshot saying where, within what it was given; in Python, an error that names where.
    Rests on no experiment. `arithmetic.md` 16h and 16i; `n3.h`.
87. **Releases before 1.0 are unstable and numbered 0.N, 1.0 waits on a stated test, and the branches follow the
    release line** (22 Dec 2026; the maintainer's choice, from a discussion of the release after beta.2). Until 1.0
    the releases are numbered 0.1, 0.2, 0.3 and on, as Linux's were before its 1.0, and promise nothing: a format
    still changes in place (decision 19), a stable call may still change, and nothing is frozen (decision 85 starts at
    1.0). The tags `v1.0.0-beta.1` and `-beta.2` stand for 0.1 and 0.2 and are withdrawn; what decisions 79 to 81 call
    beta.2 is 0.2, and what 84 to 86 call beta.3 is 0.3 (82 and 83 are in 0.4). 1.0 is
    cut when n³ passes a stated test, not when a feature is done: a project outside these repositories, or two of ours
    in daily use for a month, runs on a 0.N release without a change to the calls marked stable. The branches: `main`
    (the release line) and `next` (where the next release is put together) while n³ is unstable; at 1.0 `main` becomes
    `stable`; a replaced stable release keeps a branch of its own for its fixes, named by its number (`1.0.y`), as
    Linux keeps its stable trees, and the documents call it `oldstable`, as Debian names its suites. Why: the only
    projects on n³ are ours, and a call becomes stable once a project depends on it (decision 75); since decision 85
    the first stable release freezes its formats for every later runtime, so it should come once use outside these
    repositories has tried the calls. Considered and not taken: more betas of 1.0 (they say 1.0 is near; PEP 440 has
    no word for unstable, so the word stays in the channel's name and the notes); `stable` and `oldstable` as branch
    names that move (who follows `stable` jumps a version on the day of a release, where a branch per version never
    changes meaning); renaming `main` now (a branch called `stable` that holds unstable releases says the opposite of
    what it holds). What it changes: the version is 0.3.0 wherever it is stated, and the release workflow drafts a 0.N
    tag as a pre-release and checks no frozen corpus for it. Rests on no experiment. `docs/ROADMAP.md`, "Releases and
    the stable boundary"; `AGENTS.md`, "Branches and releases".
88. **A node that a reader of another device hears sends every change of its codes** (23 Dec 2026, in 0.4; the
    maintainer's choice of θ 0 and its bytes, after series 10's sweep). In a project of several
    devices a node that the reader of an output on another device hears (its reader type names it among
    `build.other_nodes`) gets θ = 0, so its policy sends every change of its standardised message; every other node
    keeps n³'s default θ, and a project of one device keeps θ = 0 (decision 55). The build asks each reader type what it
    hears before it sets the nodes' θ, so a node's θ, and the alarm derived from the rate it sends at, follow from the
    readers the project states, with nothing set by hand. Why: R3c of serial-experiments' series 10 reran R3's pair on
    decision 83's build. At the default θ a device alone lived as at θ 0, 10 lives of 10 the same, but a pair whose
    devices hear each other's node lost its beat: in R3's cell (no lag, no loss, one clock slow) its outputs still
    differed on 0.64 to 0.87 of the ticks but flipped 27 to 35 times in 200 ticks where the taught beat flips 20, so the
    share of ticks in turn was 0.00 on all five seeds, against 0.91 to 0.93 at θ 0 (more is better), and with equal
    clocks it came back from a knock in 0 of 15 lives, against 8 of 15 at θ 0. A trace found that the default θ sends
    each flip on time and once more 3 or 4 ticks later, and withholds the half's course between flips, 7 of the 9
    messages a half that θ 0 sends. A sweep of θ over the pair's nodes (108 lives) found no θ that keeps both the beat
    and the way back with fewer bytes: θ 0.05 lived as θ 0, 12 lives of 12, every change of the node passing it; θ 0.15
    and 0.2 came back from every knock at 0.72 of θ 0's bytes but kept the beat on 0.89 to 0.91 of the ticks, under the
    bar of 0.9 on two seeds of five; from 0.3 up the way back failed, and from 0.4 the beat too. Considered and not
    taken: a smaller θ for such a node (the one that passed, 0.05, sends what θ 0 sends, and a value read off one pair
    would be a constant fitted to it, with no rule it follows from); a policy that sends a flip at once and nothing
    inside the half (flips already go at once, and it takes away the one message inside the half); θ 0 for every node of
    a project of several devices (a node no other device hears would pay the radio for nothing, its own device's readers
    hearing every change since decision 83). What it costs: a heard node sends 2.3 to 2.9 times the bytes it sends at
    the default θ (a device of R3c's pair: 13.8 to 17.8 bytes a tick, against 5.5 to 8.5; fewer is better). Outputs
    change by intent where a reader hears a node of another device, and nowhere else: a project of one device, or one
    whose readers hear only their own device's nodes, is as before bit for bit (the vectors do not change). Tested:
    `test_multi_device.py` (the porch's node, which the lamp hears, at θ 0; the lamp's own node at the default; both at
    the default under the standard reader); R3c's 120 lives at the default θ rerun on this build, the 108 whose devices
    hear each other living as R3c's at θ 0, the radio included, and the 12 alone as before, every record the same (in
    R3's cell 0.91 to 0.93 of the ticks in turn, seeds 1 to 5). Not yet: a vector set for several devices. Rests on R3c,
    its trace and its sweep. Refines 55 and 83. `deployment.md`, Derived settings; `defaults.md`.
89. **A unit's gain is bounded so that its offset fits, and a steady unit reads about 0 at its usual code** (23 Dec
    2026, in 0.3.1 on `main` and on `next`; found by series 11's probe `ceiling`. The maintainer had it fixed on `next`
    first, to see what it changes, and brought it to `main` once series 09's job `unmoved` found it there too). The
    sender table of 7b bounds a unit's gain by its usual code, gain = min(g, 65535, floor(524295 / m)) for m > 0, so
    that its offset, −((gain × m + 8) >> 4), fits its int16 (at least −32768) and is never cut. A unit whose usual code
    lies more than 32 of its spreads above zero, as a steady sensor's does, is read as if its spread were 1/32 of its
    usual code: about 0 at its usual code, and saturated once its code moves by more than about a quarter of it. Every
    other unit is read as its spread says, as before. Why: the table clamped the offset to its int16 instead, so such a
    unit read high by what the clamp cut, over 16. Series 11's probe (serial-experiments, 22 to 23 Dec) found 6 of the
    micro:bit's 10 nodes (the accelerometer's three axes, two of the field's, the temperature) and the bodies' wrist
    temperature reading +511 on every tick of their recordings: the accelerometer's x (published mean 238, spread 72)
    needs an offset of −172,327 and read +511 at every code from 4 up, so a reader heard nothing of it but a fall below
    code 4. The clamp had been in 7b since 16 Nov 2026, so 0.3.0 has it. On series 09's road robot it was most of what
    that series called signals that do not move: 0.3.0's bundle has 20 of its 122 table units cut. What that costs the
    robot is not shown: the runaways first given here for 0.3.0 (139 to 179 worse events a lap on a new road, two
    seeds; fewer is better) were robots lying on the floor since days before that road, tipped over by the simulator's
    own rescue (read again on 26 Dec with their tilt sensor). The
    vectors had it as well: in `device_act_v1` each of the left light's two nodes has one such unit (usual codes 14.1
    and 14.9, spreads 0.35 and 0.05), the quicker one reading +486 at code 14 where its spread says about −23; in
    `device_frame_v1` all three units of both frame nodes (usual codes 8.7 to 14.4, spreads 0.17 to 0.24), which kept
    those nodes nearly silent. No other set has one. Considered and not taken: an int32 offset (2 bytes more a unit in
    every table and every bundle changed; and a steady unit read at its full gain saturates at any change of its code,
    so a reader learns that it moved but not how far); the mean in the table in place of the offset (every bundle
    changed, for the int32 offset's reading); a floor on the spread tied to the code's step (it changes units whose
    offset fits as well, and needs evidence of its own, which measuring steady sensors can bring). What it changes: only
    the units whose offset was cut. Such a unit's gain and offset change in every table that hears it, and with them
    what the build derives from the node's own reading of its units: its novelty's mean and basis, and on the frame
    board camera-peak's alarms (window 4 to 20, hold 2 to 50), the frame nodes now sending on 908 of their 1,202
    node-ticks, against 156. A project with such a unit builds a new bundle, so a snapshot kept against the old one is
    refused as another bundle's (decision 86). Two vector sets change, `device_act_v1` and `device_frame_v1`; every
    other set regenerates byte for byte on `main` (on `next` the reader, natural and act sets stop at their own checks
    since decision 83; they have no such unit, and the runtime replays them as before). `device_act_v1` also dims its
    lights to 40 % instead of half: at half its gate no longer opens, the left input's shift at the dim's end reaching
    1,201 of the 1,232 it needs (more opens it), because the unit that was cut, which read +293 at its teaching mean
    with about 5 codes of room below, now reads −55 with about 3.5, so the dim's fall saturates it sooner. The old set
    opened the gate by 1 % on one look (ticks 791 to 798); a half dim of up to 200 ticks never opens it, 45 % opens it
    on 9 of the 100 dim ticks, 40 % on 17 and 35 % on 33. The set's mean errors after teaching (less is better): 47
    while calm against 44, which the fix alone makes (the dim comes later; one seed of one scenario), 113 while dim (89
    at half, not comparable), 49 on the copy against 51, where a constant errs 80 and 83. Tested: `test_calibration.py`
    (the table is 7b's for every pair of published bytes, its offset reaching −32768 and never cut; a steady unit, mean
    byte 48 and spread byte 0, reads −511, −511, 0, 511 and 511 at codes 0, 2, 3, 4 and 15; a unit whose offset fitted
    reads as before); the vectors regenerated as above. Not yet: what the bound does to a reader of steady sensors, on
    the micro:bit and the bodies. Rests on the probe's count and 7b's arithmetic. `arithmetic.md` 7b.
90. **Reward critics are plug-ins that hand their verdict through the side door; n³ derives no critic** (25 Dec 2026;
    the maintainer's decision, after choosing this form, form (1), on 24 Dec on series 10's stage 1g). n³ keeps the side
    door as it is: a project states a side source on an output that acts (`feedback.kind = "side"` with its
    `side_step`), and `n3_device_side` gives it ±1 before a tick (16h, 16l). A critic, which turns a reward (a good or a
    bad, often late, never saying which act it is about) into sides, is a plug-in outside base n³. It is written against
    `n3.h` alone, the firmware calls it once a tick, and it hands at most one side a tick through that call. n³ ships
    one, `n3_reward`, and derives no critic itself: no feedback kind, project key, bundle section or call of n³'s
    changes, nor any vector set it had. The critic gives one verdict for all the acts of a tick. What an act changes in
    its own readings is either declared per act or learned, as the project states; an unstated one is refused, never
    defaulted (decision 21). `n3_device_side` stays experimental. It becomes stable once a project on hardware depends
    on it, by the maturity rule (decision 75), not by this decision. **Where it sits.** n³ ships it, so it follows n³'s
    folders as the fronts n³ ships do, with no build, package or checks of its own: its rule in
    `spec/critics/reward.md`, beside `spec/fronts/`; its C in `runtime/n3_reward` (`n3_reward.c`, `n3_reward.h` and a
    `CMakeLists.txt`), a component of its own, so that a firmware links it only when it wants the critic; its tests in
    `runtime/tests/test_reward.c`, built and run with every C test, and `python/tests/test_reward.py`; its vectors in
    `spec/vectors/reward_v1`, of a kind `reward` that `check_vectors` and `test_reward` both run; and its Python face,
    `n3.plugins.reward`, which reaches the C through `n3._native`, as the host library `libn3.so` holds the critic
    beside the runtime and the plug-ins. Written as an outside critic would be means that it depends on public
    interfaces only: in C, `n3.h` alone. It is not in the plug-in set: `n3_plugins_t` is the front plug-ins a runtime is
    offered, and no part of the runtime runs a critic. An outside critic, which n³ does not ship, keeps its own folder
    in its own repository (decision 57). **The source.** The maintainer, 17 Dec 2026: reward supported natively in n³,
    eventually. On 24 Dec they asked whether a plug-in is the best native form, and whether the side call staying
    experimental would break the feature. They then leaned to a side door made stable, with critics hosted as plug-ins
    ("makes sense indeed"), which fits their 6 Dec idea of n³ as an engine that hosts models rather than competing with
    them, and chose that form. **Why.** Series 10 of serial-experiments (`glados-was-still-alive`) is a simulated
    creature on n³'s runtime: one device, four smell readings, and an output that acts, `turn`, taught by a
    demonstration and then corrected by sides alone. It eats two kinds of food, one good and one bad, which swap halfway
    through a life of 40,000 ticks. The firmware's plain rule (`bearing`: after each meal felt, a side toward that food
    if it was good, away if bad) learns when the taste comes at once (`now`). It fails when the taste comes 20 to 60
    ticks late without saying which meal it is about (`late`). The shape the critic follows came out of stages 1c to 1g.
    A value learns the reward to come from the smells and from a mark each kind eaten leaves. On the first tick a meal's
    mark is seen, the verdict is the sign of the value's surprise from the reward and the marks, less its usual level
    and less what the meal itself changed in the smells. The firmware's bearing of that food turns the verdict into a
    side. Stage 1g, `kinds` (24 Dec, 12 seeds, 190 lives read with 66 of stages 1e and 1f), measured the noise first: σ
    = 3.64 in `now` and 4.83 in `late`, the spread of one seed's net when the lessons of a single tick are flipped. Net
    is good less bad meals a 1,000 ticks before the swap; more is better for net, smaller is steadier for σ. A bar holds
    when the lower one-sided 90 % bound L of the 12 paired differences reaches its margin, so a higher L is better. The
    single verdict with the act's effect declared (`own, declared`) held all four bars. Bar 1, `now` costs nothing
    against `bearing`: mean −0.68, L −3.33 against a margin of −3.64. Bar 2, `late` is carried, net at least `bearing`'s
    in `late` plus half its gap to `now`: +10.87, L +7.93 against 0. Bar 3, as good as a rule told which meal it was
    (`bearing, labelled`): +23.46, L +20.43 against −4.83. Bar 4, corrections kept (`taught`: a childhood taught by one
    who knows the good food, then late reward alone), against that teacher's net less a third: +18.23, L +17.34 against
    0. An effect learned as a plain mean of each smell's change at each kind of meal tied with the declared one, at 10
    more words of memory (stages 1f and 1g), so both stay and the project chooses. **What the door must carry**, read on
    the same lives. One side a tick costs nothing measurable: two lessons fell on one tick 0.07 to 0.12 times a 1,000
    ticks agreeing and 0.08 to 0.16 clashing, sending their sum's sign dropped 0.33 lessons a 1,000 ticks (about 1 in
    85), and a queue that sent each one a tick late could not tell on bar 1 (mean −2.59, L −6.41 against −3.64; 12 seeds
    cannot settle it). ±1 is enough: in the smallest quartile of verdicts, 0.969, 0.972 and 0.993 had the reward's sign
    in `now`, `late` and `taught`, against a line of 0.9 (more is better). The critic needs no units from n³: in probe
    `marks_floor` its floor on its own marks moved from a byte to 0.1 and 0.01, no net the bars read changed on 12
    seeds, and 35 of 36 lives repeated window by window. Its floor on a raw reading held one up on 0.0003 to 0.0005 of
    ticks, a life's first ticks. So nothing the critic needs is inside n³. The firmware already holds the readings (it
    supplies them), its own acts and the reward, and n³ already takes one ±1 side a tick. **What the integers change,
    and the check re-measures.** The critic n³ ships is the shape in integers (`spec/critics/reward.md`), not the float
    one. Its habit and warm-up are 4,096 ticks (32 horizons) in place of 3,000. A mark keeps 230/256 of itself a tick
    (16l's trace) in place of 0.9. A feature's spread is 16l's running square around the running mean. Features, values,
    traces and weights are bounded. A tick of two acts gives its lessons' sum's sign, where the float arm handed both
    and n³ kept the last. The check: series 10's `own, declared` with the C critic in place of the float one, seeds 0 to
    11 in `now`, `late` and `taught`, read by stage 1g's bars and against the float arm as not worse (L ≥ −σ). Result
    (series 10's stage 1h, `integer`, 25 Dec: 120 lives on this n³, seeds 0 to 11): parity holds in all three
    conditions. The C critic's net less the float critic's has means −0.55, +0.58 and −1.27 in `now`, `late` and
    `taught`, with L −3.09, −1.48 and −2.98 against margins of −3.64, −4.83 and −4.83, so not worse. Its verdict has the
    float verdict's sign on 0.999, 0.999 and 0.997 of the meal ticks after the warm-up. Stage 1g's bars 2, 3 and 4 hold
    for it (+11.45, L +9.54; +24.04, L +21.56; +16.97, L +15.13). Bar 1 (`now` no worse than the plain rule by σ_now)
    could not tell on 12 seeds: −1.23, L −3.96 against −3.64, where the float arm holds it on the same seeds (−0.68, L
    −3.33). On the maintainer's go, four seeds were added, the count fixed at 16 before they ran (stage 1h,
    `integer-more`, 8 lives). On 16 seeds bar 1 holds narrowly, on a second look: −1.36, L −3.50 against −3.64 (t 1.34).
    So all four bars hold for the C critic. Nothing was tuned. **Considered and not taken: form (2)**, n³ owning a
    `reward` feedback kind and deriving the critic, the marks and the act's effect from its outputs, its units and its
    budget. Stage 1g named three readings that would argue for it. A critic needing n³'s units: it does not. A side
    needing a size or several a tick, which n³ would rather keep than freeze: neither is needed. Settings derived from
    n³'s budget: the one thing (1) does not give, and untested, since the critic's horizon, habit and step were fixed in
    stages 1c to 1f in one body. (2) would write one critic's rule into n³'s spec and runtime on that; under (1) another
    critic is another plug-in. Not taken either: a verdict per act, stage 1g's `kinds, one a tick`, which leaves out of
    each act's verdict the marks of the other acts done on that tick. It held all four bars too (bar 1: +0.85, L −1.70)
    and tied with the single verdict (means +1.53 in `now` and +0.72 in `late`), and it costs more: 6 multiply-adds at a
    meal against 4, and 27.7 sides a 1,000 ticks against 26.8 (fewer is cheaper). It is right by construction only on a
    tick of two acts, which came 0.15 to 0.28 times a 1,000 ticks. Nor a queue of lessons in the critic (above), nor a
    side call that takes a size or several sides a tick. Nor the critic as a project of its own inside
    `runtime/n3_reward`, with its own Makefile, Python package and loader, vectors and generator, as the first draft had
    it: n³ ships it, so it follows n³'s folders (the maintainer, 25 Dec). **What it costs.** The feature rests on a call
    marked experimental. Until a project on hardware depends on it, n³ may still change `n3_device_side`, which would
    break critic plug-ins until they follow it, not the idea. The critic takes, for series 10's creature (4 readings, 2
    acts), about 272 bytes and 75 multiply-adds, 7 divisions and 6 square roots a tick. It also asks the firmware where
    each act's object lay with respect to the output, and it takes the output's one side source. Beside decision 72,
    which leaves general model hosting out of n³'s focus and parks a reader extension point, this hosts no model inside
    n³ and opens no extension point: the critic runs in the firmware and reaches n³ through a call that exists. **Not
    yet**: the critic across restarts (it starts again, warm-up included); a changed world (after series 10's swap no
    critic relearned, nets after it 0.0 to 4.7 against `bearing`'s 3.6 and 0.9, more is better; an alarm on the
    creature's own income with a start-over, series 10's stage 2b, is untried with it); a second body, to say whether
    the settings carry; the Rust face. Refines 39: a critic is one more source of the device's own consequences as
    sides. Rests on stage 1g `kinds` and probe `marks_floor`, and before them stages 1e and 1f and probe `reafference`
    (series 10). `spec/critics/reward.md`; `arithmetic.md` 16h, 16l; `deployment.md`.
91. **A node that comes back to what it last sent tells its own readers so** (25 Dec 2026, experimental, in 0.4; found
    while making the vector sets run whole again, and the maintainer had it fixed at once; replaced by
    93, built the day after, so its rule and `n3_node_withheld` are no longer in the code). A withheld message goes to
    the readers of the node's own device when the node's standardised message differs from the tick before's, where
    decision 83 compared it with the last message sent. Why: the readers keep the last message given, and that may be a
    withheld one. A node that sent A, then read B within θ, gave its readers B; when it read A again nothing differed
    from what it had sent, so it gave nothing, and its readers kept B until the next change. Decision 83 says that such
    a device decides as the same device alone, and its test, which presses every 61 ticks and compares decisions, did
    not see it. Pressed every 7 ticks, the lamp of `test_multi_device.py` in a project of two parted from the same lamp
    alone in what it learnt on 5 recordings of 5, and in its decisions on up to 616 ticks of 900 (0 is right); on this
    rule neither differs on any tick, with a rebasing reader or without. In the nodes of the reader, natural and act
    sets, read at the default θ, the readers held other codes than their node's on 1 to 7 ticks of 600 to 640, by up to
    1.2 spreads. The readers are now given a message on the ticks on which θ = 0 would send one, and on no other, so a
    withheld message that repeats the tick before's is no longer given again; that also makes the two alike when a mute
    is lifted, since a muted sender's message is not kept. Considered and not taken: the device remembering that its
    last message to a reader was a withheld one (the same codes, but repeats on more ticks, and every caller of
    `n3_node_withheld` would keep that memory); waiting for a reader that takes the node's units from memory (item 1 of
    `next`, which may replace this rule, and starts better from a right one). What it costs: a byte in the node's state,
    within its padding. What changes: the outputs of a device in a project of several whose own reader hears a node at a
    θ above 0; a project of one device, a node another device hears (decision 88), what the radio carries and every
    vector set are as before, bit for bit. Tested: `test_node.c` (a message on every tick whose codes moved and on no
    other, returns included), `test_multi_device.py` (the lamp learns, not only decides, as alone). Rests on a test.
    Refines 83. `arithmetic.md` 16h; `n3.h`.
92. **The reader's own vector sets hear a node that sends every change** (25 Dec 2026, in 0.4; the
    maintainer's choice). The nodes of `reader_v1`, `natural_v1` and `act_v1` are built at θ = 0, as a project of one
    device builds them (decision 55), so what the device sent is all its reader heard and the replay is given the same.
    Why: since decision 83 the live reader of these sets also heard what its node withheld, while the set kept only what
    was sent, so `tools/make_vectors.py` stopped at its own check and a change that must leave every output as it was
    could be checked only set by set. With decision 83's door shut the three sets came out byte for byte, so nothing
    else had changed. Considered and not taken: giving the replay what the reader heard, withheld messages included (it
    would have written into the vectors the stale codes decision 91 then removed, and tied a reader's sets to a rule of
    the device that may change again); running the live reader on a device of its own, as the replay does (every output
    the same and only the heartbeats heard changed, but a node at the default θ heard from another device is what no
    project builds since decision 88, and a thin stream: 8 different codes in 600 ticks). What it brings: the readers'
    arithmetic meets far more inputs, 134 different codes in `reader_v1` against 8, 175 and 233 in `natural_v1` against
    17 and 17, 155 and 414 in `act_v1` against 21 and 75. What it costs: the three sets change (what is heard, the
    presses, targets and sides chosen from it, and what follows; bundles and sizes stay), and they no longer hold a
    silence longer than 40 ticks, which only a heartbeat bridges; the device sets hold it (a runtime whose reader
    ignores heartbeats fails 12,043 of `test_device`'s checks). `reader_v1`'s own bar goes from right on more than 95 %
    of the last third to more than 90 %: it is right on 94 % there, against 100 % on the thin stream (more is better),
    where always answering "off" would be right on 65 %. Every other set regenerates byte for byte, and
    `tools/make_vectors.py` runs whole. Rests on no experiment. `spec/vectors/README.md`.
93. **A device's readers read its nodes from its memory, and a node may be larger than one radio frame** (25 Dec 2026,
    experimental, in 0.4; `next`'s item 1; the maintainer took this spec the same day, the memory
    read for every node). On every tick a reader reads the codes of its own device's nodes where the nodes left them,
    with the message's quantisation, instead of being handed messages; a message is only what the radio carries. A node
    may then have up to 1,024 units in any split over its ports, and one whose message no frame carries sends none.
    Why: 256 units a node, and 255 a port, were the message's limits put inside a device (beta.2's item 2), as the 13
    parts and 16 names of decision 79 were; the project's block and tick are what should limit it. The bound that stays
    is arithmetic: past 1,025 units novelty's energy leaves its uint32. **The formats.** None changes. The bundle stays
    version 1 (every count it needs is already a uint16; what goes is a check), the snapshot version 2 (its arrays are
    sized by features, which the bundle gives) and the protocol version 0 (such a node sends no ports message;
    heartbeats and cards are as they were). A runtime from before refuses such a bundle whole, since the port or the
    units are over its limits, and misreads nothing. **What changes in what a device does.** A reader sees its own node
    at once on the tick a mute is lifted, and after skipped ticks, where before it kept the message from before the
    mute, or none once that had expired, until the node's next change. So one vector set of the twenty changes,
    `device_time_v1`, on 11 of its 3,600 ticks: tick 2,980, the first after 40 skipped ones, where each reader now
    reads its two nodes and before read one, the other having expired; and ticks 3,560 to 3,569, after the night that
    lifts a mute, where each reader reads its four nodes at once and before went without one or both of those it had
    just taken back. The decisions of those ticks change, and with them what is acted on and the readers' reports and
    cards from tick 2,980 on; the nights and the kept snapshots are the same. The other nineteen stay byte for byte
    (measured on a runtime that hands its readers every node's message on every tick). **What is replaced.** Decisions
    83 and 91's rule and `n3_node_withheld` (experimental), by two experimental calls: one that gives a node's codes,
    and a reader's tick that takes them beside the messages heard; `n3_reader_step` stays as it is, the tick of a
    reader with no node of its own device. **Memory.** A node's own table of gains and offsets leaves `n3_node_t`,
    where it has 256 units' room whatever the node (1,024 bytes of its 1,704), for the node's state, at 4 bytes a unit:
    a node of 8 units takes 992 bytes less of the block (less is better), one of 1,024 units 3,072 more. **What a large
    node cannot do:** be heard by another device or by a node (the build refuses it, naming the node and its message's
    size), listen to peers, or sit on a device with health, whose sums are worked out for 255 units a node (16g;
    refused as today). Which readers take one: a reader of corrections (4,096 features) and one that does not learn; a
    natural one takes 128 features and one that acts 256, as today. Considered and not taken: the memory only for nodes
    that do not fit a frame, small ones as now (no vector would change, but two rules for one thing, and a node's size
    would decide what its reader sees after a mute); a ports message in fragments (a protocol change, for a radio no
    project asks to carry it); wider sums in novelty and in health (nothing asks for more than 1,024, and health's
    bounds are a piece of work of their own). **Done when**: (1) a node of 512 units, a single port and a message of
    266 bytes, opens and runs, and its reader of corrections decides and learns, tick for tick, as a reader of the same
    512 units split over four nodes of 128 on the same input; (2) a node at 1,024 units with the worst data its bundle
    allows overflows no sum (sanitised), and one of 1,025 is refused; (3) such a node puts no ports message on the
    radio, its card goes in the heartbeats, and each refusal above has its test; (4) the nineteen sets regenerate byte
    for byte, `device_time_v1` changes as said here and nowhere else, and a new set, `device_large_v1`, runs in C,
    Python and Rust; (5) the C tests (plain, guarded, sanitised, threads), the analysis, the Python suite and Rust
    pass, and no device of the vector sets needs a larger block. The boards' conformance and the night on the ESP32-S3
    (item 4) follow, when the maintainer connects them. **Built** (26 Dec): `n3_node_codes` and `n3_reader_step_own`.
    The equality of (1) holds on each of 400 ticks, readout included, with 10 presses on mistakes; the 11 ticks of
    `device_time_v1` are the ones above. The devices of the vector sets need 1,936 to 3,872 bytes less than before
    (`device_v1` 94,344 from 98,216; less is better), and `device_large_v1`'s 30,312. That set is short (121 ticks, 41
    kB, no snapshots) because the board's partition had 44 kB left for sets: the next one needs room made for it. A
    reader's memory has a radio frame's 250 bytes only for each sender of another device (26 Dec, a change after the
    first): the sets' devices need 496 to 2,000 bytes less again (`device_v1` 92,344, `device_large_v1` 29,816),
    light-habit's 7,984 from 8,976 and held's 9,280 from 10,032, on a 64-bit host. Rests on no experiment: it is
    arithmetic and layout. Refines 71 and 79; replaces 83 and 91. `arithmetic.md` 11, 12, 16b, 16c, 16h; `bundle.md` 3;
    `protocol.md` 3; `deployment.md`.

94. **A reader does not turn a unit quieter in the build's recordings than its node's typical unit up beyond it** (26
    Dec 2026, in 0.4; found by serial-experiments series 12's probe `floor`, put on `next`
    by the maintainer the same day; first approved as a floor at export, revised the same day when the vectors showed
    what that costs the alarms, below, and approved as revised once series 09's robot had shown its cost). A reader derives its sender tables from its nodes' published bytes with each
    unit's spread byte raised to at least its node's median one (the lower of the two middle ones of an even count). A
    node's own table, and the tables it holds for its peers and partner, keep the published bytes. No number is picked:
    the floor is the node's own typical spread, in code steps, where every port's codes share one range. Why: a sensor
    that only hummed in youth (1 % noise at rest, 80 % of its range awake) among twelve that moved got a gain of 6,049
    against 450, read its hum at a z spread of 136 against 64 for the others, its waking near the clamp, and took 0.199
    of every usual lesson against 0.057 for each of them; the robot then never took up a new move only that sensor
    announced (60 lessons on each of three seeds). With the floor its gain is 470, its hum takes 0.004 of a lesson, and
    the move is taken up in 9 to 12 lessons, as with a sensor resting at exactly 0, which decision 6 would call stuck;
    the habit's error is 0.214 against 0.234 (lower is better); at a lesson's full share the two are a wash (0.475
    against 0.484, one seed of three the other way). This branch gives those numbers exactly, with no emulation. Why
    readers only: the floor first approved, at export (`max(std, median(std))` per port, in place of `0.01 ×
    median(std)`, brief 3.4), floored the node's own table too, and in `node_v1` its alarms then heard the brighter
    camera later (novelty at tick 284 against 247, the fault at 200) and peer deviation fired before it (tick 168).
    Amplifying a unit that seldom moves is what lets an alarm hear it move, and what lets its hum take a reader's
    lessons: the alarms keep it, the readers do not. Considered and not taken: the floor at export (above); a floor tied
    to the code's step (decision 89's third: it changes units whose offset fits); a fraction of the median (a number to
    pick; only the whole median was tried); a rest at exactly 0 (decision 6). What it changes: each reader's table for
    every unit whose published spread lies below its node's median, about half the units of a node of several, read
    with up to that many times less gain; nodes of one unit and units at or above the median as before; decision 89's
    bound applies after it. A project with such a node builds a new bundle, so a snapshot kept against the old one is
    refused as another bundle's (decision 86). Seven vector sets change, the device sets, whose readers n³'s build
    makes: in `device_act_v1` the error falls while calm (46 against 47), dim (103 against 113) and on the copy (45
    against 49), the gate opening on 57 % of the dim ticks against 17 % (lower errors are better; a gate that opens on
    a dim world follows it), with 200 sides against 217; in `device_large_v1` 6 presses against 8, right on 100 % of
    the last ticks against 97 %; in `device_label_v1` right on 72 % against 71 %; `device_v1` acts 106 times against
    144; `device_day_v1`, `device_frame_v1` and `device_time_v1` change their readers' values and decisions, their
    summaries as before. Every other set regenerates byte for byte, `node_v1` with its alarms at 247, 247 and 293, 246.
    Not helped: a node whose units were all quiet in the recordings, whose median is as quiet and whose clip scale is
    taken from those quiet values, a matter of the export before the calibration. Calibration updates at readers are
    not specified yet (17), so the floor is the build's. **Done when** (1) `arithmetic.md` 7b and `defaults.md` say it;
    (2) the build does it, tested (a reader's table floors a quiet unit at its node's median, the published bytes stay;
    the lower middle of an even count; a lone unit its own); (3) the vector sets regenerate as above; (4) the Python
    suite, the C tests on the regenerated sets and Rust pass; (5) series 12's probe `floor` gives the floor's take-up
    with no emulation (done: identical, six lives); (6) what it costs on series 09's road robot, of many kinds of
    sensor, against `next` (the maintainer: judge on many sensors; done 26 Dec, serial-experiments `1323dfb`): job
    `unmoved`'s set, six seeds of the single robot and two of the copies. No cost shown on the three days before any
    robot fell: the floor's mean worse events a lap are 37.9 against 37.8 with the stuck camera, 17.1 against 22.7 on
    the calm day after and 24.7 against 24.2 with the stuck ground sensor (fewer is better). The days after say nothing
    of the floor: the robots that ran away, one of six with it and three without, had fallen over, tipped by the
    simulator's own rescue (read again on 26 Dec with their tilt sensor). With the rescue mended and this rule in, none
    of 12 lives of 18 days lost its robot; no life without the rule was run again. Rests on series 12's probe, one
    synthetic stream and three seeds, the vector sets, and those six robots. `arithmetic.md` 7b.

95. **A copy is carried, on the host, into a bundle that adds nodes** (26 Dec 2026, in 0.4; found by
    serial-experiments series 12's probe `added`, put on `next` by the maintainer the same day:
    "Coloquemos esses 4 pontos no next para vermos já"; approved as written, readers of every kind, the same day). Today a sensor fitted to a unit after it learnt means a new
    bundle, and a snapshot loads only on its own bundle (decision 86), so the readers start again. n³'s builder takes
    a copy written by a device of the old bundle and gives one that a device of the new bundle takes, when the new
    bundle has the same outputs, each reader of the same kind, classes, LEARNING and ACT, hearing every node the old
    one heard through the same table (a node matched by the input it reads and by its table; a node of another device
    by its table), and perhaps more nodes. Every learnt value moves to its feature's place in the new reader; each new
    feature starts at nothing: its weights (W and W°) and its entries in every row or statistic 0, its teaching mean 0
    and its deviation `16 × 2^((e − 128) / 16) × gain`, rounded, in 1/256 of a z unit (e its node's published spread
    byte, gain the reader's table for it: the spread at which the reader reads the build's recordings, 7b), and a
    rebased reader's running mean 0 and deviation the same. The result carries the new bundle's fingerprint and is
    checked by a device of the new bundle taking it. **What it gives:** until it learns, the device acts and decides
    as the old one did, since a weight of 0 reads nothing and a refit over statistics with zeros gives every other
    weight as before (16f's mute rule); an acting reader's gate (16l) also asks the new input to have moved, as it asks
    every input. On the same unit no reference is asked (its means and spreads are its own); on another unit, as with
    any copy (16i). **Why:** in series 12's probe `added`, a robot that learnt to steer without a tilt sensor and then
    got one steered, from its second round with it, as well as one sent back to school with both sensors (calm error
    0.218 against 0.213 over rounds 9 to 20, lower is better; 0.581 without the tilt) on a quarter of the lessons (848
    against 3,255); a second device beside the old one, for the tilt alone, did worse in every form tried (0.276 at
    best). Why the bundle alone: probe `carry rule` gave the same errors whether the tilt's mean and spread were
    measured by running the new device over the recordings or read from its calibration (0.243 and 0.218 both), and
    0.244 and 0.216 with the calibration's values off by the worst n³'s demo board showed (a device read 0.73 of the
    spread there, a mean 0.13 of it off 0): the new weight settles to its reading's scale within its first round, and
    its mean goes into the bias. Considered and not taken: measured on the host (needs the recordings and a device
    run, and gave the same); 64 × 256, the deviation 16e starts every feature with (off by decision 94's floor for a
    quiet unit); a second device beside the first (`added`, above); a reference asked after loading (it looks at every
    feature again, the old ones too; a look for the inputs that changed is item 8 of the plan). **Not carried, and
    refused:** another bundle's copy; a local snapshot (its days and health's record are the old nodes'; the unit's
    health commissions its sensors again, as a new unit's does); an output added or taken away; a reader changed in
    anything but the nodes it hears; an old node missing or read through another table (a node calibrated anew reads
    the carried weights on another scale: build the new bundle with the old inputs' recordings); a node added that the
    device does not host, a node of another device heard by radio (its calibration is not in the bundle). A sensor removed or
    swapped is not this decision's (series 12's probes `swap` and `drift`). Host side alone: no device call, format,
    C or vector set changes. Natural readers and readers of corrections are carried by the same rule; what they gain
    rests on the identity alone, as no experiment has measured it. **Done when** (1) `arithmetic.md` 16i says it; (2)
    `n3.snapshot.carry` and `n3 carry` do it, tested first on the demo's acting board with a third light in the middle
    of its file (so the ids shift and the new features fall between old ones): the carried device acts and decides as
    the old one until its first lesson, its acting and natural readers both; the new features' values as above; each
    refusal; (3) series 12's probe `added`'s `carry` arm through `n3.snapshot.carry` gives probe `carry rule`'s
    `calibration` arm bit for bit; (4) the Python suite passes. All four done 26 Dec: on the demo board the carried
    device acts and decides as the old one over 700 ticks and a night's refit, the gate shut; probe `carry rule`'s
    arm `n3` gives `calibration`'s errors on every round of its three seeds; 789 Python tests pass. Rests on series
    12's probes, one synthetic stream and three seeds, and the demo board's identity. `arithmetic.md` 16i.

96. **A reference may look at one input alone** (26 Dec 2026, in 0.4; found by
    serial-experiments series 12's probes `swap` and `look`, put on `next` by the maintainer the same day as item 8 of
    its plan and chosen next: "ponto 8"; approved as written the same day). A reference for one input (`n3_device_reference_input`, experimental) looks
    at that input alone, for as long as a reference looks: only the features of the groups that hear it are summed,
    and they take their own reference from the look; every other feature keeps its own reference, or, where none was
    set, takes the teaching's (M′ = M and S′ = S), which reads it as before. While it looks, its own features read on
    the teaching's reference, as during any look. It needs the reference set and an input the reader hears; one look names one input (for several, each
    in turn, or every input with the reference as before, which is unchanged). A snapshot keeps the input a look runs
    at, in the byte that was 0 after the look's flag (0 still means every input, so every snapshot written before reads
    as it did), and a restart starts that look again. **Why:** in probe `look` a robot steering alone had one board of
    four of its twelve line channels replaced. A reference at every input cost 0.089 to 0.091 whatever was replaced;
    at the board alone 0.034 to 0.036; asking nothing cost 0.113 after a board of another make (a spread off, half or
    one and a half times as loud) and nothing after one of the same model (calm error over rounds 8 to 20 against the
    same robot with nothing replaced, lower is better; three seeds, the third near 0 in every arm). What a reference
    costs is its look's own error: it takes a few minutes of a wandering world for normal, on every input it looks at,
    and in probe `swap` it cost the same 0.09 on a robot with nothing replaced. Probe `look` did the look at one input
    outside n³, by the same surgery on a local snapshot that gave n³'s own call's readout bit for bit over a whole life
    when it looked at every input. **The look's length stays a convention:** four times
    longer, what the look's error costs once taken halved (0.017 against 0.037 over rounds 15 to 20), but the unit read
    the new board uncorrected four times as long, about nine rounds, costing what asking nothing costs (up to 0.21 a
    round after a board of another make): the trade depends on how far the new sensor is, which the unit does not know
    before it looks. `defaults.md` says what was tried. Considered and not taken: a longer look (above); a look that
    acts on a short look at once and goes on refining it, which might take both halves (not tried: the research
    board's inbox); several inputs in one look (the state would need a mark per group; a call per input does it).
    **Done when** (1) `arithmetic.md` 16l and 16i and `n3.h` say it, and `defaults.md` the length tried; (2) the C
    runtime does it, tests first: the look sums its input's features alone and keeps or sets the others' own
    reference; it is refused before the reference is set, for an input not heard, an unknown name, an output that
    decides and a NULL; a snapshot taken during a look at one input starts that look again; a load refuses a look's
    byte that names no input's first group; the fuzz gives it between ticks; (3) the Python faces
    (`DeviceLoop.reference(output, input)`, `Reader.reference(group)`); (4) the acting reader's vector set ends with a
    look at one input, every other set byte for byte; (5) series 12's probe `look`'s `board` arm through n³'s call
    gives the emulated arm bit for bit; (6) Python, the C tests (sanitised and threaded), `n3 check` and Rust pass. The
    Rust face waits for a Rust firmware that uses it, as the gains' does. All six done 26 Dec: `act_v1` changes from
    its tick 610 on, where it now looks at the second node's input alone, and every other set is unchanged byte for
    byte, `device_act_v1`'s restart included; the probe's `board-n3` arm gives the emulated arm's readout bit for bit
    on all nine lives (348,633 ticks, the gate shut throughout, as in the emulation); 800 Python tests pass, also on
    the sanitised library, with the C tests, `n3 check`, Rust and the static analysis. Rests on series 12's probe
    `look`, one synthetic stream and three seeds. `arithmetic.md` 16d, 16i, 16l; `defaults.md`;
    `runtime/n3/include/n3.h`.

97. **A running mean keeps the bits its shift drops, so it settles on its features' mean** (26 Dec 2026, in 0.3.2 on
    `main` and on `next`; found by serial-experiments series 12's probe `alone`). 16e's rebased reader keeps its running
    mean m and deviation d, and 16l's gate its running mean m, each with r more bits, a and e (int64), as `leaky` keeps
    its integrator (`ops.md`, 7.6): a = a + F − (a >> r) and m = a >> r, and so e and d. m and d stand for what they
    did, every rule that reads them is unchanged, and a snapshot keeps them as before (int32 each); taken back, a = m ×
    2^r and e = d × 2^r, so only what lay below 1/256 of a z unit starts again from 0. Why: updated in 1/256 alone, m +
    ((F − m) >> r) rounds every tick toward −∞, so on a feature that varies the mean settles about 2^(r − 1) / 256 z
    below the feature's own: a 128th of a deviation at r = 8, an eighth at r = 12, half at r = 14 and two at r = 16 (one
    deviation is 64 z); a mean climbing to a steady level stops up to 2^r short of it; and the deviation reads low too.
    A simulated feature of mean 0 and deviation 64 z read, after six windows, a mean of −0.12, −0.50 and −1.90
    deviations at r = 12, 14 and 16, and a mean deviation of 0.68, 0.37 and 0.09 where it is 0.80; with the bits kept,
    within 0.02 of 0 and 0.80 to 0.81, at two seeds (nearer the truth is better). Series 12's robots run their gate at r
    = 14 (a window of 16,384 ticks), and probe `alone` (serial-experiments 1fb490d and eadfb3b, 26 Dec) found there that
    with nothing wrong a plain mean of the last window after youth lies 0.01 to 0.15 of a deviation from youth's normal,
    where the running mean n³ computed lay 0.45 to 0.51 from it, which hid a sensor's creeping zero (0.93 of a deviation
    on each of its features) from the gate's measure. An input that climbs to a level and stays there, as a lamp after a
    step or a stuck sensor, was the worst case (series 13's reading, 26 Dec): at r = 10 the gate's mean stopped 4 z
    short of it and its square settled on that gap, so the open gate read the input a whole reference deviation from the
    reference's mean, where it now reads it at that mean. The vectors' windows are short (2^6 and 2^8 ticks), where the
    rounding was small. What it changes: three sets, every other regenerating byte for byte. `act_v1` and
    `device_act_v1` act differently from the first tick their gate is open, which it is on the same ticks as before:
    `act_v1` 64 sides against 66, its errors as before (98 calm, a constant's 122; 92 dim); `device_act_v1` 224 sides
    against 217, its errors calm and dim as before (47 and 113) and 45 on the copy against 49 (a constant's 83; less is
    better); `natural_v1`'s readout changes, its presses and score as before (9, right on 86 % of the last third; the
    set's README had said 10 and 85 %, of an older run). On `next` four sets change, the three and `reader_v1`, rebased
    at shift 8, whose reader there hears a node that sends every change (decision 92): 4 of its 600 decisions change, 9
    presses against 8 and right on 93 % of the last third against 94 %; `act_v1` 30 sides against 27, its error as
    before (27); `device_act_v1` 221 sides against 200, 97 while dim against 103, calm and the copy as before (46 and
    45), the gate open on the same 57 of the dim ticks; `natural_v1`'s presses and score as before (11, 86 %). Memory: a
    reader that rebases and learns by corrections or naturally needs 16 bytes more a feature, a reader that acts 8 more;
    a reader that is not rebased needs nothing more, so a project whose outputs state `rebase_s = 0` and act on nothing
    keeps its block. Of the vectors' six devices, `device_act_v1`'s block grows by 128 bytes to 90,520 (85,232 on
    `next`) (a reader of 16 features that acts), and the other five, none of whose readers is rebased, need what they
    did. Considered and not taken: rounding to the nearest in place of the floor (no lean at the centre, but a dead
    band: a mean stops anywhere within 2^(r − 1) of a steady level, and follows a feature that varies by less than 2^r
    only slowly); an int32 a (it fits only up to r = 13, and the shift goes to 16); a in place of m (8 bytes a feature
    less on a rebased reader, 4 on one that acts, but the snapshot, the gate and the binding's views read m, and each
    would then shift a; for a device whose block it decides); a snapshot that keeps a (a new version for less than 1/256
    of a z unit); the same for 16l's square v (what its rounding drops moves its root by under 2^r / (2 × S_MIN), an
    eighth of a z unit at r = 16). Tested: `test_running_mean.py`, on features of −64 and +64 z in turn for twelve
    windows at r = 6 and 10: the rebased reader's mean within 1/256 z of 0 over the swing (it read −0.24 and −3.96 z)
    and its deviation within 2/256 z of the exact, 64 z less its lag of 16,384 / 2^(r + 1) (it read 0.13 and 1.94 z
    below that), the gate's mean and its square's root likewise; climbing from 0 to 16 z, both means reach 16 z exactly
    within sixteen windows (they stopped 0.25 and 4 z short); `test_reader.py`'s tick by tick model of 16e follows the
    new rule; the three sets regenerated. Not yet: results read through an open gate or a rebased reader, to be read
    again where they lean on it: series 09's robots (r = 10, their means a 32nd of a deviation low, but a level climbed
    to and kept read a deviation off) and series 13's lives on that robot whose gate opened (`ghost` and `dark`); series
    12's, at r = 14, where probe `alone` runs again on this first. Series 10's gates are never looked at within a life.
    Rests on 16e's arithmetic and the probe. `arithmetic.md` 16e, 16i and 16l.

98. **A correction to an output that acts is learnt at once and is not a row** (26 Dec 2026, on `main` and `next`;
    found by serial-experiments series 09's job `doubt`). 65 kept a target given while acting twice: as a row beside
    the teaching's, and in what was learnt at once. Its refit then solves over the rows and adds what was learnt at
    once, so at a mute or an unmute each correction counted twice: a reader corrected from 158 to 358 said 358, and 431
    at the same moment once another input's mute had come and gone (a right rule says 358). Now a target is a row while
    teaching and a step while acting, never both, so a mute that comes and goes leaves the bias and the weights of what
    was heard all along bit for bit as they were, short of saturation. Refines 65; natural's corrections are statistics
    alone (36) and sides were never rows, so neither had it. Whom it touches: an output that acts, corrected by
    targets, whose muted set changes, by health's opt-in mute (70) or by a firmware's call; 0.3.0 to 0.3.2 have the
    defect. What it costs: what a muted input had learnt at once is gone at its unmute, where the rows gave a part of
    it back; a snapshot saved before this keeps its rows, whose corrections count twice at a mute until the output is
    taught again. Considered and not taken: corrections kept as rows and what was learnt at once dropped at the refit,
    which counts once too, but then every mute or unmute moves the output from what it was corrected to at once to what
    a ridge over all its rows says, and a side, which is no row, is forgotten. On the simulated road robot of series 09
    it shows neither help nor harm: 6 lives of 18 days with it, 6 without, on `next`, with health's night mute taken up
    in each: no robot lost in either, 12.8 against 12.9 worse events a lap from the mute on (fewer is better), the
    difference −0.1 with a 95 % interval of −5.1 to +4.9. It is mended because the arithmetic is wrong without it, not
    for a gain in driving. An earlier run of the same lives lost 4 of 6 with it and 3 without; every one of those
    robots had tipped over in the simulator's own rescue, so it is not counted. Tested: `test_acting.py`, a mute that
    comes and goes leaves what was learnt as it was, and a correction while acting adds no row. Vectors: `act_v1` and
    `device_act_v1` answer differently from the tick of their first mute on, and no other set changes (`act_v1` 210
    targets and 69 sides, its errors as before; `device_act_v1` 212 and 225, its errors calm and dim as before, 46 on
    the copy against 45, a constant's 83; less is better). On `next` the same two: `act_v1` 200 targets and 28 sides,
    `device_act_v1` 211 and 219, their errors as before (27; 46 calm, 97 dim, 45 on the copy). `arithmetic.md` 16l.

99. **A project adds to n³ by intakes and cores; plug-ins are gone** (27 Dec 2026, in 0.4; the maintainer's: adding a
    part felt neither smooth nor native, and what seems little now matters much in a
    bigger project). A project that reads a sensor in its own way writes an **intake**: a class of `n3.v1.Intake` that
    says what it takes, what it computes and what it grows up on. It computes with n³'s operations, or in C of the
    project's own, its **core**: a file of the same name beside it, which says at its end what it is, `N3_CORE(holds_t)
    holds_core = {.step = holds_step, .refusal = holds_refuses};`, with names its author chooses. `n3.toml` names both
    by their file (`intakes/holds`). `n3 build` reads the struct, holds its names to the class's, writes what runs it,
    compiles it, and leaves one folder, `out/<device>/`, that ESP-IDF, CMake and the Rust binding each compile as it
    is. n³'s own leaky bank and conv are intakes of the same shape. Refines 30, whose split stays (how a sensor is read
    is the project's, n³ starts at the units), and 33; replaces the ways in that 32, 51 and 57 gave: the plug-in record
    and set, registering and offering by hand, `n3_plugins`, `NodeV1` and `FrontV1`. No old name is kept (87: n³ is
    unstable until 1.0, and the projects that use it are updated). Why: a project wrote the same thing in three places
    (its Python, its C, and the list its firmware offered), and the C's layout was checked by nobody until it ran. C
    that changed is another version of the core, so no firmware runs a bundle built for other C. Considered and not
    taken: a folder a part with an `__init__.py`; a header the build writes and the source includes, which names a file
    that does not exist yet; function names n³ imposes; the old way kept beside the new. Tested: `test_core.py`,
    `test_firmware.py` and `rust/n3/tests/built.rs` on a project as one outside n³ would be
    (`python/tests/outside/project`); not yet on a board. Vectors: none changes, and 35 demo bundles are byte for byte
    the same; a node takes 216 bytes less of its device's block. serial-experiments: `long-life` (series 09, on the
    server, pinned to `38bf7c7`) unaffected, it runs from its own image; every other job runs from a pinned copy of n³
    and no rule changed, so no recorded result is read again; its live code (`lab/onboard_views.py`, series 09's
    project and robot) follows when its pin moves. `docs/architecture.md`, 14.2 and 14.3; `front.md`; `deployment.md`,
    "Intakes".

100. **A device judges what it felt** (27 Dec 2026, in 0.4, experimental; the
    maintainer's of 17 Dec, reward native in n³, in the shape 99 gave intakes). A project states its rewards beside its
    outputs (`[[rewards]]`): what the device does that it may come to feel, the readings that tell how things stand,
    how late it is felt, how far one verdict moves the output. Its firmware says only what happened, `n3_device_did`
    and `n3_device_reward`; at the start of each tick the device tells the critic, and the output's reader takes the
    side it gives. What judges is n³'s critic, `reward`, or one of the project's own, a class of `n3.v1.Critic` and a C
    file that ends in `N3_CRITIC`. Changes 90 in who calls: there the firmware ran the critic and handed its verdict
    through the side door, and n³ knew of no reward. What 90 found stays: the critic's rule, its evidence from series
    10, one side of ±1 a tick, and that a critic reads nothing of n³'s inside. Why: with the critic outside, every
    firmware had to carry its state, its order in the tick and the bearing of each act, in the one place no check of
    n³'s reaches. An output has one reward; it may have a side source too, and on a tick where a verdict moved it the
    source's side does not count. Nothing of a critic is kept across restarts, and mutes do not reach it. Considered
    and not taken: a fourth kind of `feedback`, since a reward is no correction (it says neither which act nor which
    way). Tested: `test_rewards.py`, with a critic from outside (`python/tests/outside/driver`), and
    `test_device_reward.c`; on a board, not yet. Vectors: none changes, `reward_v1` remade the same; the bundle gains
    the REWARDS section (tag 18), and a device without rewards has the bundle it had. serial-experiments: `long-life`
    unaffected (99); series 09 and 10 call the critic from pinned copies of n³ and its rule did not change, so none of
    their results is read again; their live code follows when their pins move, 09's after `long-life`.
    `critics/reward.md`; `bundle.md`, 19; `deployment.md`, `[[rewards]]`; `arithmetic.md`, 16h and 16l.

101. **A press may say how late it comes, and is then about what stood out most** (27 Dec 2026, in 0.4, experimental;
    found by the first project whose owner teaches by hand what is brief). A
    person speaks about a second after a touch or a clap, and a correction was about the last decision, by then about
    nothing. A press source may state the longest it comes after (`feedback.delay_s`). Its correction is then about the
    moment, among those ticks, whose input lay farthest from the usual, with the decision the readout gives there now.
    With no `delay_s` a correction is bit for bit what it was. Evidence: probe `late_word` of `raised-by-you` (a
    creature with a worm's touch reflexes, taught by three words), the rule of 16e written out in simulation, 20 lives
    of 80 touches a case, each word 1 to 1.8 s late: 65 to 68 % of the last 20 touches answered right after 28 to 54
    words as it was, 96 to 100 % after 1 to 7 words with the rule, the same as said on time (more right and fewer words
    are better). It is right for what is brief in a world mostly as usual and wrong for what lasts, as a lamp that has
    just gone out, so a project states it for the one and leaves it out for the other. Of two things within the time,
    the one that stood out more gets the word: on n³ itself, of two touches half a second apart the first got it in 4
    of 6 pairs, and of two a second apart the later in 6 of 6. Considered and not taken: the decision given at the time
    in place of today's, since "wrong" said twice would then go nowhere new. It costs two bytes a feature and eight
    more for each tick kept, up to 255 ticks, and only where it is stated. Moments are in no snapshot. Tested:
    `test_late_words.py`, `test_device.c`, `test_resolver.c`; on a board, not yet. Vectors: none changes.
    serial-experiments: `long-life` unaffected (99); no series states the key, so no recorded result rests on it.
    `arithmetic.md` 16e, 16f and 16h; `bundle.md`, 15 and 17; `deployment.md`.

102. **A project is started and tried from the command line** (27 Dec 2026, for 0.5, experimental). `n3 new` writes a
    small project that builds and tries as it is; `n3 try` plays a trial of the project's, a class of `n3.v1.Trial`, to
    its built device on n³'s own runtime, and says how it does before it is taught, after, in a world it has not met,
    after a restart and with each sensor stuck. Why: a language model given 0.4.0 and no help built a plant-watering
    device that worked, and wrote 204 lines to find out whether it did, since every document led to a device's parts
    and none to playing its bundle. Two things a trial always says come from what misled that test: the figure of the
    best single answer given always, beside the device's own, and each class by itself. Its device with a corrections
    step of 1.0 looked taught (right on 99.9 % of the training) and watered always; `n3 try` gives it 67.9 % beside a
    constant's 64.1 %, and 10 % of what should not be watered, where the step 0.5 gives 96.0 % (more is better), the
    numbers that test's own scripts found. The project `n3 new` writes was right 89 to 99.5 % of the time on 20
    devices, after 4 to 19 presses, beside a constant's 54 to 65 %. A world is stated beforehand and does not answer
    the device, so an output that acts is refused, and so is a project of several devices. Considered and not taken: a
    key in `n3.toml` for the trial, since the file states what a device is and nothing of a trial reaches one. Tested:
    `test_trial.py`, and `tools/check_installed.sh` on the installed package. Vectors: none changes, and no rule does.
    serial-experiments: `long-life` (series 09, on the server, pinned to `38bf7c7`) unaffected, it runs from its own
    image; no recorded result rests on this. `deployment.md`, "Trials".

103. **A reader of corrections sizes its own step, and a project says how an output learns** (27 Dec 2026, for 0.5,
    experimental; closes the corrections step of 53). Three changes. The step was a number each project had to state, and
    it decided the outcome: in 102's test 0.5 was right on 96 % of unseen data and 1.0 on 68 %, and no rule said which to
    take. It is now one over the mistakes corrected so far, so the last lesson does not undo the others, and never less
    than what turns the answer at that moment, so a press always shows; `outputs.step` is left to the outputs that act.
    `outputs.learns` states natural or corrections, which followed from `kept_bytes` in silence, and `n3 derive` says
    which it is and why. A natural reader with a starting readout is refused, since its first refit would drop it.
    Evidence, right on what was not taught, against fixed steps of 0.25, 0.5 and 1.0 (more is better). Nine made-up
    worlds: ahead in eight (98 % against 92 to 94 on the lamp), level in the ninth, a device born right whose person
    slips, with a worse worst life (83 against 95). Real light, light-habit's six labelled scenes: 97.2 against 94.7 to
    95.4; its fifteen hours of days-2-03, four lives: 97.5 against 92.1 (1.0) and 95.1 (0.5), after 18 presses against 28
    (fewer is better). Real motion, held's logs, 240 lives: **behind**, 95.1 against 96.5 and 96.6, with four or five
    lessons a life; 2/(n + 1) gave back half a point there and lost it on the light, so it was not taken. Natural was
    ahead on all three recordings (97.8, 98.1 and 100 %) and stays what a device that keeps bytes gets.
    On a rebased reader the n-th lesson removes 1/√n: its inputs change their meaning, so older lessons weigh less. In
    the wide rebased code of serial-experiments 05 (128 units, ten lives, 20 corrections a task a day) the tasks that
    gain no class read 62.3 % with it, 63.0 at a fixed 0.1, 62.1 with 1/n and 53.4 with whole lessons; in a narrow code
    it is level with the best over 6,000 ticks, and over 600 it is behind whole lessons, 86.7 against 90.3. Tested:
    `test_reader.py`, `test_snapshot.py`, `test_project.py`, `test_cli.py`, `test_resolver.c`; on a board, not yet. The
    count of lessons is in every snapshot. Vectors: `reader_v1`, `device_label_v1` and `device_large_v1` change.
    serial-experiments: `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its own image and
    its reader acts, as do those of 09, 10, 12 and 13, whose step did not change. Resting on the fixed step, each in its
    own float copy of 16e, so they stand for the rule they ran and are read again before they are used for this one: 03
    stage 1, `derive`, `rounding` and `flicker` (a full step; `flicker` first, since it is about a border a press moves);
    05's and 06's `corrections10` and `corrections100` (`awake`'s bar 4 on the full step in a wide code is what set the
    rule here); 07 `reports` (a full step). 08 and 11 have no reader of corrections. `arithmetic.md` 16e and 16i; `bundle.md` 15; `deployment.md`; `defaults.md`.

104. **A starting readout counts as one lesson, and its size says how sure it is** (27 Dec 2026, for 0.5, experimental;
    completes 103). The first correction removed the whole error, so a device born with an idea lost it at the first
    press: a language model's plant, right on 61 % of an unseen world untaught, was at 57 % after one press and needed
    five. The count of lessons now starts at 1 where the bundle's readout is not empty, and goes back there at a forget;
    an empty readout is as in 103. Right in an unseen world (more is better), before and with the rule. That plant after
    one press: 57 and 99 %, 99 at the end with both, after five presses and one. The guide's fan, 12 lives: 69 and 94 %
    after one press, 97 and 98 at the end. Where the wish is not far from the idea, another plant ends at 99 and 97.5 %.
    **Behind** where the idea is all wrong: that fan ends at 58 and 57 %, after 14 presses and 22 (fewer is better).
    Considered and not taken: a key for how many lessons the idea is worth, since nobody starting a project knows the
    number, as with `step`; an idea worth more, 3 lessons to any number, which gains little more when it is right and
    ends at 48 to 52 % when it is wrong; a weight the device works out, since at the first press all it knows of the
    idea is how sure it was there, which the least step already uses. What its author does know, whether it is about
    right for most people or a guess, they say by the readout's size. Six lives each, in full and at a quarter: the fan
    98 and 92 % when the idea is right, 60 and 79 when it is all wrong. The creature of `raised-by-you`, whose reflexes
    are there to be taught over, takes 5, 4 and 2 words for its three lessons in full and 3, 3 and 1 at a quarter,
    against 2, 3 and 1 before the rule: it writes them at a quarter when it moves to this. The evidence of 103 read
    again: in the wide rebased code of serial-experiments 05, whose readers start from the youth fit, it is level (62.0
    % on the tasks that gain no class, with and without it, ten lives). Its plant born with an idea is level (98.3 %);
    born right, with a person who slips, level too (95.9 and 96.0 % over 120 lives, 13 and 11 of them below 90), and
    there a fixed 0.25 stays ahead (98.6, one below 90). Tested: `test_reader.py`; `device_label_v1`'s night light
    starts with an idea, so the vectors hold the rule in C and Python; on a board, not yet. Vectors: `device_label_v1`
    changes. serial-experiments: `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its own
    image and its reader acts, as do those of 09, 10, 12 and 13. 03 and 07 start from an empty readout: unaffected. 05's
    and 06's `corrections10` and `corrections100` start from the youth fit, in a float copy of 16e with fixed steps:
    they stand for the rule they ran, and are read again before they are used for this one, as 103 already says. 08 and
    11 have no reader of corrections. `arithmetic.md` 16e; `deployment.md`, "Natural or corrections"; `defaults.md`.

105. **The packages are `n3e`, in Python and in Rust, ready to install** (27 Dec 2026, for 0.5). `n3` is another project's
    on PyPI and on crates.io, so what is installed and what the code names is `n3e` in both languages: `pip install n3e`
    and `import n3e`, `cargo add n3e` and `use n3e::...`. The command `n3`, `n3.toml`, the C (`n3.h`, `n3_*`) and the
    `n3/intakes/...` types keep their names. No old name is kept: a project changes its imports when its pin moves.
    **Python.** A wheel for x86-64 and one for 64-bit ARM, for Linux with glibc 2.17 or newer, so nothing is compiled at
    install; elsewhere the sources compile, with no warning stopping them. It takes Python 3.11 and numpy 1.26.4 or newer,
    where it asked for the versions it happened to be checked with (3.13, 2.5.4): the suite passes on 3.11 with numpy
    1.26.4 and 2.0.2 and on 3.14 with 2.5.5, and CI runs the two ends. `publish.yml` sends a release's own files to PyPI
    once a reviewer approves. **Rust.** The crates `n3` and `n3-sys` are one, `n3e`, with the C as its headers declare it
    in `n3e::sys`; it carries n³'s C, which was read from outside its folder, so it builds from its published files alone,
    and `tools/check.sh` holds it to that. `n3-check` and `n3-microbit`, not published, are `n3e-check` and
    `n3e-microbit`. Considered and not taken: `n3-engine` over `n3-sys`, which beside crates.io's `n3`, a 2D graphics
    engine, would read as parts of it; `n3e-sys` apart, a second name and a second version to keep in step, for users
    who are not there; a package `n3e` used as `n3`, two names for one thing. Tried from outside the repository: the
    wheel on Python 3.11 and 3.14 with no compiler, and the crate in a project of its own, where `n3 new`'s lamp learns
    from two presses. Not yet: the ARM wheel and the new workflows, which CI runs first; macOS and Windows. Nothing is
    published by this decision. serial-experiments: no rule or vector changes, and the C only in its comments, so every recorded result stands.
    `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its own image; the series import `n3`
    until their pin moves, and then `n3e`.

106. **A device can be seen from inside, and a page gets one whole** (28 Dec 2026, for 0.5). The maintainer's aim: that n³ can be
    explained and watched as it works, as the signals of a body are measured to see how they flow. The first step, and what a
    web page needs, in one piece. **Seen from inside.** After a tick a device says what each node gave and keeps, what each
    feature weighed in each output, and what a word was about (three experimental calls). What weighed adds up to the
    decision itself, so it is no estimate: checked on every tick of every device set of the vectors, whose readers learn
    either way or act. Watching writes nothing. The bundle knows its inside by place; `n3 build` writes the names beside it.
    **A page.** `n3 build --web` writes the device compiled for WebAssembly and `n3.js`, which asks everything by the names in
    `n3.toml`. The build plays a life of 600 ticks here and keeps a digest of each; `web/check.mjs` plays it to the page's device
    and names the first tick that differs. The device loop's vectors run in WebAssembly too, all but the callbacks' values and
    health's nightly and window reports, which `n3.js` does not give. Its first user is `not-a-threat`, whose own copy of all
    this is gone. **It costs** 4 bytes a feedback source in the device's block, and alignment: 16 in the guide's two devices, so a
    project whose `bytes` fits exactly raises them. Considered and not taken: the names in the bundle, which every board would
    carry for no use of its own; the record made in C, which would put texts and JSON on the device; the generator of the
    life written in both languages, two things to keep the same where a file says it once. Not yet: the inside sent by a board
    as it runs, or replayed on a computer from what it sent, though the same bits make that possible. Not tried: Firefox,
    Safari. serial-experiments: no rule or vector changes, so every recorded result stands. `long-life` (09, on the server,
    pinned to `38bf7c7`) unaffected, it runs from its own image. `arithmetic.md` 16m; `deployment.md`, "The names of what is
    inside" and "What a page serves".
107. **Skipped ticks are time nobody saw: an echo fades over them, what is usual or learnt stays** (28 Dec 2026, for
    0.5, experimental). The maintainer's: rhythm taken whole, for a device whose parts work together. A tick is
    skipped because one overran, a board slept or a page stood still between two tries. n³ counted those ticks for its
    clock, but what an intake keeps took no notice of them, so a device woke still answering what it had seen before
    it slept, and a page ran 50 empty ticks between two meetings to calm it. Now one number, how many were skipped,
    tells every part, and what it does follows from what the thing is: an echo (what an intake keeps, the moments and
    the trace a late word is about) fades at its own pace; what is usual (means, levels, health's sums) and what was
    learnt stay; the clock went on. An intake with a core says how fast what it keeps fades, since only its author
    knows. **What it gives.** An escape reflex taught by words, its clock stopped between meetings, 12 lives, the
    median of words to learn it (fewer is better): 6 with no jump at a meeting's first tick; 10 with 54 such jumps
    when only the word's reach was cut. **Why what is usual stays.** On eleven recorded streams a mean that went on
    after a gap was nearer to one that never slept than a mean started afresh: on all eleven after a gap of one
    memory, on six after 8, on five after 64. **Considered and not taken:** a call that says "a new meeting starts
    here", a second way to say what the number says already; means that fade as well, which the streams answer; each
    part measuring the gap for itself. **It costs** a project whose class states `keeps` a line that states `fades`,
    and a firmware that calls the parts itself the number, passed to `n3_front_run` and `n3_acting_tick`. Not yet: a
    critic's marks over a gap. With no tick skipped every bit is as it was, and no vector changes. On a board: the C
    tests pass on the ESP32-S3 (29 Dec). serial-experiments: nothing there tells n³ of skipped ticks, so every
    recorded result stands; `delay`, which 09's `camera_view` uses, is unchanged without a gap. `long-life` (09, on
    the server, pinned to `38bf7c7`) unaffected, it runs from its own image. `arithmetic.md` 16j; `ops.md` 7.11;
    `front.md` 6; `deployment.md`, "Intakes".
108. **A sense may have a pace of its own** (28 Dec 2026, for 0.5, experimental; the second step of 107's). A sensor
    may have something new less often than its device ticks: a camera on a device of 10 ms, a thermometer that takes
    two seconds to measure. A project says how often (`inputs.every_ms`, a whole number of ticks up to 256); the
    device looks at it only then, its nodes run only then, and what they count in ticks they count in looks. Between
    two looks its last reading and its nodes' last codes stand. What is the device's, the heartbeat, the night and a
    reader's own means, stays in its ticks. **What it gives.** The escape reflex at a tick of 10 ms, its eyes new
    every 40: the same jumps at the same moments in 31 meetings of 31, for 1.2 ms of computing a second lived; 4.4
    with the eyes read every tick, 1.1 at a tick of 40 (less is better). And the truth: a picture read again says that
    nothing moves, and a sensor broken so that it reads at random looks as if it followed on from itself. Read 2, 4
    and 5 times for each new reading, such a sensor was worth 0.25, 0.56 and 0.64 to health (named under 0.05) and was
    never named; at its own pace it was worth 0.00 and named on the first night, every time. **Considered and not
    taken:** a pace for the node instead of the input, which would let two nodes of one sensor see different pictures;
    looks at a beat of the clock whatever was skipped, which could ask a sensor again sooner than it can answer.
    **Refused:** a node that listens to peers on such an input, which would miss what they send between its looks;
    health on an input looked at fewer than 502 times a day, which could never be scored. Not yet: a step longer than
    a tick (`arithmetic.md` 17). Seen on the way, at any pace: a node whose intake remembers ten looks makes a sensor
    that reads at random look well, so health names one only by nodes that keep little of their own. **It costs** 40
    bytes of block in the guide's two devices. `n3_health_observe` takes a now per node; the bundle's reserved byte of
    an input holds its pace, so an older n³ refuses a bundle that states one and reads any other. Tested:
    `test_pace.py`; a new set, `device_pace_v1`, in C, Python and WebAssembly; the ESP32-S3's and the micro:bit's
    firmware build, on a board not yet run. The board's partition of vectors takes 85 % instead of three quarters:
    ESP-IDF's builder fits these sets with 1 MB to spare, and the board only reads them. With no pace stated every bit
    is as it was, and no other vector changes. serial-experiments: no project there states a pace, so every recorded
    result stands. `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its own image.
    `arithmetic.md` 16g, 16h and 16j; `bundle.md` 17; `deployment.md`, "Keys".
109. **A reward's critic counts the time of a gap** (28 Dec 2026, for 0.5, experimental; the third step of 107's). A
    critic turns a good or a bad, felt late, into which way the output erred. It took the tick after a gap for the very
    next one, so where a creature woke counted as news of what it ate before it slept. Now it is told how many ticks
    were skipped. What was done is judged on its marks alone, as they were; the readings' change over the gap is no
    news of an act and teaches no own effect; what comes after is worth less by the time that passed; then the marks
    and the trace fade. Means, weights and the usual surprise stay. A project's own critic is told the same number and
    its class states how fast what it keeps fades, as an intake's does. **What it gives.** Series 10's creature, 12
    lives of 20,000 ticks with the critic in the device, good meals less bad ones in 1,000 ticks (more is better): with
    a gap at each meal and a project that states, wrongly, that a meal changes no smell, 3.4 to 12.9, better in every
    life, and verdicts right from 64.5 to 100 %; with one tick in ten overrunning, 14.4 to 18.1. Stated right, or
    learned, no difference beyond chance. **Considered and not taken:** to learn nothing over a gap, as if the critic
    had started again: as right just after it, and 85.8 % against 93.4 on the other verdicts, since a device that
    overruns often learns from ever fewer of its ticks. **It costs** a project's critic that states `keeps` a line that
    states `fades`, and a caller of `n3_reward_step` the number; `n3_told_t` gains `skipped`. With no tick skipped
    every bit is as it was: the reports of `reward_v1`'s five cases did not change, its given rows gain a column, and
    two cases with gaps are new. The C is held to a second model in Python on 180 recorded lives and 90 extreme ones.
    On a board: the C tests pass on the ESP32-S3 (29 Dec). serial-experiments: only series 09 and 10
    run this critic, from n³'s copies they are pinned to, and neither tells of skipped ticks, so every recorded result
    stands. `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its own image.
    `critics/reward.md` 2, 6, 9 and 11; `arithmetic.md` 16h and 16j; `deployment.md`, "Critics".
110. **Why it decided that, and what a word changed** (28 Dec 2026, for 0.5, experimental; the second step of 106's). A
    device already showed all that weighed in a decision, but nothing said how to read it, and what a word changed was
    gone once it was taken. **Two readings, the same in Python and in a page.** *Why*: the class it nearly was, how far
    ahead of it, how much each name spoke for or against, and what it would have decided had that name read as usual, so
    which names the decision hung on. *Changed*: the moment a word was about, weighed just before it and just after,
    name by name. Both are of the sums it decides by, in whole numbers, so neither is an estimate. **A watcher lends the
    room** for what a word changed (`n3_device_watch_word`): two weighings are more than a device should give unasked,
    and one nobody watches does nothing more. Watched or not, it decides and learns the same, bit for bit. **What it
    gives.** In `not-a-threat`'s page the bars live as the ball comes: a new fly jumps by one giant fibre; one taught
    that a side is a friend feels that fibre as before, and the cells that see the ball grow on that side hold it back.
    No device computes the readings, it only gives the numbers. **It says nothing of time**: a record is one tick, so
    what came first, which word taught a weight and what order the reader felt are open. With hundreds of names the sums
    are as exact and say little. **It costs** 8 bytes of block a feedback source (4 in a page), 16 in the guide's two
    devices. Tested: `test_seen_why.py`; the room lent and taken back, in C; 400 weighings read alike in Python and
    JavaScript, and three pages of 600 ticks. The ESP32-S3's and the micro:bit's firmware build, on a board not yet run.
    No rule changes, and no vector. serial-experiments: every recorded result stands, since nothing there is decided or
    learnt otherwise. `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its own image.
    `arithmetic.md` 16m; `deployment.md`, "The names of what is inside" and "What a page serves".
111. **A reward for an output that decides** (28 Dec 2026, for 0.5, experimental). Until now only an output that acts
    could learn from a good or a bad (100, 109); one that chooses among classes learnt from presses alone, so somebody
    had to say which class was right. Now a project may state a reward for it: each choice is judged by all that was
    felt in the time after it, and each class learns what it is worth at a moment like that one. **What is always
    there takes almost none of a lesson**: a weight moves by how far its feature is from its usual at the moments of
    choosing, which n³ finds itself. That decided more than the way of learning: 4.0 mistakes in ten without it, 0.1
    with (fewer is better). **A person still counts**, and as much as the project states (`feedback.worth`, in units
    of reward): what they said is kept beside what was felt, so *why* tells the two apart, and `taught` says what the
    last reward changed, name by name. The firmware says when a choice was not what was done (`n3_device_done`), and
    what another would have brought where it came to know (`n3_device_would`). **What it gives**, in numbers of 28
    Dec. Outside n³, in a made-up world on a fly's own cells' readings, 12 lives, mistakes in the last ten balls: 0.2,
    and 0.0 after the side that hits is swapped, against 3.8 and 5.2 never learning; told nothing of what staying
    would have brought, 2.0 after the swap; four choices, 2.5 against 6.1. On n³ itself, tic tac toe with no teacher,
    15,000 games, nine lives: 89.8 % of the positions keep their worth (87.9 to 92.1; more is better; 58.7 never
    learning). **The bar set beforehand was 90, and it was missed by 0.2**, less than the average's own error of 0.4;
    the same rule outside n³ gives 90.2 on the same nine. Nothing was tuned to pass it. **Changed while it was
    built:** a word pushed down only the rival nearest it, so with three classes or more it led by half of what was
    stated; now it brings every other down to it. **Considered and not taken:** calling the choice wrong when a bad
    follows (it does not relearn after the swap); n³'s critic, which judges which way a value erred, not which class;
    a trace of worth from one choice to the next, no better on either task. **Refused:** the reward of a reader that
    is natural, rebased, has a confirm step or one class. **It costs** 8 bytes of block an output on a 64-bit host,
    reward or not, and with one, per feature 20 bytes and 4 a class. With no reward stated every bit is as it was, and
    no other vector changes. Tested: `test_worth.c`, `test_device_reward.c`, `test_outcome.py`; a new set,
    `device_outcome_v1`, in C, Python, WebAssembly and Rust; the C against a second model in Python over 120,000
    random steps, every weight alike at each. The C tests pass on the ESP32-S3 (29 Dec).
    Not tried: a real sensor. Left alone it recovers slowly from having learnt to avoid what became harmless.
    serial-experiments, job by job: `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its
    own image and its reward is of an output that acts; series 09's and 10's other recorded results unaffected, their
    rewards are of outputs that act and the critic did not change; series 03, 07 and 12, whose outputs decide,
    unaffected, none states a reward; series 10's probe `reward_decides` is what this rests on, and its record holds
    the rule as it is here. Nothing is to be read again. `arithmetic.md` 16h, 16i, 16m and 16n; `bundle.md` 19;
    `deployment.md`, "Keys".
112. **A person's words share, where a reward judges the output** (28 Dec 2026, for 0.5, experimental; changes 111's
    rule for words). By that rule each word brought what was said to its source's whole worth by itself. So of two
    things that look much alike, named in turns, each word undid the one before, and neither was learnt. Now a word
    corrects a mistake, and what the output does right needs none; one about something new counts in full; one that
    goes against what was said there shares with those before it, and always turns the answer unless its source is
    worth less than what stands against it; none counts for more than its source is worth. **What it gives** on n³
    itself, a fly's own cells taught by words that slow things are harmless and fast ones are not, where it also feels
    its meal and the hits, 36 lives, right in % (more is better): slow and fast 80 and 86 after about 11 words,
    against 46 and 57 after 30; said once what followed was judged, 95 and 81 after 5, against 49 and 57. A friend who
    hits is let near in all, as before. **The bar set beforehand**, within 5 points of the 97 and 84 found outside n³,
    is met by the second and missed by slow in the first: a word said before the judgement corrects the same mistake
    as the judgement will, and both count. **Found while it was built:** with three classes or more, and what is felt
    changing under the words, all the classes sank together without end; no decision shows it, but the weights reach
    their bounds. The mean is now taken off at each word, which changes no difference. **Considered and not taken:**
    16e's rule beside a reward, better by words alone (88 % against 72, outside n³), but a friend who hits is let near
    in 25 %; sharing with every word heard, since a fly taught much makes no new friend; and no limit at the source's
    worth, since a word worth half a hit is then obeyed for good. **It costs** no memory: the count was there and was
    not used. No format, call or key changes, but a device that kept words by 111's rule goes on from them by this
    one. With no reward stated every bit is as it was; of the vectors `device_outcome_v1` alone changes. Tested:
    `test_worth.c`, each part of the rule taken out and seen to fail; the C against a second model in Python over
    120,000 random steps, every number alike. On a board: the C tests pass on the ESP32-S3 (29 Dec).
    serial-experiments, job by job: `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its
    own image and its outputs act; series 09's and 10's other results unaffected, their outputs act; series 03, 07 and
    12 unaffected, none states a reward; series 10's probe `reward_decides` holds 111's rule and stays as its record:
    its friend's words, read again by this rule, give the same (a word worth half a hit obeyed in 60 to 62 %, one
    worth more in all), and its other numbers had no words. The new one is its probe `word_shares`. Outside it,
    `not-a-threat`'s lesson table is to be measured again. `arithmetic.md` 16n; `deployment.md`, "Keys".
113. **Names that say what a thing is, before the package is published** (28 Dec 2026, for 0.5). A package's names are
    costly to change once others use them, so the ones that misled are changed now, with no old name kept. **A node is a
    view.** "Node" came from the first design, a network of small learners; since decision 42 it neither learns nor wires
    itself: it is one fixed way of seeing an input. "Intake" was weighed for it and stays with what makes a view, so the
    file reads as its other tables do, the thing and then the key that names what makes it: `[[views]]` has `intake` and
    `intake_args` (were `type` and `args`), as `[[outputs]]` has `reader` and `[[rewards]]` has `critic`. In C, Python, Rust and the page every `node`
    becomes `view`; the header's node type, which also said "device" and "reader", is the **sender type**. **How a reader
    learns** is `examples` or `steps` (were `natural` and `corrections`, though both learn from corrections): it keeps what
    each press showed, or moves what is there. **Outcome** is the rule of 16n everywhere, and a word's weight is
    `feedback.weight`; "worth" had meant both, and health's score, which keeps it. `n3e.v1` has `Reader` and `IntakeBuild`
    (were `ReaderV1` and `Build`): the module already says which version it is. **The tick is a device's.** `tick_ms` and
    `worst_tick_ms` move from `[board]` to `[[devices]]`, as 16d always had it, and the table `[board]` is gone. Devices of
    one project may now tick at different lengths, and what is counted for an input or an output is counted in the ticks of
    its device; a listener already judged a far sender by the period on its card. `build.features` of a view on a device of
    another tick is refused, since no one row a tick is right. **Decision 74 changes in one point:** a key n³ no longer
    reads is left alone in silence, with no warning, as any key of the project's. A file that still states `[[nodes]]` or
    `[board]` is refused all the same, by what it then lacks (a reader that hears no view; `devices.<name>.tick_ms`). One is not: `args` left in a `[[views]]` whose `intake` is
    right says nothing, and an intake that has defaults builds on them, so it is to be looked for when a project moves.
    **What it costs:** no byte of a bundle, message or snapshot changes: every vector is the same bit for bit under its new
    name, and the C compiles to the same machine code. A project changes its `n3.toml` and its imports when it moves its
    pin. serial-experiments, job by job: `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its
    own image; every recorded result unaffected, no rule changes; each series keeps its pin, and one that moves it changes
    names only. Decisions up to 112 and the experiments' records keep the words they were written in.
    `deployment.md`, "Keys"; `protocol.md`, 2; `arithmetic.md`, 16e, 16f and 16n.
114. **A starting readout counts as a lesson only for the inputs it uses** (28 Dec 2026, for 0.5, experimental; changes
    104). By 104 it counted for all of them, so where a person told something new the first word shared with an idea
    that said nothing of it, and only just turned the answer: the next touch, never quite the same, was answered as
    before. An input whose weights in the starting readout are all 0 now has one lesson fewer, and a lesson moves each
    input by one over its own number. The bias is always counted: 0 there puts the border at the usual. **What it
    gives**, right in % (more is better), on lives used for nothing else. `raised-by-you`'s creature, whose reflexes
    use two inputs, 12 to 24 lives: right at the next touch after one word, 15 and 100; after its lessons, what it was
    born with included, 87.1 and 98.6, in 2.2 words and 1.7 (fewer is better); just after a person's one wrong word 56
    and 69, mended by 1.7 words and 1.2. The guide's fan, whose idea uses every input, 48 lives: 97.4 both. An empty
    start: the same rule, bit for bit, over a long life, a drifting world, light-habit's light and held's motion.
    **Considered and not taken**, each measured. A lead for every lesson (the answer turned, and then some): of a
    quarter of the target, it undoes 103 in a long life (89.4 against 98.4 after 3,000 moments, with 345 corrections
    against 112); of 1/n of it, the creature is as well served, but the guide's fan loses 1.6 points with an idea and
    9.6 from nothing, since there every lesson is about one border and a lead carries it past. A step that follows how
    the corrections agree or contradict each other: it loses 1.7 points on the fan. A count of lessons kept for every
    input: it loses 1.9 there. A whole matrix of which inputs were taught together: level on the fan, 3.2 points
    behind in a drifting world with a person who slips, and it grows with the square of the inputs. **What none
    mends:** the fan taught from nothing, 16 of 48 lives below 80 %, which takes examples or an idea. **It costs** no
    memory, key or number to choose. No format or call changes; a snapshot goes on by the new rule. An idea that gives
    a weight of 0 to an input to say "this does not matter" is now read as saying nothing of it, which is what it can
    say. 16n's words beside a reward start from no idea of the person's and do not change. Tested: `test_reader.py`;
    of the vectors `device_label_v1` alone changes: its idea leaves out how much each light jitters, so the set holds the
    rule. On a board: the C tests pass on the ESP32-S3 (29 Dec). serial-experiments, job by job: `long-life` (09, on
    the server, pinned to `38bf7c7`) unaffected, it runs from its own image and its reader acts, as do those of 09,
    10, 12 and 13; 03 and 07 start empty: unaffected; 05's readers, and 06's `corrections10` and `corrections100`,
    start from the youth fit in a float copy of 16e: they stand for the rule they ran, and are read again before they
    are used for this one. Nothing else is to be read again there. Outside it, `raised-by-you`'s measured table is to
    be measured again. `arithmetic.md` 16e; `deployment.md`, "Examples or steps".
115. **n³ holds no demonstration** (28 Dec 2026, for 0.5; the maintainer's choice). `tools/demo.py`, a simulated board
    lived twice with and without health, and the page that replayed it are gone: `n3 new` starts a project,
    `docs/guide.md` makes one step by step, `n3 try` plays one, and the projects outside n³ show it on real sensors.
    The project files beside it were never only the demonstration's: the device's golden vectors are built from them,
    and the tests build them too. They stay, as `tools/vector_projects/`, named for that. What decisions before this
    one measured on the demo stands, and is run again from their commits. No rule, bundle, call or key changes: every
    vector is the same but for the words of its manifest. serial-experiments: unaffected, no job reads either.
116. **Of more choices than a reward's window can hold, the older are judged** (29 Dec 2026, for 0.5, experimental;
    changes 111). A reader holds 8 open moments, and a ninth dropped the oldest. So with more than 8 choices inside
    one window none ever reached its end: nothing was judged, nothing learnt, and nothing said so, while 16n promised
    it would only be slower. Now a ninth takes the place of the one before the newest. **What it gives**, in a made-up
    world of two situations told only by a reward, right in % over the last 100 of 600 choices (more is better, 50 is
    chance), 12 lives. Twelve choices in a window: 100 where the reward comes at the window's end, 99.8 where it comes
    at any time in it; thirty: 85 and 78. The rule before, on 6 of them: 48 to 55, none judged. **Considered and not
    taken**, each measured. Judging the oldest early, when the ninth comes: better where a project states a window
    much longer than its reward takes (100 against 78, twelve choices), worse where the reward comes late (78 against
    100), since a choice is then judged by what others brought. Room for 64 moments: level with twelve choices, better
    with thirty in one of the two (94 against 85, and 79 against 78), for eight times the memory. **It costs**
    nothing: no memory, key, call or format. Up to 8 choices in a window every bit is as it was, and no vector
    changes. Tested: `test_outcome.c`, `test_outcome.py`, both seen to fail before.
    On a board: the C tests pass on the ESP32-S3 (29 Dec).
    serial-experiments, job by job: `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its
    own image and its reward is of an output that acts; the other results of 09 and 10 unaffected, theirs act too; 03,
    07 and 12 unaffected, none states a reward; 10's probes `reward_decides` and `word_shares` hold their own copy of
    the rule and stay as its record. Outside it, `not-a-threat` unaffected: a jump keeps its fly away 2 of the
    window's 3 seconds. `arithmetic.md` 16n; `deployment.md`, "Keys".
117. **What the novelty alarm cannot tell is written, and its rule stays** (29 Dec 2026, for 0.5). Checked on real
    recordings, a scene taken out of a view's experience and then met. Motion, views of 8 units: 4 of 5 new faces
    noticed on their own axis, on what rounding leaves, since ten directions hold all of 8 units. Light, views of 8
    and 1 units: none of 3 scenes, after 33,000 to 66,000 ticks to calibrate; one that stayed 1,221 ticks gave the
    alarm 2 values. **Tried and not taken:** as many directions as hold 90 % or 70 % of the spread, with levels fitted
    on the recording, and a value every 20 silent ticks too. On the light at most 2 of the 3 are noticed; on the
    motion no more than now, and with 90 % false alarms go from 9 to 14 (fewer is better). A level between two known
    ones is told by none of the scores tried, reading by reading. Few scenes, one light sensor and one accelerometer,
    no camera. Nothing in n³ acts on this alarm, and it is meant for a sensor gone wrong, not for a world that changed
    (architecture, 5.3); knowing that a situation is new is a question of its own. No rule, format or vector changes.
    serial-experiments: unaffected, no rule changes; 07's `notice`, one alarm in 24 sessions, agrees. `arithmetic.md`
    12; `defaults.md`; architecture, 5.3.
118. **The Rust crate has all that is stable** (29 Dec 2026, for 0.5; the maintainer's: what is published is published
    whole). Until now a wrapper came when a firmware of ours needed it. Someone who installs the crate cannot add one,
    and what was missing was not marginal: a reset; the messages a device sends, so that in Rust it heard others and
    could not answer; where a bundle or a snapshot was refused; the readings of a tick and what each view and reader
    did, with the error of one refused. The crate also said the rest was in `n3e::sys`, while nothing gave the device
    those calls take. **Now** the safe face has every call and every field of a tick marked `@stable` in `n3.h`, and a
    test reads the header and names what is missing. An experimental call gets a wrapper when a firmware asks for it or
    when it becomes stable, since it may still change; until then `Device::as_ptr` reaches it through `n3e::sys`.
    `Device::open`, `needs` and `load` refuse with a `Refusal`, which `?` turns into the `Error` it holds. Mended on the
    way: `Device::frame` took a closure and trusted its caller to keep it alive; the device now borrows it, so the
    compiler does. No rule, format, C or vector changes. Tested: the new parts against `device_v1`, whose set records
    them. serial-experiments: unaffected, no job uses the crate. held and raised-by-you build on it unchanged.
119. **A refit that acts rounds each weight once** (30 Dec 2026, a fix; the maintainer's go). The refit of a reader that acts (16l)
    rounded every term of a weight's sum as it was solved back, in units of the weight itself, so its error grew with the
    reader's width. A teacher that is a straight line over what the reader hears, how far off it is read (less is better), before
    and after: 0.19 % and 0.07 % at 32 features, 1.3 % and 0.22 % at 144, 1.8 % and 0.25 % at 256. **Now** the sum is kept whole, in
    two parts, and rounded once; it costs nothing more. Nothing in a bundle, a key, a call or a snapshot's format changes: a snapshot
    from before is taken as it was, and its readout is solved anew at its next refit.
    **Considered and not taken.** The same in the factorisation and the forward pass: no gain. More bits for the weights: the
    readout's unit is not what errs. The reader of examples, whose solve has the same loop: its weights are in a much finer unit,
    and it moves its logits by 3,332 on a target of 4,194,304 at 128 features, so it stays bit for bit as it is.
    Tested: `test_acting_widest.py`, which failed on the old solve. Vectors: `act_v1` and `device_act_v1` change (in `act_v1`, 140 of 640
    values, by 3 at most where they span some 700); no other set does.
    serial-experiments, job by job: `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its own image.
    Every other result with a reader that acts (06, 09, 12, 13, the creatures and the walkers of 10) stands as read, on the n³ it
    names: a refit differs by what is said above for its width, which could only help the widest of them, `wide` of 10 (344
    features, on a scratch copy), read against readers of 206. None repeats to the tick on this rule. `arithmetic.md` 16l.
120. **The pairs of a reader that acts are kept in 32 bits** (30 Dec 2026, for the
    release after 0.5; the maintainer's go, from asking whether a part can hear more than 256 features). A reader that acts
    keeps a sum for every pair of its features, so its table grows with their square, and at 256 it is nearly all it keeps.
    **The rule**: G in int32, in a unit of 2^E that its count gives (E = 0 to 8,000 rows, then one more each time the rows
    double), each product rounded into it by an offset that walks evenly over the unit. Up to 8,000 rows it is the exact sum,
    bit for bit what it was. **And the refit works in place**: L is written over A, both int32, for this reader and for the one
    that learns from examples; every output is the same bit for bit. **What it gives**, in KB for an output (less is better),
    before and after: at 144 features 87 and 45 kept, 132 and 48 of scratch for a refit; at 256, 269 and 137 kept, 407 and 142 of
    scratch; the guide's first device, whose reader learns from examples, needs 80 bytes less. A snapshot shrinks as the rows do. **Its price**: past 8,000 rows a pair's mean is
    no longer exact. On three walkers' lives, 344 features, 18,600 to 20,300 rows, and the same told four times over, the worst
    pair's mean is off by 0.04 in x's units squared at most, where the ridge is 4.1, and the reader leaves the same share of the
    commands on a new walk to four decimals (0.048, 0.017, 0.172; less is better; both solved in floats; `one_from_many`, serial-experiments 10). On this runtime, three of those walkers' whole lives are the
    same to the last digit until a teaching passes 8,000 rows, on day 5, and then walk alike: 0.96 of the course healthy before
    and after, 0.69 and 0.70 with a knee stuck (more is better).
    **Considered and not taken.** Rounding each product to the nearest: it errs the same way on every row of a movement that
    repeats, by up to 2.6 in x's units squared on made-up rows, where the ridge is 4.1, and worse as the unit grows. Fewer bits:
    gathered row by row in 24, the same readers leave 1.22, 0.03 and 0.46, and in 16 more than twice the commands' own
    variance. One table for outputs that hear the same: it would halve a two-motor device's again, and needs a project to say
    that they are taught together; it stays open. More than 256 features: decision 121.
    The reader of examples keeps its own
    statistics in int64 (at most 128 features). Nothing in a bundle, key or call changes; a snapshot of a device with an output
    that acts changes its bytes in place (decision 19), so one from before is refused and the device starts as its bundle gives it.
    Tested: `test_acting.c` (the largest products at every unit to the last row, one far below the unit, the bounds on a
    snapshot's), `test_acting_rows.py`. Vectors: those whose snapshots hold rows change in their snapshots alone.
    serial-experiments, job by job: `long-life` (09, on the server, pinned to `38bf7c7`) unaffected, it runs from its own image.
    Every other result with a reader that acts whose teaching has up to 8,000 rows is unaffected, bit for bit: the robots of 06,
    09 and 13 (three days of 2,487), `once` and `added` of 12 (one such day), the creatures of 10 (3,000). The walkers of 10
    that teach a fresh device every night with all they kept pass 8,000 after some five days (`legs`' nights, `latest_walker`,
    `many_readers`, `as_good_as_one`): they stand as read, on the n³ they name, but the refits would differ in the last bits, so
    a life run again on this rule does not repeat to the tick. `arithmetic.md` 16l and 16i.
121. **A reader that acts hears 512 features** (30 Dec 2026, for the release after 0.5; the maintainer's go). The limit, 256
    until now, was where the table grew too large and not where the arithmetic ended: at 512 every product of 16l is below 2^63 (the
    largest, the bias's share of a step, 1.26 × 2^62), and at 1,024 that one is not. With the pairs in 32 bits (decision 120) a
    reader of 512 keeps 536 KB and refits in as much again, 22 million multiply-adds: more than a small board has, so it is a
    computer's, and `n3_device_needs` says so for each project. A reader with a reward (16n) keeps its own limit of 256. The refit's
    rounding (decision 119) is what lets so wide a reader learn: a straight-line teacher is read 0.34 % off at 512, 3.3 % without it.
    **What it gave a body** (`stand_in` and `hearing` of serial-experiments 10): 66 lives of a walker ran on this rule, with no
    refusal and no stop. The arm that needs the limit, a reader of all 344 features, walked 0.83 of the course healthy, against 0.91
    for the same body with some 200 picked by hand and 0.93 for readers that chose 32 for themselves (more is better; six bodies,
    not told apart). So 512 is room for a project that needs it, not a gain shown.
    Tested: `test_acting_widest.py`, in the sanitised build too: a whole step from the largest readout there can be reads its target,
    a teacher of every feature is learnt within half a percent, and 513 features do not open. No vector changes. serial-experiments:
    unaffected, no recorded job asked for more than 256 on n³ as published (`wide` of 10 ran on a scratch copy). `arithmetic.md` 16l.
