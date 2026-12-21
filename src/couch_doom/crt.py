"""Lightweight curved CRT / scanline / phosphor glow filter for the ENDOOM viewer.

Pure Python + Pygame (zero NumPy dependency): applies subtle phosphor bloom,
two-pass separable barrel curvature via SDL smoothscale, VGA-style scanlines,
radial vignette, and a soft top-left glass reflection. Intended to be run once
when rendering a cached ENDOOM surface so per-frame display cost is zero.
"""
from __future__ import annotations

import math
from functools import lru_cache

import pygame

DEFAULT_CURVATURE = 0.12
_WARP_STRIPS = 64
_LIGHT_GRID = (64, 48)


@lru_cache(maxsize=8)
def _overlay_surfaces(width: int, height: int) -> tuple[pygame.Surface, pygame.Surface]:
    """Cached (multiply_shade, additive_glare) overlays for a given CRT output size.

    `multiply_shade` combines radial CRT vignette and horizontal scanlines.
    `additive_glare` adds a subtle curved-glass reflection in the upper-left.
    """
    gw, gh = _LIGHT_GRID
    vig_small = pygame.Surface((gw, gh))
    glare_small = pygame.Surface((gw, gh))
    inv_gw = 2.0 / max(1, gw - 1)
    inv_gh = 2.0 / max(1, gh - 1)
    for y in range(gh):
        ny = y * inv_gh - 1.0
        ny2 = ny * ny
        gy = (ny + 0.65) * 2.1
        gy2 = gy * gy
        for x in range(gw):
            nx = x * inv_gw - 1.0
            r2 = nx * nx + ny2
            vig = max(0.42, min(1.0, 1.0 - 0.32 * (r2 ** 1.3)))
            v = round(255 * vig)
            vig_small.set_at((x, y), (v, v, v))

            gx = (nx + 0.55) * 1.4
            glare = math.exp(-(gx * gx + gy2) * 2.6) * 22.0
            g = max(0, min(255, round(glare)))
            glare_small.set_at((x, y), (g, g, g))

    shade = pygame.transform.smoothscale(vig_small, (width, height))
    glare = pygame.transform.smoothscale(glare_small, (width, height))

    # Crisp VGA-style scanlines (scaled gently with height so 1080p/4K stay clean).
    pitch = max(2, round(height / 200))
    scan = pygame.Surface((width, height))
    scan.fill((255, 255, 255))
    dark_row = (192, 192, 192)
    for y in range(0, height, pitch):
        pygame.draw.line(scan, dark_row, (0, y), (width - 1, y))
    shade.blit(scan, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    return shade, glare


def _add_phosphor_bloom(src: pygame.Surface, strength: int = 62) -> pygame.Surface:
    """Soft phosphor halo around bright VGA text and ANSI blocks."""
    w, h = src.get_size()
    out = pygame.Surface((w, h))
    out.blit(src, (0, 0))
    if w < 8 or h < 8 or strength <= 0:
        return out
    small = pygame.transform.smoothscale(out, (max(4, w // 4), max(4, h // 4)))
    if hasattr(pygame.transform, "gaussian_blur"):
        small = pygame.transform.gaussian_blur(small, max(2, min(6, w // 160)))
    else:
        small = pygame.transform.smoothscale(small, (max(4, w // 8), max(4, h // 8)))
    glow = pygame.transform.smoothscale(small, (w, h))
    k = max(0, min(255, strength))
    glow.fill((k, k, k), special_flags=pygame.BLEND_RGB_MULT)
    out.blit(glow, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return out


def _barrel_warp(src: pygame.Surface, curvature: float) -> pygame.Surface:
    """Two-pass separable barrel pinch producing authentic curved CRT edges."""
    w, h = src.get_size()
    if curvature <= 1e-4 or w < 8 or h < 8:
        out = pygame.Surface((w, h), pygame.SRCALPHA)
        out.blit(src, (0, 0))
        return out

    # Pass 1: horizontal pinch per horizontal band (curves left & right edges inward).
    strips_y = min(h, _WARP_STRIPS)
    mid = pygame.Surface((w, h), pygame.SRCALPHA)
    for i in range(strips_y):
        y0 = (i * h) // strips_y
        y1 = ((i + 1) * h) // strips_y
        sh = y1 - y0
        if sh <= 0:
            continue
        ny = ((y0 + y1) / h) - 1.0
        scale_x = 1.0 / (1.0 + curvature * ny * ny)
        dw = max(1, round(w * scale_x))
        dx = (w - dw) // 2
        band = src.subsurface(pygame.Rect(0, y0, w, sh))
        scaled = pygame.transform.smoothscale(band, (dw, sh)) if dw != w else band
        mid.blit(scaled, (dx, y0))

    # Pass 2: vertical pinch per vertical band (curves top & bottom edges inward).
    strips_x = min(w, _WARP_STRIPS)
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    for i in range(strips_x):
        x0 = (i * w) // strips_x
        x1 = ((i + 1) * w) // strips_x
        sw = x1 - x0
        if sw <= 0:
            continue
        nx = ((x0 + x1) / w) - 1.0
        scale_y = 1.0 / (1.0 + curvature * nx * nx)
        dh = max(1, round(h * scale_y))
        dy = (h - dh) // 2
        col = mid.subsurface(pygame.Rect(x0, 0, sw, h))
        scaled = pygame.transform.smoothscale(col, (sw, dh)) if dh != h else col
        out.blit(scaled, (x0, dy))

    return out


def apply_crt(
    src: pygame.Surface,
    *,
    curvature: float = DEFAULT_CURVATURE,
    bloom_strength: int = 62,
) -> pygame.Surface:
    """Return a new SRCALPHA surface with CRT phosphor bloom, scanlines, vignette, glare, and curvature."""
    w, h = src.get_size()
    if w <= 0 or h <= 0:
        return pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)

    lit = _add_phosphor_bloom(src, strength=bloom_strength)
    shade, glare = _overlay_surfaces(w, h)
    lit.blit(shade, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    lit.blit(glare, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return _barrel_warp(lit, curvature)
