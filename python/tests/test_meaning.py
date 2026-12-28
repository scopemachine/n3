"""What a rule is for, checked without its formula: a test that writes the spec's formula out again passes when the
formula itself is wrong. Each of these holds for any right rule, and one failed for decision 89 and for resample's unit."""
from pathlib import Path

import numpy as np
import pytest

import n3e.graph  # noqa: F401  (the operations every front here runs on)
from n3e import ops
from n3e.bundle import is_device_bundle, read_bundle, read_device_bundle
from n3e.calibration import Published, table_of
from n3e.front import make_front, run_front
from n3e.graph import GRAPH
from n3e.receiver import Z_LIMIT, SenderTable, standardise

VECTORS = Path(__file__).resolve().parents[2] / "spec" / "vectors"
MEAN_STEPS, CODE_MAX = 16, 15                # a published mean is in 1/16 of a code


def reads_its_usual_as_usual(published):
    """Per unit: z is at most 0 at the code under its usual one and at least 0 at the code over it, give or take 1."""
    mean, units = published.mean.astype(int), np.arange(len(published.mean))
    codes = np.arange(CODE_MAX + 1, dtype=np.uint8)[:, None].repeat(len(mean), 1)
    z = standardise(SenderTable(1, 0, *table_of(published)), codes).astype(int)
    over = -(-mean // MEAN_STEPS)
    return (z[mean // MEAN_STEPS, units] <= 1) & ((over > CODE_MAX) | (z[np.minimum(over, CODE_MAX), units] >= -1))


def test_every_published_unit_reads_its_usual_code_as_usual():
    mean, spread = (a.ravel().astype(np.uint8) for a in np.meshgrid(np.arange(256), np.arange(256)))
    assert reads_its_usual_as_usual(Published(mean, spread)).all()


@pytest.mark.xfail(strict=True, reason="open since decision 89: a published mean may fall between two codes, a code cannot")
def test_a_still_unit_between_two_codes_reads_its_own_code_as_usual():
    """A unit resting at 0.4 of a code step always sends 0, and is read at the end of its scale for it."""
    rests_at = np.arange(1, 150) / 10
    mean = np.floor(MEAN_STEPS * rests_at + 0.5).astype(np.uint8)
    table = SenderTable(1, 0, *table_of(Published(mean, np.zeros(len(mean), np.uint8))))
    z = standardise(table, np.floor(rests_at + 0.5).astype(np.uint8)[None])[0]
    assert rests_at[np.abs(z) == Z_LIMIT].tolist() == []


def golden_nodes():
    """Every node of every vector set, by its published calibration."""
    found = []
    for path in sorted(VECTORS.glob("*/*.n3b")):
        data = path.read_bytes()
        bundles = [p.bundle for p in read_device_bundle(data).parts] if is_device_bundle(data) else [data]
        for k, bundle in enumerate(map(read_bundle, bundles)):
            if getattr(bundle, "calibration", None) is not None:
                found.append(pytest.param(bundle.calibration, id=f"{path.parent.name}/{path.stem}-{k}"))
    return found


@pytest.mark.parametrize("published", golden_nodes())
def test_no_golden_node_has_a_unit_that_reads_its_usual_code_as_unusual(published):
    """A vector set records what the runtime gave, right or wrong; this looks at whether it makes sense."""
    assert reads_its_usual_as_usual(published).all()


GRID = np.arange(16).reshape(4, 4)
BLOCKS = np.array([GRID[r:r + 2, c:c + 2].ravel() for r in (0, 2) for c in (0, 2)])
KEEP_A_FLAT_PICTURE = {
    "scale": lambda x: ops.scale(x, 3),
    "leaky": lambda x: ops.leaky(x, 4),
    "maxpool2": ops.maxpool2,
    "avgpool2": ops.avgpool2,
    "resample, a crop": lambda x: ops.resample(x, (2, 2, 1), GRID[1:3, 1:3].reshape(4, 1), np.full((4, 1), 256), 8),
    "resample, a mean": lambda x: ops.resample(x, (2, 2, 1), BLOCKS, np.full((4, 4), 64), 8),
}


@pytest.mark.parametrize("name", KEEP_A_FLAT_PICTURE)
def test_a_flat_picture_keeps_its_real_value(name):
    """A crop, a mean, a maximum or a leaky mean of a picture that is 100 everywhere is 100, in real units."""
    graph = ops.Graph((4, 4, 1))
    y = KEEP_A_FLAT_PICTURE[name](graph.input)
    graph.ports(a=y)
    (units,) = run_front(make_front(GRAPH, graph.program()), np.full((1, 4, 4, 1), 100, np.uint8))
    assert (units * y.unit == 100).all()
