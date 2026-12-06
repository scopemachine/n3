"""Reader types (spec/deployment.md, "Reader types"; decision 48): an output names a class inheriting ReaderV1 that
says what its reader hears, how it learns and how its readout starts; ReaderV1 itself is n³'s standard reader."""
import sys
import textwrap

import numpy as np
import pytest

from n3.deployment import parse
from n3.project import build_project
from n3.reader import CORRECTIONS, NATURAL
from n3.v1 import Corrections, Natural, ReaderV1
from tests.test_project import BOUNDARY, LEVEL, NODE, recording

TWO_NODES = NODE + NODE.replace("light-slow", "light-quick").replace("[6.4, 51.2]", "[0.2, 1.6]")


def project(tmp_path, readers_py="", reader_line="", kept=0, step="step = 1"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "lights.py").write_text(textwrap.dedent(LEVEL))
    (tmp_path / "readers.py").write_text(textwrap.dedent(readers_py))
    text = (BOUNDARY.replace("rebase_s = 0", f"rebase_s = 0\n{step}\n{reader_line}")
            .replace("kept_bytes = 0", f"kept_bytes = {kept}") + TWO_NODES)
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
    with pytest.raises(ValueError, match="module:Class"):
        parse(BOUNDARY.replace("rebase_s = 0", 'rebase_s = 0\nreader = "Slow"'))
    with pytest.raises(ValueError, match="reader_args"):
        parse(BOUNDARY.replace("rebase_s = 0", 'rebase_s = 0\nreader = "readers:Slow"\nreader_args = 3'))


def test_with_no_reader_type_an_output_gets_the_standard_reader(tmp_path):
    plain, typed = project(tmp_path / "a"), project(tmp_path / "b", "from n3.v1 import ReaderV1\n\nclass Same(ReaderV1):\n"
                                                                    "    pass\n", 'reader = "readers:Same"')
    assert reader_of(plain)[0].bundles() == reader_of(typed)[0].bundles()


SLOW = """
    from n3.v1 import ReaderV1

    class Slow(ReaderV1):
        def __init__(self, suffix="-slow"):
            self.suffix = suffix

        def hears(self, build):
            return [name for name in build.nodes if name.endswith(self.suffix)]
"""


def test_a_reader_type_chooses_the_nodes_its_reader_hears(tmp_path):
    device, reader = reader_of(project(tmp_path, SLOW, 'reader = "readers:Slow"'))
    slow = next(p.sender_id for p in device.nodes if p.name == "light-slow")
    assert [s.sender_id for s in reader.receiver.senders] == [slow]
    assert reader.receiver.weights.shape == (device.nodes[0].parts.calibration.mean.size, 2)


@pytest.mark.parametrize("hears, refused", [("[]", "at least one"), ('["light-slow", "light-slow"]', "once"),
                                            ('["sound"]', "sound")])
def test_a_reader_that_hears_no_node_of_its_device_is_refused(tmp_path, hears, refused):
    readers = f"from n3.v1 import ReaderV1\n\nclass Odd(ReaderV1):\n    def hears(self, build):\n        return {hears}\n"
    with pytest.raises(ValueError, match=refused):
        reader_of(project(tmp_path, readers, 'reader = "readers:Odd"'))


LEARNS = """
    from n3.v1 import Corrections, Natural, ReaderV1

    class Learns(ReaderV1):
        def __init__(self, kind, step=1.0, confirm=0.0):
            self.kind, self.step, self.confirm = kind, step, confirm

        def learning(self, build):
            if self.kind == "natural":
                return Natural(rebase_s=0)
            return Corrections(self.step, rebase_s=0, confirm_step=self.confirm)
"""


def test_a_reader_type_chooses_how_its_reader_learns(tmp_path):
    line = 'reader = "readers:Learns"\nreader_args = { kind = "corrections", step = 0.5, confirm = 0.25 }'
    _, reader = reader_of(project(tmp_path / "c", LEARNS, line, kept=65536))
    assert (reader.learning.kind, reader.learning.step, reader.learning.confirm) == (CORRECTIONS, 128, 64)
    line = 'reader = "readers:Learns"\nreader_args = { kind = "natural" }'
    _, reader = reader_of(project(tmp_path / "n", LEARNS, line, kept=65536))
    assert reader.learning.kind == NATURAL
    with pytest.raises(ValueError, match="kept_bytes"):
        reader_of(project(tmp_path / "z", LEARNS, line, kept=0))
    with pytest.raises(ValueError, match="step"):
        Corrections(1.5, rebase_s=0)
    with pytest.raises(ValueError, match="confirm"):
        Corrections(0.5, rebase_s=0, confirm_step=1.5)


def test_a_reader_type_may_start_its_readout(tmp_path):
    readers = """
        import numpy as np
        from n3.v1 import ReaderV1

        class Started(ReaderV1):
            def __init__(self, rows=None):
                self.rows = rows

            def readout(self, build):
                features = self.rows or sum(build.units[n] for n in build.nodes)
                return np.ones((features, len(build.classes)), np.int8), np.array([5, -5], np.int32)
    """
    _, reader = reader_of(project(tmp_path / "ok", readers, 'reader = "readers:Started"'))
    assert reader.receiver.weights.min() == 1 and list(reader.receiver.bias) == [5, -5]
    with pytest.raises(ValueError, match="features"):
        reader_of(project(tmp_path / "bad", readers, 'reader = "readers:Started"\nreader_args = { rows = 3 }'))


def test_a_reader_type_must_be_a_reader_type(tmp_path):
    with pytest.raises(ValueError, match="ReaderV1"):
        reader_of(project(tmp_path, "class Plain:\n    pass\n", 'reader = "readers:Plain"'))
    assert issubclass(ReaderV1, object) and Natural(0).rebase_s == 0
    assert np.isclose(Corrections(0.25, rebase_s=0).step, 0.25)
