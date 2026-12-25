"""Presets from a Windows launcher under Wine or Proton name a Windows port, which can't start on its own here."""
from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

from ..config import home
from ..i18n import Message
from ..options import Options
from ..wine import runs_windows_programs
from . import classic, gzdoom

_STANDS_IN = {"gzdoom": ("gzdoom", "uzdoom"), "uzdoom": ("uzdoom", "gzdoom")}  # one continues the other


def _installed(exe: Path) -> Path | None:
    """This system's own version of a Windows port, or the closest one to it."""
    port = exe.stem.lower()
    module = gzdoom if port in gzdoom.PORTS else classic if port in classic.PORTS else None
    if module is None:
        return None
    found = [p for p in module.candidates() if p.suffix.lower() != ".exe" and p.is_file()]
    for folder in (exe.parent, home() / "Applications"):
        try:
            found += sorted(p for p in folder.iterdir() if p.suffix.lower() == ".appimage" and p.is_file())
        except OSError:
            pass
    return next((p for name in _STANDS_IN.get(port, (port,)) for p in found if module.port_of(p) == name), None)


def use_native_ports(opts: Options) -> Options:
    """Swap each Windows port for the one installed here, and say so on its presets when there is none."""
    if os.name == "nt":
        return opts
    for key, engine in opts.engines.items():
        if engine.path.suffix.lower() != ".exe" or runs_windows_programs(engine.path, opts.cmd_prefix):
            continue
        presets = [p for p in opts.presets if (p.engine_id or opts.default_engine) == key]
        if native := _installed(engine.path):
            opts.engines[key] = replace(engine, path=native)
            for preset in presets:
                preset.selected_config = ""  # the port would write this system's settings into the Windows ones
        elif engine.path.is_file():
            for preset in presets:
                preset.issues.append(Message("problem.windows_port", name=engine.path.name))
    return opts
