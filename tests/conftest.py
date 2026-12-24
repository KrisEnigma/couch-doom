import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from couch_doom import i18n, update


@pytest.fixture(autouse=True)
def _no_release_list(monkeypatch):
    """Tests that fake the latest release must not ask GitHub for the others."""
    monkeypatch.setattr(update, "_fetch_all", lambda: [])


@pytest.fixture(autouse=True)
def _english_ui():
    """The catalog is process-wide; a test that switches language must not leak it into the next."""
    i18n.set_language("en")
    yield
    i18n.set_language("en")
