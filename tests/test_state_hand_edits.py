"""settings.ini after a player edited it by hand: other encodings, typos, and names that look like comments."""
import pytest

from couch_doom import log
from couch_doom.state import DAMAGED_COPY, State


@pytest.fixture
def ini(tmp_path, monkeypatch):
    monkeypatch.setattr(log, "LOG_FILE", tmp_path / "test.log")
    path = tmp_path / "settings.ini"
    state = State(path)
    state.set_language("es")
    state.toggle_favorite("Fav A")
    return path


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_any_editor_encoding_is_read(ini, encoding):
    ini.write_bytes(ini.read_text("utf-8").replace("Fav A", "Señor\n    Fav A").encode(encoding))
    state = State(ini)
    assert state.favorites == ["Señor", "Fav A"] and state.language == "es"
    state.set_music(False)
    assert State(ini).favorites == ["Señor", "Fav A"]
    assert not ini.with_name(DAMAGED_COPY).exists()


def test_old_code_page_does_not_crash(ini):
    ini.write_bytes(ini.read_text("utf-8").replace("Fav A", "Se\xf1or\n    Fav A").encode("latin-1"))
    state = State(ini)
    assert "Fav A" in state.favorites and state.language == "es"


@pytest.mark.parametrize("old, new", [("music = true", "music = true\nmusic = false"), ("[history]", "oops\n[history]")])
def test_a_typo_costs_one_line_and_leaves_a_copy(ini, old, new):
    text = ini.read_text("utf-8").replace(old, new, 1)
    ini.write_text(text, encoding="utf-8")
    state = State(ini)
    assert state.favorites == ["Fav A"] and state.language == "es"
    state.set_seen_version("9.9.9")  # what the first launch after an update does
    assert State(ini).favorites == ["Fav A"]
    assert ini.with_name(DAMAGED_COPY).read_text("utf-8") == text


def test_an_unreadable_file_is_copied_before_it_is_replaced(ini):
    ini.write_text("not settings at all", encoding="utf-8")
    state = State(ini)
    assert ini.read_text("utf-8") == "not settings at all"
    state.set_music(False)
    assert ini.with_name(DAMAGED_COPY).read_text("utf-8") == "not settings at all"
    assert State(ini).music is False


def test_names_that_look_like_comments_survive(ini):
    state = State(ini)
    for name in ("#1 Doom", ";semi", "[brackets]", "a = b"):
        state.toggle_favorite(name)
    assert State(ini).favorites == ["Fav A", "#1 Doom", ";semi", "[brackets]", "a = b"]
