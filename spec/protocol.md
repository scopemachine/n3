# n³ wire protocol (v0, message part)

Status: draft 3 (16 Nov 2026). Covers the v0 ports message, the heartbeat and node card, and the calibration update.

All multi-byte fields are **little-endian**. There is no CRC (E2c); lost messages are handled by the network.

## 1. Header (8 bytes)

| Offset | Size | Field | Meaning |
| --- | --- | --- | --- |
| 0 | 1 | sender id | Unique within a network |
| 1 | 1 | node type | Registry below |
| 2 | 2 | sequence number | Counts the sender's messages; wraps at 65,536 |
| 4 | 1 | confidence | The node's own head margin (top-1 minus top-2 probability) in 1/255 (`arithmetic.md`, section 10); 0 if the node has no head |
| 5 | 1 | kind | Registry below |
| 6 | 2 | trace id | One per event at the node that sensed it: its tick counter mod 65,536 |

## 2. Registries

In every registry 0 is reserved (never sent) and 255 means "unknown / extension".

| Node type | Value | | Kind | Value | | Port id | Value |
| --- | --- | --- | --- | --- | --- | --- | --- |
| imagery | 1 | | ports (v0) | 1 | | columnar | 1 |
| sound, imagery template | 2 | | heartbeat | 2 | | wide-field | 2 |
| sound, band template | 3 | | calibration update | 3 | | | |
| | | | projected (candidate) | 4 | | | |

## 3. Ports message (kind 1)

Header, then one section per port in ascending port id:

| Size | Field |
| --- | --- |
| 1 | port id |
| 1 | count: the number of values n (1–255) |
| ceil(n / 2) | codes, 4 bits each: two per byte, the first in the high nibble; an odd count is padded with a zero nibble |

Codes come from `arithmetic.md`, section 6. A receiver reads a code as `code × port_scale / 15`, with the
sender's published `port_scale`.

**Sizes:** imagery node 8 + (2 + 108) + (2 + 18) = **138 bytes**; band node 8 + (2 + 96) + (2 + 18) = 126 bytes.

## 4. What a receiver must reject

A message shorter than its header, a section running past the end of the message, a count of 0, a repeated port
id, or kind 0. A receiver ignores kinds and port ids it does not know (it skips the section using its count).

## 5. Heartbeat (kind 2) and node card

Header, then the 16-byte node card: **24 bytes**. The Rhythm Machine sends one after `heartbeat ticks` ticks
without any transmission (`arithmetic.md`, sections 11 and 16).

| Offset | Size | Field | Meaning |
| --- | --- | --- | --- |
| 0 | 2 | core version | |
| 2 | 2 | shadow version | |
| 4 | 4 | uptime | Ticks since the node started |
| 8 | 2 | messages sent | Ports messages; wraps |
| 10 | 1 | canary drift | Mean total-variation distance in 1/255 (`arithmetic.md`, section 14) |
| 11 | 1 | status flags | Below |
| 12 | 1 | heartbeat period | In tenths of a second (0 = unknown): what receivers expect until they have learnt the rhythm |
| 13 | 1 | novelty | Health byte: 32 = the usual level (`arithmetic.md`, section 13) |
| 14 | 1 | peer deviation | Health byte |
| 15 | 1 | cross-modal distance | Health byte |

| Flag bit | Meaning |
| --- | --- |
| 0, 1, 2 | The novelty / peer deviation / cross-modal alarm is active |
| 3 | The canary alarm is set |
| 4 | Running on the shadow core (rolled back) |
| 5 | An alarm is still calibrating: novelty; peer deviation if the node has peers; cross-modal distance if it has a partner |
| 6 | The input is stuck: identical for `heartbeat_ticks` ticks or more (`arithmetic.md`, section 12b) |
| 7 | Reserved (0) |

The health-byte scale and the flags are a proposal (the brief left the quantisation open).

## 6. Calibration update (kind 3)

What a receiver needs to standardise a sender's codes: per unit, its usual code and spread (`arithmetic.md`,
section 7b), two bytes per unit. A node sends it when its code changes (a new core installed; after
protected adaptation it carries the receivers' shim, `arithmetic.md`, section 7b) and may repeat it at any time,
for example when a newcomer starts listening.

The update is cut into **fragments**, each a message on its own, so that every fragment fits a 250-byte radio
packet and a receiver needs no reassembly buffer:

| Size | Field |
| --- | --- |
| 8 | header, kind 3 |
| 2 | core version the calibration describes |
| 2 | first: index of the first unit in this fragment (units in message order, all ports together) |
| 1 | count n (1–118) |
| n | mean bytes |
| n | spread bytes |

A fragment is 13 + 2n bytes. A node's units go out in consecutive fragments of 118 units, the last one shorter:
the imagery node's 252 units take 3 fragments (249 + 249 + 45 = 543 bytes); the band node's 228 take 2. Each
fragment is a transmission: it takes a sequence number and resets the Rhythm Machine's silent count. Its trace id
is the node's tick count (ticks so far) mod 65,536.

A receiver rejects a fragment whose length is not 13 + 2n, or with n = 0 or n > 118. It ignores one from a
sender it does not listen to, or whose units run past that sender's. Otherwise it writes the derived gain and
offset of those units into its table for that sender (a table in RAM; the one in the bundle stays as built). A
receiver may hold back a sender's messages until it has every unit of the core version that the sender's node
card announces.
