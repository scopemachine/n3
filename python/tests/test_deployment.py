"""spec/deployment.md: what a project states, read by n³'s tools; the project's own keys are left alone."""
import pytest

from n3.deployment import NotStated, parse

LIGHT = """
project = "light-habit"
format = 0

[board]
name = "smart-lights"
target = "esp32s3"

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
    assert (d.project, d.board.target) == ("light-habit", "esp32s3")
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
    (("format = 0", "format = 1"), "format"),
    (('project = "light-habit"\n', ""), "project"),
    (('target = "esp32s3"', ""), "target"),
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
    text = LIGHT.replace('target = "esp32s3"', 'target = "esp32s3"\ntick_ms = 50\nworst_tick_ms = 76')
    with pytest.raises(ValueError, match="worst_tick_ms"):
        parse(text)
