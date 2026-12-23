"""CouchDoom's mark: a cream sofa whose red back sweeps up into horns, over a glow of lava. Flat vector, no filters.

    python packaging/art/mark.py     writes packaging/art/mark.svg; packaging/generate_art.py uses the rest

alternate/ holds the official alternate icon and picture, the caco sofa. The app only shows it as an easter egg.
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
UNIT, FLOOR, MID = 226, 868, 512  # pixels per unit, where height 0 sits, the center line
BARE_VIEW = "96 150 832 700"  # the sofa alone, with a little air


def xy(x: float, z: float) -> str:
    return f"{MID + x * UNIT:.1f} {FLOOR - z * UNIT:.1f}"


def curve(points, mirror=False) -> str:
    s = -1 if mirror else 1
    return "C" + " ".join(xy(s * x, z) for x, z in points)


def box(x0, z0, x1, z1, r, fill) -> str:
    return (f'<rect x="{MID + x0 * UNIT:.1f}" y="{FLOOR - z1 * UNIT:.1f}" width="{(x1 - x0) * UNIT:.1f}" '
            f'height="{(z1 - z0) * UNIT:.1f}" rx="{r * UNIT:.1f}" fill="{fill}"/>')


def back(bold: float) -> str:
    """The silhouette that is the logo: backrest and horns in one line, drawn right half then mirrored."""
    tip, crook = (1.60 + bold * 0.5, 2.92), (0.94 - bold, 1.90)
    up = [(1.50, 1.05), (1.47, 1.32), (1.56, 1.50)], [(1.86 + bold, 2.06), (1.84 + bold, 2.54), tip], [(1.50, 2.44), (1.30 - bold, 1.90), crook]
    down = [[(1.30 - bold, 1.90), (1.50, 2.44), tip], [(1.84 + bold, 2.54), (1.86 + bold, 2.06), (1.56, 1.50)], [(1.47, 1.32), (1.50, 1.05), (1.52, 0.50)]]
    return (f"M{xy(-1.52, 0.50)}L{xy(1.52, 0.50)}" + "".join(curve(c) for c in up) + f"L{xy(-crook[0], crook[1])}"
            + "".join(curve(c, True) for c in down) + "Z")


def sofa(bold: float = 0.0) -> str:
    parts = [f'<path d="{back(bold)}" fill="url(#shell)"/>']
    for s in (-1, 1):
        side = lambda a, b: (min(s * a, s * b), max(s * a, s * b))
        for a, b, z0, z1, r, fill in (
            (1.47, 1.55, 0.10, 0.50, 0.03, "#9d9184"),  # leg
            (0.022, 1.30, 0.80, 1.72, 0.15, "url(#cushion)"),
        ):
            x0, x1 = side(a, b)
            parts.append(box(x0, z0, x1, z1, r, fill))
    parts.append(box(-1.42, 0.36, 1.42, 0.80, 0.08, "url(#base)"))
    for s in (-1, 1):
        x0, x1 = sorted((s * 0.022, s * 1.30))
        parts.append(box(x0, 0.655, x1, 1.075, 0.13, "url(#seat)"))
        x0, x1 = sorted((s * 1.28, s * 1.77))
        parts.append(box(x0, 0.33, x1, 1.29, 0.20, "url(#arm)"))
    return "\n  ".join(parts)


def gradient(name: str, stops, z0: float, z1: float) -> str:
    """Vertical, from height z1 down to z0, in user space so every shape shares the same light."""
    s = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return (f'<linearGradient id="{name}" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="{FLOOR - z1 * UNIT:.1f}" '
            f'y2="{FLOOR - z0 * UNIT:.1f}">{s}</linearGradient>')


DEFS = "\n    ".join((
    gradient("shell", ((0, "#de381e"), (0.4, "#de381e"), (1, "#96200f")), 0.8, 2.9),
    gradient("cushion", ((0, "#fffaf1"), (1, "#e3d5bf")), 0.95, 1.72),
    gradient("base", ((0, "#cbbba3"), (1, "#eadfcd")), 0.36, 0.70),
    gradient("seat", ((0, "#fffaf1"), (1, "#d9cab2")), 0.655, 1.075),
    gradient("arm", ((0, "#fffaf0"), (1, "#dccdb6")), 0.33, 1.29),
    gradient("tile", ((0, "#1b1b20"), (1, "#09090b")), -0.7, 3.85),
    '<radialGradient id="lava" gradientUnits="userSpaceOnUse" cx="512" cy="0" r="500"><stop offset="0" stop-color="#ff7a30"/>'
    '<stop offset="0.3" stop-color="#c22c14"/><stop offset="1" stop-color="#c22c14" stop-opacity="0"/></radialGradient>',
))


def svg(body: str, view: str = "0 0 1024 1024", size: tuple[int, int] = (1024, 1024)) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}" width="{size[0]}" height="{size[1]}">\n  <defs>\n    {DEFS}\n'
            f'  </defs>\n  {body}\n</svg>\n')


def tile(small: bool = False) -> str:
    """The app icon, square; `small` crops closer and thickens the horns for 48 pixels and below."""
    body = f'''<rect width="1024" height="1024" fill="url(#tile)"/>\n  {lava()}\n  {sofa(0.07 if small else 0.0)}'''
    return svg(body, "66 76 892 892" if small else "0 0 1024 1024")


def lava() -> str:
    """The glow on the floor. Only the icon has it."""
    return '<g transform="translate(0 850) scale(1 .36)"><circle cx="512" cy="0" r="500" fill="url(#lava)"/></g>'


if __name__ == "__main__":
    (HERE / "mark.svg").write_text(tile(), encoding="utf-8")
