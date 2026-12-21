"""Authentic id Software f_wipe.c 160-column Doom screen-melt transition.

Pure Python + Pygame (works on both software pygame.Surface and GPU canvas.Canvas
with zero numpy dependency): each frame blits 160 vertical column strips of the
captured source frame shifted downward along a staggered random-walk curve, with
a subtle darkened trailing edge just above the melting lip.
"""
from __future__ import annotations

import random

import pygame

DEFAULT_COLUMNS = 160
MAX_DELAY_FRACTION = 0.34
MELT_EXPONENT = 1.75
EDGE_SHADE = 0.55


def build_column_delays(n_cols: int = DEFAULT_COLUMNS, seed: int | None = None) -> list[float]:
    """Generate id Software f_wipe.c random-walk start delays normalized to [0, MAX_DELAY_FRACTION]."""
    cols = max(1, int(n_cols))
    rng = random.Random(seed)
    delays = [0] * cols
    delays[0] = -rng.randint(0, 15)
    for i in range(1, cols):
        delays[i] = max(-15, min(0, delays[i - 1] + rng.randint(-1, 1)))
    lo = min(delays)
    span = max(1, max(delays) - lo)
    return [(d - lo) / span * MAX_DELAY_FRACTION for d in delays]


def build_column_spans(width: int, n_cols: int = DEFAULT_COLUMNS) -> list[tuple[int, int]]:
    """Partition [0, width) into `n_cols` contiguous (x, col_width) strips with no gaps."""
    w = max(1, int(width))
    cols = max(1, min(w, int(n_cols)))
    spans: list[tuple[int, int]] = []
    for i in range(cols):
        x0 = (i * w) // cols
        x1 = ((i + 1) * w) // cols
        if x1 > x0:
            spans.append((x0, x1 - x0))
    return spans


class DoomMelt:
    """160-column Doom screen-melt transition renderer."""

    def __init__(
        self,
        width: int,
        height: int,
        *,
        n_cols: int = DEFAULT_COLUMNS,
        seed: int | None = None,
        edge_shade: float = EDGE_SHADE,
    ) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.spans = build_column_spans(self.width, n_cols)
        self.n_cols = len(self.spans)
        self.delays = build_column_delays(self.n_cols, seed=seed)
        # Scale overshoot and trailing shadow edge proportionally with resolution (48px & 14px at 4K).
        self._overshoot = max(4, round(self.height * 48 / 2160))
        self._edge_height = max(2, round(self.height * 14 / 2160))
        shade = max(0, min(255, round(255 * float(edge_shade))))
        self._edge_color = (shade, shade, shade)
        self._active_span = 1.0 - MAX_DELAY_FRACTION

    def column_offsets(self, progress: float) -> list[int]:
        """Return the downward pixel shift for each column at `progress` in [0.0, 1.0]."""
        p = max(0.0, min(1.0, float(progress)))
        if p <= 0.0:
            return [0] * self.n_cols
        travel = self.height + self._overshoot
        if p >= 1.0:
            return [travel] * self.n_cols
        inv_span = 1.0 / self._active_span
        offsets: list[int] = []
        for delay in self.delays:
            col_p = (p - delay) * inv_span
            if col_p <= 0.0:
                offsets.append(0)
            elif col_p >= 1.0:
                offsets.append(travel)
            else:
                offsets.append(round((col_p ** MELT_EXPONENT) * travel))
        return offsets

    def render(
        self,
        target,
        src: pygame.Surface,
        dst: pygame.Surface,
        progress: float,
    ) -> bool:
        """Draw one melt frame onto `target` (pygame.Surface or canvas.Canvas).

        Returns True once the melt has completely revealed `dst`.
        """
        p = max(0.0, min(1.0, float(progress)))
        target.blit(dst, (0, 0))
        if p <= 0.0:
            target.blit(src, (0, 0))
            return False
        if p >= 1.0:
            return True

        h = self.height
        edge_h = self._edge_height
        edge_color = self._edge_color
        offsets = self.column_offsets(p)
        all_done = True

        for (x, col_w), y_off in zip(self.spans, offsets):
            if y_off < h:
                all_done = False
                visible_h = h - y_off
                target.blit(src, (x, y_off), pygame.Rect(x, 0, col_w, visible_h))
            if y_off > 0:
                top = max(0, y_off - edge_h)
                bot = min(h, y_off)
                if bot > top:
                    target.fill(
                        edge_color,
                        pygame.Rect(x, top, col_w, bot - top),
                        special_flags=pygame.BLEND_MULT,
                    )

        return all_done
