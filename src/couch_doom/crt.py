"""The CRT monitor that shows a mod's ENDOOM screen: the beige kind that sat on top of a 1993 desktop PC, drawn with
pygame alone.

`monitor` draws the set. `picture` runs a flat picture through the tube: phosphor glow, scanlines,
the curve, and dark corners. `switched_on` puts the two together, with the picture's light on the plastic around the glass.
Everything is drawn at twice the size and scaled down, so curves have no steps.
`Tube` draws all of it for one screen on a worker thread.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache

import pygame

from .config import ASSET_DIR
from .endoom import Endoom

SS = 2
WORK_W = 1600  # the picture is worked out no wider than this, so a 4K screen costs little more than a 1080p one
BOW_X, BOW_Y = 0.016, 0.028  # how far the middle of each edge bows out: the sides, then the top and bottom
GLASS = (13, 15, 16)  # an unlit tube is dark grey, not black
LIGHT, DARK = (201, 198, 183), (163, 159, 143)  # the plastic, from its top to its foot

# The set's proportions, in glass widths.
SIDE, TOP = 0.112, 0.098  # from the glass to the edges of the case
FACE = 0.118  # the case under the glass
LIP = 0.082  # the narrower part below it, with the buttons
BASE = 0.072  # what shows of the swivel stand
SLOPE = 0.026  # the plastic dips towards the glass
CORNER = 0.034


def _scaled(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


def _mix(a, b, k):
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


def layout(max_w: int, max_h: int) -> tuple[tuple[int, int], pygame.Rect]:
    """The monitor's size and where its glass sits, the largest that fits."""
    k = min(max_w / (1 + 2 * SIDE), max_h / (0.75 + TOP + FACE + LIP + BASE))
    gw, gh = int(k), int(k * 0.75)
    side, top, foot = int(k * SIDE), int(k * TOP), int(k * (FACE + LIP + BASE))
    return (gw + 2 * side, gh + top + foot), pygame.Rect(side, top, gw, gh)


def _outline(rect: pygame.Rect, radius: float, bow: float = 0.0, n: int = 14) -> list[tuple[float, float]]:
    """A rounded rectangle whose sides bow outwards: the corners are pulled in, by the whole of `bow` for the glass."""
    w, h = rect.width / 2, rect.height / 2
    pts = []
    for qx, qy, start in ((1, -1, -90), (1, 1, 0), (-1, 1, 90), (-1, -1, 180)):
        cx, cy = qx * (w - radius), qy * (h - radius)
        for i in range(n + 1):
            a = math.radians(start + 90 * i / n)
            pts.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
    full = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):  # long sides need points along them to bend
        steps = max(1, int(math.hypot(x1 - x0, y1 - y0) / (w * 0.06)))
        full += [(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps) for i in range(steps)]
    kx, ky = BOW_X * bow, BOW_Y * bow
    return [(rect.centerx + x * (1 - kx * (y / h) ** 2), rect.centery + y * (1 - ky * (x / w) ** 2)) for x, y in full]


def _shape(size, points, blur: int = 0) -> pygame.Surface:
    mask = pygame.Surface(size, pygame.SRCALPHA)
    mask.fill((255, 255, 255, 0))
    pygame.draw.polygon(mask, (255, 255, 255, 255), points)
    return pygame.transform.gaussian_blur(mask, blur) if blur else mask


def _down(surf: pygame.Surface) -> pygame.Surface:
    return pygame.transform.smoothscale(surf, (surf.get_width() // SS, surf.get_height() // SS))


def _vertical(size, stops) -> pygame.Surface:
    strip = pygame.Surface((1, 64), pygame.SRCALPHA)
    for y in range(64):
        t = y / 63
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t <= t1:
                strip.set_at((0, y), _mix(c0, c1, (t - t0) / (t1 - t0)))
                break
    return pygame.transform.smoothscale(strip, size)


@lru_cache(maxsize=1)
def _grain() -> pygame.Surface:
    rnd = random.Random(1993)
    tile = pygame.Surface((96, 96))
    for y in range(96):
        for x in range(96):
            v = rnd.randrange(9)
            tile.set_at((x, y), (v, v, v))
    return tile


@lru_cache(maxsize=1)
def _glass_mask(gw: int, gh: int) -> pygame.Surface:
    rect = pygame.Rect(0, 0, gw * SS, gh * SS)
    return _down(_shape(rect.size, _outline(rect, gw * SS * CORNER, 1)))


@lru_cache(maxsize=2)
def wordmark(height: int) -> pygame.Surface:
    """The maker's badge. Fonts aren't safe to share between threads, so `Tube` has this ready before it draws."""
    font = pygame.font.Font(str(ASSET_DIR / "fonts" / "Oxanium-ExtraBold.ttf"), height)
    return font.render("CouchDoom", True, _scaled(DARK, 0.52))


def _mark_height(glass: pygame.Rect) -> int:
    return max(6, int(glass.width * SS * 0.027))


def _panel(surf: pygame.Surface, rect: pygame.Rect, radius: float, stops) -> None:
    fill = _vertical(rect.size, [(t, (*c, 255)) for t, c in stops])
    fill.blit(_shape(rect.size, _outline(pygame.Rect((0, 0), rect.size), radius)), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surf.blit(fill, rect)


def _shadow(surf: pygame.Surface, rect: pygame.Rect, blur: int, strength: int) -> None:
    """A soft shadow, only over what is already drawn."""
    small = pygame.Surface((surf.get_width() // 4, surf.get_height() // 4))
    small.fill((255, 255, 255))
    v = 255 - strength
    pygame.draw.rect(small, (v, v, v), (rect.x // 4, rect.y // 4, rect.width // 4, max(1, rect.height // 4)))
    small = pygame.transform.gaussian_blur(small, max(1, blur // 4))
    surf.blit(pygame.transform.smoothscale(small, surf.get_size()), (0, 0), special_flags=pygame.BLEND_RGB_MULT)


@lru_cache(maxsize=1)
def monitor(max_w: int, max_h: int) -> pygame.Surface:
    (w, h), glass = layout(max_w, max_h)
    w, h = w * SS, h * SS
    g = pygame.Rect(*(v * SS for v in glass))
    u = g.width
    t = max(2, int(u * 0.0028))
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    face = pygame.Rect(0, 0, w, g.bottom + int(u * FACE))
    lip = pygame.Rect(0, face.bottom - 4 * t, int(w * 0.80), int(u * LIP) + 4 * t)
    lip.centerx = w // 2

    # The swivel stand: a short neck on a wide disc.
    disc = pygame.Rect(0, 0, int(u * 0.78), int(u * 0.125))
    disc.midbottom = (w // 2, h - t)
    rim = [(disc.centerx + disc.width / 2 * math.cos(math.radians(i * 3)), disc.centery + disc.height / 2 * math.sin(math.radians(i * 3))) for i in range(120)]
    edge = [(x, y + (t if y > disc.centery else 0)) for x, y in rim]
    pygame.draw.polygon(surf, (*_scaled(DARK, 0.42), 255), edge)
    top = _vertical((w, h), [(0, (*_scaled(DARK, 0.6), 255)), (lip.bottom / h, (*_scaled(DARK, 0.55), 255)), (1, (*_scaled(LIGHT, 0.86), 255))])
    top.blit(_shape((w, h), [(x, y - 2 * t) for x, y in rim]), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surf.blit(top, (0, 0))
    neck = pygame.Rect(0, lip.bottom - int(u * 0.03), int(u * 0.44), int(u * 0.058))
    neck.centerx = w // 2
    _panel(surf, neck, neck.height * 0.45, [(0, _scaled(DARK, 0.4)), (0.6, _scaled(DARK, 0.5)), (1, _scaled(DARK, 0.72))])

    # The narrower foot of the case, with its buttons along the front.
    _panel(surf, lip, u * 0.012, [(0, _scaled(DARK, 0.8)), (0.5, _scaled(DARK, 0.7)), (1, _scaled(DARK, 0.45))])
    _panel(surf, lip.inflate(-2 * t, -2 * t), u * 0.010, [(0, DARK), (0.7, _scaled(DARK, 0.94)), (1, _scaled(DARK, 0.8))])

    # The front: one piece of plastic with rounded corners, lit from above.
    _shadow(surf, pygame.Rect(lip.x, face.bottom - 2 * t, lip.width, int(u * 0.012)), int(u * 0.014), 120)
    r = u * 0.034
    _panel(surf, face, r, [(0, (240, 238, 226)), (0.06, LIGHT), (0.9, _scaled(DARK, 0.92)), (1, _scaled(DARK, 0.55))])
    skin = _vertical(face.size, [(0, (*_scaled(LIGHT, 1.06), 255)), (0.1, (*LIGHT, 255)), (1, (*_mix(LIGHT, DARK, 0.75), 255))])
    for y in range(0, face.height, 96):
        for x in range(0, w, 96):
            skin.blit(_grain(), (x, y), special_flags=pygame.BLEND_RGB_ADD)
    skin.blit(_shape(face.size, _outline(face.inflate(-2 * t, -2 * t), r - t)), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surf.blit(skin, face)

    # It dips a little around the glass: each side is shaded by the way it faces.
    slope = int(u * SLOPE)
    crease = _outline(g.inflate(2 * slope + 2 * t, 2 * slope + 2 * t), u * CORNER + slope * 0.4, 0.3)
    pygame.draw.polygon(surf, (*_scaled(LIGHT, 1.12), 255), crease)
    outer = _outline(g.inflate(2 * slope, 2 * slope), u * CORNER + slope * 0.4, 0.3)
    inner = _outline(g, u * CORNER, 1)
    count = min(len(outer), len(inner))
    for i in range(count):
        j = (i + 1) % count
        a, b, c, d = outer[i], outer[j], inner[j], inner[i]
        dx, dy = b[0] - a[0], b[1] - a[1]
        facing = dx / (math.hypot(dx, dy) or 1)  # 1 along the top (faces down), -1 along the bottom (faces up)
        k = 0.80 - 0.24 * facing
        for n in range(12):
            p, q = n / 12, (n + 1) / 12
            quad = [(a[0] + (d[0] - a[0]) * p, a[1] + (d[1] - a[1]) * p), (b[0] + (c[0] - b[0]) * p, b[1] + (c[1] - b[1]) * p),
                    (b[0] + (c[0] - b[0]) * q, b[1] + (c[1] - b[1]) * q), (a[0] + (d[0] - a[0]) * q, a[1] + (d[1] - a[1]) * q)]
            color = (*_scaled(_mix(LIGHT, DARK, 0.4), k * (1 - 0.22 * p)), 255)
            pygame.draw.polygon(surf, color, quad)
            pygame.draw.aalines(surf, color, True, quad)

    # The tube, in its black gasket.
    pygame.draw.polygon(surf, (16, 16, 17, 255), _outline(g.inflate(4 * t, 4 * t), u * CORNER + 2 * t, 1))
    tube = _vertical(g.size, [(0, (7, 8, 9, 255)), (0.3, (*GLASS, 255)), (1, (*_scaled(GLASS, 1.25), 255))])
    tube.blit(_shape(g.size, [(x - g.x, y - g.y) for x, y in inner]), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surf.blit(tube, g)

    name = wordmark(_mark_height(glass))
    surf.blit(name, name.get_rect(midleft=(g.x, (g.bottom + slope + face.bottom) // 2)))

    # Picture controls and the power button: keys of the same plastic, seen by their seams.
    cy = (face.bottom + lip.bottom) // 2 + t
    seam = max(2, int(u * 0.003))

    def key(rect: pygame.Rect) -> None:
        _panel(surf, rect.inflate(2 * seam, 2 * seam), u * 0.005, [(0, _scaled(DARK, 0.36)), (1, _scaled(DARK, 0.55))])
        _panel(surf, rect, u * 0.004, [(0, _scaled(LIGHT, 1.04)), (0.3, _scaled(DARK, 1.04)), (1, _scaled(DARK, 0.88))])

    for x, count in ((0.30, 2), (0.47, 3)):
        for n in range(count):
            key(pygame.Rect(g.x + int(u * x) + n * int(u * 0.052), cy - int(u * 0.008), int(u * 0.048), int(u * 0.016)))
    power = pygame.Rect(0, 0, int(u * 0.052), int(u * 0.036))
    power.center = (g.x + int(u * 0.86), cy)
    key(power)
    out = _down(surf)
    _power_light(out, glass, False)
    return out


def _power_light(surf: pygame.Surface, glass: pygame.Rect, on: bool) -> None:
    """The power light, green while the set is on."""
    u = glass.width
    x = glass.x + int(u * 0.80)
    cy = glass.bottom + int(u * (FACE + LIP / 2))
    r = max(2, round(u * 0.0052))
    if on:
        halo = pygame.Surface((r * 12, r * 12))
        pygame.draw.circle(halo, (18, 92, 40), (r * 6, r * 6), int(r * 2.4))
        halo = pygame.transform.gaussian_blur(halo, r * 2)
        surf.blit(halo, (x - r * 6, cy - r * 6), special_flags=pygame.BLEND_RGB_ADD)
    dot = pygame.Surface((r * 8, r * 8), pygame.SRCALPHA)
    pygame.draw.circle(dot, (120, 255, 150, 255) if on else (46, 60, 44, 255), (r * 4, r * 4), r * 3)
    pygame.draw.circle(dot, (226, 255, 232, 255) if on else (58, 74, 62, 255), (int(r * 3.2), int(r * 3.0)), r)
    dot = pygame.transform.smoothscale(dot, (r * 3, r * 3))
    surf.blit(dot, dot.get_rect(center=(x, cy)))


def _strips(count: int, length: int, bow: float) -> list[tuple[int, int, int]]:
    """(first, how many, new length) for neighbouring lines that shrink by the same amount. Taking them together gives
    the same picture as one at a time in a fraction of the calls."""
    lengths = [round(length * (1 - bow * (2 * i / (count - 1) - 1) ** 2)) for i in range(count)]
    strips = []
    first = 0
    for i in range(1, count + 1):
        if i == count or lengths[i] != lengths[first]:
            strips.append((first, i - first, lengths[first]))
            first = i
    return strips


def _curve(src: pygame.Surface, size: tuple[int, int]) -> pygame.Surface:
    """The picture at this size with its corners pinched in: columns first, then rows."""
    scale = pygame.transform.smoothscale
    w, h = src.get_size()
    mid = pygame.Surface((w, h))
    for x, n, dh in _strips(w, h, BOW_Y):
        mid.blit(scale(src.subsurface((x, 0, n, h)), (n, dh)), (x, (h - dh) // 2))
    w, h = size
    mid = scale(mid, (w * 2, h))  # rows keep twice the dots, so an odd shift isn't a step
    out = pygame.Surface((w * 2, h))
    for y, n, dw in _strips(h, w * 2, BOW_X):
        out.blit(scale(mid.subsurface((0, y, w * 2, n)), (dw, n)), (w - dw // 2, y))
    return scale(out, size)


def _gray(surf, v):
    surf.fill((v, v, v), special_flags=pygame.BLEND_RGB_MULT)
    return surf


@lru_cache(maxsize=1)
def _tube_light(w: int, h: int) -> tuple[pygame.Surface, pygame.Surface]:
    """Multiplied over the picture: darker towards the corners. Added: the room's light on the glass."""
    n = 128
    rnd = random.Random(1993)
    shade, glare = pygame.Surface((n, n)), pygame.Surface((n, n))
    for y in range(n):
        for x in range(n):
            nx, ny = 2 * x / (n - 1) - 1, 2 * y / (n - 1) - 1
            v = int(255 * max(0.0, 1 - 0.34 * ((nx * nx + ny * ny) / 2) ** 1.7))
            shade.set_at((x, y), (v, v, v))
            sheen = 20 * math.exp(-((nx + 0.42) * 1.5) ** 2 - ((ny + 0.86 + 0.16 * nx * nx) * 4.2) ** 2)
            dither = rnd.random()  # so few levels would show as steps
            glare.set_at((x, y), (int(sheen * 0.92 + dither), int(sheen * 0.97 + dither), int(sheen + dither)))
    return pygame.transform.smoothscale(shade, (w, h)), pygame.transform.smoothscale(glare, (w, h))


def picture(flat: pygame.Surface, size: tuple[int, int]) -> pygame.Surface:
    """The flat picture as it looks on a glass of this size, transparent outside the glass."""
    gw, gh = size
    w = min(gw * SS, max(gw, WORK_W))
    h = w * gh // gw
    raster = pygame.Rect(0, 0, int(w * 0.965), int(h * 0.955))
    raster.center = (w // 2, h // 2)
    sharp = pygame.transform.scale(flat, (flat.get_width() * 3, flat.get_height() * 3))  # crisp dots, soft edges
    lit = pygame.Surface((w, h))
    lit.blit(pygame.transform.smoothscale(sharp, raster.size), raster)

    # Scanlines go on before the bulge so they bend with it. They dim, and the glow below fills them where it's bright.
    pitch = max(2 * SS, round(h / 200))
    line = pygame.Surface((1, pitch))
    for y in range(pitch):
        v = int(255 * (0.80 + 0.20 * math.cos(2 * math.pi * y / pitch)))
        line.set_at((0, y), (v, v, v))
    lines = pygame.Surface((w, h))
    row = pygame.transform.scale(line, (w, pitch))
    for y in range(0, h, pitch):
        lines.blit(row, (0, y))
    dim = lit.copy()
    dim.blit(lines, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    curved = _curve(dim, size)

    small = pygame.transform.smoothscale(curved, (gw // 4, gh // 4))
    near = pygame.transform.smoothscale(pygame.transform.gaussian_blur(small, 1), size)
    wide = pygame.transform.smoothscale(pygame.transform.gaussian_blur(small, max(4, gw // 60)), size)
    curved.blit(_gray(near, 46), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    curved.blit(_gray(wide, 56), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    shade, glare = _tube_light(gw, gh)
    curved.blit(shade, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    curved.fill(tuple(v // 2 for v in GLASS), special_flags=pygame.BLEND_RGB_ADD)
    curved.blit(glare, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    out = pygame.Surface(size, pygame.SRCALPHA)
    out.blit(curved, (0, 0))
    out.blit(_glass_mask(gw, gh), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return out


@lru_cache(maxsize=1)
def _bezel_mask(max_w: int, max_h: int) -> pygame.Surface:
    """Where the plastic catches the picture: strongest beside the glass, gone where the slope ends."""
    (w, h), g = layout(max_w, max_h)
    mask = pygame.Surface((w * SS, h * SS))
    big = pygame.Rect(*(v * SS for v in g))
    slope = big.width * SLOPE
    for n in range(12, 0, -1):
        k = n / 12
        d = int(slope * k)
        v = int(120 * (1 - k) ** 1.5)
        pygame.draw.polygon(mask, (v, v, v), _outline(big.inflate(2 * d, 2 * d), big.width * CORNER + d * 0.4, 1 - 0.7 * k))
    pygame.draw.polygon(mask, (0, 0, 0), _outline(big, big.width * CORNER, 1))
    return _down(mask)


def switched_on(max_w: int, max_h: int, lit: pygame.Surface | None) -> pygame.Surface:
    """The set with this picture on its glass, or powered but still dark without one."""
    out = monitor(max_w, max_h).copy()
    (w, h), g = layout(max_w, max_h)
    if lit is None:
        _power_light(out, g, True)
        return out
    flat = pygame.Surface(g.size)
    flat.blit(lit, (0, 0))
    mirror = pygame.Surface((w, h))
    flip = pygame.transform.flip
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            mirror.blit(flip(flat, dx != 0, dy != 0), (g.x + dx * g.width, g.y + dy * g.height))
    small = pygame.transform.smoothscale(mirror, (w // 3, h // 3))
    mirror = pygame.transform.smoothscale(pygame.transform.gaussian_blur(small, max(2, w // 240)), (w, h))
    mirror.blit(_bezel_mask(max_w, max_h), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    out.blit(mirror, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    out.blit(lit, g)
    _power_light(out, g, True)
    return out


def spark(width: int) -> pygame.Surface:
    """The bright line a tube opens from."""
    h = max(12, width // 14)
    line = pygame.Surface((width, h), pygame.SRCALPHA)
    line.fill((214, 230, 255, 0))
    core = pygame.Rect(0, 0, int(width * 0.94), max(2, h // 9))
    core.center = (width // 2, h // 2)
    glow = line.copy()
    pygame.draw.rect(glow, (214, 230, 255, 255), core.inflate(0, h // 6))
    line.blit(pygame.transform.gaussian_blur(glow, max(2, h // 8)), (0, 0))
    pygame.draw.rect(line, (255, 255, 255, 255), core, border_radius=core.height // 2)
    return line


class Tube:
    """One ENDOOM screen on its monitor. `render` runs on a worker thread and fills these in as each is ready."""

    def __init__(self, endoom: Endoom, room: tuple[int, int]) -> None:
        self.endoom = endoom
        self.room = room
        self.size, self.glass = layout(*room)
        wordmark(_mark_height(self.glass))
        self.dark: pygame.Surface | None = None  # powered, nothing on the glass yet
        self.spark: pygame.Surface | None = None
        self.lit: pygame.Surface | None = None  # the glass alone
        self.shown: list[pygame.Surface] = []  # the whole set; a second one when characters blink

    def render(self) -> None:
        self.dark = switched_on(*self.room, None)
        self.spark = spark(self.glass.width)
        lit = picture(self.endoom.picture(), self.glass.size)
        shown = [switched_on(*self.room, lit)]
        if self.endoom.blinks():
            shown.append(switched_on(*self.room, picture(self.endoom.picture(blink_off=True), self.glass.size)))
        self.lit = lit
        self.shown = shown
