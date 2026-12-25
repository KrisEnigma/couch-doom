"""Ports installed as Flatpaks, ports not marked as programs, and DoomRunner's relative paths."""
import json
import os
import stat
from pathlib import Path

import pytest

from couch_doom import launch
from couch_doom.options import Engine, Options, Preset
from couch_doom.sources import doomrunner

INSIDE = Path("/var/lib/flatpak/app/org.zdoom.UZDoom/current/active/files/bin/uzdoom")
EXPORTED = Path("/var/lib/flatpak/exports/bin/org.zdoom.UZDoom")


def _command(exe, preset, prefix=""):
    engine = Engine(id="e", name="E", path=exe, config_dir=None, family="ZDoom")
    return launch.build_command(Options(Path("o"), {"e": engine}, "e", [preset], "", {}, prefix, ["S"]), preset, {})


def _preset(mods=(), **more):
    return Preset(name="P", section="S", engine_id="e", iwad=Path("/run/media/deck/SD/iwads/doom2.wad"), mods=list(mods), **more)


@pytest.mark.parametrize("exe", [INSIDE, EXPORTED, Path("/home/deck/.local/share/flatpak/exports/bin/org.zdoom.UZDoom")])
def test_a_flatpak_port_runs_in_its_sandbox_with_the_presets_folders(exe):
    mods = [Path("/home/deck/mods/a.pk3"), Path("/home/deck/mods/sub/b.wad"), Path("/run/media/deck/SD/iwads/c.wad")]
    cmd = _command(exe, _preset(mods=mods, alternative_paths={"save_dir": "/home/deck/saves"}), "gamemoderun")
    at = cmd.argv.index("org.zdoom.UZDoom")
    assert cmd.argv[:at] == ["gamemoderun", "flatpak", "run", "--filesystem=/home/deck/mods", "--filesystem=/home/deck/saves",
                             "--filesystem=/run/media/deck/SD/iwads"]
    assert cmd.argv[at + 1] == "-iwad"
    assert cmd.program is None


def test_a_config_without_a_folder_is_not_shared_with_the_sandbox():
    cmd = _command(EXPORTED, _preset(selected_config="uzdoom.ini"))  # DoomRunner has no config folder for this port
    assert [a for a in cmd.argv if a.startswith("--filesystem")] == ["--filesystem=/run/media/deck/SD/iwads"]


def test_the_apps_own_folder_needs_no_permission(monkeypatch):
    monkeypatch.setattr(launch, "home", lambda: Path("/home/deck"))
    cmd = _command(EXPORTED, _preset(mods=[Path("/home/deck/.var/app/org.zdoom.UZDoom/data/x.pk3"), Path("/home/deck/a:b/y.pk3")]))
    assert [a for a in cmd.argv if a.startswith("--filesystem")] == ["--filesystem=/home/deck/a\\:b", "--filesystem=/run/media/deck/SD/iwads"]


def test_a_flatpak_updated_since_is_not_missing(tmp_path):
    app = tmp_path / "flatpak" / "app" / "org.zdoom.UZDoom"
    exe = app / "x86_64" / "stable" / "0ldc0mm1t" / "files" / "bin" / "uzdoom"
    app.mkdir(parents=True)
    cmd = _command(exe, _preset())
    assert "problem.engine_missing" not in [m.key for m in cmd.issues]
    assert cmd.cwd is None


def test_other_ports_start_as_before(tmp_path):
    exe = tmp_path / "uzdoom"
    cmd = _command(exe, _preset())
    assert cmd.argv[0] == str(exe) and cmd.program == exe and cmd.cwd == tmp_path


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such permission")
def test_a_downloaded_port_is_marked_as_a_program(tmp_path):
    port, text = tmp_path / "UZDoom.AppImage", tmp_path / "notes"
    port.write_bytes(b"\x7fELF....")
    text.write_bytes(b"hello")
    for path in (port, text):
        path.chmod(0o644)
        launch.allow_running(path)
    assert stat.S_IMODE(port.stat().st_mode) == 0o744
    assert stat.S_IMODE(text.stat().st_mode) == 0o644


# ---------- DoomRunner's relative paths start at its program ----------

def _load(settings: Path, *values):
    settings.mkdir(parents=True, exist_ok=True)
    path = settings / "options.json"
    path.write_text(json.dumps({"presets": [{"name": "P", "mods": [{"path": v, "checked": True} for v in values]}]}), encoding="utf-8")
    return doomrunner.load(path).presets[0].mods


def test_paths_relative_to_an_installed_program_are_found(tmp_path, monkeypatch):
    program = tmp_path / "Program Files" / "DoomRunner"
    wads = tmp_path / "wads"
    program.mkdir(parents=True)
    wads.mkdir()
    (wads / "a.wad").touch()
    monkeypatch.setattr(doomrunner, "_program_dirs", lambda base: [program])
    settings = tmp_path / "deep" / "er" / "AppData" / "DoomRunner"
    found, missing = _load(settings, "../../wads/a.wad", "../../wads/gone.wad")
    assert found == wads / "a.wad"
    assert missing == settings / "../../wads/gone.wad"


def test_paths_relative_to_the_flatpak_program_are_found(tmp_path):
    (tmp_path / "a.wad").touch()
    settings = tmp_path / "home" / ".var" / "app" / doomrunner.FLATPAK / "data" / "DoomRunner"
    inside = "/".join(["..", "..", *tmp_path.parts[1:], "a.wad"])  # from /app/bin
    assert _load(settings, inside) == [tmp_path / "a.wad"]


def test_a_portable_doomrunner_reads_paths_from_its_own_folder(tmp_path):
    (tmp_path / "wads").mkdir()
    (tmp_path / "wads" / "a.wad").touch()
    assert [p.resolve() for p in _load(tmp_path / "DoomRunner", "../wads/a.wad")] == [(tmp_path / "wads" / "a.wad").resolve()]
