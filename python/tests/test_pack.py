"""A device's pack (spec/deployment.md, "A device's pack"): one file with what a project adds to its device's folder, from
which `n3 unpack` writes that folder where the project is not."""
import io
import json
import random
import shutil
import time
import warnings
import zipfile
from pathlib import Path

import pytest

from n3e.cli import main
from n3e.pack import unpack

OUTSIDE = Path(__file__).resolve().parent / "outside"
MANIFEST = "pack.json"


def copied(tmp_path, name="project"):
    return Path(shutil.copytree(OUTSIDE / name, tmp_path / name))


def files_in(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def pack_of(project, out):
    assert main(["build", str(project / "n3.toml"), "--pack", str(out)]) == 0
    (pack,) = out.glob("*.n3p")
    return pack


@pytest.fixture
def pack(tmp_path):
    return pack_of(copied(tmp_path), tmp_path / "packs")


def changed(pack, *, manifest=None, add=None, compression=zipfile.ZIP_STORED):
    """The pack with its manifest's keys or its entries changed, as someone who writes their own could make it."""
    with zipfile.ZipFile(pack) as archive:
        entries = [(name, archive.read(name)) for name in archive.namelist()]
    entries = [(name, json.dumps({**json.loads(data), **(manifest or {})}).encode() if name == MANIFEST else data)
               for name, data in entries]
    out = io.BytesIO()
    with warnings.catch_warnings(), zipfile.ZipFile(out, "w", compression) as archive:
        warnings.simplefilter("ignore", UserWarning)                   # an entry twice is one of the things tried
        for name, data in [*entries, *(add or [])]:
            archive.writestr(name, data)
    pack.write_bytes(out.getvalue())
    return pack


@pytest.mark.parametrize("name", ["project", "driver"])                 # one with a core of its own, one with a critic
def test_a_pack_alone_gives_the_folder_a_build_gives(name, tmp_path):
    project = copied(tmp_path, name)
    assert main(["build", str(project / "n3.toml"), "--firmware", str(tmp_path / "built")]) == 0
    (device,) = (tmp_path / "built").iterdir()
    given = Path(shutil.move(pack_of(project, tmp_path / "packs"), tmp_path / "given.n3p"))
    shutil.rmtree(project)
    assert main(["unpack", str(given), "--firmware", str(tmp_path / "unpacked")]) == 0
    assert files_in(tmp_path / "unpacked" / device.name) == files_in(device)


def test_a_pack_holds_the_projects_part_and_none_of_n3(pack):
    with zipfile.ZipFile(pack) as archive:
        names = set(archive.namelist())
    assert {MANIFEST, "board.n3b", "n3/cores/holds/holds.c"} <= names
    assert not [n for n in names if n.startswith(("ports/", "n3/src/", "n3/include/")) or n == "n3/CMakeLists.txt"]


def test_unpacked_without_a_folder_named_it_goes_to_out_beside_the_pack(pack):
    assert main(["unpack", str(pack)]) == 0
    assert (pack.parent / "out" / "board" / "board.n3b").is_file()


def test_the_same_project_packs_to_the_same_bytes_on_another_day(tmp_path, monkeypatch):
    project = copied(tmp_path)
    first = pack_of(project, tmp_path / "one").read_bytes()
    later = time.localtime(time.time() + 40 * 86400)
    monkeypatch.setattr(time, "localtime", lambda *_: later)
    assert pack_of(project, tmp_path / "other").read_bytes() == first


def refused(pack, tmp_path, capsys):
    """What `unpack` says of it, having written nothing."""
    before = set(tmp_path.rglob("*"))
    assert main(["unpack", str(pack), "--firmware", str(tmp_path / "unpacked")]) == 1
    assert set(tmp_path.rglob("*")) == before
    return capsys.readouterr().out


def test_a_pack_of_another_n3s_c_is_refused(pack, tmp_path, capsys):
    said = refused(changed(pack, manifest={"n3": "9.9.9", "n3_c": "0" * 64}), tmp_path, capsys)
    assert "9.9.9" in said


@pytest.mark.parametrize("entry", [
    "../outside.c", "/tmp/outside.c", "n3/cores/../../outside.c", "n3/cores/holds/../x.c", "n3/cores/.hidden/x.c",
    "n3/cores/holds/a\\b.c", "n3/CMakeLists.txt", "n3/src/n3_device.c", "ports/n3_port/n3_port.c", "n3_flags.cmake",
    "board.n3b",                                                        # a second time
    "n3/cores/cores.c/x.c", "n3/cores/holds/" + "x" * 300,              # no folder, and no name, that a file system takes
])
def test_a_pack_writes_nothing_but_what_a_project_adds(entry, pack, tmp_path, capsys):
    assert "not unpacked" in refused(changed(pack, add=[(entry, b"mine now")]), tmp_path, capsys)


@pytest.mark.parametrize("device", ["../board", "a/board", "..", ".board", ""])
def test_a_packs_device_cannot_name_another_place(device, pack, tmp_path, capsys):
    refused(changed(pack, manifest={"device": device}), tmp_path, capsys)


def test_a_pack_cannot_grow_as_it_is_unpacked(pack, tmp_path, capsys):
    refused(changed(pack, compression=zipfile.ZIP_DEFLATED), tmp_path, capsys)


@pytest.mark.parametrize("data", [b"", b"not an archive"])
def test_what_is_no_pack_is_said_to_be_none(data, tmp_path, capsys):
    (tmp_path / "x.n3p").write_bytes(data)
    assert "not a pack" in refused(tmp_path / "x.n3p", tmp_path, capsys)


def test_a_damaged_pack_is_refused_and_never_more(pack, tmp_path):
    """2,000 of them, a few bytes wrong in each, or cut short: a ValueError, or a folder written whole inside `into`."""
    whole, rng = pack.read_bytes(), random.Random(1)
    for k in range(2000):
        data = bytearray(whole if k % 8 else whole[:rng.randrange(len(whole))])
        for _ in range(rng.randrange(1, 4) if data else 0):
            data[rng.randrange(len(data))] = rng.randrange(256)
        into = tmp_path / str(k)
        try:
            assert unpack(bytes(data), into).parent == into
        except ValueError:
            assert not into.exists()


def test_a_build_packs_nothing_it_could_not_unpack(tmp_path, capsys):
    project = copied(tmp_path)
    toml = project / "n3.toml"
    toml.write_text(toml.read_text().replace('name = "board"', 'name = "a/board"'))
    assert main(["build", str(toml), "--pack", str(tmp_path / "packs")]) == 1
    assert "a/board" in capsys.readouterr().out and not (tmp_path / "packs").exists()


def test_a_page_is_not_built_from_a_pack(tmp_path):
    assert main(["build", str(copied(tmp_path) / "n3.toml"), "--pack", str(tmp_path / "packs"), "--web"]) == 2
    assert not (tmp_path / "packs").exists()
