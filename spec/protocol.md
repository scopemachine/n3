# n³ wire protocol (v0, message part)

Status: draft 2 (15 Nov 2026). Covers the v0 ports message, the heartbeat and the node card. The calibration
update waits for a decision on what receivers need (brief, section 3.4).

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
| 5 | The novelty alarm is still calibrating |

The health-byte scale and the flags are a proposal (the brief left the quantisation open).
