"""Idle attract mode starts after inactivity on the list, ignores wake noise, cycles without repeats, and transitions cleanly."""
import itertools
import math
from types import SimpleNamespace

import pygame
import pytest

from couch_doom import ui
from couch_doom.ui import App, _AttractSlide


def _attract_app(now=200.0, names=("DOOM II", "Valiant", "Eviternity")):
    app = App.__new__(App)
    app._idle_fps = 30
    app._last_activity = now - 130.0
    app._attract_after = 120.0
    app._attract_active = False
    app._attract_started = 0.0
    app._attract_fade_out = None
    app._attract_deck = []
    app._attract_ineligible = set()
    app._attract_uncached = set()
    app._attract_last_idx = None
    app._attract_last_motion = -1
    app._attract_prev = None
    app._attract_curr = None
    app._attract_next_ready = None
    app._attract_art_job = None
    app._attract_cache = {}
    app._attract_since_wall = 0
    app._attract_wall_order = []
    app._attract_seen, app._attract_looks, app._attract_info = set(), [], {}
    app._attract_wall = None
    app.w = 1920
    app.h = 1080
    app.s = 1.0
    app.hidden = False
    app.problem = None
    app.quit_at = None
    app.mode = "list"
    app.current = 0
    app.drag = None
    app.toast = None
    app.theme_from = None
    app.menu_status = ""
    app.menu_status_at = 0.0
    app.art_jobs = {}
    app.art_render_jobs = {}
    app.logo_render_jobs = {}
    app.art_layers = [(0, None, 0.0)]
    app.rows = []
    app.input = SimpleNamespace(_held={}, left_y=0.0, right_y=0.0)
    app.opts = SimpleNamespace(presets=[SimpleNamespace(name=n) for n in names])
    app._attract_prefetch_next = lambda t: None
    app._build_attract_caption = lambda idx, logo: None
    return app


def test_attract_activates_only_after_idle_on_list():
    now = 200.0
    app = _attract_app(now)
    app.mode = "menu"
    app._update_attract(now)
    assert not app._attract_active

    app.mode = "list"
    app._last_activity = now - 10.0
    app._update_attract(now)
    assert not app._attract_active

    app._last_activity = now - 125.0
    app._update_attract(now)
    assert app._attract_active
    assert set(app._attract_deck) == {0, 1, 2}
    assert not app._settled(now)


def test_attract_does_not_force_the_selected_preset_first(monkeypatch):
    app = _attract_app(names=("A", "B", "C"))
    app.current = 0
    monkeypatch.setattr(ui.random, "shuffle", lambda xs: xs.reverse())
    app._attract_refill_deck()
    assert app._attract_deck == [2, 1, 0]


def test_attract_never_starts_with_the_selected_preset(monkeypatch):
    app = _attract_app(names=("A", "B", "C"))
    app.current = 0
    monkeypatch.setattr(ui.random, "shuffle", lambda xs: None)  # already sorted: A, B, C
    monkeypatch.setattr(ui.random, "choice", lambda xs: xs[0])
    app._attract_refill_deck()
    assert app._attract_deck[0] == 1
    assert sorted(app._attract_deck) == [0, 1, 2]


def test_attract_exits_and_respects_disable(monkeypatch):
    now = 200.0
    app = _attract_app(now)
    app._update_attract(now)
    assert app._attract_active

    app._exit_attract(now + 1.0)
    assert not app._attract_active
    assert app._attract_fade_out == now + 1.0

    monkeypatch.setenv("COUCHDOOM_ATTRACT_SECONDS", "0")
    assert ui.attract_seconds(120) == 0.0
    monkeypatch.setenv("COUCHDOOM_ATTRACT_SECONDS", "invalid")
    assert ui.attract_seconds(90) == 90.0


def test_attract_motions_have_the_same_axis_speed():
    app = _attract_app()
    for can_pan_x, can_pan_y in ((True, True), (True, False), (False, True)):
        for _ in range(20):
            _, _, px0, px1, py0, py1 = app._pick_attract_motion("art", can_pan_x=can_pan_x, can_pan_y=can_pan_y)
            dx, dy = abs(px1 - px0), abs(py1 - py0)
            active = [v for v, ok in ((dx, can_pan_x), (dy, can_pan_y)) if ok]
            assert active and max(active) == 1.0  # same px/s along every active axis on every slide


def test_attract_wakes_ignores_mouse_motion_focus_and_alt_tab():
    ev = lambda t, **kw: SimpleNamespace(type=t, **kw)

    assert not ui._attract_wakes(ev(pygame.MOUSEMOTION))
    assert not ui._attract_wakes(ev(pygame.WINDOWFOCUSGAINED))
    assert not ui._attract_wakes(ev(pygame.WINDOWFOCUSLOST))
    assert not ui._attract_wakes(ev(pygame.WINDOWENTER))
    assert not ui._attract_wakes(ev(pygame.KEYUP, key=pygame.K_TAB, mod=0))
    assert not ui._attract_wakes(ev(pygame.KEYDOWN, key=pygame.K_LALT, mod=pygame.KMOD_ALT))
    assert not ui._attract_wakes(ev(pygame.KEYDOWN, key=pygame.K_TAB, mod=pygame.KMOD_ALT))
    assert not ui._attract_wakes(ev(pygame.MOUSEBUTTONUP, button=1))
    if hasattr(pygame, "VIDEOEXPOSE"):
        assert not ui._attract_wakes(ev(pygame.VIDEOEXPOSE))  # taskbar/minimize restore exposes can fire this
    for other_app in (pygame.CLIPBOARDUPDATE, pygame.KEYMAPCHANGED, pygame.LOCALECHANGED):
        assert not ui._attract_wakes(ev(other_app))

    assert ui._attract_wakes(ev(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
    assert ui._attract_wakes(ev(pygame.KEYDOWN, key=pygame.K_TAB, mod=0))
    assert ui._attract_wakes(ev(pygame.MOUSEBUTTONDOWN, button=1))
    assert ui._attract_wakes(ev(pygame.MOUSEWHEEL, y=1))
    assert ui._attract_wakes(ev(pygame.CONTROLLERBUTTONDOWN, button=0))


def test_attract_deck_no_immediate_repeat_and_skips_ineligible():
    app = _attract_app(names=("A", "B", "C"))
    app._attract_ineligible.add(1)
    app._attract_last_idx = 0
    for _ in range(10):
        app._attract_refill_deck()
        assert 1 not in app._attract_deck
        assert app._attract_deck[0] == 2


def test_attract_motions_do_not_repeat_back_to_back():
    app = _attract_app()
    prev = None
    for _ in range(15):
        m = app._pick_attract_motion("art")
        assert m != prev
        prev = m


def test_attract_slide_holds_full_duration_before_promoting():
    pygame.init()
    now = 300.0
    app = _attract_app(now)
    app._attract_active = True
    surf_a = pygame.Surface((16, 16))
    surf_b = pygame.Surface((16, 16))
    app._attract_curr = _AttractSlide(idx=0, kind="art", surf=surf_a, caption_surf=None, born=now, motion=ui.ATTRACT_MOTIONS[0])
    app._attract_next_ready = (1, surf_b, None)

    app._update_attract(now + ui.ATTRACT_SLIDE_SECONDS - 0.1)
    assert app._attract_curr.idx == 0
    assert app._attract_prev is None

    app._update_attract(now + ui.ATTRACT_SLIDE_SECONDS + 0.05)
    assert app._attract_curr.idx == 1
    assert app._attract_prev is not None
    assert app._attract_prev.idx == 0
    assert app._attract_curr.born == now + ui.ATTRACT_SLIDE_SECONDS + 0.05
    # Outgoing slide keeps its original born time so it continues animating through the crossfade.
    assert app._attract_prev.born == now


def test_attract_click_outside_app_does_not_wake(monkeypatch):
    app = _attract_app()
    monkeypatch.setattr(ui.pygame.key, "get_focused", lambda: True)
    ev = lambda **kw: SimpleNamespace(type=pygame.MOUSEBUTTONDOWN, button=1, **kw)
    app._focused = True
    assert not app._attract_click_blocked(ev(pos=(10, 10)))
    assert app._attract_click_blocked(ev(pos=(10, 2000)))  # taskbar/outside window bounds
    app._focused = False
    assert app._attract_click_blocked(ev(pos=(10, 10)))  # window not focused
    app._focused = True
    app._focused_at = ui.time.monotonic()
    assert app._attract_click_blocked(ev(pos=(10, 10)))  # the click that focused the window
    app._focused_at -= ui.FOCUS_CLICK_SECONDS
    assert not app._attract_click_blocked(ev(pos=(10, 10)))
    monkeypatch.setattr(ui.pygame.key, "get_focused", lambda: False)
    assert app._attract_click_blocked(ev(pos=(10, 10)))  # OS focus is elsewhere (taskbar)


def test_attract_survives_minimize():
    now = 300.0
    app = _attract_app(now)
    app._attract_active = True
    app.hidden = True
    app._update_attract(now)
    assert app._attract_active


def test_attract_music_modes():
    now = 300.0
    app = _attract_app(now)
    app._attract_active = True
    app.state = SimpleNamespace(music=True)
    calls = []

    class FakeMusic:
        want = None
        def update(self): pass
        def set_volume_scale(self, v): calls.append(("vol", v))
        def request(self, key, **kw): calls.append(("req", key))

    app.music = FakeMusic()
    app._music_font = lambda p: None
    app._attract_curr = _AttractSlide(idx=1, kind="art", surf=pygame.Surface((4, 4)), caption_surf=None, born=now, motion=ui.ATTRACT_MOTIONS[0])

    app._attract_music_mode = "slide"
    app._update_music(now)
    assert ("vol", ui.ATTRACT_MUSIC_VOLUME) in calls
    assert ("req", ("attract", 1)) in calls

    calls.clear()
    app._attract_music_mode = "off"
    app._update_music(now)
    assert ("req", None) in calls

    calls.clear()
    app._attract_music_mode = "keep"
    app._update_music(now)
    assert ("vol", 1.0) in calls
    assert not any(c[0] == "req" for c in calls)


def test_attract_uses_scan_cache_for_art(monkeypatch):
    import pytest
    from pathlib import Path
    from couch_doom import asset_cache
    from couch_doom.titleart import Art

    app = _attract_app(names=("Doom II",))
    monkeypatch.setattr(ui, "lower_current_thread_priority", lambda: None)
    stock = Art("encoded", b"x")  # fallback False: the base game's own title picture
    monkeypatch.setattr(ui, "presented_files", lambda preset: (Path("doom2.wad"), []))
    monkeypatch.setattr(ui, "load_order", lambda preset: [])
    monkeypatch.setattr(asset_cache, "key_for", lambda preset, iwad, files: "key")
    monkeypatch.setattr(asset_cache, "get",
                        lambda key: asset_cache.CachedAssets(stock, None, None, None))
    # The scan is never called for a cached preset.
    monkeypatch.setattr(ui, "find_title_art", lambda iwad, files: (_ for _ in ()).throw(AssertionError("scan")))
    monkeypatch.setattr(app, "_art_image", lambda art: (_ for _ in ()).throw(RuntimeError("decode")))
    with pytest.raises(RuntimeError, match="decode"):
        app._attract_render(0)


def test_attract_skips_uncached_and_fallback_presets(monkeypatch):
    from pathlib import Path
    from couch_doom import asset_cache
    from couch_doom.titleart import Art

    app = _attract_app(names=("MyMod", "NewMod"))
    monkeypatch.setattr(ui, "lower_current_thread_priority", lambda: None)
    monkeypatch.setattr(ui, "presented_files", lambda preset: (Path("doom2.wad"), [Path("mod.wad")]))
    monkeypatch.setattr(ui, "load_order", lambda preset: [Path("mod.wad")])
    monkeypatch.setattr(asset_cache, "key_for", lambda preset, iwad, files: "key")
    # Cache miss: no on-the-fly scan.
    monkeypatch.setattr(asset_cache, "get", lambda key: None)
    monkeypatch.setattr(ui, "find_title_art", lambda iwad, files: (_ for _ in ()).throw(AssertionError("scan")))
    assert app._attract_render(0) == (None, None)
    assert app._attract_uncached == {0}

    stock = Art("encoded", b"x")
    stock.fallback = True
    monkeypatch.setattr(asset_cache, "get",
                        lambda key: asset_cache.CachedAssets(stock, None, None, None))
    assert app._attract_render(1) == (None, None)
    assert app._attract_uncached == {0}


def test_attract_retries_presets_the_scan_had_not_reached():
    from concurrent.futures import Future

    app = _attract_app(names=("New", "No art"))
    app._attract_active = True
    app._attract_ineligible = {1}
    app._attract_uncached = {0}
    job = Future()
    job.set_result((None, None))
    app._attract_art_job = (0, job)
    app._update_attract(200.0)
    assert not app._attract_active and 0 not in app._attract_cache

    app._update_attract(201.0)  # not straight away
    assert not app._attract_active
    app._update_attract(200.0 + ui.ATTRACT_RETRY_SECONDS)
    assert app._attract_active and app._attract_deck == [0]


def test_endoom_is_the_games_or_mods_own(tmp_path):
    import struct
    from couch_doom.endoom import SIZE, find_endoom

    def write_wad(path, tag, lump_name, payload):
        name_bytes = lump_name.encode("ascii").ljust(8, b"\x00")
        dir_off = 12 + len(payload)
        header = struct.pack("<4sII", tag, 1, dir_off)
        entry = struct.pack("<II8s", 12, len(payload), name_bytes)
        path.write_bytes(header + payload + entry)

    stock = bytes([65, 7]) * (SIZE // 2)
    tweaked = bytes([66, 7]) * 4 + stock[8:]  # < 2% different
    custom = bytes([67, 12]) * (SIZE // 2)

    iwad = tmp_path / "DOOM2.WAD"
    copy_pwad = tmp_path / "copy.wad"
    tweaked_pwad = tmp_path / "tweaked.wad"
    custom_pwad = tmp_path / "custom.wad"
    write_wad(iwad, b"IWAD", "ENDOOM", stock)
    write_wad(copy_pwad, b"PWAD", "ENDOOM", stock)
    write_wad(tweaked_pwad, b"PWAD", "ENDOOM", tweaked)
    write_wad(custom_pwad, b"PWAD", "ENDOOM", custom)

    assert find_endoom([copy_pwad], iwad) is None
    assert find_endoom([tweaked_pwad], iwad) is None
    found = find_endoom([custom_pwad], iwad)
    assert found is not None and found.source == "custom.wad"

    # Another game's screen isn't the mod's either, whatever its colours.
    text = b"DOOM, a hellish 3-D game by id Software.  YOU ARE PLAYING THE ULTIMATE DOOM."
    ultimate = b"".join(bytes([c, 0x4F]) for c in text.ljust(SIZE // 2))
    other_pwad, conversion = tmp_path / "other.wad", tmp_path / "harmony.wad"
    write_wad(other_pwad, b"PWAD", "ENDOOM", ultimate)
    write_wad(conversion, b"IWAD", "ENDOOM", ultimate)
    assert find_endoom([other_pwad], iwad) is None
    assert find_endoom([], conversion) is None

    # Played without files, a game shows its own.
    game = tmp_path / "DOOM.WAD"
    write_wad(game, b"IWAD", "ENDOOM", ultimate)
    assert find_endoom([], iwad).source == "DOOM2.WAD"
    assert find_endoom([], game).source == "DOOM.WAD"
    assert find_endoom([], None) is None


def test_normalize_pcm_evens_out_spiky_and_quiet_tracks():
    import math
    from array import array
    from couch_doom.music import _normalize_pcm

    n = 44100
    # Quiet sine: peak ~0.12, rms ~0.085 -> boosted gently toward target
    quiet = array("f", (0.06 * math.sin(2 * math.pi * 440 * i / n) for i in range(n)))
    q_rms = math.sqrt(sum(x * x for x in quiet) / n)
    _, q_gain, q_peak, q_out_rms = _normalize_pcm(quiet.tobytes(), q_rms)

    # Spiky signal: body rms ~0.10, single huge transient peak=2.8
    spiky = array("f", (0.14 * math.sin(2 * math.pi * 440 * i / n) for i in range(n)))
    spiky[1000] = 2.8
    spiky[2000] = -2.8
    s_rms = math.sqrt(sum(x * x for x in spiky) / n)
    _, s_gain, s_peak, s_out_rms = _normalize_pcm(spiky.tobytes(), s_rms)

    assert q_gain > 1.5
    assert q_peak < 0.96 and s_peak < 0.96
    assert abs(q_out_rms - s_out_rms) < 0.01  # tightly matched loudness (< 1 dB apart)



def test_attract_wall_grid_covers_the_screen():
    for w, h in ((1920, 1080), (1280, 800), (3440, 1440), (1024, 768)):
        for covers in (6, 8, 12, 16, 24, 40, 500):
            grid = ui._attract_wall_grid(w, h, h / 1080, covers)
            (tw, th), places, width = grid
            assert len(set(places)) == len(places) and len({y for _, y in places}) >= 3
            shown = ui._attract_wall_spread(covers, places)
            assert len(shown) == len(places) and len(set(shown)) == min(covers, len(places))
            for a, b in itertools.combinations(range(len(places)), 2):  # copies are never next to each other
                if shown[a] == shown[b]:
                    assert math.dist(places[a], places[b]) > 1.4 * tw
            assert w * 1.2 <= width <= 8192  # room to slide, and a texture size every GPU takes
            for y in {y for _, y in places}:
                row = [x for x, other in places if other == y]
                assert min(row) <= 0 and max(row) + tw >= width
            assert min(y for _, y in places) <= 0 and max(y for _, y in places) + th >= h
    assert ui._attract_wall_grid(1920, 1080, 1.0, 5) is None
    assert ui._attract_wall_grid(1920, 1080, 1.0, 6) is not None  # a small library has its wall too


def test_attract_wall_comes_between_games_and_walks_the_whole_library(monkeypatch):
    from concurrent.futures import Future

    names = [f"Game {n}" for n in range(60)]
    app = _attract_app(300.0, names)
    del app._attract_prefetch_next
    app._attract_active = True
    app._attract_since_wall = ui.ATTRACT_WALL_EVERY
    monkeypatch.setattr(ui, "lower_current_thread_priority", lambda: None)

    def cover(opts, idx):
        surface = pygame.Surface((32, 18))
        surface.fill((idx * 4, 255 - idx * 4, 0))
        return True, (bytes([idx * 4, 255 - idx * 4, 0]) * 64, surface, idx == 0)  # the first has only stock art

    app._wall_cover = cover
    app._attract_render = lambda idx: (pygame.Surface((8, 8)), None)

    class Pool:
        def submit(self, fn, *args):
            job = Future()
            job.set_result(fn(*args))
            return job

    app.art_pool = Pool()
    monkeypatch.setattr(ui, "WALL_SAME_LOOK", 1)
    app._attract_prefetch_next(300.0)
    first = list(app._attract_art_job[1].result()[1])
    app._update_attract(300.0)  # collects the wall
    app._update_attract(300.1)  # shows it
    assert app._attract_curr.kind == "wall" and app._attract_since_wall == 0
    assert app._attract_curr.surf.get_width() > app.w
    assert app._attract_last_idx is None
    assert sorted(first) == list(range(60))  # the ones not shown yet lead the next wall
    assert app._attract_wall_order == first


def test_attract_wall_goes_first_and_leaves_the_next_game_ready():
    app = _attract_app(300.0)
    app._attract_active = True
    surf = pygame.Surface((4, 4))
    app._attract_curr = _AttractSlide(idx=0, kind="art", surf=surf, caption_surf=None, born=300.0, motion=ui.ATTRACT_MOTIONS[0])
    app._attract_wall, app._attract_next_ready = (-1, surf, None), (2, surf, None)
    app._update_attract(300.0 + ui.ATTRACT_SLIDE_SECONDS)
    assert app._attract_curr.kind == "wall" and app._attract_next_ready[0] == 2
    app._update_attract(300.0 + 2 * ui.ATTRACT_SLIDE_SECONDS)
    assert app._attract_curr.idx == 2 and app._attract_since_wall == 1


def _play(app, monkeypatch, looks, slides, *, wall=True):
    """Runs attract mode with a picture per game, restarting it every few slides; returns what was shown."""
    from collections import OrderedDict
    from concurrent.futures import Future

    class Pool:
        def submit(self, fn, *args):
            job = Future()
            job.set_result(fn(*args))
            return job

    def render(idx):
        app._attract_info[idx] = (bytes([looks[idx]]) * 192, ui.HOUSE)
        return pygame.Surface((8, 8)), None

    app.art_pool, app._attract_render, app._attract_cache = Pool(), render, OrderedDict()
    app._attract_wall_render = lambda order, opts: (pygame.Surface((9, 9)) if wall else None, order)
    app.__dict__.pop("_attract_prefetch_next", None)
    app._set_music_volume_scale = lambda *args, **kwargs: None
    monkeypatch.setattr(ui, "ATTRACT_WALL_EVERY", 1000)
    shown, now = [], 1000.0
    for stay in slides:
        app._attract_active = False
        app._enter_attract(now)
        count = 0
        while count < stay:
            before = app._attract_curr
            now += ui.ATTRACT_SLIDE_SECONDS
            for _ in range(4):
                app._update_attract(now)
            if app._attract_curr is not before:
                shown.append(app._attract_curr.idx)
                count += 1
    return shown


def test_attract_shows_every_game_before_any_again_even_across_restarts(monkeypatch):
    app = _attract_app(names=[f"Game {n}" for n in range(12)])
    shown = _play(app, monkeypatch, [n * 20 for n in range(12)], [3, 4, 5])
    assert sorted(shown) == list(range(12))


def test_attract_wall_separates_rounds_and_none_starts_with_the_last_game(monkeypatch):
    for _ in range(20):
        app = _attract_app(names=["A", "B", "C"])
        shown = _play(app, monkeypatch, [0, 100, 200], [12])
        assert [n for n, idx in enumerate(shown) if idx < 0] == [3, 7, 11]
        assert sorted(shown[:3]) == sorted(shown[4:7]) == sorted(shown[8:11]) == [0, 1, 2]
        assert shown[2] != shown[4] and shown[6] != shown[8]


def test_attract_shows_a_picture_once_per_round_whatever_it_is_called(monkeypatch):
    app = _attract_app(names=["Mod + Doom", "Mod + Doom II", "Other", "Another"])
    looks = [50, 50, 120, 200]
    shown = _play(app, monkeypatch, looks, [9], wall=False)
    pictures = [looks[idx] for idx in shown]
    assert all(sorted(pictures[n:n + 3]) == [50, 120, 200] for n in (0, 3, 6))


def test_dark_pictures_are_not_all_the_same_picture():
    moon, storm = bytes([4, 4, 6] * 60 + [90, 90, 100] * 4), bytes([90, 30, 20] * 4 + [6, 4, 4] * 60)
    assert ui._same_look(moon, moon) and ui._same_look(moon, bytes(min(255, x + 1) for x in moon))
    assert not ui._same_look(moon, storm)


def test_attract_goes_on_with_one_game(monkeypatch):
    app = _attract_app(names=["Only"])
    assert _play(app, monkeypatch, [50], [4], wall=False) == [0, 0, 0, 0]


def test_attract_goes_on_with_games_when_there_is_no_wall():
    from concurrent.futures import Future

    app = _attract_app(300.0)
    app._attract_active = True
    app._attract_curr = _AttractSlide(idx=0, kind="art", surf=pygame.Surface((4, 4)), caption_surf=None, born=300.0, motion=ui.ATTRACT_MOTIONS[0])
    app._attract_since_wall = ui.ATTRACT_WALL_EVERY
    asked = []
    app._attract_prefetch_next = asked.append
    job = Future()
    job.set_result((None, [2, 0, 1]))
    app._attract_art_job = (-1, job)
    app._update_attract(301.0)
    assert asked == [301.0] and app._attract_since_wall == 0


def test_attract_wall_slides_slowly_at_a_steady_speed():
    app = _attract_app(300.0)
    shown = []
    app.screen = SimpleNamespace(blit=lambda surf, dest, src: shown.append(src.x))
    wall = pygame.Surface((int(app.w * 1.6), app.h))
    slide = _AttractSlide(idx=-1, kind="wall", surf=wall, caption_surf=None, born=300.0, motion=(1.0, 1.0, 0.0, 1.0, 0.0, 0.0))
    for second in range(9):
        app._blit_attract_slide(slide, 300.0 + second, 1.0)
    steps = [b - a for a, b in zip(shown, shown[1:], strict=False)]
    assert all(abs(step - app.w * ui.ATTRACT_WALL_SPEED) <= 1 for step in steps)


def test_attract_wall_keeps_its_edges_equally_sharp_while_sliding():
    def pulse(surface):
        # Contrast between neighbours at a whole-pixel position against halfway between two, as the GPU samples it.
        row = [surface.get_at((x, 5))[0] for x in range(surface.get_width())]
        half = [(a + b) / 2 for a, b in zip(row, row[1:], strict=False)]
        steepest = [max(abs(a - b) for a, b in zip(v[2:-2], v[3:-2], strict=False)) for v in (row, half)]
        return steepest[0] / steepest[1]

    wall = pygame.Surface((64, 100), 0, 32)
    wall.fill((200, 200, 200), pygame.Rect(20, 0, 20, 100))
    hard = pulse(wall)
    ui._soften_sideways(wall)
    assert hard > 1.9 and pulse(wall) < 1.4
    assert wall.get_at((30, 99))[0] >= 198


def test_attract_wall_warms_the_next_games_music():
    app = _attract_app(300.0)
    app._attract_active, app._attract_music_mode = True, "slide"
    app.state = SimpleNamespace(music=True)
    calls = []
    app.music = SimpleNamespace(update=lambda: None, set_volume_scale=lambda *a, **k: None,
                                request=lambda key, **kw: calls.append(("request", key)),
                                warm=lambda key, **kw: calls.append(("warm", key)))
    app._music_font = lambda p: None
    surf = pygame.Surface((4, 4))
    app._attract_curr = _AttractSlide(idx=-1, kind="wall", surf=surf, caption_surf=None, born=300.0, motion=ui.ATTRACT_MOTIONS[0])
    app._attract_next_ready = (2, surf, None)
    app._update_music(304.0)
    assert calls == [("warm", ("attract", 2))]  # and the last game's track plays on


def test_leaving_attract_lets_go_of_the_full_screen_pictures():
    app = _attract_app(300.0)
    slide = _AttractSlide(idx=0, kind="art", surf=pygame.Surface((4, 4)), caption_surf=None, born=290.0, motion=ui.ATTRACT_MOTIONS[0])
    app._attract_curr = app._attract_prev = slide
    app._attract_cache = {0: (slide.surf, None)}
    app._attract_fade_out, app._last_activity = 300.0, 300.0
    app._update_attract(300.0 + ui.ATTRACT_FADE_SECONDS)
    assert app._attract_curr is None and app._attract_prev is None and not app._attract_cache


def test_without_a_gpu_the_dimming_is_in_the_picture_and_a_slide_is_copied():
    app = _attract_app(300.0)
    app.w, app.h = 60, 40
    app.screen = pygame.Surface((60, 40), 0, 32)
    surf = pygame.Surface((90, 70), 0, 32)
    surf.fill((200, 100, 50))
    app._bake_attract_dim(surf)
    expected = tuple(round(c * ui.ATTRACT_DIM) for c in (200, 100, 50))
    slide = _AttractSlide(idx=0, kind="art", surf=surf, caption_surf=None, born=300.0, motion=ui.ATTRACT_MOTIONS[0])
    app._blit_attract_slide(slide, 301.0, 1.0)
    for spot in ((0, 0), (59, 39)):
        assert all(abs(a - b) <= 2 for a, b in zip(app.screen.get_at(spot)[:3], expected, strict=True))
    assert surf.get_alpha() is None


@pytest.mark.parametrize("mode", ["list", "info"])
def test_the_time_spent_in_a_game_is_not_idle_time(monkeypatch, mode):
    clock = [100.0]
    monkeypatch.setattr(ui.time, "monotonic", lambda: clock[0])
    app = App.__new__(App)
    app.running, app.hidden, app.quit_at, app.ignore_until = True, False, None, 0.0
    app.mouse_on, app.music, app.update_pool, app.update_handoff = False, None, None, False
    app.art_pool = SimpleNamespace(shutdown=lambda **_: None)
    app.mode, app._last_activity, app._attract_active, app._idle_fps = mode, 100.0, False, 0
    app.input = SimpleNamespace(handle=lambda event, now: ["go"] if event.type == pygame.CONTROLLERBUTTONDOWN else [],
                                update=lambda now: [])
    app._draw = lambda now: None
    app._flip = app._close_window = lambda: None

    def play(action, now):
        clock[0] += 3600
        app.mode, app._last_activity, app._back_from_game = "list", clock[0], True  # as _launch_selected leaves them

    ticks = []

    def tick(now, dt):
        ticks.append((now, dt))
        app.running = False

    app._on_action, app.tick = play, tick
    # One press can bring more events: SDL reports some pads as a controller and as a joystick.
    batches = [[pygame.event.Event(pygame.CONTROLLERBUTTONDOWN, button=0, instance_id=0),
                pygame.event.Event(pygame.JOYBUTTONDOWN, button=0, instance_id=0)]]
    monkeypatch.setattr(pygame.event, "get", lambda: batches.pop(0) if batches else [])
    monkeypatch.setattr(pygame.time, "Clock", lambda: SimpleNamespace(tick=lambda fps=0: 0))
    monkeypatch.setattr(pygame, "quit", lambda: None)
    app.run()
    assert app._last_activity == 3700.0
    assert ticks == [(3700.0, 0.0)]


def test_the_time_the_computer_slept_is_not_idle_time(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(ui.time, "monotonic", lambda: clock[0])
    app = App.__new__(App)
    app.running, app.hidden, app.quit_at, app.ignore_until = True, True, None, 0.0
    app.music, app.update_pool, app.update_handoff = None, None, False
    app.art_pool = SimpleNamespace(shutdown=lambda **_: None)
    app.mode, app._last_activity, app._attract_active = "list", 100.0, False
    app.input = SimpleNamespace(handle=lambda event, now: [], update=lambda now: [])
    app._close_window = lambda: None
    seen, gaps = [], [1.0, 3600.0, 1.0]

    def tick(now, dt):
        seen.append(app._last_activity)
        app.running = bool(gaps)
        clock[0] += gaps.pop(0) if gaps else 0

    app.tick = tick
    monkeypatch.setattr(pygame.event, "get", lambda: [])
    monkeypatch.setattr(pygame.time, "Clock", lambda: SimpleNamespace(tick=lambda fps=0: 0))
    monkeypatch.setattr(pygame, "quit", lambda: None)
    app.run()
    assert seen == [100.0, 100.0, 3701.0, 3701.0]  # an ordinary second still counts, the hour asleep doesn't
