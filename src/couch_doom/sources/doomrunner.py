"""Read-only view of DoomRunner's options.json."""
from __future__ import annotations

import json
import os
import re
import sys
from functools import cached_property
from pathlib import Path

from .. import engine_traits
from ..config import DEV_LAUNCHERS, FROZEN, PROJECT_ROOT, home, on_path, xdg
from ..options import Engine, Options, Preset

NAME = "DoomRunner"
EXES = ("doomrunner.exe", "doomrunner")
SETTINGS_NAMES = ("options.json",)
FLATPAK = "io.github.Youda008.DoomRunner"

# DoomRunner's OptionsStorage enum.
DONT_STORE, STORE_GLOBALLY, STORE_TO_PRESET = 0, 1, 2

_STORAGE_KEYS = {
    "launch": ("launch_opts", "launch_options"),
    "gameplay": ("gameplay_opts", "gameplay_options"),
    "compat": ("compat_opts", "compatibility_options"),
    "video": ("video_opts", "video_options"),
    "audio": ("audio_opts", "audio_options"),
}


def candidates() -> list[Path]:
    env = os.environ.get("DOOMRUNNER_OPTIONS")
    if env:
        return [Path(env)]
    # Portable DoomRunner keeps options.json beside its exe; it may sit in a sibling folder to CouchDoom.
    # Installed DoomRunner keeps it in the per-user app data folder.
    found = [PROJECT_ROOT / "options.json", PROJECT_ROOT.parent / "options.json",
             PROJECT_ROOT.parent / "DoomRunner" / "options.json"] if FROZEN else []
    if DEV_LAUNCHERS:
        found.append(DEV_LAUNCHERS / "DoomRunner" / "options.json")
    if os.name == "nt":
        for var in ("LOCALAPPDATA", "APPDATA"):
            if base := os.environ.get(var):
                found.append(Path(base) / "DoomRunner" / "options.json")
    elif sys.platform == "darwin":
        found.append(home() / "Library" / "Application Support" / "DoomRunner" / "options.json")
    else:
        found += [xdg("XDG_DATA_HOME", ".local/share") / "DoomRunner" / "options.json",
                  home() / f".var/app/{FLATPAK}/data/DoomRunner/options.json",
                  home() / f".var/app/{FLATPAK}/.local/share/DoomRunner/options.json"]
    return found


def matches(path: Path) -> bool:
    return path.suffix.lower() == ".json" and path.name.lower() != "retrodeck.json"


def _section_title(raw: str) -> str:
    return raw.strip().strip("-").strip() or "Presets"


def _program_dirs(settings_dir: Path) -> list[Path]:
    """Where DoomRunner's program may be when its settings are elsewhere. Its relative paths start at the program."""
    if (settings_dir / EXES[os.name != "nt"]).is_file():
        return []
    if FLATPAK in settings_dir.parts:
        return [Path("/app/bin")]
    found = [p.resolve().parent for p in on_path(("DoomRunner",)).values()]
    if os.name == "nt":
        found += [Path(d) / "DoomRunner" for k in ("ProgramFiles", "ProgramFiles(x86)") if (d := os.environ.get(k))]
        found += [d for d in (PROJECT_ROOT, PROJECT_ROOT.parent, PROJECT_ROOT.parent / "DoomRunner")
                  if FROZEN and (d / "DoomRunner.exe").is_file()]
    return list(dict.fromkeys(found))


class _Paths:
    """Turns the paths in options.json into absolute ones."""

    def __init__(self, base: Path) -> None:
        self.base = base

    @cached_property
    def others(self) -> list[Path]:
        return _program_dirs(self.base)

    def __call__(self, value: str | None) -> Path | None:
        if not value:
            return None
        p = Path(value)
        if p.is_absolute():
            return p
        here = self.base / p
        if here.exists():
            return here
        # The program's folder may not exist out here (a Flatpak's /app/bin), so ".." is resolved by name.
        moved = [Path(os.path.normpath(d / p)) for d in self.others]
        if p.parts[0] == "..":  # wherever the program is, enough ".." end at the root
            moved.append(Path(self.base.anchor, *(part for part in p.parts if part != "..")))
        return next((m for m in moved if m.exists()), here)


def _folder_name(preset: str) -> str:
    """The folder DoomRunner names after a preset: only the characters it takes for safe are left."""
    return re.sub(r"[^a-zA-Z0-9_ !#$&'()+,\-.;=@\[\]^~]", "", preset)


def _own_folders(raw: dict, global_opts: dict, data_dir: Path | None, locate: _Paths) -> dict[str, str]:
    """Where a preset keeps its settings, saves, demos and screenshots. DoomRunner can name those folders after every
    preset, and then writes nothing in them. Relative ones start at the port's data folder."""
    out = dict(raw.get("alternative_paths") or {})
    for kind in ("config", "save", "demo", "screenshot"):
        key = f"{kind}_dir"
        by_name = global_opts.get(f"use_preset_name_as_{key}")
        if by_name is None:  # one setting for all but the configuration, before 1.9.0
            by_name = kind != "config" and global_opts.get("use_preset_name_as_dir")
        value = _folder_name(raw.get("name") or "") if by_name else out.get(key)
        if not value:
            continue
        there = data_dir / value if data_dir else None  # an absolute one stays as it is
        beside = locate(value)
        # Without the port's folder, or when only the other one is there, it's the one next to DoomRunner.
        out[key] = os.path.normpath(beside if there is None or not by_name and not there.exists() and beside.exists() else there)
    return out


def load(path: Path) -> Options:
    data = json.loads(path.read_text(encoding="utf-8"))
    locate = _Paths(path.parent)

    engines_block = data.get("engines") or {}
    engines: dict[str, Engine] = {}
    data_dirs: dict[str, Path] = {}
    global_opts = data.get("global_options") or {}
    for e in engines_block.get("engine_list") or []:
        exe = locate(e.get("path"))
        if not exe:
            continue
        eid = e.get("id") or e.get("name") or str(exe)
        engines[eid] = Engine(
            id=eid,
            name=e.get("name") or exe.stem,
            path=exe,
            config_dir=locate(e.get("config_dir")),
            family=engine_traits.detect(e.get("family"), exe),
        )
        data_dirs[eid] = locate(e.get("data_dir")) or engines[eid].config_dir or exe.parent

    storage = data.get("options_storage") or {}
    global_groups = {
        group: data.get(json_key) or {}
        for group, (_, json_key) in _STORAGE_KEYS.items()
    }

    presets: list[Preset] = []
    sections: list[str] = []
    section = "Presets"
    for raw in data.get("presets") or []:
        if raw.get("separator"):
            section = _section_title(raw.get("name", ""))
            continue
        if section not in sections:
            sections.append(section)

        groups: dict[str, dict] = {}
        for group, (storage_key, json_key) in _STORAGE_KEYS.items():
            mode = storage.get(storage_key, STORE_GLOBALLY)
            if mode == STORE_TO_PRESET:
                groups[group] = raw.get(json_key) or {}
            elif mode == STORE_GLOBALLY:
                groups[group] = global_groups[group]
            else:
                groups[group] = {}

        entries: list[Path | str] = []
        for m in raw.get("mods") or []:
            if m.get("separator") or not m.get("checked", True):
                continue
            if m.get("cmd_argument"):
                entries.append(m.get("value") or "")
            elif p := locate(m.get("path")):
                entries.append(p)

        presets.append(
            Preset(
                name=raw.get("name", "Unnamed"),
                section=section,
                engine_id=raw.get("selected_engine") or "",
                iwad=locate(raw.get("selected_IWAD")),
                mods=[e for e in entries if isinstance(e, Path)],
                mod_entries=entries,
                mappacks=[
                    p for v in raw.get("selected_mappacks") or [] if (p := locate(v))
                ],
                load_maps_after_mods=bool(raw.get("load_maps_after_mods")),
                additional_args=raw.get("additional_args") or "",
                selected_config=raw.get("selected_config") or "",
                alternative_paths=_own_folders(raw, global_opts, data_dirs.get(raw.get("selected_engine") or engines_block.get("default_engine") or ""), locate),
                env_vars=raw.get("env_vars") or {},
                groups=groups,
            )
        )

    return Options(
        path=path,
        engines=engines,
        default_engine=engines_block.get("default_engine") or "",
        presets=presets,
        global_args=global_opts.get("additional_args") or "",
        global_env=global_opts.get("env_vars") or {},
        cmd_prefix=global_opts.get("cmd_prefix") or "",
        sections=sections,
        launcher=NAME,
    )
