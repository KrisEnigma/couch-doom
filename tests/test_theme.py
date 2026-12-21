import colorsys
from collections import OrderedDict

import pygame

from couch_doom.state import State
from couch_doom.theme import HOUSE, PALETTES, from_art, theme_for_palette
from couch_doom.ui import THEME_CACHE_SIZE, _theme_cache


def _solid_hue(hue: float) -> pygame.Surface:
    rgb = tuple(round(channel * 255) for channel in colorsys.hsv_to_rgb(hue, 1, 1))
    surface = pygame.Surface((48, 36))
    surface.fill(rgb)
    return surface


def test_five_degree_neighboring_art_hues_get_distinct_themes():
    # These hues share a 10-degree bucket, but lie on opposite sides of a 5-degree boundary.
    first = from_art(_solid_hue(180 / 360))
    second = from_art(_solid_hue(186 / 360))

    assert first.key != second.key
    assert first.label != second.label


def test_themes_keep_the_art_hue_within_a_detection_bucket():
    first = from_art(_solid_hue(181 / 360))
    second = from_art(_solid_hue(182 / 360))

    assert first.key != second.key
    assert first.label != second.label


def test_hues_outside_the_curated_warm_range_use_the_art_theme():
    theme = from_art(_solid_hue(20 / 360))

    assert theme != HOUSE


def test_warm_red_art_keeps_the_house_theme():
    assert from_art(_solid_hue(0)) == HOUSE


def test_theme_render_cache_keeps_recent_entries_and_evicts_the_oldest():
    cache = OrderedDict()
    for key in range(THEME_CACHE_SIZE):
        assert _theme_cache(cache, key, lambda key=key: key) == key

    assert _theme_cache(cache, 0, lambda: None) == 0
    assert _theme_cache(cache, THEME_CACHE_SIZE, lambda: THEME_CACHE_SIZE) == THEME_CACHE_SIZE

    assert len(cache) == THEME_CACHE_SIZE
    assert 0 in cache
    assert 1 not in cache


def test_manual_palette_registry_is_curated_dark_hues():
    assert [key for key, _ in PALETTES] == [
        "auto",
        "red",
        "orange",
        "gold",
        "green",
        "teal",
        "blue",
        "violet",
        "magenta",
    ]
    assert theme_for_palette("auto") is None
    assert theme_for_palette("red") == HOUSE
    assert theme_for_palette("gold") != HOUSE
    assert theme_for_palette("warm") is None
    keys = {theme_for_palette(key).key for key, _ in PALETTES if key != "auto"}
    assert len(keys) == 8


def test_global_color_palette_persists(tmp_path):
    path = tmp_path / "state.json"
    state = State(path)
    assert state.color_palette == "auto"
    state.set_color_palette("blue")

    reloaded = State(path)
    assert reloaded.color_palette == "blue"

    reloaded.set_color_palette("auto")
    assert State(path).color_palette == "auto"


def test_invalid_global_color_palette_falls_back_to_automatic(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"color_palette":"neon"}', encoding="utf-8")

    assert State(path).color_palette == "auto"

    path.write_text('{"color_palette":1}', encoding="utf-8")
    assert State(path).color_palette == "auto"


def test_every_hue_and_palette_meets_living_room_contrast_floors():
    from couch_doom.theme import contrast_ratio, for_hue
    from couch_doom.ui import TEXT

    themes = [HOUSE] + [theme_for_palette(k) for k, _ in PALETTES if k != "auto"]
    themes += [for_hue(deg / 360) for deg in range(0, 360, 5)]

    for t in themes:
        assert contrast_ratio(t.label, t.bg_bottom) >= 5.0, f"label too dim for key={t.key}"
        assert contrast_ratio(TEXT, t.bar[0]) >= 5.5, f"selection bar too bright for key={t.key}"
        assert contrast_ratio(t.label, t.bar[0]) >= 3.8, f"label over bar too low for key={t.key}"
        if t is not HOUSE:
            assert contrast_ratio(t.accent, t.bg_top) >= 3.3, f"accent too dim for key={t.key}"
        else:
            assert contrast_ratio(t.accent, t.bg_top) >= 4.0


def test_titlepic_veil_and_attract_scrim_protect_text_over_bright_art():
    from couch_doom.theme import contrast_ratio
    from couch_doom.ui import ATTRACT_DIM, App, MUTED, TEXT, _smoothstep

    def _blend(top, bot, alpha):
        return tuple(round(top[i] * alpha + bot[i] * (1.0 - alpha)) for i in range(3))

    white = (255, 255, 255)
    blurb = (206, 194, 178)

    # Main menu veil over pure-white TITLEPIC: upper hero stays clear (<= 0.35),
    # while lower detail-text zone (v >= 0.55) keeps blurb and title text WCAG AA+.
    app = App.__new__(App)
    app.s = 1.0
    app.w, app.h = 1920, 1080
    app.list_rect = pygame.Rect(72, 268, 850, 708)
    app.list_edge = 960
    app.art_rect = pygame.Rect(960, 0, 960, 778)
    veil_mask = app._make_masks()["veil"][1]
    hero_alpha = veil_mask.get_at((480, int(778 * 0.25))).a / 255.0
    detail_alpha = veil_mask.get_at((480, int(778 * 0.55))).a / 255.0
    assert hero_alpha <= 0.35
    detail_bg = _blend(HOUSE.bg_bottom, white, detail_alpha)
    assert contrast_ratio(TEXT, detail_bg) >= 7.0
    assert contrast_ratio(blurb, detail_bg) >= 5.0

    # Attract scrim over pure-white TITLEPIC: upper half untouched, bottom caption zone >= 4.5 for MUTED.
    art_dimmed = _blend(white, (8, 6, 6), ATTRACT_DIM)
    caption_band = _smoothstep((0.85 - 0.50) / 0.42) * 0.90
    caption_bg = _blend((8, 6, 6), art_dimmed, caption_band)
    assert contrast_ratio(TEXT, caption_bg) >= 10.0
    assert contrast_ratio(MUTED, caption_bg) >= 4.5
