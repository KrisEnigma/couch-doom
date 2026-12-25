"""Settings written by a Windows program that runs under Wine or Proton, read from the Linux or Mac side."""
from __future__ import annotations

import os
import re
from pathlib import Path

from .config import home, xdg

_BINFMT = Path("/proc/sys/fs/binfmt_misc")  # what Linux starts through another program, like .exe through Wine
_DRIVE = re.compile(r"^([a-zA-Z]):[\\/]")


def prefixes(settings: Path) -> list[Path]:
    """The Wine prefixes the program may run in: the one its settings are in, or else any the player has."""
    own = next((p for p in settings.parents if (p / "dosdevices").is_dir()), None)
    if own:
        return [own]
    found = [Path(p)] if (p := os.environ.get("WINEPREFIX")) else []
    steam = (xdg("XDG_DATA_HOME", ".local/share") / "Steam", home() / ".steam" / "steam",
             home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam")
    for root in steam:
        found += sorted((root / "steamapps" / "compatdata").glob("*/pfx"))
    return [p for p in dict.fromkeys([*found, home() / ".wine"]) if (p / "dosdevices").is_dir()]


def local_path(value: str, prefixes: list[Path]) -> Path | None:
    r"""Where a path like Z:\home\deck\doom2.wad is on this system; None when it isn't a Windows one."""
    if os.name == "nt" or not (drive := _DRIVE.match(value)):
        return None
    letter = drive[1].lower()
    rest = value[3:].replace("\\", "/").lstrip("/")
    root = Path("/") / rest  # Z: is the whole disk unless the player changed it
    if letter == "z" and root.exists():
        return root
    drives = [prefix / "dosdevices" / f"{letter}:" for prefix in prefixes]
    found = next((p for d in drives if (p := d / rest).exists()), None)
    if found:
        # The drive's own link is followed: a Flatpak port can't see the prefix it is in.
        link = next(d for d in drives if found.is_relative_to(d))
        return link.resolve() / rest
    return root if letter == "z" else None


def runs_windows_programs(program: Path, prefix: str) -> bool:
    """Whether a .exe starts here as it is: through the player's own command prefix, or a system set up for it."""
    if re.search(r"wine|proton", prefix, re.IGNORECASE):
        return True
    if not os.access(program, os.X_OK):
        return False
    try:
        if (_BINFMT / "status").read_text().strip() != "enabled":
            return False
        entries = [f.read_text(errors="replace") for f in _BINFMT.iterdir() if f.name not in ("register", "status")]
        return any(e.startswith("enabled") and "magic 4d5a" in e for e in entries)
    except OSError:
        return False
