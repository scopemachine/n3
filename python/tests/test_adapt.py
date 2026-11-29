"""Protected adaptation (host side; brief 3.12, E1b, E1c): a node learns a new task with its old heads held steady
by its own frozen shadow front, and leaves receivers a shim."""
import numpy as np
import pytest

from n3.adapt import (adapt, columnar_jax, init_head, ports_jax, protected_adapt, self_distillation)
from n3.plugins.conv import adapted_node, export_node, fit_adaptation_shim, float_ports
from n3.node import node_codes
from n3.receiver import sender_table, standardise
from n3.shim import shim_table
from tests.test_plugin_conv import random_trunk, smooth_images


def old_task(n=300, seed=0):
    """Inputs the node knows, a head that reads them, and what that head says about them."""
    x = smooth_images(n, seed=seed)
    trunk = random_trunk()
    rng = np.random.default_rng(1)
    col, _ = float_ports(trunk, x / 255.0)
    w = rng.normal(size=(216, 5))
    head = (w, -col.mean(0) @ w)
    return trunk, {"old": head}, x, (col @ head[0] + head[1]).argmax(1)


def new_task(n=600, seed=5):
    """Something else to learn: which quadrant is brightest, on different-looking inputs."""
    x = 255 - smooth_images(n, seed=seed)
    quadrants = x.reshape(n, 2, 7, 2, 7).astype(float).mean((2, 4)).reshape(n, 4)
    return x, quadrants.argmax(1)


def agreement(trunk, heads, x, labels):
    col, _ = float_ports(trunk, x / 255.0)
    w, b = heads["old"]
    return float(np.mean((col @ w + b).argmax(1) == labels))


def test_the_jax_front_is_the_float_front():
    trunk, x = random_trunk(), smooth_images(20) / 255.0
    col, wide = float_ports(trunk, x)
    jcol, jwide = ports_jax(trunk, x)
    assert np.allclose(jcol, col, atol=1e-4) and np.allclose(jwide, wide, rtol=1e-4, atol=1e-3)
    assert np.allclose(columnar_jax(trunk, x), col, atol=1e-4)


def test_self_distillation_is_zero_on_the_shadow_itself_and_grows_as_the_front_moves():
    trunk, heads, x, _ = old_task()
    penalty = self_distillation(trunk, heads, strength=1.0)
    batch = x[:64] / 255.0
    assert float(penalty({"trunk": trunk}, batch)) == pytest.approx(0.0, abs=1e-6)
    moved = [{"w": layer["w"] * 1.3, "b": layer["b"]} for layer in trunk]
    assert float(penalty({"trunk": moved}, batch)) > 1e-3


def float32(trunk):
    return [{k: v.astype(np.float32) for k, v in layer.items()} for layer in trunk]


def test_plasticity_decides_what_may_change():
    trunk = float32(random_trunk())
    x, y = new_task(200)
    conv2_only, _ = adapt(trunk, init_head(4, seed=0), x, y, steps=20, lr=3e-3, plasticity="conv2", seed=0)
    everything, _ = adapt(trunk, init_head(4, seed=0), x, y, steps=20, lr=3e-3, plasticity="all", seed=0)
    assert np.array_equal(conv2_only[0]["w"], trunk[0]["w"]) and not np.array_equal(conv2_only[1]["w"], trunk[1]["w"])
    assert not np.array_equal(everything[0]["w"], trunk[0]["w"])
    with pytest.raises(ValueError):
        adapt(trunk, init_head(4, seed=0), x, y, steps=1, lr=3e-3, plasticity="conv1", seed=0)


def test_adaptation_learns_the_new_task_and_is_repeatable():
    trunk = random_trunk()
    x, y = new_task()
    head = init_head(4, seed=0)
    a = adapt(trunk, head, x[:500], y[:500], steps=300, lr=3e-3, seed=0)
    b = adapt(trunk, head, x[:500], y[:500], steps=300, lr=3e-3, seed=0)
    assert all(np.array_equal(p["w"], q["w"]) for p, q in zip(a[0], b[0]))
    col, _ = float_ports(a[0], x[500:] / 255.0)
    assert np.mean((col @ a[1][0] + a[1][1]).argmax(1) == y[500:]) > 0.6           # chance is 0.25


def test_self_distillation_keeps_the_old_head_working_where_plain_adaptation_breaks_it():
    trunk, heads, x_old, labels = old_task()
    x, y = new_task()
    plain, _ = adapt(trunk, init_head(4, seed=0), x, y, steps=300, lr=3e-3, seed=0)
    kept, head = protected_adapt(trunk, heads, x, y, n_classes=4, steps=300, lr=3e-3, strength=3.0, seed=0)
    assert agreement(trunk, heads, x_old, labels) == 1.0
    assert agreement(kept, heads, x_old, labels) > agreement(plain, heads, x_old, labels) + 0.15
    assert head[0].shape == (216, 4)


def test_checkpoints_see_the_front_as_it_goes():
    trunk = float32(random_trunk())
    x, y = new_task(100)
    seen = []
    adapt(trunk, init_head(4, seed=0), x, y, steps=10, lr=1e-3, seed=0, checkpoints=(0, 5, 10),
          on_checkpoint=lambda k, t, h: seen.append((k, float(np.abs(t[1]["w"] - trunk[1]["w"]).max()))))
    assert [k for k, _ in seen] == [0, 5, 10] and seen[0][1] == 0.0 and seen[2][1] > seen[1][1] > 0


def test_the_adapted_node_keeps_its_scales_and_calibration_and_a_shim_brings_receivers_back():
    trunk, heads, x_old, _ = old_task(600)
    old = export_node(trunk, x_old)
    x, y = new_task()
    moved, _ = protected_adapt(trunk, heads, x, y, n_classes=4, steps=200, lr=3e-3, strength=1.0, seed=0)
    new = adapted_node(old, moved)
    assert new.plugin_data == old.plugin_data and new.ports == old.ports and new.calibrations == old.calibrations
    assert not all(np.array_equal(a.weights, b.weights) for a, b in zip(new.front.params.layers, old.front.params.layers))
    anchors, fresh = x_old[:5], x_old[300:]                                          # 5 anchors, as the canaries
    table = sender_table(1, 0, old.calibrations)
    z_old, z_new = (standardise(table, node_codes(n, fresh)) for n in (old, new))
    shimmed = standardise(shim_table(table, fit_adaptation_shim(old, new, anchors)), node_codes(new, fresh))
    assert np.abs(shimmed - z_old).mean() < 0.9 * np.abs(z_new - z_old).mean()
