import io
from collections import OrderedDict
from concurrent.futures import Future
from types import SimpleNamespace

import pygame

from couch_doom import ui
from couch_doom.theme import HOUSE
from couch_doom.ui import App, Row


class ManualPool:
    def __init__(self):
        self.jobs = []

    def submit(self, fn, *args):
        future = Future()
        self.jobs.append((future, fn, args))
        return future

    def complete_next(self):
        future, fn, args = self.jobs.pop(0)
        future.set_result(fn(*args))


def _completed_job(index: int) -> Future:
    job = Future()
    job.set_result((f"art-{index}", f"readme-{index}", f"endoom-{index}", f"logo-{index}"))
    return job


def test_art_preparation_runs_in_worker_and_only_for_the_selected_preset():
    app = App.__new__(App)
    app.current = 0
    app.art_jobs = OrderedDict((index, _completed_job(index)) for index in (0, 1, 2))
    app.art_render_jobs = {}
    app.logo_render_jobs = {}
    app.art_pool = ManualPool()
    app.art_cache = OrderedDict()
    app._theme_bgs = OrderedDict()
    app._theme_layers = OrderedDict()
    app.themes = {}
    app.logos = {}
    app.readmes = {}
    app.endooms = {}
    app.art_layers = []
    app.rows = [Row("preset", "Anything", 0)]
    app._category_selected = lambda: False
    app._neighbors = lambda: [1, 2]
    app._request_art = lambda _index: None
    layers = {"bg": ("background", (0, 0))}
    app._logo_surface = lambda logo: f"logo-{logo}"
    app._render_art = lambda art: (HOUSE, f"surface-{art}", f"background-{art}", layers)

    app._update_art(1.0)

    assert not app.art_cache
    assert list(app.art_render_jobs) == [0]
    assert app.art_jobs == {}
    assert len(app.art_pool.jobs) == 2

    app.art_pool.complete_next()
    app._update_art(1.1)

    assert app.logos[0] == "logo-logo-0"
    assert 0 in app.art_render_jobs

    app.art_pool.complete_next()
    app._update_art(1.2)

    assert list(app.art_cache) == [0]
    assert app.art_cache[0] == "surface-art-0"
    assert list(app.art_render_jobs) == []
    assert app._theme_layers[HOUSE.key] == layers


def test_logo_preparation_runs_separately_from_full_art_rendering():
    app = App.__new__(App)
    app.current = 0
    app.art_jobs = {0: _completed_job(0)}
    app.art_render_jobs = {}
    app.logo_render_jobs = {}
    app.art_pool = ManualPool()
    app.art_cache = OrderedDict()
    app._theme_bgs = OrderedDict()
    app._theme_layers = OrderedDict()
    app.themes = {}
    app.logos = {}
    app.readmes = {}
    app.endooms = {}
    app.art_layers = []
    app.rows = [Row("preset", "Anything", 0)]
    app._category_selected = lambda: False
    app._neighbors = lambda: []
    app._request_art = lambda _index: None
    app._render_art = lambda art: (HOUSE, f"surface-{art}", "background", {})
    app._logo_surface = lambda logo: f"surface-{logo}"

    app._update_art(1.0)

    assert list(app.art_render_jobs) == [0]
    assert list(app.logo_render_jobs) == [0]
    assert len(app.art_pool.jobs) == 2


def _cache_app(current: int):
    app = App.__new__(App)
    app.current = current
    app.art_cache = OrderedDict()
    app.logos, app.readmes, app.endooms, app.themes = {}, {}, {}, {}
    return app


def test_art_cache_evicts_extras_with_their_art(monkeypatch):
    monkeypatch.setattr(ui, "ART_CACHE_SIZE", 2)
    app = _cache_app(current=2)
    for idx in range(3):
        app.art_cache[idx] = None
        for extras in (app.logos, app.readmes, app.endooms, app.themes):
            extras[idx] = f"extra-{idx}"
    app.logos[9] = "logo of a preset whose render was cancelled"

    app._trim_art_cache()

    assert list(app.art_cache) == [1, 2]
    for extras in (app.logos, app.readmes, app.endooms, app.themes):
        assert sorted(extras) == [1, 2]


def test_art_cache_respects_its_byte_budget(monkeypatch):
    panel = pygame.Surface((100, 100))
    monkeypatch.setattr(ui, "ART_CACHE_BYTES", 2 * 100 * 100 * panel.get_bytesize())
    app = _cache_app(current=3)
    for idx in range(4):
        app.art_cache[idx] = panel.copy()

    app._trim_art_cache()

    assert list(app.art_cache) == [2, 3]


def test_art_cache_keeps_the_selected_art_even_over_budget(monkeypatch):
    monkeypatch.setattr(ui, "ART_CACHE_BYTES", 1)
    app = _cache_app(current=0)
    app.art_cache[0] = pygame.Surface((100, 100))

    app._trim_art_cache()

    assert list(app.art_cache) == [0]


def test_resize_drops_renders_sized_for_the_old_window():
    app = App.__new__(App)
    pending = Future()
    app.art_render_jobs = {0: pending}
    app.logo_render_jobs = {0: Future()}

    app._drop_sized_renders()

    assert app.art_render_jobs == {} and app.logo_render_jobs == {}
    assert pending.cancelled()


def test_title_text_fallback_waits_until_logo_detection_finishes():
    app = App.__new__(App)
    app.art_jobs = {0: object()}
    app.art_render_jobs = {}
    app.logo_render_jobs = {}
    app.logos = {}

    assert not app._should_show_title_text(0)

    app.art_jobs.clear()
    app.logo_render_jobs[0] = object()
    assert not app._should_show_title_text(0)

    app.logo_render_jobs.clear()
    app.logos[0] = None
    assert app._should_show_title_text(0)


def _category_app(monkeypatch, covers):
    """An app on a category whose presets have these cached covers (None: nothing cached)."""
    app = App.__new__(App)
    app.s, app.art_rect, app._warm_progress = 1.0, pygame.Rect(960, 0, 320, 180), None
    app._walls, app._wall_want, app._wall_job = OrderedDict(), None, None
    app.opts = SimpleNamespace(presets=list(range(len(covers))))
    app.art_pool = ManualPool()
    app._category_presets = lambda row: list(range(len(covers)))
    monkeypatch.setattr(ui, "presented_files", lambda preset: (None, []))
    monkeypatch.setattr(ui, "load_order", lambda preset: [])
    monkeypatch.setattr(ui.asset_cache, "key_for", lambda preset, iwad, files: preset)
    monkeypatch.setattr(ui.asset_cache, "get", lambda key: covers[key] and SimpleNamespace(art=covers[key]))
    return app


def _cover(shade):
    surface = pygame.Surface((32, 20), 0, 24)
    surface.fill((shade, 0, 0))
    raw = io.BytesIO()
    pygame.image.save(surface, raw, "cover.bmp")
    return ui.Art("encoded", raw.getvalue())


def test_category_wall_waits_for_a_pause_then_shows_the_covers(monkeypatch):
    app = _category_app(monkeypatch, [_cover(200), _cover(150), _cover(100)])

    assert app._category_wall(None, 1.0) is None
    assert not app.art_pool.jobs  # jumping past a category builds nothing
    app._category_wall(None, 1.01 + ui.WALL_DWELL_SECONDS)
    app.art_pool.complete_next()

    wall = app._category_wall(None, 2.0)
    assert wall.get_size() == app.art_rect.size
    assert app._category_wall(None, 3.0) is wall and not app.art_pool.jobs


def test_category_wall_needs_enough_different_covers(monkeypatch):
    same = _cover(200)
    app = _category_app(monkeypatch, [same, same, _cover(100)])
    app._category_wall(None, 1.0)
    app._category_wall(None, 2.0)
    app.art_pool.complete_next()

    assert app._category_wall(None, 3.0) is None
    assert not app.art_pool.jobs


def test_category_wall_is_built_again_once_the_cache_pass_ends(monkeypatch):
    covers = [_cover(200), _cover(150), _cover(100), None]
    app = _category_app(monkeypatch, covers)
    app._warm_progress = (1, 4)
    app._category_wall(None, 1.0)
    app._category_wall(None, 2.0)
    app.art_pool.complete_next()
    early = app._category_wall(None, 3.0)
    assert early is not None and not app.art_pool.jobs

    app._warm_progress = None
    assert app._category_wall(None, 4.0) is early  # stays up while the full one is built
    app.art_pool.complete_next()
    assert app._category_wall(None, 5.0) is not early


def test_category_wall_job_stops_when_the_player_moves_on(monkeypatch):
    app = _category_app(monkeypatch, [_cover(200), _cover(150), _cover(100)])
    key = ((0, 1, 2), app.art_rect.size)
    app._wall_want = None

    assert app._render_wall(key, app.opts) is None


def test_category_wall_shows_each_cover_once_and_fits_the_group():
    counts = [len(ui._wall_slots(960, 778, across / 10, 1.0)[1]) for across in range(17, 39)]
    (tw, th), slots = ui._wall_slots(960, 778, ui.WALL_ACROSS[0], 1.0)

    assert counts[-1] == 12 and min(counts) <= 6  # small groups get fewer, bigger places
    assert len(set(slots)) == len(slots)
    assert all(-tw < x < 960 and -th < y < 778 for x, y in slots)


def test_category_wall_skips_the_same_picture_in_another_file(monkeypatch):
    app = _category_app(monkeypatch, [_cover(200), _cover(203), _cover(100)])  # near-identical, different bytes
    key = ((0, 1, 2), app.art_rect.size)
    app._wall_want = key, 0.0

    assert app._render_wall(key, app.opts) == (None, True)


def test_category_wall_borrows_the_base_games_when_mods_have_too_little_art(monkeypatch):
    doom = _cover(100)
    doom.fallback = True
    key = ((0, 1, 2, 3), (320, 180))
    for covers, has_wall in (([_cover(200), _cover(150), doom, doom], True), ([_cover(200), doom, doom, doom], False)):
        app = _category_app(monkeypatch, covers)
        app._wall_want = key, 0.0
        wall, complete = app._render_wall(key, app.opts)
        assert (wall is not None) is has_wall and complete
