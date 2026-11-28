# n³ roadmap

One page: what v0 is for, what is being done, what waits. The direction: `docs/architecture.md`; why things are as
they are: `docs/decisions.md`; the rules themselves: `spec/`.

## v0 is ready when the architecture works on a board

The direction is `docs/architecture.md` (decisions 24 to 29). v0 is ready when a board runs nodes with encoders of
more than one kind behind a declared port, read by a reader that rebases what they send and learns from corrections,
relating to each other instead of being averaged as clones, and a colony that adds and removes nodes by structured
novelty through the shadow and the canaries. light-habit's board (an ESP32-S3, a photoresistor, two LEDs, two
buttons) is the first test bed, for a node alone. A second board, with a camera or a second sensor, is the test bed
for relations and membership.

Every item below passes decision 29's test: it makes a node more flexible alone or the network more of a whole, it
runs on a device or ends on real data, it is new or a step something new needs, and it is measured as a device would
read it.

## Now

1. **The encoder interface** (Architecture 3.2, 7.1): a core section that names its kind and declares its port.
   Conv moves behind it with `node_v1` unchanged bit for bit. The head becomes an optional readout on a declared
   port. Spec and Python first, then C.
2. **Encoder kinds that need no training** (3.2, 7.2): the leaky bank first (the light probe of 21 Nov 2026 covers
   both of the light's time scales with 40 bytes), then random features. Conv stays as it is.
3. **The reader** (3.5, 5, 7.3): rebasing of each sender's units by running statistics, and a readout learnt from
   corrections on its mistakes (the reader per LED learns from presses this way). A newcomer gets weights of its
   own, learnt the same way.
4. **Relations and the self predictor** (3.3-3.4, 7.4): peer deviation and cross-modal distance re-expressed as
   relations, their vectors unchanged; the delay; the surprise byte in the ports message; send on self error, with
   today's rule as its zero-order case. Integer LMS, bounded per tick; first measure: fixed-point stability over
   months of a recorded stream.
5. **Membership** (4, 7.5): structured novelty per node, one structural step a night, through the shadow and the
   canaries. Its scope and the action on a failing node wait for serial-experiments `diagnosis`; new nodes for new
   things wait for `budding`.
6. **The network** (5, 7.6): links drawn at random and kept; where the reader sits (one reader of every code, or
   each device reading its own nodes and the devices voting) waits for `diagnosis`.

On the board, in parallel, as each step lands: light-habit's leaky-bank light node and a reader per LED learning
from presses, end to end, logged over USB. Live use of the board, with real presses.

**Kept from before:** the FreeRTOS port layer (done: pacemaker, watchdog, missed ticks, ownership; next the radio
queue when a second board needs it); the stuck rule with a stuck time and a rest range (done); the recordings
(light-habit `docs/data.md`); live view and recording over USB.

## Done since the scope was set

**The soak on the board** (19-20 Nov 2026, 23 hours, `tools/soak_report.py out/hw/soak_1.log`): 1.65 million ticks
on two cores, no error, no missed tick, no reset. Worst ticks 75.6 ms for the golden stream (the whole canary check
each time) and 27.5 ms for the long-lived node (canary budget 1), both set in the first hour and never exceeded, through
32.8-37.8 °C inside the chip; free stack and heap did not creep; the trace id wrapped 12 times without error. Its light
log is the day of light of serial-experiments `lift-your-skinny-fingers`.

## Parked

| Item | Moves when |
| --- | --- |
| Encoders that learn on the device; units grown inside a node | serial-experiments `budding`, `gate` or `transfer` show that changing a published encoder pays on a device |
| Nodes that divide across devices | membership works on two boards, and `budding` decides how something new is learnt |
| Training a conv core from scratch on the host | an experiment needs a conv encoder that no existing core gives |
| Peers in fast-changing scenes (time alignment) | relations with a delay (Now 4) may subsume it; re-check then |
| False-alarm budget (k sd from the calibration values) | false alarms matter on a board |
| The cross-modal miss | re-measured as a relation once Now 4 lands |
| Radio: ESP-NOW tests, entrainment, device-level liveness, tiers | a second board (the relations test bed) |
| Security and the final wire format | anything travels over the air |
| ESP-NN, Zephyr | a project needs the speed or the vendor |
| MQTT export, the change gate | a gateway; energy measured on boards |
| RL beyond the bandit | after the reader learns from corrections on the board |
| The vehicle and server-watcher scenarios | after relations with a delay exist |

## Approvals needed

Downloading data for `like-antennas-from-heaven`'s real-video stage, downloading ESP-IDF components (ESP-NN), a camera or
second board, any work in the experiments folder.
