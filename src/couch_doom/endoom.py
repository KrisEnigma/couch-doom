"""ENDOOM-style exit screens: 80x25 text-mode cells (code-page-437 character + VGA attribute byte)."""
from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pygame

from .archive import Archives
from .config import ASSET_DIR

COLS, ROWS = 80, 25
SIZE = COLS * ROWS * 2
CELL_W, CELL_H = 8, 16
BLANK = (0, 32, 255)  # characters without any dots
SHADES = {0xB0: 0.25, 0xB1: 0.5, 0xB2: 0.75}  # how much of the cell is lit
LUMPS = ["ENDOOM", "ENDTEXT", "ENDSTRF"]  # Doom/Boom ports, Heretic/Hexen, Strife
VGA = [
    (0, 0, 0), (0, 0, 170), (0, 170, 0), (0, 170, 170), (170, 0, 0), (170, 0, 170), (170, 85, 0), (170, 170, 170),
    (85, 85, 85), (85, 85, 255), (85, 255, 85), (85, 255, 255), (255, 85, 85), (255, 85, 255), (255, 255, 85), (255, 255, 255),
]


@dataclass
class Endoom:
    source: str
    data: bytes

    def cells(self):
        """(column, row, character code, foreground RGB, background RGB, blinking) per cell."""
        for i in range(COLS * ROWS):
            code, attr = self.data[i * 2], self.data[i * 2 + 1]
            yield i % COLS, i // COLS, code, VGA[attr & 15], VGA[(attr >> 4) & 7], bool(attr & 128)

    def blinks(self) -> bool:
        return any(blink and code not in BLANK and fg != bg for _, _, code, fg, bg, blink in self.cells())

    def picture(self, blink_off: bool = False) -> pygame.Surface:
        """The screen in its own 640x400 dots, with the blinking characters shown or hidden."""
        surf = pygame.Surface((COLS * CELL_W, ROWS * CELL_H))
        glyphs: dict[tuple, pygame.Surface] = {}
        for col, row, code, fg, bg, blink in self.cells():
            if blink and blink_off:
                code = 0
            key = (code, fg, bg)
            if key not in glyphs:
                glyphs[key] = _glyph(*key)
            surf.blit(glyphs[key], (col * CELL_W, row * CELL_H))
        return surf


@lru_cache(maxsize=1)
def _dos_font() -> bytes:
    """Unscii-16 in code page 437 order: 16 bytes a character, a bit per dot."""
    return (ASSET_DIR / "fonts" / "unscii-16-cp437.bin").read_bytes()


def _glyph(code: int, fg: tuple[int, int, int], bg: tuple[int, int, int]) -> pygame.Surface:
    cell = pygame.Surface((CELL_W, CELL_H))
    if code in SHADES:  # an even tone: their dots are too fine for the glass and turn into a weave
        cell.fill(tuple(round(b + (f - b) * SHADES[code]) for f, b in zip(fg, bg, strict=True)))
        return cell
    cell.fill(bg)
    for y, bits in enumerate(_dos_font()[code * CELL_H:(code + 1) * CELL_H]):
        for x in range(CELL_W):
            if bits >> (7 - x) & 1:
                cell.set_at((x, y), fg)
    return cell


_STOCK_DIFF_THRESHOLD = int(SIZE * 0.02)  # ignore IWAD copies even if trivially re-saved


def _matches_stock(data: bytes, stock: list[bytes]) -> bool:
    for ref in stock:
        if data == ref:
            return True
        diff = 0
        for a, b in zip(data, ref):
            if a != b:
                diff += 1
                if diff >= _STOCK_DIFF_THRESHOLD:
                    break
        if diff < _STOCK_DIFF_THRESHOLD:
            return True
    return False


# The screens that games ship with, by `_words`. A mod can carry another game's: a Doom II map set with Ultimate Doom's.
STOCK_WORDS = {
    "2e83047b86d035d4",  # Doom II
    "c012f3470c18f10e",  # TNT: Evilution
    "26ec7bdaf3eaacef",  # The Plutonia Experiment
    "2fb772eb4a37bdeb",  # Heretic
    "1df6d2b6fd68e39d",  # Strife
    "7d3a8f9c290d8d5a", "8980a9ae4b35d539",  # Freedoom
}
DOOM_OPENING = "doomahellish3dgamebyidsoftware"  # every edition of the first game
STOCK_IWADS = {"doom.wad", "doomu.wad", "doom1.wad", "doom2.wad", "doom2f.wad", "tnt.wad", "plutonia.wad", "heretic.wad",
               "heretic1.wad", "strife0.wad", "strife1.wad", "freedoom1.wad", "freedoom2.wad", "freedm.wad"}


def _words(data: bytes) -> str:
    """The screen's letters and digits alone, so new colours or spacing don't disguise a copy."""
    return "".join(chr(c) for c in data[:SIZE:2] if c < 128 and chr(c).isalnum()).lower()


def _is_a_games(data: bytes) -> bool:
    words = _words(data)
    return words.startswith(DOOM_OPENING) or hashlib.sha1(words.encode()).hexdigest()[:16] in STOCK_WORDS


def _screens(archives: Archives) -> Iterator[tuple[str, bytes]]:
    for name in LUMPS:
        for a in archives.items:
            data = a.lump(name)
            if data and len(data) >= SIZE:
                yield a.path.name, data[:SIZE]


def find_endoom(files: list[Path], iwad: Path | None = None) -> Endoom | None:
    """The preset's own screen: a mod's, or the game's when it's played without any files. A mod that only carries a
    copy of some game's screen has none of its own."""
    if not files:
        if iwad is None:
            return None
        with Archives(iwad, []) as base:
            for source, data in _screens(base):
                if iwad.name.lower() in STOCK_IWADS or not _is_a_games(data):
                    return Endoom(source, data)
        return None
    stock: list[bytes] = []
    if iwad is not None:
        with Archives(iwad, []) as base:
            stock = [data for _, data in _screens(base)]
    with Archives(None, files) as arcs:
        for source, data in _screens(arcs):
            if not _is_a_games(data) and not _matches_stock(data, stock):
                return Endoom(source, data)
    return None
