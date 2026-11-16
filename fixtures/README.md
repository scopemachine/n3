# Fixtures

The trained cores and the data that `tools/` uses to fit nodes, measure accuracy and generate the golden vectors.
With them the repository needs nothing outside itself. `tools/make_fixtures.py` extracted them from the
experiments' outputs (15 Nov 2026); `tools/data.py` reads them. Plain arrays, no pickle.

| File | Content |
| --- | --- |
| `cores.npz` | The developed imagery core (E0, seed 0) with its digits, Latin and shapes heads, and the sound core of fold 0 (E1b, trained natively on the filled log-mel input). Float32, as trained |
| `images.npz` | 14 × 14 unsigned bytes. Digits: a random 10,000 of the training pool and all 1,000 test digits. Latin capitals, shapes, Greek lowercase, counting (1–6 dots): a random 5,000 items each |
| `sound.npz` | 3,000 spoken digits (FSDD, 6 speakers) as filled log-mel images, 14 × 14 unsigned bytes, with labels and speakers |

## Sources and licences

- **Digits:** MNIST (Y. LeCun, C. Cortes, C. J. C. Burges), downsampled to 14 × 14, with the original session's
  augmentation of the training pool. MNIST is distributed under CC BY-SA 3.0.
- **Spoken digits:** the Free Spoken Digit Dataset (Z. Jackson and contributors), CC BY-SA 4.0, turned into
  log-mel images by the experiments' front end (`experiments/nn/audio.py`).
- **Latin, Greek:** rendered by the original session's `tasks.py` from the system fonts of the experiments'
  container (DejaVu, FreeFont, Liberation, Noto, TeX Gyre, URW base35, Carlito, Caladea, GFS, Open Sans,
  Roboto, Cantarell). These are rendered bitmaps, not the fonts.
- **Shapes, counting:** drawn procedurally by the same script.

Being derived from CC BY-SA data, these files are shared under CC BY-SA as well.
