"""Finding source ports on PATH without a disk check for every name and extension."""
import os

import pytest

from couch_doom.config import on_path


@pytest.mark.skipif(os.name != "nt", reason="shutil.which elsewhere")
def test_each_path_folder_is_listed_once_and_the_first_match_wins(tmp_path, monkeypatch):
    first, second = tmp_path / "a", tmp_path / "b"
    for folder in (first, second):
        folder.mkdir()
        (folder / "Woof.EXE").write_bytes(b"")
    (second / "dsda-doom.exe").write_bytes(b"")
    (second / "eternity.txt").write_bytes(b"")
    monkeypatch.setenv("PATH", os.pathsep.join([str(first), str(second), str(first), str(tmp_path / "gone"), ""]))
    listed, real = [], os.listdir
    monkeypatch.setattr(os, "listdir", lambda folder: listed.append(folder) or real(folder))
    assert on_path(["woof", "dsda-doom", "eternity"]) == {"woof": first / "Woof.EXE", "dsda-doom": second / "dsda-doom.exe"}
    assert listed == [str(first), str(second), str(tmp_path / "gone")]
