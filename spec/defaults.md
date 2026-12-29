# n³ defaults and where they come from

Every default carries its source and the pipeline it was fitted on. **float**: measured in the experiments, on
float models with v0 messages; it is used as is and still has to be re-measured on the integer pipeline.
**int8**: fitted on, or by construction computed from, the integer pipeline of `arithmetic.md`.

| Parameter | Value | Source | Pipeline |
| --- | --- | --- | --- |
| Message format | int4 per port, no CRC, 138 bytes | E2, E2c | int8: accuracy re-measured (`out/accuracy_slice.md`), −0.4 to +0.8 points against float + v0 |
| Activation scale | maximum over the view's experience | milestone 2 (as good as the 99.99th percentile) | int8 |
| Calibration clip | 99.9th percentile | E2 | int8: fitted on the view's integer port values at export |
| Spread floor | 0.01 × median std | brief 3.4 | int8: same |
| A reader's spread floor | the view's median published spread | decision 94: serial-experiments series 12's probe `floor` (a unit quiet in the recordings took up a new move in 9 to 12 lessons, against never); a view's own table keeps the published spread, which its alarms need (`view_v1`) | int8 |
| Published calibration | per unit: mean in 1/16 code step, spread on a log scale (16 steps per octave); fragments of 118 units | design, 16 Nov 2026 (option A: per-unit spread published) | int8 |
| Send threshold θ | 0.85 | E2b part 1 | **float** |
| Heartbeat after | 20 silent ticks of any sender on the device; one heartbeat per device | E2b; one per device: design, 19 Nov 2026 | **float** |
| Liveness Φ | 3.32 (factor 1957 / 256), minimum history 10 | E2b part 2 | **float**; the device's running mean replaces E2b's last-100-gaps window and was not compared on E2b's links |
| Link grouping | half of the link's recently heard senders quiet (> 3 periods; suspected while the period is unknown), horizon 120 s | E2b addendum | **float** |
| Receiver pooling | mean over the senders present | E2b part 3, E6 | int8: the rule is exact in integers |
| Novelty | 10 directions | E3 follow-up | int8: basis fitted on integer-pipeline messages at export |
| Cross-modal projection | CCA, 10 dimensions, regularisation 1e-3 | E3 | int8: fitted on integer-pipeline messages at export |
| Alarm rule | window 20, 3 sd, hold 50, calibrate on 500 values (novelty: one value per ports message) | E3 (fixed in advance; E3's values were events) | parameters **float**; the usual level and threshold are int8 (calibrated on the device, or preset from integer-pipeline scores) |
| The ridge of a refit from examples | α = 0.1 of one standard deviation squared on the features, none on the bias (P = 104858 in `arithmetic.md` 16f's units); classes weigh evenly until a reset | serial-experiments 05 (every reader since `meaning`; `overnight`, `awake`, `reteach`); the integer refit probe | int8: the integer refit decides as the float ridge on 99.7-100 % of moments |
| A reader that acts: its ridge | α = 0.001 of one standard deviation squared on the features, none on the bias (P_A = 1049 in `arithmetic.md` 16l's units): it keeps the solve defined and shrinks nothing that varies (decision 77) | serial-experiments 06 (`route`'s controller, every acting arm since); decision 77: the road's new-road bar and series 09's pilot lives, 13 Dec 2026 (α = 1/4 was tried in decision 73 and not kept) | **int**: measured on n³'s runtime |
| The gate | open while every input's features have moved from the reference by more than 0.6 of its deviation on average; looked at every 2^(r − 3) ticks once the running statistics have run 2^r ticks; those statistics a leaky mean and square over about 2^r ticks | decision 40: `reroute`'s probe 2 (dim 0.97 to 1.41, every other day at most 0.37), looked at every 50 ticks over a window of a lap's codes (about 500 ticks) | **float**; the leaky statistics stand in for the simulation's window, which a device cannot hold, and are re-measured in n³ stage 1 step 3 |
| The gate's reference | the codes of the teaching's ticks; a copy's unit takes its own beside it from a look of 2^max(r − 2, 0) ticks, a quarter of the gate's window | decision 65: `clone` (bars 4 and 5), `ungated`, for a unit measuring itself; decision 76: series 09's copy grid, 14 Dec 2026, for reading on the teaching's scale (the look's length: a convention; four times longer, tried in serial-experiments series 12's probe `look` (decision 96), halved what the look's own error costs once taken but read a replaced sensor uncorrected four times as long, so the convention stays) | **float** for 65, **int** for 76: measured on n³'s runtime |
| A reward for an output that decides: the share a judged moment removes | 26/256 | a probe outside n³ on two games (28 Dec 2026): at tic tac toe with no teacher 90.6 % of the positions kept (more is better), against 88.7 at 13/256 and 87.8 at 77/256; in the fly's world 0.1 did better than 0.3 (before the rule had its last form) | **int**, outside n³'s runtime |
| The same: the usual | the middle value of the ticks it chooses on, 1/8 of an input's unit a tick (32 / 256) | the same probe: from 2/256 to 512/256 the results do not differ beyond chance; a running mean did not hold; it started at the first reading, and started far from the level at rest it learns worse | **int**, outside n³'s runtime |
| The same: what another class would have brought removes 128/256; 8 open moments; at most 1,023 units a moment | as stated | the first worked in the same probe and no other value was tried; 8 moments learnt as well as 64 with 12 choices in a window, and behind them with 30 (decision 116); the last is judgement, not measurement | **int**, outside n³'s runtime but for the 8, on it |
| A side's trace | keeps 230/256 of itself a tick (0.9) | `route`'s signed consequences (decision 39) | **float** |
| Stuck input | identical for `heartbeat_ticks` ticks; no rest range. A deployment sets its own stuck time and rest range per input | design, 18 Nov 2026; parameters 21 Nov 2026 (decision 21) | – |
| Release from quarantine (probation) | own peer-deviation level at or below its threshold for `hold` values in a row; decided above the view | design, 19 Nov 2026 | **float**, provisional |
| Reader succession | per task, the lowest sender id acts; steps back while a lower-id reader of its task was heard within 2 × heartbeat_ticks | design, 19 Nov 2026 | – |
| Quarantine | leave the blamed sender out, move to the level without it, restart the window | E7b (2 of 5 seeds) | **float**, provisional |
| View-card health byte | level × 32 / usual level | proposed with the spec | – |

Not re-measured yet on the integer pipeline: θ, the heartbeat count, Φ and link grouping, the alarm parameters'
false-alarm and delay figures. The golden vectors use a shorter alarm rule (window 20,
hold 10, calibrate 100) to keep the stream small; that is a test setting, not a default.

## What each default depends on

Added 19 Nov 2026. The values above were fitted on two datasets (MNIST digits, FSDD
spoken digits), one simulated scenario and, since 19 Nov 2026, one board (ESP32-S3). Before a value is trusted in
another domain or on other hardware, it should be known what it depends on. Four kinds:

- **exact**: holds by construction (arithmetic or logic); nothing to fit;
- **self-scaling**: relative to the view's own data or rhythm, fitted on the device or at export; only its factor
  was chosen on our data;
- **derived**: should follow from what a deployment states (its tolerated delays and false alarms, its board);
  today it is a fixed number;
- **per front**: fitted with the front on the host, for each front.

| Parameter | Kind | Depends on | How it should be set |
| --- | --- | --- | --- |
| Message format (int4, 138 bytes) | per front | the front's width (252 units, image front) | follows from the front; the frame limit (250 bytes) from the radio |
| Activation scale, calibration clip, spread floor | self-scaling | the view's experience | at export, as now |
| Published calibration | exact | – | – |
| Send threshold θ | derived | sensor noise against the size of a real change; the radio budget; who hears the view | 0 on a deployment of one device, whose messages never leave it (decision 55), and for a view that a reader of another device hears, since a beat heard through θ was lost (decision 88); elsewhere from a send budget (messages per scene or per second), checked during calibration on site |
| Tick length (100 ms) | derived | the board and the front: worst-case tick time; the application's reaction time | at least the measured worst-case tick on the target, with margin (ESP32-S3, portable kernels: 14 ms median; the worst tick is to be measured) |
| Heartbeat after | derived | the tick length; how fast a dead sender must be noticed | heartbeat period ≈ tolerated detection delay ÷ 7.6 (Φ × ln 10); stated in seconds, converted to ticks per device |
| Liveness Φ | self-scaling | the radio's gap distribution (E2b's links) | relative to each sender's own mean gap, never within the quiet limit (3 heartbeat periods, `arithmetic.md` 15); Φ itself re-measured on real links |
| Link grouping (half quiet, > 3 periods, 120 s) | self-scaling | heartbeat period; number of senders per link | relative already; the horizon should follow the heartbeat period |
| Receiver pooling | exact | – | – |
| Novelty directions, CCA dimensions (10) | per front | the message's effective dimension; the modality pair | at export, by explained variance, not a fixed count; for novelty on views of 8 units, 70 % and 90 % of it were tried and did no better (decision 117) |
| Alarm rule (window, k sd, hold, calibrate) | derived | the event rate (values per second); how fast faults develop; the cost of a false alarm | window and hold from the reaction time and the measured event rate (below); the usual level and threshold stay self-scaling (calibrated on site); k sd from a false-alarm budget (not yet specified) |
| Stuck input (identical for stuck ticks, outside the rest range) | derived | the sensor's noise and resolution; where it rests (a photoresistor in the dark) | from the deployment: `inputs.stuck_after_s` and `inputs.rest` (`deployment.md`, `derive.stuck_for_input`); unset, identical for heartbeat_ticks with no rest range, a safe test only where the sensor has noise at every level |
| Release from quarantine, quarantine | exact (rule) | the alarm rule's parameters | follows the alarm rule |
| Reader succession | exact | – | – |
| The gate (0.6, its period) | self-scaling | the reference's deviation, the window the project states (`outputs.rebase_s`) | the bar relative to the reference already; its window and period from `rebase_s`; the bar re-measured on a second world |
| View-card health byte | self-scaling | the usual level | – |
| A device's block | derived | the bundle (its parts, readers, classes, features) | `n3_device_needs`, checked against `devices.bytes`; n³'s caps fixed (`deployment.md`, A device's block) |

## Deriving settings

Added 19 Nov 2026. A deployment states what it needs; the settings follow, computed where the bundle or a
calibration update is made (host or fog view: `python/n3e/derive.py`). The device keeps counting ticks and values.

**What a deployment states:**
- its **reaction time** R: how long a sustained fault, or a recovery, may take to be confirmed (seconds);
- its **detection delay for a dead sender** (seconds);
- its board's **worst-case tick**, measured with its bundles (the `bench` firmware), and its own reaction needs.

**What is measured on site, during calibration:** each score's **event rate** r, values per second (novelty and peer
deviation take a value per ports message of the view; cross-modal distance per message of its partner).

**The rules:**

| Setting | Rule |
| --- | --- |
| Tick length | at least the worst-case tick, with a margin (`arithmetic.md` 16d) |
| Heartbeat period | detection delay for a dead sender ÷ 7.6 (Φ × ln 10), and not below what the radio budget allows; heartbeat ticks = period ÷ tick length. A dead sender is then suspected after at most the stated delay, and never before 3 periods (`arithmetic.md` 15) |
| Alarm window W and hold H | budget = ⌊r × R⌋ values. When budget ≥ W₀ + H₀ (the fitted rule, 20 + 50 by default), keep W₀ and H₀. Otherwise W = max(4, W₀ × budget / (W₀ + H₀)) and H = max(2, budget − W), integer division. When 4 + 2 > budget, R cannot be met at this event rate: the tool reports the reaction it can give, (W + H) / r, and the deployment chooses (a longer R, or more events: a lower θ) |

The floors (W ≥ 4, H ≥ 2) are judgement, not measurement: below them a level is no evidence. A shorter window and
hold also raise the false alarms; a false-alarm budget per day (k sd chosen by replaying the calibration values) is
the next rule to specify.

**Deriving representation and learning settings (open).** Per decision 53, what follows is derived from stated needs
plus measured quantities, not stated per behaviour. Of the formulas below only a leaky bank's memory is implemented
(`n3/intakes/leaky_bank` told no time constants gets the capped ones); a project still states the sampler function
explicitly, and the builder substitutes no other default (`deployment.md`, Rules). The table states the intended derivation; the job that settles it is serial-experiments 03
stage 2 (hand vs derived vs oracle on held out real light, read by presses, time wrong and flips in steady light).

| Setting | From | Proposed rule | Status |
| --- | --- | --- | --- |
| Front time constants and jitter count | `needs.reaction_s`, tick, device `bytes` | cover the reaction window within budget without drifting past it; cap the slowest constant by the reaction window and the tick budget | settled for leaky banks (decisions 54 and 55): taught by presses, the capped bank held the two-step wish with no flips, the hand bank flipped about 80 times; other fronts open |
| Encoding sampler | `inputs.range`, the recorded experience | score candidate encodings (for example log vs linear) on the experience by held out separation; keep what fits the budget | open |
| The size of a step | the lessons so far, a starting readout as one for the inputs it uses, and how far the right class is from being decided | one over their number (over its square root for a rebased reader, whose inputs change their meaning), and never less than what turns the answer at that moment (`arithmetic.md`, 16e): worked out by the device at each correction, nothing stated | settled |
| Rebase time | whether the output decides or acts, the world rate measured on the experience | 0 where the level itself is what the output answers, the shift from `rebase_s` where the usual must be taken away, behind the gate where the output acts | open |
| Heard set | device `bytes`, view units, relevance on the experience | all views by default; prune by scored relevance within the budget only where the job shows it holds | open |
