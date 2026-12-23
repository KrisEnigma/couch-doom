import os
import types
from pathlib import Path

import pytest

from couch_doom.sources import gzdoom


@pytest.mark.parametrize("app, port, title", [("org.zdoom.UZDoom", "uzdoom", "UZDoom"), ("org.zdoom.GZDoom", "gzdoom", "GZDoom")])
def test_ports_installed_from_flathub_are_found(monkeypatch, tmp_path, app, port, title):
    monkeypatch.setattr(gzdoom, "os", types.SimpleNamespace(name="posix", environ=os.environ))
    monkeypatch.setattr(gzdoom, "sys", types.SimpleNamespace(platform="linux"))
    monkeypatch.setattr(gzdoom, "home", lambda: tmp_path)
    exe = Path("/var/lib/flatpak/exports/bin") / app
    assert exe in gzdoom.candidates()
    assert gzdoom.port_of(exe) == port
    assert gzdoom.label(exe) == title
    assert gzdoom.ini_candidates(exe)[0] == tmp_path / ".var" / "app" / app / "config" / port / f"{port}.ini"
    assert Path("/var/lib/flatpak/app") / app / "current/active/files/share/games" / port in gzdoom._engine_data_dirs(exe)
