"""Tests for the built-in 160-column Doom f_wipe.c screen-melt launch transition."""
from __future__ import annotations

import time

import pygame
import pytest

from couch_doom import ui
from couch_doom.melt import DEFAULT_COLUMNS, MAX_DELAY_FRACTION, DoomMelt, build_column_delays, build_column_spans
from couch_doom.ui import App

SRC_COLOR = (210, 40, 30)
DST_COLOR = (20, 140, 220)


def test_column_spans_cover_arbitrary_widths_without_gaps():
    for width in (160, 320, 640, 1280, 1366, 1920, 3840):
        spans = build_column_spans(width, DEFAULT_COLUMNS)
        assert len(spans) == DEFAULT_COLUMNS
        assert spans[0][0] == 0
        assert sum(w for _, w in spans) == width
        for (x0, w0), (x1, _) in zip(spans, spans[1:]):
            assert w0 > 0
            assert x0 + w0 == x1


def test_column_delays_are_deterministic_and_bounded():
    a = build_column_delays(160, seed=1993)
    b = build_column_delays(160, seed=1993)
    assert a == b
    assert len(a) == 160
    assert min(a) == pytest.approx(0.0)
    assert max(a) <= MAX_DELAY_FRACTION + 1e-6


def test_column_offsets_are_monotonic_and_jagged_midway():
    melt = DoomMelt(640, 360, seed=1993)
    start = melt.column_offsets(0.0)
    assert start == [0] * melt.n_cols

    prev = start
    for step in (0.1, 0.25, 0.45, 0.7, 0.9, 1.0):
        cur = melt.column_offsets(step)
        assert all(c >= p for c, p in zip(cur, prev))
        prev = cur

    mid = melt.column_offsets(0.45)
    assert len(set(mid)) > 10  # staggered Doom columns, not a flat curtain
    assert all(off >= 360 for off in melt.column_offsets(1.0))


def test_render_transitions_cleanly_from_src_to_dst_with_edge_shade():
    pygame.init()
    w, h = 640, 360
    src = pygame.Surface((w, h))
    src.fill(SRC_COLOR)
    dst = pygame.Surface((w, h))
    dst.fill(DST_COLOR)
    target = pygame.Surface((w, h))
    melt = DoomMelt(w, h, seed=1993)

    # Progress 0.0 -> pure source
    assert melt.render(target, src, dst, 0.0) is False
    assert target.get_at((0, 0))[:3] == SRC_COLOR
    assert target.get_at((w - 1, h - 1))[:3] == SRC_COLOR

    # Mid-melt -> top reveals destination, bottom still shows source, trailing edge is shaded
    assert melt.render(target, src, dst, 0.45) is False
    offsets = melt.column_offsets(0.45)
    active_idx = next(i for i, off in enumerate(offsets) if 20 < off < h - 20)
    cx = melt.spans[active_idx][0]
    cy = offsets[active_idx]
    assert target.get_at((cx, 0))[:3] == DST_COLOR
    assert target.get_at((cx, cy + 5))[:3] == SRC_COLOR
    edge_px = target.get_at((cx, cy - 1))[:3]
    assert edge_px[2] < DST_COLOR[2]  # darkened trailing edge above melting lip

    # Progress 1.0 -> pure destination
    assert melt.render(target, src, dst, 1.0) is True
    assert target.get_at((0, 0))[:3] == DST_COLOR
    assert target.get_at((w - 1, h - 1))[:3] == DST_COLOR


def test_render_frame_time_is_fast_at_1080p():
    pygame.init()
    w, h = 1920, 1080
    src = pygame.Surface((w, h))
    src.fill(SRC_COLOR)
    dst = pygame.Surface((w, h))
    dst.fill(DST_COLOR)
    target = pygame.Surface((w, h))
    melt = DoomMelt(w, h, seed=1993)

    melt.render(target, src, dst, 0.4)
    t0 = time.perf_counter()
    for i in range(10):
        melt.render(target, src, dst, 0.1 + i * 0.08)
    avg_ms = (time.perf_counter() - t0) * 1000.0 / 10.0
    assert avg_ms < 25.0


def _melt_wipe_app(ready_after_polls: int | None = None):
    pygame.init()
    app = App.__new__(App)
    app.w, app.h, app.s = 640, 360, 0.5
    app.screen = pygame.Surface((app.w, app.h))
    app.art_rect = pygame.Rect(320, 0, 320, 259)
    app._frame_cap = lambda: 240
    app._draw = lambda now: app.screen.fill(SRC_COLOR)
    frames: list[pygame.Surface] = []
    app._flip = lambda: frames.append(app.screen.copy())
    backdrop = pygame.Surface((app.w, app.h))
    backdrop.fill(DST_COLOR)
    polls = []

    def poll():
        polls.append(1)
        return (backdrop, None, None) if ready_after_polls is None or len(polls) > ready_after_polls else None

    app._start_loading_backdrop = lambda: poll
    app._plain_backdrop = lambda: backdrop.copy()
    app._loading_screen = lambda name, art=None: (art, (0, 0))
    return app, frames


def test_play_wipe_melts_by_default(monkeypatch):
    monkeypatch.setattr(ui, "LAUNCH_WIPE_SECONDS", 0.5)  # long enough for a slow machine to draw a frame halfway
    app, frames = _melt_wipe_app(ready_after_polls=None)
    pygame.event.clear()

    app._play_wipe("Doom II")

    assert len(frames) >= 2
    assert frames[-1].get_at((0, 0))[:3] == DST_COLOR
    assert frames[-1].get_at((app.w - 1, app.h - 1))[:3] == DST_COLOR
    has_mixed = any(
        f.get_at((x, 0))[:3] == DST_COLOR and f.get_at((x, app.h - 1))[:3] == SRC_COLOR
        for f in frames[:-1]
        for x in range(0, app.w, 32)
    )
    assert has_mixed


def test_play_wipe_exits_immediately_on_cancel(monkeypatch):
    monkeypatch.setattr(ui, "LAUNCH_WIPE_SECONDS", 5.0)
    app, frames = _melt_wipe_app(ready_after_polls=None)
    pygame.event.clear()
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))

    t0 = time.monotonic()
    app._play_wipe("Doom II")
    elapsed = time.monotonic() - t0

    assert elapsed < 0.5
    assert frames[-1].get_at((app.w // 2, app.h // 2))[:3] == DST_COLOR
