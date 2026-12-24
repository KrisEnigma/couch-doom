"""What DoomRunner does with its settings that a preset played from CouchDoom has to get too."""
import json
import os

import pytest

from couch_doom.launch import build_commands, split_args
from couch_doom.sources import doomrunner

WINDOWS = os.name == "nt"


def command(tmp_path, *, port="woof", family="MBF", preset=None, engines=None, **settings):
    exe = tmp_path / f"{port}.exe"
    exe.touch()
    (tmp_path / "doom2.wad").touch()
    data = {
        "engines": engines or {"engine_list": [{"id": "x1", "name": port, "path": exe.as_posix(), "family": family}]},
        "presets": [{"name": "One", "selected_engine": "x1", "selected_IWAD": (tmp_path / "doom2.wad").as_posix(), **(preset or {})}],
    } | settings
    (tmp_path / "options.json").write_text(json.dumps(data), encoding="utf-8")
    cmd, = build_commands(doomrunner.load(tmp_path / "options.json"))
    return cmd


def after_iwad(cmd):
    return cmd.argv[cmd.argv.index("-iwad") + 2:]


def test_ports_named_by_path_before_1_9_2(tmp_path):
    exe = (tmp_path / "woof.exe").as_posix()
    engines = {"engine_list": [{"name": "Woof", "path": exe, "family": "MBF"}], "default_engine": exe}
    for selected in (exe, ""):
        cmd = command(tmp_path, engines=engines, version="1.9.1", preset={"selected_engine": selected})
        assert cmd.ok and cmd.argv[0] == str(tmp_path / "woof.exe")


@pytest.mark.parametrize("mode", [1, 2])
def test_settings_from_before_1_7(tmp_path, mode):
    exe = (tmp_path / "woof.exe").as_posix()
    launch = {"launch_mode": 1, "map_name": "MAP07", "skill_num": 4, "no_monsters": True, "compat_level": 9, "save_dir": str(tmp_path / "mine")}
    cmd = command(tmp_path, version="1.6.3", engines={"engines": [{"name": "Woof", "path": exe, "family": "MBF"}]}, options_storage=mode,
                  preset={"selected_engine": exe, "launch_options": launch if mode == 2 else {}}, launch_options=launch if mode == 1 else {},
                  output_options={"no_music": True}, additional_args="-global")
    saves = ["-save", str(tmp_path / "mine")] if mode == 2 else []
    assert after_iwad(cmd) == [*saves, "-warp", "07", "-skill", "4", "-nomonsters", "-complevel", "9", "-nomusic", "-global"]


def test_the_skill_is_the_named_one_unless_it_is_custom(tmp_path):
    launch = {"launch_mode": 1, "map_name": "MAP01"}
    for index, number, passed in ((4, 9, "4"), (6, 9, "9")):
        args = after_iwad(command(tmp_path, launch_options=launch, gameplay_options={"skill_idx": index, "skill_num": number}))
        assert args == ["-warp", "01", "-skill", passed]


def test_a_stray_apostrophe_does_not_lose_the_whole_list(tmp_path):
    cmd = command(tmp_path, preset={"additional_args": "+name Kris's"})
    assert cmd.argv[-2:] == ["+name", "Kris's" if WINDOWS else "Kriss"]


@pytest.mark.parametrize("text, windows, posix", [
    (r'-file "C:\My Mods\a.wad" x', ["-file", r"C:\My Mods\a.wad", "x"], ["-file", r"C:\My Mods\a.wad", "x"]),
    ('"a ""b"" c"', ['a "b" c'], ["a b c"]),
    ("'a b'", ["'a", "b'"], ["a b"]),
    (r"a\ b", ["a\\", "b"], ["a b"]),
    ('""  x', ["", "x"], ["", "x"]),
])
def test_arguments_split_like_the_command_line(text, windows, posix):
    assert split_args(text) == (windows if WINDOWS else posix)


def test_an_unclosed_quote_is_still_told():
    with pytest.raises(ValueError):
        split_args('"a b')
    assert split_args('x "a b', strict=False) == ["x", "a b"]
