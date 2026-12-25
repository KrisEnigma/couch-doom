"""Turn a DoomRunner preset into an engine command line."""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import log
from .config import home
from .engine_traits import FAMILIES, Traits, compat_flag_args
from .i18n import Message
from .known import ADDON_IWADS
from .options import Options, Preset

GAME_EXTS = {".wad", ".pk3", ".pk7", ".ipk3", ".pke", ".zip", ".deh", ".hhe", ".bex"}

# DoomRunner LaunchMode enum.
LAUNCH_DEFAULT, LAUNCH_MAP, LAUNCH_SAVE, LAUNCH_RECORD_DEMO = 0, 1, 2, 3

_FILES = object()  # where the load-file group goes


@dataclass
class LaunchCommand:
    argv: list[str]
    cwd: Path | None
    env: dict[str, str]
    issues: list[Message] = field(default_factory=list)  # str() each one where it is shown
    program: Path | None = None  # the port's own file, when that is what gets started
    folders: list[Path] = field(default_factory=list)  # made before it runs: not every port does, and DoomRunner does

    @property
    def ok(self) -> bool:
        return not self.issues

    def display(self) -> str:
        return cmdline(self.argv)


def cmdline(argv: list[str]) -> str:
    """argv quoted the way this OS's shell would need it."""
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def split_args(text: str, strict: bool = True) -> list[str]:
    """Split like this OS's command line, as DoomRunner does. On Windows only double quotes group, twice inside them
    is a quote, and backslashes are part of the paths. `strict` raises ValueError on a quote that is never closed,
    which otherwise lasts to the end."""
    windows = os.name == "nt"
    args: list[str] = []
    current, quote, started = "", "", False
    i = 0
    while i < len(text):
        char = text[i]
        i += 1
        if quote and char == quote:
            if windows and text[i:i + 1] == '"':
                current += '"'
                i += 1
            else:
                quote = ""
        elif not windows and char == "\\" and quote != "'" and i < len(text) and (not quote or text[i] in '"\\$`'):
            current, started = current + text[i], True
            i += 1
        elif quote:
            current += char
        elif char == '"' or char == "'" and not windows:
            quote, started = char, True
        elif char.isspace():
            if started:
                args.append(current)
            current, started = "", False
        else:
            current, started = current + char, True
    if quote and strict:
        raise ValueError("No closing quotation")
    return [*args, current] if started else args


def _expand_mappack(path: Path) -> list[Path]:
    if path.is_dir():
        return sorted(
            (p for p in path.iterdir() if p.is_file() and p.suffix.lower() in GAME_EXTS),
            key=lambda p: p.name.lower(),
        )
    return [path]


def _expand_dmb(path: Path, seen: frozenset[Path] = frozenset(), preset: str = "", via: Path | None = None) -> list[Path]:
    """Expand a DoomRunner mod bundle into its listed files."""
    if path.suffix.lower() != ".dmb":
        return [path]

    bundle = path.resolve()
    if bundle in seen:
        return []
    try:
        lines = bundle.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as exc:
        # The engine cannot use a raw .dmb, so pass nothing and leave a note instead of a confusing launch error.
        # A nested path is not in the launcher's preset list, so name the preset and the bundle that listed this one.
        where = [part for part in (f"for preset {preset}" if preset else "",
                                    f"listed by {via.name}" if via is not None else "") if part]
        log.write(f"Couldn't read mod bundle {path.name}{' ' + ', '.join(where) if where else ''}", str(exc))
        return []

    nested = seen | {bundle}
    entries: list[Path] = []
    for line in lines:
        item = line.strip()
        if not item or item.startswith("#"):
            continue
        entry = Path(item)
        if not entry.is_absolute():
            entry = bundle.parent / entry
        entries.extend(_expand_dmb(entry, nested, preset, bundle))
    return entries


def presented_files(preset: Preset) -> tuple[Path | None, list[Path]]:
    """The IWAD and files to take title art, logo and music from: an add-on IWAD stands on its base game."""
    files = load_order(preset)
    iwad = preset.iwad
    base_name = ADDON_IWADS.get(iwad.name.lower()) if iwad else None
    if base_name and iwad.parent.is_dir():
        base = next((f for f in iwad.parent.iterdir() if f.name.lower() == base_name and f.is_file()), None)
        if base:
            return base, [iwad, *files]
    return iwad, files


def load_rows(preset: Preset) -> list[list[Path]]:
    """Checked map packs and mods, in the order the launcher loads them.

    Each entry is its own list, and a bundle stays in that list ahead of the files it names.
    The preset's face uses the first entry that has one, so a mod lower in DoomRunner's list
    still launches but doesn't replace the title of the entry above it.
    """
    def map_rows() -> list[list[Path]]:
        rows = []
        for mp in preset.mappacks:
            if not mp.exists():
                continue
            row: list[Path] = []
            for f in _expand_mappack(mp):
                row.append(f)
                if f.suffix.lower() == ".dmb":
                    row.extend(_expand_dmb(f, preset=preset.name))
            if row:
                rows.append(row)
        return rows

    def mod_rows() -> list[list[Path]]:
        rows = []
        for mod in preset.mods:
            if mod.suffix.lower() == ".dmb":
                row = [mod, *_expand_dmb(mod, preset=preset.name)]
            else:
                row = _expand_dmb(mod, preset=preset.name)
            if row:
                rows.append(row)
        return rows

    maps, mods = map_rows(), mod_rows()
    return [*mods, *maps] if preset.load_maps_after_mods else [*maps, *mods]


def load_order(preset: Preset) -> list[Path]:
    """Files after the IWAD, in the order the engine loads them, with DoomRunner bundles expanded.

    This is the shared list for title art, logos, music and the generic launch path; DoomRunner's own
    argument builder keeps its special dehacked/custom-argument ordering. Bundle paths stay out:
    the engine never loads a .dmb itself.
    """
    return [path for row in load_rows(preset) for path in row if path.suffix.lower() != ".dmb"]


def _file_args(files: list[Path], param: str = "-file") -> list[str]:
    """One -deh for every patch, as ZDL and Doom Launcher do: Chocolate Doom only reads the first one it finds."""
    patches = [str(f) for f in files if f.suffix.lower() in (".deh", ".bex")]
    plain = [str(f) for f in files if str(f) not in patches]
    return [*([*split_args(param, strict=False), *plain] if plain else []), *(["-deh", *patches] if patches else [])]


def _doomrunner_file_args(preset: Preset, traits: Traits) -> list[str]:
    """DoomRunner's ordering: dehacked files and custom arguments stay where they are in the lists,
    every other file goes into one load-file group placed where the first of them appeared."""
    args: list = []
    maps: list[str] = []
    mods: list[str] = []

    def add(group: list[str], f: Path) -> None:
        for entry in _expand_dmb(f, preset=preset.name):
            ext = entry.suffix.lower()
            if ext in (".deh", ".hhe"):
                args.extend(["-deh", str(entry)])
            elif ext == ".bex":
                args.extend(["-bex", str(entry)])
            else:
                if not maps and not mods:
                    args.extend([traits.spec.load_param, _FILES])
                group.append(str(entry))

    for mp in preset.mappacks:
        if mp.exists():
            for f in _expand_mappack(mp):
                add(maps, f)
    for entry in preset.mod_entries or preset.mods:
        if isinstance(entry, str):
            args += split_args(entry, strict=False)
        else:
            add(mods, entry)

    files = [*mods, *maps] if preset.load_maps_after_mods else [*maps, *mods]
    return [a for arg in args for a in (files if arg is _FILES else [arg])]


def _doomrunner_option_args(preset: Preset, traits: Traits) -> list[str]:
    g = preset.groups
    launch, gameplay, compat = g.get("launch", {}), g.get("gameplay", {}), g.get("compat", {})
    video, audio = g.get("video", {}), g.get("audio", {})
    args: list[str] = []

    mode = launch.get("launch_mode", LAUNCH_DEFAULT)
    if mode == LAUNCH_MAP:
        args += traits.map_args(launch.get("map_name") or "")
    elif mode == LAUNCH_SAVE:
        args += traits.load_game_args(launch.get("save_file") or "", preset.alternative_paths.get("save_dir"))

    direct = mode in (LAUNCH_MAP, LAUNCH_RECORD_DEMO)
    if direct:
        args += ["-skill", str(gameplay.get("skill_num", 3))]
    if direct or mode == LAUNCH_DEFAULT:
        for key, flag in (("no_monsters", "-nomonsters"), ("fast_monsters", "-fast"), ("monsters_respawn", "-respawn")):
            if gameplay.get(key):
                args.append(flag)
        if gameplay.get("pistol_start") and traits.pistol_start:
            args.append(traits.pistol_start)
        if gameplay.get("allow_cheats"):
            args += traits.cheats
        if traits.detailed_options:
            for key, cvar in (("dmflags1", "+dmflags"), ("dmflags2", "+dmflags2"), ("dmflags3", "+dmflags3")):
                if gameplay.get(key):
                    args += [cvar, str(gameplay[key])]
        if (compat_mode := compat.get("compat_mode", -1)) >= 0:
            args += traits.compat_mode_args(compat_mode)
        if traits.detailed_options:
            args += compat_flag_args(compat.get("compatflags1", 0), compat.get("compatflags2", 0))

    if (monitor := video.get("monitor_idx", 0)) > 0:
        args += ["+vid_adapter", traits.monitor_index(monitor - 1)]
    if video.get("resolution_x"):
        args += ["-width", str(video["resolution_x"])]
    if video.get("resolution_y"):
        args += ["-height", str(video["resolution_y"])]
    if video.get("show_fps"):
        args += ["+vid_fps", "1"]

    for key, flag in (("no_sound", "-nosound"), ("no_sfx", "-nosfx"), ("no_music", "-nomusic")):
        if audio.get(key):
            args.append(flag)
    return args


def _present(preset: Preset, path: Path) -> bool:
    if path.exists():
        return True
    return any(dest == path and archive.exists() for archive, _, dest in preset.unpack)


_LIB_PATHS = ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "LIBPATH")


def engine_environ(environ, frozen: bool | None = None) -> dict[str, str]:
    """The environment games should start with.

    A PyInstaller build puts its own _internal folder first on the library path so CouchDoom finds its bundled libraries.
    Left in place, every game inherits it and loads those (older) copies of libstdc++ and friends instead of the
    system's, and anything built against a newer one dies at startup ("GLIBCXX_3.4.32 not found"). PyInstaller keeps
    the original value as <NAME>_ORIG, so the game gets exactly what CouchDoom itself was started with.

    After an update CouchDoom is started by its older copy, so that original value has their _internal folders in it.
    """
    env = dict(environ)
    if getattr(sys, "frozen", False) if frozen is None else frozen:
        for name in _LIB_PATHS:
            folders = env.pop(f"{name}_ORIG", "").split(":")
            kept = ":".join(f for f in folders if f and Path(f).name != "_internal")
            env.pop(name, None)
            if kept:  # an empty one would mean the current folder
                env[name] = kept
    return env


_FLATPAK = re.compile(r"^(.*/flatpak)/(?:app/([^/]+)/|exports/bin/([^/]+)$)")


def flatpak_app(exe: Path) -> tuple[str, Path] | None:
    """The app id and install folder when `exe` belongs to a Flatpak: its exported command, or the program inside the
    app's own files, which is what DoomRunner saves."""
    m = _FLATPAK.match(exe.as_posix())
    return (m[2] or m[3], Path(m[1]) / "app" / (m[2] or m[3])) if m else None


def _flatpak_run(app: str, preset: Preset, config: Path | None) -> list[str]:
    """How DoomRunner starts a Flatpak port. The program inside can't run on its own, as its libraries are only there in
    the sandbox, and the sandbox hides the player's folders: each one the preset uses is shared for this game."""
    files = [preset.iwad, config, *load_order(preset)]
    folders = {f.parent.as_posix() for f in files if f}
    folders |= {Path(d).as_posix() for d in preset.alternative_paths.values() if d}
    folders = {f for f in folders if Path(f).root}  # Flatpak refuses to start with a relative one
    own = (home() / ".var" / "app" / app).as_posix()
    shared: list[str] = []
    for folder in sorted(folders):  # a folder sorts ahead of what is inside it
        if not any(Path(folder).is_relative_to(top) for top in (own, *shared)):
            shared.append(folder)
    escaped = (folder.replace("\\", "\\\\").replace(":", "\\:") for folder in shared)
    return ["flatpak", "run", *(f"--filesystem={folder}" for folder in escaped), app]


def allow_running(program: Path | None) -> None:
    """A port or AppImage fresh from the browser isn't marked as a program, and Linux and macOS refuse to start it."""
    if program is None or os.name == "nt":
        return
    try:
        if not program.is_file() or os.access(program, os.X_OK):
            return
        with program.open("rb") as f:
            head = f.read(4)
        if head == b"\x7fELF" or head[:2] == b"#!" or head in _MACH_O:
            program.chmod(program.stat().st_mode | 0o100)
            log.write("marked as a program", str(program))
    except OSError as exc:
        log.write("couldn't mark as a program", f"{program}: {exc}")


_MACH_O = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")


def build_commands(opts: Options) -> list[LaunchCommand]:
    """Every preset's command. The process environment is cleaned once for all of them: copying it per preset
    was most of the time a large library spent building its list."""
    base = engine_environ(os.environ)
    return [build_command(opts, preset, base) for preset in opts.presets]


def build_command(opts: Options, preset: Preset, base_env: dict[str, str] | None = None) -> LaunchCommand:
    issues: list[Message] = list(preset.issues)
    engine = opts.engine_for(preset)
    env = {**(engine_environ(os.environ) if base_env is None else base_env), **opts.global_env, **preset.env_vars}

    if engine is None:
        return LaunchCommand([], None, env, [Message("problem.engine_unset", engine=preset.engine_id)])
    flatpak = None if preset.game_file else flatpak_app(engine.path)  # RetroDECK can already see its own folders
    if not engine.path.exists() and not (flatpak and flatpak[1].is_dir()):
        issues.append(Message("problem.engine_missing", path=str(engine.path)))

    argv = []
    folders: list[Path] = []
    cfg = None
    if preset.selected_config:
        cfg = Path(preset.selected_config)
        if not cfg.is_absolute():
            cfg_dir = preset.alternative_paths.get("config_dir") or engine.config_dir
            cfg = Path(cfg_dir) / cfg if cfg_dir else cfg
        argv += ["-config", str(cfg)]

    if preset.iwad:
        if not _present(preset, preset.iwad):
            issues.append(Message("problem.iwad_missing", name=preset.iwad.name, path=str(preset.iwad)))
        if not preset.game_file:
            argv += ["-iwad", str(preset.iwad)]

    for mp in preset.mappacks:
        if not mp.exists():
            issues.append(Message("problem.mappack_missing", name=mp.name, path=str(mp)))
    for mod in preset.mods:
        if not _present(preset, mod):
            issues.append(Message("problem.mod_missing", name=mod.name, path=str(mod)))
    if preset.game_file:
        argv += ["-s", "doom", str(preset.game_file)]  # RetroDECK's own command line, which takes nothing else
    elif engine.family in FAMILIES:
        traits = Traits(engine.family, engine.path)
        argv += _doomrunner_file_args(preset, traits)
        # Ports that don't know these flags can refuse to start, so they're only passed where supported.
        if (save_dir := preset.alternative_paths.get("save_dir")) and traits.spec.save_dir_param:
            argv += [traits.spec.save_dir_param, save_dir]
            folders.append(Path(save_dir))
        if (shot_dir := preset.alternative_paths.get("screenshot_dir")) and traits.screenshot_dir_param:
            argv += [traits.screenshot_dir_param, shot_dir]
            folders.append(Path(shot_dir))
        argv += _doomrunner_option_args(preset, traits)
    else:
        argv += _file_args(load_order(preset), preset.file_param)

    argv += split_args(opts.global_args, strict=False)
    argv += split_args(preset.additional_args, strict=False)

    start = _flatpak_run(flatpak[0], preset, cfg) if flatpak else [str(engine.path)]
    cwd = engine.path.parent
    if flatpak and not cwd.is_dir():
        cwd = None  # an update of the app replaced the folder
    return LaunchCommand([*split_args(opts.cmd_prefix, strict=False), *start, *argv], cwd, env, issues, None if flatpak else engine.path, folders)


@dataclass
class LaunchResult:
    returncode: int | None
    seconds: float
    error: str | None = None


def run_blocking(cmd: LaunchCommand) -> LaunchResult:
    start = time.monotonic()
    try:
        proc = subprocess.Popen(cmd.argv, cwd=cmd.cwd, env=cmd.env)
    except OSError as exc:
        return LaunchResult(None, 0.0, str(exc))
    code = proc.wait()
    return LaunchResult(code, time.monotonic() - start)
