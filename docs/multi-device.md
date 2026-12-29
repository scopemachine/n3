# Several devices: who hears whom

A guide for a project made of more than one device (a pair of lamps, the joints of a robot arm). It says what n³
gives, what the project and the firmware give, which wirings have worked, and what has not been tried. The door
between devices is experimental (decision 81, `spec/arithmetic.md` 16h), and so is this guide: its numbers come from a
lab world, not from boards.

## What is whose

| n³ gives | The project states | The firmware does |
| --- | --- | --- |
| each device's views, readers and heartbeats; a reader that hears the views of other devices (`n3_device_hear`, 16h) | which reader hears which device's views: the topology | carries each tick's frames to the devices that hear them, and says how late or lost they are |
| the sender ids, unique across the project | the devices, each with its own tick length, and the view names | how two devices' ticks relate |

A message no part of a device hears is ignored; a far sender expires like any other, after twice the reader's
heartbeat ticks. Health scores a device's own views only and mutes no far sender (16h).

## Stating who hears whom

A reader type names the views it reads (`deployment.md`, reader types). `build.views` are its device's;
`build.other_views` are those of the project's other devices, and a reader may take any subset of them:

```python
from n3e.v1 import Reader

HEARS = {0: (), 1: (0,), 2: (1,)}      # device k hears the views of the devices listed: here a one-way chain


class Across(Reader):
    def hears(self, build):
        me = int(build.name.rsplit("d", 1)[-1])          # the output is named beat-d<k>
        others = tuple(view for view in build.other_views if int(view.split("-d")[1].split("-")[0]) in HEARS[me])
        return build.views + others
```

View and output names carry the device's number (`own-d3-view`, `beat-d3`) so a reader can tell whose view is whose.
The firmware then hands each device's frames (the ones a tick's report lists) to exactly the devices that hear it,
through `n3_device_hear`.

## Which wiring

What was tried: devices that each keep a free beat of 20 ticks, sense their own last output, and are taught a beat (a
wave: each device's beat a half beat behind its neighbour's) by demonstration, then left; one device is forced off for
10 ticks, and a row **comes back** if within 200 ticks it keeps its wave again. Radio between devices: 3 ticks late,
nothing lost. Lab world, kinematic, five seeds a case.

| Devices | Wiring | Comes back from this share of the knocks (more is better) | Radio, bytes a tick over the whole row (less is better) |
| --- | --- | --- | --- |
| 2 | each hears the other | 0.20 untaught; **1.00** taught with pushes | 33 |
| 4 | each hears the one before and after | 0.27 | 96 |
| 4 | **one way: each hears only the one before** | **1.00** | 48 |
| 4 | each hears all the others | 0.53 | 195 |
| 8 | one way | **0.93** | 111 |
| 8 | each hears all the others | **1.00** | 876 |
| 8 | each hears only the first | 0.67 | 112 |
| 12 | one way | **0.87** | 175 |
| 12 | each hears all the others | **1.00** | 2,065 |
| 12 | each hears only the first | 0.67 (0.73 taught with pushes) | 176 |
| 12 | each hears its neighbours | 0.20 (0.40 taught with pushes) | 350 |
| 12 | each hears its neighbours and the first | 0.40 (0.53 taught with pushes) | 519 |

Untaught means the demonstration was plain; taught with pushes means a follower is forced off for 10 ticks about every
150 ticks of it. So:

- **A pair:** each hears the other, and the demonstration includes pushes (over four kinds of knock, the way back
  rises from 5 of 20 knocks to 16 of 20).
- **A row of three or more keeping a rhythm:** the one-way chain, each device following the one before it, with a
  plain demonstration. It needs no further part and its radio grows in line with the devices. Pushes in the
  demonstration made it worse at 12 devices (the row no longer held its wave before the knock).
- **A small row with radio to spare:** each hears all the others. It works to 12 devices, at a radio that grows with
  the square of their number.
- **Not these:** neighbours both ways from three devices on, and one device broadcast to all alone; adding the first
  to the neighbours made it worse.

The reason is not the distance. A one-way row carries a wave to 12 devices and a direct line from the first does not:
a device renewing what it hears from the one before, as a relay does, is what carries it, while neighbours that also
hear the next one push errors back.

**The radio.** n³ builds a view that a reader of another device hears with θ = 0, so that it sends every change of its
codes (decision 88): a pair hearing each other through the default θ (0.85) kept turns but lost the taught beat on all
five seeds, and came back from no knock. A view no other device hears keeps the default θ, and its own device's readers
still read its every change, from the device's memory (decision 93). A view whose message is longer than a radio frame
is read by them only: the build refuses it a reader of another device. The radio column above was measured with every
view at θ = 0; a heard view sends 2.3 to 2.9 times what it would at the default θ.

## What is not known

- **A failing device.** A one-way chain does not survive one: when a device of it stops, or jams and keeps speaking,
  the ones after it lose the wave (none of the chains kept it when a follower failed, one in five when the first did)
  and most stop keeping a beat. Hearing the two before does not help, taught with both always there or with one dropped now and then (R4d: 0 to 0.2 of the chains).
  Only a star, where every follower hears the first directly, survives a follower's failure, and not the first's.
  Everyone hearing everyone survives a device that stops from 12 devices (0.80 of the chains), not one that keeps
  speaking (0.2 to 0.4). A device that speaks wrongly is not muted by health, which scores a device's own views only
  (16h). So a one-way chain suits a row where a failure is repaired or stops the whole machine; one that must keep
  going needs more than a wiring, and no wiring tried gives the rhythm and the failure at once.
- **A bad radio:** with 10 ticks of lag and a fifth of the messages lost, nothing came back, not even for a pair.
- **Boards and bodies:** nothing here ran on a board, on legs, or with physics. A walker's own count of its stride did
  not replace the stride it was given.
- **A phase sense** (how long since a device's own output last flipped) was tried as an extra view: it matched taught
  pushes for a pair and did worse than plain pushes from three devices on, at twice the radio. n³ has no such view.
- **Size of the evidence:** five seeds a case; an edge at 0.8 is a hint, not a limit.

## Where it comes from

serial-experiments, series 10 (`glados-was-still-alive`), jobs R3, R3b, R4 and R4b: a pair, then a row of 2 to 12
devices, on n³ 0.2; R3c, its trace and its sweep: the pair at each θ, on n³'s `next`. Not public yet; the numbers
above are the result.
