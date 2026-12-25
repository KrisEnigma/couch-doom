"""Font selection with per-script fallbacks, and right-to-left shaping.

Barlow (the UI face) covers Latin and Vietnamese only. Greek and Cyrillic are rendered with Roboto (an instance of
the variable font at width 88 and weight 370/700, close to Barlow's proportions; JetBrains Mono has its own), Arabic with
IBM Plex Sans Arabic (it carries the presentation forms), Thai with Noto Sans Thai, and CJK with Noto Sans CJK, cut down
to everyday characters by packaging/subset_cjk.py. All bundled, so the app looks the same on every platform. Arabic text
is reshaped and run through the Unicode bidi algorithm before drawing, because SDL_ttf lays glyphs left to right.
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


def _spaceless(word: str) -> bool:
    """Chinese or Japanese, which break between characters. Korean has spaces and keeps its words whole."""
    return any(is_cjk(ch) for ch in word) and not any("\uac00" <= ch <= "\ud7a3" for ch in word)


_NO_LINE_START = "*、。，．！？：；」』）》〉】”’ー々っゃゅょッャュョ)]!?.,:;"
_NO_LINE_END = "「『（《〈【“‘(["


def break_spaceless(line: str, word: str, fits) -> list[str] | None:
    """`word` continued on `line` and as many more lines as it needs, or None when it isn't Chinese or Japanese.
    Latin words and numbers inside it stay whole, and no line starts with closing punctuation."""
    if not _spaceless(word):
        return None
    units: list[str] = []
    for ch in word:
        if units and not is_cjk(ch) and not is_cjk(units[-1][-1]):
            units[-1] += ch
        else:
            units.append(ch)
    lines: list[str] = []
    current = f"{line} " if line else ""
    placed: list[str] = []
    for unit in units:
        if current and not fits(current + unit):
            carried = ""
            while placed and len(placed) > (not line or bool(lines)) and (
                    (carried or unit)[0] in _NO_LINE_START or placed[-1][-1] in _NO_LINE_END):
                last = placed.pop()
                current = current[:-len(last)]
                carried = last + carried
            lines.append(current.rstrip())
            current = carried
            placed = [carried] if carried else []
        current += unit
        placed.append(unit)
    return [*lines, current]


@lru_cache(maxsize=8192)
def is_arabic(ch: str) -> bool:
    return _in(ch, _ARABIC_RANGES)


def needs_complex_shaping(text: str) -> bool:
    """Letters that must be rendered as a run: Arabic joining/RTL, CJK, or Thai combining marks."""
    return any(_in(ch, _ARABIC_RANGES) or _in(ch, _CJK_RANGES) or _in(ch, _THAI_RANGES) for ch in text)


@lru_cache(maxsize=8192)  # wrapping text asks this for every letter, many times over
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
    if text.isascii() or not any(is_arabic(ch) for ch in text):
        return text
    if arabic_reshaper is None or get_display is None:
        return text
    try:
        return get_display(arabic_reshaper.reshape(text), base_dir="R")
    except Exception:
        return text


def wrap_bold(text: str, wrap) -> list[str]:
    """`wrap(text)` for text with **bold**: a bold phrase cut by a line end is closed there and opened again below."""
    # Each word carries its own marks, so a line is measured with the letters it is drawn with.
    parts = text.split("**")
    for i in range(1, len(parts), 2):
        parts[i] = " ".join(f"**{word}**" for word in parts[i].split(" "))
    lines, is_open = [], False
    for line in wrap("".join(parts)):
        line = f"**{line}" if is_open else line
        is_open = line.count("**") % 2 == 1
        line = f"{line}**" if is_open else line
        lines.append(line.replace("** **", " ").replace("****", ""))
    return lines


class RichFont:
    """Two ScriptFonts as one, for text whose **bold** parts are drawn with the second."""

    def __init__(self, regular: ScriptFont, bold: ScriptFont):
        self._fonts = (regular, bold)

    def _parts(self, text: str) -> list[tuple[ScriptFont, str]]:
        return [(self._fonts[i % 2], part) for i, part in enumerate(text.split("**")) if part]

    def size(self, text: str) -> tuple[int, int]:
        sizes = [font.size(part) for font, part in self._parts(text)]
        return sum(w for w, _ in sizes), max((h for _, h in sizes), default=self.get_height())

    def render(self, text: str, antialias: bool, color, background=None) -> pygame.Surface:
        parts = self._parts(text)
        if len(parts) < 2:
            font, part = parts[0] if parts else (self._fonts[0], "")
            return font.render(part, antialias, color, background)
        if any(is_arabic(ch) for ch in text):
            # The line reads from the right, and so does a part with no letters, like the bullet and its spaces.
            parts = [(font, part if any(ch.isalnum() for ch in part) else part[::-1]) for font, part in reversed(parts)]
        inks = [(font.get_ascent(), font.render(part, antialias, color, background)) for font, part in parts]
        ascent = max(a for a, _ in inks)
        height = max(ascent - a + ink.get_height() for a, ink in inks)
        surface = pygame.Surface((sum(ink.get_width() for _, ink in inks), height), pygame.SRCALPHA)
        if background is not None:
            surface.fill(background)
        x = 0
        for a, ink in inks:
            surface.blit(ink, (x, ascent - a))
            x += ink.get_width()
        return surface

    def get_height(self) -> int:
        return self._fonts[0].get_height()


class ScriptFont:
    """A pygame.font.Font-compatible object that falls back per script instead of drawing tofu."""

    def __init__(self, name: str, px: int, *, bold: bool = False, mono: bool = False):
        self.px = px
        self.bold = bold
        self.mono = mono
        self._primary = pygame.font.Font(str(FONTS / name), px)
        self._fallbacks: dict[str, pygame.font.Font] = {}
        self._word_sizes: dict[str, tuple[int, int]] = {}

    def _font(self, kind: str) -> pygame.font.Font:
        if kind == "primary" or kind == "sans" and self.mono:
            return self._primary
        font = self._fallbacks.get(kind)
        if font is None:
            if kind == "sans":
                file = "Roboto-Bold.ttf" if self.bold else "Roboto-Regular.ttf"
            elif kind == "arabic":
                file = "IBMPlexSansArabic-Bold.ttf" if self.bold else "IBMPlexSansArabic-Regular.ttf"
            elif kind == "thai":
                file = "NotoSansThai-Bold.ttf" if self.bold else "NotoSansThai-Regular.ttf"
            else:
                file = "NotoSansCJK-Bold.otf" if self.bold else "NotoSansCJK-Regular.otf"
            # Thai stacks vowels and tone marks above its letters; slightly smaller, they fit over the shared baseline.
            px = max(1, int(self.px * 0.9)) if kind == "thai" else self.px
            font = pygame.font.Font(str(FONTS / file), px)
            self._fallbacks[kind] = font
        return font

    def _runs(self, text: str) -> list[tuple[pygame.font.Font, str]]:
        if not text:
            return []
        if text.isascii():
            return [(self._primary, text)]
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
        if len(runs) == 1 and runs[0][0] is self._primary:
            return self._primary.render(runs[0][1], antialias, color, background)
        # Every script sits on the primary face's baseline, which is what callers place text by. A fallback with a
        # taller line box only loses its empty leading above.
        ascent = self._primary.get_ascent()
        height = self._height(runs)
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
        if " " in text and any(is_arabic(ch) for ch in text):
            # Shaping is slow and letters never join across a space, so wrapping measures each word once.
            sizes = [self._word_size(word) for word in text.split(" ")]
            return sum(w for w, _ in sizes) + text.count(" ") * self._word_size(" ")[0], max(h for _, h in sizes)
        return self._size(text)

    def _word_size(self, word: str) -> tuple[int, int]:
        if word not in self._word_sizes:
            if len(self._word_sizes) > 4096:
                self._word_sizes.clear()
            self._word_sizes[word] = self._size(word)
        return self._word_sizes[word]

    def _size(self, text: str) -> tuple[int, int]:
        runs = self._runs(_visual(text))
        if not runs:
            return self._primary.size(text)
        width = sum(font.size(part)[0] for font, part in runs)
        return width, self._height(runs)

    def _height(self, runs: list[tuple[pygame.font.Font, str]]) -> int:
        ascent = self._primary.get_ascent()
        return max(self._primary.get_height(), *(ascent - font.get_ascent() + font.get_height() for font, _ in runs))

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
