"""A project built from its files (spec/deployment.md, "Node types"; decision 47): node instances in the deployment
file, node types as classes inheriting NodeV1, ids and wiring derived by n³."""
import sys
import textwrap
import warnings
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from n3.plugins import leaky_bank
from n3 import build
from n3.bundle import Sampler
from n3.calibration import Published, table_of
from n3.deployment import NotStated, load, parse
from n3.front import run_front
from n3.node import build_node
from n3.project import assign_ids, build_project, sample_table
from n3.receiver import SenderTable
from n3.parts import reader_to_bundle as reader_bundle
from n3.parts import node_to_bundle as node_bundle
from n3.v1 import FrontV1, NodeV1, Reading
from n3.plugins.leaky_bank import LEVEL_TOP, LeakyBank

DEMO = Path(__file__).resolve().parents[2] / "tools" / "demo"
SENSORS = ("light-window", "light-lamp")
BANKS = {"quick": ((0.2, 0.8, 1.6, 3.2), (1.6,)), "slow": ((6.4, 12.8, 25.6, 51.2), (12.8,))}


def recording(seed, n=3000):
    """A light that drifts, a lamp switched on and off: readings 0-4095."""
    rng = np.random.default_rng(seed)
    level = np.clip(np.cumsum(rng.normal(0, 12, n)) + 1500, 0, 4095)
    level[n // 3: n // 2] += 1800
    return np.clip(level, 0, 4095).astype(int)


RECORDINGS = {"light-window": recording(1), "light-lamp": recording(2)}


# --- the deployment file's node instances ------------------------------------------------------------------------

BOUNDARY = """
project = "t"
format = 0
[board]
tick_ms = 100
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
kept_bytes = 0
"""
NODE = '[[nodes]]\nname = "light-slow"\ntype = "lights:Level"\ninput = "light"\nargs = { time_constants_s = [6.4, 51.2] }\n'


def test_node_instances_are_read_with_their_type_input_and_arguments():
    nodes = parse(BOUNDARY + NODE).nodes
    assert [(n.name, n.type, n.input, n.args) for n in nodes] == [
        ("light-slow", "lights:Level", "light", {"time_constants_s": [6.4, 51.2]})]
    assert parse(BOUNDARY).nodes == ()


@pytest.mark.parametrize("change, refused", [
    (NODE.replace('input = "light"', 'input = "sound"'), "input 'sound'"),
    (NODE.replace('"lights:Level"', '"lights.Level"'), "module:Class"),
    (NODE + NODE, "stated twice"),
    (NODE.replace('name = "light-slow"', 'name = "led"'), "stated twice"),
    (NODE.replace("args = { time_constants_s = [6.4, 51.2] }", 'args = "slow"'), "args"),
])
def test_a_node_instance_is_refused_when_it_cannot_be_built(change, refused):
    with pytest.raises(ValueError, match=refused):
        parse(BOUNDARY + change)


def test_an_input_may_name_its_recording_and_an_output_its_step():
    d = parse(BOUNDARY.replace("stuck_after_s = 300", 'stuck_after_s = 300\nrecording = "light.txt"')
              .replace("rebase_s = 0", "rebase_s = 0\nstep = 0.5"))
    assert (d.input("light").recording, d.output("led").step) == ("light.txt", 0.5)
    with pytest.raises(ValueError, match="step"):
        parse(BOUNDARY.replace("rebase_s = 0", "rebase_s = 0\nstep = 1.5"))


def test_an_output_may_state_its_confirm_step():
    assert parse(BOUNDARY).output("led").confirm_step == 0
    d = parse(BOUNDARY.replace("rebase_s = 0", "rebase_s = 0\nstep = 0.5\nconfirm_step = 0.25"))
    assert d.output("led").confirm_step == 0.25
    for bad in ("-0.1", "1.5"):
        with pytest.raises(ValueError, match="confirm_step"):
            parse(BOUNDARY.replace("rebase_s = 0", f"rebase_s = 0\nconfirm_step = {bad}"))


def test_ids_count_from_1_per_device_the_device_its_nodes_then_its_readers():
    two = BOUNDARY + NODE + NODE.replace("light-slow", "light-quick")
    assert assign_ids(parse(two)) == {"board": 1, "light-slow": 2, "light-quick": 3, "led": 4}


# --- node types ----------------------------------------------------------------------------------------------------

def test_a_node_type_states_what_it_reads_and_gives_a_front():
    with pytest.raises(TypeError, match="reads"):
        class NoReading(NodeV1):                            # noqa: F841
            def sample(self, reading):
                return 0

            def front(self, build):
                return None

    class NoFront(NodeV1):
        reads = Reading("photoresistor", (0, 4095))

        def sample(self, reading):
            return 0

    with pytest.raises(TypeError, match="front"):
        NoFront()


class Linear(NodeV1):
    reads = Reading("photoresistor", (0, 4095))

    def __init__(self, top=255):
        self.top = top

    def sample(self, reading):
        return reading * self.top // 4095

    def front(self, build):
        return LeakyBank((0.2, 1.6), tick_s=build.tick_s)


def test_a_sample_is_tabulated_over_the_inputs_range():
    table = sample_table(Linear(), (0, 4095))
    assert table.dtype == np.uint8 and len(table) == 4096 and (table[0], table[4095]) == (0, 255)
    with pytest.raises(ValueError, match="0 to 255"):
        sample_table(Linear(top=300), (0, 4095))


def test_a_leaky_bank_front_is_a_graph_that_runs_and_calibrates_a_node():
    front, segments = LeakyBank((0.2, 1.6), (1.6,), tick_s=0.1).make()
    assert front.plugin.name == "graph" and segments == leaky_bank.port_segments(front)
    again, _ = leaky_bank.LeakyBank.of(leaky_bank.LeakyBankParams((1, 4), (4,))).make()
    assert again == front and again.blob == front.blob                      # both paths build the same front
    stream = np.array(recording(3, 400)) * 255 // 4095
    experience = stream.astype(np.uint8).reshape(-1, 1, 1)
    units = run_front(front, experience)
    assert sum(u.shape[1] for u in units) == 1 + 2 + 1 and all(u.max() <= LEVEL_TOP for u in units)
    node = build_node(front, segments, experience)
    assert [p.count for p in node.ports] == [1, 2, 1]
    assert isinstance(LeakyBank((0.2,), tick_s=0.1), FrontV1)


# --- a project built from its files -------------------------------------------------------------------------------

def project(tmp_path, nodes_py, toml_extra=NODE, recording_text=None):
    (tmp_path / "lights.py").write_text(textwrap.dedent(nodes_py))
    text = BOUNDARY + toml_extra
    if recording_text is not None:
        (tmp_path / "light.txt").write_text(recording_text)
        text = text.replace("stuck_after_s = 300", 'stuck_after_s = 300\nrecording = "light.txt"')
    (tmp_path / "n3.toml").write_text(text)
    sys.modules.pop("lights", None)
    return tmp_path / "n3.toml"


LEVEL = """
    from n3.v1 import NodeV1, Reading
    from n3.plugins.leaky_bank import LeakyBank

    class Level(NodeV1):
        reads = Reading("photoresistor", (0, 4095))

        def __init__(self, time_constants_s):
            self.time_constants_s = time_constants_s

        def sample(self, reading):
            return reading * 255 // 4095

        def front(self, build):
            return LeakyBank(self.time_constants_s, tick_s=build.tick_s)
"""


def test_an_input_is_fitted_on_its_recording_file(tmp_path):
    text = "# the light, one reading a tick\n" + "\n".join(map(str, recording(3, 600))) + "\n\n"
    path = project(tmp_path, LEVEL.replace("NodeV1, Reading", "NodeV1, Reading  # a helper module may sit beside it"),
                   recording_text=text)
    with pytest.raises(NotStated, match="step"):          # a reader of corrections needs its step
        build_project(path)
    path.write_text(path.read_text().replace("rebase_s = 0", "rebase_s = 0\nstep = 1"))
    (device,) = build_project(path)
    assert (device.name, device.device_id) == ("board", 1)
    assert [(p.name, p.sender_id) for p in (*device.nodes, *device.readers)] == [("light-slow", 2), ("led", 3)]
    assert (device.readers[0].parts.learning.step, device.readers[0].parts.learning.confirm) == (256, 0)
    path.write_text(path.read_text().replace("step = 1", "step = 1\nconfirm_step = 0.25"))
    (device,) = build_project(path)
    assert device.readers[0].parts.learning.confirm == 64
    path.write_text(path.read_text().replace("kept_bytes = 0", "kept_bytes = 65536"))
    with pytest.raises(ValueError, match="confirm_step"):        # a natural reader takes no confirm step
        build_project(path)
    assert set(device.bundles()) == {"light-slow", "led"}
    assert device.nodes[0].parts.policy.change_threshold == 0       # one device: every change of its codes is sent


def test_two_projects_with_modules_of_one_name_each_build_their_own(tmp_path):
    """A type is loaded from its own project's folder, though another project's module of its name was loaded."""
    (tmp_path / "a").mkdir()
    first = project(tmp_path / "a", LEVEL, recording_text="\n".join(map(str, recording(3, 600))) + "\n")
    first.write_text(first.read_text().replace("rebase_s = 0", "rebase_s = 0\nstep = 1"))
    build_project(first)
    second = tmp_path / "b"
    second.mkdir()
    for name in ("light.txt", "n3.toml"):
        (second / name).write_text((first.parent / name).read_text().replace("lights:Level", "lights:Other"))
    (second / "lights.py").write_text(textwrap.dedent(LEVEL) + "\n\nclass Other(Level):\n    pass\n")
    (device,) = build_project(second / "n3.toml")
    assert [p.name for p in device.nodes] == ["light-slow"]


def test_a_project_without_a_recording_says_what_is_missing(tmp_path):
    with pytest.raises(NotStated, match="inputs.light.recording"):
        build_project(project(tmp_path, LEVEL))


@pytest.mark.parametrize("change, refused", [
    (LEVEL.replace('Reading("photoresistor"', 'Reading("camera"'), "reads camera"),
    (LEVEL.replace("(0, 4095))", "(0, 1023))"), "reads"),
    (LEVEL.replace("class Level(NodeV1)", "class Level"), "NodeV1"),
])
def test_a_type_that_does_not_fit_its_instance_is_refused(tmp_path, change, refused):
    with pytest.raises(ValueError, match=refused):
        build_project(project(tmp_path, change), recordings={"light": recording(3, 600)})


def test_the_demo_built_from_its_files_equals_the_demo_built_by_hand():
    """The demo's file and node type against the construction tools/demo.py did by hand, with the same ids."""
    (device,) = build_project(DEMO / "n3.toml", recordings=RECORDINGS)
    deployment, tick = load(DEMO / "n3.toml"), 0.1
    ids = assign_ids(deployment)
    by_hand, parts = {}, []
    for sensor in SENSORS:
        for bank, (taus, jitter) in BANKS.items():
            name = f"{sensor.removeprefix('light-')}-{bank}"
            front, segments = LeakyBank(taus, jitter, tick_s=tick).make()
            to_input = lambda r: int(r) * 255 // 4095  # noqa: E731
            experience = np.array([to_input(r) for r in RECORDINGS[sensor]], np.uint8).reshape(-1, 1, 1)
            node = build_node(front, segments, experience)
            sampler = Sampler(0, np.array([to_input(r) for r in range(4096)], np.uint8))
            parts.append(replace(build.node_parts(deployment, sensor, node, experience, to_input, ids[name]),
                                 sampler=sampler))
            by_hand[name] = node_bundle(parts[-1])
    for output in ("night-light", "reading-light"):
        by_hand[output] = reader_bundle(build.reader_parts(deployment, output, parts, ids[output], step=0))
    assert device.bundles() == by_hand
    assert device.health.inputs == {ids[n.name]: n.input for n in deployment.nodes}


FRAME_BOUNDARY = """
project = "t-cam"
format = 0
[board]
tick_ms = 100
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
step = 0.5
[[feedback]]
output = "scene"
from = "button-1"
[[devices]]
name = "board"
inputs = ["camera", "light"]
outputs = ["scene"]
kept_bytes = 0
[[nodes]]
name = "cam-a"
type = "cams:Mean"
input = "camera"
[[nodes]]
name = "cam-b"
type = "cams:Peak"
input = "camera"
[[nodes]]
name = "light-1"
type = "lights:Level"
input = "light"
args = { time_constants_s = [0.2, 1.6] }
"""

CAMS = """
    from n3.v1 import Frame, FrontV1, NodeV1
    from n3 import ops

    class MeanFront(FrontV1):
        shape = (8, 8, 3)
        def build(self, x):
            return {"view": ops.sum_space(ops.avgpool2(x))}

    class PeakFront(FrontV1):
        shape = (8, 8, 3)
        def build(self, x):
            return {"view": ops.sum_space(ops.avgpool2(ops.maxpool2(x)))}

    class Mean(NodeV1):
        reads = Frame("camera", (8, 8, 3))
        def front(self, build):
            return MeanFront()

    class Peak(NodeV1):
        reads = Frame("camera", (8, 8, 3))
        def front(self, build):
            return PeakFront()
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


def test_a_frame_project_builds_two_camera_nodes_and_one_light_node(tmp_path):
    (device,) = build_project(frame_project(tmp_path), recordings=frame_recordings())
    assert [p.name for p in device.nodes] == ["cam-a", "cam-b", "light-1"]
    assert all(p.parts.sampler is None for p in device.nodes[:2])
    assert device.nodes[2].parts.sampler is not None
    assert all(p.parts.front.declared.state_bytes <= 256 for p in device.nodes)
    assert device.nodes[0].parts.policy.rest_low <= device.nodes[0].parts.policy.rest_high


def test_a_frame_node_type_with_a_sample_is_refused_at_build(tmp_path):
    with pytest.raises(ValueError, match="sample"):
        build_project(frame_project(tmp_path, cams=CAMS.replace("class Peak(NodeV1):", "class Peak(NodeV1):\n"
                                       "        def sample(self, reading):\n            return 1\n    # noqa\n")) , recordings=frame_recordings())


def test_a_frame_node_type_of_another_shape_is_refused_at_build(tmp_path):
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
    with pytest.warns(build.UnitAtCeiling, match=r"node accel-x.*1 of its 2 units \(0\)"):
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


def test_a_project_with_an_output_that_acts_builds_its_reader_from_what_it_states():
    """tools/demo/act.toml: steer acts (decision 65) on the quicker views its reader type hears, night-light decides;
    the device bundle carries each source's kind."""
    from n3.bundle import read_device_bundle
    recordings = {"light-left": recording(1), "light-right": recording(2)}
    (device,) = build_project(DEMO / "act.toml", recordings=recordings, day_ticks=600)
    deployment = load(DEMO / "act.toml")
    ids = assign_ids(deployment)
    steer = next(p.parts for p in device.readers if p.name == "steer")
    quick = [p.parts for p in device.nodes if p.name.endswith("-quick")]
    built = build.reader_parts(deployment, "steer", quick, ids["steer"], step=0)
    assert reader_bundle(steer) == reader_bundle(built) and steer.act is not None
    assert steer.receiver.weights.shape[1] == 1 and not steer.receiver.weights.any()
    bundle = read_device_bundle(device.device_bundle())
    assert bundle.outputs == ("steer", "night-light")
    assert [kind for *_, kind in bundle.feedback] == ["target", "side", "press"]


CAMERA_SIZED = """
project = "sizes"
format = 0
[board]
tick_ms = 100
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

CAMERA_NODE = """
    from n3.v1 import Frame, FrontV1, NodeV1
    from n3 import ops
    import numpy as np

    class WideFront(FrontV1):
        shape = (14, 14, 3)
        def build(self, x):
            small = ops.avgpool2(ops.delay(x))
            index = (np.arange(16) * 8).reshape(16, 1)
            weight = np.full((16, 1), 256)
            return {"view": ops.resample(small, (2, 2, 4), index, weight, 8)}

    class Wide(NodeV1):
        reads = Frame("camera", (14, 14, 3))
        def front(self, build):
            return WideFront()
"""

CAMERA_NODES = "\n".join(
    f'[[nodes]]\nname = "cam-{k}"\ntype = "cams:Wide"\ninput = "camera"\n' for k in range(9))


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
    """Decision 71 part (2): 9 nodes of 16 units whose fronts hold a 588-byte delay, a reader that acts on
    all 9 groups (144 features) and health with commissioning: nothing the old caps refused stops it."""
    (tmp_path / "cams.py").write_text(textwrap.dedent(CAMERA_NODE))
    toml = CAMERA_SIZED + """
[[devices]]
name = "robot"
inputs = ["camera"]
outputs = ["wheel"]
kept_bytes = 131072
""" + "".join(CAMERA_NODES) + "\n"
    (tmp_path / "n3.toml").write_text(toml)
    sys.modules.pop("cams", None)
    (device,) = build_project(tmp_path / "n3.toml", recordings={"camera": camera_big()}, day_ticks=600)
    assert len(device.nodes) == 9 and len(device.readers) == 1
    assert all(p.parts.front.declared.state_bytes > 256 for p in device.nodes)  # a shift of the whole 588-byte frame
    reader = device.readers[0].parts.receiver
    assert (len(reader.group_sizes), sum(reader.group_sizes), len(reader.senders)) == (9, 144, 9)

    from n3.runtime import DeviceLoop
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
    assert len(health_night.health.nodes) == 9
    assert all(line.worth is not None for line in health_night.health.nodes)
    saved = loop.snapshot()
    second = DeviceLoop(device.device_bundle())
    second.load(saved)
    assert second.snapshot() == saved
