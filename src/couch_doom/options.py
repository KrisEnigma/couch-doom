"""The launcher-neutral model every source (DoomRunner, ZDL, ...) is read into."""
from __future__ import annotations

import shutil
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import Message, t

# The cache warmer and a launch can unpack the same preset at once; both would write the same .part file.
_unpack_lock = threading.Lock()


@dataclass
class Engine:
    id: str
    name: str
    path: Path
    config_dir: Path | None
    family: str


@dataclass
class Preset:
    name: str
    section: str
    engine_id: str
    iwad: Path | None
    mods: list[Path]
    mappacks: list[Path] = field(default_factory=list)
    load_maps_after_mods: bool = False
    additional_args: str = ""
    file_param: str = "-file"  # what its launcher loads files with, when that is a setting of the port
    # DoomRunner-only knobs; other launchers leave them empty.
    selected_config: str = ""
    alternative_paths: dict[str, str] = field(default_factory=dict)
    env_vars: dict[str, str] = field(default_factory=dict)
    groups: dict[str, dict] = field(default_factory=dict)
    # The checked mod list in order, where a str is a custom command-line argument rather than a file.
    mod_entries: list[Path | str] = field(default_factory=list)
    # (archive, member, destination): files that only exist once unpacked, done lazily by unpack().
    unpack: list[tuple[Path, str, Path]] = field(default_factory=list)
    # A file the launcher itself starts (RetroDECK's .doom): passed alone, instead of the IWAD and mods read from it.
    game_file: Path | None = None
    # When set, game_file is written by prepare(): a list of links to these, for names the launcher can't open.
    listed: list[Path] = field(default_factory=list)
    issues: list[Message] = field(default_factory=list)  # problems the source found while reading the preset


def _write_list(target: Path, files: list[Path]) -> None:
    """`target` naming plain links beside it, one per file, in order."""
    target.parent.mkdir(parents=True, exist_ok=True)
    names = []
    for number, file in enumerate(files):
        link = target.with_name(f"{number:03d}{file.suffix.lower()}")
        link.unlink(missing_ok=True)
        link.symlink_to(file)
        names.append(link.name)
    target.write_text("\n".join(names) + "\n", encoding="utf-8")


def unpack(preset: Preset) -> str | None:
    """Extract the preset's archive members if they aren't already; returns an error message on failure."""
    with _unpack_lock:
        for archive, member, dest in preset.unpack:
            try:
                if dest.is_file() and dest.stat().st_mtime >= archive.stat().st_mtime:
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_suffix(dest.suffix + ".part")
                # Stream: members can be hundreds of MB, and reading one whole would hold it all in memory.
                with zipfile.ZipFile(archive) as zf, zf.open(member) as src, tmp.open("wb") as out:
                    shutil.copyfileobj(src, out, 1024 * 1024)
                tmp.replace(dest)
            except (OSError, KeyError, zipfile.BadZipFile) as exc:
                return t("problem.unpack_failed", member=Path(member).name, archive=archive.name, error=exc)
        return None


def prepare(preset: Preset) -> str | None:
    """Get everything the preset needs on disk just before it is played; returns an error message on failure."""
    if preset.listed and preset.game_file:
        try:
            _write_list(preset.game_file, preset.listed)
        except OSError as exc:
            return t("toast.could_not_start", exc=exc)
    return unpack(preset)


@dataclass
class Options:
    path: Path
    engines: dict[str, Engine]
    default_engine: str
    presets: list[Preset]
    global_args: str
    global_env: dict[str, str]
    cmd_prefix: str
    sections: list[str]
    launcher: str = ""  # display name of the launcher these presets came from

    def engine_for(self, preset: Preset) -> Engine | None:
        return self.engines.get(preset.engine_id or self.default_engine)


class OptionsError(Exception):
    """Why no presets could be loaded, phrased for the player rather than as a traceback.

    The title, detail and hint may be catalog Messages: they read in whatever language is shown when they are,
    so the notice screen follows a language change and never shows English text in another language's UI."""

    def __init__(self, title: str | Message, detail: str | Message, tried: list[Path], launcher: str = "",
                 hint: str | Message = ""):
        super().__init__(f"{title}: {detail}")
        self._title, self._detail, self.tried, self.launcher = title, detail, tried, launcher
        self._hint = hint  # what to do about it; {pick} becomes the launcher-picker button

    @property
    def title(self) -> str:
        return str(self._title)

    @title.setter
    def title(self, value: str | Message) -> None:
        self._title = value

    @property
    def detail(self) -> str:
        return str(self._detail)

    @detail.setter
    def detail(self, value: str | Message) -> None:
        self._detail = value

    @property
    def hint(self) -> str:
        return str(self._hint)

    @hint.setter
    def hint(self, value: str | Message) -> None:
        self._hint = value


def empty_options(path: Path, launcher: str = "") -> Options:
    return Options(path, {}, "", [], "", {}, "", [], launcher)
