from __future__ import annotations

import json
import os
import types
from pathlib import Path

import pytest

from couch_doom import handover
from couch_doom.launch import build_commands
from couch_doom.options import OptionsError, prepare
from couch_doom.sources import doomrunner, identify, load_choice, retrodeck


@pytest.fixture
def deck(tmp_path):
    root = tmp_path / "retrodeck" / "roms" / "doom"
    (root / "iwads").mkdir(parents=True)
    (root / "mods").mkdir()
    for name in ("iwads/DOOM2.WAD", "iwads/doom1.wad", "mods/PB_Staging.pk3", "mods/horse armor.pk3", "mods/tweaks.ini"):
        (root / name).write_bytes(b"")
    settings = tmp_path / "retrodeck.json"
    settings.write_text(json.dumps({"paths": {"roms_path": str(root.parent)}}), encoding="utf-8")
    return settings, root


def _load(settings: Path):
    choice = identify(settings)
    assert choice is not None and choice.source.key == "retrodeck"
    return load_choice(choice)


def _by_name(opts, name):
    return next(p for p in opts.presets if p.name == name)


def test_doom_file_becomes_a_preset_in_load_order(deck):
    settings, root = deck
    (root / "Project Brutality.doom").write_bytes(
        b'# my list\r\n\r\ndoom2.wad\r\n  PB_Staging.pk3  \r\n"horse armor.pk3"\r\ntweaks.ini\r\n')
    preset = _by_name(_load(settings), "Project Brutality")
    assert preset.iwad == root / "iwads" / "DOOM2.WAD"
    assert preset.mods == [root / "mods" / "PB_Staging.pk3", root / "mods" / "horse armor.pk3"]


def test_retrodeck_gets_only_the_doom_file(deck, monkeypatch, tmp_path):
    settings, root = deck
    exe = tmp_path / retrodeck.APP_ID
    exe.write_bytes(b"")
    monkeypatch.setattr(retrodeck, "_launcher", lambda: exe)
    doom = root / "Brutal.doom"
    doom.write_text("DOOM2.WAD\nPB_Staging.pk3\n")
    opts = _load(settings)
    cmd = build_commands(opts)[opts.presets.index(_by_name(opts, "Brutal"))]
    assert cmd.ok
    assert cmd.argv == [str(exe), "-s", "doom", str(doom)]


def test_a_missing_mod_is_reported(deck):
    settings, root = deck
    (root / "Broken.doom").write_text("DOOM2.WAD\nnot-here.pk3\n")
    opts = _load(settings)
    cmd = build_commands(opts)[opts.presets.index(_by_name(opts, "Broken"))]
    assert any("not-here.pk3" in str(issue) for issue in cmd.issues)


def test_iwads_are_listed_after_the_doom_files_and_loose_mods_are_not(deck):
    settings, root = deck
    (root / "Brutal.doom").write_text("DOOM2.WAD\nPB_Staging.pk3\n")
    opts = _load(settings)
    assert opts.sections == ["Doom", "IWADs"]
    assert [p.game_file.name for p in opts.presets] == ["Brutal.doom", "DOOM2.WAD", "doom1.wad"]


def test_names_are_only_looked_up_below_the_doom_file(deck):
    settings, root = deck
    pack = root / "Pack"
    pack.mkdir()
    (pack / "DOOM2.WAD").write_bytes(b"")
    (pack / "Inside.doom").write_text("DOOM2.WAD\nPB_Staging.pk3\n")
    preset = _by_name(_load(settings), "Inside")
    assert preset.section == "Pack"
    assert preset.iwad == pack / "DOOM2.WAD"
    assert not preset.mods[0].exists()  # RetroDECK wouldn't find it either


def test_no_games_and_damaged_settings_are_explained(deck):
    settings, root = deck
    for f in root.rglob("*.*"):
        if f.is_file():
            f.unlink()
    with pytest.raises(OptionsError):
        _load(settings)
    settings.write_text("{}")
    with pytest.raises(OptionsError):
        _load(settings)


def test_found_only_on_linux_and_not_taken_for_doomrunner(monkeypatch, tmp_path):
    monkeypatch.setattr(retrodeck, "home", lambda: tmp_path)
    monkeypatch.setattr(retrodeck, "os", types.SimpleNamespace(name="posix", environ=os.environ))
    monkeypatch.setattr(retrodeck, "sys", types.SimpleNamespace(platform="linux"))
    (found,) = retrodeck.candidates()
    assert found == tmp_path / ".var/app/net.retrodeck.retrodeck/config/retrodeck/retrodeck.json"
    assert not doomrunner.matches(found)
    monkeypatch.setattr(retrodeck, "sys", types.SimpleNamespace(platform="darwin"))
    assert retrodeck.candidates() == []


@pytest.mark.parametrize("name, text", [
    ("Kris's Scythe", "DOOM2.WAD\nPB_Staging.pk3\ntweaks.ini\n"),
    ("Scythe", "DOOM2.WAD\nPB_Staging.pk3\ntweaks.ini"),
])
def test_lists_retrodeck_cannot_open_get_a_stand_in(deck, monkeypatch, tmp_path, name, text):
    settings, root = deck
    monkeypatch.setenv("COUCHDOOM_CACHE_DIR", str(tmp_path / "cache"))
    original = root / f"{name}.doom"
    original.write_bytes(text.encode())
    preset = _by_name(_load(settings), name)
    assert not preset.issues and tmp_path / "cache" in preset.game_file.parents
    assert not preset.game_file.exists()  # only written when it is played
    if os.name == "nt":
        monkeypatch.setattr(Path, "symlink_to", lambda link, target: link.write_text(str(target)))
    for _ in range(2):  # playing it again replaces the links
        assert prepare(preset) is None
    assert preset.game_file.read_text() == "000.wad\n001.pk3\n002.ini\n"
    if os.name != "nt":
        assert (preset.game_file.parent / "001.pk3").resolve() == (root / "mods" / "PB_Staging.pk3").resolve()
    assert original.read_bytes() == text.encode()


def test_a_sandboxed_games_window_is_recognised_by_its_inner_pid():
    status = b"Name:\tgzdoom\nPid:\t9684\nNSpid:\t9684\t250\nThreads:\t4\n"
    assert handover._namespace_pids(status) == [250]
    assert handover._namespace_pids(b"Name:\tgzdoom\nNSpid:\t9684\n") == []
