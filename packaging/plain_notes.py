"""Write locales/notes/<language>.json from locales/release_notes: this release's notes without their bold.

CouchDoom 1.4.1 to 1.4.4 read a newer release's notes from locales/notes at its tag and show them as they are,
asterisks included. Newer copies read release_notes. Run this after changing a release's translated notes.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCALES = ROOT / "src" / "couch_doom" / "locales"


def plain(source: dict[str, list[str]], version: str) -> dict[str, list[str]]:
    return {version: [note.replace("**", "") for note in source[version]]}


def main() -> None:
    version = re.search(r'__version__ = "([^"]+)"', (ROOT / "src" / "couch_doom" / "__init__.py").read_text(encoding="utf-8"))[1]
    (LOCALES / "notes").mkdir(exist_ok=True)
    for path in sorted((LOCALES / "release_notes").glob("*.json")):
        notes = plain(json.loads(path.read_text(encoding="utf-8")), version)
        text = json.dumps(notes, ensure_ascii=False, indent=2) + "\n"
        (LOCALES / "notes" / path.name).write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
