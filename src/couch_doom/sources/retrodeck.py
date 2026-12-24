"""RetroDECK's Doom games: every .doom file in its roms/doom folder, plus the IWADs there.

A .doom file is a plain list of file names in load order, looked up by name anywhere below the folder the .doom
is in. RetroDECK starts the game itself, so its own port, settings, saves and controller setup are used, whichever
port that version comes with. Mirrors RetroDECK's component wrapper (gzdoom.sh, uzdoom.sh). Its files are only
read; a list it can't open as it is gets a stand-in in CouchDoom's own cache.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from .. import cache_paths
from ..config import home, xdg
from ..i18n import Message
from ..known import ADDON_IWADS
from ..options import Engine, Options, OptionsError, Preset
from . import classic

NAME = "RetroDECK"
APP_ID = "net.retrodeck.retrodeck"
EXES = (APP_ID,)
SETTINGS_NAMES = ("retrodeck.json",)
SECTION = "Doom"
SCAN_LIMIT = 50000

# The names RetroDECK passes with -iwad; it loads every other file with -file.
IWADS = {
    "action2.wad", "blasphem.wad", "chex.wad", "chex3.wad", "delaweare.wad", "doom.wad", "doom1.wad", "doom2.wad",
    "doom2f.wad", "doom64.wad", "doom_complete.pk3", "freedoom1.wad", "freedoom2.wad", "freedm.wad", "hexdd.wad",
    "hexen.wad", "hacx.wad", "harm1.wad", "heretic.wad", "heretic1.wad", "plutonia.wad", "rotwb.wad", "square1.pk3",
    "strife0.wad", "strife1.wad", "tnt.wad", "voices.wad", "wadsmoosh+.ipk3",
}
_NOT_GAMES = {"voices.wad"}  # Strife's speech: RetroDECK counts it as an IWAD, but it can't be played


def candidates() -> list[Path]:
    if os.name == "nt" or sys.platform == "darwin":
        return []
    return [home() / ".var" / "app" / APP_ID / "config" / "retrodeck" / "retrodeck.json"]


def matches(path: Path) -> bool:
    return path.name.lower() in SETTINGS_NAMES


def _launcher() -> Path:
    """The command Flatpak exports for the app, from a system-wide or a per-user install."""
    found = [Path("/var/lib/flatpak/exports/bin") / APP_ID,
             xdg("XDG_DATA_HOME", ".local/share") / "flatpak" / "exports" / "bin" / APP_ID]
    return next((p for p in found if p.is_file()), found[0])


def _files(root: Path) -> list[Path]:
    out: list[Path] = []
    for folder, dirs, names in os.walk(root):
        dirs.sort(key=str.lower)
        out += [Path(folder) / n for n in sorted(names, key=str.lower)]
        if len(out) >= SCAN_LIMIT:
            break
    return out


def _entries(raw: bytes) -> list[str]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if len(line) >= 2 and line[0] == line[-1] == '"':
            line = line[1:-1]
        out.append(line)
    return out


def _find(entry: str, folder: Path, by_name: dict[str, list[Path]]) -> Path:
    """The file RetroDECK would load for a line. A missing one keeps its place, so it shows as missing."""
    direct = folder / entry
    if direct.exists():
        return direct
    name = Path(entry).name
    hits = [p for p in by_name.get(name.lower(), []) if folder in p.parents]
    return next((p for p in hits if p.name == name), hits[0] if hits else direct)


def _stand_in(game: Path) -> Path:
    """Where a list RetroDECK can open goes, for a game it can't: prepare() writes it just before it is played."""
    return cache_paths.cache_dir() / "retrodeck" / hashlib.sha256(str(game).encode("utf-8", "replace")).hexdigest()[:16] / "game.doom"


def _preset(doom: Path, root: Path, by_name: dict[str, list[Path]]) -> Preset:
    iwad: Path | None = None
    mods: list[Path] = []
    raw = doom.read_bytes()
    entries = _entries(raw)
    files = [_find(entry, doom.parent, by_name) for entry in entries]
    for file in files:
        if file.suffix.lower() == ".ini":
            continue  # passed as settings, not as a game file
        if file.name.lower() in IWADS and iwad is None:
            iwad = file
        else:
            mods.append(file)
    # RetroDECK refuses names with an apostrophe, and leaves out a last line that doesn't end in a line break.
    plain = raw.rpartition(b"\n")[2].strip() == b"" and not any("'" in name for name in (str(doom), *entries))
    game_file, listed = (doom, []) if plain else (_stand_in(doom), files)
    section = SECTION if doom.parent == root else doom.parent.name
    return Preset(name=doom.stem.replace("_", " ").strip() or doom.stem, section=section, engine_id=APP_ID,
                  iwad=iwad, mods=mods, game_file=game_file, listed=listed)


def _iwad_presets(files: list[Path]) -> list[Preset]:
    found: dict[str, Path] = {}
    for f in files:
        lower = f.name.lower()
        if lower in IWADS and lower not in _NOT_GAMES:
            found.setdefault(lower, f)
    order = classic._ORDER_INDEX
    return [Preset(name=classic._display_name(f.name), section=classic.SECTION, engine_id=APP_ID, iwad=f, mods=[],
                   game_file=_stand_in(f) if "'" in str(f) else f, listed=[f] if "'" in str(f) else [])
            for lower, f in sorted(found.items(), key=lambda item: (order.get(item[0], len(order)), item[0]))
            if ADDON_IWADS.get(lower) is None or ADDON_IWADS[lower] in found]


def load(path: Path) -> Options:
    root = Path(json.loads(path.read_text(encoding="utf-8-sig"))["paths"]["roms_path"]) / "doom"
    files = _files(root)
    by_name: dict[str, list[Path]] = {}
    for f in files:
        by_name.setdefault(f.name.lower(), []).append(f)
    presets = []
    for f in files:
        if f.suffix.lower() == ".doom":
            try:
                presets.append(_preset(f, root, by_name))
            except OSError:
                continue
    presets.sort(key=lambda p: (p.section != SECTION, p.section.lower(), p.name.lower()))
    presets += _iwad_presets(files)
    if not presets:
        raise OptionsError(Message("problem.no_iwads_title"), Message("problem.no_iwads_detail", port=NAME), [root], NAME)
    engine = Engine(id=APP_ID, name=NAME, path=_launcher(), config_dir=None, family=NAME)
    return Options(path=path, engines={APP_ID: engine}, default_engine=APP_ID, presets=presets, global_args="",
                   global_env={}, cmd_prefix="", sections=list(dict.fromkeys(p.section for p in presets)), launcher=NAME)
