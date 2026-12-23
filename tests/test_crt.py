"""Tests for the ENDOOM screen's text mode picture and the CRT monitor around it."""
from __future__ import annotations

from concurrent.futures import Future

import pygame
import pytest

from couch_doom import ui
from couch_doom.crt import Tube, layout, picture
from couch_doom.endoom import CELL_H, CELL_W, COLS, ROWS, SIZE, Endoom

BLUE = (85, 85, 255)


def screen(*cells: tuple[int, int], fill: tuple[int, int] = (32, 7)) -> Endoom:
    data = bytearray(fill * (COLS * ROWS))
    for i, cell in enumerate(cells):
        data[i * 2:i * 2 + 2] = bytes(cell)
    assert len(data) == SIZE
    return Endoom("test.wad", bytes(data))


def cell(pic: pygame.Surface, col: int) -> set[tuple[int, ...]]:
    return {tuple(pic.get_at((col * CELL_W + x, y))[:3]) for x in range(CELL_W) for y in range(CELL_H)}


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()


def test_picture_is_text_mode_with_half_blocks_that_meet():
    pic = screen((0xDC, 0x09), (0xDF, 0x09), (0xDB, 0x09)).picture()
    assert pic.get_size() == (640, 400)
    assert pic.get_at((4, 7))[:3] == (0, 0, 0) and pic.get_at((4, 8))[:3] == BLUE and pic.get_at((4, 15))[:3] == BLUE
    assert pic.get_at((12, 7))[:3] == BLUE and pic.get_at((12, 8))[:3] == (0, 0, 0)
    assert cell(pic, 2) == {BLUE}


def test_every_character_but_the_blanks_has_dots():
    codes = [c for c in range(256) if c not in (0, 32, 255)]
    pic = screen(*((c, 0x0F) for c in codes[:COLS])).picture()
    rest = [screen(*((c, 0x0F) for c in codes[i:i + COLS])).picture() for i in range(COLS, len(codes), COLS)]
    for n, code in enumerate(codes):
        assert cell([pic, *rest][n // COLS], n % COLS) != {(0, 0, 0)}, code


def test_blink_bit_hides_the_character_and_keeps_the_background_dark():
    endoom = screen((0x41, 0x80 | 0x1F))  # white on blue, blinking
    assert endoom.blinks()
    assert (255, 255, 255) in cell(endoom.picture(), 0)
    assert cell(endoom.picture(blink_off=True), 0) == {(0, 0, 170)}
    assert not screen((0x41, 0x1F)).blinks()
    assert not screen((32, 0x9F)).blinks()  # nothing in the cell to hide


@pytest.mark.parametrize("room", [(817, 722), (330, 250), (1640, 700), (400, 1400)])
def test_monitor_fits_its_room_around_a_4_3_glass(room):
    (w, h), glass = layout(*room)
    assert w <= room[0] and h <= room[1] and (w > room[0] - 6 or h > room[1] - 6)
    assert abs(glass.width / glass.height - 4 / 3) < 0.02
    assert pygame.Rect(0, 0, w, h).contains(glass)


def test_glass_is_curved_and_brightest_in_the_middle():
    flat = pygame.Surface((640, 400))
    flat.fill((150, 150, 150))
    lit = picture(flat, (600, 450))
    assert lit.get_at((0, 0)).a == 0 and lit.get_at((300, 225)).a == 255

    def top(x: int) -> int:
        return next(y for y in range(200) if lit.get_at((x, y)).g > 90)

    def left(y: int) -> int:
        return next(x for x in range(300) if lit.get_at((x, y)).g > 90)

    assert top(30) > top(300)
    assert left(40) > left(225)
    middle = sum(sum(lit.get_at((300, y))[:3]) for y in range(220, 240))
    corner = sum(sum(lit.get_at((45, y))[:3]) for y in range(40, 60))
    assert corner < middle


def test_tube_draws_a_second_picture_only_for_blinking_text():
    still, blinking = Tube(screen((0x41, 0x0F)), (330, 250)), Tube(screen((0x41, 0x8F)), (330, 250))
    still.render()
    blinking.render()
    assert len(still.shown) == 1 and len(blinking.shown) == 2
    for surf in (still.dark, *blinking.shown):
        assert surf.get_size() == still.size


def test_monitor_waits_dark_then_switches_on_and_blinks():
    class Pool:
        def submit(self, fn):
            self.fn, self.job = fn, Future()
            return self.job

        def finish(self):
            self.fn()
            self.job.set_result(None)

    app = ui.App.__new__(ui.App)
    app.art_pool, app.screen = Pool(), pygame.Surface((330, 250))
    app._tube = app._tube_job = app._tube_on_at = None
    room = (330, 250)
    endoom = screen(fill=(0xDB, 0x8F))  # a white screen, all of it blinking

    def draw(now: float) -> int:
        app.screen.fill((0, 0, 0))
        tube = app._ready_tube(endoom, room)
        app._draw_tube(tube, (0, 0), 1.0, now)
        return sum(app.screen.get_at((tube.glass.centerx, tube.glass.y + tube.glass.height // 4))[:3])

    assert draw(10.0) == 0 and app._tube_on_at is None
    app.art_pool.finish()
    assert draw(20.0) < 90 and app._tube_on_at == 20.0  # starts when it's ready, not when it was asked for
    assert draw(20.0 + ui.TUBE_LINE_SECONDS) < 90
    phase = ui.BLINK_SECONDS
    assert draw(20.0 + 2.5 * phase) > 400
    assert draw(20.0 + 3.5 * phase) < 200
    assert app._ready_tube(endoom, room) is app._ready_tube(endoom, room)
    assert app._ready_tube(endoom, (300, 250)) is not None and app._tube.room == (300, 250)


def test_monitor_is_drawn_ahead_for_a_game_that_stays_selected():
    class Pool:
        jobs = 0

        def submit(self, fn):
            self.jobs += 1
            return Future()

    app = ui.App.__new__(ui.App)
    app.art_pool, app.current, app._attract_active, app._last_activity = Pool(), 0, False, 10.0
    app._tube = app._tube_job = app._tube_on_at = None
    app._tube_room = lambda: (330, 250)
    app.endooms = {0: screen(), 1: None}
    app._prepare_tube(10.0 + ui.TUBE_REST_SECONDS / 2)
    assert app._tube is None  # still moving through the list
    for _ in range(3):
        app._prepare_tube(10.1 + ui.TUBE_REST_SECONDS)
    assert app._tube is not None and app.art_pool.jobs == 1
    app.current = 1
    app._prepare_tube(20.0)
    assert app._tube is None and app.art_pool.jobs == 1


def test_resizing_waits_for_the_drawing_under_way():
    app = ui.App.__new__(ui.App)
    app.art_pool = type("Pool", (), {"submit": lambda self, fn: Future()})()
    app._tube = app._tube_job = app._tube_on_at = None
    endoom = screen()
    first = app._ready_tube(endoom, (330, 250))
    assert app._ready_tube(endoom, (400, 300)) is first
    app._tube_job.set_result(None)
    assert app._ready_tube(endoom, (400, 300)).room == (400, 300)
