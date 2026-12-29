"""An intake whose computation is C of the project's own, its core (spec/deployment.md, "Intakes"; front.md, 8): the class
says how many it takes, gives and keeps and what it is told; the C has the same names in its struct; n³ holds the two to
each other, compiles, runs and finds the scales. The project here (outside/project) is written as one outside n³ would be."""
import re
import sys
from pathlib import Path

import numpy as np
import pytest

from n3e import core, front
from n3e.front import FrontError, open_front, run_front
from n3e.view import view_codes
from n3e.project import build_project
from n3e.v1 import Frame, Intake, IntakeBuild, Reading, ops

ROOT = Path(__file__).resolve().parents[2]
PROJECT = Path(__file__).resolve().parent / "outside" / "project"
HOLDS_C = (PROJECT / "intakes" / "holds.c").read_text()
AT = IntakeBuild(0.1, "pads", None)


def intake(folder, source, name="held", **stated):
    """An intake whose class stands in `folder` with its core, `source`, beside it."""
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.c").write_text(source)
    (folder / f"{name}.py").write_text("from n3e.v1 import Intake\n\n\nclass Made(Intake):\n"
                                       f"    core = \"{name}.c\"\n")
    sys.modules.pop(name, None)
    sys.path.insert(0, str(folder))
    try:
        made = __import__(name).Made()
    finally:
        sys.path.remove(str(folder))
    vars(made).update({"takes": Frame("touch", (1, 4, 1)), **stated})
    return made


HELD = dict(gives={"pressure": 4, "held": 4}, keeps={"ticks": 4}, fades={"ticks": 1}, settings={"longest": 60})
HELD_C = HOLDS_C.replace("holds", "held")
PRESSED = np.zeros((40, 1, 4, 1), np.uint8)
PRESSED[:30] = 200


# --- a project's intake, from its name in n3.toml -------------------------------------------------------------------

def test_a_project_brings_its_own_c_with_nothing_but_its_name():
    (device,) = build_project(PROJECT / "n3.toml")
    computation = device.views[0].parts.front
    assert computation.runs.name == "holds"
    pressed = np.zeros((12, 1, 4, 1), np.uint8)
    pressed[2:, 0, 1] = 80
    (units,) = run_front(computation, pressed)
    assert units[-1].tolist() == [0, 80, 0, 0, 0, 10, 0, 0]           # held for ten ticks, as hard as 80


def test_units_of_one_name_share_a_scale_on_which_the_most_they_did_reads_highest():
    """The project's holds reach 30 ticks where a pressure reaches 255: each on its own scale, both read 15 at most."""
    (device,) = build_project(PROJECT / "n3.toml")
    pressure, held = device.views[0].parts.ports[0].segments
    assert (pressure.count, held.count) == (4, 4)
    assert (round(255 * pressure.mult / 2 ** pressure.shift), round(30 * held.mult / 2 ** held.shift)) == (15, 15)


def test_past_the_most_it_did_growing_up_a_unit_reads_the_same_highest(tmp_path):
    """What n³ cuts there changes no code: a longer hold than any of its youth already read 15."""
    grown, segments = intake(tmp_path, HELD_C, **HELD).front(AT).made_on(PRESSED)
    longer = np.full((60, 1, 4, 1), 200, np.uint8)
    (units,) = run_front(grown, longer)
    assert units[-1].tolist() == [200] * 4 + [30] * 4 and units[9, 4] == 10
    (held,) = [s for s in segments[0] if s[1] == 1 / 30]
    assert held[0] == 4


def test_units_that_never_move_while_it_grows_up_have_no_scale(tmp_path):
    with pytest.raises(ValueError, match="Made.*'pressure'.*experience"):
        intake(tmp_path, HELD_C, **HELD).front(AT).made_on(np.zeros_like(PRESSED))


def test_an_intake_is_tried_on_inputs_and_answers_by_name(tmp_path):
    answers = intake(tmp_path, HELD_C, **HELD).try_on(PRESSED, tick_s=0.1)
    assert list(answers) == ["pressure", "held"]
    assert answers["held"][[0, 29, 30], 2].tolist() == [1, 30, 0] and answers["pressure"][5].tolist() == [200] * 4


# --- what the class states is what the C reads ----------------------------------------------------------------------

KINDS = {"i8": -5, "u8": 250, "i16": -300, "u16": 65000, "i32": -70000, "u32": 4_000_000_000}
EVERY = {**KINDS, "yes": True, "none": [], **{f"{kind}s": [1, value, 3] for kind, value in KINDS.items()}}
EVERY_C = """
#include "n3_core.h"

typedef struct {
    %s
    uint8_t yes;
    %s
    n3_i32s_t none;
    n3_kept_i64s_t far;
    n3_kept_i8s_t near;
    n3_units_t same, ticks;
} every_t;

#define IS(what) e->same.at[k++] = (what)

static void step(const every_t *e, const n3_frame_t *takes)
{
    uint32_t k = 0;
    IS(e->i8 == -5 && e->u8 == 250 && e->i16 == -300 && e->u16 == 65000);
    IS(e->i32 == -70000 && e->u32 == 4000000000u && e->yes == 1);
    IS(e->i8s.count == 3 && e->i8s.at[1] == -5 && e->i8s.at[2] == 3 && e->u8s.at[1] == 250 && e->u8s.at[2] == 3);
    IS(e->i16s.count == 3 && e->i16s.at[1] == -300 && e->i16s.at[2] == 3 && e->u16s.at[1] == 65000);
    IS(e->i32s.at[0] == 1 && e->i32s.at[1] == -70000 && e->u32s.at[1] == 4000000000u && e->u32s.at[2] == 3);
    IS(e->none.count == 0);
    IS(takes->count == 6 && takes->height == 2 && takes->width == 3 && takes->channels == 1 && takes->at[5] == 6);
    e->far.at[0] += 1;
    IS(e->far.count == 1 && e->far.at[0] > 5000000000);
    e->ticks.at[0] = (int32_t)(e->far.at[0] - 5000000000);
    e->near.at[2] = (int8_t)(e->near.at[2] - 1);
    e->ticks.at[1] = 10 + e->near.at[2];
}

N3_CORE(every_t) every_core = {.step = step};
""" % (" ".join(f"{kind.replace('i', 'int', 1) if kind[0] == 'i' else kind.replace('u', 'uint')}_t {kind};" for kind in KINDS),
       " ".join(f"n3_{kind}s_t {kind}s;" for kind in KINDS))


def every_kind(folder, **stated):
    return intake(folder, EVERY_C, "every", **{**dict(takes=Frame("touch", (2, 3, 1)), settings=EVERY, gives={"same": 8, "ticks": 2},
                                                      keeps={"far": [5_000_000_000], "near": [0, 0, -3]}, fades={"far": None, "near": 2.5}),
                                             **stated})


def test_every_kind_of_number_reaches_the_c_and_what_it_keeps_starts_as_stated(tmp_path):
    frames = np.tile(np.arange(1, 7, dtype=np.uint8).reshape(1, 2, 3, 1), (4, 1, 1, 1))
    answers = every_kind(tmp_path).try_on(frames, tick_s=0.1)
    assert answers["same"].all()
    assert answers["ticks"].tolist() == [[1, 6], [2, 5], [3, 4], [4, 3]]


LEAST_C = """
#include "n3_core.h"
typedef struct { n3_units_t first; } least_t;
static void step(const least_t *least, const n3_frame_t *takes) { least->first.at[0] = takes->at[0]; }
N3_CORE(least_t) least_core = {.step = step};
"""


def test_a_core_that_is_told_and_keeps_nothing_says_nothing_of_it(tmp_path):
    least = intake(tmp_path, LEAST_C, "least", gives={"first": 1})
    assert least.try_on(PRESSED, tick_s=0.1)["first"][:, 0].tolist() == [200] * 30 + [0] * 10
    assert least.front(AT).make()[0].declared.state_bytes == 0


def test_two_of_an_intake_differ_in_size_and_share_their_c(tmp_path):
    made = intake(tmp_path, HELD_C, **HELD)
    four = made.front(AT).make()[0]
    vars(made).update(takes=Frame("touch", (1, 2, 1)), gives={"pressure": 2, "held": 2}, keeps={"ticks": 2})
    two = made.front(AT).make()[0]
    assert two.runs is four.runs and (two.declared.ports[0].units, four.declared.ports[0].units) == (4, 8)
    assert run_front(two, np.full((3, 1, 2, 1), 7, np.uint8))[0][-1].tolist() == [7, 7, 3, 3]


def test_more_names_than_a_port_has_scales_take_another_port(tmp_path):
    names = [f"n{k}" for k in range(6)]
    writes = " ".join(f"m->{n}.at[0] = takes->at[0] / {k + 1};" for k, n in enumerate(names))
    many = intake(tmp_path, f"""
#include "n3_core.h"
typedef struct {{ n3_units_t {", ".join(names)}; }} many_t;
static void step(const many_t *m, const n3_frame_t *takes) {{ {writes} }}
N3_CORE(many_t) many_core = {{.step = step}};
""", "many", gives=dict.fromkeys(names, 1))
    made, segments = many.front(AT).made_on(PRESSED)
    assert [len(s) for s in segments] == [4, 2] and [p.units for p in made.declared.ports] == [4, 2]
    assert [v[0, 0] for v in many.try_on(PRESSED, tick_s=0.1).values()] == [200, 100, 66, 50, 40, 33]


# --- what is refused, and in whose words ----------------------------------------------------------------------------

@pytest.mark.parametrize("stated, refused", [
    ({"gives": None}, "held.c has 'pressure' to give, which Made does not state"),
    ({"gives": {"pressure": 4, "held": 0}}, "Made gives 'held'.*at least 1"), ({"gives": {"pressure": 4, "held": 1.5}}, "'held'"),
    ({"gives": {"pressure": 4, "held": 4, "more": 1}}, "Made gives 'more', which held.c does not have"),
    ({"takes": None}, "Made.*takes"), ({"settings": {}}, "held.c has the setting 'longest', which Made does not state"),
    ({"settings": {"longest": 0.5}}, "longest.*whole"), ({"settings": {"longest": 2 ** 31}}, "longest.*int32.*2147483648"),
    ({"settings": {"longest": [1, 2]}}, "longest.*a number in the core"), ({"settings": 3}, "settings.*name"),
    ({"keeps": {"ticks": [0, 0, 0, 65536]}}, "ticks.*uint16"), ({"keeps": {"ticks": 0}}, "ticks.*at least 1"),
    ({"keeps": {"ticks": 3}}, "held.c refuses.*every pad"),
    ({"fades": None}, "Made keeps 'ticks'.*fades.*seconds.*0.*None"), ({"fades": {}}, "Made keeps 'ticks'.*fades"),
    ({"fades": {"ticks": 1, "more": 1}}, "Made fades 'more', which it does not keep"), ({"fades": 1}, "fades.*name"),
    *(({"fades": {"ticks": wrong}}, "fades 'ticks'.*seconds") for wrong in (-1, "1", True, float("nan"), float("inf")))])
def test_what_the_class_and_its_c_do_not_agree_on_is_said_by_name(tmp_path, stated, refused):
    with pytest.raises(ValueError, match=refused):
        intake(tmp_path, HELD_C, **{**HELD, **stated}).front(AT).make()


def test_the_core_says_what_is_wrong_with_its_settings_and_is_heard(tmp_path):
    with pytest.raises(ValueError, match="held.c refuses what Made states: a hold is counted to at least one tick"):
        intake(tmp_path, HELD_C, **{**HELD, "settings": {"longest": 0}}).front(AT).make()


@pytest.mark.parametrize("old, new, refused", [
    pytest.param("int32_t longest;", "float longest;", "held_t.*'float longest'.*int32_t", id="not a whole number"),
    pytest.param("int32_t longest;", "int32_t longest[2];", r"held_t.*'int32_t longest\[2\]'", id="a C array"),
    pytest.param("int32_t longest;", "int64_t longest;", "held_t.*'int64_t longest'", id="a setting wider than a setting"),
    pytest.param("int32_t longest;", "#define X\n int32_t longest;", "held_t.*#define", id="more than members"),
    pytest.param("n3_units_t pressure, held;", "n3_kept_i32s_t pressure, held;", "held_t.*n3_units_t.*gives", id="gives nothing"),
    pytest.param("int32_t longest;", " ".join(f"int8_t s{k};" for k in range(30)), "33 members.*32", id="too many"),
    pytest.param("} held_t;", "} other_t;\ntypedef other_t held_t;", "held.c.*typedef struct.*held_t", id="another struct"),
    pytest.param("N3_CORE(held_t) held_core = {", "static const int held_core[] = {", "held.c.*N3_CORE.*held_core", id="not declared"),
    pytest.param("N3_CORE(held_t) held_core = {", "N3_CORE(held_t) core = {", "held.c.*held_core.*'core'", id="under another name"),
    pytest.param("    .step = held_step,\n", "", "(?s)does not compile.*held_step", id="its step left out"),
    pytest.param("    .refusal = held_refuses,\n", "", "(?s)does not compile.*held_refuses", id="its refusal left out"),
    pytest.param(".refusal = ", ".refusl = ", "(?s)does not compile.*refusl", id="a field misspelt"),
    pytest.param("(const held_t *held, const n3_frame_t *takes)\n{\n    uint32_t", "(const n3_frame_t *takes, const held_t *held)"
                 "\n{\n    uint32_t", "(?s)does not compile.*step", id="its arguments the other way round")])
def test_c_that_n3_cannot_run_is_told_what_is_wrong(tmp_path, old, new, refused):
    assert HELD_C.count(old) == 1
    with pytest.raises(ValueError, match=refused):
        intake(tmp_path, HELD_C.replace(old, new), **HELD).front(AT).make()


def test_what_nothing_reads_is_refused():
    """n³'s own operations say themselves what a gap does to them (ops.md)."""
    class Steady(Slow):
        fades = {"level": 1}
    with pytest.raises(ValueError, match="Steady states fades, which only a core in C reads"):
        Steady().front(AT)


def test_a_core_that_does_nothing_on_a_tick_is_refused(tmp_path):
    """Its struct stands and it compiles, so nothing else would say it."""
    idle = """
#include "n3_core.h"
typedef struct { n3_units_t first; } idle_t;
N3_CORE(idle_t) idle_core = {.refusal = NULL};
"""
    with pytest.raises(ValueError, match="idle.c refuses.*step"):
        intake(tmp_path, idle, "idle", gives={"first": 1}).front(AT).make()


def test_its_struct_and_functions_have_the_names_their_author_gave(tmp_path):
    named = HELD_C.replace("held_t", "pads_t").replace("held_step", "one_tick").replace("held_refuses", "why_not")
    assert intake(tmp_path, named, **HELD).try_on(PRESSED, tick_s=0.1)["held"][29, 0] == 30


def test_a_struct_is_read_past_its_comments_and_however_it_is_laid_out(tmp_path):
    """The member a comment holds is none, and one line of several is each of them."""
    laid_out = HELD_C.replace("    int32_t longest;\n", "    /* int8_t old; } held_t; */ int32_t // n3_units_t none;\n longest ;")\
        .replace("typedef struct {", "/* typedef struct { */ typedef struct held\n{").replace("pressure, held;", "pressure , held ;")
    answers = intake(tmp_path, laid_out, **HELD).try_on(PRESSED, tick_s=0.1)
    assert list(answers) == ["pressure", "held"] and answers["held"][29, 0] == 30


def test_a_core_not_written_yet_is_named(tmp_path):
    made = intake(tmp_path, HELD_C, **HELD)
    (tmp_path / "held.c").unlink()
    with pytest.raises(ValueError, match="held.c is not there"):
        made.front(AT).make()


def test_a_unit_below_zero_fails_the_step(tmp_path):
    below = intake(tmp_path, HELD_C.replace("= takes->at[k];", "= takes->at[k] - 100;"), **HELD)
    with pytest.raises(FrontError):
        below.try_on(PRESSED, tick_s=0.1)


def test_a_machine_without_a_c_compiler_is_told_so(tmp_path, monkeypatch):
    monkeypatch.setenv("CC", "no-such-cc")
    with pytest.raises(ValueError, match="held.c.*no-such-cc"):
        intake(tmp_path, HELD_C + "\n/* not compiled before */\n", **HELD).front(AT).make()


def test_a_core_takes_the_headers_it_includes_and_no_neighbours(tmp_path):
    (tmp_path / "step.h").write_text('#include "size.h"\n#define STEP SIZE\n')
    (tmp_path / "size.h").write_text("#define SIZE 1\n")
    (tmp_path / "neighbour.h").write_text("#define SIZE 2\n")
    made = intake(tmp_path, HELD_C.replace("#include", '#include "step.h"\n#include', 1), **HELD).front(AT).make()[0]
    assert sorted(made.runs.files) == ["held.c", "size.h", "step.h"]


def test_a_core_that_leans_on_a_file_elsewhere_is_refused_here_and_not_by_the_firmwares_compiler(tmp_path):
    (tmp_path / "shared.h").write_text("#define NOTHING 0\n")
    with pytest.raises(ValueError, match="held.c.*../shared.h.*beside"):
        intake(tmp_path / "part", '#include "../shared.h"\n' + HELD_C, **HELD).front(AT).make()


@pytest.mark.parametrize("name", ["n3_view", "graph", "a_name_of_more_than_twenty_four"])
def test_a_core_whose_name_would_stand_for_something_else_is_refused(tmp_path, name):
    with pytest.raises(ValueError, match=name):
        intake(tmp_path, HOLDS_C.replace("holds", name), name, **HELD).front(AT).make()


def test_c_that_changed_is_another_version_and_both_run_as_written(tmp_path):
    before = intake(tmp_path, HELD_C, **HELD)
    first = before.front(AT).make()[0]
    after = intake(tmp_path, HELD_C.replace("= takes->at[k];", "= 255 - takes->at[k];"), **HELD).front(AT).make()[0]
    assert first.runs.name == after.runs.name and first.runs.version != after.runs.version
    assert [run_front(f, PRESSED)[0][0, 0] for f in (first, after)] == [200, 55]


def test_a_blob_cut_or_padded_anywhere_is_refused_by_the_c_side(tmp_path):
    made = every_kind(tmp_path).front(AT).make()[0]
    for blob in (*(made.blob[:n] for n in range(len(made.blob))), made.blob + b"\0", made.blob + bytes(4)):
        with pytest.raises(ValueError):
            open_front(made.runs.name, made.runs.version, blob)


def test_a_forged_blob_never_reads_past_its_end(tmp_path):
    """Any word of it replaced: refused, or run within the memory it declares (the sanitised build looks)."""
    made = intake(tmp_path, HELD_C, **HELD).front(AT).make()[0]
    opened = 0
    for at in range(0, len(made.blob), 4):
        for word in (0, 1, 3, 5, 1025, 65536, 2 ** 31, 2 ** 32 - 1):
            forged = made.blob[:at] + word.to_bytes(4, "little") + made.blob[at + 4:]
            try:
                other = open_front(made.runs.name, made.runs.version, forged)
            except ValueError:
                continue
            opened += 1
            if other.declared.state_bytes < 1 << 20 and np.prod(other.declared.input_shape) < 1 << 20:
                assert len(front.start_front(other)) == other.declared.state_bytes
    assert opened


def test_its_warnings_are_the_runtimes_own_so_a_firmware_compiles_what_the_build_took():
    makefile = (ROOT / "runtime" / "Makefile").read_text()
    flags = re.search(r"^WARNINGS := (.+)$", makefile, re.M).group(1).split()
    cmake = re.search(r"set\(N3_WARNINGS ([^)]+)\)", (ROOT / "runtime" / "n3_flags.cmake").read_text()).group(1).split()
    assert list(core.WARNINGS) == flags and set(flags) <= set(cmake)


# --- an intake of n³'s own operations -------------------------------------------------------------------------------

class Slow(Intake):
    takes = Reading("photoresistor", (0, 4095))

    def sample(self, reading):
        return reading // 16

    def runs(self, x, build):
        return {"level": ops.leaky(ops.scale(x, 8), round(build.tick_s * 40))}


def test_an_intake_runs_n3s_operations_and_needs_no_c():
    made, segments = Slow().front(AT).make()
    assert made.runs.name == "graph" and segments == (((1, 1 / 256, 255 * 256),),)
    assert Slow().try_on([1600] * 200, tick_s=0.1)["level"][-1].tolist() == [100 * 256]     # a steady input is its own mean


def test_an_intake_states_one_way_of_computing():
    class Idle(Intake):
        takes = Frame("touch", (1, 4, 1))

    class Both(Slow):
        core = "slow.c"

    class Loose(Slow):
        gives = {"level": 1}

    for wrong, refused in ((Idle, "Idle.*runs.*core"), (Both, "Both.*runs.*core"), (Loose, "Loose.*gives.*core")):
        with pytest.raises(ValueError, match=refused):
            wrong().front(AT)


# --- found by its file ----------------------------------------------------------------------------------------------

TWO = """
import numpy as np
from n3e.v1 import Frame, Intake, ops


class _Pads(Intake):
    takes = Frame("touch", (1, 4, 1))

    def experience(self, build):
        return np.tile(np.array([[0], [{pads}]], np.uint8), (30, 4)).reshape(60, 1, 4, 1)


class Quick(_Pads):
    def runs(self, x, build):
        return {{"all": ops.scale(x, 1)}}
"""
SLOW = """

class Late(_Pads):
    def runs(self, x, build):
        return {"all": ops.leaky(ops.scale(x, 4), 2)}
"""


def project(folder, source, reference="intakes/pads"):
    (folder / "intakes").mkdir(parents=True, exist_ok=True)
    (folder / "intakes" / "pads.py").write_text(source)
    (folder / "n3.toml").write_text((PROJECT / "n3.toml").read_text().replace("intakes/holds", reference)
                                    .replace("intake_args = { longest_s = 6 }", ""))
    return folder / "n3.toml"


def test_two_projects_keep_their_intakes_apart_in_one_process(tmp_path):
    """Both have a folder intakes/ and a file of one name in it."""
    codes = []
    for name, pads in (("one", 90), ("two", 200)):
        (device,) = build_project(project(tmp_path / name, TWO.format(pads=pads)))
        codes.append(int(view_codes(device.views[0].parts, np.full((1, 1, 4, 1), 90, np.uint8))[0, 0]))
    assert codes == [15, 7]                                            # 90 is the most one project knows, 90 / 200 the other's


def test_a_file_of_several_intakes_says_which(tmp_path):
    source = TWO.format(pads=90) + SLOW
    with pytest.raises(ValueError, match="Quick.*Late.*intakes/pads:Quick"):
        build_project(project(tmp_path, source))
    for sibling in [n for n in sys.modules if n.split(".")[0] == "intakes"]:
        del sys.modules[sibling]
    assert build_project(project(tmp_path, source, "intakes/pads:Late"))


@pytest.mark.parametrize("reference, refused", [("intakes/none", "none.py.*not there"), ("intakes/pads.py", "without .py"),
                                                ("../pads", "path"), ("intakes/pads:None_", "None_")])
def test_a_type_that_names_no_file_or_class_is_refused_by_what_it_names(tmp_path, reference, refused):
    with pytest.raises(ValueError, match=refused):
        build_project(project(tmp_path, TWO.format(pads=90), reference))


def test_a_file_without_an_intake_is_refused(tmp_path):
    with pytest.raises(ValueError, match="intakes/pads.*no class inheriting n3e.v1.Intake"):
        build_project(project(tmp_path, "X = 1\n"))
