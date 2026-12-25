from pathlib import Path

from couch_doom import whats_new
from couch_doom.state import State

LOG = """# Changelog

Intro line that is not a release.

**New in 1.3.0**

- Third, with `code` and [a link](https://example.com).

**New in 1.2.1**

- Second.
- Second again.

**New in 1.2.0**

- First.
"""


def _log(tmp_path: Path) -> Path:
    path = tmp_path / "CHANGELOG.md"
    path.write_text(LOG, encoding="utf-8")
    return path


def test_sections_read_every_release_as_plain_text():
    assert whats_new.sections(LOG) == [
        ("1.3.0", ["Third, with code and a link."]),
        ("1.2.1", ["Second.", "Second again."]),
        ("1.2.0", ["First."]),
    ]


def test_since_lists_every_skipped_release_newest_first():
    assert [v for v, _ in whats_new.since(LOG, "1.2.0", "1.3.0")] == ["1.3.0", "1.2.1"]


def test_since_without_a_previous_version_is_only_the_current_release():
    assert [v for v, _ in whats_new.since(LOG, None, "1.3.0")] == ["1.3.0"]


def test_pending_after_an_update(tmp_path):
    found = whats_new.pending("1.2.0", True, "1.3.0", _log(tmp_path))
    assert found and found["previous"] == "1.2.0" and len(found["sections"]) == 2


def test_pending_is_quiet_on_a_fresh_install_and_on_the_same_or_older_version(tmp_path):
    path = _log(tmp_path)
    assert whats_new.pending(None, False, "1.3.0", path) is None
    assert whats_new.pending("1.3.0", True, "1.3.0", path) is None
    assert whats_new.pending("1.4.0", True, "1.3.0", path) is None


def test_pending_without_a_changelog_is_quiet(tmp_path):
    assert whats_new.pending("1.2.0", True, "1.3.0", tmp_path / "missing.md") is None


def test_state_remembers_the_seen_version(tmp_path):
    path = tmp_path / "settings.ini"
    first = State(path)
    assert first.seen_version is None and not first.returning
    first.set_seen_version("1.2.4")
    again = State(path)
    assert again.seen_version == "1.2.4" and again.returning


def test_whats_new_screen_shows_all_notes_and_scrolls():
    from types import SimpleNamespace
    import pygame
    from couch_doom.gamepad import Action
    from couch_doom.ui import App

    pygame.init()
    app = App.__new__(App)
    app.w, app.h, app.s = 1280, 720, 720 / 1080
    app.margin, app.footer_h = int(56 * app.s), int(64 * app.s)
    app._fonts = {}
    app.mode = "whatsnew"
    app.whats_new_scroll = 0.0
    app.whats_new_view = 0.0
    app.input = SimpleNamespace(pad_mode=False, left_y=0.0, right_y=0.0)
    app.whats_new = {
        "version": "1.4.0",
        "previous": "1.2.0",
        "sections": [
            ("1.4.0", [f"Feature {i} in 1.4.0 with enough text to wrap nicely." for i in range(1, 13)]),
            ("1.3.0", [f"Fix {i} in 1.3.0." for i in range(1, 11)]),
        ],
    }

    _, body, rows, heights, total = app._whats_new_metrics()
    note_rows = [text for kind, text in rows if kind == "note"]
    assert len(note_rows) >= 22  # far past the old 5-note cap
    assert any("Feature 12 in 1.4.0" in line for line in note_rows)
    assert any("Fix 10 in 1.3.0" in line for line in note_rows)
    assert total == sum(heights)
    assert total > body.height

    max_scroll = app._whats_new_max_scroll()
    assert max_scroll == total - body.height
    app._on_whats_new_action(Action.DOWN)
    assert app.whats_new_scroll > 0
    app._on_whats_new_action(Action.PAGE_DOWN)
    assert app.whats_new_scroll <= max_scroll
    app._on_whats_new_action(Action.UP)
    assert app.whats_new_scroll < max_scroll


def test_history_has_every_release_up_to_this_one(tmp_path):
    path = _log(tmp_path)
    assert [v for v, _ in whats_new.history("1.3.0", path)] == ["1.3.0", "1.2.1", "1.2.0"]
    assert [v for v, _ in whats_new.history("1.2.1", path)] == ["1.2.1", "1.2.0"]
    assert whats_new.history("1.3.0", tmp_path / "missing.md") == []


def test_every_release_since_1_4_0_is_translated_into_every_language():
    """A release needs its notes in locales/release_notes/<language>.json, one entry per bullet, before it goes out."""
    from couch_doom import __version__, i18n
    from couch_doom.update import parse_version

    releases = [(v, n) for v, n in whats_new.history(__version__) if parse_version(v) >= (1, 4, 0)]
    assert releases[0][0] == __version__
    for code in sorted(i18n.LANGUAGE_CODES - {"en"}):
        i18n.set_language(code)
        for version, notes in releases:
            translation = whats_new.translated(version, notes)
            assert translation != notes, f"{code} lacks {version}, or has another number of notes"
            for ours, theirs in zip(notes, translation):
                for name in ("CouchDoom", "RetroDECK", "UZDoom", "ENDOOM", "state/settings.ini", "LB", "GITHUB", "SIGIL"):
                    assert name not in ours or name in theirs, f"{code} {version}: {name} in {theirs!r}"


def test_a_translation_out_of_step_falls_back_to_english():
    from couch_doom.update import in_step
    assert in_step(["uno", "dos"], ["one", "two"]) == ["uno", "dos"]
    for bad in (None, ["uno"], ["uno", ""], ["uno", 2], "ab"):
        assert in_step(bad, ["one", "two"]) == ["one", "two"]


def test_help_switches_between_the_guide_and_the_release_notes():
    from types import SimpleNamespace
    from couch_doom.gamepad import Action
    from couch_doom.ui import App

    app = App.__new__(App)
    app.input = SimpleNamespace(pad_mode=True, left_y=0.0, right_y=0.0)
    app._sound = lambda _name: None
    app._open_help(1.0)
    app.help_scroll = 50.0
    app._on_help_action(Action.NEXT_SECTION)
    assert (app.mode, app.help_tab, app.help_scroll) == ("help", 1, 0.0)
    app._on_help_action(Action.LEFT)
    assert (app.help_tab, app.help_scroll) == (0, 50.0)


def test_update_notice_reads_the_new_release_in_the_players_language(monkeypatch):
    from couch_doom import update

    monkeypatch.setattr(update, "_fetch_notes", lambda tag, language: {"1.6.0": [f"{tag} {language}"]})
    assert update._in_language("v1.6.0", "1.6.0", ["One."], "es") == ["v1.6.0 es"]
    assert update._in_language("v1.6.0", "1.6.0", ["One.", "Two."], "es") == ["One.", "Two."]

    def missing(tag, language):
        raise OSError("404")
    monkeypatch.setattr(update, "_fetch_notes", missing)
    assert update._in_language("v1.6.0", "1.6.0", ["One."], "es") == ["One."]


def test_update_notice_follows_a_language_change(monkeypatch):
    from concurrent.futures import Future
    from http.client import IncompleteRead
    from couch_doom import i18n, ui, update

    monkeypatch.setattr(update, "disabled", lambda: False)
    monkeypatch.setattr(update, "_fetch_all", lambda: [])
    monkeypatch.setattr(update, "_fetch_latest", lambda: {
        "tag_name": "v9.0.0", "html_url": "https://github.com/x", "body": "**New in 9.0.0**\n- One.\n"})

    def fetch(tag, language):
        if language == "fr":
            raise IncompleteRead(b"")  # not an OSError
        return {"9.0.0": [f"{tag} {language}"]}
    monkeypatch.setattr(update, "_fetch_notes", fetch)
    waiting = []

    class Pool:
        def submit(self, call, *args):
            job = Future()
            waiting.append(lambda: job.set_result(call(*args)))
            return job
    app = ui.App.__new__(ui.App)
    app.update_offer = info = update.check("1.0.0")
    app.update_notes_job = app.update_install_job = None
    app.update_pool = Pool()
    app._keep_update_notes_in_language()
    assert (info["notes"], waiting) == (["One."], [])

    i18n.set_language("es")
    app._keep_update_notes_in_language()
    i18n.set_language("de")  # changed again before the Spanish notes arrive
    app._keep_update_notes_in_language()
    assert len(waiting) == 1
    waiting.pop()()
    app._keep_update_notes_in_language()
    waiting.pop()()
    app._keep_update_notes_in_language()
    assert (info["notes"], waiting) == (["v9.0.0 de"], [])

    i18n.set_language("fr")
    app._keep_update_notes_in_language()
    waiting.pop()()
    app._keep_update_notes_in_language()
    assert (info["notes"], waiting) == (["One."], [])  # English, and it doesn't ask again every frame

    i18n.set_language("es")
    app._keep_update_notes_in_language()
    app.update_notes_job.set_exception(RuntimeError("unexpected"))
    app._keep_update_notes_in_language()
    assert (info["notes"], app.update_notes_job) == (["One."], None)


def test_update_notice_names_the_skipped_releases(monkeypatch):
    from http.client import IncompleteRead
    from couch_doom import ui, update

    tags = ["v1.6.0", "v1.5.0", "v1.4.2", "v1.4.1", "v1.4.0"]
    releases = [{"tag_name": tag} for tag in tags] + [{"tag_name": "v1.5.5", "prerelease": True}]
    monkeypatch.setattr(update, "_fetch_all", lambda: releases)
    assert update._between("1.4.1", "1.6.0") == ["1.4.2", "1.5.0"]
    assert update._between("1.5.0", "1.6.0") == []
    assert ui.update_also({"between": []}) == ""
    assert "1.4.2, 1.5.0" in ui.update_also({"between": ["1.4.2", "1.5.0"]})
    assert "1.4.1 – 1.6.0" in ui.update_also({"between": ["1.4.1", "1.4.2", "1.5.0", "1.6.0"]})

    for error in (OSError("offline"), IncompleteRead(b"")):
        def offline(error=error):
            raise error
        monkeypatch.setattr(update, "_fetch_all", offline)
        monkeypatch.setattr(update, "_fetch_latest", offline)
        assert update._between("1.4.1", "1.6.0") == []
        assert update.check("1.4.1", force=True) is None


def test_bold_stays_in_the_notes_and_other_markup_goes():
    from couch_doom.update import bold_only, whats_new as from_release

    assert bold_only("**Fixed**: `a.ini` and [a *link*](https://example.com).") == "**Fixed**: a.ini and a link."
    assert bold_only("**`cache_dir`** moved") == "**cache_dir** moved"
    assert bold_only("A stray ** here") == "A stray  here"
    assert from_release("**New in 2.0.0**\n\n- **Fixed**: one.\n", "2.0.0") == ["**Fixed**: one."]


def test_every_translation_marks_the_same_bullets_in_bold():
    import json
    from couch_doom.i18n import LOCALES_DIR

    english = dict(whats_new.sections(whats_new.CHANGELOG.read_text(encoding="utf-8")))
    for notes in english.values():
        assert all(note.count("**") % 2 == 0 for note in notes)
    for path in (LOCALES_DIR / "release_notes").glob("*.json"):
        for version, notes in json.loads(path.read_text(encoding="utf-8")).items():
            assert [n.count("**") for n in notes] == [n.count("**") for n in english[version]], f"{path.stem} {version}"


def test_older_copies_get_this_release_without_asterisks():
    """1.4.1 to 1.4.5 read locales/notes at the new release's tag. packaging/plain_notes.py writes it."""
    import json
    import runpy
    from couch_doom import __version__
    from couch_doom.config import PROJECT_ROOT
    from couch_doom.i18n import LOCALES_DIR

    plain = runpy.run_path(str(PROJECT_ROOT / "packaging" / "plain_notes.py"))["plain"]
    paths = sorted((LOCALES_DIR / "release_notes").glob("*.json"))
    assert len(paths) == len(list((LOCALES_DIR / "notes").glob("*.json"))) > 30
    for path in paths:
        old = json.loads((LOCALES_DIR / "notes" / path.name).read_text(encoding="utf-8"))
        assert old == plain(json.loads(path.read_text(encoding="utf-8")), __version__), f"run packaging/plain_notes.py: {path.stem}"
        assert "*" not in "".join(old[__version__])


def test_a_bold_phrase_continues_on_the_next_line():
    from couch_doom.scriptfont import wrap_bold

    def two_words(text):
        words = text.split()
        return [" ".join(words[i:i + 2]) for i in range(0, len(words), 2)]
    assert wrap_bold("**one two three** four five", two_words) == ["**one two**", "**three** four", "five"]
    assert wrap_bold("**修复**：好", lambda text: [text[:3], text[3:]]) == ["**修**", "**复**：好"]
    assert wrap_bold("plain words here", two_words) == ["plain words", "here"]


def test_notes_wrap_inside_the_width_in_every_script():
    import json
    import pygame
    from couch_doom.i18n import LOCALES_DIR
    from couch_doom.ui import App

    pygame.init()
    app = App.__new__(App)
    app.s, app._fonts = 720 / 1080, {}
    font = app._notes_font(23)
    prefix = font.size("•  ")[0]
    for code in ("ar", "ja", "ko", "ru", "th", "zh_CN", "de"):
        notes = json.loads((LOCALES_DIR / "release_notes" / f"{code}.json").read_text(encoding="utf-8"))["1.4.3"]
        for width in (90, 400):
            for note in notes:
                lines = app._wrap_note(note, font, width)
                assert all(line.count("**") % 2 == 0 for line in lines)
                joined = "".join(line[3:] for line in lines).replace("*", "").replace(" ", "")
                assert joined == note.replace("*", "").replace(" ", "")
                if width == 400:
                    assert all(font.render(line, True, (255, 255, 255)).get_width() <= width + prefix + 4 for line in lines), code
