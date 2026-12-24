"""Title music: find the track a preset's engine would play on the title screen, and render it.

Engine-agnostic: MIDI/MUS is rendered with TinySoundFont using the selected engine's
configured or shipped SoundFont, with a bundled fallback; digital/tracker formats go
straight to SDL_mixer.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import math
import operator
import os
import re
import struct
import sys
import threading
import time
from array import array
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import pygame

from . import known
from .archive import ArchiveSource, Archives
from .background import lower_current_thread_priority
from .config import DATA_DIR, PROJECT_ROOT, home, xdg
from .options import Engine

# MAPINFO accepts music names with or without quotes (Brutal Wolfenstein: `music = WONDER`).
# The value may be empty on purpose; callers treat "" as falsy and fall through to the next source.
TITLEMUSIC_RE = re.compile(rb'titlemusic\s*=\s*"?([^"\s;}]*)', re.IGNORECASE)
# Without titlemusic, a mod with a TITLEMAP plays that map's music on the title screen (Elementalism).
ACS_MUSIC_RE = re.compile(rb'music/[\w\-. ]+\.(?:mp3|ogg|flac|opus|wav|mid|mus|it|xm|s3m|mod)', re.IGNORECASE)
TITLEMAP_MUSIC_RE = re.compile(rb'\bmap\s+titlemap\b[^{]*\{[^}]*?\bmusic\s*=\s*"?([^"\s;}]*)', re.IGNORECASE)
MIDI_TEXT_RE = re.compile(rb"\xff[\x01-\x07]([\x01-\x7f])")  # text, copyright, track name, marker...
SONG_TITLE_RE = re.compile(r'"([^"]{2,80})"(?: by (.+))?')
SONG_ARTIST_RE = re.compile(r"(?:(?:composed|written|music) )?by (.+)", re.IGNORECASE)
# Tags that name the lump, or nothing at all.
SONG_JUNK_RE = re.compile(r"(?:d|mus)[ _]\w+|title|untitled|unknown|track ?\d*", re.IGNORECASE)
# Per-game defaults; the IWAD itself tells us which one applies.
# Strife has D_INTRO too, but its title plays D_LOGO, so that one is checked first.
DEFAULT_TITLE_LUMPS = ("D_DM2TTL", "D_LOGO", "D_INTRO", "MUS_TITL", "HEXEN", "D_SQUARE")
MUSIC_FOLDERS = ("music/", "")
# Mods that start their title music from a script or a custom title map declare it nowhere we can read, so as a last
# resort a pk3 track named like a title song is used.
TITLE_GUESS_RE = re.compile(r"^(tit|intro|menu|opening)|title", re.IGNORECASE)
DEH_TEXT_RE = re.compile(r"^Text\s+(\d+)\s+(\d+)[^\n]*\n", re.IGNORECASE | re.MULTILINE)
BEX_MUSIC_RE = re.compile(r"^\[MUSIC\][^\n]*\n(.*?)(?=^\[|\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL)
SF_EXTS = (".sf2", ".sf3")
CHOCOLATE_PORTS = {
    "chocolate-doom", "chocolate-heretic", "chocolate-hexen", "crispy-doom",
    "crispy-heretic", "crispy-hexen", "doomretro", "strife-ve",
}

RATE = 44100
# Rendering is synchronous before playback (~16 ms per second of dense MIDI) and PCM is float32 stereo at
# ~0.35 MB per second, so the cap sets both the wait before a track starts and how many fit in the cache.
MAX_SECONDS = 30
CUT_FADE_SECONDS = 2.5  # a track the cap cuts off fades out instead of stopping mid-phrase
TAIL_SECONDS = 2.0
# Every track, rendered or streamed, is brought to this loudness (see _pcm_stats), so the list sounds even. Mastered
# files differ by over 10 dB. SDL can only turn a stream down, so the target is low enough for quiet ones to reach.
LOUDNESS_DB = -22.5
PEAK_TARGET = 0.9  # never louder than this, so nothing clips
VOLUME = 0.35  # a track whose loudness can't be measured: about right for a typical master
LOUDNESS_BLOCK_SECONDS = 0.37  # not a common beat length: sampling a part of each block must not lock onto the drums
# Hearing favours treble over bass. Correlating the signal with itself this many frames later gives the power after
# a filter close to the broadcast loudness curve (ITU-R BS.1770), without filtering sample by sample in Python.
LOUDNESS_WEIGHTS = ((0, 1.84), (3, -0.59), (8, -0.36))
# A stream is judged by its first minute at most, decoded from the start of the file: a whole album-length track
# would hold up its own start.
MEASURE_SECONDS = 60
MEASURE_BYTES = {"ogg": 1536 * 1024, "mp3": 2560 * 1024, "flac": 8 * 1024 * 1024, "wav": 8 * 1024 * 1024}
# Longer than a held direction (gamepad repeats every 70 ms, the keyboard as fast as every 30 ms), so flying
# through the list never starts a render, and short enough that a settled preset's track starts while its art
# is still fading in (the art takes 0.15 s).
DWELL_SECONDS = 0.12
FADE_IN_MS = 200
FADE_CUT_SECONDS = 0.05  # a track stopped this soon after its start is still near silent: cut, not faded
FADE_OUT_MS = 700
LEAVE_FADE_MS = 400  # moving off a preset: quick, so its track doesn't trail into the next one
LEAVE_WAIT_SECONDS = 0.35  # longest the old track plays on while finding out whether the next preset shares it
CACHE_BYTES = 24 * 1024 * 1024  # rendered MIDI PCM; encoded streams live in the persistent disk cache


@dataclass
class Track:
    kind: str  # "midi" | "stream" (ogg/mp3/flac/wav and mod/xm/it/s3m, decoded by SDL_mixer)
    format: str
    name: str
    midi_data: bytes | None = None
    source: ArchiveSource | None = None


# ---------- finding ----------

def _classify(data: bytes) -> tuple[str, str] | None:
    if data.startswith(b"MUS\x1a"):
        return "midi", "mus"
    if data.startswith(b"MThd"):
        return "midi", "mid"
    if data.startswith(b"OggS"):
        return "stream", "ogg"
    if data.startswith(b"fLaC"):
        return "stream", "flac"
    if data.startswith(b"ID3"):
        return "stream", "mp3"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "stream", "wav"
    if len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0:  # bare MP3 frame sync
        return "stream", "mp3"
    if data.startswith(b"Extended Module:"):
        return "stream", "xm"
    if data.startswith(b"IMPM"):
        return "stream", "it"
    if data[44:48] == b"SCRM":
        return "stream", "s3m"
    if len(data) >= 1084 and data[1080:1084] in (b"M.K.", b"M!K!", b"FLT4", b"4CHN", b"6CHN", b"8CHN"):
        return "stream", "mod"
    return None


def _music_renames(arcs: Archives) -> dict[str, str]:
    """DeHackEd music renames (lump names without D_): classic `Text` string swaps, which only count when
    both sides fit a 6-character music name, and BEX [MUSIC] entries. Later-loaded files win."""
    out: dict[str, str] = {}
    for a in reversed(arcs.items):
        data = a.lump("DEHACKED")
        if not data:
            continue
        text = data.decode("latin-1").replace("\r", "")
        for m in DEH_TEXT_RE.finditer(text):
            old_len, new_len = int(m[1]), int(m[2])
            body = text[m.end():m.end() + old_len + new_len]
            old, new = body[:old_len], body[old_len:]
            if old_len <= 6 and new_len <= 6 and old.isalnum() and new.isalnum():
                out[old.upper()] = new.upper()
        if bex := BEX_MUSIC_RE.search(text):
            for line in bex[1].splitlines():
                old, eq, new = line.partition("=")
                if eq and old.strip() and new.strip():
                    out[old.strip().upper()] = new.strip().upper()
    return out


def find_title_music(iwad: Path | None, files: list[Path], *, materialize_midi: bool = True,
                     cancel: threading.Event | None = None) -> Track | None:
    with Archives(iwad, files) as arcs:
        if not arcs.items:
            return None
        renames = _music_renames(arcs)

        def renamed(lump: str) -> str:
            short = lump[2:].upper() if lump.upper().startswith("D_") else None
            return f"D_{renames[short]}" if short in renames else lump

        names = []
        if custom := arcs.mapinfo_value(TITLEMUSIC_RE) or arcs.mapinfo_value(TITLEMAP_MUSIC_RE) or _acs_title_music(arcs):
            names.append(custom)
        defaults = [renamed(n) for n in DEFAULT_TITLE_LUMPS]
        base = arcs.items[-1] if iwad and arcs.items[-1].path == iwad else None
        default = next((n for n in defaults if base and base.lump_source(n, MUSIC_FOLDERS)), None)
        names += [default] if default else defaults
        for name in names:
            source = arcs.find_source([name], MUSIC_FOLDERS)
            if source and (classified := _classify(source.read_prefix(1084))):
                kind, fmt = classified
                if kind == "midi":
                    midi_data = _read_midi(source, cancel) if materialize_midi else None
                    if midi_data is not None and fmt == "mus":
                        midi_data = mus_to_midi(midi_data)
                    return Track(kind, fmt, Path(name).stem.upper(), midi_data=midi_data,
                                 source=source if not materialize_midi else None)
                return Track(kind, fmt, Path(name).stem.upper(), source=source)
        if (source := arcs.guess_music_source(TITLE_GUESS_RE)) and (classified := _classify(source.read_prefix(1084))):
            kind, fmt = classified
            if kind == "midi":
                midi_data = _read_midi(source, cancel) if materialize_midi else None
                if midi_data is not None and fmt == "mus":
                    midi_data = mus_to_midi(midi_data)
                return Track(kind, fmt, "TITLE", midi_data=midi_data,
                             source=source if not materialize_midi else None)
            return Track(kind, fmt, "TITLE", source=source)
        return None


def _read_midi(source: ArchiveSource, cancel: threading.Event | None = None) -> bytes:
    out = io.BytesIO()
    source.copy_to(out, cancel)
    return out.getvalue()


def _acs_title_music(arcs: Archives) -> str | None:
    """A track that a compiled script for the title map starts itself (Doom Infinite)."""
    for a in arcs.items:
        for n, real in getattr(a, "names", {}).items():
            if n.startswith("acs/") and n.endswith(".o"):
                data = a.read(real)
                if b"TITLEMAP" in data.upper() and (m := ACS_MUSIC_RE.search(data)):
                    return m.group(0).decode("ascii", "replace")
    return None


# ---------- MUS -> MIDI ----------

_MUS_CONTROLLERS = {1: 0, 2: 1, 3: 7, 4: 10, 5: 11, 6: 91, 7: 93, 8: 64, 9: 67}
_MUS_SYSTEM = {10: 120, 11: 123, 12: 126, 13: 127, 14: 121}
MUS_TICKS_PER_QN = 70  # with 500000 us/qn this is MUS's 140 Hz clock


def midi_song(midi: bytes) -> tuple[str, str] | None:
    """Title and artist from a MIDI's own text. Most of that text is instrument names, so only a title in quotes
    counts, which is how the Doom community's composers write it."""
    title = artist = ""
    for match in MIDI_TEXT_RE.finditer(midi):
        raw = midi[match.end():match.end() + match[1][0]]
        try:
            text = raw.decode("utf-8").strip()
        except UnicodeDecodeError:
            text = raw.decode("cp1252", "replace").strip()
        if not title and (found := SONG_TITLE_RE.fullmatch(text)):
            title, artist = found[1].strip(), found[2] or ""
        elif not artist and (found := SONG_ARTIST_RE.fullmatch(text)):
            artist = found[1]
        if title and artist:
            break
    if not title or not title.isprintable():
        return None
    artist = re.split(r"[;,]| for ", artist)[0].strip()
    return title, artist if artist.isprintable() else ""


def tagged_song(tags: dict) -> tuple[str, str] | None:
    """Title and artist from a streamed file's tags; either can be "" when only the other is there."""
    title, artist = (str(tags.get(key) or "").strip() for key in ("title", "artist"))
    if not title.isprintable() or SONG_JUNK_RE.fullmatch(title):
        title = ""
    if not artist.isprintable():
        artist = ""
    return (title, artist) if title or artist else None


def _varlen(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append(0x80 | (n & 0x7F))
        n >>= 7
    return bytes(reversed(out))


def mus_to_midi(mus: bytes) -> bytes:
    """Convert DMX MUS to a format-0 Standard MIDI File."""
    score_len, score_start = struct.unpack_from("<HH", mus, 4)
    pos, end = score_start, min(len(mus), score_start + score_len)
    track = bytearray(b"\x00\xff\x51\x03\x07\xa1\x20")  # tempo 500000
    channel_map: dict[int, int] = {}
    volumes = [127] * 16
    delay = 0

    def midi_channel(mus_ch: int) -> int:
        if mus_ch == 15:
            return 9
        if mus_ch not in channel_map:
            used = set(channel_map.values())
            channel_map[mus_ch] = next(c for c in range(16) if c != 9 and c not in used)
        return channel_map[mus_ch]

    def emit(*data: int) -> None:
        nonlocal delay
        track.extend(_varlen(delay))
        track.extend(data)
        delay = 0

    while pos < end:
        desc = mus[pos]
        pos += 1
        kind, ch = (desc >> 4) & 7, midi_channel(desc & 0x0F)
        if kind == 0:  # release
            emit(0x80 | ch, mus[pos] & 0x7F, 0)
            pos += 1
        elif kind == 1:  # play
            note = mus[pos]
            pos += 1
            if note & 0x80:
                volumes[ch] = mus[pos] & 0x7F
                pos += 1
            emit(0x90 | ch, note & 0x7F, volumes[ch])
        elif kind == 2:  # pitch bend, 0..255 centred on 128
            bend = mus[pos] * 64
            pos += 1
            emit(0xE0 | ch, bend & 0x7F, (bend >> 7) & 0x7F)
        elif kind == 3:
            ctrl = mus[pos]
            pos += 1
            if ctrl in _MUS_SYSTEM:
                emit(0xB0 | ch, _MUS_SYSTEM[ctrl], 0)
        elif kind == 4:
            ctrl, value = mus[pos], min(127, mus[pos + 1])
            pos += 2
            if ctrl == 0:
                emit(0xC0 | ch, value)
            elif ctrl in _MUS_CONTROLLERS:
                emit(0xB0 | ch, _MUS_CONTROLLERS[ctrl], value)
        elif kind == 5:  # end of measure
            pass
        elif kind == 6:  # score end
            break
        else:
            pos += 1
        if desc & 0x80:
            ticks = 0
            while pos < end:
                b = mus[pos]
                pos += 1
                ticks = (ticks << 7) | (b & 0x7F)
                if not b & 0x80:
                    break
            delay += ticks
    track.extend(b"\x00\xff\x2f\x00")
    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, MUS_TICKS_PER_QN)
    return header + b"MTrk" + struct.pack(">I", len(track)) + bytes(track)


# ---------- SoundFont + rendering ----------

def _fonts_in(folder: Path | None) -> list[Path]:
    if not folder or not folder.is_dir():
        return []
    try:
        return [p for p in folder.iterdir() if p.suffix.lower() in SF_EXTS and p.is_file()]
    except OSError:
        return []


def _app_bundle_soundfont_roots(exe: Path) -> list[Path]:
    """Find soundfonts inside a macOS app bundle and beside its app directory."""
    roots: list[Path] = []
    try:
        p = exe.resolve()
        # exe is usually .../Foo.app/Contents/MacOS/foo
        if p.parent.name == "MacOS":
            contents = p.parent.parent
            if contents.name == "Contents":
                app = contents.parent
                roots.append(contents / "Resources" / "soundfonts")
                roots.append(contents / "Resources")
                roots.append(app / "soundfonts")
                # UZDoom's macOS archive keeps uzdoom.app beside soundfonts/.
                roots.append(app.parent / "soundfonts")
    except Exception:
        pass
    return roots


def _chocolate_config_dirs(engine: Engine) -> list[Path]:
    """Config locations where Chocolate/Crispy Doom may store fsynth_sf_path."""
    port = engine.path.stem.lower()
    dirs = [engine.config_dir, engine.path.parent]
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            dirs.append(Path(appdata) / port)
    elif sys.platform == "darwin":
        dirs.append(home() / "Library" / "Application Support" / port)
    else:
        dirs.append(xdg("XDG_DATA_HOME", ".local/share") / port)
    return list(dict.fromkeys(p for p in dirs if p))


def _configured_soundfont(engine: Engine) -> Path | None:
    """Read Chocolate Doom's configured FluidSynth font, when its config is available."""
    if engine.family != "ChocolateDoom" and engine.path.stem.lower() not in CHOCOLATE_PORTS:
        return None
    config_files: list[Path] = []
    stem = engine.path.stem.lower()
    for folder in _chocolate_config_dirs(engine):
        config_files.append(folder / f"{stem}.cfg")
        try:
            config_files.extend(sorted(folder.glob("*.cfg")))
        except OSError:
            pass
    for path in dict.fromkeys(config_files):
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                match = re.match(r'^\s*fsynth_sf_path\s+(?:"([^"]*)"|(\S+))', line)
                if match:
                    value = match.group(1) or match.group(2)
                    if not value:
                        continue
                    candidate = Path(value).expanduser()
                    if not candidate.is_absolute():
                        candidate = path.parent / candidate
                    if candidate.is_file():
                        return candidate
        except OSError:
            continue
    return None


def find_engine_soundfont(engine: Engine | None) -> Path | None:
    """Find the selected port's own bank, preferring its configured or port-named SF2/SF3."""
    if not engine:
        return None
    from . import log

    if font := _configured_soundfont(engine):
        log.write("music: sourceport soundfont", f"configured by {engine.name}: {font}")
        return font

    root = engine.path.parent
    folders = [root / "soundfonts", root]
    if engine.config_dir:
        folders.append(engine.config_dir / "soundfonts")
    folders.extend(_app_bundle_soundfont_roots(engine.path))
    candidates: list[Path] = []
    for folder in dict.fromkeys(folders):
        candidates.extend(_fonts_in(folder))

    names = {engine.id.casefold(), engine.name.casefold(), engine.path.stem.casefold()}
    named = [p for p in candidates if p.stem.casefold() in names]
    if named:
        font = named[0]
    elif candidates:
        font = max(candidates, key=lambda p: p.stat().st_size)
    else:
        return None
    log.write("music: sourceport soundfont", f"{engine.name}: {font} ({font.stat().st_size} bytes)")
    return font


def find_soundfont(explicit: str | None = None) -> Path | None:
    """Find a global override or fallback bank for engines without their own.

    The selected sourceport's own bank is resolved separately for each preset.
    """
    from . import config, log

    if explicit and Path(explicit).is_file():
        p = Path(explicit)
        log.write("music: soundfont explicit", f"{p} ({p.stat().st_size} bytes)")
        return p
    env_sf = os.environ.get("DOOMRUNNER_SOUNDFONT")
    if env_sf and Path(env_sf).is_file():
        p = Path(env_sf)
        log.write("music: soundfont from DOOMRUNNER_SOUNDFONT", f"{p} ({p.stat().st_size} bytes)")
        return p

    # A local bank is the fallback for ports that do not ship or configure one.
    own = DATA_DIR / "soundfonts"
    local = _fonts_in(own) + _fonts_in(PROJECT_ROOT / "soundfonts")
    bundled = _fonts_in(config.ASSET_DIR / "soundfonts")
    candidates = local or bundled
    if not candidates:
        log.write("music: no soundfont found", f"Searched {own}, {PROJECT_ROOT / 'soundfonts'}, and bundled assets")
        return None
    chosen = max(candidates, key=lambda p: p.stat().st_size)
    tier = "local soundfonts" if local else "bundled fallback"
    log.write("music: soundfont selected", f"chosen: {chosen} ({chosen.stat().st_size} bytes)\nsource: {tier}")
    return chosen


class MidiRenderer:
    """Owns one TinySoundFont synth; only ever used from the music worker thread."""

    def __init__(self, soundfont: Path):
        self.soundfont = soundfont
        self._synth = None

    def _ensure(self):
        if self._synth is None:
            import tinysoundfont
            from . import log

            synth = tinysoundfont.Synth(samplerate=RATE)
            try:
                synth.sfload(str(self.soundfont))
            except Exception:
                import traceback
                log.write("music: sfload failed", f"Failed loading SoundFont {self.soundfont}:\n{traceback.format_exc()}")
                raise
            self._synth = synth
        return self._synth

    def render(self, midi: bytes, cancel: threading.Event) -> tuple[array, float, float] | None:
        """Float32 stereo PCM plus its peak and loudness. The synth's float output isn't clipped, so the
        caller can normalize it without distortion."""
        lower_current_thread_priority()
        from tinysoundfont import Sequencer, midi as tsf_midi
        from . import log

        synth = self._ensure()
        synth.sounds_off()
        for ch in range(16):
            synth.control_change(ch, 121, 0)  # reset controllers left over from the previous song
            synth.pitchbend(ch, 8192)
            try:
                synth.program_change(ch, 0, ch == 9)
            except Exception:
                pass
        seq = Sequencer(synth)
        try:
            seq.add(tsf_midi.load_memory(midi))
        except Exception:
            import traceback
            log.write("music: MIDI parse failed", f"tinysoundfont could not parse MIDI ({len(midi)} bytes):\n{traceback.format_exc()}")
            return None

        samples = array("f")
        chunk = RATE // 2  # chunks stay under a couple of ms of work; yield after each so the UI keeps cadence
        tail = 0.0
        cut = True
        limit = MAX_SECONDS * RATE * 8
        while len(samples) * 4 < limit:
            if cancel.is_set():
                return None
            samples.frombytes(synth.generate(chunk))
            time.sleep(0.0002)  # a real yield: sleep(0) lets this thread grab the GIL straight back on Windows
            if seq.is_empty():
                tail += chunk / RATE
                if tail >= TAIL_SECONDS:
                    cut = False
                    break
        if cut:
            fade = min(len(samples), int(CUT_FADE_SECONDS * RATE) * 2)
            start = len(samples) - fade
            # One C-level pass instead of a quarter-million Python multiplies holding the GIL.
            samples[start:] = array("f", map(operator.mul, samples[start:], _fade_ramp(fade)))
        stats = _pcm_stats(samples, cancel=cancel)
        if stats is None:
            return None
        return samples, *stats


# ---------- playback ----------

@dataclass
class Prepared:
    kind: str  # "pcm" (rendered float32 stereo) | "stream" (cached file or bounded fallback)
    data: bytes | Path
    volume: float
    sig: str = ""  # identifies the track itself, so presets sharing one can keep it playing
    format: str = ""
    song: tuple[str, str] | None = None  # title and artist, when a MIDI says
    archive: Path | None = None  # the wad or pk3 the track is in


MIDI_LIMIT_KNEE = 0.80  # soft-limit only rare peaks above this so transients never crush track loudness
MIDI_LIMIT_HEADROOM = 0.16  # tanh ceiling: 0.80 + 0.16 = 0.96 (< 1.0)


def _normalize_pcm(
    pcm: bytes | array, loudness: float, chunk_size: int = 32_768,
    cancel: threading.Event | None = None,
) -> tuple[bytes, float, float, float] | None:
    """Normalize float32 stereo PCM directly to LOUDNESS_DB with a gentle soft-knee limiter on peaks.

    Normalizing with channel volume alone crushed spiky tracks like Doom II's D_DM2TTL while leaving quiet sparse
    MIDIs clamped at full volume (>10 dB swing). Scaling in float with soft-limiting brings every track into a
    tight, consistent range without clipping.
    """
    if cancel is not None and cancel.is_set():
        return None
    if loudness <= 0.0:
        return (pcm.tobytes() if isinstance(pcm, array) else pcm), 1.0, 0.0, 0.0
    gain = min(4.0, 10 ** (LOUDNESS_DB / 20) / loudness)  # no lower limit: some SoundFonts render 30 dB too hot
    if isinstance(pcm, array):
        samples = pcm  # render already returns the float array: normalize in place, no copy
    else:
        samples = array("f")
        samples.frombytes(pcm)
    knee = MIDI_LIMIT_KNEE
    head = MIDI_LIMIT_HEADROOM
    out_peak = 0.0
    squares = 0.0
    count = len(samples)
    for start in range(0, count, chunk_size):
        if cancel is not None and cancel.is_set():
            return None
        end = min(count, start + chunk_size)
        chunk = samples[start:end]
        scaled = [x * gain for x in chunk]
        hi = max(scaled)
        lo = min(scaled)
        if hi > knee or lo < -knee:
            scaled = [
                math.copysign(knee + head * math.tanh((abs(x) - knee) / head), x) if abs(x) > knee else x
                for x in scaled
            ]
            hi = max(scaled)
            lo = min(scaled)
        out_peak = max(out_peak, hi, -lo)
        samples[start:end] = array("f", scaled)
        squares += _sum_squares(scaled, scaled)
        time.sleep(0.0002)
    out_rms = math.sqrt(squares / count) if count else 0.0
    return samples.tobytes(), gain, out_peak, out_rms


def track_volume(peak: float, loudness: float) -> float:
    """Volume that brings a track to LOUDNESS_DB without its peak passing PEAK_TARGET."""
    if peak <= 0 or loudness <= 0:
        return VOLUME
    return min(1.0, 10 ** (LOUDNESS_DB / 20) / loudness, PEAK_TARGET / peak)


@lru_cache(maxsize=4)
def _fade_ramp(length: int) -> array:
    """Gains from 1 down toward 0 over `length` samples, as doubles so the product matches a per-sample multiply."""
    return array("d", (1.0 - i / length for i in range(length)))


_sum_squares = getattr(math, "sumprod", None) or (lambda a, b: sum(map(operator.mul, a, b)))  # sumprod: 3.12+


def _pcm_stats(
    samples: array, rate: int = RATE, channels: int = 2, cancel: threading.Event | None = None,
) -> tuple[float, float] | None:
    """Peak and perceived loudness of float PCM, sampled in blocks so the analysis yields to the UI thread.

    The loudness reads like an RMS level, but weighted for hearing and with silence and quiet passages left out
    (BS.1770 gating), so a sparse intro doesn't make a track count as quiet.
    Each block is measured by C loops (max, min, sums of products): a Python loop over 2.6 million samples took a
    fifth of a second of GIL time per rendered track, which the UI thread felt as dropped frames."""
    peak = 0.0
    powers = []
    size = max(1, int(rate * LOUDNESS_BLOCK_SECONDS)) * channels
    for start in range(0, len(samples), size):
        if cancel is not None and cancel.is_set():
            return None
        part = samples[start : start + max(1, size // 3)]  # a third of each block tells enough, in a third of the time
        peak = max(peak, max(part), -min(part))
        power = 0.0
        for frames, weight in LOUDNESS_WEIGHTS:
            lag = frames * channels
            power += weight * _sum_squares(part[: len(part) - lag], part[lag:]) if lag < len(part) else 0.0
        powers.append(power / len(part))
        time.sleep(0.0002)  # give foreground Python threads a chance to run
    powers = [p for p in powers if p > 1e-7]  # -70 dB: silence
    if not powers:
        return peak, 0.0
    gate = sum(powers) / len(powers) / 10
    powers = [p for p in powers if p >= gate]
    return peak, math.sqrt(sum(powers) / len(powers))


# Held while a stream is decoded, so the mixer is never closed under the decoder.
_decode_lock = threading.Lock()


def _measure_stream(data: bytes | Path, fmt: str, cancel: threading.Event) -> tuple[float, float] | None:
    """Peak and loudness of a stream's opening. None when it can't be decoded or the mixer isn't float."""
    limit = MEASURE_BYTES.get(fmt, -1)  # tracker modules are small, and useless when cut
    if isinstance(data, Path):
        with data.open("rb") as f:
            head = f.read(limit)
    else:
        head = data if limit < 0 else data[:limit]
    with _decode_lock:
        if cancel.is_set():
            raise InterruptedError("music measurement cancelled")
        mixer = pygame.mixer.get_init()
        if not mixer or abs(mixer[1]) != 32:
            return None
        rate, _, channels = mixer
        sound = pygame.mixer.Sound(file=io.BytesIO(head))
        samples = array("f")
        samples.frombytes(memoryview(sound).cast("B")[: MEASURE_SECONDS * rate * channels * 4])
    stats = _pcm_stats(samples, rate, channels, cancel)
    if stats is None:
        raise InterruptedError("music measurement cancelled")
    return stats


def _stream_volume(data: bytes | Path, fmt: str, cancel: threading.Event) -> float:
    """Playback volume for a streamed track. A cached file's measurement is kept beside it, so it is made once."""
    from . import log, music_cache

    stats = music_cache.get_level(data) if isinstance(data, Path) else None
    if stats is None:
        t0 = time.monotonic()
        try:
            stats = _measure_stream(data, fmt, cancel)
        except InterruptedError:
            raise
        except Exception as exc:
            log.write("music: stream level unknown", str(exc))
        if stats is None:
            return VOLUME
        log.write("music: stream measured", f"{fmt}: peak={stats[0]:.3f} loudness={stats[1]:.3f} in {time.monotonic() - t0:.2f}s")
        if isinstance(data, Path):
            try:
                music_cache.put_level(data, *stats)
            except Exception as exc:
                log.write("music: level cache write failed", str(exc))
    return track_volume(*stats)


def _find_track(
    iwad: Path | None, files: list[Path], soundfont: Path | None, cancel: threading.Event,
    selection_key: str | None = None,
) -> tuple[Track, str] | None:
    """Which title track this game plays and its identity (`sig`), without rendering it: cheap once the
    selection cache knows where the track lives. `soundfont` is the renderer's, which is part of a MIDI's sig."""
    from . import log

    from . import music_cache

    track = None
    if selection_key:
        found, cached = music_cache.get_selection(selection_key)
        if found:
            if cached is None or "track" not in cached:
                found = False
                record = None
            else:
                record = cached["track"]
            if found and record is not None:
                try:
                    if not isinstance(record, dict) or not isinstance(record.get("source"), dict):
                        raise ValueError("invalid selection record")
                    source = ArchiveSource.from_dict(record["source"])
                    track = Track(record["kind"], record["format"], record["name"], source=source)
                except (KeyError, TypeError, ValueError):
                    track = None
                    found = False
            elif found and record is None:
                track = None  # cached negative result
        if not found:
            track = find_title_music(iwad, files, materialize_midi=False, cancel=cancel)
            record = None if track is None else {
                "kind": track.kind, "format": track.format, "name": track.name,
                "source": track.source.to_dict() if track.source else None,
            }
            try:
                music_cache.put_selection(selection_key, {"track": record})
            except Exception as exc:
                log.write("music: selection cache write failed", str(exc))
    else:
        track = find_title_music(iwad, files, cancel=cancel)
    if track is None:
        log.write("music: track search", f"iwad: {iwad}\nfiles: {[str(f) for f in files]}\nresult: no title music lump found")
        return None


    if cancel.is_set():
        return None
    if track.kind == "midi" and track.midi_data is None:
        if track.source is None:
            return None
        track.midi_data = _read_midi(track.source, cancel)
        if track.format == "mus":
            track.midi_data = mus_to_midi(track.midi_data)
    sig = track.source.identity if track.source else hashlib.sha1(track.midi_data or b"").hexdigest()
    if track.kind == "midi" and soundfont:
        sig = hashlib.sha1(f"{soundfont}\0".encode() + (track.midi_data or b"")).hexdigest()
    return track, sig


def _track_origin(track: Track) -> Path | None:
    """The file to credit for a track: the one it's in, unless that is a copy of Doom's or Doom II's."""
    if track.midi_data and (original := known.TRACK_ORIGIN.get(hashlib.sha1(track.midi_data).hexdigest())):
        return Path(original)
    return track.source.archive if track.source else None


def _prepare(
    iwad: Path | None, files: list[Path], renderer: MidiRenderer | None, cancel: threading.Event,
    ready: dict[str, Prepared], selection_key: str | None = None,
    protected_streams: set[Path] | None = None,
) -> Prepared | None:
    from . import log, music_cache

    found = _find_track(iwad, files, renderer.soundfont if renderer else None, cancel, selection_key)
    if found is None:
        return None
    track, sig = found
    if sig in ready:
        # Another preset's copy of the same track, already rendered.
        return replace(ready[sig], archive=_track_origin(track))
    archive = _track_origin(track)
    if track.kind == "midi":
        if renderer is None:
            log.write("music: cannot render MIDI", f"Track '{track.name}' ({len(track.midi_data or b'')} bytes) found, but MIDI renderer is disabled (no soundfont or tinysoundfont).")
            return None
        t0 = time.monotonic()
        try:
            result = renderer.render(track.midi_data or b"", cancel)
        except Exception:
            import traceback
            log.write("music: MIDI render error", f"Track '{track.name}':\n{traceback.format_exc()}")
            return None
        elapsed = time.monotonic() - t0
        if not result:
            if not cancel.is_set():
                log.write("music: MIDI render failed", f"Track '{track.name}' produced no output after {elapsed:.2f}s")
            return None
        samples, peak, loudness = result
        normalized = _normalize_pcm(samples, loudness, cancel=cancel)
        if normalized is None:
            return None
        pcm, gain, out_peak, out_rms = normalized
        vol = 1.0 if out_rms > 0 else VOLUME
        log.write("music: MIDI rendered", f"Track '{track.name}': {len(track.midi_data or b'')} bytes MIDI -> {len(pcm)} bytes PCM in {elapsed:.2f}s (raw peak={peak:.3f} loudness={loudness:.3f} -> gain={gain:.2f}, out peak={out_peak:.3f} rms={out_rms:.3f}, vol={vol:.2f})")
        return Prepared("pcm", pcm, vol, sig, song=midi_song(track.midi_data or b""), archive=archive)
    if track.source is None:
        return None
    try:
        path = music_cache.cache_stream(track.source, track.format, cancel, protected_streams or ())
        log.write("music: streaming track cached", f"Track '{track.name}' ({track.format}, {track.source.size} bytes): {path}")
        return Prepared("stream", path, _stream_volume(path, track.format, cancel), sig, track.format, archive=archive)
    except InterruptedError:
        return None
    except Exception as exc:
        if track.source.size <= 8 * 1024 * 1024:
            try:
                fallback = io.BytesIO()
                track.source.copy_to(fallback, cancel)
                log.write("music: cache unavailable", f"Using bounded memory fallback for {track.name}: {exc}")
                data = fallback.getvalue()
                return Prepared("stream", data, _stream_volume(data, track.format, cancel), sig, track.format,
                                archive=archive)
            except InterruptedError:
                return None
            except Exception as fallback_exc:
                log.write("music: stream preparation failed", f"{track.name}: {fallback_exc}")
                return None
        log.write("music: stream preparation failed", f"Cache unavailable for {track.name} ({track.source.size} bytes): {exc}")
        return None


def _prepare_preset(
    preset, renderer: MidiRenderer | None, cancel: threading.Event, ready: dict[str, Prepared],
    protected_streams: set[Path] | None = None,
) -> Prepared | None:
    """Resolve a preset's files and cache identity on the music worker, not the UI thread."""
    lower_current_thread_priority()
    from . import asset_cache, music_cache
    from .launch import load_order, presented_files

    iwad, files = presented_files(preset)
    asset_key = asset_cache.key_for(preset, iwad, load_order(preset))
    selection_key = music_cache.selection_key(asset_key, iwad, list(files))
    return _prepare(iwad, list(files), renderer, cancel, ready, selection_key, protected_streams)


def _identify_preset(preset, soundfont: Path | None, cancel: threading.Event) -> str | None:
    """The sig `_prepare_preset` would give this preset's track (None when it has none), without rendering."""
    if cancel.is_set():
        raise InterruptedError("track lookup cancelled")  # scrolled past while queued
    lower_current_thread_priority()
    from . import asset_cache, music_cache
    from .launch import load_order, presented_files

    iwad, files = presented_files(preset)
    selection_key = music_cache.selection_key(asset_cache.key_for(preset, iwad, load_order(preset)), iwad, list(files))
    found = _find_track(iwad, list(files), soundfont, cancel, selection_key)
    if cancel.is_set():
        raise InterruptedError("track lookup cancelled")  # do not cache a cancelled peek as no-music
    return found[1] if found else None


class MusicPlayer:
    """One preset's title track at a time, crossfading on change.

    Moving to a preset that uses the same track (the stock title music, say) keeps it playing instead of starting
    it over; any other track fades out as soon as the selection leaves its preset (see `leave`).
    Rendered MIDI alternates between two channels so the old track fades out under the new one.
    Streamed formats share SDL_mixer's single music slot, so a new stream waits for the old one's
    fade-out to finish instead of cutting it.
    """

    _started = float("-inf")  # when the current PCM track started

    def __init__(self, soundfont: Path | None, channels: tuple[pygame.mixer.Channel, pygame.mixer.Channel]):
        from . import log

        tsf_available = False
        tsf_err = None
        if importlib.util.find_spec("tinysoundfont"):
            try:
                __import__("tinysoundfont")
                tsf_available = True
            except Exception as exc:
                tsf_err = str(exc)
        else:
            tsf_err = "module not installed"

        if not tsf_available:
            log.write("music: tinysoundfont unavailable", f"TinySoundFont is not available ({tsf_err}). MIDI playback disabled.")
        elif not soundfont:
            log.write("music: renderer disabled", "No SoundFont available. MIDI playback disabled.")
        else:
            log.write("music: renderer ready", f"SoundFont: {soundfont} ({soundfont.stat().st_size} bytes)")

        self.soundfont = soundfont
        self.tsf_available = tsf_available
        self.renderers: dict[Path, MidiRenderer] = {}
        self.channels = channels
        self.active = 0  # index of the channel the current PCM track is on
        self.sounds: list[pygame.mixer.Sound | None] = [None, None]
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="music")
        # Separate from `pool` so a lookup on leaving a preset never queues behind a render.
        self.peek_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="music-peek")
        self.peek: tuple[tuple, Future, threading.Event, float] | None = None
        self.want: object = None
        self.job: tuple[object, tuple, Future, threading.Event] | None = None
        self.pending: tuple[object, Prepared] | None = None
        self.cache: OrderedDict[str, Prepared] = OrderedDict()  # by track sig
        self.tracks: dict[tuple, str | None] = {}  # (iwad, files, font) -> track sig or no-title marker
        self.playing: str | None = None  # sig of the track currently audible (not fading out)
        self.song: tuple[str, str] | None = None  # title and artist of `playing`, when its file says
        self.archive: Path | None = None  # the wad or pk3 `playing` is in
        self.streaming = False
        self.stream_path: Path | None = None
        self.volume_scale = 1.0
        self._playing_base_volume = 1.0
        self._volume_fade: tuple[float, float, float, float] | None = None  # (from, to, started, duration)
        self._prune_needed = False
        self.prune_job: Future | None = None

    def set_volume_scale(self, scale: float, fade_ms: int = 0) -> None:
        """Scale music playback volume (e.g. softer ambient music during idle attract mode).

        When fade_ms > 0, volume ramps smoothly (used for attract mode transitions).
        """
        clamped = max(0.0, min(1.0, float(scale)))
        if fade_ms > 0:
            if self._volume_fade is not None and abs(self._volume_fade[1] - clamped) < 0.005:
                return  # already fading toward this target
            if abs(clamped - self.volume_scale) < 0.005 and self._volume_fade is None:
                return
            if abs(clamped - self.volume_scale) < 0.005:
                self._volume_fade = None
                self._apply_volume_scale(clamped)
                return
            self._volume_fade = (self.volume_scale, clamped, time.monotonic(), max(0.05, fade_ms / 1000.0))
            return
        if abs(clamped - self.volume_scale) < 0.005 and self._volume_fade is None:
            return
        self._volume_fade = None
        self._apply_volume_scale(clamped)

    def _apply_volume_scale(self, scale: float) -> None:
        self.volume_scale = max(0.0, min(1.0, float(scale)))
        target = self._playing_base_volume * self.volume_scale
        try:
            if self.streaming and pygame.mixer.music.get_busy():
                pygame.mixer.music.set_volume(target)
            elif self.sounds[self.active] is not None and self.channels[self.active].get_busy():
                self.sounds[self.active].set_volume(target)
        except Exception:
            pass

    def _update_volume_fade(self) -> None:
        fade = getattr(self, "_volume_fade", None)
        if fade is None:
            return
        src, dst, started, duration = fade
        p = min(1.0, max(0.0, (time.monotonic() - started) / max(0.001, duration)))
        # Smoothstep for a less abrupt start/end.
        eased = p * p * (3.0 - 2.0 * p)
        self._apply_volume_scale(src + (dst - src) * eased)
        if p >= 1.0:
            self._volume_fade = None

    def request(
        self, key: object, iwad: Path | None = None, files: list[Path] | None = None,
        soundfont: Path | None = None, preset=None,
    ) -> None:
        """Ask for `key`'s track; None stops. Cheap to call every frame."""
        if key == self.want:
            return
        self._cancel_peek()
        if key is not None and self.job and self.job[0] == key:
            self.want = key  # already rendering this preset in the background: play it when it finishes
            return
        self.want = key
        self._cancel()
        if key is None:
            self.stop()
            return
        soundfont = soundfont or self.soundfont
        ident = (key, soundfont) if preset is not None else (iwad, tuple(files or ()), soundfont)
        if ident in self.tracks:
            sig = self.tracks[ident]
            if sig is not None and sig == self.playing and self._audible():
                return  # same track: let it play on
            self.stop()
            if sig in self.cache:
                self.cache.move_to_end(sig)
                self.pending = (key, self.cache[sig])
                return
            if sig is None:
                return
        cancel = threading.Event()
        renderer = None
        if soundfont and self.tsf_available:
            renderer = self.renderers.get(soundfont)
            if renderer is None:
                renderer = self.renderers[soundfont] = MidiRenderer(soundfont)
        protected = {self.stream_path} if self.stream_path is not None else set()
        if preset is not None:
            future = self.pool.submit(_prepare_preset, preset, renderer, cancel, dict(self.cache), protected)
        else:
            future = self.pool.submit(_prepare, iwad, list(files or ()), renderer, cancel, dict(self.cache),
                                      None, protected)
        self.job = (key, ident, future, cancel)

    def warm(self, key: object, soundfont: Path | None = None, preset=None) -> None:
        """Render `key`'s track into the cache without stopping or replacing what is playing.

        The next move then starts from the cache, during the art fade, instead of after a wad walk and a MIDI
        render. A preset already identified is left alone: its MIDI is in the cache, or it is a stream that the
        disk cache opens cheaply at play time.
        """
        if self.job or self.pending or key is None or preset is None or key == self.want:
            return
        soundfont = soundfont or self.soundfont
        ident = (key, soundfont)
        if ident in self.tracks:
            return
        cancel = threading.Event()
        renderer = None
        if soundfont and self.tsf_available:
            renderer = self.renderers.get(soundfont)
            if renderer is None:
                renderer = self.renderers[soundfont] = MidiRenderer(soundfont)
        protected = {self.stream_path} if self.stream_path is not None else set()
        future = self.pool.submit(_prepare_preset, preset, renderer, cancel, dict(self.cache), protected)
        self.job = (key, ident, future, cancel)

    def leave(self, key: object, soundfont: Path | None = None, preset=None) -> None:
        """The selection moved to `key` but hasn't settled. A track `key` shares plays on; any other fades now.
        When that isn't known yet, the track plays on while `key`'s is looked up (no rendering, so usually quick),
        but no longer than LEAVE_WAIT_SECONDS."""
        self._cancel_peek()
        if self.want is None:
            return
        if self.playing is None or not self._audible():
            self._fade_for_leave()  # the old preset's track may still be on its way: drop it
            return
        soundfont = soundfont or self.soundfont
        ident = (key, soundfont)
        if ident in self.tracks:
            if self.tracks[ident] != self.playing:
                self._fade_for_leave()
            return
        if preset is None:
            self._fade_for_leave()
            return
        cancel = threading.Event()
        font = soundfont if soundfont and self.tsf_available else None
        future = self.peek_pool.submit(_identify_preset, preset, font, cancel)
        self.peek = (ident, future, cancel, time.monotonic())

    def _fade_for_leave(self) -> None:
        self.want = None
        self.stop(LEAVE_FADE_MS)

    def _cancel_peek(self) -> None:
        if self.peek:
            self.peek[2].set()
            self.peek = None

    def _update_peek(self) -> None:
        if not self.peek:
            return
        ident, future, _, started = self.peek
        if future.done():
            self.peek = None
            try:
                sig = future.result()
            except Exception:
                sig = None
            self.tracks[ident] = sig
            if sig != self.playing:
                self._fade_for_leave()
        elif time.monotonic() - started > LEAVE_WAIT_SECONDS:
            # Too slow to tell: fade rather than trail on. The lookup finishes for next time.
            self.peek = None
            future.add_done_callback(lambda f: self._remember(ident, f))
            self._fade_for_leave()

    def _remember(self, ident: tuple, future: Future) -> None:
        try:
            self.tracks.setdefault(ident, future.result())
        except Exception:
            pass

    def _cancel(self) -> None:
        if self.job:
            self.job[3].set()
            self.job = None
        if self.pending and self.pending[1].kind == "stream" and isinstance(self.pending[1].data, Path):
            self._prune_needed = True
        self.pending = None

    def _audible(self) -> bool:
        if self.streaming:
            return pygame.mixer.music.get_busy()
        return self.channels[self.active].get_busy()

    def _cache_prepared(self, prepared: Prepared) -> None:
        if prepared.kind != "pcm" or not isinstance(prepared.data, bytes) or len(prepared.data) > CACHE_BYTES:
            return
        self.cache[prepared.sig] = prepared
        self.cache.move_to_end(prepared.sig)
        total = sum(len(item.data) for item in self.cache.values()
                    if item.kind == "pcm" and isinstance(item.data, bytes))
        while total > CACHE_BYTES and self.cache:
            _, evicted = self.cache.popitem(last=False)
            if evicted.kind == "pcm" and isinstance(evicted.data, bytes):
                total -= len(evicted.data)

    def stop(self, fade_ms: int = FADE_OUT_MS) -> None:
        self._cancel()
        self.playing = self.song = None
        # SDL ignores a fade-out while a fade-in is still at zero, and the track would play on under the next one.
        if time.monotonic() - self._started < FADE_CUT_SECONDS:
            self.channels[self.active].stop()
        else:
            self.channels[self.active].fadeout(fade_ms)
        if self.streaming:
            pygame.mixer.music.fadeout(fade_ms)
            self.streaming = False

    def update(self) -> None:
        self._update_peek()
        self._update_volume_fade()
        if self.prune_job and self.prune_job.done():
            self.prune_job = None
        if self.job and self.job[2].done():
            key, ident, future, _ = self.job
            self.job = None
            try:
                prepared = future.result()
            except Exception:
                prepared = None
            self.tracks[ident] = prepared.sig if prepared else None
            if prepared is not None:
                self._cache_prepared(prepared)
            if key == self.want and not (prepared and prepared.sig == self.playing and self._audible()):
                self.stop()
                if prepared is not None:
                    self.pending = (key, prepared)
        if self.pending:
            self._start()
        self._release_stream_if_idle()
        if self._prune_needed and self.job is None:
            self._schedule_stream_prune()
            self._prune_needed = False

    def _start(self) -> None:
        from . import log

        key, prepared = self.pending
        if key != self.want:
            self.pending = None
            return
        try:
            if prepared.kind == "stream":
                if pygame.mixer.music.get_busy():
                    return  # previous stream still fading; try again next frame
                self._unload_stream()
                self._prune_needed = True
                if isinstance(prepared.data, Path):
                    pygame.mixer.music.load(str(prepared.data))
                    self.stream_path = prepared.data
                else:
                    pygame.mixer.music.load(io.BytesIO(prepared.data), prepared.format)
                pygame.mixer.music.set_volume(prepared.volume * self.volume_scale)
                pygame.mixer.music.play(loops=-1, fade_ms=FADE_IN_MS)
                self.streaming = True
                self._playing_base_volume = prepared.volume
                log.write("music: playback started", f"stream, volume={prepared.volume * self.volume_scale:.2f}")
            else:
                self.active ^= 1
                snd = pygame.mixer.Sound(buffer=prepared.data)
                snd.set_volume(prepared.volume * self.volume_scale)
                self.sounds[self.active] = snd
                channel = self.channels[self.active]
                # A track that ends by itself during its fade-out leaves the channel at the volume the fade had
                # reached, and every later track on that channel would play that much quieter.
                channel.stop()
                channel.set_volume(1.0)
                channel.play(snd, loops=-1, fade_ms=FADE_IN_MS)
                self._started = time.monotonic()
                self._playing_base_volume = prepared.volume
                log.write("music: playback started", f"pcm on channel {self.active}, volume={prepared.volume * self.volume_scale:.2f}")
            self.playing = prepared.sig
            self.archive = prepared.archive
            self.song = self._stream_song() if prepared.kind == "stream" else prepared.song
        except Exception:
            import traceback
            log.write("music: playback error", f"Error playing {prepared.kind}:\n{traceback.format_exc()}")
        self.pending = None

    @staticmethod
    def _stream_song() -> tuple[str, str] | None:
        try:
            return tagged_song(pygame.mixer.music.get_metadata())
        except (pygame.error, AttributeError, ValueError):
            return None

    def _protected_stream_paths(self) -> set[Path]:
        paths = {self.stream_path} if self.stream_path is not None else set()
        if self.pending and self.pending[1].kind == "stream" and isinstance(self.pending[1].data, Path):
            paths.add(self.pending[1].data)
        return paths

    def _unload_stream(self) -> None:
        if self.stream_path is not None:
            try:
                pygame.mixer.music.unload()
            except (pygame.error, AttributeError):
                pass
            self.stream_path = None

    def _release_stream_if_idle(self) -> None:
        if self.stream_path is not None and not pygame.mixer.music.get_busy():
            self._unload_stream()
            self._prune_needed = True

    def _prune_stream_cache(self) -> None:
        try:
            from . import music_cache
            music_cache.prune(self._protected_stream_paths())
        except Exception:
            pass

    def _schedule_stream_prune(self) -> None:
        if self.prune_job and not self.prune_job.done():
            return
        from . import music_cache
        self.prune_job = self.pool.submit(music_cache.prune, self._protected_stream_paths())

    def shutdown(self) -> None:
        self.stop(0)
        with _decode_lock:
            pass  # the caller closes the mixer next: let a decode in progress finish, cancelled ones don't start
        try:
            pygame.mixer.music.unload()
        except (pygame.error, AttributeError):
            pass
        self.stream_path = None
        self._prune_stream_cache()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self._cancel_peek()
        self.peek_pool.shutdown(wait=False, cancel_futures=True)
