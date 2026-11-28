"""Fixes from the November 2026 review: each test pins the behaviour that changed."""
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pygame

from couch_doom import gamepad, i18n, launch, ui
from couch_doom.gamepad import Action
from couch_doom.launchers import Launchers
from couch_doom.options import Engine, Options, OptionsError, Preset
from couch_doom.sources import BY_KEY, not_found
from couch_doom.ui import App, Row


# ---------- languages ----------

def test_launcher_problems_read_in_the_current_language(tmp_path):
    error = not_found([(BY_KEY["doomrunner"], tmp_path / "options.json"), (BY_KEY["zdl"], tmp_path / "qZDL.ini")])
    assert error.title == "No launcher settings found"
    assert error.detail == "Looked for DoomRunner or ZDL settings here:"

    i18n.set_language("es")
    assert error.title == "No se encontraron ajustes de ningún launcher"
    assert error.detail == "Se buscaron ajustes de DoomRunner o ZDL aquí:"
    i18n.set_language("en")


def test_the_pick_notice_keeps_its_button_placeholder():
    state = SimpleNamespace(added=[], launcher=None)
    launchers = Launchers(state)
    launchers.choices = [SimpleNamespace(name="DoomRunner", path=Path("a")), SimpleNamespace(name="ZDL", path=Path("b"))]
    i18n.set_language("de")
    error = launchers.pick_error()
    assert "{pick}" in error.hint and error.hint.format(pick="L3").count("L3") == 1
    assert error.title == "Launcher auswählen"
    i18n.set_language("en")


def test_plain_string_problems_still_work():
    error = OptionsError("Title", "Detail", [], hint="Hint {pick}")
    assert (error.title, error.detail, error.hint) == ("Title", "Detail", "Hint {pick}")


def test_every_catalog_has_the_english_keys():
    english = json.loads((i18n.LOCALES_DIR / "en.json").read_text(encoding="utf-8"))
    for code, _ in i18n.LANGUAGES:
        catalog = json.loads((i18n.LOCALES_DIR / f"{code}.json").read_text(encoding="utf-8"))
        assert set(catalog) == set(english), code


def test_reload_toast_names_the_launcher_in_the_current_language():
    i18n.set_language("es")
    assert ui.tr("toast.loaded_from", count=3, launcher="ZDL") == "Se cargaron 3 presets de ZDL"
    i18n.set_language("en")

# ---------- launcher picker button ----------

def test_l3_and_f4_open_the_launcher_picker_from_the_notice_screen():
    inp = gamepad.Input.__new__(gamepad.Input)
    inp._pad_last, inp._held, inp._joysticks = False, {}, {}
    assert inp.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F4), 0.0) == [Action.LAUNCHER]
    assert gamepad._CONTROLLER_BUTTONS[pygame.CONTROLLER_BUTTON_LEFTSTICK] == Action.LAUNCHER

    app = App.__new__(App)
    app.quit_at = None
    app.mode = "list"
    app.problem = OptionsError("No launcher settings found", "", [])
    app.opts = SimpleNamespace(presets=[])
    opened = []
    app.launchers = SimpleNamespace(must_pick=False)
    app._open_picker = lambda: opened.append(True)
    app._on_action(Action.LAUNCHER, 0.0)
    assert opened == [True]

    app.input = SimpleNamespace(pad_mode=True)
    app.reload = lambda: None
    hints = app._footer_hints()
    assert any(glyphs == ("L3",) and actions == (Action.LAUNCHER,) for glyphs, _, actions in hints)

# ---------- launching ----------

def test_commands_share_one_cleaned_environment(monkeypatch, tmp_path):
    calls = []
    real = launch.engine_environ
    monkeypatch.setattr(launch, "engine_environ", lambda env, frozen=None: calls.append(1) or real(env, frozen))
    engine = Engine("e", "Engine", tmp_path / "engine", None, "ZDL")
    presets = [Preset(f"p{i}", "s", "e", None, [], env_vars={"N": str(i)}) for i in range(5)]
    opts = Options(tmp_path, {"e": engine}, "e", presets, "", {"G": "1"}, "", ["s"])

    commands = launch.build_commands(opts)

    assert len(calls) == 1
    assert [c.env["N"] for c in commands] == ["0", "1", "2", "3", "4"]
    assert all(c.env["G"] == "1" for c in commands)
    assert [c.argv for c in commands] == [launch.build_command(opts, p).argv for p in presets]


def test_a_game_that_fails_to_start_lets_the_title_music_come_back(monkeypatch):
    app = App.__new__(App)
    app.rows = [Row("preset", "p", 0)]
    app.current = 0
    preset = Preset("p", "s", "e", None, [])
    app.opts = SimpleNamespace(presets=[preset])
    app.commands = [launch.LaunchCommand(["nope"], None, {})]
    app._warm_allowed = threading.Event()
    requests = []
    app.music = SimpleNamespace(stop=lambda ms: None, request=lambda key: requests.append(key))
    app._sound = lambda name: None
    app._play_wipe = lambda name: None
    toasts = []
    app._notify = lambda text, color=None: toasts.append(text)
    monkeypatch.setattr(ui, "unpack", lambda preset: None)
    monkeypatch.setattr(ui, "spawn", lambda *a: (_ for _ in ()).throw(OSError("missing")))

    app._launch_selected()

    assert requests == [None] and toasts and app._warm_allowed.is_set()
