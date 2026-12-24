"""The level a title track plays at: the same every time, and about the same for every track."""
import io
import math
import os
import threading
import time
import wave
from array import array

import pytest

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from couch_doom import music, music_cache

RATE = 44100


def tone(seconds: float, level: float, freq: float = 440.0) -> array:
    """Stereo float sine with the given peak."""
    out = array("f")
    for i in range(int(seconds * RATE)):
        out.extend((level * math.sin(2 * math.pi * freq * i / RATE),) * 2)
    return out


def wav(samples: array) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setparams((2, 2, RATE, 0, "NONE", ""))
        f.writeframes(array("h", (int(x * 32767) for x in samples)).tobytes())
    return out.getvalue()


def level_db(loudness: float) -> float:
    return 20 * math.log10(loudness)


@pytest.fixture
def mixer(monkeypatch):
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")  # never the speakers
    pygame.mixer.quit()
    pygame.mixer.init(RATE, 32, 2, 1024)
    yield
    pygame.mixer.quit()


@pytest.fixture
def player(mixer):
    player = music.MusicPlayer(None, (pygame.mixer.Channel(0), pygame.mixer.Channel(1)))
    yield player
    player.shutdown()


def test_a_title_track_repeats_until_it_is_stopped(player):
    add(player, "short", 0.3)
    player.request("short", preset=object())
    deadline = time.monotonic() + 1.2
    while time.monotonic() < deadline:
        player.update()
        time.sleep(0.02)
    assert player._audible() and player.playing == "short"
    player.stop(50)
    time.sleep(0.3)
    assert not any(channel.get_busy() for channel in player.channels)


def add(player, name: str, seconds: float) -> None:
    player.cache[name] = music.Prepared("pcm", bytes(int(seconds * RATE) * 8), 1.0, name)
    player.tracks[(name, None)] = name


def run(player, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        player.update()
        time.sleep(0.005)


def test_a_track_ending_during_its_fade_out_does_not_quiet_later_ones(player):
    add(player, "short", 0.6)
    for name in ("a", "b", "c"):
        add(player, name, 5)
    player.request("short", preset=object())
    run(player, 0.45)
    player.leave("a", preset=object())  # its last moments play out during the fade
    run(player, 0.3)

    levels = {}
    for name in ("a", "b", "a", "c", "a"):  # reaches `a` on both channels
        player.request(name, preset=object())
        run(player, 0.3)
        channel = player.channels[player.active]
        assert channel.get_busy() and player.playing == name
        level = lambda: channel.get_volume() * channel.get_sound().get_volume()  # noqa: E731
        late = time.monotonic() + 2  # a slow machine is still fading in; a level that is wrong stays wrong
        while level() < 1 and time.monotonic() < late:
            run(player, 0.02)
        levels.setdefault(name, set()).add(level())

    assert levels == {"a": {1.0}, "b": {1.0}, "c": {1.0}}


def test_a_track_left_as_it_starts_never_plays_on(player):
    add(player, "a", 5)
    for i in range(12):  # SDL ignored the fade-out only when the mixer had just run: try different moments
        player.want = None
        player.request("a", preset=object())
        player.update()
        time.sleep(0.002 * i)
        player.stop(20)
        assert player.playing is None
        time.sleep(0.08)
        assert not any(channel.get_busy() for channel in player.channels)


def test_leaving_right_after_the_start_cuts_the_track_and_later_fades_it(player):
    calls = []

    class Channel:
        def stop(self):
            calls.append("stop")

        def fadeout(self, ms):
            calls.append(ms)

    player.channels = (Channel(), Channel())
    player._started = time.monotonic()
    player.stop(400)
    player._started -= 1
    player.stop(400)

    assert calls == ["stop", 400]
    player.channels = (pygame.mixer.Channel(0), pygame.mixer.Channel(1))


@pytest.mark.parametrize("scale", [1.0, 0.4])
def test_the_attract_scale_applies_equally_to_every_track(player, scale):
    add(player, "a", 5)
    player.cache["b"] = music.Prepared("pcm", bytes(RATE * 8), 0.5, "b")
    player.tracks[("b", None)] = "b"
    player.set_volume_scale(scale)
    for name, volume in (("a", 1.0), ("b", 0.5), ("a", 1.0)):
        player.request(name, preset=object())
        player.update()
        assert player.sounds[player.active].get_volume() == pytest.approx(volume * scale, abs=1 / 128)


def test_rendered_and_streamed_tracks_come_out_equally_loud(mixer, tmp_path):
    cancel = threading.Event()
    out = []
    for peak in (0.12, 0.3, 0.9):
        samples = tone(2, peak)
        loudness = music._pcm_stats(samples)[1]
        path = tmp_path / f"{peak}.wav"
        path.write_bytes(wav(samples))
        volume = music._stream_volume(path, "wav", cancel)
        assert volume == music._stream_volume(path.read_bytes(), "wav", cancel)  # cached or not
        out.append(level_db(loudness * volume))
        pcm, *_ = music._normalize_pcm(samples, loudness)
        rendered = array("f")
        rendered.frombytes(pcm)
        out.append(level_db(music._pcm_stats(rendered)[1]))

    assert out == pytest.approx([music.LOUDNESS_DB] * 6, abs=0.3)


def test_a_very_loud_soundfont_is_turned_all_the_way_down():
    samples = tone(1, 20.0)
    loudness = music._pcm_stats(samples)[1]
    pcm, _, peak, _ = music._normalize_pcm(samples, loudness)
    rendered = array("f")
    rendered.frombytes(pcm)
    assert level_db(music._pcm_stats(rendered)[1]) == pytest.approx(music.LOUDNESS_DB, abs=0.3) and peak < 0.5


def test_a_streams_level_is_measured_once_and_leaves_with_its_file(mixer, monkeypatch, tmp_path):
    monkeypatch.setattr(music_cache, "music_dir", lambda: tmp_path)
    monkeypatch.setattr(music_cache, "_index_swept", time.monotonic())
    path = tmp_path / "track.wav"
    path.write_bytes(wav(tone(1, 0.5)))
    first = music._stream_volume(path, "wav", threading.Event())

    def again(*_args):
        raise AssertionError("measured twice")

    with monkeypatch.context() as m:
        m.setattr(music, "_measure_stream", again)
        assert music._stream_volume(path, "wav", threading.Event()) == first
    monkeypatch.setattr(music_cache, "LEVEL_VERSION", music_cache.LEVEL_VERSION + 1)
    assert music_cache.get_level(path) is None  # an older measurement is not reused

    music_cache.prune(max_bytes=0)
    assert list(tmp_path.iterdir()) == []


def test_only_the_start_of_a_long_stream_is_read(mixer, monkeypatch):
    monkeypatch.setitem(music.MEASURE_BYTES, "wav", RATE * 4)  # one second of 16-bit stereo
    data = wav(tone(1, 0.2) + tone(1, 0.8))

    peak, _ = music._measure_stream(data, "wav", threading.Event())

    assert peak == pytest.approx(0.2, abs=0.01)


def test_an_unreadable_stream_and_a_cancelled_one(mixer):
    cancel = threading.Event()
    assert music._stream_volume(b"OggS not really", "ogg", cancel) == music.VOLUME
    cancel.set()
    with pytest.raises(InterruptedError):
        music._stream_volume(b"OggS not really", "ogg", cancel)


def test_loudness_ignores_silence_and_favours_treble():
    silent_intro = array("f", bytes(RATE * 8 * 2)) + tone(2, 0.5)
    assert music._pcm_stats(silent_intro)[1] == pytest.approx(music._pcm_stats(tone(2, 0.5))[1], rel=0.02)
    assert music._pcm_stats(tone(1, 0.5, 3000))[1] > 1.2 * music._pcm_stats(tone(1, 0.5, 100))[1]
    assert music._pcm_stats(array("f", bytes(800))) == (0.0, 0.0)
