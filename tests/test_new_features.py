"""Play time, and searching by file name."""
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pygame

from couch_doom import i18n, launch, playtime, ui
from couch_doom.options import Preset
from couch_doom.ui import App, Row


# ---------- play time ----------

def test_play_time_adds_up_and_survives_a_restart(tmp_path):
    store = playtime.Playtime(tmp_path / "state" / "playtime.json")
    store.record("Eviternity", 125, now=1000.0)
    store.record("Eviternity", 3600, now=5000.0)

    again = playtime.Playtime(tmp_path / "state" / "playtime.json")
    stats = again.get("Eviternity")
    assert stats == playtime.Stats(3725.0, 2, 5000.0)
    assert again.get("Sunlust") is None
    assert not list((tmp_path / "state").glob("*.tmp"))


def test_a_damaged_play_time_file_is_ignored(tmp_path):
    path = tmp_path / "playtime.json"
    path.write_text("{not json", encoding="utf-8")
    store = playtime.Playtime(path)
    assert store.get("x") is None
    path.write_text(json.dumps({"ok": {"seconds": 60, "launches": 1, "last": 1}, "bad": {"seconds": "x"},
                                "never": {"seconds": 0, "launches": 0}, "odd": []}), encoding="utf-8")
    store = playtime.Playtime(path)
    assert store.get("ok") == playtime.Stats(60.0, 1, 1.0)
    assert store.get("bad") is None and store.get("never") is None and store.get("odd") is None


def test_play_time_reads_naturally():
    assert playtime.duration(20) == "under a minute"
    assert playtime.duration(12 * 60 + 59) == "12 min"
    assert playtime.duration(3 * 3600) == "3 h"
    assert playtime.duration(3 * 3600 + 5 * 60) == "3 h 5 min"

    now = time.mktime((2026, 11, 28, 20, 0, 0, 0, 0, -1))
    assert playtime.when(now - 60, now) == "today"
    assert playtime.when(time.mktime((2026, 11, 27, 23, 59, 0, 0, 0, -1)), now) == "yesterday"
    assert playtime.when(time.mktime((2026, 11, 20, 12, 0, 0, 0, 0, -1)), now) == "8 days ago"
    assert playtime.when(time.mktime((2026, 9, 1, 12, 0, 0, 0, 0, -1)), now) == "2026-09-01"

    stats = playtime.Stats(3 * 3600 + 5 * 60, 4, now - 60)
    assert playtime.summary(stats, now) == "Played 3 h 5 min · last played today"
    assert playtime.summary(None, now) == ""
    i18n.set_language("es")
    assert playtime.summary(stats, now) == "Jugado 3 h 5 min · última vez hoy"
    i18n.set_language("en")


def _launch_app(monkeypatch, code: int, seconds: float):
    app = App.__new__(App)
    app.rows = [Row("preset", "Doom II", 0)]
    app.current = 0
    app.opts = SimpleNamespace(presets=[Preset("Doom II", "s", "e", None, [])])
    app.commands = [launch.LaunchCommand(["engine"], None, {})]
    app._warm_allowed = threading.Event()
    app.music = None
    app._sound = lambda name: None
    app._play_wipe = lambda name: None
    app._notify = lambda *a: None
    app.state = SimpleNamespace(record=lambda name: None)
    released, resets = [], []
    app.input = SimpleNamespace(suspend=lambda: None, resume=lambda: None, reset=lambda: resets.append("reset"))
    app._test_released, app._test_resets = released, resets
    monkeypatch.setattr(ui, "_release_keyboard", lambda: released.append("keys"))
    app._audio_down = app._audio_up = lambda: None
    app._hold_loading = lambda name, proc: None
    app._park_for_game = lambda: False
    app._reopen_after_game = lambda: None
    app._target_scroll = lambda: 0.0
    app.row_y = [0]
    app.cur_row = 0
    recorded = []
    app.playtime = SimpleNamespace(record=lambda name, s: recorded.append((name, s)))
    proc = SimpleNamespace(wait=lambda: (code, seconds), output="")
    monkeypatch.setattr(ui, "unpack", lambda preset: None)
    monkeypatch.setattr(ui, "spawn", lambda *a: proc)
    monkeypatch.setattr(ui.pygame.event, "clear", lambda *a: None)
    return app, recorded


def test_a_session_is_counted_but_a_failed_start_is_not(monkeypatch):
    app, recorded = _launch_app(monkeypatch, 0, 1800.0)
    app._launch_selected()
    assert recorded == [("Doom II", 1800.0)]

    app, recorded = _launch_app(monkeypatch, 1, 2.0)  # the engine died at startup
    app._launch_selected()
    assert recorded == []


def test_returning_from_a_game_drops_keys_lost_with_the_replaced_window(monkeypatch):
    app, _ = _launch_app(monkeypatch, 0, 1800.0)
    app._launch_selected()
    # SDL's keyboard state is reset before the synthetic key-ups are cleared, so a key held across the
    # game can't repeat forever and keep the attract idle clock fresh.
    assert app._test_released == ["keys"]
    assert app._test_resets == ["reset"]
    assert app.ignore_until >= app._last_activity + ui.INPUT_COOLDOWN - 0.01
    assert app._back_from_game  # the loop drops what is left of the frame the game ran in


def test_the_detail_panel_shows_play_time_and_rebuilds_when_it_changes():
    built = []
    app = App.__new__(App)
    app.rows = [Row("header", "S"), Row("preset", "Doom II", 0)]
    app.cur_row, app.current = 1, 0
    preset = Preset("Doom II", "S", "e", None, [])
    app.opts = SimpleNamespace(presets=[preset], engine_for=lambda p: None)
    app.commands = [SimpleNamespace(issues=[])]
    app.readmes, app.logos = {}, {}
    app.theme = ui.HOUSE
    app.detail_rect = pygame.Rect(0, 0, 600, 400)
    app.s = 1.0
    app._detail_panel = None
    app._should_show_title_text = lambda idx: True
    app._build_detail_panel = lambda *args: built.append(args[-1]) or pygame.Surface((1, 1))
    app._blit_detail_panel = lambda now, panel: None
    store = SimpleNamespace(data={})
    store.get = lambda name: store.data.get(name)
    app.playtime = store

    app._draw_detail(0.0)
    store.data["Doom II"] = playtime.Stats(90 * 60, 1, time.time())
    app._draw_detail(0.0)
    app._draw_detail(0.0)

    assert built == ["", "Played 1 h 30 min · last played today"]


# ---------- search ----------

def test_search_finds_a_preset_by_the_files_it_loads_but_not_by_its_iwad():
    presets = [Preset("My favourite", "Mods", "e", Path("doom2.wad"), [Path("brutalv22.pk3")]),
               Preset("Something else", "Mods", "e", Path("doom2.wad"), [])]
    app = App.__new__(App)
    app.opts = SimpleNamespace(presets=presets, sections=["Mods"])
    app.state = SimpleNamespace(favorites=[], history=[], recent_group=False)
    app.collapsed_sections = set()
    app.current = 0
    app.filter = "brutal"
    app._rebuild_rows()
    assert [r.text for r in app.rows if r.kind == "preset"] == ["My favourite"]
    app.filter = "doom2"
    app._rebuild_rows()
    assert app.rows == []


def test_markdown_readmes_are_shown_without_markup_and_text_files_are_left_alone():
    from couch_doom.readme import Readme

    raw = ('# Title\n\nGet [GZDoom](https://zdoom.org "GZDoom")[^1] ([chat](https://x.io "join :)")) and __click__ **here**, sv_cheats stays.\n'
           '<dl>\n  <dt><u>Help &amp; tips</u></dt>\n</dl>\n\n[^1]: a footnote\n')

    shown = Readme("mod.pk3 \u203a README.md", raw).shown

    assert shown.startswith("Title\n\nGet GZDoom (chat) and click here, sv_cheats stays.")
    assert "Help & tips" in shown
    assert not any(mark in shown for mark in ("#", "](", "<", "[^", "__", "**"))
    assert Readme("mod.txt", raw).shown == raw


def test_a_loose_sigil_borrows_the_logo_of_another_copy_of_the_same_episode(monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace

    from couch_doom import ui

    def preset(*files):
        return SimpleNamespace(iwad=Path("doom.wad"), files=[Path(f) for f in files])

    loose, shreds = preset("loose/sigil.wad", "sigil_shreds.wad"), preset("sigil_shreds.wad")
    library = [loose, preset("kex/sigil.wad"), preset("kex/sigil2.wad"), shreds]
    monkeypatch.setattr(ui, "load_order", lambda p: p.files)
    monkeypatch.setattr(ui, "find_logo", lambda iwad, files: files[0].as_posix() if "kex" in files[0].parts else None)

    assert ui._borrowed_logo(loose, library) == "kex/sigil.wad"
    assert ui._borrowed_logo(preset("SIGIL_II_MP3_V1_0.WAD"), library) == "kex/sigil2.wad"
    assert ui._borrowed_logo(shreds, library) is None
    assert ui._borrowed_logo(loose, [loose]) is None
