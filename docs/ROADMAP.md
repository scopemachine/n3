# n³ roadmap

One page: what v0 is for, what is being done, what waits. History and results: `docs/N3_Beyond.md` (the notebook);
why things are as they are: `docs/decisions.md`; the rules themselves: `spec/`.

## v0 is ready when it carries the light-habit project

One board, an ESP32-S3: a photoresistor, two LEDs, two buttons, viewed over USB; no radio. Each LED is switched on or
off on its own, from the light alone (time of day later), and a press of its button is a correction the board learns
from by itself. Anything else moves only when a project needs it.

## Now

1. **A node type for a scalar time series** (the photoresistor): a window of readings into a tiny core trained on the
   PC from recorded light; its own head (light situations); send on change, alarms, the stuck check, canaries as for
   any node. Its alarm is derived from a reaction time (`n3/derive.py`), not the fitted window and hold: light changes
   slowly, and on slow scenes the fitted alarm never recovers (20 of 20 runs; serial-experiments
   `mogo-wont-socialize`, held-out). Split by decision 23: n³ adds the node type, the layer kinds it needs and the
   checks; light-habit designs, trains and states its light node (`deployment.md`, planned sections).
2. **A resolver per LED that learns from the buttons**: "on when dark" until the first press, then its readout refit on
   the board from the corrections (the contextual bandit of the notebook, section 7). How it learns, when a press only
   says "wrong", is settled in simulation first: serial-experiments `lift-your-skinny-fingers` (four candidate
   learners, simulated users, the soak's day of light).
3. **The FreeRTOS port layer**: pacemaker, watchdog, missed ticks, ownership check (notebook, 9.1). **Started, 21
   Nov 2026:** `c/port/n3_port` (deadlines, missed ticks, ownership; host-tested) and `c/port/n3_freertos` (the
   pacemaker task's calls, the clock, the watchdog through ESP-IDF hooks); the soak runs on it with the 23-hour
   soak's worst ticks. Next: the radio queue and the maintenance task when a project needs them.
4. **The photoresistor's extremes and the desk lamp's flicker**, recorded per tick (night, lamp, covered, torch): the
   training data for 1. **The stuck check needs a floor:** in the soak's night the photoresistor read a constant 0 for
   326 minutes, in runs of up to 40, so the present rule (identical readings for 20 ticks, `spec/defaults.md`) would
   flag it about 5.4 hours a night (serial-experiments `lift-your-skinny-fingers`). **Done, 21 Nov 2026:** the rule takes
   a stuck time and a rest range from the deployment (`arithmetic.md` 12b, `deployment.md`; decision 21); light-habit
   states 300 s and readings 0 to 5, and the recordings check the floor.
5. **Live view and recording over USB.**

A walking skeleton first (a thin version of 1 to 3, end to end on the board) is an option; to decide when the work
starts.

## Done since the scope was set

**The soak on the board** (19-20 Nov 2026, 23 hours, `tools/soak_report.py out/hw/soak_1.log`): 1.65 million ticks
on two cores, no error, no missed tick, no reset. Worst ticks 75.6 ms for the golden stream (the whole canary check
each time) and 27.5 ms for the long-lived node (canary budget 1), both set in the first hour and never exceeded, through
32.8-37.8 °C inside the chip; free stack and heap did not creep; the trace id wrapped 12 times without error. Its light
log is the day of light of serial-experiments `lift-your-skinny-fingers`.

## Parked

| Item | Moves when |
| --- | --- |
| Peers in fast-changing scenes (fix 3, time alignment) | a project has redundant peers in fast scenes |
| False-alarm budget (k sd from the calibration values) | false alarms matter in a project |
| The cross-modal miss | a project pairs two modalities |
| Long simulation mode | a network project; the board soak covers long runs meanwhile |
| Radio: ESP-NOW tests, entrainment, device-level liveness, tiers | a second board |
| Security and the final wire format | anything travels over the air |
| ESP-NN, Zephyr, heterogeneous cores, the redundant sound pair | a project needs the speed, the vendor or the diversity |
| MQTT export, the change gate | a gateway; energy measured on boards |
| RL beyond the bandit; the JEPA experiments | after the bandit works on the board |
| The vehicle and server-watcher scenarios | after the time-series node exists |

## Approvals needed

The micro:bit toolchain, simulation platforms for RL, downloading ESP-IDF components (ESP-NN), any work in the
experiments folder.
