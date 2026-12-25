from __future__ import annotations

import os
from pathlib import Path

import pytest

from couch_doom.launch import build_commands
from couch_doom.options import OptionsError
from couch_doom.sources import BY_KEY, classic, identify, load_choice


def _fake_iwad(path: Path) -> Path:
    path.write_bytes(b"IWAD" + b"\x00" * 16)
    return path


def test_port_of_and_labels():
    assert classic.port_of(Path("dsda-doom.exe")) == "dsda-doom"
    assert classic.port_of(Path("Woof")) == "woof"
    assert classic.port_of(Path("crispy-doom-6.0.0-x86_64.AppImage")) == "crispy-doom"
    assert classic.port_of(Path("nugget-doom_3.1.AppImage")) == "nugget-doom"
    assert classic.port_of(Path("chocolate-heretic.exe")) == "chocolate-heretic"
    assert classic.port_of(Path("gzdoom.exe")) is None
    assert classic.label(Path("woof.exe")) == "Woof!"
    assert classic.label(Path("dsda-doom")) == "DSDA-Doom"


def test_identify_finds_classic_port_and_loads_compatible_iwads(tmp_path, monkeypatch):
    monkeypatch.setattr(classic.gzdoom, "_distributor_dirs", lambda: [])
    monkeypatch.setenv("DOOMWADDIR", "")
    monkeypatch.setenv("DOOMWADPATH", "")

    exe = tmp_path / ("dsda-doom.exe" if os.name == "nt" else "dsda-doom")
    exe.write_bytes(b"")
    _fake_iwad(tmp_path / "doom2.wad")
    _fake_iwad(tmp_path / "heretic.wad")
    _fake_iwad(tmp_path / "strife1.wad")  # not supported by dsda-doom
    (tmp_path / "doom.wad").write_bytes(b"PWAD" + b"\x00" * 16)  # PWAD, not IWAD

    choice = identify(exe)
    assert choice is not None
    assert choice.source.key == "classic"
    assert choice.name == "DSDA-Doom"

    opts = load_choice(choice)
    assert [p.name for p in opts.presets] == ["DOOM II: Hell on Earth", "Heretic"]
    cmds = build_commands(opts)
    assert cmds[0].argv[0] == str(exe)
    assert "-iwad" in cmds[0].argv


def test_chocolate_doom_filters_to_doom_iwads_and_uses_doomwadpath(tmp_path, monkeypatch):
    monkeypatch.setattr(classic.gzdoom, "_distributor_dirs", lambda: [])
    wads_a = tmp_path / "wads_a"
    wads_b = tmp_path / "wads_b"
    wads_a.mkdir()
    wads_b.mkdir()
    monkeypatch.setenv("DOOMWADDIR", str(wads_a))
    monkeypatch.setenv("DOOMWADPATH", os.pathsep.join([str(wads_b), ""]))

    exe = tmp_path / "chocolate-doom"
    exe.write_bytes(b"")
    _fake_iwad(wads_a / "doom.wad")
    _fake_iwad(wads_b / "freedoom2.wad")
    _fake_iwad(wads_b / "heretic.wad")

    opts = classic.load(exe)
    assert [p.name for p in opts.presets] == ["DOOM", "Freedoom: Phase 2"]


def test_addon_iwad_requires_base_game(tmp_path, monkeypatch):
    monkeypatch.setattr(classic.gzdoom, "_distributor_dirs", lambda: [])
    monkeypatch.setenv("DOOMWADDIR", "")
    monkeypatch.setenv("DOOMWADPATH", "")

    exe = tmp_path / "dsda-doom.exe"
    exe.write_bytes(b"")
    (tmp_path / "hexdd.wad").write_bytes(b"PWAD" + b"\x00" * 16)  # Deathkings is a PWAD add-on
    with pytest.raises(OptionsError):
        classic.load(exe)

    _fake_iwad(tmp_path / "hexen.wad")
    opts = classic.load(exe)
    assert [p.name for p in opts.presets] == [
        "Hexen: Beyond Heretic",
        "Hexen: Deathkings of the Dark Citadel",
    ]
    addon = opts.presets[1]
    assert addon.iwad.name == "hexen.wad"
    assert [mod.name for mod in addon.mods] == ["hexdd.wad"]


def test_classic_source_is_registered_after_gzdoom():
    assert "classic" in BY_KEY
