"""Power-user tunables in settings.ini: defaults, comments, env overrides, and missing-key backfill."""
from couch_doom import ui
from couch_doom.state import State


def test_tunables_round_trip_and_validate(tmp_path):
    path = tmp_path / "settings.ini"
    path.write_text(
        "[general]\n"
        "language = en\n"
        "language_source = menu\n"
        "attract_seconds = 45\n"
        "attract_music = off\n"
        "idle_fps = 15\n"
        "renderer = software\n"
        "show_fps = true\n",
        encoding="utf-8",
    )
    s = State(path)
    assert s.attract_seconds == 45
    assert s.attract_music == "off"
    assert s.idle_fps == 15
    assert s.renderer == "software"
    assert s.show_fps is True

    # Invalid values fall back safely
    path.write_text(
        "[general]\n"
        "language = en\n"
        "language_source = menu\n"
        "attract_seconds = -5\n"
        "attract_music = loud\n"
        "idle_fps = nope\n"
        "renderer = vulkan\n"
        "show_fps = maybe\n",
        encoding="utf-8",
    )
    s2 = State(path)
    assert s2.attract_seconds == 120
    assert s2.attract_music == "slide"
    assert s2.idle_fps == 30
    assert s2.renderer == "auto"
    assert s2.show_fps is False


def test_existing_valid_ini_backfills_missing_tunables(tmp_path):
    path = tmp_path / "settings.ini"
    path.write_text(
        "[general]\n"
        "language = en\n"
        "language_source = menu\n"
        "music = true\n",
        encoding="utf-8",
    )
    State(path)
    text = path.read_text(encoding="utf-8")
    for key in ("attract_seconds = 120", "attract_music = slide", "idle_fps = 30", "renderer = auto", "show_fps = false"):
        assert key in text
    assert "COUCHDOOM_ATTRACT_SECONDS" in text
    assert "COUCHDOOM_ATTRACT_MUSIC" in text
    assert "COUCHDOOM_IDLE_FPS" in text
    assert "COUCHDOOM_RENDERER" in text
    assert "COUCHDOOM_SHOW_FPS" in text


def test_env_vars_override_state_defaults(monkeypatch):
    monkeypatch.delenv("COUCHDOOM_IDLE_FPS", raising=False)
    monkeypatch.delenv("COUCHDOOM_SHOW_FPS", raising=False)
    monkeypatch.delenv("COUCHDOOM_RENDERER", raising=False)

    assert ui.idle_fps(12) == 12
    assert ui.show_fps(True) is True
    assert ui._effective_use_gpu("software") is False
    assert ui._effective_use_gpu("gpu") is True

    monkeypatch.setenv("COUCHDOOM_IDLE_FPS", "0")
    monkeypatch.setenv("COUCHDOOM_SHOW_FPS", "0")
    monkeypatch.setenv("COUCHDOOM_RENDERER", "gpu")
    monkeypatch.setenv("COUCHDOOM_ATTRACT_MUSIC", "keep")
    assert ui.idle_fps(12) == 0
    assert ui.show_fps(True) is False
    assert ui._effective_use_gpu("software") is True
    assert ui.attract_music("slide") == "keep"
    monkeypatch.setenv("COUCHDOOM_ATTRACT_MUSIC", "bogus")
    assert ui.attract_music("off") == "off"
