"""Classic and Boom source ports on their own, for players without a launcher: one entry per compatible IWAD found.

Covers DSDA-Doom, Woof!, Nugget Doom, Crispy Doom, Chocolate Doom (Doom, Heretic, Hexen, Strife), PrBoom+, Doom Retro,
and Eternity Engine. The port's files are only read, never written.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from ..config import DEV_LAUNCHERS, FROZEN, PROJECT_ROOT, home, on_path, xdg
from ..i18n import Message
from ..known import ADDON_IWADS, IWAD_NAMES, KNOWN
from ..options import Engine, Options, OptionsError, Preset
from . import gzdoom

NAME = "Classic source port"
SECTION = "IWADs"

_DOOM_GAMES = {
    "doom.wad", "doomu.wad", "doom1.wad", "doom2.wad", "doom2f.wad", "doom2xbox.wad", "doomxbox.wad",
    "doomunity.wad", "doom2unity.wad", "doomkex.wad", "doom2kex.wad", "bfgdoom.wad", "bfgdoom2.wad",
    "doombfg.wad", "doom2bfg.wad", "plutonia.wad", "plutoniaunity.wad", "plutoniakex.wad",
    "tnt.wad", "tntunity.wad", "tntkex.wad", "freedoom1.wad", "freedoom2.wad", "freedoomu.wad",
    "freedoom.wad", "freedm.wad", "chex.wad", "hacx.wad",
}
_HERETIC_GAMES = {"heretic.wad", "hereticsr.wad", "heretic1.wad", "blasphem.wad", "blasphemer.wad"}
_HEXEN_GAMES = {"hexen.wad", "hexdd.wad", "hexendemo.wad", "hexdemo.wad"}
_STRIFE_GAMES = {"strife1.wad", "sve.wad", "strife0.wad", "strife.wad"}

# Lower-case exe stem -> (display name, DoomRunner family, compatible IWAD filenames)
PORTS: dict[str, tuple[str, str, set[str]]] = {
    "dsda-doom": ("DSDA-Doom", "PrBoom", _DOOM_GAMES | _HERETIC_GAMES | _HEXEN_GAMES),
    "woof": ("Woof!", "MBF", _DOOM_GAMES),
    "nugget-doom": ("Nugget Doom", "MBF", _DOOM_GAMES),
    "crispy-doom": ("Crispy Doom", "ChocolateDoom", _DOOM_GAMES),
    "crispy-heretic": ("Crispy Heretic", "ChocolateDoom", _HERETIC_GAMES),
    "crispy-hexen": ("Crispy Hexen", "ChocolateDoom", _HEXEN_GAMES),
    "crispy-strife": ("Crispy Strife", "ChocolateDoom", _STRIFE_GAMES),
    "chocolate-doom": ("Chocolate Doom", "ChocolateDoom", _DOOM_GAMES),
    "chocolate-heretic": ("Chocolate Heretic", "ChocolateDoom", _HERETIC_GAMES),
    "chocolate-hexen": ("Chocolate Hexen", "ChocolateDoom", _HEXEN_GAMES),
    "chocolate-strife": ("Chocolate Strife", "ChocolateDoom", _STRIFE_GAMES),
    "prboom-plus": ("PrBoom+", "PrBoom", _DOOM_GAMES),
    "doomretro": ("Doom Retro", "ChocolateDoom", _DOOM_GAMES),
    "eternity": ("Eternity Engine", "MBF", _DOOM_GAMES | _HERETIC_GAMES),
}

EXES = tuple(n for p in PORTS for n in (f"{p}.exe", p))
SETTINGS_NAMES = EXES
LABELS = {name: PORTS[name.removesuffix(".exe")][0] for name in EXES}

_DISPLAY_ORDER = (
    "doom2.wad", "doom.wad", "doomu.wad", "plutonia.wad", "tnt.wad",
    "freedoom2.wad", "freedoom1.wad", "freedm.wad",
    "heretic.wad", "blasphem.wad", "blasphemer.wad",
    "hexen.wad", "hexdd.wad",
    "strife1.wad", "sve.wad",
    "chex.wad", "hacx.wad",
)
_ORDER_INDEX = {name: idx for idx, name in enumerate(_DISPLAY_ORDER)}


def port_of(path: Path) -> str | None:
    """'dsda-doom' for dsda-doom.exe or a DSDA-Doom AppImage; None if it isn't one of these ports."""
    name = path.name.lower()
    if name.endswith(".appimage"):
        stem = name.removesuffix(".appimage")
        for key in sorted(PORTS, key=len, reverse=True):
            if stem == key or stem.startswith(f"{key}-") or stem.startswith(f"{key}_"):
                return key
        return None
    stem = name.removesuffix(".exe")
    return stem if stem in PORTS else None


def matches(path: Path) -> bool:
    return port_of(path) is not None and path.is_file()


def label(path: Path) -> str:
    port = port_of(path)
    return PORTS[port][0] if port else NAME


def beside(folder: Path) -> Path | None:
    bins = [folder, folder / "Contents" / "MacOS"]
    return next((p for d in bins for n in EXES if (p := d / n).is_file()), None)


def _program_files() -> list[Path]:
    return [Path(v) for k in ("ProgramFiles", "ProgramFiles(x86)") if (v := os.environ.get(k))]


def candidates() -> list[Path]:
    found: list[Path] = []
    folders = [PROJECT_ROOT, PROJECT_ROOT.parent] if FROZEN else []
    if DEV_LAUNCHERS:
        folders.append(DEV_LAUNCHERS)
    installed = on_path(PORTS)
    for port, (title, _family, _iwads) in PORTS.items():
        exe_name = f"{port}.exe" if os.name == "nt" else port
        found += [f / exe_name for f in folders]
        if port in installed:
            found.append(installed[port])
        if os.name == "nt":
            for base in _program_files():
                found.append(base / title / exe_name)
                found.append(base / port / exe_name)
        elif sys.platform == "darwin":
            for base in (Path("/Applications"), home() / "Applications"):
                found.append(base / f"{title}.app" / "Contents" / "MacOS" / port)
        else:
            for d in ("/usr/bin", "/usr/games", "/usr/local/bin", "/usr/local/games"):
                found.append(Path(d) / port)
            found.append(Path("/opt") / port / port)
    return list(dict.fromkeys(found))


def search_dirs(exe: Path) -> list[Path]:
    """Folders searched for classic/Boom IWADs, in priority order."""
    dirs: list[Path] = [exe.parent]
    if waddir := os.environ.get("DOOMWADDIR"):
        dirs.append(Path(waddir))
    if wadpath := os.environ.get("DOOMWADPATH"):
        dirs += [Path(p) for p in wadpath.split(os.pathsep) if p.strip()]
    if os.name == "nt":
        dirs.append(home())
    elif sys.platform == "darwin":
        data = home() / "Library" / "Application Support"
        dirs += [data / "doom", data / "Doom", data / "chocolate-doom", data / "dsda-doom"]
    else:
        data = xdg("XDG_DATA_HOME", ".local/share")
        for sub in ("/games/doom", "/doom"):
            dirs += [Path(f"{data}{sub}"), Path(f"/usr/local/share{sub}"), Path(f"/usr/share{sub}")]
    dirs += gzdoom._distributor_dirs()
    seen: set[str] = set()
    out: list[Path] = []
    for d in dirs:
        norm = os.path.normcase(str(d))
        if norm not in seen:
            seen.add(norm)
            out.append(d)
    return out


def _is_wad(path: Path, *, allow_pwad: bool = False) -> bool:
    try:
        with open(path, "rb") as fh:
            magic = fh.read(4)
            return magic == b"IWAD" or (allow_pwad and magic == b"PWAD")
    except OSError:
        return False


def _display_name(file_name: str) -> str:
    lower = file_name.lower()
    if info := KNOWN.get(lower):
        return info.title
    return Path(file_name).stem.upper()


def find_iwads(exe: Path) -> tuple[list[tuple[str, Path]], list[Path]]:
    port = port_of(exe) or "dsda-doom"
    allowed = PORTS[port][2] & set(IWAD_NAMES)
    searched = search_dirs(exe)
    found: dict[str, Path] = {}
    for folder in searched:
        if not folder.is_dir():
            continue
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for entry in entries:
            lower = entry.name.lower()
            if lower not in allowed or lower in found:
                continue
            if entry.is_file() and _is_wad(entry, allow_pwad=lower in ADDON_IWADS):
                found[lower] = entry

    # Drop add-ons whose required base game isn't present.
    for addon, base in list(ADDON_IWADS.items()):
        if addon in found and base not in found:
            del found[addon]

    ordered = sorted(found.items(), key=lambda item: (_ORDER_INDEX.get(item[0], len(_DISPLAY_ORDER)), item[0]))
    picks: list[tuple[str, Path]] = []
    seen_titles: set[str] = set()
    for lower, path in ordered:
        title = _display_name(lower)
        if title not in seen_titles:
            seen_titles.add(title)
            picks.append((title, path))
    return picks, searched


def load(path: Path) -> Options:
    exe = path
    port = port_of(exe) or "dsda-doom"
    title, family, _ = PORTS[port]
    iwads, searched = find_iwads(exe)
    if not iwads:
        raise OptionsError(
            Message("problem.no_iwads_title"),
            Message("problem.no_iwads_detail", port=title),
            searched or [exe.parent],
            title,
            hint=Message("problem.classic_no_iwads_hint"),
        )
    engine = Engine(id=port, name=title, path=exe, config_dir=exe.parent, family=family)
    by_lower = {file.name.lower(): file for _, file in iwads}
    presets = []
    for name, file in iwads:
        base_name = ADDON_IWADS.get(file.name.lower())
        if base_name and base_name in by_lower:
            presets.append(Preset(name=name, section=SECTION, engine_id=port, iwad=by_lower[base_name], mods=[file]))
        else:
            presets.append(Preset(name=name, section=SECTION, engine_id=port, iwad=file, mods=[]))
    return Options(
        path=exe,
        engines={port: engine},
        default_engine=port,
        presets=presets,
        global_args="",
        global_env={},
        cmd_prefix="",
        sections=[SECTION],
        launcher=title,
    )
