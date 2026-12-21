"""Tests for the retro CRT monitor housing and subtle curved glass filter in ENDOOM."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pygame

from couch_doom.crt import DEFAULT_CURVATURE, apply_crt, bezel_margins, inner_budget
from couch_doom.endoom import COLS, ROWS, Endoom
from couch_doom.gamepad import Action
from couch_doom.state import State
from couch_doom.ui import ENDOOM_TAB, App


def _sample_endoom() -> Endoom:
    buf = bytearray(COLS * ROWS * 2)
    for i in range(COLS * ROWS):
        buf[i * 2] = ord("#")
        buf[i * 2 + 1] = 0x1E  # yellow on blue
    return Endoom("TEST.WAD", bytes(buf))


def test_apply_crt_frames_glass_in_monitor_housing_within_budget():
    pygame.init()
    max_w, max_h = 800, 520
    fit_w, fit_h = inner_budget(max_w, max_h)
    src = pygame.Surface((fit_w, fit_h))
    src.fill((180, 180, 180))

    out = apply_crt(src)
    ow, oh = out.get_size()
    assert fit_w < ow <= max_w
    assert fit_h < oh <= max_h
    assert DEFAULT_CURVATURE <= 0.06  # subtle, not exaggerated

    # Center is opaque CRT glass; chin has a glowing green power LED on the right
    cx, cy = ow // 2, oh // 2
    assert out.get_at((cx, cy)).a == 255
    _, _, chin = bezel_margins(fit_w, fit_h)
    chin_y = oh - chin // 2
    green_pixels = [
        out.get_at((x, chin_y))
        for x in range(ow // 2, ow)
        if out.get_at((x, chin_y)).g > 200 and out.get_at((x, chin_y)).r < 150
    ]
    assert len(green_pixels) >= 2

    # Scanlines modulate adjacent rows near the center
    row_luma = [out.get_at((cx, cy + dy))[0] for dy in range(-4, 5)]
    assert max(row_luma) > min(row_luma)


def test_apply_crt_glass_only_has_gentle_curvature_and_vignette():
    pygame.init()
    w, h = 640, 400
    src = pygame.Surface((w, h))
    src.fill((180, 180, 180))

    out = apply_crt(src, frame_monitor=False)
    assert out.get_size() == (w, h)
    # Corners curve gently inward (transparent at extreme corner, opaque well inside)
    assert out.get_at((0, 0)).a == 0
    assert out.get_at((w // 2, h // 2)).a == 255
    # Vignette darkens outer edge relative to center
    center_luma = sum(out.get_at((w // 2, h // 2))[:3])
    edge_luma = sum(out.get_at((w // 2, int(h * 0.92)))[:3])
    assert edge_luma < center_luma


def test_apply_crt_adds_phosphor_bloom_around_bright_bar():
    pygame.init()
    w, h = 320, 200
    src = pygame.Surface((w, h))
    src.fill((0, 0, 0))
    src.fill((255, 255, 255), pygame.Rect(140, 90, 40, 20))

    out = apply_crt(src, curvature=0.0, bloom_strength=80, frame_monitor=False)
    halo = out.get_at((135, 100))[:3]
    assert sum(halo) > 0


def test_apply_crt_is_fast_at_typical_endoom_size():
    pygame.init()
    fit_w, fit_h = inner_budget(960, 540)
    src = pygame.Surface((fit_w, fit_h))
    src.fill((40, 120, 200))

    apply_crt(src)  # warm cached overlays
    t0 = time.perf_counter()
    apply_crt(src)
    ms = (time.perf_counter() - t0) * 1000.0
    assert ms < 80.0


def test_state_endoom_crt_round_trip_and_backfill(tmp_path):
    path = tmp_path / "settings.ini"
    path.write_text(
        "[general]\n"
        "language = en\n"
        "language_source = menu\n"
        "music = true\n",
        encoding="utf-8",
    )
    s = State(path)
    assert s.endoom_crt is False
    assert "endoom_crt = false" in path.read_text(encoding="utf-8")

    s.set_endoom_crt(True)
    assert State(path).endoom_crt is True

    path.write_text(
        "[general]\n"
        "language = en\n"
        "language_source = menu\n"
        "endoom_crt = bogus\n",
        encoding="utf-8",
    )
    assert State(path).endoom_crt is False


def _info_app(tmp_path, tab: int = ENDOOM_TAB, pad_mode: bool = True):
    pygame.init()
    app = App.__new__(App)
    app.state = State(tmp_path / "settings.ini")
    app.mode = "info"
    app.problem = None
    app.opts = SimpleNamespace(presets=[object()])
    app.current = 0
    app.info_tab = tab
    app.info_scroll = 0.0
    app.info_view = 0.0
    app.info_scrolls = [0.0, 0.0]
    app.endooms = {0: _sample_endoom()}
    app.endoom_cache = {}
    app.input = SimpleNamespace(pad_mode=pad_mode, left_y=0.0)
    app._info_visible_lines = lambda: 20
    app._info_max_scroll = lambda: 0.0
    app._sound = lambda name: False
    app._ctrl_tap = False
    return app


def test_info_toggle_crt_on_endoom_tab_via_button_and_key(tmp_path):
    app = _info_app(tmp_path, tab=ENDOOM_TAB, pad_mode=True)
    assert app.state.endoom_crt is False

    app._on_info_action(Action.SEARCH, 0.0)
    assert app.state.endoom_crt is True

    ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_c, mod=0)
    assert app._on_key(ev) is True
    assert app.state.endoom_crt is False

    app.info_tab = 0
    app._on_info_action(Action.SEARCH, 0.0)
    assert app._on_key(ev) is False
    assert app.state.endoom_crt is False


def test_info_footer_hints_show_crt_only_on_endoom_tab(tmp_path):
    app = _info_app(tmp_path, tab=ENDOOM_TAB, pad_mode=True)
    pad_hints = app._footer_hints()
    assert any("CRT" in label for _, label, _ in pad_hints)
    assert any(specs == ("Y",) for specs, _, _ in pad_hints)

    app.input.pad_mode = False
    kb_hints = app._footer_hints()
    assert any(specs == ("KEY:C",) and "CRT" in label for specs, label, _ in kb_hints)

    app.info_tab = 0
    readme_hints = app._footer_hints()
    assert not any("CRT" in label for _, label, _ in readme_hints)
