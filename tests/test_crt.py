"""Tests for the curved CRT / scanline filter in the ENDOOM viewer."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pygame

from couch_doom.crt import apply_crt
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


def test_apply_crt_preserves_size_curves_corners_and_adds_scanlines():
    pygame.init()
    w, h = 640, 400
    src = pygame.Surface((w, h))
    src.fill((180, 180, 180))

    out = apply_crt(src)
    assert out.get_size() == (w, h)
    # Curved barrel warp leaves corners transparent and center opaque
    assert out.get_at((0, 0)).a == 0
    assert out.get_at((w - 1, h - 1)).a == 0
    assert out.get_at((w // 2, h // 2)).a == 255

    # Scanlines modulate adjacent rows near the center
    cx, cy = w // 2, h // 2
    row_luma = [out.get_at((cx, cy + dy))[0] for dy in range(-4, 5)]
    assert max(row_luma) > min(row_luma)

    # Radial vignette darkens outer edge relative to center
    center_luma = sum(out.get_at((cx, cy))[:3])
    edge_luma = sum(out.get_at((cx, int(h * 0.90)))[:3])
    assert edge_luma < center_luma


def test_apply_crt_adds_phosphor_bloom_around_bright_bar():
    pygame.init()
    w, h = 320, 200
    src = pygame.Surface((w, h))
    src.fill((0, 0, 0))
    src.fill((255, 255, 255), pygame.Rect(140, 90, 40, 20))

    out = apply_crt(src, curvature=0.0, bloom_strength=80)
    # Neighboring black pixel just outside the white bar picks up phosphor halo
    halo = out.get_at((135, 100))[:3]
    assert sum(halo) > 0


def test_apply_crt_is_fast_at_typical_endoom_size():
    pygame.init()
    src = pygame.Surface((960, 540))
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

    # Gamepad Y (Action.SEARCH) toggles CRT on ENDOOM tab
    app._on_info_action(Action.SEARCH, 0.0)
    assert app.state.endoom_crt is True

    # Keyboard C toggles CRT off
    ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_c, mod=0)
    assert app._on_key(ev) is True
    assert app.state.endoom_crt is False

    # Switching to Readme tab ignores CRT toggle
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
