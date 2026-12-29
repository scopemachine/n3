"""Reader types (spec/deployment.md, "Reader types"; decision 48): an output names a class inheriting Reader that
says what its reader hears, how it learns and how its readout starts; Reader itself is n³'s standard reader."""
import sys
import textwrap

import numpy as np
import pytest

from n3e.deployment import parse
from n3e.project import build_project
from n3e.reader import EXAMPLES, STEPS
from n3e.runtime import Device
from n3e.v1 import Examples, Reader, Steps
from tests.helpers import on_runtime
from tests.test_project import BOUNDARY, LEVEL, VIEW, recording

TWO_VIEWS = VIEW + VIEW.replace("light-slow", "light-quick").replace("[6.4, 51.2]", "[0.2, 1.6]")


def project(tmp_path, readers_py="", reader_line="", kept=0):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "lights.py").write_text(textwrap.dedent(LEVEL))
    (tmp_path / "readers.py").write_text(textwrap.dedent(readers_py))
    text = (BOUNDARY.replace("rebase_s = 0", f"rebase_s = 0\n{reader_line}")
            .replace("kept_bytes = 0", f"kept_bytes = {kept}") + TWO_VIEWS)
    (tmp_path / "n3.toml").write_text(text)
    for module in ("lights", "readers"):
        sys.modules.pop(module, None)
    return tmp_path / "n3.toml"


def reader_of(path):
    (device,) = build_project(path, recordings={"light": recording(4, 600)})
    return device, device.readers[0].parts


def test_an_output_may_name_its_reader_type_and_arguments():
    output = parse(BOUNDARY.replace("rebase_s = 0", 'rebase_s = 0\nreader = "readers:Slow"\nreader_args = { n = 1 }'))\
        .output("led")
    assert (output.reader, output.reader_args) == ("readers:Slow", {"n": 1})
    assert parse(BOUNDARY.replace("rebase_s = 0", 'rebase_s = 0\nreader = "readers/slow"')).output("led").reader == "readers/slow"
    for unclear in ("readers.Slow", "readers/slow.py", "../slow"):
        with pytest.raises(ValueError, match="path of a Python file"):
            parse(BOUNDARY.replace("rebase_s = 0", f'rebase_s = 0\nreader = "{unclear}"'))
    with pytest.raises(ValueError, match="reader_args"):
        parse(BOUNDARY.replace("rebase_s = 0", 'rebase_s = 0\nreader = "readers:Slow"\nreader_args = 3'))


def test_with_no_reader_type_an_output_gets_the_standard_reader(tmp_path):
    plain, typed = project(tmp_path / "a"), project(tmp_path / "b", "from n3e.v1 import Reader\n\nclass Same(Reader):\n"
                                                                    "    pass\n", 'reader = "readers:Same"')
    assert reader_of(plain)[0].bundles() == reader_of(typed)[0].bundles()


SLOW = """
    from n3e.v1 import Reader

    class Slow(Reader):
        def __init__(self, suffix="-slow"):
            self.suffix = suffix

        def hears(self, build):
            return [name for name in build.views if name.endswith(self.suffix)]
"""


def test_a_reader_type_chooses_the_views_its_reader_hears(tmp_path):
    device, reader = reader_of(project(tmp_path, SLOW, 'reader = "readers:Slow"'))
    slow = next(p.sender_id for p in device.views if p.name == "light-slow")
    assert [s.sender_id for s in reader.receiver.senders] == [slow]
    assert reader.receiver.weights.shape == (device.views[0].parts.calibration.mean.size, 2)


@pytest.mark.parametrize("hears, refused", [("[]", "at least one"), ('["light-slow", "light-slow"]', "once"),
                                            ('["sound"]', "sound")])
def test_a_reader_that_hears_no_view_of_its_device_is_refused(tmp_path, hears, refused):
    readers = f"from n3e.v1 import Reader\n\nclass Odd(Reader):\n    def hears(self, build):\n        return {hears}\n"
    with pytest.raises(ValueError, match=refused):
        reader_of(project(tmp_path, readers, 'reader = "readers:Odd"'))


LEARNS = """
    from n3e.v1 import Examples, Reader, Steps

    class Learns(Reader):
        def __init__(self, kind, confirm=0.0):
            self.kind, self.confirm = kind, confirm

        def learning(self, build):
            if self.kind == "examples":
                return Examples(rebase_s=0)
            return Steps(rebase_s=0, confirm_step=self.confirm)
"""


def test_a_reader_type_chooses_how_its_reader_learns(tmp_path):
    line = 'reader = "readers:Learns"\nreader_args = { kind = "steps", confirm = 0.25 }'
    _, reader = reader_of(project(tmp_path / "c", LEARNS, line, kept=65536))
    assert (reader.learning.kind, reader.learning.confirm) == (STEPS, 64)
    line = 'reader = "readers:Learns"\nreader_args = { kind = "examples" }'
    _, reader = reader_of(project(tmp_path / "n", LEARNS, line, kept=65536))
    assert reader.learning.kind == EXAMPLES
    with pytest.raises(ValueError, match="kept_bytes"):
        reader_of(project(tmp_path / "z", LEARNS, line, kept=0))
    with pytest.raises(ValueError, match="confirm"):
        Steps(confirm_step=1.5)


@pytest.mark.parametrize("stated, chosen, key", [
    ("confirm_step = 0.25", '{ kind = "steps" }', "confirm_step"),
    ("confirm_step = 0", '{ kind = "steps", confirm = 0.25 }', "confirm_step"),       # a 0 that is stated is stated
    ("confirm_step = 0.25", '{ kind = "examples" }', "confirm_step"),
    ("rebase_s = 30", '{ kind = "steps" }', "rebase_s"),
    ("rebase_s = 30", '{ kind = "examples" }', "rebase_s"),
])
def test_a_file_and_a_reader_type_that_say_two_things_of_how_it_learns_are_refused(tmp_path, stated, chosen, key):
    """The type's would be taken, and whoever changes the file would wait for what never comes."""
    path = project(tmp_path, LEARNS, f'reader = "readers:Learns"\nreader_args = {chosen}', kept=65536)
    text = path.read_text()
    path.write_text(text.replace("rebase_s = 0", stated if key == "rebase_s" else f"rebase_s = 0\n{stated}"))
    with pytest.raises(ValueError, match=rf"outputs.led.{key} states .* leave one of them out"):
        reader_of(path)


@pytest.mark.parametrize("stated", ["", "rebase_s = 0", "rebase_s = 0\nconfirm_step = 0.25"])
def test_a_file_that_says_nothing_of_it_or_the_same_leaves_it_to_the_reader_type(tmp_path, stated):
    path = project(tmp_path, LEARNS, 'reader = "readers:Learns"\nreader_args = { kind = "steps", confirm = 0.25 }', kept=65536)
    path.write_text(path.read_text().replace("rebase_s = 0", stated))
    assert reader_of(path)[1].learning.confirm == 64


def test_a_reader_type_may_start_its_readout(tmp_path):
    readers = """
        import numpy as np
        from n3e.v1 import Reader

        class Started(Reader):
            def __init__(self, rows=None):
                self.rows = rows

            def readout(self, build):
                features = self.rows or sum(build.units[n] for n in build.views)
                return np.ones((features, len(build.classes)), np.int8), np.array([5, -5], np.int32)
    """
    _, reader = reader_of(project(tmp_path / "ok", readers, 'reader = "readers:Started"'))
    assert reader.receiver.weights.min() == 1 and list(reader.receiver.bias) == [5, -5]
    with pytest.raises(ValueError, match="features"):
        reader_of(project(tmp_path / "bad", readers, 'reader = "readers:Started"\nreader_args = { rows = 3 }'))


FORESEES = """
    from n3e.v1 import Reader

    foreseen = {}

    class Foresees(Reader):
        def __init__(self, readings, views=("light-slow", "light-quick")):
            self.readings, self.views = readings, views

        def readout(self, build):
            foreseen.update({name: build.features(name, self.readings) for name in self.views})
"""


def foreseeing(tmp_path, args):
    return reader_of(project(tmp_path, FORESEES, f'reader = "readers:Foresees"\nreader_args = {{ {args} }}'))


def test_a_reader_type_sees_what_its_reader_will_hear(tmp_path):
    """Its features are the runtime's own, tick by tick from a fresh start."""
    readings = np.repeat([1200, 4095, 0, 2600, 300], 80)
    device, reader = foreseeing(tmp_path, f"readings = {readings.tolist()}")
    foreseen = np.hstack([sys.modules["readers"].foreseen[p.name] for p in device.views])
    views, reads = [on_runtime(p.parts) for p in device.views], on_runtime(reader)
    loop, heard = Device(1, views=views, readers=[reads]), []
    for reading in readings:
        loop.step({p.sender_id: np.uint8([reading * 255 // 4095]) for p in device.views})
        heard.append(reads.input)
    assert np.ptp(heard, axis=0).all()                  # every unit moved
    assert np.array_equal(foreseen, heard)


@pytest.mark.parametrize("args, refused", [('readings = [0], views = ["sound"]', "sound"), ("readings = [0, 4096]", "4095")])
def test_a_reader_type_is_told_what_it_cannot_foresee(tmp_path, args, refused):
    with pytest.raises(ValueError, match=refused):
        foreseeing(tmp_path, args)


def test_a_reader_type_must_be_a_reader_type(tmp_path):
    with pytest.raises(ValueError, match="Reader"):
        reader_of(project(tmp_path, "class Plain:\n    pass\n", 'reader = "readers:Plain"'))
    assert issubclass(Reader, object) and Examples(0).rebase_s == 0
