"""Tests for the built-in retro CRT monitor housing and artifact-free curved glass filter."""
from __future__ import annotations

import time

import pygame

from couch_doom.crt import DEFAULT_CURVATURE, apply_crt, bezel_margins, inner_budget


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
    assert DEFAULT_CURVATURE <= 0.05  # subtle, not exaggerated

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

    # Post-warp scanlines modulate adjacent rows cleanly without moiré
    row_luma = [out.get_at((cx, cy + dy))[0] for dy in range(-4, 5)]
    assert max(row_luma) > min(row_luma)


def test_apply_crt_glass_only_has_smooth_curvature_and_no_strip_seams():
    pygame.init()
    w, h = 640, 400
    src = pygame.Surface((w, h))
    src.fill((180, 180, 180))

    out = apply_crt(src, frame_monitor=False)
    assert out.get_size() == (w, h)
    assert out.get_at((0, 0)).a == 0
    assert out.get_at((w // 2, h // 2)).a == 255

    # Track the left opaque edge down the upper half: 1px row warp moves by at most 1px per row (zero stair-step jumps)
    edges = []
    for y in range(h // 8, h // 2):
        left = next((x for x in range(w // 4) if out.get_at((x, y)).a > 128), None)
        assert left is not None
        edges.append(left)
    assert max(abs(b - a) for a, b in zip(edges, edges[1:])) <= 1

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
    assert ms < 120.0


def test_endoom_half_blocks_leave_no_1px_gap_on_odd_cell_sizes(monkeypatch):
    """Regression: round(0.5 * 17) == 8 used to leave row 16 unfilled on lower half-block '▄'."""
    pygame.init()
    from couch_doom import ui as ui_mod
    from couch_doom.endoom import COLS, ROWS, Endoom
    from couch_doom.ui import App

    buf = bytearray(COLS * ROWS * 2)
    for i in range(COLS * ROWS):
        buf[i * 2] = 0xDC  # '▄' lower half-block
        buf[i * 2 + 1] = 0x09  # bright blue fg (9), black bg (0)
    endoom = Endoom("REKKR.WAD", bytes(buf))

    class OddFont:
        def size(self, text: str) -> tuple[int, int]:
            return (9 * len(text), 17)

        def get_linesize(self) -> int:
            return 17

    app = App.__new__(App)
    app.endoom_cache = {}
    app._font = lambda size, mono=False: OddFont()
    captured = {}

    orig_apply = ui_mod.apply_crt

    def grab_flat(flat, **kw):
        captured["flat"] = flat.copy()
        return orig_apply(flat, **kw)

    monkeypatch.setattr(ui_mod, "apply_crt", grab_flat)
    app._endoom_surface(endoom, 1200, 800)

    flat = captured["flat"]
    # Bottom pixel row of cell (0, 0) is y=16 — must be foreground bright blue, NOT black bg!
    assert flat.get_at((4, 16))[:3] == (85, 85, 255)
    # Top pixel row of cell (0, 1) is y=17 — must stay black bg (no 1px overflow from cell above)!
    assert flat.get_at((4, 17))[:3] == (0, 0, 0)
