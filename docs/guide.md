# From a sensor to a device that learns

This guide builds one whole project: a fan that turns on when the room is too warm for the person in it, learns that from
one button, still knows it after a restart, and says when its thermometer is broken. It is meant to be enough alone, for a
person or for a language model asked to use n³. Every file and every output below is run by n³'s own checks.

A project with one sensor and one limit, like this one, is simpler as a few lines of ordinary code with a threshold. The
example is small so that each piece shows. n³ earns its place with several sensors or outputs, where nobody can write the
rule down, where a broken sensor must be noticed, or where the same behaviour must run on many boards.

## The pieces

- A **device** wakes once a **tick**, reads its sensors and decides.
- An **input** is a sensor's reading, a whole number.
- A **view** is an input turned into a few small numbers: one way of seeing it. What turns it is its **intake**. Several
  cheap views of one sensor are normal.
- An **output** is something to decide. Its **reader** decides it from the views, and learns.
- A **press** is what teaches: a person saying "wrong", or naming the right answer.

You state these in `n3.toml`. `n3 build` turns it into one **bundle** per device, a file that the same C code runs on a board
and on your computer, with the same result bit for bit.

## Install

Python 3.11 or newer.

```sh
pip install n3e
```

The package is `n3e`, to install and to import, because `n3` on PyPI is another project's. Everything else is `n3`: the command,
`n3.toml`, the C.

On Linux nothing else is needed. Elsewhere, installing compiles n³'s C, with `gcc` and `make`.

Make an empty folder for the project and put the files below in it.

## 1. Say what it is

```toml n3.toml
project = "fan"
format = 0

[needs]
reaction_s = 30                         # a change that lasts this long must have been taken in

[[inputs]]
name = "temperature"
kind = "thermometer"
range = [0, 500]                        # tenths of a degree: 0 to 50 °C
stuck_after_s = 900                     # a healthy one never gives the very same reading for this long
recording = "recording.txt"

[[outputs]]
name = "fan"
classes = ["off", "on"]
rebase_s = 0                            # the temperature itself decides, not how it differs from the usual

[[feedback]]
output = "fan"
from = "button"                         # a press says "wrong"

[[devices]]
name = "board"
inputs = ["temperature"]
outputs = ["fan"]
tick_ms = 1000                          # it reads and decides once a second
bytes = 16384                           # the memory n³ may take
kept_bytes = 1024                       # what the board keeps for it through a restart

[[views]]
name = "whole"
intake = "n3/intakes/leaky_bank"          # n³'s own: the reading's level, smoothed
input = "temperature"
intake_args = { time_constants_s = [4] }

[[views]]
name = "close"
intake = "close"                          # ours: close.py, below
input = "temperature"
intake_args = { time_constants_s = [4] }
```

A missing key is refused with its name and what it is needed for. All of them are in
[spec/deployment.md](../spec/deployment.md).

## 2. Give it views fine enough

A reader hears each number of a view in about 16 steps. Over the whole range here, 0 to 50 °C, a step is 3 °C: no reader could
tell 23 from 24. So a second view looks closer, where the decision lies:

```python close.py
from n3e.intakes.leaky_bank import LeakyBank

LOW, HIGH = 180, 320                    # 18 to 32 °C fill its scale: a step is about 1 °C


class Close(LeakyBank):
    def sample(self, reading):
        """The reading as a byte, 0 to 255."""
        return (min(max(reading, LOW), HIGH) - LOW) * 255 // (HIGH - LOW)
```

Keep the coarse view too: it still tells 35 from 45 °C, where the close one is full.

The views are fitted on a **recording**, one whole number a line, which should pass through everything the sensor will meet.
Use your sensor's. Until you have one, make one up:

```python make_recording.py
import numpy as np

seconds = np.arange(6000)
room = 250 + 130 * np.sin(seconds / 400) + np.random.default_rng(1).normal(0, 1.5, len(seconds))
np.savetxt("recording.txt", np.rint(room), "%d")
```

```console
$ python make_recording.py
$ n3 build
out/board/board.n3b: 1948 bytes; device 1; whole 2, close 3, fan 4
out/board/board.n3b: n3 needs a block of 6,560 bytes for it (the host's layout)
out/board: all that its firmware compiles, n³'s C included
```

## 3. Try it before you have a board

A **trial** is a world to play to the device: what it senses, and what its person wants of it. `n3 try` builds the device, lets
the person press when it has been wrong for `notice_s`, and again for as long as it still is, and then asks it in another world,
with no presses.

```python trial.py
import numpy as np

from n3e.v1 import Trial

WANTED = 235                            # this person wants the fan from 23.5 °C


class Days(Trial):
    notice_s = 60                       # wrong for a minute, and they press

    def play(self, tick_s, rng):
        seconds = np.arange(round(6 * 3600 / tick_s)) * tick_s
        room = 240 + 60 * np.sin(2 * np.pi * (seconds / rng.uniform(5000, 9000) + rng.uniform()))
        readings = np.clip(np.rint(room + rng.normal(0, 1.5, len(room))), 0, 500).astype(int)
        return {"temperature": readings}, {"fan": np.where(room >= WANTED, "on", "off")}
```

```console
$ n3 try
fan: 3 new devices, each taught in one world and asked in another
output fan
  before teaching      right 42.8 % to 52.7 %
  taught               8 to 10 presses
  after, elsewhere     right 96.5 % to 96.9 % of the time; the best single answer, always given, 52.6 % to 57.2 %
    when it is off  right 100.0 %
    when it is on   right 92.6 % to 94.6 %
  after a restart      right 96.5 % to 96.9 %
kept through a restart: 260 bytes
input temperature, held at one value: said to be stuck after 901 s (stated: 900 s)
```

Read **after, elsewhere**, and read it against the best single answer: a device no better than a constant has learnt nothing
of its sensor. How right it was while it was being taught says little, since the person was there to put it right.

## 4. Choose how it learns

You have not chosen yet, so n³ did, and `n3 derive` says what it chose:

```console
$ n3 derive n3.toml
project fan
input temperature: stuck after 900 ticks
output fan: learns from examples, not rebased (its device keeps bytes; fan may state learns = "examples" or "steps")
device board: tick 1000 ms, day 86400 ticks, no health
```

- **Examples** keeps a summary of every press and works the whole answer out again from all of them. It is what a device with
  `kept_bytes` gets, and the one to start with.
- **Steps** moves the answer it has by a step at each press. It needs almost no memory, follows a person who changes
  their mind, and can begin with an idea of your own.

Do not start from nothing with steps on a sensor like this one. The person presses only as the room crosses their limit, so
every lesson is about the same temperature, and the last one can turn the answer everywhere. In 48 made-up lives of this fan,
steps from nothing ended below 80 % right in 16; examples in none.

## 5. Start with an idea

A device from the shop should be reasonable before anyone teaches it. A **reader type** gives the reader its first answer,
here on from about 27 °C:

```python readers.py
import numpy as np

from n3e.v1 import Reader, Steps

WARM, HOT = 270, 320                    # where it starts to turn on, and where it is sure


class Fan(Reader):
    def learning(self, build):
        return Steps()                  # examples would drop this start at the first press, so n³ refuses the two together

    def readout(self, build):
        def heard(tenths):              # what the reader hears at a temperature that has settled, all of it added up
            return sum(int(build.features(view, [tenths] * 60)[-1].sum()) for view in build.views)
        warm = heard(WARM)
        slope = max(1, round(128 / (heard(HOT) - warm)))
        units = sum(build.units[view] for view in build.views)
        return np.full((units, 2), [-slope, slope], np.int8), np.array([slope * warm, -slope * warm], np.int32)
```

The readout is a weight per number heard and per answer, and a bias per answer; the largest sum wins, by 256 where it is sure.
`build.features` gives exactly what the reader will hear: how far each number lies from its usual on the recording, below 0 when
it is lower. Work the start out from it, and move `WARM` and `HOT` to your own limit. A bias goes from -256 to 256: a start very
far from the usual is refused beyond that, and a gentler slope (`HOT` further from `WARM`) brings it back. Give all the views of one
sensor the same weight, as here: a settled reading moves them together, and a fit left free may set one against another.

```diff n3.toml
 rebase_s = 0                            # the temperature itself decides, not how it differs from the usual
+reader = "readers"
```

```console
$ n3 try
fan: 3 new devices, each taught in one world and asked in another
output fan
  before teaching      right 75.5 % to 77.4 %
  taught               3 to 5 presses
  after, elsewhere     right 98.0 % to 98.2 % of the time; the best single answer, always given, 52.6 % to 57.2 %
    when it is off  right 95.7 % to 96.6 %
    when it is on   right 100.0 %
  after a restart      right 98.0 % to 98.2 %
kept through a restart: 108 bytes
input temperature, held at one value: said to be stuck after 901 s (stated: 900 s)
```

Now it is useful before the first press, and a few presses take it from 27 °C to where this person wants it. The start
counts as one press about the numbers it gives a weight to: there the first real one shares with it, and does not wipe it. A number it leaves
at 0 is one it says nothing about.

How sure you are, you say by the size: 256 ahead holds as a press does, and a start written at a quarter of that gives way
sooner. Write it large when it is about right for most people, small when it is a guess.

## 6. Run the device yourself

`DeviceLoop` is the device as the board runs it, from the same bundle: for your own tests, or an app on a computer.

```python play.py
from pathlib import Path

from n3e.rhythm import FLAG_STUCK, ViewCard
from n3e.runtime import DeviceLoop

BUNDLE = Path("out/board/board.n3b").read_bytes()
room = 250                                              # tenths of a degree


def start(kept=None):
    device = DeviceLoop(BUNDLE)
    device.input("temperature", lambda: room)
    if kept is not None:
        device.load(kept)
    return device


def run(device, ticks):
    for _ in range(ticks):
        tick = device.tick()
    stuck = any(ViewCard.unpack(view.card).flags & FLAG_STUCK for view in tick.views.values())
    return ("off", "on")[tick.decisions[0]] + (", thermometer stuck" if stuck else "")


device = start()
print("25 °C, not taught:     ", run(device, 60))
device.press(device.feedback("button"))
print("after one press:       ", run(device, 1))
print("after a restart:       ", run(start(kept=device.snapshot()), 60))
print("a quarter of an hour on:", run(device, 900))
```

```console
$ n3 build
out/board/board.n3b: 1948 bytes; device 1; whole 2, close 3, fan 4
out/board/board.n3b: n3 needs a block of 6,128 bytes for it (the host's layout)
out/board: all that its firmware compiles, n³'s C included
$ python play.py
25 °C, not taught:      off
after one press:        on
after a restart:        on
a quarter of an hour on: on, thermometer stuck
```

- **A press** is taken at the next tick, and is about what the device last decided: teach, then tick, then look.
- **A restart.** The snapshot is what was learnt, sealed. It belongs to its bundle: after a change to the project it is refused,
  and the device starts from its first idea. The smoothed views are not in it, so the first decisions after a restart may
  differ until they settle.
- **A pause.** When the board slept, or your loop stood still, say how many ticks passed just before the next one,
  `device.missed(n)` (in C `n3_device_missed`): what was only just happening fades, what is usual and what was learnt stay, and
  the clock moves on. A press given before that tick is still about what came before the pause.
- **A slower sensor.** When one of them has something new less often than the device ticks, a camera, or a thermometer
  that takes two seconds to measure, say how often with `every_ms` on its input. It is then asked only when it has
  something new: asked more often, it would give the same reading again and pass for one that stands still. The times
  you state in seconds stay what they are, and its recording holds one reading for each time it is asked.
- **A broken sensor.** A reading that stays the very same for `stuck_after_s` raises a flag, which is all n³ does by itself:
  what to do about it is yours. If your sensor may rest at one value and be well, as a light sensor does in the dark, state
  that as `rest = [low, high]` on its input. A sensor that fails without getting stuck is the work of `[health]`, a nightly
  report, which names a sensor only when two or more views that read it are damaged.

## 7. Put it on a board

`n3 build` wrote `out/board/`: the bundle, and all the C your firmware compiles, n³'s included. ESP-IDF, any CMake build and Rust
take that folder as it is ([docs/runtimes.md](runtimes.md)). What the board does is yours; say it in a header:

```c board.h
#include <stddef.h>
#include <stdint.h>

const uint8_t *board_bundle(size_t *bytes);             /* board.n3b, in flash, at a 4-byte aligned address */
int32_t board_temperature(void);                        /* tenths of a degree */
void board_fan(int on);
void board_warning(int on);                             /* a light: the thermometer is stuck */
int board_button(void);                                 /* 1 when it was pressed since the last call */
size_t board_kept(uint8_t *kept, size_t room);          /* what was saved before a restart; 0: nothing */
void board_keep(const uint8_t *kept, size_t bytes);
void board_next_second(void);                           /* sleeps until the next tick */
```

And the firmware is this:

```c firmware.c
#include "board.h"
#include "n3.h"

#define CARD_FLAGS 11                                   /* where a view's card has its flags (spec/protocol.md) */

static N3_DEVICE_BLOCK(block, N3_DEVICE_BYTES);         /* n3.toml's `bytes`, which n³'s build integrations define */
static uint8_t kept[1024];                              /* n3.toml's `kept_bytes` */

static int32_t temperature(void *context)
{
    (void)context;
    return board_temperature();
}

int main(void)
{
    n3_device_t *device;
    n3_device_report_t report;
    size_t bytes;
    const uint8_t *bundle = board_bundle(&bytes);
    int button;
    if (n3_device_open(block, sizeof block, bundle, bytes, &n3_cores, &device, NULL) != N3_OK ||
        n3_device_input(device, "temperature", temperature, NULL) != N3_OK ||
        (button = n3_device_feedback(device, "button")) < 0) {
        return 1;                                       /* the bundle does not fit this firmware */
    }
    bytes = board_kept(kept, sizeof kept);
    if (bytes > 0) {
        n3_device_load(device, kept, bytes, NULL);      /* refused, when it is another bundle's: it starts afresh */
    }
    for (;;) {
        if (board_button()) {
            n3_device_press(device, button);
        }
        if (n3_device_tick(device, &report, sizeof report) != N3_OK) {
            return 2;
        }
        board_fan(report.decisions[0] == 1);            /* its place in `classes` */
        board_warning(report.views[0].card[CARD_FLAGS] & N3_FLAG_STUCK);
        if ((report.feedback[button] & N3_TOOK_LEARNT) &&
            n3_device_snapshot(device, N3_SNAPSHOT_LOCAL, kept, sizeof kept, &bytes) == N3_OK) {
            board_keep(kept, bytes);
        }
        board_next_second();
    }
}
```

There is no heap, and nothing else to free or start.

## When it does not do what you want

| What you see | Why, and what to do |
| --- | --- |
| `... is not stated` | the key it names is missing from `n3.toml`; the message says what needs it |
| never better than the best single answer | its views do not tell the cases apart: look closer where the decision lies (2), or add the sensor that does |
| right while taught, wrong after | every lesson was about the same moment: `learns = "examples"`, or a starting idea (4, 5) |
| a new wish takes many presses | `examples` weighs every press there ever was: `learns = "steps"` on the output, with a start |
| a start refused with `examples` | they would drop it at the first press: a reader of steps keeps it (5) |
| what it learnt is gone after a restart | `kept_bytes = 0`, or a snapshot of an older bundle |
| "stuck" on a sensor that is well | it does rest at that value: `rest`, or a longer `stuck_after_s` |
| it follows the usual instead of the level | `rebase_s` above 0 takes the slow part away: 0 when the level itself decides |

## What is not here

- More than two answers, frames from a camera, an output that drives something and changes what it senses next, rewards instead
  of presses, a mute for broken sensors: [spec/deployment.md](../spec/deployment.md).
- An intake of your own, from n³'s operations or in C: the same document, "Intakes", and [spec/front.md](../spec/front.md).
- Several devices that hear each other: [docs/multi-device.md](multi-device.md).
- Why n³ is as it is: [docs/architecture.md](architecture.md).
