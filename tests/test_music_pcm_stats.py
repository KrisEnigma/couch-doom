import threading
from array import array

from couch_doom.music import _normalize_pcm, _pcm_stats


def test_pcm_stats_reports_peak_and_yields_between_blocks(monkeypatch):
    yields = []
    monkeypatch.setattr("couch_doom.music.time.sleep", yields.append)
    samples = array("f", [0.5, -0.5, 1.0, -1.0, 0.0])

    peak, loudness = _pcm_stats(samples, rate=6, channels=1)  # blocks of two samples
    assert peak == 1.0 and loudness > 0
    assert yields == [0.0002, 0.0002, 0.0002]


def test_pcm_stats_and_normalize_stop_early_when_cancelled(monkeypatch):
    cancel = threading.Event()
    calls = 0

    def _sleep(_):
        nonlocal calls
        calls += 1
        cancel.set()

    monkeypatch.setattr("couch_doom.music.time.sleep", _sleep)
    samples = array("f", [0.25, -0.25, 0.5, -0.5, 0.1, -0.1])

    assert _pcm_stats(samples, rate=6, channels=1, cancel=cancel) is None
    assert calls == 1

    cancel.clear()
    calls = 0
    assert _normalize_pcm(samples, 0.25, chunk_size=2, cancel=cancel) is None
    assert calls == 1
