"""Persistent selection and encoded-stream caches for title music."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from hashlib import sha256
from pathlib import Path
from typing import Collection, Sequence

from .archive import ArchiveSource
from .atomic import replace_when_free
from .cache_paths import cache_dir

MAX_STREAM_BYTES = 256 * 1024 * 1024
MANIFEST_VERSION = 1
FINDER_VERSION = 1
LEVEL_VERSION = 1  # bump when the loudness measurement changes
STALE_PART_SECONDS = 24 * 60 * 60
# The index folder holds one small manifest per preset and is only visited to clear abandoned .part files, so a
# big library's thousands of manifests are walked once in a while instead of on every track change.
INDEX_SWEEP_SECONDS = 60 * 60
_LOCK = threading.RLock()
_index_swept = float("-inf")


def music_dir() -> Path:
    path = cache_dir() / "music"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _index_dir() -> Path:
    path = music_dir() / "index"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _manifest_path(key: str) -> Path:
    return _index_dir() / f"{sha256(key.encode('utf-8', 'replace')).hexdigest()}.json"


def selection_key(asset_key: str, iwad: Path | None = None, files: Sequence[Path] = ()) -> str:
    """Key a finder result by the existing preset key and every actual music-finder input."""
    parts = [asset_key, str(FINDER_VERSION)]
    for label, path in ([('iwad', iwad)] if iwad else []) + [('file', path) for path in files]:
        try:
            stat = path.stat()
            parts.append(f"{label}:{path.resolve()}:{stat.st_mtime_ns}:{stat.st_size}")
        except OSError:
            parts.append(f"{label}:{path.resolve()}")
    return sha256("\0".join(parts).encode("utf-8", "replace")).hexdigest()


def get_selection(key: str) -> tuple[bool, dict | None]:
    with _LOCK:
        try:
            path = _manifest_path(key)
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION or not isinstance(data.get("result"), dict):
                return False, None
            try:
                os.utime(path, None)
            except OSError:
                pass
            return True, data["result"]
        except (OSError, ValueError, TypeError):
            return False, None


def put_selection(key: str, result: dict) -> None:
    _write_json(_manifest_path(key), {"version": MANIFEST_VERSION, "result": result})


def _write_json(path: Path, data: dict) -> None:
    temp_path: Path | None = None
    with _LOCK:
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                             prefix=path.name + ".", suffix=".part", delete=False) as f:
                temp_path = Path(f.name)
                json.dump(data, f, separators=(",", ":"))
                f.flush()
                os.fsync(f.fileno())
            replace_when_free(temp_path, path)
            temp_path = None
        except Exception:
            if temp_path:
                temp_path.unlink(missing_ok=True)
            raise


def _level_path(stream: Path) -> Path:
    return stream.with_suffix(".json")


def get_level(stream: Path) -> tuple[float, float] | None:
    """The peak and loudness measured for a cached stream; its file name already identifies the exact track."""
    with _LOCK:
        try:
            data = json.loads(_level_path(stream).read_text(encoding="utf-8"))
            return (float(data["peak"]), float(data["loudness"])) if data["version"] == LEVEL_VERSION else None
        except (OSError, ValueError, TypeError, KeyError):
            return None


def put_level(stream: Path, peak: float, loudness: float) -> None:
    _write_json(_level_path(stream), {"version": LEVEL_VERSION, "peak": peak, "loudness": loudness})


def invalidate_selections(present_keys: set[str]) -> None:
    """Remove manifests whose base preset/input key is no longer present."""
    active = {_manifest_path(key).name for key in present_keys}
    try:
        for path in _index_dir().glob("*.json"):
            if path.name not in active:
                try:
                    path.unlink()
                except OSError:
                    pass
    except OSError:
        pass


def _stream_path(source: ArchiveSource, suffix: str) -> Path:
    suffix = suffix.lower().lstrip(".")
    if suffix not in {"ogg", "mp3", "flac", "wav", "it", "xm", "s3m", "mod"}:
        raise ValueError(f"unsupported stream suffix: {suffix}")
    return music_dir() / f"{source.identity}.{suffix}"


def cache_stream(source: ArchiveSource, suffix: str, cancel: threading.Event,
                 protected: Collection[Path] = ()) -> Path:
    path = _stream_path(source, suffix)
    with _LOCK:
        if path.is_file():
            try:
                if path.stat().st_size == source.size:
                    os.utime(path, None)
                    prune({*protected, path})
                    return path
            except OSError:
                pass
            path.unlink(missing_ok=True)
        if cancel.is_set():
            raise InterruptedError("music cache population cancelled")
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile("wb", dir=path.parent, prefix=path.name + ".", suffix=".part",
                                             delete=False) as f:
                temp_path = Path(f.name)
                copied = source.copy_to(f, cancel)
                f.flush()
                os.fsync(f.fileno())
            if copied != source.size or temp_path.stat().st_size != source.size:
                raise OSError(f"incomplete music extraction: expected {source.size}, copied {copied}")
            if cancel.is_set():
                raise InterruptedError("music cache population cancelled")
            replace_when_free(temp_path, path)
            temp_path = None
            prune({*protected, path})
            return path
        except Exception:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise


def prune(protected: Collection[Path] = (), max_bytes: int | None = None) -> None:
    """Evict by atime toward the cap; protected in-use files may temporarily exceed it."""
    global _index_swept
    with _LOCK:
        cap = MAX_STREAM_BYTES if max_bytes is None else max_bytes
        keep = {p.resolve() for p in protected}
        now = time.time()
        try:
            directory = music_dir()
            files = []
            folders = [directory]
            if time.monotonic() - _index_swept >= INDEX_SWEEP_SECONDS:
                _index_swept = time.monotonic()
                folders.append(_index_dir())
            for folder in folders:
                for path in folder.iterdir():
                    if not path.is_file():
                        continue
                    try:
                        stat = path.stat()
                        if path.name.endswith(".part"):
                            if now - stat.st_mtime > STALE_PART_SECONDS:
                                path.unlink(missing_ok=True)
                            continue
                        if folder == directory and path.suffix.lower() != ".json":
                            files.append((stat.st_atime, stat.st_size, path))
                    except OSError:
                        continue
            total = sum(size for _, size, _ in files)
            for _, size, path in sorted(files, key=lambda row: row[0]):
                if total <= cap:
                    break
                try:
                    if path.resolve() in keep:
                        continue
                    path.unlink()
                    total -= size
                    _level_path(path).unlink(missing_ok=True)
                except OSError:
                    pass
        except OSError:
            pass
