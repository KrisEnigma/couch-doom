"""ENDOOM-style exit screens: 80x25 text-mode cells (code-page-437 character + VGA attribute byte)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .archive import Archives

COLS, ROWS = 80, 25
SIZE = COLS * ROWS * 2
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
        """(column, row, character, foreground RGB, background RGB) per cell; the blink bit is ignored."""
        for i in range(COLS * ROWS):
            code, attr = self.data[i * 2], self.data[i * 2 + 1]
            ch = bytes([code]).decode("cp437") if code >= 32 else " "
            yield i % COLS, i // COLS, ch, VGA[attr & 15], VGA[(attr >> 4) & 7]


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


def find_endoom(files: list[Path], iwad: Path | None = None) -> Endoom | None:
    """Only the preset's own custom screen: skips IWADs, and skips PWADs that re-ship the base game's stock screen."""
    if not files:
        return None  # no custom files: nothing of the preset's own to show, and no need to scan the IWAD
    stock: list[bytes] = []
    if iwad is not None:
        with Archives(iwad, []) as base:
            for name in LUMPS:
                for a in base.items:
                    data = a.lump(name)
                    if data and len(data) >= SIZE:
                        stock.append(data[:SIZE])
    with Archives(None, files) as arcs:
        for name in LUMPS:
            for a in arcs.items:
                data = a.lump(name)
                if data and len(data) >= SIZE:
                    screen = data[:SIZE]
                    if stock and _matches_stock(screen, stock):
                        continue
                    return Endoom(a.path.name, screen)
    return None
