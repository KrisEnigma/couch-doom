"""A settled screen presents at a low rate and still answers input on the next frame."""
import time
from types import SimpleNamespace

import pygame

from couch_doom import ui
from couch_doom.gamepad import Action
from couch_doom.ui import App


# ---------- idle frames ----------

def _idle_app(now=100.0):
    app = App.__new__(App)
    app._idle_fps = 30
    app._last_activity = now - 10
    app.hidden = False
    app.quit_at = None
    app.input = SimpleNamespace(_held={}, left_y=0.0, right_y=0.0)
    app.toast = app.drag = app.theme_from = None
    app.menu_status, app.menu_status_at = "", 0.0
    app.art_jobs, app.art_render_jobs, app.logo_render_jobs = {}, {}, {}
    app.art_layers = [(0, None, 0.0)]
    app.rows = []
    app.mode = "list"
    return app


def test_a_still_screen_settles_and_anything_moving_keeps_full_rate():
    now = 100.0
    app = _idle_app(now)
    assert app._settled(now)

    app._last_activity = now - 0.5
    assert not app._settled(now)
    app._last_activity = now - 10

    app.input._held = {("key", 1): (Action.DOWN, 0.0)}
    assert not app._settled(now)
    app.input._held = {}

    app.toast = ui.Toast("hi", (1, 2, 3), now)
    assert not app._settled(now)
    app.toast = None

    app.art_layers = [(0, None, now - 0.05)]
    assert not app._settled(now)
    app.art_layers = [(0, None, 0.0)]

    app._idle_fps = 0  # COUCHDOOM_IDLE_FPS=0
    assert not app._settled(now)


def test_idle_wait_wakes_for_a_press_and_keeps_its_event(monkeypatch):
    app = _idle_app()
    app._carried = []
    queue = [pygame.event.Event(pygame.JOYAXISMOTION, value=0.05), pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN)]
    monkeypatch.setattr(ui.pygame.event, "wait", lambda timeout: queue.pop(0))

    app._idle_wait(time.monotonic())

    assert [e.type for e in app._carried] == [pygame.JOYAXISMOTION, pygame.KEYDOWN]
    assert not queue


def test_idle_rate_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("COUCHDOOM_IDLE_FPS", "0")
    assert ui.idle_fps() == 0
    monkeypatch.setenv("COUCHDOOM_IDLE_FPS", "junk")
    assert ui.idle_fps() == ui.IDLE_FPS
    monkeypatch.delenv("COUCHDOOM_IDLE_FPS")
    assert ui.idle_fps() == ui.IDLE_FPS
