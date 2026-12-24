"""Texts beside a mod that carry another name, and art inside archives."""
import io
import struct
import zipfile

import pygame
import pytest

from couch_doom import readme, titleart

INFO = "Title : My Map\nAuthor : Someone\nDescription : Hello there.\n"


def _folder(tmp_path, *names, **texts):
    for name in names:
        (tmp_path / name).write_bytes(b"PWAD" + bytes(8))
    for name, text in texts.items():
        (tmp_path / f"{name}.txt").write_text(text, encoding="utf-8")
    return tmp_path


def test_the_only_text_beside_the_only_wad_is_its_readme(tmp_path):
    d = _folder(tmp_path, "map.wad", project_info=INFO)
    assert readme._beside_fuzzy(d / "map.wad") == d / "project_info.txt"


def test_a_lone_note_that_is_not_a_readme_is_left_alone(tmp_path):
    d = _folder(tmp_path, "map.wad", todo="buy milk")
    assert readme._beside_fuzzy(d / "map.wad") is None


def test_a_set_shares_its_text_only_when_all_of_it_is_loaded(tmp_path):
    d = _folder(tmp_path, "map.wad", "music.wad", project=INFO)
    assert readme._beside_fuzzy(d / "map.wad", frozenset({"map.wad", "music.wad"})) == d / "project.txt"
    assert readme._beside_fuzzy(d / "map.wad", frozenset({"map.wad"})) is None


def test_a_text_that_names_the_file_is_its_readme(tmp_path):
    d = _folder(tmp_path, "map.wad", "other.wad", "bigmap.wad", notes="Load MAP.WAD with any port.")
    assert readme._beside_fuzzy(d / "map.wad") == d / "notes.txt"
    assert readme._beside_fuzzy(d / "other.wad") is None
    assert readme._beside_fuzzy(d / "bigmap.wad") is None


# ---------- formats ----------

def _wad(lumps):
    body, table = b"", b""
    for name, data in lumps.items():
        table += struct.pack("<ii8s", 12 + len(body), len(data), name.encode())
        body += data
    return struct.pack("<4sii", b"PWAD", len(lumps), 12 + len(body)) + body + table


@pytest.mark.parametrize("name", ["map.zip", "map.pk3", "map.pke"])
def test_title_art_is_found_in_a_wad_inside_an_archive(tmp_path, name):
    png = io.BytesIO()
    pygame.image.save(pygame.Surface((320, 200)), png, "x.png")
    with zipfile.ZipFile(tmp_path / name, "w") as z:
        z.writestr("map.wad", _wad({"TITLEPIC": png.getvalue()}))
        z.writestr("map.txt", INFO)
    assert titleart.find_title_art(None, [tmp_path / name]) is not None
