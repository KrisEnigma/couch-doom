"""How long, how often and when each preset was played, kept in state/playtime.json.

Keyed by preset name, like favorites and history. Only sessions that weren't an engine failing at startup count.
Reading or writing the file never raises: a stats file must not stop a game from launching or the list from opening.
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import log
from .atomic import replace_when_free
from .i18n import t

FILE_NAME = "playtime.json"


@dataclass(frozen=True)
class Stats:
    seconds: float
    launches: int
    last: float  # epoch seconds of the last session's end


class Playtime:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Stats] = {}
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            log.write("play time unreadable", f"{self.path}: {exc}")
            return
        if not isinstance(raw, dict):
            return
        for name, entry in raw.items():
            if not isinstance(name, str) or not isinstance(entry, dict):
                continue
            try:
                stats = Stats(float(entry.get("seconds", 0)), int(entry.get("launches", 0)), float(entry.get("last", 0)))
            except (TypeError, ValueError):
                continue
            if stats.seconds >= 0 and stats.launches > 0:
                self._data[name] = stats

    def get(self, name: str) -> Stats | None:
        with self._lock:
            return self._data.get(name)

    def record(self, name: str, seconds: float, now: float | None = None) -> Stats:
        """Add one session and save. Returns the preset's new totals."""
        with self._lock:
            old = self._data.get(name)
            stats = Stats((old.seconds if old else 0.0) + max(0.0, seconds), (old.launches if old else 0) + 1,
                          time.time() if now is None else now)
            self._data[name] = stats
            snapshot = {k: {"seconds": round(v.seconds, 1), "launches": v.launches, "last": round(v.last)}
                        for k, v in self._data.items()}
        self._save(snapshot)
        return stats

    def _save(self, snapshot: dict) -> None:
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
            replace_when_free(tmp, self.path)
        except OSError as exc:
            log.write("play time not saved", f"{self.path}: {exc}")
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def duration(seconds: float) -> str:
    """'under a minute', '12 min', '3 h', '3 h 5 min', in the current language."""
    minutes = int(seconds // 60)
    if minutes < 1:
        return t("stats.under_minute")
    hours, minutes = divmod(minutes, 60)
    if not hours:
        return t("stats.minutes", m=minutes)
    if not minutes:
        return t("stats.hours_even", h=hours)
    return t("stats.hours", h=hours, m=minutes)


def when(last: float, now: float | None = None) -> str:
    """'today', 'yesterday', 'N days ago' within a month, else the date, by the local calendar."""
    now = time.time() if now is None else now
    day = time.localtime(last)
    today = time.localtime(now)
    days = (_ordinal(today) - _ordinal(day))
    if days <= 0:
        return t("stats.today")
    if days == 1:
        return t("stats.yesterday")
    if days < 31:
        return t("stats.days_ago", n=days)
    return time.strftime("%Y-%m-%d", day)


def _ordinal(moment: time.struct_time) -> int:
    from datetime import date

    return date(moment.tm_year, moment.tm_mon, moment.tm_mday).toordinal()


def summary(stats: Stats | None, now: float | None = None) -> str:
    """'Played 3 h 5 min · last played yesterday', or '' for a preset never played here."""
    if stats is None or stats.launches <= 0:
        return ""
    return t("stats.summary", time=duration(stats.seconds), when=when(stats.last, now))
