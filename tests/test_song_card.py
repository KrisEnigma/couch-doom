"""The card that names a title track as it starts: a real name or none, and always where it comes from."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from couch_doom import ui
from couch_doom.music import midi_song, tagged_song


def _midi(*texts, kind=3):
    return b"MThd" + b"".join(b"\x00\xff" + bytes([kind, len(raw)]) + raw for raw in (
        text if isinstance(text, bytes) else text.encode() for text in texts))


@pytest.mark.parametrize(("texts", "song"), [
    (('"Entering Eternity"', "Composed by Jimmy for Eviternity project title screen"), ("Entering Eternity", "Jimmy")),
    (('"Emergence"', "Composed by Brayden Hart (AD_79); 2020-10-04", "cymbals"), ("Emergence", "Brayden Hart (AD_79)")),
    (('"It\'s Begin!"', "by Xaser Acheron", "for Legacy of Rust"), ("It's Begin!", "Xaser Acheron")),
    (('"To the country" by LVENdead',), ("To the country", "LVENdead")),
    (('"Harmony"',), ("Harmony", "")),
    ((b'"Caf\xe9"',), ("Café", "")),
    (("Slap Bass 1", "Distortion Guitar"), None),
    (("untitled", b"\x8d\x9f\x01"), None),
    (("QMUS2MID (C) S.Bacquet",), None),
])
def test_midi_song_takes_only_a_quoted_title(texts, song):
    assert midi_song(_midi(*texts)) == song


@pytest.mark.parametrize(("tags", "song"), [
    ({"title": "Vampire Killer", "artist": "Project"}, ("Vampire Killer", "Project")),
    ({"title": "D DM2TTL", "artist": "ASCIIMOV"}, ("", "ASCIIMOV")),
    ({"title": "Title"}, None),
    ({"title": "", "artist": "Someone"}, ("", "Someone")),
    ({}, None),
])
def test_tagged_song_ignores_lump_names(tags, song):
    assert tagged_song(tags) == song


def _card_app():
    app = ui.App.__new__(ui.App)
    app.music = SimpleNamespace(playing=None, want=None, song=None)
    app.theme, app.opts = SimpleNamespace(label=(1, 2, 3)), SimpleNamespace(presets=[SimpleNamespace(name="Sunlust", iwad=None, mods=[Path("sunlust.wad")], mappacks=[])])
    app._song_card = app._song_seen = None
    app._attract_active = False
    return app


def test_song_card_shows_once_per_track_and_leaves_with_it():
    app = _card_app()
    app._track_song(1.0)
    assert app._song_card is None

    app.music = SimpleNamespace(playing="a", want=1, song=("Emergence", "AD_79"), archive=None)
    app._track_song(2.0)
    card = app._song_card
    assert card.song == ("Emergence", "AD_79") and card.born == 2.0
    app._track_song(3.0)
    assert app._song_card is card

    app.music.playing = None  # moved on
    app._track_song(3.5)
    assert card.left == 3.5 and card.shown(3.5) == 1.0
    app._track_song(3.9)
    assert app._song_card is None


def test_song_card_credits_the_author_for_brutal_wolfenstein():
    assert ui._song_credit(None, Path("ZMC-BWV7.0.pk3"), []) == ("Wondering About My Loved Ones", ui.known.AUTHOR_ALIAS)


def test_song_card_names_the_game_when_the_file_says_too_little():
    app = _card_app()
    for when, archive, playing in ((1.0, "doom2.wad", "a"), (2.0, "sunlust.wad", "b")):  # no gap between them
        app.music = SimpleNamespace(playing=playing, want=1, song=None, archive=Path(archive))
        app._track_song(when)
    assert app._song_card.song == ("", "Sunlust") and app._song_card.born == 2.0


@pytest.mark.parametrize(("archive", "owner"), [
    ("BrutalThing-0.4.1.pk3", "Brutal Thing"),  # several presets add it, each with a name of its own
    ("doom2.wad", "DOOM II: Hell on Earth"),  # an add-on without music of its own
    ("base.wad", "Base Game"),  # the preset that is only that, not the one that adds to it
    ("solo.wad", "Solo Mod"),
    ("ProjectBrutality-0.4.1.pk3", "Project Brutality"),  # not "PB + DOOM", though only that preset loads it
    ("extra_guns.pk3", "extra guns"),
    ("my music.wad", "my music"),  # loaded next to something else: that preset's name covers both
    ("sigil_shreds.wad", "SIGIL"),
    ("elsewhere.wad", "elsewhere"),
])
def test_music_owner_is_where_the_track_comes_from(archive, owner):
    def preset(name, *files):
        return SimpleNamespace(name=name, iwad=Path("doom2.wad"), mods=[Path(f) for f in files], mappacks=[])

    presets = [preset("My favourite", "BrutalThing-0.4.1.pk3"), preset("My Doom II, but bloody", "BrutalThing-0.4.1.pk3"),
               preset("Solo Mod", "solo.wad"), preset("Some mod + my music", "mod.wad", "my music.wad"),
               preset("SIGIL + Shreds soundtrack", "sigil.wad", "sigil_shreds.wad"), preset("Base Game", "base.wad"),
               preset("PB + DOOM", "ProjectBrutality-0.4.1.pk3"), preset("Guns + DOOM", "extra_guns.pk3"), preset("Hard mode", "base.wad", "hard.wad")]
    assert ui._music_owner(Path(archive), presets) == owner


@pytest.mark.parametrize(("stem", "title"), [
    ("ProjectBrutality-0.4.1", "Project Brutality"), ("aaliens_v1_2", "aaliens"), ("DoomRL_Arsenal_1.1.5", "Doom RL Arsenal"),
    ("Abysm X - Dance of Blood - v1.0", "Abysm X - Dance of Blood"), ("scythe2", "scythe2"), ("1.2", "1.2"),
])
def test_file_title(stem, title):
    assert ui._file_title(stem) == title


@pytest.mark.parametrize(("song", "archive", "shown"), [
    (("Own Title", "Own Artist"), "tnt.wad", ("Own Title", "Own Artist")),  # the file knows best
    (None, "TNT.WAD", ("TNT Title", "Tom Mustaine")),
    (None, "doom2.wad", ("", "Robert Prince · DOOM II: Hell on Earth")),  # never given a name
    (("", "Bordyceps"), "vermis.pk3", ("", "Bordyceps · vermis")),
    (None, "AshesAfterglow1_16.pk3", ("", "John S. Weekley (PRIMEVAL) · Ashes: Afterglow")),
    (None, "other.wad", ("", "other")),
])
def test_song_credit(song, archive, shown):
    assert ui._song_credit(song, Path(archive), []) == shown


def test_known_title_music_always_names_someone():
    from couch_doom import known

    for key, (_title, artist) in known.TITLE_MUSIC.items():
        assert key == key.lower() and artist


def test_song_line_leaves_after_a_moment_and_the_idle_screen_settles():
    app = _card_app()
    app._idle_fps, app.hidden, app.quit_at, app._last_activity, app.input = 30, False, None, 0.0, None
    app.toast = app.drag = app.theme_from = app.menu_status = None
    app.art_jobs, app.art_render_jobs, app.logo_render_jobs, app.art_layers, app.rows, app.mode = {}, {}, {}, [], [], "list"
    app.music = SimpleNamespace(playing="a", want=1, song=("Emergence", "AD_79"), archive=None)
    app._track_song(10.0)
    assert not app._settled(12.0)  # it just came in
    app._track_song(60.0)
    assert app._song_card.shown(60.0) == 0.0 and app._settled(60.0)


def test_a_copy_of_doom_2s_track_is_credited_to_doom_2(tmp_path, monkeypatch):
    """Plutonia has Doom II's title track in it, and shares its rendering: neither may be named after the other."""
    import hashlib
    import struct
    import threading

    from couch_doom import music

    def wad(name, midi):
        path = tmp_path / name
        path.write_bytes(struct.pack("<4sii", b"IWAD", 1, 12 + len(midi)) + midi + struct.pack("<ii8s", 12, len(midi), b"D_DM2TTL"))
        return path

    def archive(path, ready):
        prepared = music._prepare(path, [], renderer, threading.Event(), ready, f"key-{path.name}")
        ready[prepared.sig] = prepared
        return prepared.archive

    monkeypatch.setattr("couch_doom.music_cache.get_selection", lambda key: (False, None))
    monkeypatch.setattr("couch_doom.music_cache.put_selection", lambda key, value: None)
    renderer = SimpleNamespace(soundfont=None, render=lambda midi, cancel: (music.array("f", [0.5, -0.5] * 4000), 0.5, 0.3))
    doom2 = _midi("Doom II")
    monkeypatch.setitem(ui.known.TRACK_ORIGIN, hashlib.sha1(doom2).hexdigest(), "doom2.wad")
    for order in (("plutonia.wad", "doom2.wad"), ("doom2.wad", "plutonia.wad")):
        ready = {}
        for name in order:
            assert ui._music_owner(archive(wad(name, doom2), ready), []) == "DOOM II: Hell on Earth"

    other, ready = _midi("Another one"), {}
    for name in ("first.wad", "second.wad"):  # an unknown track is from whichever file is playing it
        path = wad(name, other)
        assert archive(path, ready) == path
