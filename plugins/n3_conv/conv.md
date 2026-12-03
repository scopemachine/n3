# `conv`, version 1, as a graph

A front n³'s projects build (decision 51): conv layers with fused ReLU, each optionally followed by 2 × 2 max
pooling, written as a graph of n³'s operations (`spec/ops.md`) by `ConvGraph` and run on the `graph` plug-in. It came
from `k-winners-taking-all`, where it did well on images and sound; it is frozen as it is. Its rule is this
document's; n³'s rules start at its units (`spec/arithmetic.md`, 5).

It follows the TensorFlow Lite (LiteRT) int8 scheme, so ESP-NN and CMSIS-NN kernels could replace the portable ones;
that both reproduce sections 2-3 bit for bit at these shapes is still to verify on the boards. Its requantisation is
n³'s `mbqm` (`spec/arithmetic.md`, 2).

## 1. Quantised values

A real value r is stored as an int8 q with `r = (q − zero_point) × scale`.

| Tensor | Type | Scale | Zero point |
| --- | --- | --- | --- |
| Input | int8 | 1/255 | −128 |
| Weights | int8 in [−127, 127] | one per output channel | 0 |
| Bias | int32 | input scale × weight scale (per channel) | 0 |
| Output of a layer (after ReLU) | int8 | one per layer | −128 |

The front's input bytes p in [0, 255] (0 = real 0.0, 255 = real 1.0) become `q = p − 128`.

## 2. Convolution with fused ReLU

Stride 1, SAME padding: the output has the input's height and width, and positions outside the input contribute
nothing (they hold the input's zero point). For a kernel of height kh and width kw the padding is `(kh − 1) / 2` rows
above and `(kw − 1) / 2` columns to the left (odd kernels only).

For output channel c at position (y, x):

```
acc = bias[c] + Σ over (i, j, k) of (in[y + i − ph][x + j − pw][k] − in_zero_point) × weight[c][i][j][k]
out = clamp(out_zero_point + mbqm(acc, multiplier[c], shift[c]), out_zero_point, 127)
```

`acc` is int32. The lower clamp at the output zero point is the ReLU. `open` refuses a blob in which `acc` could
leave int32: for every layer and channel, `|bias[c]| + kh × kw × ci × 255 × 128 ≤ 2^31 − 1`.

## 3. Max pooling

2 × 2 windows, stride 2, no padding (an odd trailing row or column is dropped). The output keeps the input's scale
and zero point: `out = max of the four int8 values`.

## 4. Its ports

- **Columnar** (port 1): the last pooled map, `u = q − zero_point`, flattened row by row with the channel index
  varying fastest: index = (y × width + x) × channels + c. Largest value 255. node_v1's front gives 3 × 3 × 24 = 216
  units.
- **Wide-field** (port 2): for each layer in order, for each channel c, `u = Σ over space of (q − zero_point)` of that
  layer's output **before** pooling. A layer's units are at most its map's height × width × 255, and the port's
  largest value is the largest of its layers'. node_v1: 12 + 24 = 36 units, at most 196 × 255 = 49,980.

For codes (`spec/arithmetic.md`, 6) the columnar port is one segment and the wide-field port one segment per layer.

## 5. Its declarations

Input shape: the blob's. Cost: Σ over layers of height × width × co × kh × kw × ci multiply-accumulates.

Scratch bytes: layers write their output in turn at the bottom (layers 1 and 3) and at the top (layers 2 and 4) of the
scratch, each beside its input, and pool in place. With out(i) = layer i's output before pooling (height × width × co
bytes) and in(i) = its input (height × width × ci bytes), the scratch is the largest of out(1), out(i) + in(i) for
layers 2 and 4, and out(i) + out(i − 1) for layer 3. node_v1: 14 × 14 × 12 = 2,352.

No `propose`: a trained front can offer only variants it shipped with.

## 6. Its blob

| Size | Field |
| --- | --- |
| 1 | number of layers L (1-4) |
| 1 | input height |
| 1 | input width |
| 1 | input channels |
| 1 | input zero point (int8) |
| 3 | reserved = 0 |

Then per layer, in order:

| Size | Field |
| --- | --- |
| 1 | kernel height kh |
| 1 | kernel width kw |
| 1 | input channels ci |
| 1 | output channels co |
| 1 | pool: 1 = a 2 × 2 max pool follows, 0 = none |
| 1 | output zero point (int8) |
| 2 | reserved = 0 |
| 4 × co | multiplier (int32 each) |
| 4 × co | bias (int32 each) |
| co, padded to 4 | shift (int8 each) |
| co × kh × kw × ci, padded to 4 | weights (int8), channel c first: index = ((c × kh + i) × kw + j) × ci + k |

## 7. Export (host side)

How the integers above come from a float model; normative for its Python exporter.

- **Weights:** per output channel c, `scale_w[c] = max|w[c]| / 127` (1/127 if the channel is all zero);
  `weight = clamp(round(w / scale_w[c]), −127, 127)`.
- **Bias:** `round(b[c] / (scale_in × scale_w[c]))`.
- **Activation scale** of a layer: `max / 255`, where max is the largest float output of that layer over the
  calibration inputs (a percentile below 100 may be chosen; it is recorded in the bundle's provenance).
- **Multiplier and shift:** n³'s rule (`spec/arithmetic.md`, 8) for the real factor
  `r = scale_in × scale_w[c] / scale_out`.
- The real value of one unit, per segment: the columnar port's is the last layer's activation scale; a wide-field
  segment's is its layer's.

`round` is to nearest, half away from zero.
