"""Reading .pk7 mods. The archives were made with 7-Zip 24 and are small enough to keep here."""
import base64
import os
import random
import shutil
import subprocess
import zipfile
import zlib
from pathlib import Path

import pytest

from couch_doom import asset_cache, sevenzip
from couch_doom.archive import Archives, open_archive
from couch_doom.options import Preset
from couch_doom.readme import find_readme

SEVEN = shutil.which("7z") or shutil.which("7za") or next(
    (p for p in (r"C:\Program Files\7-Zip\7z.exe",) if os.path.isfile(p)), None)
needs_7zip = pytest.mark.skipif(SEVEN is None, reason="7-Zip isn't installed")

FILES = {
    "readme.txt": b"Title : Sevens\nAuthor : Someone\nDescription : Packed with 7-Zip.\n",
    "mapinfo.txt": b'include "zscript/info.txt"\n',
    "zscript/info.txt": b'GameInfo { TitlePage = "MYTITLE" }\n',
    "graphics/MYTITLE.png": b"\x89PNG" + bytes(range(256)) * 40,
    "music/d_run.ogg": random.Random(7).randbytes(9000),
    "empty.txt": b"",
}


def _pack(tmp_path: Path, *switches: str, files=FILES) -> Path:
    root = tmp_path / "files"
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    out = tmp_path / "mod.pk7"
    subprocess.run([SEVEN, "a", "-t7z", *switches, str(out), "."], cwd=root, check=True, capture_output=True)
    return out


@needs_7zip
@pytest.mark.parametrize("switches", [
    ("-m0=lzma2",), ("-m0=lzma",), ("-mx=9", "-ms=on"), ("-ms=off",), ("-m0=copy",), ("-m0=deflate",), ("-m0=bzip2",),
    ("-m0=delta:4", "-m1=lzma2"), ("-m0=bcj", "-m1=lzma2"), ("-mhc=off",),
], ids=" ".join)
@pytest.mark.parametrize("in_memory", [True, False])
def test_every_file_comes_out_as_it_went_in(tmp_path, monkeypatch, switches, in_memory):
    path = _pack(tmp_path, *switches)
    if not in_memory:
        monkeypatch.setattr(sevenzip, "_KEEP_BLOCK", 0)
        monkeypatch.setattr(sevenzip, "_CHUNK", 100)
        monkeypatch.setattr(sevenzip, "_STEP", 64)
    with sevenzip.SevenZipFile(path) as z:
        assert set(z.namelist()) == {n for n, d in FILES.items() if d}
        for name in [*z.namelist(), *reversed(z.namelist())]:
            assert z.read(name) == FILES[name], name
            assert z.getinfo(name).file_size == len(FILES[name])
            with z.open(name) as f:
                f.seek(10)
                assert f.read(7) == FILES[name][10:17]
                f.seek(2)
                assert f.read() == FILES[name][2:]


@needs_7zip
@pytest.mark.parametrize("switches", [("-m0=ppmd",), ("-psecret",)])
def test_what_cannot_be_read_is_not_listed(tmp_path, switches):
    with sevenzip.SevenZipFile(_pack(tmp_path, *switches)) as z:
        assert z.namelist() == []


@needs_7zip
def test_an_archive_with_a_hidden_list_is_not_opened(tmp_path):
    assert open_archive(_pack(tmp_path, "-psecret", "-mhe=on")) is None


@needs_7zip
def test_a_damaged_archive_never_breaks_the_list(tmp_path):
    whole = _pack(tmp_path).read_bytes()
    bad, rng = tmp_path / "bad.pk7", random.Random(1)
    for _ in range(300):
        data = bytearray(whole)
        if rng.random() < 0.3:
            del data[rng.randrange(len(data)):]
        for _ in range(rng.randint(1, 4)):
            if data:
                data[rng.randrange(len(data))] = rng.randrange(256)
        bad.write_bytes(data)
        if (archive := open_archive(bad)) is not None:
            for real in archive.names.values():
                try:
                    archive.read(real)
                except zipfile.BadZipFile:
                    pass
            archive.close()


# Stored here so the reader is tested where 7-Zip isn't installed: hello.txt and a/b.txt, LZMA2, packed header.
SMALL = ("N3q8ryccAATf3FbieAAAAAAAAAAgAAAAAAAAAD0xMDngAlcAF10AO5vKq3QE/LYGRfCebK0pFsYAG2TagAAAAACBMweuD8/88GwP6+qcvzY9/t"
         "S6c6oW/3eBiL8lBt1ZLnc6dt3EVhYssHygdu4MTHxqa7hMEGsdl66ZmLf1xELu4pGC8Oc/ftQjoJVrvu3DczdiOyaOGqAXBh8BCVkABwsBAAEj"
         "AwEBBV0AEAAADHoKARNaMgUAAA==")


def test_a_small_archive_without_7zip_installed(tmp_path):
    path = tmp_path / "small.pk7"
    path.write_bytes(base64.b64decode(SMALL))
    with sevenzip.SevenZipFile(path) as z:
        assert {n: z.read(n) for n in z.namelist()} == {"hello.txt": b"hello " * 50, "a/b.txt": b"world " * 50}


def test_random_lists_only_fail_as_a_damaged_archive(tmp_path):
    path, rng = tmp_path / "x.pk7", random.Random(3)
    for n in range(400):
        head = bytes([1, 4, 6]) + rng.randbytes(rng.randint(0, 60)) if n % 2 else rng.randbytes(rng.randint(1, 60))
        start = len(b"").to_bytes(8, "little") + len(head).to_bytes(8, "little") + zlib.crc32(head).to_bytes(4, "little")
        path.write_bytes(sevenzip.MAGIC + b"\0\4" + zlib.crc32(start).to_bytes(4, "little") + start + head)
        try:
            sevenzip.SevenZipFile(path).close()
        except zipfile.BadZipFile:
            pass


@needs_7zip
def test_a_pk7_mod_shows_its_readme_and_music(tmp_path):
    path = _pack(tmp_path)
    found = find_readme(Preset("P", "S", "e", None, [path]))
    assert found and found.author == "Someone"
    with Archives(None, [path]) as arcs:
        assert arcs.find(["MYTITLE"], ("graphics/",)) == FILES["graphics/MYTITLE.png"]
        source = arcs.find_source(["d_run"], ("music/",))
    assert source is not None and source.read_prefix(50) == FILES["music/d_run.ogg"][:50]
    out = tmp_path / "out.ogg"
    with out.open("wb") as f:
        source.copy_to(f)
    assert out.read_bytes() == FILES["music/d_run.ogg"]


def test_only_presets_with_a_7z_file_are_looked_at_again(tmp_path, monkeypatch):
    def key(name):
        path = tmp_path / name
        if not path.exists():  # touching it again would change its date, which is part of the key
            path.touch()
        return asset_cache.key_for(Preset("P", "S", "e", None, [path]), None, [path])

    before = {n: key(n) for n in ("a.pk7", "a.pk3")}
    monkeypatch.setattr(sevenzip, "EXTS", set())
    assert key("a.pk3") == before["a.pk3"] and key("a.pk7") != before["a.pk7"]
