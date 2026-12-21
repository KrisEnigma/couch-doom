"""Colour themes from title-art hue, plus a small curated global palette override set."""
from __future__ import annotations

import colorsys
from dataclasses import dataclass

import pygame

Color = tuple[int, int, int]
HUE_STEPS = 72  # 5-degree bins group vivid title-art pixels by hue

# App-wide Colors row. Automatic keeps art-derived themes; the rest lock one look.
PALETTES: list[tuple[str, str]] = [
    ("auto", "Automatic"),
    ("red", "Red"),
    ("orange", "Orange"),
    ("gold", "Gold"),
    ("green", "Green"),
    ("teal", "Teal"),
    ("blue", "Blue"),
    ("violet", "Violet"),
    ("magenta", "Magenta"),
]
MANUAL_PALETTE_KEYS = {key for key, _ in PALETTES if key != "auto"}


@dataclass(frozen=True)
class Theme:
    key: int  # hue in tenths of a degree, -1 for the house theme
    label: Color  # section labels, byline, toasts
    accent: Color  # brand stripe, underlines, launch wipe
    bar: tuple[Color, Color]  # selection ramp, left to right
    bg_top: Color
    bg_bottom: Color


HOUSE = Theme(-1, (236, 170, 64), (222, 56, 30), ((132, 32, 18), (90, 24, 15)), (24, 19, 17), (50, 17, 12))
HOUSE_HUE = 8 / 360
HOUSE_RANGE = 8 / 360  # keep near-red art on the house theme and its gold labels


TEXT_REFERENCE: Color = (240, 232, 218)  # matches ui.TEXT for perceptual bar contrast


def relative_luminance(color: Color) -> float:
    """WCAG 2.1 relative luminance for an 8-bit sRGB colour."""
    def _lin(channel: int) -> float:
        c = channel / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * _lin(color[0]) + 0.7152 * _lin(color[1]) + 0.0722 * _lin(color[2])


def contrast_ratio(a: Color, b: Color) -> float:
    """WCAG 2.1 contrast ratio between two sRGB colours (1.0 to 21.0)."""
    la, lb = relative_luminance(a), relative_luminance(b)
    hi, lo = (la, lb) if la >= lb else (lb, la)
    return (hi + 0.05) / (lo + 0.05)


def _hls(h: float, l: float, s: float) -> Color:
    return tuple(int(c * 255) for c in colorsys.hls_to_rgb(h, l, s))


def _ensure_contrast(
    h: float,
    l: float,
    s: float,
    targets: tuple[tuple[Color, float], ...],
    *,
    lighter: bool,
) -> tuple[float, Color]:
    """Adjust HLS lightness (preserving hue and punchy saturation) until every target contrast ratio holds."""
    def _ok(val: float) -> bool:
        col = _hls(h, val, s)
        return all(contrast_ratio(col, bg) >= req for bg, req in targets)

    if _ok(l):
        return l, _hls(h, l, s)
    lo, hi = (l, 0.92) if lighter else (0.08, l)
    for _ in range(18):
        mid = (lo + hi) * 0.5
        if _ok(mid):
            if lighter:
                hi = mid
            else:
                lo = mid
        else:
            if lighter:
                lo = mid
            else:
                hi = mid
    best = hi if lighter else lo
    return best, _hls(h, best, s)


def for_hue(hue: float) -> Theme:
    # Quantize only the cache key; derive the colors from the detected art hue itself.
    key = round(hue * 3600) % 3600
    h = key / 3600
    bg_top = _hls(h, 0.08, 0.17)
    bg_bottom = _hls(h, 0.12, 0.60)
    # Perceptual contrast floors keep yellow/green/teal bars dark enough for TEXT and
    # lift deep blue/indigo/violet accents and labels so every art hue stays crisp on dark TVs.
    bar_l, bar_left = _ensure_contrast(h, 0.30, 0.62, ((TEXT_REFERENCE, 5.5),), lighter=False)
    bar_right = _hls(h, min(0.21, bar_l * 0.70), 0.58)
    _, accent = _ensure_contrast(h, 0.50, 0.78, ((bg_top, 4.5),), lighter=True)
    _, label = _ensure_contrast(h, 0.62, 0.78, ((bg_bottom, 5.5), (bar_left, 4.0)), lighter=True)
    return Theme(
        key,
        label=label,
        accent=accent,
        bar=(bar_left, bar_right),
        bg_top=bg_top,
        bg_bottom=bg_bottom,
    )


def theme_for_palette(key: str) -> Theme | None:
    """Resolve a Colors key. Automatic returns None so the caller keeps the art theme."""
    if key == "auto":
        return None
    if key == "red":
        return HOUSE
    if key == "orange":
        return for_hue(28 / 360)
    if key == "gold":
        return for_hue(42 / 360)
    if key == "green":
        return for_hue(130 / 360)
    if key == "teal":
        return for_hue(175 / 360)
    if key == "blue":
        return for_hue(210 / 360)
    if key == "violet":
        return for_hue(285 / 360)
    if key == "magenta":
        return for_hue(320 / 360)
    return None


def from_art(surface: pygame.Surface) -> Theme:
    small = pygame.transform.smoothscale(surface, (48, 36))
    bins = [0.0] * HUE_STEPS
    hue_sums = [0.0] * HUE_STEPS
    for y in range(36):
        for x in range(48):
            r, g, b, _ = small.get_at((x, y))
            h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
            weight = s * (1 - abs(2 * l - 1))  # vivid mid-tones count; greys, black and white don't
            if weight >= 0.12:
                bucket = int(h * HUE_STEPS) % HUE_STEPS
                bins[bucket] += weight
                hue_sums[bucket] += h * weight
    bucket = max(range(HUE_STEPS), key=lambda i: bins[i])
    if bins[bucket] < 3:  # mostly grey or dark art
        return HOUSE
    hue = hue_sums[bucket] / bins[bucket]
    if min(abs(hue - HOUSE_HUE), 1 - abs(hue - HOUSE_HUE)) <= HOUSE_RANGE:
        return HOUSE
    return for_hue(hue)
