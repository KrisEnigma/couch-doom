"""Find and parse a preset's readme.

Looks at the map files first (they're usually what a preset is "about"), then mods. Accepts a
same-named .txt beside the file, or a readme/credits text at the root of a PK3/ZIP. Arbitrary
.txt lumps are ignored on purpose: PK3s are full of DECORATE.TXT, MAPINFO.TXT and friends.
"""
from __future__ import annotations

import html
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from pathlib import Path

from . import log
from .archive import Zip, open_archive
from .config import STATE_DIR
from .known import lookup
from .launch import _expand_dmb, _expand_mappack
from .options import Preset

MAX_BYTES = 256 * 1024
TEXT_EXTS = {".txt", ".nfo", ".md", ""}
README_STEMS = ("readme", "read_me", "read me", "credits", "about")

# idgames text-file template keys we surface, mapped to one canonical name.
_FIELDS = {
    "title": "title",
    "author": "author",
    "authors": "author",
    "author(s)": "author",
    "release date": "date",
    "date finished": "date",
    "date": "date",
    "description": "description",
    # The newer idgames template, used for single maps.
    "map creator": "author",
    "map title": "title",
    "map description": "description",
    "commentary": "commentary",
}
_KEY_RE = re.compile(r"^\s{0,4}([A-Za-z][A-Za-z ()'/\-]{1,32}?)\s*:\s?(.*)$")
_YEAR_RE = re.compile(r"\b(19[89]\d|20\d\d)\b")
_CONTROL_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")  # font rendering rejects NULs; ^Z ends DOS files
_SHORT_DATE_RE = re.compile(r"\b\d{1,2}[/.\-]\d{1,2}[/.\-](\d{2})\b")


@dataclass
class Readme:
    source: str
    text: str
    fields: dict[str, str] = field(default_factory=dict)
    width: int | None = None  # longest line, filled in lazily by the viewer

    @cached_property
    def shown(self) -> str:
        """The text for the info sheet: a Markdown file loses its markup, plain text keeps every character."""
        return _plain_markdown(self.text) if self.source.lower().endswith(".md") else self.text

    @property
    def author(self) -> str:
        return self.fields.get("author", "")

    @property
    def year(self) -> str:
        date = self.fields.get("date", "")
        if m := _YEAR_RE.search(date):
            return m.group(1)
        if m := _SHORT_DATE_RE.search(date):  # "03/28/10": Doom shipped in '93, so 93-99 are the 1900s
            yy = int(m.group(1))
            return str(1900 + yy if yy >= 93 else 2000 + yy)
        return ""

    @property
    def blurb(self) -> str:
        """The description; when that is only a line (a map's "made for contest X"), its commentary follows it."""
        desc, comment = self.fields.get("description", ""), self.fields.get("commentary", "")
        return desc if len(desc) >= 120 or not comment else f"{desc} {comment}".strip()


_MARKDOWN = [(re.compile(pattern, flags), repl) for pattern, repl, flags in (
    (r"<!--.*?-->", "", re.S),
    (r"^[ \t]*(```|~~~).*$", "", re.M),
    (r"^\[\^[^\]\n]+\]:.*$\n?", "", re.M),  # footnotes, and the marks that point at them
    (r"\[\^[^\]\n]+\]", "", 0),
    (r"^[ \t]*\[[^\]\n]+\]:[ \t]+\S+.*$\n?", "", re.M),  # reference-link targets
    (r"!\[[^\]\n]*\]\([^)\n]*\)", "", 0),  # images first: a badge is an image inside a link
    (r'\[([^\]\n]*)\]\((?:"[^"\n]*"|\([^()\n]*\)|[^()"\n])*\)', r"\1", 0),
    (r"</?(?:br|p|div|dt|dd|li|tr|h[1-6])\b[^>\n]*>", "\n", re.I),
    (r"</?[a-z][a-z0-9]*(?:\s[^<>]*)?/?>", "", re.I),
    (r"^[ \t]{0,3}#{1,6}[ \t]+(.*?)[ \t#]*$", r"\1", re.M),
    (r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", 0),
    (r"(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])", r"\1", 0),
    (r"`([^`\n]+)`", r"\1", 0),
    (r"[ \t]+$", "", re.M),
    (r"\n{3,}", "\n\n", 0),
)]


def _plain_markdown(text: str) -> str:
    for pattern, repl in _MARKDOWN:
        text = pattern.sub(repl, text)
    return html.unescape(text).strip()


def _decode(raw: bytes) -> str:
    raw = raw[:MAX_BYTES]
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # DOS box-drawing art lives in 0xB0-0xDF; otherwise high bytes are usually Latin-1 names.
        box = sum(1 for b in raw if 0xB0 <= b <= 0xDF)
        text = raw.decode("cp437" if box >= 8 else "cp1252", "replace")
    text = re.sub(r"\r*\n|\r", "\n", text).expandtabs(8)  # some editors wrote \r\r\n
    return _CONTROL_RE.sub("", text).rstrip()


def parse_fields(text: str) -> dict[str, str]:
    """Pull the idgames template fields; values may continue on indented lines."""
    fields: dict[str, str] = {}
    current: str | None = None
    for line in text.split("\n")[:400]:
        m = _KEY_RE.match(line)
        key = m and _FIELDS.get(re.sub(r"\s+", " ", m.group(1).strip().lower()))
        if key:
            current = key if key not in fields else None
            if current:
                fields[current] = m.group(2).strip()
            continue
        if current and line and not line.strip():
            continue  # space-padded "blank" lines are paragraph breaks inside a field; truly empty lines end it
        if current and line.strip() and line[:1].isspace() and not set(line.strip()) <= set("=-*_~#+| "):
            fields[current] = f"{fields[current]} {line.strip()}".strip()
            continue
        current = None
    return {k: re.sub(r"\s+", " ", v).strip() for k, v in fields.items() if v.strip()}


def _beside(path: Path) -> Path | None:
    for ext in (".txt", ".TXT"):
        candidate = path.with_suffix(ext)
        if candidate != path and candidate.is_file():
            return candidate
    return None


_ABOUT_STEMS = ("about",)
_SKIP_STEMS = re.compile(r"change|history|credit|licen[sc]e|install|manual|added|todo|whatsnew|news|errata|bugs", re.I)
_GAME_FILE_EXTS = {".wad", ".pk3", ".pk7", ".ipk3", ".ipk7", ".pke"}
_VERSION_TAIL_RE = re.compile(r"[ _\-]+v?\d+([._]\d+)*[a-z]?$", re.I)


def _inside(path: Path) -> tuple[str, bytes, bool] | None:
    """A readme at the root of a pk3/zip: (name, text, strong). A credits file alone is weak, because a readme
    sitting beside the archive under another name tells the player more."""
    a = open_archive(path)
    if not isinstance(a, Zip):
        if a:
            a.close()
        return None
    try:
        stem = path.stem.lower()
        best = None
        for n, real in a.names.items():
            if "/" in n:
                continue
            p = Path(n)
            if p.suffix.lower() not in TEXT_EXTS:
                continue
            s = p.stem.lower()
            if s == stem:
                rank = 0
            elif s.startswith(README_STEMS[:3]):
                rank = 1
            elif s.startswith(_ABOUT_STEMS):
                rank = 2
            elif s.startswith("credits"):
                rank = 3
            else:
                continue
            if best is None or rank < best[0]:
                best = (rank, real)
        return (best[1], a.read(best[1]), best[0] <= 1) if best else None
    finally:
        a.close()


def _squash(stem: str) -> str:
    """'Eviternity II' and 'eviternityii', 'aaliens_v1_2' and 'aaliens' compare equal."""
    while (shorter := _VERSION_TAIL_RE.sub("", stem)) != stem and shorter:
        stem = shorter
    return re.sub(r"[^a-z0-9]", "", stem.lower())


@dataclass(frozen=True)
class _Folder:
    """What `_beside_fuzzy` needs from one folder: its readme-looking texts and the game files that sit there."""

    stamp: int  # the folder's own mtime: adding, removing or renaming an entry changes it
    listed: float  # monotonic time of the listing
    texts: tuple[tuple[Path, str, str], ...]  # (path, stem lower-cased, squashed stem)
    games: frozenset[str]  # names, lower-cased


# Libraries often keep hundreds of WADs in one folder, and every preset there asks about the same listing, twice
# per file (the cache stamp, then the readme itself). Listing it once instead of once per question turns a startup
# walk that stat()ed every file in the folder for every preset into one directory read.
_FOLDER_TTL = 30.0  # some filesystems (FAT, a few network shares) don't touch a folder's mtime for a new entry
_FOLDER_CACHE_SIZE = 256
_folders: dict[str, _Folder] = {}
_folders_lock = threading.Lock()


def _folder(folder: Path) -> _Folder:
    """The folder's listing, reused while its mtime holds and it is fresh. Raises OSError like iterdir()."""
    key = os.fspath(folder)
    stamp = os.stat(key).st_mtime_ns
    now = time.monotonic()
    with _folders_lock:
        cached = _folders.get(key)
    if cached is not None and cached.stamp == stamp and now - cached.listed < _FOLDER_TTL:
        return cached
    texts: list[tuple[Path, str, str]] = []
    games: set[str] = set()
    with os.scandir(key) as scan:
        for item in scan:
            try:
                if not item.is_file():
                    continue
            except OSError:
                continue
            name = item.name
            dot = name.rfind(".")
            suffix = name[dot:].lower() if dot > 0 else ""
            if suffix in _GAME_FILE_EXTS:
                games.add(name.lower())
            elif suffix in (".txt", ".md", ".nfo"):
                stem = name[:dot]
                if not _SKIP_STEMS.search(stem):
                    texts.append((folder / name, stem.lower(), _squash(stem)))
    entry = _Folder(stamp, now, tuple(texts), frozenset(games))
    with _folders_lock:
        if len(_folders) >= _FOLDER_CACHE_SIZE:
            _folders.clear()
        _folders[key] = entry
    return entry


@lru_cache(maxsize=256)
def _lone_text(txt: Path, _stamp: tuple[int, int]) -> tuple[str, bool]:
    """A text lower-cased, and whether it is written like a readme: a title, an author or a description."""
    try:
        with txt.open("rb") as f:
            text = _decode(f.read(MAX_BYTES))
    except OSError:
        return "", False
    return text.lower(), not {"title", "author", "description"}.isdisjoint(parse_fields(text))


def _speaks_for(txt: Path, path: Path, alone: bool) -> bool:
    """Whether the only text in the folder is about `path`: it names the file, or nothing else there (`alone`) could
    be what it is about."""
    try:
        st = txt.stat()
    except OSError:
        return False
    text, formal = _lone_text(txt, (st.st_mtime_ns, st.st_size))
    if alone and (formal or re.search(r"read[ _]?me", txt.stem, re.I)):
        return True
    return re.search(rf"(?<![\w.-]){re.escape(path.name.lower())}(?!\w)", text) is not None


def _beside_fuzzy(path: Path, loaded: frozenset[str] = frozenset()) -> Path | None:
    """A text file beside `path` that is plainly its readme although the name doesn't match exactly.

    Three safe cases: the names agree once spacing and version tails are ignored, the folder holds only this one
    game file and a single readme-looking text, or it holds a single text that speaks for this file. `loaded` are
    the names of the files the preset uses: a folder with nothing else in it is one set. A folder of unrelated
    downloads gets no guess at all: a blank beats another mod's text."""
    try:
        listing = _folder(path.parent)
    except OSError:
        return None
    own = path.stem.lower()
    texts = [(f, squashed) for f, stem, squashed in listing.texts if stem != own]
    mine = _squash(path.stem)
    if len(mine) >= 4:
        close = [f for f, t in texts if len(t) >= 4 and (t == mine or t.startswith(mine) or mine.startswith(t))]
        if len(close) == 1:
            return close[0]
    texts = [f for f, _ in texts]
    if len(listing.games) <= 1:
        looks = [f for f in texts if re.search(r"read[ _]?me", f.stem, re.I)]
        if len(looks) > 1:
            looks = [f for f in looks if re.search(r"(^|[ _\-])(eng|en|english)([ _\-]|$)", f.stem, re.I)]
        if len(looks) == 1:
            return looks[0]
    if len(texts) == 1 == len(listing.texts) and _speaks_for(texts[0], path, listing.games <= loaded | {path.name.lower()}):
        return texts[0]
    return None


def _read_beside(txt: Path) -> Readme | None:
    try:
        text = _decode(txt.read_bytes())
    except OSError:
        return None
    return Readme(txt.name, text, parse_fields(text))


_DATE_RE = re.compile(r"^\d{4}/\d{1,2}/\d{1,2}$")


def _object_strings(blob: bytes) -> list[str]:
    """The text values of a .NET BinaryFormatter file (record type 6, a length-prefixed UTF-8 string), in file order.

    The in-game mod browser saves each download's title, description and author this way. Reading the strings
    alone is enough, and avoids implementing the whole format."""
    out: list[str] = []
    i = 0
    while i < len(blob) - 6:
        if blob[i] == 6:
            j, n, shift = i + 5, 0, 0
            while j < len(blob):
                c = blob[j]
                j += 1
                n |= (c & 0x7F) << shift
                shift += 7
                if not c & 0x80:
                    break
            if 0 < n < 50000 and j + n <= len(blob):
                try:
                    out.append(blob[j : j + n].decode("utf-8"))
                    i = j + n
                    continue
                except UnicodeDecodeError:
                    pass
        i += 1
    return out


def _mod_metadata(path: Path) -> Readme | None:
    """The `metadata` file the in-game mod browser leaves beside a downloaded WAD: title, English description, author, date."""
    meta = path.parent / "metadata"
    try:
        if not meta.is_file() or meta.stat().st_size > MAX_BYTES:
            return None
        strings = _object_strings(meta.read_bytes())
        games = [f for f in path.parent.iterdir() if f.suffix.lower() in _GAME_FILE_EXTS]
    except OSError:
        return None
    # Layout: ... local path, file name, title, one description per language, author, type, date, screenshots.
    dates = [i for i, v in enumerate(strings) if _DATE_RE.match(v)]
    start = next((i for i, v in enumerate(strings) if v.startswith("/WADs/")), None)
    if not dates or start is None or dates[0] < start + 5 or len(strings) < start + 5:
        return None
    file_name, title, description = strings[start + 1], strings[start + 2], strings[start + 3]
    author, date = strings[dates[0] - 2], strings[dates[0]]
    if file_name.lower() != path.name.lower() and len(games) != 1:
        return None  # a folder of several downloads: this file's description may belong to another
    if len(description) < 40:
        return None
    text = _decode(description.encode("utf-8"))
    head = "\n".join(f"{k:<13}: {v}" for k, v in (("Title", title), ("Author", author), ("Release date", date)) if v)
    first = re.split(r"\n\s*\n", text.strip())[0]
    fields = {"title": title, "author": author, "date": date, "description": re.sub(r"\s+", " ", first).strip()}
    return Readme("mod browser", f"{head}\n\n{text}", {k: v for k, v in fields.items() if v})


_EMBEDDED = ("WADINFO", "README", "READ_ME", "TEXTFILE")


def _embedded(path: Path) -> Readme | None:
    """Some WADs carry their own text file as a lump (BTSX has a WADINFO in the idgames template)."""
    a = open_archive(path)
    if a is None or isinstance(a, Zip):
        if a:
            a.close()
        return None
    try:
        for name in (*_EMBEDDED, "CREDITS"):
            if (data := a.lump(name)) and len(data) > 80:
                text = _decode(data)
                if name == "CREDITS" or parse_fields(text):
                    return Readme(f"{path.name} \u203a {name}", text, parse_fields(text))
        return None
    finally:
        a.close()


OVERRIDES_FILE = STATE_DIR / "descriptions.json"
_overrides: tuple[int, dict] | None = None  # (file mtime_ns, parsed): presets are listed often, the file rarely changes
_DESC_PREFIX = "descriptions.json:"


def _load_overrides(path: Path | None = None) -> dict[str, dict]:
    """`descriptions.json`: {"file name": {"title", "author", "year", "description"}}, every field optional."""
    global _overrides
    path = path or OVERRIDES_FILE
    try:
        mtime = path.stat().st_mtime_ns  # seconds would miss a second save in the same second
    except OSError:
        return {}
    if _overrides and _overrides[0] == mtime and path == OVERRIDES_FILE:
        return _overrides[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        table = {k.lower(): v for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)}
    except (OSError, ValueError, AttributeError) as exc:
        log.write("descriptions.json unreadable", f"{path}\n{exc}")
        table = {}
    if path == OVERRIDES_FILE:
        _overrides = (mtime, table)
    return table


def _override_readme(files: list[Path], table: dict[str, dict]) -> Readme | None:
    """The player's own entry for one of the preset's files; it outranks every other source."""
    for f in files:
        if entry := table.get(f.name.lower()):
            fields = {k: str(entry[k]).strip() for k in ("title", "author", "description") if str(entry.get(k, "")).strip()}
            if str(entry.get("year", "")).strip():
                fields["date"] = str(entry["year"]).strip()
            if not fields:
                continue
            rows = [("Title", fields.get("title")), ("Author", fields.get("author")), ("Release date", fields.get("date"))]
            head = "\n".join(f"{k:<13}: {v}" for k, v in rows if v)
            body = fields.get("description", "")
            return Readme("descriptions.json", f"{head}\n\n{body}".strip(), fields)
    return None


def _readme_files(preset: Preset) -> list[Path]:
    """Maps, then mods. A DoomRunner bundle stays in the list ahead of the files it names: a text beside the
    bundle speaks for the whole set, and otherwise its members' readmes are found as if they were added loose."""
    out: list[Path] = []
    for f in [*(f for mp in preset.mappacks if mp.exists() for f in _expand_mappack(mp)), *preset.mods]:
        out.append(f)
        if f.suffix.lower() == ".dmb":
            out.extend(_expand_dmb(f, preset=preset.name))
    return out


def _descriptions_token() -> str:
    """The player's descriptions.json. It outranks the wad text, and it is not part of the file key."""
    try:
        st = OVERRIDES_FILE.stat()
    except OSError:
        return f"{_DESC_PREFIX}absent"
    return f"{_DESC_PREFIX}{st.st_mtime_ns}:{st.st_size}"


def beside_stamp(preset: Preset) -> str:
    """Size and modified time of text files beside the preset's maps and mods, plus descriptions.json.

    The asset key ignores those files, so a cache hit can see that one of them changed without opening the wad."""
    parts = [_descriptions_token()]
    files = _readme_files(preset)
    loaded = frozenset(f.name.lower() for f in files)
    for path in files:
        for candidate in (_beside(path), _beside_fuzzy(path, loaded)):
            if candidate is None:
                continue
            try:
                st = candidate.stat()
            except OSError:
                continue
            parts.append(f"{candidate.resolve()}:{st.st_mtime_ns}:{st.st_size}")
    return "\n".join(sorted(set(parts)))


def stamp_sidecar(stamp: str | None) -> str:
    """The stamp without the descriptions.json line. Older cache files don't have that line."""
    if not stamp:
        return ""
    return "\n".join(line for line in stamp.split("\n") if not line.startswith(_DESC_PREFIX))


def _descriptions_line(stamp: str | None) -> str | None:
    if not stamp:
        return None
    for line in stamp.split("\n"):
        if line.startswith(_DESC_PREFIX):
            return line
    return None


def override_applies(preset: Preset) -> bool:
    """True when descriptions.json has an entry for one of this preset's files."""
    table = _load_overrides()
    if not table:
        return False
    files = _readme_files(preset)
    if preset.iwad:
        files = [*files, preset.iwad]
    return _override_readme(files, table) is not None


def stamp_needs_reread(old: str | None, new: str, *, override_applies: bool, from_descriptions: bool) -> bool:
    """Whether the cached readme text is stale.

    A descriptions.json line showing up on an old stamp is not a reason to open the wad, unless that
    file actually names one of the preset's files (or the cached text came from it and the entry is gone).
    """
    if old == new:
        return False
    old_side, new_side = stamp_sidecar(old), stamp_sidecar(new)
    if (old is None and new_side != "") or old_side != new_side:
        return True
    if _descriptions_line(old) != _descriptions_line(new) and (override_applies or from_descriptions):
        return True
    return False


def _find_readme(preset: Preset) -> Readme | None:
    files = _readme_files(preset)
    if table := _load_overrides():
        if found := _override_readme(files or ([preset.iwad] if preset.iwad else []), table):
            return found
    embedded = None
    loaded = frozenset(f.name.lower() for f in files)
    for path in files:
        if not path.is_file():
            continue
        if (txt := _beside(path)) and (found := _read_beside(txt)):
            return found
        if path.suffix.lower() == ".dmb":
            continue  # a list of paths: its folder's other texts and metadata belong to other bundles
        inside = _inside(path)
        if inside and inside[2]:
            return Readme(f"{path.name} \u203a {inside[0]}", _decode(inside[1]), parse_fields(_decode(inside[1])))
        if found := _mod_metadata(path):
            return found
        if (txt := _beside_fuzzy(path, loaded)) and (found := _read_beside(txt)):
            return found
        if inside:  # only credits or an about file
            text = _decode(inside[1])
            return Readme(f"{path.name} \u203a {inside[0]}", text, parse_fields(text))
        if not embedded:
            embedded = _embedded(path)
    # The curated entries for the official games outrank a text a WAD happens to carry.
    return _known_readme(preset, files) or embedded


def _known_readme(preset: Preset, files: list[Path]) -> Readme | None:
    """The official IWADs and add-ons ship without readmes. The IWAD only speaks for a preset that loads nothing else,
    so a mod on top of Doom II never gets Doom II's blurb."""
    candidates = files if files else [preset.iwad] if preset.iwad else []
    info = next((k for f in candidates if (k := lookup(f.name))), None)
    if info is None:
        return None
    rows = [("Title", info.title), ("Author", info.author), ("Release date", info.year)]
    head = "\n".join(f"{k:<13}: {v}" for k, v in rows if v)
    fields = {"title": info.title, "author": info.author, "date": info.year, "description": info.description}
    return Readme(info.source, f"{head}\n\n{info.description}", {k: v for k, v in fields.items() if v})


def find_readme(preset: Preset) -> Readme | None:
    found = _find_readme(preset)
    if found is None or found.source == "descriptions.json" or found.fields.get("description"):
        return found
    # A readme with no description (often just credits): a known entry supplies one, and the original text follows it.
    known = _known_readme(preset, _readme_files(preset))
    if known is None or not known.fields.get("description"):
        return found
    rule = "-" * 60
    return Readme(known.source, f"{known.text}\n\n{rule}\n{found.source}\n\n{found.text}", {**found.fields, **known.fields})
