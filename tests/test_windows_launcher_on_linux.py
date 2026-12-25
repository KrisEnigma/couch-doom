"""DoomRunner for Windows under Proton: its paths and its Windows port, read from Linux."""
import json
import os
from pathlib import Path

import pytest

from couch_doom import wine
from couch_doom.launch import build_command
from couch_doom.sources import BY_KEY, Choice, gzdoom, load_choice, native

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Windows runs these as they are")


@pytest.fixture
def sd(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for name in ("XDG_DATA_HOME", "WINEPREFIX"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(native, "runs_windows_programs", lambda program, prefix: "wine" in prefix)
    monkeypatch.setattr(gzdoom, "candidates", lambda: [])
    for name in ("ports/uzdoom.exe", "wads/doom2.wad", "wads/mod.pk3", "DoomRunner/DoomRunner.exe"):
        (tmp_path / "sd" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "sd" / name).write_bytes(b"MZ")
    return tmp_path / "sd"


def _load(sd, root, settings=None, port="uzdoom.exe", **more):
    path = (settings or sd / "DoomRunner") / "options.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    preset = {"name": "P", "selected_engine": "u", "selected_IWAD": f"{root}/wads/doom2.wad", "selected_config": "uzdoom.ini",
              "mods": [{"path": f"{root}/wads/mod.pk3", "checked": True}], "alternative_paths": {"save_dir": f"{root}/saves"}}
    path.write_text(json.dumps({"engines": {"engine_list": [{"id": "u", "path": f"{root}/ports/{port}", "family": "ZDoom"}]},
                                "presets": [preset], **more}), encoding="utf-8")
    opts = load_choice(Choice(BY_KEY["doomrunner"], path))
    return build_command(opts, opts.presets[0], {})


def _install(sd, monkeypatch, *names):
    found = [sd.parent / "bin" / n for n in names]
    for p in found:
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(b"\x7fELF")
    monkeypatch.setattr(gzdoom, "candidates", lambda: found)
    return found


def test_the_whole_disk_drive_and_the_port_installed_here(sd, monkeypatch):
    gz, uz = _install(sd, monkeypatch, "gzdoom", "uzdoom")
    cmd = _load(sd, f"Z:{sd}")
    assert cmd.issues == []
    assert cmd.argv == [str(uz), "-iwad", f"{sd}/wads/doom2.wad", "-file", f"{sd}/wads/mod.pk3", "-savedir", f"{sd}/saves"]
    assert "-config" not in cmd.argv


def test_gzdoom_can_play_with_uzdoom(sd, monkeypatch):
    (uz,) = _install(sd, monkeypatch, "uzdoom")
    (sd / "ports" / "GZDoom.exe").write_bytes(b"MZ")
    assert _load(sd, "..", port="GZDoom.exe").argv[0] == str(uz)


def test_an_appimage_beside_the_windows_port_is_used(sd):
    app = sd / "ports" / "UZDoom-4.14.3-Linux-x86_64.AppImage"
    app.write_bytes(b"\x7fELF")
    assert _load(sd, f"Z:{sd}").argv[0] == str(app)


def test_without_a_port_for_this_system_it_says_so(sd):
    assert [m.key for m in _load(sd, f"Z:{sd}").issues] == ["problem.windows_port"]


def test_a_command_prefix_with_wine_starts_the_windows_port(sd, monkeypatch):
    _install(sd, monkeypatch, "uzdoom")
    cmd = _load(sd, f"Z:{sd}", global_options={"cmd_prefix": "wine"})
    assert cmd.argv[:2] == ["wine", f"{sd}/ports/uzdoom.exe"] and cmd.issues == []


@pytest.mark.parametrize("inside", [True, False])
def test_other_drives_come_from_the_prefix(sd, monkeypatch, inside):
    _install(sd, monkeypatch, "uzdoom")
    pfx = sd.parent / "home/.local/share/Steam/steamapps/compatdata/123/pfx"
    (pfx / "dosdevices").mkdir(parents=True)
    (pfx / "dosdevices" / "d:").symlink_to(sd)
    cmd = _load(sd, "D:", settings=pfx / "drive_c/users/steamuser/AppData/Local/DoomRunner" if inside else None)
    assert cmd.issues == [] and f"{sd}/wads/doom2.wad" in cmd.argv


def test_backslashes_and_paths_that_are_not_windows_ones(sd):
    assert wine.local_path("Z:" + str(sd / "wads").replace("/", "\\"), []) == sd / "wads"
    assert wine.local_path("Z:/nowhere/a.wad", []) == Path("/nowhere/a.wad")
    assert wine.local_path("D:/nowhere/a.wad", []) is None
    assert wine.local_path(str(sd), []) is None and wine.local_path("../a.wad", []) is None


def test_a_switched_off_binfmt_entry_does_not_start_windows_programs(monkeypatch, tmp_path):
    from couch_doom import wine

    monkeypatch.setattr(wine, "_BINFMT", tmp_path)
    monkeypatch.setattr(wine.os, "access", lambda *_: True)
    program = tmp_path / "uzdoom.exe"
    for status, entry, starts in (("enabled", "enabled", True), ("enabled", "disabled", False), ("disabled", "enabled", False)):
        (tmp_path / "status").write_text(status + "\n")
        (tmp_path / "wine").write_text(entry + "\ninterpreter /usr/bin/wine\nflags: \noffset 0\nmagic 4d5a\n")
        assert wine.runs_windows_programs(program, "") is starts
