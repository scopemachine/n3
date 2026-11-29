"""Protected adaptation (host side): a conv node makes its front plastic again to learn a new task, while its frozen
shadow front holds the old heads' outputs steady on the new inputs (self-distillation, E1c). No old data is needed.

  ports_jax, columnar_jax   the float front in JAX (for gradients); the same function as n3.plugins.conv.float_ports
  self_distillation         strength × T² × mean over old heads of KL(shadow ‖ adapting front) on the batch
  adapt                     train the trunk (all layers, or conv2 only) and a new head on the new task
  protected_adapt           adapt with self-distillation: E1c's defaults

Defaults (float pipeline): lr 3e-4 and 1,000 steps of 128 (E1b, filled sound input), self-distillation strength 1
at temperature 2 (E1c tuning), AdamW with weight decay 1e-4. After adapting, n3.plugins.conv.adapted_node quantises the new
front with the old activation scales and n3.plugins.conv.fit_adaptation_shim fits the receivers' affine shim on the canaries.
Inputs are unsigned bytes, as everywhere in n3. Heads are (w, b) on the real columnar port.
"""
import jax
import jax.numpy as jnp
import numpy as np
import optax
from jax import lax

STEPS, LR, BATCH, WEIGHT_DECAY = 1000, 3e-4, 128, 1e-4
DISTILL_STRENGTH, TEMPERATURE = 1.0, 2.0
_PLASTICITY = {"all": (True, True), "conv2": (False, True)}


# --- the float front in JAX -------------------------------------------------------------------------------------

def _maps(trunk, x, pools):
    """Per layer, the conv output after ReLU (before pooling), and the last (pooled) map; x: (n, h, w) in 0-1."""
    maps, x = [], jnp.asarray(x, jnp.float32)[..., None]
    for layer, pool in zip(trunk, pools):
        x = jax.nn.relu(lax.conv_general_dilated(x, layer["w"], (1, 1), "SAME",
                                                 dimension_numbers=("NHWC", "HWIO", "NHWC")) + layer["b"])
        maps.append(x)
        if pool:
            x = lax.reduce_window(x, -jnp.inf, lax.max, (1, 2, 2, 1), (1, 2, 2, 1), "VALID")
    return maps, x


def ports_jax(trunk, x, pools=(True, True)):
    """(columnar, wide-field) of the float front; traceable."""
    maps, last = _maps(trunk, x, pools)
    return last.reshape(last.shape[0], -1), jnp.concatenate([m.sum((1, 2)) for m in maps], 1)


def columnar_jax(trunk, x, pools=(True, True)):
    _, last = _maps(trunk, x, pools)
    return last.reshape(last.shape[0], -1)


def _as_jax(tree):
    return jax.tree_util.tree_map(lambda v: jnp.asarray(v, jnp.float32), tree)


# --- protection ------------------------------------------------------------------------------------------------

def self_distillation(shadow, old_heads, strength=DISTILL_STRENGTH, temperature=TEMPERATURE, pools=(True, True)):
    """penalty(params, x) for the adapting front: the old heads (frozen) read through it should say what they say
    through the shadow front, on whatever inputs arrive. old_heads: {name: (w, b)}."""
    shadow, heads = _as_jax(shadow), _as_jax(dict(old_heads))

    def penalty(params, x):
        teacher, student = columnar_jax(shadow, x, pools), columnar_jax(params["trunk"], x, pools)
        kl = 0.0
        for w, b in heads.values():
            t = jax.nn.log_softmax((teacher @ w + b) / temperature)
            s = jax.nn.log_softmax((student @ w + b) / temperature)
            kl = kl + jnp.mean(jnp.sum(jnp.exp(t) * (t - s), axis=1))
        return strength * temperature ** 2 * kl / len(heads)
    return penalty


# --- adaptation ------------------------------------------------------------------------------------------------

def init_head(n_classes, seed, units=216):
    """A new head (w, b) for the new task."""
    w = jax.random.normal(jax.random.PRNGKey(seed), (units, n_classes)) * np.sqrt(1.0 / units)
    return np.asarray(w, np.float32), np.zeros(n_classes, np.float32)


def _labels(plasticity, layers):
    if plasticity not in _PLASTICITY:
        raise ValueError(f"unknown plasticity {plasticity!r}; use one of {sorted(_PLASTICITY)}")
    trunk = [{"w": t, "b": t} for t in ("train" if free else "freeze" for free in _PLASTICITY[plasticity][:layers])]
    return {"trunk": trunk, "head": ("train", "train")}


def adapt(trunk, head, x_u8, y, *, steps=STEPS, lr=LR, plasticity="all", seed=0, penalty=None, batch=BATCH,
          checkpoints=(), on_checkpoint=None, pools=(True, True)):
    """Train the trunk and a head on (x_u8, y). Returns (trunk, head) as numpy arrays.
    penalty(params, x) is added to the loss on every batch; on_checkpoint(k, trunk, head) is called after k steps
    for every k in checkpoints (0 = before the first)."""
    params = {"trunk": _as_jax(list(trunk)), "head": _as_jax(tuple(head))}
    optimiser = optax.multi_transform({"train": optax.adamw(lr, weight_decay=WEIGHT_DECAY), "freeze": optax.set_to_zero()},
                                      _labels(plasticity, len(params["trunk"])))
    state = optimiser.init(params)
    extra = penalty or (lambda p, xb: 0.0)
    x, y = np.asarray(x_u8, np.float32) / 255.0, np.asarray(y)

    def loss(p, xb, yb):
        w, b = p["head"]
        ce = optax.softmax_cross_entropy_with_integer_labels(columnar_jax(p["trunk"], xb, pools) @ w + b, yb).mean()
        return ce + extra(p, xb)

    @jax.jit
    def step(p, s, xb, yb):
        updates, s = optimiser.update(jax.grad(loss)(p, xb, yb), s, p)
        return optax.apply_updates(p, updates), s

    def numpy(p):
        return [{k: np.asarray(v) for k, v in layer.items()} for layer in p["trunk"]], tuple(np.asarray(v) for v in p["head"])

    rng = np.random.default_rng(seed)
    if on_checkpoint is not None and 0 in checkpoints:
        on_checkpoint(0, *numpy(params))
    for k in range(steps):
        pick = rng.integers(0, len(x), batch)
        params, state = step(params, state, x[pick], y[pick])
        if on_checkpoint is not None and k + 1 in checkpoints:
            on_checkpoint(k + 1, *numpy(params))
    return numpy(params)


def protected_adapt(trunk, old_heads, x_u8, y, n_classes, *, strength=DISTILL_STRENGTH, temperature=TEMPERATURE,
                    seed=0, **options):
    """Adapt with self-distillation from the front as it is now (it becomes the shadow). Returns (trunk, new head)."""
    pools = options.get("pools", (True, True))
    penalty = self_distillation(trunk, old_heads, strength, temperature, pools)
    return adapt(trunk, init_head(n_classes, seed), x_u8, y, seed=seed, penalty=penalty, **options)
