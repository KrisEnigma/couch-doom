"""Font selection with per-script fallbacks, and right-to-left shaping.

Barlow (the UI face) and JetBrains Mono cover Latin and Vietnamese only. Greek, Cyrillic and Arabic are rendered
with DejaVu Sans (which also carries the Arabic presentation forms), Thai with Noto Sans Thai, and CJK with
Noto Sans CJK. All bundled, so the app looks the same on every platform. Arabic text is reshaped and run through
the Unicode bidi algorithm before drawing, because SDL_ttf lays glyphs left to right.
"""
from __future__ import annotations

from functools import lru_cache

import pygame

from .config import ASSET_DIR

FONTS = ASSET_DIR / "fonts"

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception:  # pragma: no cover - only when optional wheels are missing in a source checkout
    arabic_reshaper = None
    get_display = None

_ARABIC_RANGES = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
_GREEK_RANGES = ((0x0370, 0x03FF), (0x1F00, 0x1FFF))
_CYRILLIC_RANGES = ((0x0400, 0x052F), (0x2DE0, 0x2DFF), (0xA640, 0xA69F))
_THAI_RANGES = ((0x0E00, 0x0E7F),)
_CJK_RANGES = (
    (0x1100, 0x11FF), (0x2E80, 0x2FFF), (0x3000, 0x30FF), (0x3100, 0x31FF), (0x3200, 0x4DBF),
    (0x4E00, 0x9FFF), (0xA960, 0xA97F), (0xAC00, 0xD7FF), (0xF900, 0xFAFF),
    (0xFE10, 0xFE1F), (0xFE30, 0xFE4F), (0xFF00, 0xFFEF),
)


def _in(ch: str, ranges: tuple[tuple[int, int], ...]) -> bool:
    point = ord(ch)
    return any(low <= point <= high for low, high in ranges)


def is_cjk(ch: str) -> bool:
    return _in(ch, _CJK_RANGES)


def is_arabic(ch: str) -> bool:
    return _in(ch, _ARABIC_RANGES)


def needs_complex_shaping(text: str) -> bool:
    """Letters that must be rendered as a run: Arabic joining/RTL, CJK, or Thai combining marks."""
    return any(_in(ch, _ARABIC_RANGES) or _in(ch, _CJK_RANGES) or _in(ch, _THAI_RANGES) for ch in text)


def _kind(ch: str) -> str:
    if _in(ch, _ARABIC_RANGES):
        return "arabic"
    if _in(ch, _THAI_RANGES):
        return "thai"
    if _in(ch, _CJK_RANGES):
        return "cjk"
    if _in(ch, _GREEK_RANGES) or _in(ch, _CYRILLIC_RANGES):
        return "sans"
    return "primary"


@lru_cache(maxsize=4096)
def _visual(text: str) -> str:
    """Bidi visual order plus Arabic presentation forms; Latin-only text is returned unchanged."""
    if not any(is_arabic(ch) for ch in text):
        return text
    if arabic_reshaper is None or get_display is None:
        return text
    try:
        return get_display(arabic_reshaper.reshape(text), base_dir="R")
    except Exception:
        return text


class ScriptFont:
    """A pygame.font.Font-compatible object that falls back per script instead of drawing tofu."""

    def __init__(self, name: str, px: int, *, bold: bool = False, mono: bool = False):
        self.px = px
        self.bold = bold
        self.mono = mono
        self._primary = pygame.font.Font(str(FONTS / name), px)
        self._fallbacks: dict[str, pygame.font.Font] = {}

    def _font(self, kind: str) -> pygame.font.Font:
        if kind == "primary":
            return self._primary
        font = self._fallbacks.get(kind)
        if font is None:
            if kind in ("arabic", "sans"):
                file = "DejaVuSans-Bold.ttf" if self.bold else "DejaVuSans.ttf"
            elif kind == "thai":
                file = "NotoSansThai-Bold.ttf" if self.bold else "NotoSansThai-Regular.ttf"
            else:
                file = "NotoSansCJK-Bold.ttc" if self.bold else "NotoSansCJK-Regular.ttc"
            font = pygame.font.Font(str(FONTS / file), self.px)
            self._fallbacks[kind] = font
        return font

    def _runs(self, text: str) -> list[tuple[pygame.font.Font, str]]:
        if not text:
            return []
        runs: list[tuple[pygame.font.Font, str]] = []
        kind = _kind(text[0])
        start = 0
        for i in range(1, len(text)):
            next_kind = _kind(text[i])
            if next_kind != kind:
                runs.append((self._font(kind), text[start:i]))
                kind, start = next_kind, i
        runs.append((self._font(kind), text[start:]))
        return runs

    def render(self, text: str, antialias: bool, color, background=None) -> pygame.Surface:
        runs = self._runs(_visual(text))
        if not runs:
            return self._primary.render(text, antialias, color, background)
        if len(runs) == 1:
            font, part = runs[0]
            return font.render(part, antialias, color, background)
        ascent = max(font.get_ascent() for font, _ in runs)
        height = max(ascent - font.get_ascent() + font.get_height() for font, _ in runs)
        width = max(1, sum(font.size(part)[0] for font, part in runs))
        if background is None:
            surface = pygame.Surface((width, max(1, height)), pygame.SRCALPHA)
        else:
            surface = pygame.Surface((width, max(1, height)))
            surface.fill(background)
        x = 0
        for font, part in runs:
            glyph = font.render(part, antialias, color, background)
            surface.blit(glyph, (x, ascent - font.get_ascent()))
            x += font.size(part)[0]
        return surface

    def size(self, text: str) -> tuple[int, int]:
        runs = self._runs(_visual(text))
        if not runs:
            return self._primary.size(text)
        width = sum(font.size(part)[0] for font, part in runs)
        if len(runs) == 1:
            return width, runs[0][0].get_height()
        ascent = max(font.get_ascent() for font, _ in runs)
        height = max(ascent - font.get_ascent() + font.get_height() for font, _ in runs)
        return width, height

    def metrics(self, text: str):
        return self._primary.metrics(text)

    def get_height(self) -> int:
        return self._primary.get_height()

    def get_ascent(self) -> int:
        return self._primary.get_ascent()

    def get_descent(self) -> int:
        return self._primary.get_descent()

    def get_linesize(self) -> int:
        return self._primary.get_linesize()

    def get_point_size(self) -> int:
        return self._primary.get_point_size()

    def __getattr__(self, name):
        return getattr(self._primary, name)
