"""A device's age changes nothing (arithmetic.md, 16j): the tick counter wraps at 2^32, and a life lived across the wrap
is the life lived from 0, tick by tick. The acting gate's own count is aged in runtime/tests/test_acting.c."""
import numpy as np
import pytest

from n3e.parts import view_to_bundle
from n3e.runtime import View, Now
from tests.helpers import image_view, heard_for
from tests.test_acting import PER, SENDERS, heard, two_inputs
from tests.test_running_mean import rebased

FEATURES, WRAP = len(SENDERS) * PER, 1 << 32
BUILDS = {"acts": two_inputs, "decides": lambda: rebased(4)}


def life(reader, first, ticks=60, sends=lambda t: True):
    """Taught in its first ticks, then on its own: every tick's decision, or value and gate, from the tick `first`."""
    rng, out = np.random.default_rng(3), []
    for t in range(ticks):
        code = int(rng.integers(6, 15))
        report = reader.step(heard([code] * FEATURES, t) if sends(t) else (), Now((first + t) % WRAP))
        if reader.acts and t < 8:
            reader.target(40 * code)
        elif reader.acts and t == 8:
            reader.taught()
        elif not reader.acts:
            reader.correct(int(code > 9))
        out.append((report.acting.value, report.acting.gate_open) if reader.acts else report.decision)
    return out


@pytest.mark.parametrize("kind", BUILDS)
@pytest.mark.parametrize("sends", [lambda t: True, lambda t: t in (0, 10, 30, 50)], ids=["every tick", "on change"])
def test_a_life_across_the_clocks_wrap_is_the_life_from_0(kind, sends):
    """The tick whose count is 0 is tick 10: with sends on change, the readers then live on what it brought until 30."""
    assert life(BUILDS[kind](), WRAP - 11, sends=sends) == life(BUILDS[kind](), 0, sends=sends)


def test_a_views_peers_across_the_clocks_wrap_are_its_peers_from_0():
    parts, _, _, experience = image_view()
    scenes = experience[:30]
    messages = heard_for(scenes)

    def reports(first):
        view = View(view_to_bundle(parts))
        return [(r.valid, r.fired, r.peer_deviation, r.cross_distance) for r in
                (view.step(x, m, Now((first + t) % WRAP)) for t, (x, m) in enumerate(zip(scenes, messages)))]
    assert reports(WRAP - 11) == reports(0)
