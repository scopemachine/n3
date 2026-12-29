"""A project built from its files (spec/deployment.md, "Intakes"; decision 47): view instances in the deployment
file, their types intakes, ids and wiring derived by n³."""
import re
import sys
import textwrap
import warnings
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from n3e import build
from n3e.bundle import Sampler
from n3e.calibration import Published, table_of
from n3e.deployment import NotStated, load, parse
from n3e.front import run_front
from n3e.intakes.leaky_bank import LEVEL_TOP, leaky_bank_front
from n3e.view import build_view
from n3e.project import assign_ids, build_project, sample_table
from n3e.receiver import SenderTable
from n3e.parts import reader_to_bundle as reader_bundle
from n3e.parts import view_to_bundle as view_bundle
from n3e.v1 import Intake, IntakeBuild, Reading

PROJECTS = Path(__file__).resolve().parents[2] / "tools" / "vector_projects"
SENSORS = ("light-window", "light-lamp")
BANKS = {"quick": ((0.2, 0.8, 1.6, 3.2), (1.6,)), "slow": ((6.4, 12.8, 25.6, 51.2), (12.8,))}


def recording(seed, n=3000):
    """A light that drifts, a lamp switched on and off: readings 0-4095."""
    rng = np.random.default_rng(seed)
    level = np.clip(np.cumsum(rng.normal(0, 12, n)) + 1500, 0, 4095)
    level[n // 3: n // 2] += 1800
    return np.clip(level, 0, 4095).astype(int)


RECORDINGS = {"light-window": recording(1), "light-lamp": recording(2)}


# --- the deployment file's view instances ------------------------------------------------------------------------

BOUNDARY = """
project = "t"
format = 0
[needs]
reaction_s = 30
[[inputs]]
name = "light"
kind = "photoresistor"
range = [0, 4095]
stuck_after_s = 300
[[outputs]]
name = "led"
classes = ["off", "on"]
rebase_s = 0
[[feedback]]
output = "led"
from = "button"
[[devices]]
name = "board"
inputs = ["light"]
outputs = ["led"]
tick_ms = 100
kept_bytes = 0
"""
VIEW = '[[views]]\nname = "light-slow"\nintake = "lights:Level"\ninput = "light"\nintake_args = { time_constants_s = [6.4, 51.2] }\n'


def test_views_are_read_with_their_intake_input_and_arguments():
    views = parse(BOUNDARY + VIEW).views
    assert [(v.name, v.intake, v.input, v.intake_args) for v in views] == [
        ("light-slow", "lights:Level", "light", {"time_constants_s": [6.4, 51.2]})]
    assert parse(BOUNDARY).views == ()


@pytest.mark.parametrize("change, refused", [
    (VIEW.replace('input = "light"', 'input = "sound"'), "input 'sound'"),
    (VIEW.replace('"lights:Level"', '"lights.Level"'), "module:Class"),
    (VIEW + VIEW, "stated twice"),
    (VIEW.replace('name = "light-slow"', 'name = "led"'), "stated twice"),
    (VIEW.replace("intake_args = { time_constants_s = [6.4, 51.2] }", 'intake_args = "slow"'), r"views\.light-slow\.intake_args"),
])
def test_a_view_instance_is_refused_when_it_cannot_be_built(change, refused):
    with pytest.raises(ValueError, match=refused):
        parse(BOUNDARY + change)


def test_an_input_may_name_its_recording():
    d = parse(BOUNDARY.replace("stuck_after_s = 300", 'stuck_after_s = 300\nrecording = "light.txt"'))
    assert d.input("light").recording == "light.txt"


def test_an_output_that_decides_states_how_it_learns_and_no_step():
    assert parse(BOUNDARY).output("led").learns is None
    for how in ("examples", "steps"):
        assert parse(BOUNDARY.replace("rebase_s = 0", f'rebase_s = 0\nlearns = "{how}"')).output("led").learns == how
    with pytest.raises(ValueError, match="learns must be one of"):
        parse(BOUNDARY.replace("rebase_s = 0", 'rebase_s = 0\nlearns = "slowly"'))
    with pytest.raises(ValueError, match="outputs.led.step is for an output that acts"):
        parse(BOUNDARY.replace("rebase_s = 0", "rebase_s = 0\nstep = 0.5"))


def test_an_output_may_state_its_confirm_step():
    assert parse(BOUNDARY).output("led").confirm_step is None      # not stated, which is not a 0 that is
    d = parse(BOUNDARY.replace("rebase_s = 0", "rebase_s = 0\nconfirm_step = 0.25"))
    assert d.output("led").confirm_step == 0.25
    for bad in ("-0.1", "1.5"):
        with pytest.raises(ValueError, match="confirm_step"):
            parse(BOUNDARY.replace("rebase_s = 0", f"rebase_s = 0\nconfirm_step = {bad}"))


def test_ids_count_from_1_per_device_the_device_its_views_then_its_readers():
    two = BOUNDARY + VIEW + VIEW.replace("light-slow", "light-quick")
    assert assign_ids(parse(two)) == {"board": 1, "light-slow": 2, "light-quick": 3, "led": 4}


# --- a view's intake -------------------------------------------------------------------------------------------------

class Linear(Intake):
    takes = Reading("photoresistor", (0, 4095))

    def __init__(self, top=255):
        self.top = top

    def sample(self, reading):
        return reading * self.top // 4095


def test_a_sample_is_tabulated_over_the_inputs_range():
    table = sample_table(Linear(), (0, 4095))
    assert table.dtype == np.uint8 and len(table) == 4096 and (table[0], table[4095]) == (0, 255)
    with pytest.raises(ValueError, match="0 to 255"):
        sample_table(Linear(top=300), (0, 4095))


def test_a_leaky_bank_front_is_a_graph_that_runs_and_calibrates_a_view():
    front, segments = leaky_bank_front((1, 4), (4,))
    assert front.runs.name == "graph"
    stream = np.array(recording(3, 400)) * 255 // 4095
    experience = stream.astype(np.uint8).reshape(-1, 1, 1)
    units = run_front(front, experience)
    assert sum(u.shape[1] for u in units) == 1 + 2 + 1 and all(u.max() <= LEVEL_TOP for u in units)
    view = build_view(front, segments, experience)
    assert [p.count for p in view.ports] == [1, 2, 1]


# --- a project built from its files -------------------------------------------------------------------------------

def project(tmp_path, views_py, toml_extra=VIEW, recording_text=None):
    (tmp_path / "lights.py").write_text(textwrap.dedent(views_py))
    text = BOUNDARY + toml_extra
    if recording_text is not None:
        (tmp_path / "light.txt").write_text(recording_text)
        text = text.replace("stuck_after_s = 300", 'stuck_after_s = 300\nrecording = "light.txt"')
    (tmp_path / "n3.toml").write_text(text)
    sys.modules.pop("lights", None)
    return tmp_path / "n3.toml"


LEVEL = """
    from n3e.intakes.leaky_bank import LeakyBank
    from n3e.v1 import Reading

    class Level(LeakyBank):
        takes = Reading("photoresistor", (0, 4095))
"""


def test_an_input_is_fitted_on_its_recording_file(tmp_path):
    text = "# the light, one reading a tick\n" + "\n".join(map(str, recording(3, 600))) + "\n\n"
    path = project(tmp_path, LEVEL.replace("import Reading", "import Reading  # a helper module may sit beside it"),
                   recording_text=text)
    (device,) = build_project(path)
    assert (device.name, device.device_id) == ("board", 1)
    assert [(p.name, p.sender_id) for p in (*device.views, *device.readers)] == [("light-slow", 2), ("led", 3)]
    assert device.readers[0].parts.learning.confirm == 0
    path.write_text(path.read_text().replace("rebase_s = 0", "rebase_s = 0\nconfirm_step = 0.25"))
    (device,) = build_project(path)
    assert device.readers[0].parts.learning.confirm == 64
    path.write_text(path.read_text().replace("kept_bytes = 0", "kept_bytes = 65536"))
    with pytest.raises(ValueError, match="confirm_step"):        # a reader of examples takes no confirm step
        build_project(path)
    assert set(device.bundles()) == {"light-slow", "led"}
    assert device.views[0].parts.policy.change_threshold == 0       # one device: every change of its codes is sent


@pytest.mark.parametrize("named, file", [("intakes/light", "intakes/light.py"), ("intakes/light:Quick", "intakes/light.py"),
                                         ("intakes.light:Quick", "intakes.light.py")])
def test_a_type_is_a_file_of_the_project_and_one_that_is_not_there_is_named(tmp_path, named, file):
    with pytest.raises(ValueError, match=f"views.light-slow.intake.*{file} is not there"):
        build_project(project(tmp_path, LEVEL, VIEW.replace("lights:Level", named)), recordings={"light": recording(3, 600)})


def test_two_projects_with_modules_of_one_name_each_build_their_own(tmp_path):
    """A type is loaded from its own project's folder, though another project's module of its name was loaded."""
    (tmp_path / "a").mkdir()
    first = project(tmp_path / "a", LEVEL, recording_text="\n".join(map(str, recording(3, 600))) + "\n")
    first.write_text(first.read_text().replace("rebase_s = 0", "rebase_s = 0"))
    build_project(first)
    second = tmp_path / "b"
    second.mkdir()
    for name in ("light.txt", "n3.toml"):
        (second / name).write_text((first.parent / name).read_text().replace("lights:Level", "lights:Other"))
    (second / "lights.py").write_text(textwrap.dedent(LEVEL) + "\n\nclass Other(Level):\n    pass\n")
    (device,) = build_project(second / "n3.toml")
    assert [p.name for p in device.views] == ["light-slow"]


def test_a_project_without_a_recording_says_what_is_missing(tmp_path):
    with pytest.raises(NotStated, match="inputs.light.recording"):
        build_project(project(tmp_path, LEVEL))


@pytest.mark.parametrize("change, refused", [
    (LEVEL.replace('Reading("photoresistor"', 'Reading("camera"'), "reads camera"),
    (LEVEL.replace("(0, 4095))", "(0, 1023))"), "reads"),
    (LEVEL.replace("class Level(LeakyBank)", "class Level"), "inheriting n3e.v1.Intake"),
])
def test_an_intake_that_does_not_fit_its_view_is_refused(tmp_path, change, refused):
    with pytest.raises(ValueError, match=refused):
        build_project(project(tmp_path, change), recordings={"light": recording(3, 600)})


def test_a_project_built_from_its_files_equals_the_same_built_by_hand():
    """The two-lights project's file against the same parts put together by hand, with the same ids."""
    (device,) = build_project(PROJECTS / "n3.toml", recordings=RECORDINGS)
    deployment, shift_for = load(PROJECTS / "n3.toml"), IntakeBuild(0.1, None, None).shift_for
    ids = assign_ids(deployment)
    by_hand, parts = {}, []
    for sensor in SENSORS:
        for bank, (taus, jitter) in BANKS.items():
            name = f"{sensor.removeprefix('light-')}-{bank}"
            front, segments = leaky_bank_front(map(shift_for, taus), map(shift_for, jitter))
            to_input = lambda r: int(r) * 255 // 4095  # noqa: E731
            experience = np.array([to_input(r) for r in RECORDINGS[sensor]], np.uint8).reshape(-1, 1, 1)
            view = build_view(front, segments, experience)
            sampler = Sampler(0, np.array([to_input(r) for r in range(4096)], np.uint8))
            parts.append(replace(build.view_parts(deployment, sensor, view, experience, to_input, ids[name]),
                                 sampler=sampler))
            by_hand[name] = view_bundle(parts[-1])
    for output in ("night-light", "reading-light"):
        by_hand[output] = reader_bundle(build.reader_parts(deployment, output, parts, ids[output]))
    assert device.bundles() == by_hand
    assert device.health.inputs == {ids[n.name]: n.input for n in deployment.views}


FRAME_BOUNDARY = """
project = "t-cam"
format = 0
[needs]
reaction_s = 30
[[inputs]]
name = "camera"
kind = "camera"
shape = [8, 8, 3]
rest = [0, 10]
stuck_after_s = 100
[[inputs]]
name = "light"
kind = "photoresistor"
range = [0, 4095]
rest = [0, 5]
stuck_after_s = 300
[[outputs]]
name = "scene"
classes = ["off", "on"]
rebase_s = 0
[[feedback]]
output = "scene"
from = "button-1"
[[devices]]
name = "board"
inputs = ["camera", "light"]
outputs = ["scene"]
tick_ms = 100
kept_bytes = 0
[[views]]
name = "cam-a"
intake = "cams:Mean"
input = "camera"
[[views]]
name = "cam-b"
intake = "cams:Peak"
input = "camera"
[[views]]
name = "light-1"
intake = "lights:Level"
input = "light"
intake_args = { time_constants_s = [0.2, 1.6] }
"""

CAMS = """
    from n3e.v1 import Frame, Intake, ops

    class Mean(Intake):
        takes = Frame("camera", (8, 8, 3))
        def runs(self, x, build):
            return {"channels": ops.sum_space(ops.avgpool2(x))}

    class Peak(Intake):
        takes = Frame("camera", (8, 8, 3))
        def runs(self, x, build):
            return {"channels": ops.sum_space(ops.avgpool2(ops.maxpool2(x)))}
"""


def camera_frames(n, seed=3):
    rng = np.random.default_rng(seed)
    frames = np.zeros((n, 8, 8, 3), np.uint8)
    for t in range(n):
        x = (t * 3) % 6
        frames[t, 2:5, x:x + 3, 0] = 200
        frames[t, 2:5, x:x + 3, 1] = 150
    return np.clip(frames.astype(int) + rng.integers(0, 16, frames.shape), 0, 255).astype(np.uint8)


def frame_project(tmp_path, cams=CAMS, light=LEVEL, toml=FRAME_BOUNDARY):
    (tmp_path / "cams.py").write_text(textwrap.dedent(cams))
    (tmp_path / "lights.py").write_text(textwrap.dedent(light))
    (tmp_path / "n3.toml").write_text(toml)
    sys.modules.pop("cams", None)
    sys.modules.pop("lights", None)
    return tmp_path / "n3.toml"


def frame_recordings(n=400):
    return {"camera": camera_frames(n), "light": recording(3, n)}


def test_a_frame_project_builds_two_camera_views_and_one_light_view(tmp_path):
    (device,) = build_project(frame_project(tmp_path), recordings=frame_recordings())
    assert [p.name for p in device.views] == ["cam-a", "cam-b", "light-1"]
    assert all(p.parts.sampler is None for p in device.views[:2])
    assert device.views[2].parts.sampler is not None
    assert all(p.parts.front.declared.state_bytes <= 256 for p in device.views)
    assert device.views[0].parts.policy.rest_low <= device.views[0].parts.policy.rest_high


def test_an_intake_of_readings_without_a_sample_is_refused_by_name(tmp_path):
    bare = """
    from n3e.v1 import Intake, Reading

    class Bare(Intake):
        takes = Reading("photoresistor", (0, 4095))

        def runs(self, x, build):
            return {"level": x}
"""
    view = re.sub(r'intake = "[^"]*"', 'intake = "lights:Bare"', re.sub(r"intake_args = .*\n", "", VIEW))
    with pytest.raises(ValueError, match=r"light-slow: Bare .*no sample\(reading\)"):
        build_project(project(tmp_path, bare, view), recordings={"light": recording(1)})


def test_a_frame_intake_with_a_sample_is_refused_at_build(tmp_path):
    with pytest.raises(ValueError, match="sample"):
        build_project(frame_project(tmp_path, cams=CAMS.replace("class Peak(Intake):", "class Peak(Intake):\n"
                                       "        def sample(self, reading):\n            return 1\n    # noqa\n")) , recordings=frame_recordings())


def test_a_frame_intake_of_another_shape_is_refused_at_build(tmp_path):
    with pytest.raises(ValueError, match="shape"):
        build_project(frame_project(tmp_path, cams=CAMS.replace('(8, 8, 3))', '(4, 4, 3))', 1)), recordings=frame_recordings())


def _steady_near_the_top(ticks=640):
    """Codes of two units: the micro:bit's accelerometer (decision 89), steady at 15 with a 14 now and then, and one
    that moves over its whole scale."""
    codes = np.column_stack([np.full(ticks, 15), np.arange(ticks) % 16])
    codes[::50, 0] = 14
    return codes


def test_a_unit_read_at_the_end_of_its_scale_through_its_recording_is_warned_of():
    moving = 1024 // 5, -(1024 // 5 * 120 >> 4)
    cut = SenderTable(1, 0, np.array([11585, moving[0]], np.uint16), np.array([-32768, moving[1]], np.int16))
    with pytest.warns(build.UnitAtCeiling, match=r"view accel-x.*1 of its 2 units \(0\)"):
        build.warn_at_ceiling("accel-x", cut, _steady_near_the_top())


def test_units_read_about_their_usual_code_are_not_warned_of():
    published = Published(np.array([238, 120], np.uint8), np.array([72, 165], np.uint8))
    with warnings.catch_warnings():
        warnings.simplefilter("error", build.UnitAtCeiling)
        build.warn_at_ceiling("accel-x", SenderTable(1, 0, *table_of(published)), _steady_near_the_top())


def test_a_partial_frame_recording_is_refused_at_build(tmp_path):
    bad = frame_recordings()
    bad["camera"] = np.zeros((3, 8, 8, 2), np.uint8)
    with pytest.raises(ValueError, match="frame"):
        build_project(frame_project(tmp_path), recordings=bad)


def _with(values, at, wrong):
    values = values.astype(float)
    values[at] = wrong
    return values


@pytest.mark.parametrize("wrong", [3.7, -1, 4096, float("nan"), float("inf")])
def test_a_reading_that_is_no_whole_number_in_range_is_refused_and_told_where(tmp_path, wrong):
    """Cut to a whole number or wrapped, it would be a view fitted on what no sensor gave, and nobody told."""
    with pytest.raises(ValueError, match=rf"light.*whole numbers of 0 to 4095.*7 .*{wrong}"):
        build_project(project(tmp_path, LEVEL), recordings={"light": _with(recording(1), 6, wrong)})


@pytest.mark.parametrize("wrong", [0.5, 300, -1, float("nan")])
def test_a_frame_that_is_not_of_bytes_is_refused_and_told_where(tmp_path, wrong):
    """A picture from 0 to 1 would be black, and 300 would be 44."""
    frames = frame_recordings()
    with pytest.raises(ValueError, match=rf"camera.*whole numbers of 0 to 255.*7 .*{wrong}"):
        build_project(frame_project(tmp_path), recordings={**frames, "camera": _with(frames["camera"], (6, 1, 2, 0), wrong)})


def test_whole_numbers_are_taken_in_any_type_that_holds_them(tmp_path):
    """What numpy worked out in fractions and rounded, or a list, is the same recording."""
    given = [recording(1), recording(1).astype(float), recording(1).tolist()]
    one, *others = [build_project(project(tmp_path, LEVEL), recordings={"light": g})[0].device_bundle() for g in given]
    assert others == [one, one]


def test_a_line_of_a_recording_that_is_no_whole_number_is_named(tmp_path):
    path = project(tmp_path, LEVEL, recording_text="# a dark room\n12\n\nnan\n14\n")
    with pytest.raises(ValueError, match="light.txt, line 4: .*whole number.*nan"):
        build_project(path)


def test_a_project_with_an_output_that_acts_builds_its_reader_from_what_it_states():
    """tools/vector_projects/act.toml: steer acts (decision 65) on the quicker views its reader type hears, night-light decides;
    the device bundle carries each source's kind."""
    from n3e.bundle import read_device_bundle
    recordings = {"light-left": recording(1), "light-right": recording(2)}
    (device,) = build_project(PROJECTS / "act.toml", recordings=recordings, day_ticks=600)
    deployment = load(PROJECTS / "act.toml")
    ids = assign_ids(deployment)
    steer = next(p.parts for p in device.readers if p.name == "steer")
    quick = [p.parts for p in device.views if p.name.endswith("-quick")]
    built = build.reader_parts(deployment, "steer", quick, ids["steer"])
    assert reader_bundle(steer) == reader_bundle(built) and steer.act is not None
    assert steer.receiver.weights.shape[1] == 1 and not steer.receiver.weights.any()
    bundle = read_device_bundle(device.device_bundle())
    assert bundle.outputs == ("steer", "night-light")
    assert [source.kind for source in bundle.feedback] == ["target", "side", "press"]


CAMERA_SIZED = """
project = "sizes"
format = 0
[needs]
reaction_s = 30
[[inputs]]
name = "camera"
kind = "camera"
shape = [14, 14, 3]
stuck_after_s = 300
[[outputs]]
name = "wheel"
acts = true
range = [-500, 500]
safe = 0
slew_per_s = 600
rebase_s = 30
step = 0.5
[[feedback]]
output = "wheel"
from = "hand"
kind = "target"
[health]
mute = "night"
commissioning_s = 604800
"""

CAMERA_VIEW = """
    from n3e.v1 import Frame, Intake, ops
    import numpy as np

    class Wide(Intake):
        takes = Frame("camera", (14, 14, 3))
        def runs(self, x, build):
            small = ops.avgpool2(ops.delay(x))
            index = (np.arange(16) * 8).reshape(16, 1)
            weight = np.full((16, 1), 256)
            return {"small": ops.resample(small, (2, 2, 4), index, weight, 8)}
"""

CAMERA_VIEWS = "\n".join(
    f'[[views]]\nname = "cam-{k}"\nintake = "cams:Wide"\ninput = "camera"\n' for k in range(9))


def camera_big(n=240, seed=4):
    rng = np.random.default_rng(seed)
    frames = np.zeros((n, 14, 14, 3), np.uint8)
    for t in range(n):
        x = (t * 3) % 12
        frames[t, 2:6, x:x + 4, 0] = 200
        frames[t, 2:6, x:x + 4, 1] = 150
        frames[t, 2:6, x:x + 4, 2] = 100
    return np.clip(frames.astype(int) + rng.integers(0, 16, frames.shape), 0, 255).astype(np.uint8)


def test_a_project_beyond_every_old_cap_builds_and_runs_a_day_of_ticks(tmp_path):
    """Decision 71 part (2): 9 views of 16 units whose fronts hold a 588-byte delay, a reader that acts on
    all 9 groups (144 features) and health with commissioning: nothing the old caps refused stops it."""
    (tmp_path / "cams.py").write_text(textwrap.dedent(CAMERA_VIEW))
    toml = CAMERA_SIZED + """
[[devices]]
name = "robot"
inputs = ["camera"]
outputs = ["wheel"]
tick_ms = 100
kept_bytes = 131072
""" + "".join(CAMERA_VIEWS) + "\n"
    (tmp_path / "n3.toml").write_text(toml)
    sys.modules.pop("cams", None)
    (device,) = build_project(tmp_path / "n3.toml", recordings={"camera": camera_big()}, day_ticks=600)
    assert len(device.views) == 9 and len(device.readers) == 1
    assert all(p.parts.front.declared.state_bytes > 256 for p in device.views)  # a shift of the whole 588-byte frame
    reader = device.readers[0].parts.receiver
    assert (len(reader.group_sizes), sum(reader.group_sizes), len(reader.senders)) == (9, 144, 9)

    from n3e.runtime import DeviceLoop
    loop = DeviceLoop(device.device_bundle())
    loop.frame("camera", lambda: camera_big(1, seed=5)[0].reshape(14, 14, 3))
    loop.output("wheel", lambda value: None)
    hand = loop.feedback("hand")
    tick, nights = None, []
    for t in range(610):
        loop.target(hand, int(np.clip(4 * 60 * np.sin(t / 9), -500, 500)))
        tick = loop.tick()
        nights += [tick.night] if tick.night is not None else []
        if t == 60:
            loop.taught("wheel")
    assert tick.acting["wheel"].phase == 1
    health_night = next(n for n in nights if n.health is not None)
    assert len(health_night.health.views) == 9
    assert all(line.worth is not None for line in health_night.health.views)
    saved = loop.snapshot()
    second = DeviceLoop(device.device_bundle())
    second.load(saved)
    assert second.snapshot() == saved
