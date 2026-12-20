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
