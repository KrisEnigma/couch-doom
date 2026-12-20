"""Idle attract mode starts after inactivity on the list, ignores wake noise, cycles without repeats, and transitions cleanly."""
from types import SimpleNamespace

import pygame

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
    app._attract_last_idx = None
    app._attract_last_motion = -1
    app._attract_prev = None
    app._attract_curr = None
    app._attract_next_ready = None
    app._attract_art_job = None
    app._attract_cache = {}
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

    stock = Art("encoded", b"x")
    stock.fallback = True
    monkeypatch.setattr(asset_cache, "get",
                        lambda key: asset_cache.CachedAssets(stock, None, None, None))
    assert app._attract_render(1) == (None, None)


def test_endoom_skips_stock_iwad_copy(tmp_path):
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

