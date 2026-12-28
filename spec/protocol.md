# n³ wire protocol (v0, message part)

Status: draft 5 (28 Nov 2026). Covers the v0 ports message, the device heartbeat with its cards, the reader's
decision and the calibration update. Who sends what: views send ports messages and calibration updates, readers
decisions, devices heartbeats (`arithmetic.md`, sections 16 to 16c).

**Maturity** (19 Nov 2026, pre-alpha). **Stable**: needed by the first project (one board) and
checked on hardware; a change is recorded and regenerates the vectors in place. **Experimental**: network features
(several views or devices) and anything no project uses yet; it may change or go without notice. Experimental here: the decision (section 6) and the calibration update (7); everything else is stable.

All multi-byte fields are **little-endian**. There is no CRC (E2c); lost messages are handled by the network.

## 1. Header (8 bytes)

| Offset | Size | Field | Meaning |
| --- | --- | --- | --- |
| 0 | 1 | sender id | Unique within a network |
| 1 | 1 | sender type | Registry below: a view, a device or a reader |
| 2 | 2 | sequence number | Counts the sender's messages; wraps at 65,536 |
| 4 | 1 | protocol version | 0 (below) |
| 5 | 1 | kind | Registry below |
| 6 | 2 | trace id | One per event at the sender: its tick counter mod 65,536 (a view's, a reader's, or the device's for a heartbeat) |

**Versions** (decision 85). The protocol version is 0 since 1.0, which was the reserved byte before it. A receiver
reads every version from 1.0's up to its own, and refuses a message of another as unsupported (`N3_ERR_UNSUPPORTED`),
as it refuses a damaged one (`N3_ERR_MESSAGE`). The header keeps its fields in every version.

## 2. Registries

In every registry 0 is reserved (never sent) and 255 means "unknown / extension".

| Sender type | Value | | Kind | Value |
| --- | --- | --- | --- | --- |
| view | 1 | | ports (v0) | 1 |
| device | 4 | | heartbeat (device) | 2 |
| reader | 5 | | calibration update | 3 |
| | | | projected (candidate) | 4 |
| | | | decision (reader) | 5 |

**Port ids** are not a registry: a port's id is the one its view's front declares (`front.md`, 2), 1 to 254, and 255
marks an extension section. The wire names no kind of front, and a view's sender type says only that it is a view:
what kind it is belongs to its front's identity (`front.md`, 1). Conv, for example, declares its columnar port as 1
and its wide-field port as 2 (`fronts/conv.md`).

## 3. Ports message (kind 1)

Header, then one section per port in ascending port id:

| Size | Field |
| --- | --- |
| 1 | port id |
| 1 | count: the number of values n (1–255) |
| ceil(n / 2) | codes, 4 bits each: two per byte, the first in the high nibble; an odd count is padded with a zero nibble |

Codes come from `arithmetic.md`, section 6. A receiver reads a code as `code × port_scale / 15`, with the
sender's published `port_scale`.

**Size:** 8 + the sum over the ports of 2 + ceil(n / 2): **138 bytes** for the view of `view_v1`, whose conv front
declares 216 and 36 units. A view whose message would be longer than a radio frame's 250 bytes, or that has a port of
more than 255 units, sends none (`arithmetic.md`, 11).

## 4. What a receiver must reject

A message shorter than its header, a section running past the end of the message, a count of 0, a repeated port
id, or kind 0. A receiver reads every section whose port id is 1 to 254 as the sender's codes, in the order sent,
and skips sections of port id 0 or 255 and kinds it does not know, using the count.

## 5. Heartbeat (kind 2) and cards

One heartbeat per **device**, for everything it hosts: its Rhythm Machine sends one when any hosted sender has been
silent for `heartbeat ticks` ticks (`arithmetic.md`, section 16c), with a card for every view and reader on the
device, in ascending sender id. A frame lists 13 senders: a device with more sends the heartbeat in as many frames as
they need, 13 in each but the last, one after the other, all with one sequence number and one trace id.

| Size | Field |
| --- | --- |
| 8 | header: sender id = the device's, sender type 4 (device), kind 2, trace id = the device's tick |
| 1 | count n (1–13) |
| 18 × n | entries: sender id (1), sender type (1), card (16) |

A heartbeat is **9 + 18 n bytes**: 27 for a device with one view, 243 for 13 senders (the most a 250-byte radio frame
carries). A receiver rejects one whose length is not 9 + 18 n, with n = 0 or n > 13, or that lists a sender twice.
For liveness it is an arrival for the device and for every sender it lists, each with the heartbeat period of its
card (byte 12 in both cards); the frames of one heartbeat, which share their trace id, are one arrival for the device.
A listener takes each frame on its own, so a lost one costs its senders their proof of life for that beat alone.

**View card** (sender type 1):

| Offset | Size | Field | Meaning |
| --- | --- | --- | --- |
| 0 | 2 | front version | |
| 2 | 2 | reserved | 0 |
| 4 | 4 | uptime | Ticks since the view started |
| 8 | 2 | messages sent | Ports messages; wraps |
| 10 | 1 | reserved | 0 |
| 11 | 1 | status flags | Below |
| 12 | 1 | heartbeat period | In tenths of a second (0 = unknown): what receivers expect until they have learnt the rhythm; the device's |
| 13 | 1 | novelty | Health byte: 32 = the usual level (`arithmetic.md`, section 13) |
| 14 | 1 | peer deviation | Health byte |
| 15 | 1 | cross-modal distance | Health byte |

| Flag bit | Meaning |
| --- | --- |
| 0, 1, 2 | The novelty / peer deviation / cross-modal alarm is active |
| 3, 4 | Reserved, 0 |
| 5 | An alarm is still calibrating: novelty; peer deviation if the view has peers; cross-modal distance if it has a partner |
| 6 | The input is stuck: identical, and not resting, for the policy's stuck ticks or more (`arithmetic.md`, section 12b) |
| 7 | The front in use has failed a step: a unit outside its port's declared range, or an error of the front's own (`front.md`, 4). It stays set until the view changes front (a new bundle, a restart) |

The health-byte scale and the flags are a proposal (the brief left the quantisation open).

**Reader card** (sender type 5):

| Offset | Size | Field | Meaning |
| --- | --- | --- | --- |
| 0 | 1 | task | The decision it serves; readers of one task succeed each other (`arithmetic.md`, section 16b) |
| 1 | 1 | decision | The class it decided; 255 = none |
| 2 | 1 | role flags | bit 0: active; bits 1–7 reserved (0) |
| 3 | 1 | senders used | How many senders' messages the decision pooled |
| 4 | 4 | uptime | Ticks since the reader started |
| 8 | 2 | decisions sent | Decision messages; wraps |
| 10 | 2 | reserved | 0 |
| 12 | 1 | heartbeat period | As in a view card |
| 13 | 3 | reserved | 0 |

## 6. Decision (kind 5) *(experimental)*

Sent by an active reader when its decision changes and when it becomes active (`arithmetic.md`, section 16b):
the header (sender id = the reader's, sender type 5, kind 5), then its reader card: **24 bytes**.
A receiver rejects a decision message of any other length.

## 7. Calibration update (kind 3) *(experimental)*

What a receiver needs to standardise a sender's codes: per unit, its usual code and spread (`arithmetic.md`,
section 7b), two bytes per unit. A view sends it when its code changes (a new front installed) and may repeat it at
any time, for example when a newcomer starts listening.

The update is cut into **fragments**, each a message on its own, so that every fragment fits a 250-byte radio
packet and a receiver needs no reassembly buffer:

| Size | Field |
| --- | --- |
| 8 | header, kind 3 |
| 2 | front version the calibration describes |
| 2 | first: index of the first unit in this fragment (units in message order, all ports together) |
| 1 | count n (1–118) |
| n | mean bytes |
| n | spread bytes |

A fragment is 13 + 2n bytes. A view's units go out in consecutive fragments of 118 units, the last one shorter:
a view of 252 units (as in `view_v1`) takes 3 fragments (249 + 249 + 45 = 543 bytes). Each
fragment is a transmission of the view: it takes a sequence number, and the device's Rhythm Machine counts it as the
view not being silent. Its trace id is the view's tick count (ticks so far) mod 65,536.

A receiver rejects a fragment whose length is not 13 + 2n, or with n = 0 or n > 118. It ignores one from a
sender it does not listen to, or whose units run past that sender's. Otherwise it writes the derived gain and
offset of those units into its table for that sender (a table in RAM; the one in the bundle stays as built). A
receiver may hold back a sender's messages until it has every unit of the front version that the sender's view
card announces.
