from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Iterable
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
PACKAGE_DIR = Path(__file__).resolve().parent
# A packaged build keeps user data (state, soundfonts) beside the exe and read-only assets in the bundle.
PROJECT_ROOT = Path(sys.executable).parent if FROZEN else PACKAGE_DIR.parents[1]
# A macOS app's executable sits in CouchDoom.app/Contents/MacOS; "beside the app" means the folder holding the .app.
APP_BUNDLE = FROZEN and sys.platform == "darwin" and PROJECT_ROOT.parent.name == "Contents"
if APP_BUNDLE:
    PROJECT_ROOT = PROJECT_ROOT.parents[2]
SOURCE_TREE = not FROZEN and (PROJECT_ROOT / "pyproject.toml").is_file()
ASSET_DIR = Path(sys._MEIPASS) / "assets" if FROZEN else PACKAGE_DIR / "assets"


def home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def self_location() -> Path | None:
    """Where the user keeps CouchDoom: a sensible place to start looking for a launcher beside it.

    None for source/pip/AUR runs, translocated macOS apps, or a folder that is missing or unreadable.
    """
    if not FROZEN:
        return None
    path = PROJECT_ROOT
    if "AppTranslocation" in path.parts:  # Gatekeeper's randomized, read-only copy of a quarantined app
        return None
    return path if path.is_dir() and os.access(path, os.R_OK | os.X_OK) else None


def on_path(names: Iterable[str]) -> dict[str, Path]:
    """The programs among `names` that are on PATH. On Windows each folder is listed once: shutil.which tries every
    extension in every folder, thousands of disk checks for the ports CouchDoom knows."""
    if os.name != "nt":
        return {name: Path(found) for name in names if (found := shutil.which(name))}
    wanted = {f"{name}.exe": name for name in names}
    found: dict[str, Path] = {}
    for folder in dict.fromkeys(os.environ.get("PATH", "").split(os.pathsep)):
        folder = folder.strip('"')
        if not folder:
            continue
        try:
            entries = os.listdir(folder)
        except OSError:
            continue
        for entry in entries:
            if (name := wanted.get(entry.lower())) and name not in found:
                found[name] = Path(folder) / entry
    return found


def xdg(var: str, default: str) -> Path:
    value = os.environ.get(var)
    return Path(value) if value and Path(value).is_absolute() else home() / default


def _user_data_dir() -> Path:
    """Where an installed copy (pip, AUR) keeps its state: the install dir itself is read-only."""
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or home() / "AppData" / "Local") / "CouchDoom"
    if sys.platform == "darwin":
        return home() / "Library" / "Application Support" / "CouchDoom"
    return xdg("XDG_DATA_HOME", ".local/share") / "couch-doom"


# The app bundle can't hold state: Gatekeeper may run a downloaded app from a read-only, randomized copy.
DATA_DIR = PROJECT_ROOT if (FROZEN and not APP_BUNDLE) or SOURCE_TREE else _user_data_dir()
if override := os.environ.get("COUCHDOOM_DATA_DIR"):
    DATA_DIR = Path(override)  # a throwaway settings folder, for trying first-run and after-update screens
# The author's own launcher folder, searched only when running from source; a release must not list it.
DEV_LAUNCHERS = Path(r"D:\Standalone\UZDoom") if SOURCE_TREE and os.name == "nt" else None
DEFAULT_OPTIONS = Path(r"D:\Standalone\UZDoom\DoomRunner\options.json")
STATE_DIR = DATA_DIR / "state"
STATE_FILE = STATE_DIR / "settings.ini"
# Released builds used last_played.json; a brief main-only settings.json never shipped.
LEGACY_STATE_FILES = (STATE_DIR / "last_played.json", STATE_DIR / "settings.json")
LOG_FILE = STATE_DIR / "couch-doom.log"


def migrate_legacy_state_file() -> None:
    """Convert last_played.json (or an unreleased settings.json) into settings.ini when needed."""
    if STATE_FILE.exists():
        return
    from .state import adopt_legacy_json_settings

    for legacy in LEGACY_STATE_FILES:
        if not legacy.is_file():
            continue
        try:
            adopt_legacy_json_settings(legacy, STATE_FILE)
            return
        except (OSError, ValueError) as exc:
            from . import log

            log.write("settings migrate failed", f"{legacy} → {STATE_FILE}: {exc}")
            return
