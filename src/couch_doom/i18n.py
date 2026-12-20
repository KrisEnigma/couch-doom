"""In-process UI catalogs. English is the source of truth and the fallback."""
from __future__ import annotations

import json
import locale
import sys
from pathlib import Path

from .config import FROZEN, PACKAGE_DIR

# Packaged builds keep catalogs next to assets under _MEIPASS; source/pip keep them beside this module.
LOCALES_DIR = Path(sys._MEIPASS) / "locales" if FROZEN else PACKAGE_DIR / "locales"
LANGUAGES = [
    ("en", "lang.en"),
    ("es", "lang.es"),
    ("pt_BR", "lang.pt_BR"),
    ("fr", "lang.fr"),
    ("de", "lang.de"),
    ("it", "lang.it"),
    ("pl", "lang.pl"),
    ("nl", "lang.nl"),
    ("sv", "lang.sv"),
    ("cs", "lang.cs"),
    ("tr", "lang.tr"),
    ("hu", "lang.hu"),
    ("ru", "lang.ru"),
    ("uk", "lang.uk"),
    ("bg", "lang.bg"),
    ("el", "lang.el"),
    ("da", "lang.da"),
    ("fi", "lang.fi"),
    ("nb", "lang.nb"),
    ("ro", "lang.ro"),
    ("sk", "lang.sk"),
    ("id", "lang.id"),
    ("vi", "lang.vi"),
    ("th", "lang.th"),
    ("ja", "lang.ja"),
    ("ko", "lang.ko"),
    ("zh_CN", "lang.zh_CN"),
    ("zh_TW", "lang.zh_TW"),
    ("ar", "lang.ar"),
    ("ca", "lang.ca"),
    ("hr", "lang.hr"),
    ("sl", "lang.sl"),
]
LANGUAGE_CODES = {code for code, _ in LANGUAGES}

_catalog: dict[str, str] = {}
_english: dict[str, str] = {}
_current = "en"


def load_catalog(code: str) -> dict[str, str]:
    path = LOCALES_DIR / f"{code}.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}


def set_language(code: str) -> str:
    global _catalog, _english, _current
    if not _english:
        _english = load_catalog("en")
    code = code if code in LANGUAGE_CODES else "en"
    _current = code
    _catalog = _english if code == "en" else {**_english, **load_catalog(code)}
    return _current


def current_language() -> str:
    return _current


def t(key: str, **kwargs) -> str:
    template = _catalog.get(key) or _english.get(key) or key
    if kwargs:
        try:
            return template.format_map(kwargs)
        except (KeyError, ValueError):
            return template
    return template


class Message:
    """A catalog string made before it is shown (problems found while reading presets): str() reads it in
    whatever language is current then, so switching language mid-session updates it too."""

    __slots__ = ("key", "args")

    def __init__(self, key: str, **kwargs) -> None:
        self.key, self.args = key, kwargs

    def __str__(self) -> str:
        return t(self.key, **self.args)

    def __repr__(self) -> str:
        return f"Message({self.key!r}, {self.args!r})"

    def __eq__(self, other) -> bool:
        return isinstance(other, Message) and (self.key, self.args) == (other.key, other.args)

    def __hash__(self) -> int:
        return hash((self.key, tuple(sorted(self.args.items()))))


class OrList:
    """Names joined as "A, B or C" in the language current when it is shown."""

    __slots__ = ("items",)

    def __init__(self, items) -> None:
        self.items = list(dict.fromkeys(items))

    def __str__(self) -> str:
        if len(self.items) <= 1:
            return "".join(self.items)
        return t("list.or", first=", ".join(self.items[:-1]), last=self.items[-1])

    def __format__(self, spec: str) -> str:
        return format(str(self), spec)

    def __eq__(self, other) -> bool:
        return isinstance(other, OrList) and self.items == other.items

    def __hash__(self) -> int:
        return hash(tuple(self.items))


# Windows' getlocale() reports names like "Spanish_Chile" rather than "es_CL".
_ENGLISH_NAMES = {
    "english": "en", "spanish": "es", "portuguese": "pt_BR", "french": "fr",
    "german": "de", "italian": "it", "polish": "pl", "dutch": "nl",
    "swedish": "sv", "czech": "cs", "turkish": "tr", "hungarian": "hu",
    "russian": "ru", "ukrainian": "uk", "bulgarian": "bg", "greek": "el",
    "danish": "da", "finnish": "fi", "norwegian": "nb", "romanian": "ro",
    "slovak": "sk", "indonesian": "id", "vietnamese": "vi", "thai": "th",
    "japanese": "ja", "korean": "ko", "arabic": "ar",
    "catalan": "ca", "croatian": "hr", "slovenian": "sl",
}


def normalize_language_tag(tag: str | None) -> str:
    if not tag:
        return "en"
    raw = tag.replace("-", "_").split(".")[0]
    if raw in LANGUAGE_CODES:
        return raw
    lowered = raw.lower()
    primary = lowered.split("_", 1)[0]
    parts = lowered.split("_", 1)
    region = parts[1] if len(parts) > 1 else ""
    if primary in ("zh", "chinese") or lowered.startswith("chinese"):
        if region in ("tw", "hk", "mo", "hant") or "hant" in lowered or "traditional" in lowered:
            return "zh_TW"
        return "zh_CN"
    if primary in ("no", "nb", "nn", "norwegian"):
        return "nb"
    if primary in _ENGLISH_NAMES:
        return _ENGLISH_NAMES[primary]
    if primary == "pt":
        return "pt_BR"
    for code, _ in LANGUAGES:
        if code.lower() == primary or code.split("_", 1)[0].lower() == primary:
            return code
    return "en"


def _windows_ui_language() -> str | None:
    """The display language chosen in Windows Settings, which can differ from the regional format."""
    try:
        import ctypes
        langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except (AttributeError, OSError):
        return None
    return locale.windows_locale.get(langid)


def _macos_ui_language() -> str | None:
    """First entry of the macOS preferred languages; Finder launches get no LANG to read instead."""
    import subprocess
    try:
        out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        entry = line.strip().strip(",").strip('"')
        if entry and entry not in "()":
            return entry
    return None


def _environment_language() -> str | None:
    import os
    for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name, "").split(":")[0]
        if value and value not in ("C", "POSIX") and not value.startswith("C."):
            return value
    return None


def _locale_language() -> str | None:
    try:
        return locale.getlocale()[0]
    except (TypeError, ValueError):
        return None


def detect_system_language() -> str:
    getters = [_environment_language, _locale_language]
    if sys.platform == "win32":
        getters.insert(0, _windows_ui_language)
    elif sys.platform == "darwin":
        getters.insert(0, _macos_ui_language)
    for getter in getters:
        if tag := getter():
            return normalize_language_tag(tag)
    return "en"


set_language("en")
