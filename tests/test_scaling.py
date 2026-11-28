"""Big libraries: startup, cache walks and per-frame work that used to grow with the preset count or folder size."""
import os
import struct
import threading
from types import SimpleNamespace

import pygame

from couch_doom import asset_cache, readme, ui
from couch_doom.titleart import _decode_patch
from couch_doom.ui import App, Row


# ---------- readme lookups share one listing per folder ----------

def test_fuzzy_readme_lookups_list_a_folder_once(tmp_path, monkeypatch):
    for n in range(40):
        (tmp_path / f"map{n:02d}.wad").write_bytes(b"PWAD" + bytes(8))
    (tmp_path / "map07-readme.txt").write_text("x", encoding="utf-8")
    scans = []
    real = os.scandir
    monkeypatch.setattr(readme.os, "scandir", lambda path: scans.append(path) or real(path))

    for n in range(40):
        readme._beside_fuzzy(tmp_path / f"map{n:02d}.wad")

    assert len(scans) == 1
    assert readme._beside_fuzzy(tmp_path / "map07.wad") == tmp_path / "map07-readme.txt"


def test_a_readme_added_later_is_seen_without_waiting(tmp_path):
    wad = tmp_path / "eviternity.wad"
    wad.write_bytes(b"PWAD" + bytes(8))
    assert readme._beside_fuzzy(wad) is None

    (tmp_path / "Eviternity v1.1.txt").write_text("hi", encoding="utf-8")
    stamp = os.stat(tmp_path).st_mtime_ns
    os.utime(tmp_path, ns=(stamp + 2_000_000_000, stamp + 2_000_000_000))  # a coarse-clock filesystem's next tick

    assert readme._beside_fuzzy(wad) == tmp_path / "Eviternity v1.1.txt"


def test_fuzzy_readme_matches_the_old_rules(tmp_path):
    one = tmp_path / "solo"
    one.mkdir()
    (one / "thing.pk3").write_bytes(b"")
    (one / "README_english.txt").write_text("x", encoding="utf-8")
    (one / "readme_de.txt").write_text("x", encoding="utf-8")
    (one / "changelog.txt").write_text("x", encoding="utf-8")
    assert readme._beside_fuzzy(one / "thing.pk3") == one / "README_english.txt"

    many = tmp_path / "many"
    many.mkdir()
    for name in ("a.wad", "b.wad"):
        (many / name).write_bytes(b"")
    (many / "readme.txt").write_text("x", encoding="utf-8")
    assert readme._beside_fuzzy(many / "a.wad") is None  # a folder of downloads: no guess

# ---------- the asset cache keeps its listing current ----------

def test_writing_cache_files_does_not_relist_the_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(asset_cache, "cache_dir", lambda: tmp_path)
    asset_cache._clear_index()
    listings = []
    real = os.scandir
    monkeypatch.setattr(asset_cache.os, "scandir", lambda path: listings.append(path) or real(path))

    for n in range(30):
        key = f"{n:064x}"
        assert asset_cache.get(key) is None
        asset_cache.put(key, asset_cache.CachedAssets(None, None, None, None, f"stamp{n}"), label=f"Preset {n}")
        assert asset_cache.get(key).readme_stamp == f"stamp{n}"

    assert len(listings) == 1
    assert len(list((tmp_path / "assets").glob("*.json"))) == 30
    asset_cache._clear_index()


def test_relabelling_a_cache_file_keeps_one_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(asset_cache, "cache_dir", lambda: tmp_path)
    asset_cache._clear_index()
    key = "ab" * 32
    asset_cache.put(key, asset_cache.CachedAssets(None, None, None, None, "s"))
    asset_cache.name_cache_file(key, "Doom II (Official)")
    asset_cache.put(key, asset_cache.CachedAssets(None, None, None, None, "t"), label="Doom II (Classics)")

    files = sorted(p.name for p in (tmp_path / "assets").glob("*.json"))
    assert files == [f"Doom II (Classics)--{key}.json"]
    assert asset_cache.get(key).readme_stamp == "t"
    asset_cache._clear_index()


def test_readme_stamps_are_remembered_and_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(asset_cache, "cache_dir", lambda: tmp_path)
    monkeypatch.setattr(asset_cache, "_stamps", None)
    asset_cache._clear_index()
    asset_cache.put("k1", asset_cache.CachedAssets(None, None, None, None, "one"))
    asset_cache.put("k2", asset_cache.CachedAssets(None, None, None, None, "two"))
    assert asset_cache.known_stamp("k1") == "one"

    asset_cache.save_stamps({"k1"})
    monkeypatch.setattr(asset_cache, "_stamps", None)  # a new session reads them back

    assert asset_cache.known_stamp("k1") == "one"
    assert asset_cache.known_stamp("k2") is None
    assert asset_cache.touch("k1") and not asset_cache.touch("missing")
    asset_cache._clear_index()


class _InlineThread:
    def __init__(self, target, daemon=False):
        self.target = target

    def start(self):
        self.target()


def test_an_unchanged_cache_file_is_not_parsed_on_startup(monkeypatch):
    app = App.__new__(App)
    app.opts = SimpleNamespace(presets=[SimpleNamespace(name="p0"), SimpleNamespace(name="p1")])
    app.rows = [Row("preset", "p0", 0), Row("preset", "p1", 1)]
    app.current, app.cur_row = 0, 0
    app.art_cache, app.art_jobs = {}, {}
    app.running = True
    app._warm_generation = 0
    app._warm_allowed = threading.Event()
    app._warm_allowed.set()
    app._warm_announce = False
    monkeypatch.setattr(ui.threading, "Thread", _InlineThread)
    monkeypatch.setattr(ui, "unpack", lambda preset: None)
    monkeypatch.setattr(ui, "load_order", lambda preset: [])
    monkeypatch.setattr(ui, "presented_files", lambda preset: (None, []))
    monkeypatch.setattr(ui, "beside_stamp", lambda preset: f"stamp-{preset.name}")
    monkeypatch.setattr(asset_cache, "key_for", lambda preset, iwad, files: preset.name)
    monkeypatch.setattr(asset_cache, "known_stamp", lambda key: {"p0": "stamp-p0", "p1": "old"}[key])
    monkeypatch.setattr(asset_cache, "touch", lambda key: True)
    parsed = []
    monkeypatch.setattr(asset_cache, "get", lambda key: parsed.append(key))
    for name in ("load_preset_keys",):
        monkeypatch.setattr(asset_cache, name, lambda: {})
    for name in ("save_preset_keys", "invalidate_missing", "save_stamps"):
        monkeypatch.setattr(asset_cache, name, lambda arg: None)
    monkeypatch.setattr(asset_cache, "prune", lambda: None)
    monkeypatch.setattr(asset_cache, "name_cache_file", lambda key, label: None)
    monkeypatch.setattr(ui, "_load_extras", lambda preset: None)
    from couch_doom import music_cache
    monkeypatch.setattr(music_cache, "selection_key", lambda key, iwad, files: key)
    monkeypatch.setattr(music_cache, "invalidate_selections", lambda keys: None)

    app._warm_cache()

    assert parsed == ["p1"]  # only the file whose readme stamp moved is opened
    assert app._warm_progress is None


def test_a_failed_cache_pass_clears_its_count(monkeypatch):
    app = App.__new__(App)
    app.opts = SimpleNamespace(presets=[SimpleNamespace(name="p0")])
    app.rows = [Row("preset", "p0", 0)]
    app.current, app.cur_row = 0, 0
    app.running = True
    app._warm_generation = 0
    app._warm_allowed = threading.Event()
    app._warm_allowed.set()
    app._warm_announce = True
    monkeypatch.setattr(ui.threading, "Thread", _InlineThread)
    monkeypatch.setattr(asset_cache, "load_preset_keys", lambda: 1 / 0)

    app._warm_cache()

    assert app._warm_progress is None and not app._warm_immediate

# ---------- rows and selection ----------

def _rows_app(names_by_section, favorites=(), history=(), recent=False):
    presets = [SimpleNamespace(name=n, section=s) for s, names in names_by_section.items() for n in names]
    app = App.__new__(App)
    app.opts = SimpleNamespace(presets=presets, sections=list(names_by_section))
    app.state = SimpleNamespace(favorites=list(favorites), history=list(history), recent_group=recent)
    app.filter = ""
    app.collapsed_sections = set()
    app.current = 0
    app.s = 1
    app.header_h, app.preset_h = 36, 48
    return app


def test_selection_lookup_finds_the_first_copy_without_a_scan():
    app = _rows_app({"A": ["a1", "a2"], "B": ["b1", "b2"]}, favorites=["b2"])
    app._rebuild_rows()
    app.current = 3  # b2: listed in Favorites and in B

    assert app._sel_row() == 1  # the Favorites copy comes first
    app.cur_row = len(app.rows) - 1
    assert app._sel_row() == len(app.rows) - 1  # an explicit copy wins


def test_matching_count_lists_each_game_once():
    app = _rows_app({"A": ["doom one", "doom two"], "B": ["heretic"]}, favorites=["doom one"],
                    history=["doom two"], recent=True)
    app.filter = "doom"
    app._rebuild_rows()

    assert sum(1 for r in app.rows if r.kind == "preset") == 4  # the Favorites and Recent copies are rows too
    assert app._shown_count == 2


def test_search_matches_the_same_rows_as_before():
    app = _rows_app({"Maps": ["Eviternity", "Sunlust"], "Mods": ["Brutal Doom"]})
    app.filter = "  sun   MAPS "
    app._rebuild_rows()
    assert [r.text for r in app.rows] == ["Maps", "Sunlust"]
    app.filter = "mods"
    app._rebuild_rows()
    assert [r.text for r in app.rows] == ["Mods", "Brutal Doom"]
    assert app._category_presets(app.rows[0]) == [2]


def test_the_list_only_walks_rows_near_the_view(monkeypatch):
    app = _rows_app({f"S{n}": [f"p{n}-{i}" for i in range(20)] for n in range(50)})
    app._rebuild_rows()
    visited = []

    class Screen:
        def get_clip(self):
            return None

        def set_clip(self, _rect):
            pass

        def blit(self, *_args):
            pass

    font = SimpleNamespace(get_ascent=lambda: 10, metrics=lambda _t: [(0, 0, 0, 8)], size=lambda t: (len(t) * 8, 12))
    app.screen = Screen()
    app.list_rect = pygame.Rect(0, 100, 600, 500)
    app.list_edge, app.scroll_w, app.w = 700, 4, 1920
    app.scroll = app.bar_y = app.thumb_scroll = 0.0
    app.thumb_moved = 0.0
    app.content_h = app.row_y[-1] + 48
    app.drag = None
    app.hits = []
    app.scrollbars = {}
    app.row_offset = {}
    app.dt = 1 / 60
    app.theme = ui.HOUSE
    app.bar_surface = pygame.Surface((10, 48))
    app.commands = [SimpleNamespace(ok=True)] * len(app.opts.presets)
    app.state.last_played = None
    app._font = lambda *a, **k: font
    app._text = lambda text, *a: visited.append(text) or pygame.Surface((1, 1))
    app._tracked = lambda text, *a, **k: pygame.Surface((1, 1))
    app._fit = lambda text, *a: text
    app._blit_layer = lambda name: None
    monkeypatch.setattr(ui.draw, "rounded_rect", lambda *a, **k: pygame.Surface((1, 1)))
    monkeypatch.setattr(ui.canvas, "rect", lambda *a, **k: None)
    monkeypatch.setattr(ui.canvas, "lines", lambda *a, **k: None)

    app._draw_list(0.0)

    names = [t for t in visited if t.startswith("p")]
    assert 0 < len(names) < 15  # one screenful of 1,050 rows
    assert names[0] == "p0-0"

# ---------- pixel work moved into C loops ----------

def _patch_reference(data: bytes):
    """The original per-pixel decoder, kept here to pin the faster one to the same output."""
    if len(data) < 8:
        return None
    w, h, _, _ = struct.unpack_from("<hhhh", data, 0)
    if not (0 < w <= 2048 and 0 < h <= 2048) or len(data) < 8 + 4 * w:
        return None
    offsets = struct.unpack_from(f"<{w}I", data, 8)
    buf, mask, n = bytearray(w * h), bytearray(w * h), len(data)
    for x, off in enumerate(offsets):
        if off >= n:
            return None
        top = -1
        while off < n and data[off] != 0xFF:
            delta, length = data[off], data[off + 1] if off + 1 < n else 0
            top = delta + top if delta <= top else delta
            for i, px in enumerate(data[off + 3: off + 3 + length]):
                if top + i < h:
                    buf[(top + i) * w + x] = px
                    mask[(top + i) * w + x] = 255
            off += length + 4
    return w, h, bytes(buf), bytes(mask)


def test_patch_decoding_matches_the_reference_including_tall_and_cut_patches():
    import random

    rng = random.Random(7)
    for _ in range(120):
        w, h = rng.randrange(1, 40), rng.randrange(1, 300)
        cols = []
        for _x in range(w):
            col = b""
            for _p in range(rng.randrange(0, 5)):
                length = rng.randrange(0, 200)
                col += bytes([rng.randrange(0, 256), length, 0]) + bytes(rng.randrange(256) for _ in range(length)) + b"\0"
            cols.append(col + b"\xff")
        body, offsets, off = b"", [], 8 + 4 * w
        for col in cols:
            offsets.append(off + len(body))
            body += col
        data = struct.pack("<hhhh", w, h, 0, 0) + struct.pack(f"<{w}I", *offsets) + body
        if rng.random() < 0.3:
            data = data[: rng.randrange(8, len(data))]
        assert _decode_patch(data) == _patch_reference(data)


def test_cut_fade_matches_a_per_sample_multiply():
    from array import array
    import operator
    from couch_doom.music import _fade_ramp

    samples = array("f", [((i * 37) % 200 - 100) / 100 for i in range(5000)])
    expected = array("f", samples)
    fade = 3000
    start = len(expected) - fade
    for i in range(fade):
        expected[start + i] *= 1.0 - i / fade
    samples[start:] = array("f", map(operator.mul, samples[start:], _fade_ramp(fade)))
    assert samples == expected
