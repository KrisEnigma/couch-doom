import json
from pathlib import Path

import pytest

from couch_doom.launch import build_command, presented_files
import couch_doom.launch as launch
from couch_doom.options import Engine, Options, Preset
from couch_doom.sources import doomrunner
from couch_doom.music import _configured_soundfont


def test_empty_configured_soundfont_is_ignored(tmp_path):
    engine_path = tmp_path / "doomretro.exe"
    engine_path.touch()
    (tmp_path / "doomretro.cfg").write_text('fsynth_sf_path ""\n', encoding="utf-8")
    engine = Engine("doomretro", "Doom Retro", engine_path, None, "ChocolateDoom")

    assert _configured_soundfont(engine) is None


def test_doomrunner_bundle_expands_relative_entries_before_launch(tmp_path):
    engine_path = tmp_path / "doomretro.exe"
    engine_path.touch()
    bundle_dir = tmp_path / "Bundles"
    bundle_dir.mkdir()
    mod = bundle_dir / "VoxelDoom.pk3"
    mod.touch()
    bundle = bundle_dir / "VoxelDoom.dmb"
    bundle.write_text("# files\nVoxelDoom.pk3\n", encoding="utf-8")
    engine = Engine("doomretro", "Doom Retro", engine_path, None, "ChocolateDoom")
    preset = Preset("VoxelDoom", "Presets", "doomretro", None, [bundle], mod_entries=[bundle])
    options = Options(tmp_path / "options.json", {engine.id: engine}, engine.id, [preset], "", {}, "", [], "DoomRunner")

    argv = build_command(options, preset).argv

    assert "-merge" in argv
    assert str(mod) in argv
    assert str(bundle) not in argv


def test_presented_files_expand_doomrunner_bundle(tmp_path):
    mod = tmp_path / "title.pk3"
    mod.touch()
    bundle = tmp_path / "mods.dmb"
    bundle.write_text("title.pk3\n", encoding="utf-8")
    preset = Preset("bundle", "s", "e", None, [bundle], mod_entries=[bundle])
    assert presented_files(preset) == (None, [mod])


def test_unreadable_doomrunner_bundle_is_logged_and_skipped(monkeypatch, tmp_path):
    bundle = tmp_path / "broken.dmb"
    bundle.mkdir()
    logged = []
    monkeypatch.setattr(launch.log, "write", lambda *args: logged.append(args))
    preset = Preset("broken", "s", "e", None, [bundle], mod_entries=[bundle])

    assert launch.load_order(preset) == []
    assert logged[0][0] == "Couldn't read mod bundle broken.dmb for preset broken"


def test_unreadable_nested_bundle_logs_the_preset_and_the_bundle_that_lists_it(monkeypatch, tmp_path):
    parent = tmp_path / "LedsGeneric.dmb"
    parent.write_text("LedsGenericWeaponMod_All.dmb\n", encoding="utf-8")
    logged = []
    monkeypatch.setattr(launch.log, "write", lambda *args: logged.append(args))
    preset = Preset("Led's weapons", "s", "e", None, [parent], mod_entries=[parent])

    assert launch.load_order(preset) == []
    assert logged[0][0] == (
        "Couldn't read mod bundle LedsGenericWeaponMod_All.dmb "
        "for preset Led's weapons, listed by LedsGeneric.dmb"
    )


def test_presented_files_expand_doomrunner_bundle_inside_mappack(tmp_path):
    mod = tmp_path / "map.pk3"
    mod.touch()
    bundle = tmp_path / "maps.dmb"
    bundle.write_text("map.pk3\n", encoding="utf-8")
    preset = Preset("bundle", "s", "e", None, [], mappacks=[bundle])
    assert presented_files(preset) == (None, [mod])


def test_doomrunner_relative_alternative_paths_resolve_from_options_folder(tmp_path):
    settings_dir = tmp_path / "DoomRunner"
    settings_dir.mkdir()
    engine = settings_dir / "doomretro.exe"
    engine.touch()
    settings = settings_dir / "options.json"
    settings.write_text(json.dumps({
        "engines": {"engine_list": [{"id": "doomretro", "name": "Doom Retro", "path": "doomretro.exe"}],
                    "default_engine": "doomretro"},
        "presets": [{"name": "Default", "selected_engine": "doomretro",
                     "alternative_paths": {"save_dir": "../Data/Saves", "screenshot_dir": "../Data/Shots"}}],
    }), encoding="utf-8")

    preset = doomrunner.load(settings).presets[0]

    assert Path(preset.alternative_paths["save_dir"]).resolve() == (tmp_path / "Data" / "Saves").resolve()
    assert Path(preset.alternative_paths["screenshot_dir"]).resolve() == (tmp_path / "Data" / "Shots").resolve()


def _doomrunner(tmp_path, options, preset):
    """Its settings in one folder and a GZDoom with its data in another."""
    for name in ("DoomRunner", "gzdoom", "data"):
        (tmp_path / name).mkdir()
    (tmp_path / "gzdoom" / "gzdoom.exe").touch()
    settings = tmp_path / "DoomRunner" / "options.json"
    settings.write_text(json.dumps({
        "engines": {"engine_list": [{"id": "gz", "name": "GZDoom", "path": str(tmp_path / "gzdoom" / "gzdoom.exe"), "family": "ZDoom",
                                     "config_dir": str(tmp_path / "gzdoom"), "data_dir": str(tmp_path / "data")}]},
        "global_options": options, "presets": [{"name": "Sunlust: Ñ [UV]", "selected_engine": "gz", **preset}],
    }), encoding="utf-8")
    return doomrunner.load(settings)


@pytest.mark.parametrize("options, by_name", [
    ({"use_preset_name_as_save_dir": True}, {"save_dir"}),
    ({f"use_preset_name_as_{k}_dir": True for k in ("config", "save", "demo", "screenshot")}, {"config_dir", "save_dir", "demo_dir", "screenshot_dir"}),
    ({"use_preset_name_as_dir": True}, {"save_dir", "demo_dir", "screenshot_dir"}),  # before 1.9.0
    ({"use_preset_name_as_save_dir": False}, set()),
])
def test_doomrunner_folders_named_after_the_preset(tmp_path, options, by_name):
    preset = _doomrunner(tmp_path, options, {"alternative_paths": {}}).presets[0]
    assert preset.alternative_paths == dict.fromkeys(by_name, str(tmp_path / "data" / "Sunlust  [UV]"))


def test_doomrunner_folders_start_at_the_ports_data(tmp_path):
    preset = _doomrunner(tmp_path, {}, {"alternative_paths": {"save_dir": "mine", "screenshot_dir": str(tmp_path / "shots")}}).presets[0]
    assert preset.alternative_paths == {"save_dir": str(tmp_path / "data" / "mine"), "screenshot_dir": str(tmp_path / "shots")}


def test_doomrunner_saves_by_preset_reach_the_port(tmp_path):
    opts = _doomrunner(tmp_path, {"use_preset_name_as_save_dir": True}, {})
    wanted = tmp_path / "data" / "Sunlust  [UV]"
    cmd = build_command(opts, opts.presets[0])
    assert Path(cmd.argv[cmd.argv.index("-savedir") + 1]) == wanted and cmd.folders == [wanted]
