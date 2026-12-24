"""What ZDL and both Doom Launchers do with their settings that a preset played from CouchDoom has to get too."""
import os
import sqlite3
import zipfile
from pathlib import Path

import pytest

from couch_doom.launch import _file_args, build_commands
from couch_doom.options import unpack
from couch_doom.sources import doomlauncher, doomlauncher667, zdl

FILES = ("doom2.wad", "a.wad", "b.wad", "c.pk3", "x.deh", "y.bex", "run.lmp", "binds.cfg", "uzdoom.exe", "chocolate-doom.exe")


@pytest.fixture
def games(tmp_path, monkeypatch):
    folder = tmp_path / "games"
    folder.mkdir()
    for name in FILES:
        (folder / name).touch()
    monkeypatch.setattr(doomlauncher, "UNPACK_DIR", tmp_path / "unpacked")
    return folder


def named(argv, games):
    return [a.replace(str(games) + os.sep, "") for a in argv]


# ZDL

def ini(tmp_path, games, save, more="", lists=None):
    lists = lists or f"[zdl.ports]\np0n=UZDoom\np0f={games / 'uzdoom.exe'}\n[zdl.iwads]\ni0n=Doom II\ni0f={games / 'doom2.wad'}\n"
    file = tmp_path / "zdl" / "qZDL.ini"
    file.parent.mkdir(exist_ok=True)
    file.write_text(f"{lists}[zdl.save]\nport=UZDoom\niwad=Doom II\n{save.format(g=games)}\n{more}", encoding="utf-8")
    return file


def zdl_args(tmp_path, games, *args, **kwargs):
    cmd, = build_commands(zdl.load(ini(tmp_path, games, *args, **kwargs)))
    assert cmd.ok
    return named(cmd.argv, games)[3:]


@pytest.mark.parametrize("save", [
    "file0={g}/a.wad\nfile1={g}/b.wad\nfile2={g}/c.pk3\ndisabled=1",
    "file0={g}/a.wad\nfile1d={g}/b.wad\nfile2={g}/c.pk3",
])
def test_zdl_files_that_are_switched_off(tmp_path, games, save):
    opts = zdl.load(ini(tmp_path, games, save))
    preset, = opts.presets
    assert [f.name for f in preset.mods] == ["a.wad", "c.pk3"]
    assert named(build_commands(opts)[0].argv, games)[3:] == ["-file", "a.wad", "c.pk3"]


def test_zdl_lists_with_missing_numbers(tmp_path, games):
    lists = (f"[zdl.ports]\np0n=Gone\np3n=UZDoom\np3f={games / 'uzdoom.exe'}\n"
             f"[zdl.iwads]\ni2n=Doom II\ni2f={games / 'doom2.wad'}\n")
    assert zdl_args(tmp_path, games, "file2={g}/a.wad\nfile10={g}/c.pk3\nfile4={g}/b.wad", lists=lists) == ["-file", "a.wad", "b.wad", "c.pk3"]


def test_zdl_names_it_no_longer_has_become_its_first_ones(tmp_path, games):
    opts = zdl.load(ini(tmp_path, games, "port=Old port\niwad=Old game\nfile0={g}/a.wad"))
    assert opts.presets[0].engine_id == "UZDoom" and opts.presets[0].iwad == games / "doom2.wad"


@pytest.mark.parametrize("skill, args", [("0", []), ("4", ["-skill", "4"]), ("6", ["-nomonsters"]), ("9", [])])
def test_zdl_skills(tmp_path, games, skill, args):
    assert zdl_args(tmp_path, games, f"skill={skill}") == args


def test_zdl_file_with_notes_in_it(tmp_path, games):
    file = ini(tmp_path, games, "file0={g}/a.wad\nnot a setting")
    file.write_text("my notes\n\n" + file.read_text(encoding="utf-8").replace("[zdl.save]", "[ZDL.save]"), encoding="utf-8")
    assert zdl.load(file).presets[0].mods == [games / "a.wad"]


def test_zdl_arguments_keep_their_quotes(tmp_path, games):
    assert zdl_args(tmp_path, games, 'extra="+name" "Doom Guy"') == ["+name", "Doom Guy"]


def test_every_patch_goes_after_one_deh():
    files = [Path("x.deh"), Path("a.wad"), Path("y.bex")]
    assert _file_args(files) == ["-file", "a.wad", "-deh", "x.deh", "y.bex"]
    assert _file_args(files, "-merge") == ["-merge", "a.wad", "-deh", "x.deh", "y.bex"]
    assert _file_args(files[:1]) == ["-deh", "x.deh"]


# Doom Launcher

SETTINGS = ("SourcePortID, IWadID, SettingsMap, SettingsSkill, SettingsExtraParams, SettingsExtraParamsOnly, SettingsFiles, "
            "SettingsSpecificFiles, SettingsFilesSourcePort, SettingsFilesIWAD")


def library(tmp_path, games, rows, ports="", winui=False):
    """`rows` are game files: {column: value}. The first IWAD is game file 1."""
    file = tmp_path / "launcher" / "DoomLauncher.sqlite"
    file.parent.mkdir()
    con = sqlite3.connect(file)
    con.executescript(f"""
        create table Configuration (Name, Value);
        create table GameFiles (GameFileID, FileName, Title, {SETTINGS}, SettingsSaved, LastPlayed, SettingsGameProfileID);
        create table SourcePorts (SourcePortID, Name, Executable, Directory, SupportedExtensions, ExtraParameters, SettingsFiles, LaunchType, FileOption);
        create table IWads (IWadID, GameFileID, FileName);
        create table GameProfiles (GameProfileID, GameFileID, Name, {SETTINGS});
        create table Tags (TagID, Name);
        create table TagMapping (FileID, TagID);
        insert into Configuration values ('DefaultSourcePort', '1'), ('DefaultIWad', '1'), ('GameFileDirectory', '{games}');
        insert into SourcePorts values (1, 'UZDoom', 'uzdoom.exe', '{games}', '.wad,.deh', '', '', 0, '-file');
        insert into GameFiles (GameFileID, FileName, Title) values (1, '{games / 'doom2.wad'}', 'Doom II');
        insert into IWads values (1, 1, 'doom2.wad');
        {ports}
    """)
    if winui:
        con.execute("create table WinUI_IwadMetadata (IWadID, Md5)")
    for number, row in enumerate(rows, 2):
        row = {"GameFileID": number, "SettingsSaved": 1, **row}
        con.execute(f"insert into GameFiles ({', '.join(row)}) values ({', '.join('?' * len(row))})", list(row.values()))
    con.commit()
    con.close()
    return file


def by_name(opts, games):
    return {p.name: named(c.argv, games)[1:] for p, c in zip(opts.presets, build_commands(opts))}


def archive(path, *names):
    with zipfile.ZipFile(path, "w") as zf:
        for name in names:
            zf.writestr(name, name)
    return path


def test_doom_launcher_variables_and_file_option(tmp_path, games):
    db = library(tmp_path, games, [
        {"FileName": str(games / "a.wad"), "Title": "Vars", "SettingsExtraParams": "+name $iwad +set x $filename"},
        {"FileName": str(games / "b.wad"), "Title": "Merge", "SourcePortID": 2},
    ], ports=f"insert into SourcePorts values (2, 'Chocolate', 'chocolate-doom.exe', '{games}', '.wad,.deh', '', '', 0, '-merge');")
    found = by_name(doomlauncher.load(db), games)
    assert found["Vars"] == ["-iwad", "doom2.wad", "-file", "a.wad", "+name", "doom2", "+set", "x", "a.wad"]
    assert found["Merge"] == ["-iwad", "doom2.wad", "-merge", "b.wad"]


def test_doom_launcher_files_kept_beside_it(tmp_path, games):
    mods = tmp_path / "launcher" / "Mods"
    db = library(tmp_path, games, [{"FileName": os.path.join("Mods", "mine.wad"), "Title": "Mine"}])
    mods.mkdir()
    (mods / "mine.wad").touch()
    preset, = doomlauncher.load(db).presets
    assert preset.mods == [mods / "mine.wad"]


def test_667_iwads_and_packed_mods(tmp_path, games):
    archive(games / "pack.pk3", "one.wad", "two.wad")
    db = library(tmp_path, games, [
        {"FileName": "tnt.wad", "Title": "TNT"},
        {"FileName": "pack.pk3", "Title": "Part", "SettingsSpecificFiles": "two.wad"},
        {"FileName": "a.wad", "Title": "Plain"},
    ], ports="insert into IWads values (2, 2, 'tnt.wad'); insert into Tags values (1, 'T'); insert into TagMapping values (2, 1);"
             "update SourcePorts set SupportedExtensions = '.wad,.deh,.pk3';", winui=True)
    (games / "tnt.wad").touch()
    opts = doomlauncher667.load(db)
    found = by_name(opts, games)
    assert found["TNT"] == ["-iwad", "tnt.wad"]
    assert found["Plain"] == ["-iwad", "doom2.wad", "-file", "a.wad"]
    part = next(p for p in opts.presets if p.name == "Part")
    assert [m.name for m in part.mods] == ["two.wad"]
    assert unpack(part) is None and part.mods[0].read_bytes() == b"two.wad"
