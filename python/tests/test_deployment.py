"""spec/deployment.md: what a project states, read by n³'s tools; the project's own keys are left alone."""
import pytest

from n3e.deployment import FORMAT, MovedKey, NotStated, parse

LIGHT = """
project = "light-habit"
format = 0

[board]
name = "smart-lights"

[needs]

[[inputs]]
name = "light"
kind = "photoresistor"
gpio = 8
range = [0, 4095]
rest = [0, 5]
stuck_after_s = 300

[[leds]]
gpio = 6
"""


def test_a_project_states_its_board_and_inputs():
    d = parse(LIGHT)
    assert d.project == "light-habit"
    light, = d.inputs
    assert (light.name, light.kind, light.range, light.rest, light.stuck_after_s) == (
        "light", "photoresistor", (0, 4095), (0, 5), 300)


def test_what_is_not_stated_is_none_and_requiring_it_names_the_key():
    d = parse(LIGHT)
    assert d.board.tick_ms is None and d.needs.reaction_s is None
    with pytest.raises(NotStated, match=r"needs\.reaction_s.*alarm"):
        d.needs.require("reaction_s", "the alarm's window and hold")


def test_the_projects_own_keys_are_left_alone():
    d = parse(LIGHT)
    assert not hasattr(d, "leds") and not hasattr(d.inputs[0], "gpio")


def test_an_input_finds_by_name():
    assert parse(LIGHT).input("light").kind == "photoresistor"
    with pytest.raises(KeyError):
        parse(LIGHT).input("sound")


@pytest.mark.parametrize("change, message", [
    (('project = "light-habit"\n', ""), "project"),
    (("rest = [0, 5]", "rest = [5, 0]"), "rest"),
    (("rest = [0, 5]", "rest = [0, 5000]"), "rest"),
    (("range = [0, 4095]", 'range = "all"'), "range"),
    (("stuck_after_s = 300", "stuck_after_s = 0"), "stuck_after_s"),
    (("stuck_after_s = 300", 'stuck_after_s = "5 min"'), "stuck_after_s"),
    (('kind = "photoresistor"', 'kind = "photoresistor"\n[[inputs]]\nname = "light"\nkind = "lamp"'), "light"),
])
def test_what_a_project_states_wrongly_is_refused(change, message):
    with pytest.raises(ValueError, match=message):
        parse(LIGHT.replace(*change))


def test_a_measured_worst_tick_must_fit_the_tick():
    text = LIGHT.replace('name = "smart-lights"', 'name = "smart-lights"\ntick_ms = 50\nworst_tick_ms = 76')
    with pytest.raises(ValueError, match="worst_tick_ms"):
        parse(text)


BOUNDARY = LIGHT + """
[[outputs]]
name = "led-1"
classes = ["off", "on"]
rebase_s = 600

[[outputs]]
name = "led-2"
classes = ["off", "on"]
rebase_s = 0

[[feedback]]
output = "led-1"
from = "button-1"

[health]
commissioning_s = 604800

[[devices]]
name = "board-a"
inputs = ["light"]
outputs = ["led-1", "led-2"]
bytes = 65536
kept_bytes = 131072
"""


def test_a_project_states_its_boundary():
    d = parse(BOUNDARY)
    assert [(o.name, o.classes, o.rebase_s) for o in d.outputs] == [("led-1", ("off", "on"), 600),
                                                                    ("led-2", ("off", "on"), 0)]
    fb, = d.feedback
    assert (fb.output, fb.source, fb.kind) == ("led-1", "button-1", "press")
    assert d.health.commissioning_s == 604800
    board, = d.devices
    assert (board.name, board.inputs, board.outputs) == ("board-a", ("light",), ("led-1", "led-2"))
    assert (board.bytes, board.kept_bytes) == (65536, 131072)
    assert d.output("led-2").classes == ("off", "on") and d.device_of("led-1") is board


def test_a_source_may_name_the_class_its_press_teaches():
    assert parse(BOUNDARY.replace('from = "button-1"', 'from = "button-1"\nclass = "on"')).feedback[0].class_ == "on"
    assert parse(BOUNDARY).feedback[0].class_ is None                 # a press says "wrong"


def test_a_boundary_not_stated_is_absent():
    d = parse(LIGHT)
    assert d.outputs == () and d.feedback == () and d.devices is None
    assert parse(BOUNDARY.replace("rebase_s = 600\n", "")).output("led-1").rebase_s is None
    assert d.health.commissioning_s is None
    with pytest.raises(NotStated, match=r"health\.commissioning_s.*baseline"):
        d.health.require("commissioning_s", "each node's healthy baseline")


def test_health_mute_is_night_or_day_and_needs_health():
    assert parse(BOUNDARY.replace('commissioning_s = 604800', 'commissioning_s = 604800\nmute = "night"')).health.mute == "night"
    assert parse(BOUNDARY.replace('commissioning_s = 604800', 'commissioning_s = 604800\nmute = "day"')).health.mute == "day"
    assert parse(BOUNDARY).health.mute is None
    with pytest.raises(ValueError, match="health.mute"):
        parse(BOUNDARY.replace('commissioning_s = 604800', 'commissioning_s = 604800\nmute = "sometimes"'))
    with pytest.raises(ValueError, match="health.mute"):
        parse(BOUNDARY.replace("commissioning_s = 604800\n", 'mute = "night"\n'))
    with pytest.raises(ValueError, match="health.mute"):
        parse(BOUNDARY.replace('commissioning_s = 604800', 'commissioning_s = 604800\nmute = 1'))


def test_what_is_not_stated_of_a_device_names_the_device():
    d = parse(BOUNDARY.replace("kept_bytes = 131072\n", ""))
    with pytest.raises(NotStated, match=r"devices\.board-a\.kept_bytes"):
        d.devices[0].require("kept_bytes", "how its readers learn")


def test_a_device_may_keep_nothing_across_nights():
    assert parse(BOUNDARY.replace("kept_bytes = 131072", "kept_bytes = 0")).devices[0].kept_bytes == 0


@pytest.mark.parametrize("change, message", [
    (('classes = ["off", "on"]\nrebase_s = 600', 'classes = ["off"]\nrebase_s = 600'), "classes"),
    (('classes = ["off", "on"]\nrebase_s = 600', 'classes = ["on", "on"]\nrebase_s = 600'), "classes"),
    (('name = "led-2"', 'name = "led-1"'), "led-1"),
    (('output = "led-1"', 'output = "led-3"'), "led-3"),
    (('from = "button-1"', 'from = ""'), "from"),
    (('from = "button-1"', 'from = "button-1"\nclass = "dim"'), "dim"),
    (('from = "button-1"', 'from = "button-1"\nclass = 1'), "class"),
    (('classes = ["off", "on"]\nrebase_s = 600', 'classes = ["off", "dim", "on"]\nrebase_s = 600'), "wrong"),
    (("rebase_s = 600", "rebase_s = -1"), "rebase_s"),
    (("rebase_s = 600", 'rebase_s = "ten minutes"'), "rebase_s"),
    (("commissioning_s = 604800", 'commissioning_s = "a week"'), "commissioning_s"),
    (('inputs = ["light"]', 'inputs = ["sound"]'), "sound"),
    (('outputs = ["led-1", "led-2"]', 'outputs = ["led-1"]'), "led-2"),
    (('outputs = ["led-1", "led-2"]', 'outputs = ["led-1", "led-2", "led-2"]'), "led-2"),
    (("bytes = 65536", "bytes = 0"), "bytes"),
    (("bytes = 65536", "bytes = 1.5"), "bytes"),
    (("kept_bytes = 131072", "kept_bytes = -1"), "kept_bytes"),
])
def test_a_boundary_stated_wrongly_is_refused(change, message):
    with pytest.raises(ValueError, match=message):
        parse(BOUNDARY.replace(*change))


def test_an_output_needs_an_input_to_serve_it():
    no_input = BOUNDARY.replace('[[inputs]]\nname = "light"', '[[sensors]]\nname = "light"')
    no_input = no_input.replace('inputs = ["light"]\n', "")
    with pytest.raises(ValueError, match="no input"):
        parse(no_input)


def test_an_input_or_output_sits_on_one_device():
    second = BOUNDARY + '\n[[devices]]\nname = "board-b"\noutputs = ["led-2"]\n'
    with pytest.raises(ValueError, match="led-2.*two devices"):
        parse(second)


FRAME = """
project = "cam-bot"
format = 0
[[inputs]]
name = "camera"
kind = "camera"
shape = [8, 8, 3]
rest = [0, 10]
stuck_after_s = 100
"""


def test_a_frame_input_states_its_shape_not_its_range():
    d = parse(FRAME)
    camera, = d.inputs
    assert (camera.kind, camera.shape, camera.range, camera.rest) == ("camera", (8, 8, 3), None, (0, 10))
    assert parse(FRAME.replace("shape = [8, 8, 3]\n", "range = [0, 255]\n")).input("camera").shape is None


@pytest.mark.parametrize("change, message", [
    (("shape = [8, 8, 3]", "shape = [8, 8, 3]\nrange = [0, 255]"), "range"),
    (("shape = [8, 8, 3]", "shape = [8, 8, 0]"), "shape"),
    (("shape = [8, 8, 3]", "shape = [0, 8, 3]"), "shape"),
    (("shape = [8, 8, 3]", "shape = [8, 8]"), "shape"),
    (("shape = [8, 8, 3]", "shape = [8, 8, 65536]"), "shape"),
    (("shape = [8, 8, 3]", "shape = [8, 8, 3.5]"), "shape"),
    (("shape = [8, 8, 3]", 'shape = "all"'), "shape"),
    (("rest = [0, 10]", "rest = [0, 256]"), "rest"),
])
def test_a_frame_input_is_refused_when_it_states_the_wrong_keys(change, message):
    with pytest.raises(ValueError, match=message):
        parse(FRAME.replace(*change))


def test_a_reading_input_needs_its_range():
    with pytest.raises(ValueError, match="range"):
        parse(FRAME.replace('kind = "camera"\nshape = [8, 8, 3]', 'kind = "photoresistor"'))


@pytest.mark.parametrize("format_, message", [
    ("1", r"format 1 is newer than this n³ reads \(0\)"),
    ("-1", "format"),
    ('"0"', "format"),
    ("0.0", "format"),
    ("true", "format"),
])
def test_a_format_newer_than_the_builder_or_not_a_version_is_refused(format_, message):
    with pytest.raises(ValueError, match=message):
        parse(LIGHT.replace("format = 0", f"format = {format_}"))


def test_the_format_is_required_and_is_0_while_pre_alpha():
    with pytest.raises(ValueError, match="format"):
        parse(LIGHT.replace("format = 0\n", ""))
    assert FORMAT == 0                                                   # changed in place (decision 19)


MOVED = [                                                                # decision 74: key, where, what it moved to
    ("board.target", ('name = "smart-lights"', 'name = "smart-lights"\ntarget = "esp32s3"'), "firmware's build"),
    ("health.report", ("commissioning_s = 604800", 'commissioning_s = 604800\nreport = "usb-log"'), "firmware"),
    ("feedback.per_day", ('from = "button-1"', 'from = "button-1"\nper_day = 3'), "n3_device_reset"),
    ("devices.tick_share", ("bytes = 65536", "bytes = 65536\ntick_share = 0.2"), "tick budget"),
]


@pytest.mark.parametrize("key, change, home", MOVED)
def test_a_key_n3_no_longer_reads_is_left_alone_with_a_warning_naming_its_home(key, change, home):
    with pytest.warns(MovedKey, match=rf"{key}.*{home}"):
        d = parse(BOUNDARY.replace(*change))
    assert d == parse(BOUNDARY)


def test_a_moved_key_warns_once_however_often_it_is_stated_and_even_stated_wrongly():
    twice = BOUNDARY.replace('from = "button-1"', 'from = "button-1"\nper_day = 0') + (
        '\n[[feedback]]\noutput = "led-2"\nfrom = "button-2"\nper_day = "a few"\n')
    with pytest.warns(MovedKey) as warned:
        parse(twice)
    assert len(warned) == 1


def test_a_file_that_states_no_moved_key_warns_nothing(recwarn):
    parse(BOUNDARY)
    assert not [w for w in recwarn if issubclass(w.category, MovedKey)]
