"""A device's pack (spec/deployment.md, "A device's pack"): one zip file with what a project adds to its device's folder, for
whoever builds the firmware without the project.

  packed(device)          a DeviceBuild -> its pack's bytes; ValueError for a name that cannot be a file's
  unpack(data, into)      the device's folder written in `into`, and returned; ValueError, with nothing written, for what
                          is no pack of this n³
"""
import io
import json
import zipfile

from n3e import __version__, firmware

SUFFIX = ".n3p"
FORMAT = 1
_MANIFEST = "pack.json"
_DATE = (1980, 1, 1, 0, 0, 0)                   # the earliest a zip says: the same build packs to the same bytes
_NAME_BYTES = 200                               # a name, with a suffix after it, is one every file system takes


def packed(device):
    files = firmware.project_files(device)
    _check_names(device.name, files)
    manifest = {"format": FORMAT, "device": device.name, "n3": __version__, "n3_c": firmware.c_digest()}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:  # stored: a pack is small, and cannot grow as it is unpacked
        for name, data in [(_MANIFEST, json.dumps(manifest, indent=1).encode()), *sorted(files.items())]:
            archive.writestr(_entry(name), data)
    return out.getvalue()


def unpack(data, into):
    files = _entries(data)
    device = _device_of(files.pop(_MANIFEST, b""))
    _check_names(device, files)
    folder = into / device
    firmware.write_project_files(folder, files)
    return folder


def _entry(name):
    entry = zipfile.ZipInfo(name, _DATE)
    entry.create_system, entry.external_attr = 3, 0o644 << 16                     # the same bytes on every system
    return entry


def _entries(data):
    """{name: bytes} of the archive's entries."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if (any(e.compress_type != zipfile.ZIP_STORED or e.flag_bits & 1 for e in entries)
                    or sum(e.file_size for e in entries) > len(data)):
                raise ValueError("not a pack: an entry is compressed or encrypted, or they outgrow the archive")
            files = {e.filename: archive.read(e) for e in entries}
    except (zipfile.BadZipFile, NotImplementedError) as damaged:
        raise ValueError(f"not a pack: {damaged}") from damaged
    if len(files) != len(entries):
        raise ValueError("not a pack: an entry is there twice")
    return files


def _device_of(manifest):
    """The device a manifest names, once it is one this n³ unpacks."""
    try:
        said = json.loads(manifest)
        form, device, version, c = (said[key] for key in ("format", "device", "n3", "n3_c"))
    except (ValueError, KeyError, TypeError) as damaged:
        raise ValueError(f"not a pack: it has no {_MANIFEST} that says what it is") from damaged
    if form != FORMAT:
        raise ValueError(f"a pack of format {form!r}, and this n³ unpacks format {FORMAT}")
    if c != firmware.c_digest():
        raise ValueError(f"packed by n³ {version}, whose C is not that of this n³ ({__version__}): unpack it with that one, "
                         f"or pack it again with this one")
    return device


def _check_names(device, files):
    """A pack holds what a project adds to one device's folder, each file and folder under a name of its own."""
    if not _plain(device):
        raise ValueError(f"a device's pack names a folder after it, which {device!r} cannot be")
    named = {f"{device}.n3b", f"{device}.json"}
    for name in files:
        parts = name.split("/")
        of_the_cores = (parts[:2] == ["n3", "cores"] and len(parts) == 4 and parts[2].isidentifier()   # as a core is named
                        and all(map(_plain, parts[2:])))
        if name not in {*named, "device.toml", "n3/cores/cores.c"} and not of_the_cores:
            raise ValueError(f"a pack holds no {name!r}")
    if missing := named - set(files):
        raise ValueError(f"a pack holds {', '.join(sorted(missing))}, which this one lacks")


def _plain(name):
    """One file's or folder's own name, which cannot lead out of where it is put."""
    return (isinstance(name, str) and name != "" and name.isprintable() and not name.startswith(".")
            and not set(name) & set("/\\:") and len(name.encode()) <= _NAME_BYTES)
