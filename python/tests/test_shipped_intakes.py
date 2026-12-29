"""The intakes n³ ships (spec/deployment.md, "The intakes n³ ships"), named from n3.toml as a project's own are: a project
that uses one writes no Python, and one that changes a part of it inherits the rest."""
import sys

import numpy as np
import pytest

import n3e
from n3e.deployment import NotStated
from n3e.front import run_front
from n3e.intakes.conv import Conv, export_view, save_trunk
from n3e.intakes.leaky_bank import LeakyBank, leaky_bank_front
from n3e.project import build_project
from n3e.v1 import Frame, Intake, Reading
from tests.test_conv import random_trunk, smooth_images
from tests.test_project import BOUNDARY, recording

BANK = BOUNDARY + '[[views]]\nname = "light-slow"\nintake = "n3/intakes/leaky_bank"\ninput = "light"\n'\
    'intake_args = { time_constants_s = [6.4, 51.2] }\n'
DERIVED = BANK.replace("intake_args = { time_constants_s = [6.4, 51.2] }\n", "")
EYE = BOUNDARY.replace('kind = "photoresistor"\nrange = [0, 4095]', 'kind = "camera"\nshape = [14, 14, 1]')\
    + '[[views]]\nname = "eye"\nintake = "n3/intakes/conv"\ninput = "light"\nintake_args = { trunk = "eye.npz" }\n'
OWN = """from n3e.intakes.leaky_bank import LeakyBank

class Dark(LeakyBank):
    def sample(self, reading):
        return min(255, reading)
"""


def view(folder, text, readings=None):
    """The one view of the project `text`, built in `folder`."""
    (folder / "n3.toml").write_text(text)
    (device,) = build_project(folder / "n3.toml", recordings={"light": recording(3, 600) if readings is None else readings})
    return device.views[0].parts


def answers(parts, readings):
    """What the view computes of raw readings, port by port."""
    x = parts.sampler.table[np.asarray(readings)].reshape(-1, 1, 1, 1)
    return run_front(parts.front, x)


# --- a leaky bank, with nothing written in Python -----------------------------------------------------------------------

def test_a_light_is_read_by_a_leaky_bank_that_the_project_only_names(tmp_path):
    """Dark reads 0 and full light 255 on whatever range the input states; a light steady for long has no change left."""
    parts = view(tmp_path, BANK)
    assert (parts.sampler.table[0], parts.sampler.table[4095]) == (0, 255)
    level, change = answers(parts, [4095] * 9000)
    assert level[-1, 0] == 255 * 256 and not change[-1].any()
    assert list(tmp_path.iterdir()) == [tmp_path / "n3.toml"]


def test_a_bank_told_nothing_remembers_as_far_as_the_project_must_react(tmp_path):
    """needs.reaction_s = 30: every mean's time constant is within it, and the slowest is the longest a bank derives (25.6 s)."""
    level, change = answers(view(tmp_path, DERIVED), [0] * 10 + [4095] * 3000)
    taken = [int(np.argmax(change[10:, k] < 0.368 * change[10:, k].max())) / 10 for k in range(change.shape[1] // 2)]
    assert level.shape[1] == 1 and 20 < max(taken) <= 30


def test_a_bank_that_must_react_at_once_is_its_level_alone(tmp_path):
    ports = answers(view(tmp_path, DERIVED.replace("reaction_s = 30", "reaction_s = 0.5")), [4095] * 50)
    assert [p.shape[1] for p in ports] == [1] and ports[0][-1, 0] == 255 * 256


def test_a_bank_told_nothing_in_a_project_with_no_reaction_time_says_what_to_state(tmp_path):
    with pytest.raises(NotStated, match="needs.reaction_s.*time_constants_s"):
        view(tmp_path, DERIVED.replace("[needs]\nreaction_s = 30\n", ""))


def test_a_project_changes_a_part_of_it_and_inherits_the_rest(tmp_path):
    (tmp_path / "intakes").mkdir()
    (tmp_path / "intakes" / "dark.py").write_text(OWN)
    parts = view(tmp_path, BANK.replace("n3/intakes/leaky_bank", "intakes/dark"))
    assert (parts.sampler.table[200], parts.sampler.table[4095]) == (200, 255)
    assert parts.front == view(tmp_path, BANK).front


def test_it_is_tried_on_readings_once_told_of_what_kind():
    bank = LeakyBank([0.2, 1.6])
    with pytest.raises(ValueError, match="LeakyBank takes any Reading.*takes = Reading"):
        bank.try_on([0, 4095], tick_s=0.1)
    bank.takes = Reading("light", (0, 4095))
    assert bank.try_on([4095] * 50, tick_s=0.1)["level"][-1, 0] == 255 * 256


def test_what_it_is_tried_on_is_not_changed_to_fit():
    """The bytes a front is given, from frames or from a sample of its own: 300 is refused, not read as 44."""
    class Bright(LeakyBank):
        takes = Reading("light", (0, 4095))

        def sample(self, reading):
            return reading

    with pytest.raises(ValueError, match="whole numbers of 0 to 255.*2 .*300"):
        Bright([0.2, 1.6]).try_on([255, 300], tick_s=0.1)


def test_the_bank_of_frames_is_refused(tmp_path):
    with pytest.raises(ValueError, match="light-slow.*any reading.*frames"):
        view(tmp_path, EYE[:EYE.index("[[views]]")] + BANK[BANK.index("[[views]]"):], smooth_images(20)[..., None])


# --- conv, from a trunk file ----------------------------------------------------------------------------------------------

def test_a_trained_trunk_becomes_a_view_by_its_file(tmp_path):
    """The view n3.toml names is the one export_view makes from the same trunk and frames."""
    trunk, frames = random_trunk(), smooth_images(60)
    save_trunk(tmp_path / "eye.npz", trunk)
    built, exported = view(tmp_path, EYE, frames[..., None]), export_view(trunk, frames)
    assert built.front == exported.front and built.ports == exported.ports


def test_a_trunk_that_is_not_there_is_named(tmp_path):
    with pytest.raises(ValueError, match="eye.npz.*not there"):
        view(tmp_path, EYE, smooth_images(20)[..., None])


def test_conv_of_a_frame_in_colour_is_refused(tmp_path):
    save_trunk(tmp_path / "eye.npz", random_trunk())
    with pytest.raises(ValueError, match="Conv takes frames of one channel, not 3"):
        view(tmp_path, EYE.replace("[14, 14, 1]", "[14, 14, 3]"), np.zeros((20, 14, 14, 3), np.uint8))


# --- naming n³'s own --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("folder", ["n3", "n3e"])
def test_a_project_with_a_folder_of_n3s_name_still_gets_n3s_own(tmp_path, folder):
    """A project may keep n³'s checkout as `n3/`; its folder is on the path while types load."""
    (tmp_path / folder / "intakes").mkdir(parents=True)
    (tmp_path / folder / "intakes" / "leaky_bank.py").write_text("raise RuntimeError('not this one')\n")
    for named in ("n3/intakes/leaky_bank", "n3/intakes/leaky_bank:LeakyBank"):
        assert view(tmp_path, BANK.replace("n3/intakes/leaky_bank", named)).front == leaky_bank_front((6, 9))[0]
    assert sys.modules["n3e"] is n3e


def test_one_n3_does_not_ship_is_refused_with_those_it_does(tmp_path):
    with pytest.raises(ValueError, match="n3/intakes/bank.*n3/intakes/conv, n3/intakes/leaky_bank"):
        view(tmp_path, BANK.replace("leaky_bank", "bank"))


@pytest.mark.parametrize("shipped, takes", [(LeakyBank, Reading), (Conv, Frame)])
def test_what_n3_ships_takes_any_input_of_its_form(shipped, takes):
    assert issubclass(shipped, Intake) and shipped.takes is takes


def test_an_intake_of_a_projects_own_may_take_any_reading_too(tmp_path):
    (tmp_path / "intakes").mkdir()
    (tmp_path / "intakes" / "level.py").write_text("""from n3e.v1 import Intake, Reading, ops

class Level(Intake):
    takes = Reading

    def sample(self, reading):
        low, high = self.takes.range
        return (reading - low) * 255 // (high - low)

    def runs(self, x, build):
        return {"level": ops.leaky(x, build.shift_for(1.6))}
""")
    ports = answers(view(tmp_path, DERIVED.replace("n3/intakes/leaky_bank", "intakes/level")), [4095] * 100)
    assert ports[0][-1, 0] == 255

