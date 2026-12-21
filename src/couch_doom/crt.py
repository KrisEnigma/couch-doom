"""Retro CRT monitor housing + artifact-free subtle curved glass / scanline filter for ENDOOM.

Pure Python + Pygame (zero NumPy dependency):
- Subtle phosphor bloom (keeps half-block ANSI art and text crisp).
- Seamless 1-pixel row/column separable barrel warp (zero strip stair-stepping).
- Post-warp VGA scanlines, radial vignette, and soft glass glare (zero moiré).
- Molded dark retro CRT monitor bezel with recessed inner well and green power LED.
Intended to run once per cached ENDOOM surface so per-frame display cost is zero.
"""
from __future__ import annotations

import math
from functools import lru_cache

import pygame

DEFAULT_CURVATURE = 0.038
_LIGHT_GRID = (64, 48)
_TUBE_BG = (6, 7, 10)


def bezel_margins(max_w: int, max_h: int) -> tuple[int, int, int]:
    """Return (side_pad, top_pad, chin_pad) in pixels for the CRT monitor housing."""
    ref = max(120, min(int(max_w), int(max_h)))
    side = max(14, round(ref * 0.055))
    top = max(14, round(ref * 0.052))
    chin = max(26, round(ref * 0.095))
    return side, top, chin


def inner_budget(max_w: int, max_h: int) -> tuple[int, int]:
    """Return the maximum (width, height) available for the flat ENDOOM inside the monitor bezel."""
    side, top, chin = bezel_margins(max_w, max_h)
    overscan = max(6, round(min(max_w, max_h) * 0.018))
    avail_w = max(80, int(max_w) - 2 * (side + overscan))
    avail_h = max(50, int(max_h) - top - chin - 2 * overscan)
    return avail_w, avail_h


@lru_cache(maxsize=8)
def _overlay_surfaces(width: int, height: int) -> tuple[pygame.Surface, pygame.Surface]:
    """Cached (multiply_shade, additive_glare) overlays applied AFTER barrel warp (zero moiré)."""
    gw, gh = _LIGHT_GRID
    vig_small = pygame.Surface((gw, gh))
    glare_small = pygame.Surface((gw, gh))
    inv_gw = 2.0 / max(1, gw - 1)
    inv_gh = 2.0 / max(1, gh - 1)
    for y in range(gh):
        ny = y * inv_gh - 1.0
        ny2 = ny * ny
        gy = (ny + 0.62) * 2.1
        gy2 = gy * gy
        for x in range(gw):
            nx = x * inv_gw - 1.0
            r2 = nx * nx + ny2
            vig = max(0.64, min(1.0, 1.0 - 0.19 * (r2 ** 1.35)))
            v = round(255 * vig)
            vig_small.set_at((x, y), (v, v, v))

            gx = (nx + 0.55) * 1.45
            glare = math.exp(-(gx * gx + gy2) * 2.8) * 14.0
            g = max(0, min(255, round(glare)))
            glare_small.set_at((x, y), (g, g, g))

    shade = pygame.transform.smoothscale(vig_small, (width, height))
    glare = pygame.transform.smoothscale(glare_small, (width, height))

    # Crisp, gentle post-warp scanlines (never resampled, so zero moiré interference).
    pitch = max(2, round(height / 200))
    scan = pygame.Surface((width, height))
    scan.fill((255, 255, 255))
    dark_row = (224, 224, 224)
    for y in range(0, height, pitch):
        pygame.draw.line(scan, dark_row, (0, y), (width - 1, y))
    shade.blit(scan, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    return shade, glare


def _add_phosphor_bloom(src: pygame.Surface, strength: int = 38) -> pygame.Surface:
    """Gentle phosphor halo around bright VGA text and ANSI blocks without washing out detail."""
    w, h = src.get_size()
    out = pygame.Surface((w, h))
    out.blit(src, (0, 0))
    if w < 8 or h < 8 or strength <= 0:
        return out
    small = pygame.transform.smoothscale(out, (max(4, w // 4), max(4, h // 4)))
    if hasattr(pygame.transform, "gaussian_blur"):
        small = pygame.transform.gaussian_blur(small, max(2, min(4, w // 220)))
    else:
        small = pygame.transform.smoothscale(small, (max(4, w // 8), max(4, h // 8)))
    glow = pygame.transform.smoothscale(small, (w, h))
    k = max(0, min(255, strength))
    glow.fill((k, k, k), special_flags=pygame.BLEND_RGB_MULT)
    out.blit(glow, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return out


def _barrel_warp(src: pygame.Surface, curvature: float) -> pygame.Surface:
    """Seamless 1-pixel row/column separable barrel warp with zero strip seams.

    Pass 1 scales every single 1px horizontal row smoothly; Pass 2 scales every
    single 1px vertical column smoothly. Because strip thickness is 1px, diagonal
    and vertical ANSI strokes curve continuously without stair-step shearing.
    """
    w, h = src.get_size()
    if curvature <= 1e-4 or w < 8 or h < 8:
        out = pygame.Surface((w, h), pygame.SRCALPHA)
        out.blit(src, (0, 0))
        return out

    smoothscale = pygame.transform.smoothscale
    inv_h = 2.0 / max(1, h - 1)
    inv_w = 2.0 / max(1, w - 1)

    # Pass 1: 1px-tall horizontal pinch per row
    mid = pygame.Surface((w, h), pygame.SRCALPHA)
    for y in range(h):
        ny = y * inv_h - 1.0
        dw = max(1, round(w / (1.0 + curvature * ny * ny)))
        dx = (w - dw) // 2
        row = src.subsurface(pygame.Rect(0, y, w, 1))
        mid.blit(smoothscale(row, (dw, 1)) if dw != w else row, (dx, y))

    # Pass 2: 1px-wide vertical pinch per column
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    for x in range(w):
        nx = x * inv_w - 1.0
        dh = max(1, round(h / (1.0 + curvature * nx * nx)))
        dy = (h - dh) // 2
        col = mid.subsurface(pygame.Rect(x, 0, 1, h))
        out.blit(smoothscale(col, (1, dh)) if dh != h else col, (x, dy))

    return out


def _apply_post_warp_lighting(glass: pygame.Surface) -> pygame.Surface:
    """Apply scanlines, vignette, and glass glare AFTER barrel warp while preserving curved alpha."""
    w, h = glass.get_size()
    shade, glare = _overlay_surfaces(w, h)
    # Composite onto opaque tube bg, apply RGB lighting, then restore curved glass alpha mask.
    lit = pygame.Surface((w, h))
    lit.fill(_TUBE_BG)
    lit.blit(glass, (0, 0))
    lit.blit(shade, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    lit.blit(glare, (0, 0), special_flags=pygame.BLEND_RGB_ADD)

    # Preserve exact curved alpha silhouette by transferring alpha from `glass`.
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.blit(lit, (0, 0))
    # Multiply alpha channel only using glass's alpha (RGB=255 leaves lit RGB untouched).
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    mask.fill((255, 255, 255, 0))
    mask.blit(glass, (0, 0), special_flags=pygame.BLEND_RGBA_MAX)
    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return out


def _draw_monitor_housing(
    glass: pygame.Surface,
    side: int,
    top: int,
    chin: int,
) -> pygame.Surface:
    """Wrap the curved CRT glass inside a molded dark retro monitor bezel with power LED."""
    gw, gh = glass.get_size()
    total_w = gw + 2 * side
    total_h = gh + top + chin
    monitor = pygame.Surface((total_w, total_h), pygame.SRCALPHA)

    outer_r = max(12, round(min(total_w, total_h) * 0.036))
    inner_r = max(8, round(outer_r * 0.65))

    outer_rect = pygame.Rect(0, 0, total_w, total_h)
    pygame.draw.rect(monitor, (38, 40, 45, 255), outer_rect, border_radius=outer_r)
    pygame.draw.rect(
        monitor,
        (70, 74, 82, 255),
        outer_rect.inflate(-2, -2),
        width=max(1, side // 14),
        border_radius=max(4, outer_r - 1),
    )
    pygame.draw.rect(monitor, (18, 19, 22, 255), outer_rect, width=max(2, side // 10), border_radius=outer_r)

    bevel_pad = max(4, round(side * 0.34))
    well_rect = pygame.Rect(
        side - bevel_pad,
        top - bevel_pad,
        gw + 2 * bevel_pad,
        gh + 2 * bevel_pad,
    )
    pygame.draw.rect(monitor, (22, 24, 28, 255), well_rect, border_radius=inner_r + 3)
    pygame.draw.rect(monitor, (56, 60, 68, 200), well_rect, width=max(1, bevel_pad // 4), border_radius=inner_r + 3)

    tube_rect = pygame.Rect(side, top, gw, gh)
    pygame.draw.rect(monitor, (*_TUBE_BG, 255), tube_rect, border_radius=inner_r)
    monitor.blit(glass, (side, top))
    pygame.draw.rect(monitor, (10, 11, 14, 180), tube_rect, width=max(2, bevel_pad // 3), border_radius=inner_r)

    chin_cy = top + gh + chin // 2

    badge_w = max(36, round(total_w * 0.085))
    badge_h = max(6, round(chin * 0.24))
    badge_rect = pygame.Rect((total_w - badge_w) // 2, chin_cy - badge_h // 2, badge_w, badge_h)
    pygame.draw.rect(monitor, (26, 28, 32, 255), badge_rect, border_radius=max(2, badge_h // 2))
    pygame.draw.rect(monitor, (62, 66, 74, 220), badge_rect, width=1, border_radius=max(2, badge_h // 2))

    right_x = total_w - side - max(10, round(side * 0.45))
    btn_w = max(14, round(chin * 0.42))
    btn_h = max(8, round(chin * 0.26))
    btn_rect = pygame.Rect(right_x - btn_w, chin_cy - btn_h // 2, btn_w, btn_h)
    pygame.draw.rect(monitor, (24, 26, 30, 255), btn_rect, border_radius=max(2, btn_h // 3))
    pygame.draw.rect(monitor, (66, 70, 78, 220), btn_rect, width=1, border_radius=max(2, btn_h // 3))

    led_r = max(3, round(chin * 0.11))
    led_cx = btn_rect.left - max(12, round(chin * 0.36))
    halo_r = led_r * 3
    halo = pygame.Surface((halo_r * 2, halo_r * 2), pygame.SRCALPHA)
    pygame.draw.circle(halo, (64, 235, 115, 55), (halo_r, halo_r), halo_r)
    pygame.draw.circle(halo, (88, 248, 136, 115), (halo_r, halo_r), max(2, int(led_r * 1.8)))
    monitor.blit(halo, (led_cx - halo_r, chin_cy - halo_r))
    pygame.draw.circle(monitor, (96, 255, 145, 255), (led_cx, chin_cy), led_r)
    pygame.draw.circle(
        monitor,
        (220, 255, 230, 255),
        (led_cx - max(1, led_r // 3), chin_cy - max(1, led_r // 3)),
        max(1, led_r // 3),
    )

    pip_r = max(2, round(chin * 0.08))
    for i in range(2):
        px = led_cx - max(18, round(chin * 0.55)) - i * max(12, round(chin * 0.36))
        pygame.draw.circle(monitor, (24, 26, 30, 255), (px, chin_cy), pip_r + 1)
        pygame.draw.circle(monitor, (58, 62, 70, 220), (px, chin_cy), pip_r)

    return monitor


def apply_crt(
    src: pygame.Surface,
    *,
    curvature: float = DEFAULT_CURVATURE,
    bloom_strength: int = 38,
    frame_monitor: bool = True,
) -> pygame.Surface:
    """Return a new SRCALPHA surface with artifact-free curved CRT glass inside a retro monitor bezel."""
    w, h = src.get_size()
    if w <= 0 or h <= 0:
        return pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)

    overscan = max(4, round(min(w, h) * 0.02)) if frame_monitor else 0
    if overscan > 0:
        padded = pygame.Surface((w + 2 * overscan, h + 2 * overscan))
        padded.fill(_TUBE_BG)
        padded.blit(src, (overscan, overscan))
    else:
        padded = src

    bloomed = _add_phosphor_bloom(padded, strength=bloom_strength)
    warped = _barrel_warp(bloomed, curvature)
    glass = _apply_post_warp_lighting(warped)

    if not frame_monitor:
        return glass

    pw, ph = glass.get_size()
    side, top, chin = bezel_margins(pw, ph)
    return _draw_monitor_housing(glass, side, top, chin)
