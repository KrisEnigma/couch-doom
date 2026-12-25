import json
import re
from pathlib import Path

import pytest

from couch_doom.i18n import LANGUAGES, LOCALES_DIR

DOC = Path(__file__).parents[1] / "docs" / "translation-terms.md"
ROWS = {cells[0]: cells for line in DOC.read_text(encoding="utf-8").splitlines()
        if re.match(r"\| \w+ \|", line) and (cells := [c.strip() for c in line.strip("|").split("|")])[0] != "Code"}


def _texts(value):
    return [value] if isinstance(value, str) else [t for v in (value.values() if isinstance(value, dict) else value) for t in _texts(v)]


def test_every_language_has_its_terms():
    assert set(ROWS) == {code for code, _ in LANGUAGES} - {"en"}


@pytest.mark.parametrize("code", ROWS)
def test_the_catalog_uses_the_terms(code):
    _, preset, launcher, engine, attract, music, art, _ = ROWS[code]
    catalog = json.loads((LOCALES_DIR / f"{code}.json").read_text(encoding="utf-8"))
    notes = json.loads((LOCALES_DIR / "release_notes" / f"{code}.json").read_text(encoding="utf-8"))
    assert catalog["menu.attract"] == attract
    assert catalog["menu.music"] == music
    if "preset" not in preset.lower():
        assert not [t for t in _texts([catalog, notes]) if "preset" in re.sub(r"\{\w+\}", "", t).lower()]
    whole = " ".join(_texts(catalog)).lower()
    stem = lambda word: word.lower()[:max(2, len(word) * 2 // 3)]  # endings change with the case
    assert [w for w in (preset, launcher, engine) if stem(w) not in whole] == []
    assert [w for w in art.split() if stem(w) not in whole] == []
