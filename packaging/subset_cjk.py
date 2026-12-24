"""Cut Noto Sans CJK down to what the app can show, for src/couch_doom/assets/fonts.

Run: python packaging/subset_cjk.py NotoSansCJK-Regular.ttc NotoSansCJK-Bold.ttc   (needs fontTools)

The full collections hold every face for every region, 38 MB in all. The app draws one face, so this keeps that one with
the characters of the everyday standards: JIS X 0208 for Japanese, GB 2312 for Simplified Chinese, Big5's frequent
half for Traditional Chinese and KS X 1001 for Korean, plus whatever the translations use.
Get the originals from https://github.com/notofonts/noto-cjk (Sans/OTC).
"""
from __future__ import annotations

import argparse
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTCollection

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "src" / "couch_doom" / "assets" / "fonts"
LOCALES = ROOT / "src" / "couch_doom" / "locales"


def two_byte(codec: str, leads: range) -> set[str]:
    chars = set()
    for lead in leads:
        for trail in range(0x40, 0xFF):
            try:
                char = bytes((lead, trail)).decode(codec)
            except UnicodeDecodeError:
                continue
            if len(char) == 1:
                chars.add(char)
    return chars


def wanted() -> set[str]:
    chars = two_byte("shift_jis", range(0x81, 0xFD)) | two_byte("gb2312", range(0xA1, 0xF8))
    chars |= two_byte("big5", range(0xA1, 0xC7)) | two_byte("euc_kr", range(0xA1, 0xFE))
    chars |= {chr(c) for low, high in ((0x3000, 0x30FF), (0x3130, 0x318F), (0xFF00, 0xFFEF)) for c in range(low, high + 1)}
    for path in LOCALES.rglob("*.json"):
        chars |= set(path.read_text(encoding="utf-8"))
    return {c for c in chars if ord(c) >= 0x1100}  # Latin, Greek and Cyrillic come from other fonts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("collections", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, default=FONTS)
    args = ap.parse_args()
    options = subset.Options()
    options.layout_features = ["kern", "mark", "mkmk", "ccmp"]  # horizontal text needs no more
    options.drop_tables += ["VORG", "vhea", "vmtx", "BASE"]
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    unicodes = [ord(c) for c in wanted()]
    for path in args.collections:
        font = TTCollection(str(path), lazy=True).fonts[0]
        cutter = subset.Subsetter(options)
        cutter.populate(unicodes=unicodes)
        cutter.subset(font)
        target = args.out / f"{path.stem}.otf"
        font.save(str(target))
        print(f"{target}: {len(font.getBestCmap())} characters, {target.stat().st_size / 1048576:.1f} MB")


if __name__ == "__main__":
    main()
