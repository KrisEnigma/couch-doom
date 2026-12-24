"""Disk cache for extracted title art, logos, readmes and endoom.

Caches raw extracted assets (not pygame Surfaces) keyed by preset identity so
large pk3s like Project Brutality only need to be scanned once across runs.
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import sevenzip
from .atomic import replace_when_free
from .endoom import Endoom
from .options import Preset
from .readme import Readme
from .titleart import Art
from .cache_paths import cache_dir as _shared_cache_dir


def cache_dir() -> Path:
    """Platform-appropriate cache directory."""
    return _shared_cache_dir()


def _assets_dir() -> Path:
    d = cache_dir() / "assets"
    d.mkdir(parents=True, exist_ok=True)
    return d


_INDEX_LOCK = threading.Lock()
# Every file for each key, from one listing. Writes keep it up to date rather than dropping it: on a first run each
# preset's put would otherwise send the next lookup back to listing the whole folder again.
_index: dict[str, list[Path]] | None = None
_index_dir: Path | None = None
_INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_SLUG_LIMIT = 80


def cache_label(preset: Preset) -> str:
    """The name a person would look for. The section splits presets that share a name."""
    name = getattr(preset, "name", "") or ""
    section = getattr(preset, "section", "") or ""
    if name and section:
        return f"{name} ({section})"
    return name or section


def _slug(label: str) -> str:
    text = _INVALID_FILENAME.sub(" ", label)
    text = re.sub(r"\s+", " ", text).strip().rstrip(". ")
    if len(text) > _SLUG_LIMIT:
        text = text[:_SLUG_LIMIT].rstrip(". ")
    return text


def _key_from_filename(name: str) -> str:
    stem = name[:-5] if name.lower().endswith(".json") else name
    # The hash is the last part, so a preset name that itself contains "--" still resolves.
    if "--" in stem:
        return stem.rsplit("--", 1)[-1]
    return stem


def _clear_index() -> None:
    global _index, _index_dir
    _index = None
    _index_dir = None


def _paths_by_key() -> dict[str, list[Path]]:
    """Caller holds _INDEX_LOCK. One listing serves the whole refresh."""
    global _index, _index_dir
    d = _assets_dir()
    if _index is not None and _index_dir == d:
        return _index
    found: dict[str, list[Path]] = {}
    try:
        with os.scandir(d) as scan:
            for item in scan:
                if item.name.endswith(".json") and item.is_file():
                    found.setdefault(_key_from_filename(item.name), []).append(d / item.name)
    except OSError:
        pass
    _index = found
    _index_dir = d
    return found


def _asset_path(key: str) -> Path | None:
    with _INDEX_LOCK:
        paths = _paths_by_key().get(key)
        if not paths:
            return None
        path = paths[-1]
        try:
            if path.is_file():
                return path
        except OSError:
            pass
        _clear_index()
        return None


def _drop_other_copies(key: str, keep: Path) -> None:
    """Remove every other file for `key` (a hash-only name, or one from an older label) and index `keep`."""
    with _INDEX_LOCK:
        known = list(_paths_by_key().get(key, ()))
    d = keep.parent
    for path in dict.fromkeys([d / f"{key}.json", *known]):
        if path == keep:
            continue
        try:
            if path.is_file():
                path.unlink()
        except OSError:
            pass
    with _INDEX_LOCK:
        if _index is not None and _index_dir == d:
            _index[key] = [keep]


def _note_written(key: str, path: Path) -> None:
    """A file for `key` now exists at `path`; keep the listing current instead of reading the folder again."""
    with _INDEX_LOCK:
        if _index is not None and _index_dir == path.parent:
            paths = _index.setdefault(key, [])
            if path not in paths:
                paths.append(path)


def name_cache_file(key: str, label: str) -> None:
    """Rename a hash-only file to start with the preset name. The cached bytes stay as they are."""
    slug = _slug(label)
    if not slug:
        return
    dest = _assets_dir() / f"{slug}--{key}.json"
    current = _asset_path(key)
    if current is None or current == dest:
        return
    try:
        replace_when_free(current, dest)
    except OSError:
        return
    _drop_other_copies(key, keep=dest)


def key_for(preset: Preset, iwad: Path | None, files: list[Path]) -> str:
    """Stable key for a preset's asset set based on file identities."""
    import hashlib

    # The selected entries, not only the expanded files: a bundle and its members added loose can have different
    # readmes. Bump the version when what gets cached changes, so stale results are not reused.
    parts: list[str] = ["v5", preset.name, preset.section, preset.engine_id or "",
                        "maps-after-mods" if preset.load_maps_after_mods else "maps-before-mods",
                        *(f"map:{p}" for p in preset.mappacks), *(f"mod:{p}" for p in preset.mods)]
    if any(p.suffix.lower() in sevenzip.EXTS for p in (*files, *([iwad] if iwad else []))):
        parts.append("7z")  # up to 1.4.2 these weren't read, and "nothing found" was cached
    if iwad:
        try:
            st = iwad.stat()
            parts.append(f"iwad:{iwad.resolve()}:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            parts.append(f"iwad:{iwad.resolve()}")
    for p in files:
        try:
            st = p.stat()
            parts.append(f"file:{p.resolve()}:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            parts.append(f"file:{p.resolve()}")
    h = hashlib.sha256("\x00".join(parts).encode("utf-8", errors="replace")).hexdigest()
    return h


def _art_to_dict(a: Art | None) -> dict[str, Any] | None:
    if a is None:
        return None
    d = asdict(a)
    # bytes -> base64
    for k in ("data", "palette", "mask"):
        if k in d and isinstance(d[k], bytes):
            d[k] = base64.b64encode(d[k]).decode("ascii")
    return d


def _art_from_dict(d: dict[str, Any] | None) -> Art | None:
    if d is None:
        return None
    for k in ("data", "palette", "mask"):
        if k in d and isinstance(d[k], str):
            d[k] = base64.b64decode(d[k])
    try:
        return Art(**d)
    except Exception:
        return None


def _readme_to_dict(r: Readme | None) -> dict[str, Any] | None:
    if r is None:
        return None
    d = asdict(r)
    return d


def _readme_from_dict(d: dict[str, Any] | None) -> Readme | None:
    if d is None:
        return None
    try:
        return Readme(**d)
    except Exception:
        return None


def _endoom_to_dict(e: Endoom | None) -> dict[str, Any] | None:
    if e is None:
        return None
    d = asdict(e)
    d["data"] = base64.b64encode(d["data"]).decode("ascii")
    return d


def _endoom_from_dict(d: dict[str, Any] | None) -> Endoom | None:
    if d is None:
        return None
    try:
        if "data" in d and isinstance(d["data"], str):
            d["data"] = base64.b64decode(d["data"])
        return Endoom(**d)
    except Exception:
        return None


class CachedAssets:
    def __init__(self, art: Art | None, readme: Readme | None, endoom: Endoom | None, logo: Art | None,
                 readme_stamp: str | None = None):
        self.art = art
        self.readme = readme
        self.endoom = endoom
        self.logo = logo
        self.readme_stamp = readme_stamp  # None: written before stamps existed


def get(key: str) -> CachedAssets | None:
    path = _asset_path(key)
    try:
        if path is None:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        art = _art_from_dict(data.get("art"))
        readme = _readme_from_dict(data.get("readme"))
        endoom = _endoom_from_dict(data.get("endoom"))
        logo = _art_from_dict(data.get("logo"))
        # touch for LRU
        try:
            os.utime(path, None)
        except OSError:
            pass
        stamp = data.get("readme_stamp")
        _remember_stamp(key, stamp if isinstance(stamp, str) else None)
        return CachedAssets(art, readme, endoom, logo, stamp)
    except Exception:
        return None


def touch(key: str) -> bool:
    """Mark `key`'s file as used, as get() does, without reading it. False when there is no file."""
    path = _asset_path(key)
    if path is None:
        return False
    try:
        os.utime(path, None)
    except OSError:
        pass
    return True


def put(key: str, assets: CachedAssets, label: str | None = None) -> None:
    slug = _slug(label) if label else ""
    current = None if slug else _asset_path(key)
    path = _assets_dir() / (f"{slug}--{key}.json" if slug else (current.name if current else f"{key}.json"))
    # The art pool and the cache warmer can write the same key at once; each writes its own file and swaps it in.
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        data = {
            "art": _art_to_dict(assets.art),
            "readme": _readme_to_dict(assets.readme),
            "endoom": _endoom_to_dict(assets.endoom),
            "logo": _art_to_dict(assets.logo),
            "readme_stamp": assets.readme_stamp,
            "ts": time.time(),
        }
        tmp.write_text(json.dumps(data), encoding="utf-8")
        replace_when_free(tmp, path)
        _remember_stamp(key, assets.readme_stamp)
        if slug:
            _drop_other_copies(key, keep=path)
        else:
            _note_written(key, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


# The readme stamp each cache file holds, so a startup walk can see that nothing beside a game changed without parsing
# every file (title art makes them hundreds of KB each, and json.loads holds the GIL the UI thread needs).
# Only what this process wrote or read goes in, so a stale entry can only cause a full read, never a skipped one.
_STAMPS_LOCK = threading.Lock()
_stamps: dict[str, str] | None = None
_stamps_dir: Path | None = None


def _stamps_path() -> Path:
    return cache_dir() / "readme_stamps.json"


def _loaded_stamps() -> dict[str, str]:
    """Caller holds _STAMPS_LOCK."""
    global _stamps, _stamps_dir
    d = cache_dir()
    if _stamps is not None and _stamps_dir == d:
        return _stamps
    try:
        data = json.loads(_stamps_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    _stamps = {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} \
        if isinstance(data, dict) else {}
    _stamps_dir = d
    return _stamps


def _remember_stamp(key: str, stamp: str | None) -> None:
    with _STAMPS_LOCK:
        stamps = _loaded_stamps()
        if stamp is None:
            stamps.pop(key, None)
        else:
            stamps[key] = stamp


def known_stamp(key: str) -> str | None:
    """The readme stamp in `key`'s cache file when it was last written or read, or None if not known."""
    with _STAMPS_LOCK:
        return _loaded_stamps().get(key)


def save_stamps(keep: set[str]) -> None:
    """Persist the stamps of the cache files still in use. Never raises."""
    with _STAMPS_LOCK:
        mapping = {k: v for k, v in _loaded_stamps().items() if k in keep}
    path = _stamps_path()
    tmp = path.with_name(f"readme_stamps.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(mapping), encoding="utf-8")
        replace_when_free(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _preset_index_path() -> Path:
    return cache_dir() / "preset_keys.json"


def load_preset_keys() -> dict[str, str]:
    """Last cache key for each preset, remembered without file times.

    A missing drive changes the live key, and the old file can only be kept if we still know its name."""
    try:
        data = json.loads(_preset_index_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, str)}


def save_preset_keys(mapping: dict[str, str]) -> None:
    path = _preset_index_path()
    tmp: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"preset_keys.{os.getpid()}-{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(mapping), encoding="utf-8")
        replace_when_free(tmp, path)
    except Exception:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def preset_identity(preset: Preset) -> str:
    """Identity that stays put when a drive is unplugged. Names are not unique; the paths tell them apart."""
    import hashlib

    iwad = getattr(preset, "iwad", None)
    maps = getattr(preset, "mappacks", None) or []
    mods = getattr(preset, "mods", None) or []
    parts = [
        getattr(preset, "name", "") or "",
        getattr(preset, "section", "") or "",
        getattr(preset, "engine_id", "") or "",
        "maps-after-mods" if getattr(preset, "load_maps_after_mods", False) else "maps-before-mods",
        str(iwad or ""),
        *(str(p) for p in maps),
        *(str(p) for p in mods),
    ]
    return hashlib.sha256("\x00".join(parts).encode("utf-8", "replace")).hexdigest()


def _path_exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def volume_unavailable(path: Path) -> bool:
    """The file's volume isn't mounted. A deleted file on a mounted drive is a real change, not this.

    exists() on a UNC path can sit for half a minute when the server is down, so those are left alone.
    """
    drive = path.drive
    if drive.startswith("\\\\") or drive.startswith("//"):
        return False
    if len(drive) == 2 and drive[1] == ":":
        return not _path_exists(Path(drive + "\\"))
    text = path.as_posix()
    if not text.startswith("/"):
        return False
    # (prefix, how many path parts name the volume itself). A file directly in /mnt is not a volume.
    for root, depth in (("/run/media/", 2), ("/Volumes/", 1), ("/mnt/", 1), ("/media/", 1)):
        if not text.startswith(root):
            continue
        parts = [part for part in text[len(root):].split("/") if part]
        if len(parts) <= depth:
            return False
        return not _path_exists(Path(root + "/".join(parts[:depth])))
    return False


def configured_paths(preset: Preset) -> list[Path]:
    """Paths the preset names, including ones load_order skips because the file is missing."""
    paths: list[Path] = []
    iwad = getattr(preset, "iwad", None)
    if isinstance(iwad, Path):
        paths.append(iwad)
    for attr in ("mappacks", "mods"):
        for item in getattr(preset, attr, None) or []:
            if isinstance(item, Path):
                paths.append(item)
    return paths


def preset_offline(preset: Preset) -> bool:
    return any(volume_unavailable(path) for path in configured_paths(preset))


def invalidate_missing(present_keys: set[str]) -> None:
    try:
        d = _assets_dir()
        for p in d.glob("*.json"):
            if _key_from_filename(p.name) not in present_keys:
                try:
                    p.unlink()
                except OSError:
                    pass
        with _INDEX_LOCK:
            _clear_index()
    except Exception:
        pass


def prune(max_bytes: int = 512 * 1024 * 1024) -> None:
    try:
        d = _assets_dir()
        files = []
        for p in d.glob("*.json"):
            try:
                st = p.stat()
                files.append((st.st_atime, st.st_size, p))
            except OSError:
                continue
        files.sort(key=lambda x: x[0])  # oldest first
        total = sum(f[1] for f in files)
        for _, sz, p in files:
            if total <= max_bytes:
                break
            try:
                p.unlink()
                total -= sz
            except OSError:
                pass
        with _INDEX_LOCK:
            _clear_index()
    except Exception:
        pass
