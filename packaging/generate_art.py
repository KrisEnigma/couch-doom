"""Draw every picture CouchDoom ships from two sources: the vector mark (packaging/art/mark.py) and the wall of
title screens (packaging/art/covers.jpg, made by packaging/art/make_covers.py).

Writes the app icon (packaging/couch-doom.png and .ico, the window icon, the website's icons), the Steam library
art in packaging/steam/, the README banner, the social preview and the rows of covers behind the website's title.
Run: python packaging/generate_art.py   (needs Pillow and numpy)
"""
from __future__ import annotations

import io
import os
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402  (draws the SVG)

sys.path.insert(0, str(Path(__file__).resolve().parent / "art"))
import mark  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ASSETS = ROOT / "src" / "couch_doom" / "assets"
SITE = ROOT / "site" / "assets"
FONTS = ASSETS / "fonts"
WALL = HERE / "art" / "covers.jpg"
CREAM, RED, MUTED = (246, 238, 224), (222, 56, 30), (200, 194, 187)
BLACK = np.array((9, 9, 11), np.float32)
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SMALL = 48  # icons up to this size use a closer crop with thicker horns


def draw(svg: str, size: int) -> Image.Image:
    surface = pygame.image.load_sized_svg(io.BytesIO(svg.encode()), (size, size))
    return Image.frombytes("RGBA", surface.get_size(), pygame.image.tobytes(surface, "RGBA"))


def rounded(img: Image.Image, share: float) -> Image.Image:
    """Round the corners, with a hairline of light along the edge so the tile holds on a black desktop."""
    k, (w, h) = 4, img.size
    r = min(w, h) * share
    mask = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * k - 1, h * k - 1), r * k, fill=255)
    edge = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(edge).rounded_rectangle((0, 0, w * k - 1, h * k - 1), r * k, outline=255, width=max(k, round(min(w, h) * k / 170)))
    fade = Image.linear_gradient("L").resize((w * k, h * k)).point(lambda v: 74 - v * 50 // 255)
    edge = Image.fromarray((np.asarray(edge, np.uint16) * np.asarray(fade) // 255).astype(np.uint8))
    out = img.convert("RGBA")
    line = Image.new("RGBA", img.size, (255, 236, 220, 0))
    line.putalpha(edge.resize(img.size, Image.LANCZOS))
    out.alpha_composite(line)
    out.putalpha(mask.resize(img.size, Image.LANCZOS))
    return out


def icon(size: int) -> Image.Image:
    img = draw(mark.tile(small=size <= SMALL), 2048).convert("RGB").resize((size, size), Image.LANCZOS)
    return rounded(img, 0.22)


def wordmark(height: int, stacked: bool = False) -> Image.Image:
    """CouchDoom as the app's own header draws it: Oxanium ExtraBold, "Couch" in cream and "Doom" in the house red."""
    font = ImageFont.truetype(str(FONTS / "Oxanium-ExtraBold.ttf"), height)
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    lines = [[("Couch", CREAM)], [("Doom", RED)]] if stacked else [[("Couch", CREAM), ("Doom", RED)]]
    boxes = [probe.textbbox((0, 0), "".join(word for word, _ in line), font=font) for line in lines]
    gap = int(height * 0.12)
    img = Image.new("RGBA", (max(b[2] - b[0] for b in boxes), sum(b[3] - b[1] for b in boxes) + gap * (len(lines) - 1)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = 0
    for line, b in zip(lines, boxes):
        x = -b[0]
        for word, color in line:
            d.text((x, y - b[1]), word, font=font, fill=color)
            x += probe.textlength(word, font=font)
        y += b[3] - b[1] + gap
    return img


def fade(img: Image.Image, dim: float, dark) -> Image.Image:
    """Bring the covers down to `dim`, and sink them into the app's black where dark(x, y) (0 to 1) says type will sit."""
    a = np.asarray(img, np.float32)
    h, w = a.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    keep = dim * (1 - np.clip(dark(x / w, y / h), 0, 1))
    grain = np.random.default_rng(1).normal(0, 0.8, (h, w, 1))  # keeps the dark gradients from banding
    return Image.fromarray(np.clip(BLACK + (a - BLACK) * keep[..., None] + grain, 0, 255).astype(np.uint8)).convert("RGBA")


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def covers(w: int, h: int, rows: float, shift: int = 0) -> Image.Image:
    """The wall of title screens, `rows` of them tall, cut to size and straight on."""
    wall = Image.open(WALL).convert("RGB")
    k = h / (rows * wall.height / 4)
    wall = wall.resize((round(wall.width * k), round(wall.height * k)), Image.LANCZOS)
    out = Image.new("RGB", (w, h))
    for y in range(-wall.height // 8, h, wall.height):
        for x in range(-shift % wall.width - wall.width, w, wall.width):
            out.paste(wall, (x, y))
    return out


def place(img: Image.Image, mark: Image.Image, x: float, y: float) -> None:
    """Paste with a soft shadow; coordinates are the mark's top-left corner."""
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ink = Image.new("RGBA", mark.size, (0, 0, 0, 255))
    ink.putalpha(mark.getchannel("A").point(lambda v: v * 3 // 4))
    shadow.paste(ink, (int(x), int(y)))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(img.height * 0.03)))
    img.alpha_composite(mark, (int(x), int(y)))


def bare(width: int) -> Image.Image:
    """The sofa without the tile or the lava, trimmed."""
    img = draw(mark.svg(mark.sofa()), 2048)
    img = img.crop(img.getbbox())
    return img.resize((width, round(width * img.height / img.width)), Image.LANCZOS)


def tagline(img: Image.Image, x: float, y: float, size: int) -> None:
    ImageDraw.Draw(img).text((x, y), "Your Doom library. Built for the couch.", fill=(*MUTED, 255),
                             font=ImageFont.truetype(str(FONTS / "Barlow-Regular.ttf"), size))


def capsule() -> Image.Image:
    w, h = 1200, 1800
    img = fade(covers(w, h, 7, 300), 0.62, lambda x, y: 0.97 * np.exp(-(((x - 0.5) / 0.62) ** 4 + ((y - 0.5) / 0.36) ** 4)))
    sofa = bare(int(w * 0.66))
    place(img, sofa, (w - sofa.width) / 2, h * 0.175)
    word = wordmark(int(h * 0.128), stacked=True)
    place(img, word, (w - word.width) / 2, h * 0.585)
    return img.convert("RGB").resize((600, 900), Image.LANCZOS)


def lockup(w: int, h: int, rows: float, shift: int, share: float, line: bool, stacked: bool = False) -> Image.Image:
    """Sofa left, name right, centered together on a calm patch of the wall."""
    img = fade(covers(w, h, rows, shift), 0.60, lambda x, y: 0.97 * np.exp(-(((x - 0.5) / 0.44) ** 4)))
    sofa, word = bare(int(h * share)), wordmark(int(h * (0.27 if stacked else 0.25)), stacked)
    gap = h * 0.11
    x = (w - sofa.width - gap - word.width) / 2
    place(img, sofa, x, (h - sofa.height) / 2)
    y = (h - word.height) / 2 - (h * 0.055 if line else 0)
    place(img, word, x + sofa.width + gap, y)
    if line:
        tagline(img, x + sofa.width + gap, y + word.height + h * 0.055, int(h * 0.074))
    return img


def wide() -> Image.Image:
    return lockup(1840, 860, 4, 500, 0.66, False, stacked=True).convert("RGB").resize((920, 430), Image.LANCZOS)


def hero() -> Image.Image:
    """No name here: Steam lays logo.png over the lower left."""
    img = fade(covers(3840, 1240, 4, 900), 0.80, lambda x, y: 0.90 * smooth(1 - x / 0.62) * smooth(0.35 + y) + 0.35 * y ** 3)
    return img.convert("RGB").resize((1920, 620), Image.LANCZOS)


def banner() -> Image.Image:
    return rounded(lockup(2560, 640, 3, 700, 0.74, True).convert("RGB").resize((1280, 320), Image.LANCZOS), 0.06)


def social() -> Image.Image:
    w, h = 2560, 1280
    img = fade(covers(w, h, 5, 260), 0.62, lambda x, y: 0.97 * np.exp(-(((x - 0.5) / 0.40) ** 4 + ((y - 0.5) / 0.47) ** 4)))
    sofa, word = bare(int(w * 0.24)), wordmark(int(h * 0.155))
    place(img, sofa, (w - sofa.width) / 2, h * 0.125)
    place(img, word, (w - word.width) / 2, h * 0.60)
    size = int(h * 0.05)
    tagline(img, (w - ImageFont.truetype(str(FONTS / "Barlow-Regular.ttf"), size).getlength("Your Doom library. Built for the couch.")) / 2, h * 0.77, size)
    return img.convert("RGB").resize((1280, 640), Image.LANCZOS)


def main() -> None:
    (HERE / "art" / "mark.svg").write_text(mark.tile(), encoding="utf-8")
    icon(1024).save(HERE / "couch-doom.png", optimize=True)
    sizes = [icon(s) for s in ICO_SIZES]
    for ico in (HERE / "couch-doom.ico", SITE / "favicon.ico"):
        sizes[-1].save(ico, sizes=[i.size for i in sizes], append_images=sizes[:-1])
    icon(256).save(ASSETS / "icon.png", optimize=True)
    icon(128).save(SITE / "couch-doom-nav.png", optimize=True)
    for sofa in (SITE / "mark.svg", ASSETS / "sofa.svg"):
        sofa.write_text(mark.svg(mark.sofa(), mark.BARE_VIEW, (832, 700)), encoding="utf-8")

    shutil.copyfile(HERE / "art" / "alternate" / "caco-sofa.svg", ASSETS / "caco-sofa.svg")

    steam, images = HERE / "steam", ROOT / "docs" / "images"
    steam.mkdir(exist_ok=True)
    images.mkdir(exist_ok=True)
    capsule().save(steam / "capsule.png", optimize=True)
    wide().save(steam / "wide.png", optimize=True)
    hero().save(steam / "hero.png", optimize=True)
    word = wordmark(440)
    word.resize((word.width // 2, word.height // 2), Image.LANCZOS).save(steam / "logo.png", optimize=True)
    icon(256).save(steam / "icon.png", optimize=True)
    banner().save(images / "banner.png", optimize=True)
    for folder in (images, SITE):
        social().save(folder / "social.jpg", quality=90)
    wall = Image.open(WALL).convert("RGB")  # the website scrolls each row on its own
    for i in range(4):
        wall.crop((0, i * wall.height // 4, wall.width, (i + 1) * wall.height // 4)).save(SITE / f"covers-{i + 1}.webp", quality=72, method=6)


if __name__ == "__main__":
    main()
