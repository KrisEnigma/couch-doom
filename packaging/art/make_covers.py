"""Lay the title screens of a Doom collection out as a flat wall: packaging/art/covers.jpg, four rows that tile sideways.

    python packaging/art/make_covers.py path/to/trailer_bundle.zip

The bundle is the trailer kit's export of a playlist's title art, decoded here by the app's own code. Only needed
to change which covers are shown.
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
import pygame  # noqa: E402

from couch_doom import asset_cache, ui  # noqa: E402

ROWS = (
    ("Pirate Doom 2", "Sunlust", "Heretic", "Ancient Aliens", "Valiant", "Bloom", "Eviternity II", "TNT: Revilution", "Blues Brothers 2025", "Hell Revealed"),
    ("Back to Saturn X E1", "Requiem", "Neon Overdrive", "Arrival", "Ultimate Doom", "Faithless (Heretic)", "SIGIL II (MP3)", "Osterity", "Eviternity", "MyHouse"),
    ("Chex Quest 3", "Legacy of Rust (KEX)", "Refracted Reality", "Doom 2 in Rural Only", "Elementalism", "Hexen", "Scythe X", "Harmony", "Earthless", "Doom Zero"),
    ("Scythe 2", "Simulacrum", "In the Doghouse", "Japanese Community Project", "Technicolor Antichrist Box", "Strife", "Alien Vendetta", "Speed of Doom", "Hacx", "REKKR"),
)
CARD, GAP, RADIUS = (512, 320), 32, 20


def card(img: Image.Image) -> Image.Image:
    w, h = CARD
    k = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    img = img.crop((x, y, x + w, y + h))
    ImageDraw.Draw(img, "RGBA").rounded_rectangle((0, 0, w - 1, h - 1), RADIUS, outline=(255, 220, 180, 70), width=2)
    return img


def main() -> None:
    pygame.init()
    pygame.display.set_mode((64, 64), pygame.HIDDEN)
    with zipfile.ZipFile(sys.argv[1]) as bundle:
        index = {p["name"]: p["index"] for p in json.loads(bundle.read("playlist.json"))["presets"]}
        cell = (CARD[0] + GAP, CARD[1] + GAP)
        wall = Image.new("RGB", (cell[0] * len(ROWS[0]), cell[1] * len(ROWS)), (9, 9, 11))
        mask = Image.new("L", (CARD[0] * 4, CARD[1] * 4), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, CARD[0] * 4 - 1, CARD[1] * 4 - 1), RADIUS * 4, fill=255)
        mask = mask.resize(CARD, Image.LANCZOS)
        for r, names in enumerate(ROWS):
            for c, name in enumerate(names):
                art = asset_cache._art_from_dict(json.loads(bundle.read(f"assets/{index[name]}.json"))["art"])
                surface, aspect = ui.App._art_image(art)
                img = Image.frombytes("RGB", surface.get_size(), pygame.image.tobytes(surface, "RGB"))
                if aspect != 1:
                    img = img.resize((img.width * 5, round(img.height * 5 * aspect)), Image.NEAREST)  # 320x200 pixels were taller than wide
                x = (c * cell[0] + (r % 2) * cell[0] // 2) % wall.width
                one = card(img)
                for at in (x, x - wall.width):  # odd rows wrap around the seam
                    wall.paste(one, (at + GAP // 2, r * cell[1] + GAP // 2), mask)
    wall.save(HERE / "covers.jpg", quality=86)
    print(wall.size)


if __name__ == "__main__":
    main()
