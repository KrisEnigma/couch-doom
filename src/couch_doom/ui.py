"""Fullscreen couch UI."""
from __future__ import annotations

import bisect
import ctypes
import gc
import io
import itertools
import math
import os
import random
import re
import sys
import threading
import time
import weakref
import webbrowser
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Callable

import pygame

from . import __version__, canvas, draw, easter_eggs
from . import update as updates
from . import self_update
from . import whats_new
from . import config
from .config import ASSET_DIR
from . import handover, asset_cache, known, playtime
from .background import lower_current_thread_priority
from .filebrowser import Browser as FileBrowser
from . import gamepad
from .gamepad import Action, Input, keyboard_repeat_timing
from .glyphs import BUTTON_NAMES, Glyphs
from .i18n import LANGUAGES, current_language, set_language
from .i18n import t as tr  # not `t`: draw helpers bind local `t` to ease floats
from .launch import LaunchCommand, allow_running, build_commands, load_order, load_rows, presented_files, split_args
from . import log
from .log import closed_early, last_line, needs_extract_retry, spawn
from .crt import Tube
from .launchers import Launchers
from .melt import DoomMelt
from .music import DWELL_SECONDS, MusicPlayer, find_engine_soundfont, find_soundfont
from .options import Options, OptionsError, Preset, prepare, unpack
from .endoom import Endoom, find_endoom
from .scriptfont import RichFont, ScriptFont, break_spaceless, is_arabic, is_cjk, needs_complex_shaping, wrap_bold
from .readme import Readme, beside_stamp, find_readme, override_applies, stamp_needs_reread
from .sfx import Sfx
from .sources import SOURCES, Choice
from .state import State
from .theme import HOUSE, PALETTES, Theme, contrast_ratio, from_art, theme_for_palette
from .titleart import Art, find_logo, find_startup, find_title_art

TEXT = (240, 232, 218)
MUTED = (164, 150, 134)
DIM = (104, 93, 84)
ERROR = (255, 110, 90)
PANEL = (18, 14, 13)
KEY_IDLE = (48, 39, 35)
KEY_HOT = (84, 69, 61)

OSK_ROWS = [
    list("1234567890"),
    list("QWERTYUIOP"),
    list("ASDFGHJKL'"),
    list("ZXCVBNM-:!"),
    ["SPACE", "DELETE", "CLEAR", "DONE"],
]
OSK_LABELS = {"SPACE": "osk.space", "DELETE": "hint.delete", "CLEAR": "osk.clear", "DONE": "hint.done"}

QUIT_CONFIRM_SECONDS = 2.0
LAUNCH_WIPE_SECONDS = 0.75
LAUNCH_ART_WAIT_SECONDS = 1.2  # a cold unpack or a slow drive: open on the plain backdrop instead of waiting
HANDOVER_TIMEOUT_SECONDS = handover.DEFAULT_TIMEOUT
HANDOVER_GRACE_SECONDS = 4 / 60  # cover the engine's first paint; the frame count follows the display
WINDOW_RETRIES = 20  # half a second apart
INPUT_COOLDOWN = 0.45
FALLBACK_FPS = 60  # used only when the display will not report a refresh rate
HIDDEN_FPS = 10
# Nothing moving on screen for a while: present this often instead of every vblank, and sleep in the event wait so
# any input still gets a frame at once. The selection's pulse is the only motion left, and it is slow enough that
# 30 presents a second look the same. A laptop or a Steam Deck parked on the list stops working its GPU for nothing.
IDLE_FPS = 30
IDLE_AFTER_SECONDS = 1.5
ASLEEP_SECONDS = 10.0  # a gap this long between two frames means the computer slept
SONG_CARD_SECONDS = 4.5  # how long a title track's own name shows when it starts
SONG_LEAVE_SECONDS = 0.3
CACO_SECONDS = 0.55  # the cacodemon teleports in
ATTRACT_AFTER_SECONDS = 120.0
ATTRACT_FADE_SECONDS = 1.0
ATTRACT_SLIDE_SECONDS = 8.0
ATTRACT_CROSSFADE_SECONDS = 1.2
FOCUS_CLICK_SECONDS = 0.25  # a click this soon after the window gains focus is the one that focused it
ATTRACT_RETRY_SECONDS = 15.0  # nothing cached to show yet: look again after this long
ATTRACT_PREFETCH_DELAY = 0.4  # wait until the crossfade is over before the next slide's heavy work starts
ATTRACT_KEEP = 3  # games' pictures kept ready: each fills the screen, 33 MB or more on a 4K one
ATTRACT_DIM = 0.72  # gentle TV / OLED darkening over full-bleed art
ATTRACT_SCRIM = 0.50  # how dark the bottom edge gets, under the logo and the hint
ATTRACT_CAPTION_DROP = 40  # room kept under a caption's baseline, for descenders and shadows
ATTRACT_PAN_FRACTION = 0.08  # pan travel as a fraction of min(screen w, h); same speed on every image
ATTRACT_WALL_EVERY = 5  # games shown between two passes of the cover wall
ATTRACT_WALL_ROWS = (5, 4, 3)  # a smaller library gets fewer, bigger rows
ATTRACT_WALL_MIN = 6  # covers. Too few to fill three rows repeat, far apart; under this there is no wall
ATTRACT_WALL_WIDTH = (1.4, 1.25)  # screens wide: most, least. The rest slides past during its turn
ATTRACT_WALL_SPEED = 0.043  # screens per second, slow enough to look at each cover
ATTRACT_MUSIC_MODES = ("slide", "keep", "off")
ATTRACT_MUSIC_VOLUME = 0.40  # softer/ambient while the idle showcase cycles normalized tracks
# (zoom_start, zoom_end, pan_x_start, pan_x_end, pan_y_start, pan_y_end), pan in [-1, 1] of overscan margin
# Constant zoom (no scale change) avoids nearest-neighbor shimmer/crawl; motion comes from panning.
# 1.0 = cover-fit (no zoom-in). Pan only moves when the cover crop leaves margin (depends on aspect).
ATTRACT_MOTIONS: tuple[tuple[float, float, float, float, float, float], ...] = (
    (1.0, 1.0, -0.55, 0.55, 0.0, 0.0),    # pan left -> right
    (1.0, 1.0, 0.55, -0.55, 0.0, 0.0),    # pan right -> left
    (1.0, 1.0, 0.0, 0.0, -0.45, 0.45),    # tilt top -> bottom
    (1.0, 1.0, 0.0, 0.0, 0.45, -0.45),    # tilt bottom -> top
    (1.0, 1.0, -0.40, 0.40, 0.35, -0.35), # diagonal
    (1.0, 1.0, 0.40, -0.40, -0.35, 0.35), # diagonal other way
    (1.0, 1.0, -0.30, 0.30, -0.20, 0.20), # gentle diagonal
    (1.0, 1.0, 0.20, -0.30, 0.15, -0.15), # gentle drift
)
LOADING_FPS = 30  # the loading screen only ticks its dots; the engine starting up behind it gets the time instead
VSYNC_MARGIN = 0.002  # wake this long before the vblank; Windows' sleep overshoots by up to ~1 ms
WINDOWED_SIZE = (1440, 810)  # first window, until the player drags or snaps one
# Low enough that a third of a 1366-wide screen can still snap. The layout scale is height / 1080.
WINDOWED_MIN = (400, 240)
WINDOW_SIZE_SAVE_DELAY = 0.4  # a drag emits a size per move; write the file once it settles
WINDOW_EVENTS = {
    pygame.QUIT, pygame.WINDOWCLOSE, pygame.WINDOWMINIMIZED, pygame.WINDOWHIDDEN, pygame.WINDOWRESTORED,
    pygame.WINDOWSHOWN, pygame.WINDOWEXPOSED, pygame.WINDOWDISPLAYCHANGED, pygame.WINDOWMOVED,
    pygame.RENDER_DEVICE_RESET, pygame.WINDOWRESIZED, pygame.WINDOWSIZECHANGED,
}
# Presses only. SDL also reports what other apps do (a copied text, a changed keyboard layout), and those must not wake it.
ATTRACT_WAKE_EVENTS = {
    pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL, pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERAXISMOTION,
    pygame.JOYBUTTONDOWN, pygame.JOYHATMOTION, pygame.JOYAXISMOTION, pygame.FINGERDOWN,
}
FOCUS_GAINED_EVENTS = {
    t for t in (getattr(pygame, n) for n in ("WINDOWFOCUSGAINED", "WINDOWTAKEFOCUS")) if t is not None
}
FOCUS_LOST_EVENTS = {
    t for t in (getattr(pygame, n) for n in ("WINDOWFOCUSLOST",)) if t is not None
}
ATTRACT_MODIFIER_KEYS = {
    pygame.K_LALT, pygame.K_RALT, pygame.K_LCTRL, pygame.K_RCTRL,
    pygame.K_LSHIFT, pygame.K_RSHIFT, pygame.K_LGUI, pygame.K_RGUI,
    pygame.K_CAPSLOCK, pygame.K_NUMLOCK, pygame.K_SCROLLLOCK, pygame.K_MODE,
}
ART_FADE_SECONDS = 0.15
ART_CACHE_SIZE = 24
ART_CACHE_BYTES = 96 * 1024 * 1024  # 24 panels at 1080p, but only ~8 at 4K
WALL_ACROSS = (3.8, 1.7)  # title pictures across the wall behind a category's name: most, fewest
WALL_MIN_COVERS = 3  # fewer don't make a wall
WALL_MAX_LIGHT = 70
WALL_SAME_LOOK = 14  # mean difference, of 255, under which two covers count as the same picture
WALL_SAME_DETAIL = 0.6  # and the most it may be of the detail in them
WALL_CACHE_SIZE = 4
WALL_DWELL_SECONDS = 0.15  # jumping through categories shouldn't build a wall for each
# Each theme holds a full-screen background plus an art-panel veil (~11 MB at 1080p, ~45 MB at 4K).
WARM_NOTICE_BUILDS = 3  # opening the app shows the caching count once this many games had to be read from scratch
# Only the live and fading themes need to stay warm; rebuilding one takes a few milliseconds.
THEME_CACHE_SIZE = 6
ART_MIN_FILL = 0.62  # of the art panel's height
ART_MAX_ZOOM = 1.25
FAVORITES_ID = "favorites"
RECENT_ID = "recent"
INFO_TAB_COUNT = 2
ENDOOM_TAB = 1
TUBE_LINE_SECONDS = 0.10  # the ENDOOM monitor switching on: a line across the glass,
TUBE_OPEN_SECONDS = 0.20  # which opens into the picture,
TUBE_GLOW_SECONDS = 0.25  # which then lights the bezel
TUBE_SECONDS = TUBE_LINE_SECONDS + TUBE_OPEN_SECONDS + TUBE_GLOW_SECONDS
TUBE_REST_SECONDS = 0.4  # how long a game stays selected before its monitor is drawn
BLINK_SECONDS = 0.46  # VGA text blinks every 32 frames of 70 Hz
HELP_SECTION_COUNT = 8
REPO_URL = "https://github.com/KrisEnigma/CouchDoom"
DONATE_URL = "https://ko-fi.com/krisenigma"
AUTHOR_URL = "https://krisenigma.com"
UPDATE_DELAY_SECONDS = 1.0  # let the list settle briefly before a notice appears over it
UPDATE_VERIFY_HOLD_SECONDS = 0.4


def info_tabs() -> tuple[str, str]:
    return (tr("info.readme"), tr("info.endoom"))


def help_sections() -> list[tuple[str, str]]:
    facts = _help_facts()
    return [(tr(f"help.{i}.title"), tr(f"help.{i}.body", **facts)) for i in range(HELP_SECTION_COUNT)]


@lru_cache(maxsize=1)
def _help_facts() -> dict[str, str]:
    return {"version": __version__, "log": log.display_path()}


def update_also(info: dict) -> str:
    """Names the releases skipped on the way to this one, whose changes also come with it."""
    versions = info.get("between") or []
    if not versions:
        return ""
    return tr("update.also", versions=", ".join(versions) if len(versions) <= 3 else f"{versions[0]} – {versions[-1]}")


def update_title(info: dict) -> str:
    if info.get("arch_switch"):
        return tr("update.native", kind=info.get("native_label", ""))
    return tr("update.out", version=info.get("version", ""))


def update_choices(info: dict | None, packaged: bool) -> tuple[tuple[str, str, str], ...]:
    # "later" stays index 1 among the base trio because B and a click outside both mean it;
    # insert install at 0 when available so later shifts with the list.
    choices = [
        ("open", tr("update.open"), tr("update.open_cap")),
        ("later", tr("update.later"), tr("update.later_cap")),
        ("skip", tr("update.skip"), tr("update.skip_cap")),
    ]
    if info and info.get("asset") and packaged:
        choices.insert(0, ("install", tr("update.install"), tr("update.install_cap")))
    return tuple(choices)
LOGO_MAX_H = 168  # design px; menu logos are compact, so they need more height than a text title to read as big
INFO_SLIDE_SECONDS = 0.22
INFO_STICK_LINES_PER_SEC = 48
MUSIC_CHANNELS, MOVE_CHANNEL = (0, 1), 2
MOUSE_EVENTS = {pygame.MOUSEMOTION, pygame.MOUSEWHEEL, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP}
FONTS = ASSET_DIR / "fonts"
PROGRAM = ".exe" if os.name == "nt" else "program"


@dataclass
class Row:
    kind: str  # "header" | "preset"
    text: str
    preset: int = -1
    count: int = 0
    fav: bool = False  # the copy shown in the Favorites section
    collapsed: bool = False
    group_id: str | None = None  # stable collapse key for Favorites / Recently Played


def _header_key(row: Row) -> str:
    return row.group_id or row.text


@dataclass
class _AttractSlide:
    idx: int
    kind: str  # "art" | "wall"
    surf: pygame.Surface
    caption_surf: pygame.Surface | None
    born: float
    motion: tuple[float, float, float, float, float, float]


@dataclass
class SongCard:
    song: tuple[str, str]  # title ("": unknown), then artist or game
    theme: Theme | None  # the slide's, when it started in attract mode and so gets the card
    born: float
    left: float | None = None  # when the track stopped

    def shown(self, now: float) -> float:
        """0..1: in, a few seconds there, and out; sooner if the track stops."""
        age = now - self.born
        leaving = 1.0 if self.left is None else 1 - (now - self.left) / SONG_LEAVE_SECONDS
        return max(0.0, min(1.0, age / 0.25) * min(1.0, (SONG_CARD_SECONDS - age) / 0.6) * leaving)


@dataclass
class Toast:
    text: str
    color: tuple[int, int, int]
    born: float
    ttl: float = 3.2


@dataclass
class Hit:
    """A clickable area, recorded while drawing so clicks use exactly what's on screen."""
    rect: pygame.Rect
    click: Callable[[], None]
    hover: Callable[[], None] | None = None
    hand: bool = True  # False for areas that don't look clickable: a panel's own body, the shade around it, scrollbars


def _settle_heap() -> None:
    """Move what exists now (the preset list, fonts, caches) out of the garbage collector's way.

    A full collection walks every tracked object: 16 ms with 2,000 presets and 45 ms with 8,000 on a fast desktop,
    a dropped frame or several whenever it happens to run mid-scroll. Frozen objects are skipped by collections
    and are still freed normally when nothing refers to them."""
    gc.collect()
    gc.freeze()


def _outward(sel: int, count: int):
    """Row indices below `sel` to the end, then above it to the start, lazily."""
    yield from range(sel + 1, count)
    yield from range(sel - 1, -1, -1)


def _mix(a: tuple, b: tuple, k: float) -> tuple[int, int, int]:
    return tuple(round(x + (y - x) * k) for x, y in zip(a, b, strict=True))


def _lerp(a: float, b: float, k: float) -> float:
    return a + (b - a) * k


def _approach(current: float, target: float, rate: float, dt: float) -> float:
    """Close `rate` of the remaining gap per second.

    A faster display adds frames. It does not shorten the motion: each frame covers a slice of `dt`.
    """
    return _lerp(current, target, min(1.0, dt * rate))


@lru_cache(maxsize=1)
def _core_graphics():
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cg.CGMainDisplayID.restype = ctypes.c_uint32
    cg.CGDisplayCopyDisplayMode.restype = ctypes.c_void_p
    cg.CGDisplayCopyDisplayMode.argtypes = [ctypes.c_uint32]
    cg.CGDisplayModeGetRefreshRate.restype = ctypes.c_double
    cg.CGDisplayModeGetRefreshRate.argtypes = [ctypes.c_void_p]
    cg.CGDisplayModeRelease.argtypes = [ctypes.c_void_p]
    return cg


def _macos_refresh_rate() -> int:
    """Core Graphics' refresh rate for the main display, 0 when unknown.

    pygame.display only knows windows made by display.set_mode. The Mac build uses pygame.Window, which makes
    that call raise "No open window", so the loop fell back to 60 on a 120 Hz ProMotion panel.
    """
    try:
        cg = _core_graphics()
        mode = cg.CGDisplayCopyDisplayMode(cg.CGMainDisplayID())
        if not mode:
            return 0
        try:
            return round(cg.CGDisplayModeGetRefreshRate(mode))
        finally:
            cg.CGDisplayModeRelease(mode)
    except (OSError, AttributeError):
        return 0


def display_refresh_rate() -> int:
    """Hz of the display the window is on. 60 when nothing can say, so the loop still has a cap."""
    rate = 0
    try:
        rate = pygame.display.get_current_refresh_rate()
    except pygame.error:
        pass  # every pygame.Window: see _macos_refresh_rate and _desktop_refresh_rate
    if rate <= 0 and sys.platform == "darwin":
        rate = _macos_refresh_rate()
    if rate <= 0 and sys.platform in ("win32", "linux"):
        rate = _desktop_refresh_rate()
    return rate if rate > 0 else FALLBACK_FPS


def _desktop_refresh_rate() -> int:
    """The highest rate among the displays, 0 when none reports one. pygame-ce 2.5.8 cannot say which display a
    window is on, so this guesses high: vsync paces the present at the window's real rate, and a high cap only
    stops a spin, whereas a low one makes clock.tick sleep past the vblank."""
    try:
        return max(pygame.display.get_desktop_refresh_rates(), default=0)
    except pygame.error:
        return 0


def use_gpu() -> bool:
    """Draw through the GPU canvas. On everywhere; COUCHDOOM_RENDERER=software forces the old path and =gpu
    forces the canvas. A machine without a GPU still gets the window surface: the canvas refuses a software renderer."""
    choice = os.environ.get("COUCHDOOM_RENDERER", "").lower()
    if choice in ("gpu", "software"):
        return choice == "gpu"
    return True


def idle_fps(default: int = IDLE_FPS) -> int:
    """Present rate once the screen has settled. COUCHDOOM_IDLE_FPS overrides it; 0 keeps every vblank."""
    raw = os.environ.get("COUCHDOOM_IDLE_FPS", "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    return max(0, int(default))


def attract_seconds(default: float = ATTRACT_AFTER_SECONDS) -> float:
    """Seconds of no input on the list before the idle showcase starts; 0 turns it off."""
    raw = os.environ.get("COUCHDOOM_ATTRACT_SECONDS", "").strip()
    if raw:
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass
    return max(0.0, float(default))


def attract_music(default: str = "slide") -> str:
    """Music mode during idle attract: 'slide' (default), 'keep', or 'off'. COUCHDOOM_ATTRACT_MUSIC overrides."""
    raw = os.environ.get("COUCHDOOM_ATTRACT_MUSIC", "").strip().lower()
    if raw in ATTRACT_MUSIC_MODES:
        return raw
    norm = (default or "").strip().lower() if isinstance(default, str) else ""
    return norm if norm in ATTRACT_MUSIC_MODES else "slide"


def _wakes(event) -> bool:
    """Whether an event deserves a frame right away. A resting stick or trigger reports tiny motions forever."""
    if event.type == pygame.CONTROLLERAXISMOTION:
        return abs(event.value) / 32767 >= gamepad.ANALOG_DEADZONE
    if event.type == pygame.JOYAXISMOTION:
        return abs(event.value) >= gamepad.ANALOG_DEADZONE
    return True


def _attract_wakes(event) -> bool:
    """Whether an event should exit idle attract mode.

    Mouse motion, window focus changes, Alt+Tab, modifier keys, and releases are ignored so brushing
    the desk or alt-tabbing back into CouchDoom leaves the showcase running.
    """
    if event.type not in ATTRACT_WAKE_EVENTS:
        return False
    if event.type == pygame.KEYDOWN:
        if event.key in ATTRACT_MODIFIER_KEYS:
            return False
        if event.key == pygame.K_TAB and (getattr(event, "mod", 0) & pygame.KMOD_ALT):
            return False
        return True
    if event.type == pygame.CONTROLLERAXISMOTION:
        return abs(event.value) / 32767 >= gamepad.ANALOG_DEADZONE
    if event.type == pygame.JOYAXISMOTION:
        return abs(event.value) >= gamepad.ANALOG_DEADZONE
    return True


def show_fps(default: bool = False) -> bool:
    """Dev overlay. COUCHDOOM_SHOW_FPS=1/0 overrides state.show_fps."""
    raw = os.environ.get("COUCHDOOM_SHOW_FPS", "").strip().lower()
    if raw:
        return raw in ("1", "true", "yes", "on")
    return bool(default)


def _effective_use_gpu(setting: str = "auto") -> bool:
    """COUCHDOOM_RENDERER overrides state.renderer; keep 0-arg use_gpu() compatible with tests."""
    if os.environ.get("COUCHDOOM_RENDERER", "").strip():
        return use_gpu()
    if setting in ("gpu", "software"):
        return setting == "gpu"
    return use_gpu()


def _mb(size: int) -> str:
    return f"{size / (1024 * 1024):.1f}".replace(".", tr("update.decimal"))


def _theme_cache(cache: OrderedDict, key: int, create: Callable):
    if key in cache:
        cache.move_to_end(key)
        return cache[key]
    return _theme_cache_put(cache, key, create())


def _theme_cache_put(cache: OrderedDict, key: int, value):
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > THEME_CACHE_SIZE:
        cache.popitem(last=False)
    return value


def _surface_bytes(surface) -> int:
    if not isinstance(surface, pygame.Surface):
        return 0
    w, h = surface.get_size()
    return w * h * surface.get_bytesize()


def _ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def _ease_out_expo(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 if t >= 1 else (1 - 2 ** (-10 * t)) / (1 - 2 ** -10)


def _smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _pretty_args(text: str) -> str:
    """Show path arguments by file name only; full paths don't fit and aren't what you scan for."""
    out = []
    for token in split_args(text):
        out.append(Path(token).name if ("/" in token or "\\" in token) else token)
    return " ".join(out)


def _reset_alpha(surf: pygame.Surface) -> None:
    """Undo a fade's set_alpha. An opaque surface left at alpha 255 keeps taking SDL's blended blit path,
    several times slower at full screen; a per-pixel-alpha surface set to None would lose its alpha channel."""
    surf.set_alpha(255 if surf.get_masks()[3] else None)


def _entry_card(preset: Preset, iwad: Path | None, row: list[Path]) -> tuple[Art | None, Readme | None, Art | None] | None:
    """Art, readme and logo when this one launcher entry has a face of its own.

    A title picture, a logo or a readme counts. The base game's picture does not, so a gameplay
    mod with none of the three leaves the entry above it on the card.
    """
    archives = [path for path in row if path.suffix.lower() != ".dmb"]
    art = logo = readme = None
    try:
        if archives:
            art = find_title_art(iwad, archives)
    except Exception:
        art = None
    try:
        if archives:
            logo = find_logo(iwad, archives)
    except Exception:
        logo = None
    try:
        # The readme walk takes maps and mods off the preset. This entry's files are the whole list.
        readme = find_readme(replace(preset, mods=list(row), mappacks=[], load_maps_after_mods=False))
    except Exception:
        readme = None
    if logo is None and readme is None and (art is None or art.fallback):
        return None
    if archives and (logo is None or art is None or art.fallback):
        try:
            if startup := find_startup(archives):
                art = startup
        except Exception:
            pass
    return art, readme, logo


def _card(preset: Preset, iwad: Path | None, shown: list[Path], files: list[Path]) -> tuple[Art | None, Readme | None, Art | None]:
    """The card's art, readme and logo.

    The first loaded entry that brings its own face supplies all three. A logo or a readme on an
    entry lower in the list used to paint over the map above it, because art follows the engine's
    last-loaded lump and the readme follows the first file that has one.
    """
    for row in load_rows(preset):
        if (card := _entry_card(preset, iwad, row)) is not None:
            return card
    try:
        art = find_title_art(iwad, shown)
    except Exception:
        art = None
    try:
        logo = find_logo(iwad, files)  # an add-on IWAD is the base game's logo, not a mod's
    except Exception:
        logo = None
    if shown and (logo is None or art is None or art.fallback):
        try:
            if startup := find_startup(shown):
                art = startup
        except Exception:
            pass
    try:
        readme = find_readme(preset)
    except Exception:
        readme = None
    return art, readme, logo


def _sync_cached_readme(preset: Preset, cached: asset_cache.CachedAssets, key: str,
                        iwad: Path | None, shown: list[Path], files: list[Path], stamp: str | None = None) -> None:
    """Refresh a cached readme when the text beside it, or descriptions.json, changed.

    The asset key ignores both. Opening the wad is reserved for a stamp that actually names this preset.
    `stamp` is the preset's current `beside_stamp`, when the caller already has it.
    """
    if stamp is None:
        try:
            stamp = beside_stamp(preset)
        except Exception:
            return
    if cached.readme_stamp == stamp:
        return
    try:
        applies = override_applies(preset)
    except Exception:
        applies = False
    from_descriptions = bool(cached.readme and cached.readme.source == "descriptions.json")
    if stamp_needs_reread(cached.readme_stamp, stamp, override_applies=applies, from_descriptions=from_descriptions):
        try:
            cached.readme = _card(preset, iwad, shown, files)[1]
        except Exception:
            stamp = cached.readme_stamp
    cached.readme_stamp = stamp
    try:
        asset_cache.put(key, cached)
    except Exception:
        pass


def _load_extras(preset: Preset) -> tuple[Art | None, Readme | None, Endoom | None, Art | None]:
    unpack(preset)
    files = load_order(preset)
    iwad, shown = presented_files(preset)
    try:
        key = asset_cache.key_for(preset, iwad, files)
        if cached := asset_cache.get(key):
            asset_cache.name_cache_file(key, asset_cache.cache_label(preset))
            _sync_cached_readme(preset, cached, key, iwad, shown, files)
            return cached.art, cached.readme, cached.endoom, cached.logo
    except Exception:
        key = None
    art, readme, logo = _card(preset, iwad, shown, files)
    try:
        endoom = find_endoom(files, iwad if files else preset.iwad)  # an add-on IWAD alone shows its own, not its base's
    except Exception:
        endoom = None
    try:
        if key:
            try:
                stamp = beside_stamp(preset)
            except Exception:
                stamp = None
            asset_cache.put(key, asset_cache.CachedAssets(art, readme, endoom, logo, stamp),
                            label=asset_cache.cache_label(preset))
    except Exception:
        pass
    return art, readme, endoom, logo


# SIGIL's own download ships Doom's logo (or none), while the KEX pack's copy of the same episode has its own.
_SIGIL_FILES = ((1, re.compile(r"sigil(_v\d[\d_]*)?", re.I)), (2, re.compile(r"sigil(2|_ii)(_.*)?", re.I)))


def _sigil_episode(path: Path) -> int:
    """1 or 2 for a SIGIL map WAD, else 0. Its soundtrack add-ons don't count."""
    if path.suffix.lower() != ".wad":
        return 0
    return next((episode for episode, name in _SIGIL_FILES if name.fullmatch(path.stem)), 0)


def _borrowed_logo(preset: Preset, presets: list[Preset]) -> Art | None:
    """The logo of another copy of this SIGIL episode that some preset in the list loads."""
    episodes = {_sigil_episode(f) for f in load_order(preset)} - {0}
    if not episodes:
        return None
    others = dict.fromkeys(f for other in presets for f in load_order(other) if _sigil_episode(f) in episodes)
    for donor in others:
        try:
            if logo := find_logo(preset.iwad, [donor]):
                return logo
        except Exception:
            continue
    return None


def _music_owner(archive: Path | None, presets: list[Preset]) -> str:
    """The game or mod a title track belongs to, which isn't always the selected preset: many mods play Doom II's."""
    if archive is None:
        return ""
    if game := known.music_game(archive.name):
        return game
    # Everyone names presets their own way ("SIGIL + soundtrack"), so one speaks for a file only when it loads just that.
    # A name with a "+" lists what the preset loads ("PB + DOOM"), and the track is from only one of those.
    alone = [p for p in presets if "+" not in p.name and archive in (p.iwad, *p.mods, *p.mappacks) and not {*p.mods, *p.mappacks} - {archive}]
    if len(alone) == 1:
        return alone[0].name
    return _file_title(archive.stem)


def _file_title(stem: str) -> str:
    """A readable name from a file's: ProjectBrutality-0.4.1 is Project Brutality."""
    name = re.sub(r"[-_ ]*(?<![a-z0-9])v?\d+(?:[._]\d+)+.*$|[-_ ]+v\d+$", "", stem, flags=re.IGNORECASE).replace("_", " ")
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).strip(" -") or stem


def _song_credit(song: tuple[str, str] | None, archive: Path | None, presets: list[Preset]) -> tuple[str, str]:
    """What the card says: the track's title and artist, from the file or else from what CouchDoom knows. A track
    without a title is told apart by its game."""
    title, artist = song or ("", "")
    if not title and archive is not None:
        known_title, known_artist = known.title_music(archive.name)
        title, artist = known_title, known_artist or artist
    if title and artist:
        return title, artist
    return title, " · ".join(filter(None, (artist, _music_owner(archive, presets))))


def _load_shown(preset: Preset, presets: list[Preset]) -> tuple[Art | None, Readme | None, Endoom | None, Art | None]:
    """The extras as displayed. A borrowed logo stays out of the asset cache: it depends on the other presets."""
    extras = _load_extras(preset)
    if extras and extras[3] is None:
        try:
            if logo := _borrowed_logo(preset, presets):
                return (*extras[:3], logo)
        except Exception:
            pass
    return extras


def _wall_light(u: float, v: float) -> float:
    """How strongly a category's wall shows at (u, v), both 0..1 across the panel."""
    return _smoothstep(u / 0.10) * (0.40 + 0.38 * u) * (1 - 0.5 * v)


def _same_look(a: bytes, b: bytes) -> bool:
    """Whether two thumbnails are of the same picture. Dark ones are all close to each other, so the difference also has
    to be small next to how much each picture varies in itself."""
    diff = sum(abs(x - y) for x, y in zip(a, b, strict=True))
    return diff < WALL_SAME_LOOK * len(a) and diff <= max(3 * len(a), WALL_SAME_DETAIL * max(_spread_rgb(a), _spread_rgb(b)))


def _spread_rgb(look: bytes) -> float:
    """How far a thumbnail's pixels are from its average color, added up."""
    means = [sum(look[c::3]) * 3 / len(look) for c in range(3)]
    return sum(abs(x - means[n % 3]) for n, x in enumerate(look))


def _wall_slots(w: int, h: int, across: float, s: float) -> tuple[tuple[int, int], list[tuple[int, int]]]:
    """Cover size, and where covers go on a w x h wall with `across` of them side by side: best place first,
    and none so low that the page's own fade would hide it."""
    gap = max(2, int(14 * s))
    tw = int(w / across)
    th = tw * 9 // 16
    slots = []
    for row, y in enumerate(range(-th // 3, int(h * 0.52), th + gap)):
        # Counted from the right, the bright side, so whole covers land there and the cut ones on the left.
        for x in range(w - tw - gap + (tw // 2 if row % 2 else 0), -tw * 3 // 4, -(tw + gap)):
            left, right = max(x, 0), min(x + tw, w)
            light = _wall_light((left + right) / 2 / w, (max(y, 0) + min(y + th, h)) / 2 / h)
            slots.append((-light * (right - left), x, y))
    return (tw, th), [(x, y) for _, x, y in sorted(slots)]


def _soften_sideways(surface: pygame.Surface) -> None:
    """Blur by about a pixel, left to right. Sliding by fractions of a pixel, hard edges would turn sharp and soft
    again from one frame to the next, which looks like a stutter."""
    w, h = surface.get_size()
    for y in range(0, h, 64):  # in strips, to leave the interpreter to the frame being drawn
        strip = surface.subsurface(pygame.Rect(0, y, w, min(64, h - y)))
        for shift in (1, -1):
            shifted = strip.copy()
            shifted.set_alpha(128)
            strip.blit(shifted, (shift, 0))
        time.sleep(0.001)


def _attract_wall_grid(w: int, h: int, s: float, covers: int) -> tuple[tuple[int, int], list[tuple[int, int]], int] | None:
    """Cover size, places and total width of the attract mode wall. Each of `covers` is there at most once, unless
    they are too few for the fewest rows: then there are more places than covers.
    Every other row starts half a cover earlier, and the top and bottom rows run off the screen a little."""
    gap = max(2, int(16 * s))
    for rows in ATTRACT_WALL_ROWS:
        th = (int(h * 1.08) - gap * (rows - 1)) // rows
        tw = th * 16 // 9
        step = tw + gap
        widest, least = (math.ceil((w * k + tw // 2 + gap) / step) for k in ATTRACT_WALL_WIDTH)
        columns = min(covers // rows, widest)
        if rows == ATTRACT_WALL_ROWS[-1] and covers >= ATTRACT_WALL_MIN:
            columns = max(columns, least)
        if columns >= least:
            top = -int(h * 0.04)
            places = [(c * step - (tw // 2 if row % 2 else 0), top + row * (th + gap)) for row in range(rows) for c in range(columns)]
            return (tw, th), places, columns * step - gap - tw // 2
    return None


def _attract_wall_spread(covers: int, places: list[tuple[int, int]]) -> list[int]:
    """Which cover goes in each place, row by row. When some have to repeat, each row starts at the cover that keeps
    copies furthest apart."""
    if len(places) <= covers:
        return list(range(len(places)))
    rows = len({y for _, y in places})
    columns = len(places) // rows

    def order(starts: tuple[int, ...]) -> list[int]:
        return [(start + c) % covers for start in (0, *starts) for c in range(columns)]

    def spread(starts: tuple[int, ...]) -> tuple[int, float]:
        shown = order(starts)
        return len(set(shown)), min((math.dist(places[a], places[b]) for a, b in itertools.combinations(range(len(shown)), 2)
                                     if shown[a] == shown[b]), default=math.inf)

    return order(max(itertools.product(range(covers), repeat=rows - 1), key=spread))


def _dark_backed(img: pygame.Surface) -> bool:
    """An opaque logo on a near-black card (Brutal Wolfenstein's), which the engine draws additively."""
    w, h = img.get_size()
    corners = [img.get_at((x, y)) for x in (0, w - 1) for y in (0, h - 1)]
    return all(c.a == 255 and max(c.r, c.g, c.b) < 40 for c in corners)


_DARK_KEY = bytes(min(255, max(0, (v - 20) * 255 // 20)) for v in range(256))  # 20 and below vanish, 40 is solid


def _key_out_dark(img: pygame.Surface) -> pygame.Surface:
    """Brightness becomes opacity, so the card's dark backing disappears and the lettering stays."""
    rgba = bytearray(pygame.image.tobytes(img, "RGBA"))
    gray = pygame.image.tobytes(pygame.transform.grayscale(img), "RGBA")[0::4]
    rgba[3::4] = gray.translate(_DARK_KEY)
    return pygame.image.frombytes(bytes(rgba), img.get_size(), "RGBA").convert_alpha()


def _set_window_icon(window=None) -> None:
    """Finder and Explorer use the bundle or exe icon. The Dock and taskbar use the window's own, which
    pygame leaves as its logo. pygame.Window applies that logo again at the end of construction, so an
    icon set before the window exists does not stick on macOS. Windows also groups taskbar buttons by
    app ID, which would otherwise be python's."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.krisenigma.couchdoom")
        except (AttributeError, OSError):
            pass
    try:
        icon = pygame.image.load(str(ASSET_DIR / "icon.png"))
        pygame.display.set_icon(icon)
        if window is not None:
            window.set_icon(icon)
    except (pygame.error, FileNotFoundError, AttributeError):
        pass


def _is_rule(line: str) -> bool:
    """A separator drawn with one or two punctuation characters: -----, =====, -=-=-=, *~*~*."""
    ink = line.strip()
    return len(ink) >= 4 and len(set(ink)) <= 2 and not any(c.isalnum() or c.isspace() for c in ink)


def _wrap_mono(text: str, per_line: int) -> list[str]:
    """Hard-wrap preformatted text, breaking at a space when one is reasonably close."""
    out: list[str] = []
    for raw in text.split("\n"):
        raw = raw.rstrip()
        if _is_rule(raw):
            raw = raw[:per_line]  # a wrapped ----- or ===== reads as two separators
        while len(raw) > per_line:
            cut = raw.rfind(" ", 0, per_line + 1)
            if cut < per_line // 2:
                cut = per_line
            out.append(raw[:cut].rstrip())
            raw = raw[cut:].lstrip()
        out.append(raw)
    return out


def _monitor_bounds(handle) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """(origin, size) of the monitor a window is on, taskbar included. None when it can't be asked.
    get_desktop_sizes()[0] is only the primary, so a window on another screen would otherwise go fullscreen there."""
    if sys.platform != "win32" or not handle:
        return None
    try:
        user32 = ctypes.windll.user32
        # A 64-bit HWND passed without argtypes is truncated and never matches a monitor.
        user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        user32.GetMonitorInfoW.restype = ctypes.c_int

        class _Info(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("rc", ctypes.wintypes.RECT),
                ("work", ctypes.wintypes.RECT),
                ("flags", ctypes.c_ulong),
            ]

        monitor = user32.MonitorFromWindow(int(handle), 2)  # MONITOR_DEFAULTTONEAREST
        if not monitor:
            return None
        info = _Info()
        info.cb = ctypes.sizeof(_Info)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        rect = info.rc
        width, height = int(rect.right - rect.left), int(rect.bottom - rect.top)
        if width < 1 or height < 1:
            return None
        return (int(rect.left), int(rect.top)), (width, height)
    except (AttributeError, OSError, TypeError, ValueError):
        return None


def _set_dpi_aware() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def _release_keyboard() -> None:
    """Drop keys SDL still has down. Recreating the window swallows their key-up, so Alt stays stuck."""
    try:
        if sys.platform == "win32":
            sdl = ctypes.WinDLL(str(Path(pygame.__file__).resolve().parent / "SDL2.dll"))
        else:
            sdl = ctypes.CDLL(None)  # RTLD_DEFAULT: SDL is already loaded
        sdl.SDL_ResetKeyboard()
    except (AttributeError, OSError, TypeError, ValueError):
        pass


def _foreground_is(handle: int | None) -> bool | None:
    """Windows: whether `handle` is the foreground window; None when unknown or not on Windows."""
    if sys.platform != "win32" or not handle:
        return None
    try:
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        return int(user32.GetForegroundWindow() or 0) == int(handle)
    except (AttributeError, OSError, ValueError, TypeError):
        return None


def _force_foreground(handle: int | None = None) -> None:
    """Bring the launcher in front of the terminal (or the game that just exited). `handle` is the window's own
    HWND from pygame.Window.handle; get_wm_info is only the fallback, since it is empty for a pygame.Window."""
    if sys.platform == "win32":
        # Windows blocks background processes from stealing focus; a synthetic Alt press lifts that lock.
        try:
            hwnd = handle or pygame.display.get_wm_info().get("window")
            if not hwnd:
                return
            user32 = ctypes.windll.user32
            VK_MENU, KEYUP = 0x12, 0x0002
            user32.keybd_event(VK_MENU, 0, 0, 0)
            user32.SetForegroundWindow(hwnd)
            user32.keybd_event(VK_MENU, 0, KEYUP, 0)
        except (AttributeError, OSError, pygame.error):
            pass
        return
    if sys.platform == "darwin":
        _force_foreground_macos()


def _appkit():
    """(objc, send, NSApp) through ctypes, or None; pygame exposes no AppKit handles of its own."""
    import ctypes.util

    lib = ctypes.util.find_library("objc")
    if not lib:
        return None
    objc = ctypes.cdll.LoadLibrary(lib)
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]

    def send(obj: int, sel: bytes, *args, restype=ctypes.c_void_p, argtypes=()):
        fn = objc.objc_msgSend
        fn.restype = restype
        fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, *argtypes]
        return fn(obj, objc.sel_registerName(sel), *args)

    NSApp = send(objc.objc_getClass(b"NSApplication"), b"sharedApplication")
    return (objc, send, NSApp) if NSApp else None


# titled | closable | miniaturizable | resizable. Borderless fullscreen drops the last three.
_MAC_STYLE_WINDOWED = 1 | 2 | 4 | 8
_MAC_STYLE_MINIATURIZABLE = 4
# Managed, and not a fullscreen auxiliary. MoveToActiveSpace would follow a desktop switch.
_MAC_COLLECTION_PINNED = 4 | 512


def _macos_configure_window(handle, *, style: int | None = None, level: int | None = None,
                            collection: int | None = None) -> bool:
    """Change one NSWindow. `handle` is pygame's Cocoa pointer; 0 means there is no Cocoa window (the dummy driver)."""
    if not handle or sys.platform != "darwin":
        return False
    try:
        kit = _appkit()
        if not kit:
            return False
        _, send, _app = kit
        if style is not None:
            send(handle, b"setStyleMask:", ctypes.c_ulong(style), restype=None, argtypes=[ctypes.c_ulong])
        if level is not None:
            send(handle, b"setLevel:", ctypes.c_long(level), restype=None, argtypes=[ctypes.c_long])
        if collection is not None:
            send(handle, b"setCollectionBehavior:", ctypes.c_ulong(collection), restype=None,
                 argtypes=[ctypes.c_ulong])
        return True
    except (AttributeError, OSError, TypeError, ValueError, ctypes.ArgumentError):
        return False


def _macos_apply_windowed_style(window) -> None:
    """Put the resize frame back. SDL ignores a resizable change while the fullscreen flag is still set, and
    leaving fullscreen then builds the title bar from that stale flag, so the mask is applied again here."""
    handle = getattr(window, "handle", None) or 0
    if not _macos_configure_window(handle, style=_MAC_STYLE_WINDOWED):
        return
    try:
        window.title = "CouchDoom"  # setStyleMask clears the title
    except (AttributeError, pygame.error):
        pass


def _macos_prepare_miniaturize(window) -> bool:
    """Desktop fullscreen is borderless and cannot miniaturize. Make it a normal window that stays on the Space it already occupies."""
    handle = getattr(window, "handle", None) or 0
    if not handle:
        return False
    try:
        kit = _appkit()
        if not kit:
            return False
        _, send, _app = kit
        style = int(send(handle, b"styleMask", restype=ctypes.c_ulong) or 0)
    except (AttributeError, OSError, TypeError, ValueError, ctypes.ArgumentError):
        return False
    return _macos_configure_window(handle, style=style | _MAC_STYLE_MINIATURIZABLE, level=0,
                                   collection=_MAC_COLLECTION_PINNED)


def _macos_is_miniaturized(handle) -> bool:
    if not handle:
        return True
    try:
        kit = _appkit()
        if not kit:
            return True
        _, send, _app = kit
        return bool(send(handle, b"isMiniaturized", restype=ctypes.c_bool))
    except (AttributeError, OSError, TypeError, ValueError, ctypes.ArgumentError):
        return True


def _macos_is_borderless(handle) -> bool:
    """Desktop fullscreen has no title bar. The window SDL leaves it for when minimizing does."""
    if not handle:
        return False
    try:
        kit = _appkit()
        if not kit:
            return False
        _, send, _app = kit
        return not int(send(handle, b"styleMask", restype=ctypes.c_ulong) or 0) & 1  # NSWindowStyleMaskTitled
    except (AttributeError, OSError, TypeError, ValueError, ctypes.ArgumentError):
        return False


def _disable_macos_fullscreen_shadow() -> None:
    """Avoid Tahoe's visible one-pixel fullscreen edge from the SDL Cocoa window shadow."""
    try:
        kit = _appkit()
        if not kit:
            return
        _, send, app = kit
        windows = send(app, b"windows")
        count = send(windows, b"count", restype=ctypes.c_ulong)
        for index in range(count):
            window = send(windows, b"objectAtIndex:", ctypes.c_ulong(index), argtypes=[ctypes.c_ulong])
            title = send(window, b"title")
            if title and send(title, b"UTF8String", restype=ctypes.c_char_p) == b"CouchDoom":
                send(window, b"setHasShadow:", False, restype=None, argtypes=[ctypes.c_bool])
                return
    except (AttributeError, OSError, TypeError, ValueError, ctypes.ArgumentError, pygame.error):
        pass


def _macos_hide_menu_bar(window, hidden: bool) -> None:
    """Hide the menu bar and the Dock while CouchDoom is the app in front. Its fullscreen is a window at the normal
    level (see SDL_ALLOW_TOPMOST), which would sit under them."""
    if not getattr(window, "handle", None) or sys.platform != "darwin":
        return
    try:
        kit = _appkit()
        if not kit:
            return
        _, send, app = kit
        # NSApplicationPresentationHideDock | HideMenuBar. The menu bar can't be hidden without the Dock.
        send(app, b"setPresentationOptions:", ctypes.c_ulong(2 | 8 if hidden else 0), restype=None,
             argtypes=[ctypes.c_ulong])
    except (AttributeError, OSError, TypeError, ValueError, ctypes.ArgumentError):
        pass


def _macos_window_levels(levels: list[int] | None = None) -> list[int]:
    """Drop this app's windows to the normal level (the fullscreen one sits above dialogs), or restore `levels`.
    Returns the levels they had."""
    try:
        kit = _appkit()
        if not kit:
            return []
        _, send, NSApp = kit
        windows = send(NSApp, b"windows")
        previous = []
        for i in range(send(windows, b"count", restype=ctypes.c_ulong)):
            win = send(windows, b"objectAtIndex:", ctypes.c_ulong(i), argtypes=[ctypes.c_ulong])
            previous.append(send(win, b"level", restype=ctypes.c_long))
            level = levels[i] if levels and i < len(levels) else 0
            send(win, b"setLevel:", ctypes.c_long(level), restype=None, argtypes=[ctypes.c_long])
        return previous
    except (AttributeError, OSError, TypeError, ValueError):
        return []


def _force_foreground_macos() -> None:
    """Activate via AppKit. macOS 14+ may ignore this without a prior user gesture (cooperative activation)."""
    try:
        kit = _appkit()
        if not kit:
            return
        objc, send, NSApp = kit
        # Regular policy so a bare python process can become the active app.
        send(NSApp, b"setActivationPolicy:", ctypes.c_long(0), restype=ctypes.c_long, argtypes=[ctypes.c_long])
        send(NSApp, b"activateIgnoringOtherApps:", True, restype=None, argtypes=[ctypes.c_bool])
        # Fallback used by newer AppKit; NSApplicationActivateIgnoringOtherApps = 1 << 1.
        running = send(objc.objc_getClass(b"NSRunningApplication"), b"currentApplication")
        if running:
            send(running, b"activateWithOptions:", ctypes.c_ulong(2), restype=ctypes.c_bool, argtypes=[ctypes.c_ulong])
    except (AttributeError, OSError, TypeError, ValueError):
        pass


# convert() takes the window's format, which is RGBA on macOS: fresh surfaces start at alpha 0 and
# vanish when blitted. Opaque layers convert to this no-alpha format instead, as they get on Windows/Linux.
_OPAQUE = pygame.Surface((1, 1), 0, 32, (0xFF0000, 0xFF00, 0xFF, 0))


class App:
    _back_from_game = False  # a game ran during this frame of the loop
    update_failed = False  # the last update didn't install, and this start says so
    screen = None  # set per window; the defaults let window code run before (or without) one
    refresh_hz = FALLBACK_FPS

    def __init__(
        self,
        opts: Options,
        state: State,
        windowed: bool = False,
        soundfont: str | None = None,
        problem: OptionsError | None = None,
        reload: Callable[[], Options] | None = None,
        launchers: Launchers | None = None,
        pick: bool = False,
        force_update: bool = False,
    ):
        self.opts = opts
        self.state = state
        set_language(state.language)
        self.windowed = windowed
        self._windowed_position: tuple[int, int] | None = None  # where the captioned window sat before borderless
        self._saved_window_size = state.window_size
        self._pending_window_size: tuple[int, int] | None = None
        self._pending_window_size_at = 0.0
        self._alt_enter_held = False  # key repeat would flip the window every tick while Alt+Enter is held
        self.problem = problem  # options.json missing/unreadable: the notice screen replaces the list
        self.launchers = launchers
        self.reload = reload or (launchers.load if launchers else None)
        self.picker: list[Choice | None] = []  # None is the "find it myself" row
        self.picker_sel = 0
        self.picker_opened = 0.0
        self.file_browser: FileBrowser | None = None
        self.browser_scroll = 0
        # A newer release, shown once as a notice: {"version", "current", "notes": [str], "url"}.
        self.update: dict | None = None
        self.update_offer: dict | None = None  # latest available release; kept visible in Help even after Later/Open/Skip
        self._update_pending_prompt: dict | None = None
        self.update_sel = 1
        self.update_opened = 0.0
        self.update_choice: str | None = None
        self.update_job: Future | None = None
        self.update_notes_job: Future | None = None
        self.update_pool: ThreadPoolExecutor | None = None
        self.update_started = 0.0
        self.update_install_job: Future | None = None
        self.update_cancel: threading.Event | None = None
        self.update_progress: tuple[str, int, int | None] = ("checking", 0, None)  # see self_update.PHASES
        self.update_error: str | None = None
        self.update_handoff = False  # quitting so the apply helper can swap; skip interpreter shutdown
        # After an update, the notes for every release since the last one that ran: {"version", "previous", "sections"}.
        self.whats_new = whats_new.pending(state.seen_version, state.returning, __version__)
        self.whats_new_opened = 0.0
        self.whats_new_scroll = 0.0
        self.whats_new_view = 0.0
        if state.seen_version != __version__:
            state.set_seen_version(__version__)
        self.force_update = force_update
        self.playtime = playtime.Playtime(config.STATE_DIR / playtime.FILE_NAME)
        self.soundfont_choice = soundfont
        self._engine_soundfonts: dict[tuple, Path | None] = {}

        # Check while the window, assets, and music are being initialized so a ready notice can appear promptly.
        self._start_update_check(time.monotonic())

        _set_dpi_aware()
        # SDL drops the click that focuses the window, so the first click seemed to do nothing.
        os.environ.setdefault("SDL_MOUSE_FOCUS_CLICKTHROUGH", "1")
        if sys.platform == "darwin":
            # SDL raises a fullscreen window above everything each time it gets the focus, the Cmd+Tab switcher included.
            os.environ.setdefault("SDL_ALLOW_TOPMOST", "0")
        if not windowed:
            os.environ.setdefault("SDL_VIDEO_WINDOW_POS", "0,0")
            # Stay on the current Space, like GZDoom's default fullscreen, so launching a game doesn't swipe between Spaces.
            os.environ.setdefault("SDL_VIDEO_MAC_FULLSCREEN_SPACES", "0")
        pygame.mixer.pre_init(44100, 32, 2, 1024)
        pygame.init()
        pygame.key.set_repeat(*keyboard_repeat_timing())
        pygame.display.set_caption("CouchDoom")
        self.input = Input()

        self.soundfont = find_soundfont(soundfont)
        self.music: MusicPlayer | None = None
        self.sfx: Sfx | None = None
        self._music_sel: int | None = None
        self._music_since = 0.0
        self._audio_up()

        self.commands: list[LaunchCommand] = build_commands(opts)
        self.filter = ""
        self.mode = "list"  # "list" | "menu" | "search" | "info" | "help" | "launcher" | "browse" | "update"
        self.menu_sel = 0
        self.menu_opened = 0.0
        self.menu_status = ""
        self.menu_status_at = 0.0
        self.quit_at: float | None = None
        self.help_scroll = 0.0
        self.help_view = 0.0
        self.help_tab = 0
        self.help_scrolls = [0.0, 0.0]
        self.info_tab = 0
        self.info_scrolls = [0.0] * INFO_TAB_COUNT  # per-tab position, kept while the sheet is open
        self.info_scroll = 0.0
        self.info_view = 0.0
        self.info_opened = 0.0
        self.info_lines: tuple[tuple, list[str]] = ((), [])
        self.osk = [0, 0]
        self.cursor: int | None = None  # where the pad types into the filter; None is the end
        self.osk_moved = 0.0
        self.toast: Toast | None = None
        self._song_card: SongCard | None = None
        self._caco = False  # see _summon_caco
        self._caco_born = float("-inf")
        self._footer_end = 0  # where the footer's buttons stop
        self._song_seen: str | None = None  # the track the card was last for
        self.quit_armed_until = 0.0
        self.ignore_until = 0.0
        self.hits: list[Hit] = []
        self.mouse_on = False
        self.mouse_travel = 0
        self.free_scroll: float | None = None  # set by the wheel; pad/keyboard moves hand scrolling back to the selection
        self.scrollbars: dict[str, tuple[pygame.Rect, int, float]] = {}  # kind -> (track on screen, thumb height, max scroll)
        self.drag: tuple[str, int] | None = None  # scrollbar being dragged, and where on the thumb it was grabbed
        self.mouse_pos = (0, 0)
        self.hot_rect: pygame.Rect | None = None  # what the pointer is over, from the last frame drawn
        self._hand = False
        self.running = True
        self.hidden = False  # minimized or hidden: the loop ticks slowly and skips drawing
        self._fps_clock: pygame.time.Clock | None = None  # set in run() when the dev overlay is on
        self._fps_hz = 0
        self._presented_at = 0.0
        self._frame_period = 0.0  # learned vblank spacing; 0 until present() has shown what this window actually does
        self._idle_fps = idle_fps(getattr(self.state, "idle_fps", IDLE_FPS))
        self._last_activity = time.monotonic()  # last input, or anything else that starts motion on screen
        self._attract_after = attract_seconds(getattr(self.state, "attract_seconds", ATTRACT_AFTER_SECONDS))
        self._attract_music_mode = attract_music(getattr(self.state, "attract_music", "slide"))
        self._attract_active = False
        self._attract_started = 0.0
        self._attract_fade_out: float | None = None
        self._attract_deck: list[int] = []
        self._attract_ineligible: set[int] = set()
        self._attract_uncached: set[int] = set()  # skipped only until the background scan reaches them
        self._attract_retry_at = 0.0
        self._attract_last_idx: int | None = None
        self._attract_seen: set[int] = set()  # shown in this round, which goes on when attract mode starts again
        self._attract_looks: list[bytes] = []  # and what those looked like
        self._attract_info: dict[int, tuple[bytes, Theme]] = {}  # each picture's thumbnail and colors
        self._attract_last_motion: int = -1
        self._attract_since_wall = 0  # games shown since the cover wall last passed
        self._attract_wall_order: list[int] = []  # presets, the ones the wall showed longest ago first
        self._attract_prev: _AttractSlide | None = None
        self._attract_curr: _AttractSlide | None = None
        self._attract_next_ready: tuple[int, pygame.Surface, pygame.Surface | None] | None = None
        self._attract_wall: tuple[int, pygame.Surface, pygame.Surface | None] | None = None  # goes before the next game
        self._attract_art_job: tuple[int, Future] | None = None
        self._attract_cache: OrderedDict[int, tuple[pygame.Surface | None, pygame.Surface | None]] = OrderedDict()
        self._focused_at = float("-inf")  # when the window last gained focus
        self._focused = True  # updated from window focus events; used to ignore clicks outside the app
        self._carried: list = []  # events gathered while sleeping in an idle frame, handled at the next one

        self.art_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="titleart")
        self.art_jobs: dict[int, Future] = {}
        self.art_render_jobs: dict[int, Future] = {}
        self.logo_render_jobs: dict[int, Future] = {}
        self.art_cache: OrderedDict[int, pygame.Surface | None] = OrderedDict()
        self.art_layers: list[tuple[int, pygame.Surface | None, float]] = []
        self._walls: OrderedDict[tuple, tuple[pygame.Surface | None, bool]] = OrderedDict()  # key -> (wall, final)
        self._wall_want: tuple[tuple, float] | None = None  # the selected category's key, and since when
        self._wall_job: tuple[tuple, bool, Future] | None = None  # key, whether the cache pass was over, job
        self.readmes: dict[int, Readme | None] = {}
        self.endooms: dict[int, Endoom | None] = {}
        self.logos: dict[int, pygame.Surface | None] = {}
        self._tube: Tube | None = None
        self._tube_job: Future | None = None
        self._tube_on_at: float | None = None  # when its picture started to come up
        self.themes: dict[int, Theme] = {}
        self.theme = HOUSE
        self.theme_from: Theme | None = None  # set while the previous theme fades out
        self.theme_born = 0.0
        self.theme_t = 1.0
        self._theme_bgs: OrderedDict[int, pygame.Surface] = OrderedDict()
        self._theme_bars: OrderedDict[int, pygame.Surface] = OrderedDict()
        self._theme_layers: OrderedDict[int, dict] = OrderedDict()
        # The full-screen background is that column scaled across. The canvas draws the column and skips the upload.
        self._bg_columns: weakref.WeakKeyDictionary[pygame.Surface, pygame.Surface] = weakref.WeakKeyDictionary()
        self._footer_band: pygame.Surface | None = None
        self._detail_panel: tuple[tuple, tuple, pygame.Surface] | None = None
        self._warm_generation = 0  # bumped per cache-warming pass; older workers stop when it moves on
        self._warm_allowed = threading.Event()  # cleared while a game runs
        self._warm_allowed.set()
        self._warm_begun = 0.0
        self._warm_progress: tuple[int, int] | None = None  # (done, total) while a pass is walking presets
        self._warm_immediate = False  # the count is on screen
        self._warm_announce = False  # this pass should say "Refreshed" when it finishes

        self.rows: list[Row] = []
        self.collapsed_sections: set[str] = set()
        self.current = 0
        self.cur_row = -1  # a preset can appear twice (Favorites + its section); this says which copy
        self._pick_start()
        self._rebuild_rows()

        self._open_window()
        self.scroll = self._target_scroll()
        self.bar_y = self.row_y[self._sel_row()] if self.rows else 0
        self.thumb_scroll, self.thumb_moved = self.scroll, -math.inf
        self._loading_cache: tuple | None = None
        self.detail_changed = time.monotonic()
        self._warm_cache()
        self._report_update_result()
        if pick:
            self._open_picker()
        _settle_heap()

    def _pick_start(self) -> None:
        names = {p.name: i for i, p in enumerate(self.opts.presets)}
        favs = [f for f in self.state.favorites if f in names]
        # Favorites lead the list, so start there; the last-played one if it is a favorite.
        start = self.state.last_played if self.state.last_played in favs or not favs else favs[0]
        self.current = names.get(start, 0)

    @property
    def blocked(self) -> bool:
        """Nothing to pick from: the notice screen stands in for the list and details."""
        return self.problem is not None or not self.opts.presets

    def _reload(self) -> None:
        if not self.reload:
            return
        try:
            opts = self.reload()
        except OptionsError as exc:
            self.problem = exc
            if self.launchers and self.launchers.must_pick:
                self._open_picker()  # the second look found several: the player has to say which
                return
            self._sound("error")
            self._notify(tr("toast.still_same", detail=f"{exc.title[0].lower()}{exc.title[1:]}"), ERROR)
            return
        in_menu = self.mode == "menu"
        self._warm_announce = in_menu  # only a refresh from the menu reports done; switching launchers stays quiet
        self._apply(opts, announce=not in_menu)

    def _apply(self, opts: Options, *, announce: bool = True) -> None:
        """Show a freshly loaded set of presets: a reload, or another launcher picked."""
        for job in self.art_jobs.values():
            job.cancel()
        for job in self.art_render_jobs.values():
            job.cancel()
        for job in self.logo_render_jobs.values():
            job.cancel()
        for cache in (self.art_jobs, self.art_render_jobs, self.logo_render_jobs, self.art_cache, self.readmes, self.endooms, self.logos, self.themes, self._attract_cache):
            cache.clear()
        self._attract_active = False
        self._attract_fade_out = None
        self._attract_deck.clear()
        self._attract_ineligible.clear()
        self._attract_uncached.clear()
        self._attract_retry_at = 0.0
        self._attract_last_idx = None
        self._attract_seen.clear()
        self._attract_looks.clear()
        self._attract_info = {}  # a new one: a slide still rendering may write to the old
        self._attract_wall_order.clear()
        self._attract_prev = None
        self._attract_curr = None
        self._attract_next_ready = None
        self._attract_wall = None
        if self._attract_art_job is not None:
            self._attract_art_job[1].cancel()
            self._attract_art_job = None
        self.art_layers.clear()
        self._walls.clear()
        self._wall_want = self._wall_job = None
        self.opts, self.problem = opts, None
        self.commands = build_commands(opts)
        self._audio_down()  # sounds and SoundFont come from the engines and IWADs in the new settings
        self._engine_soundfonts.clear()
        self.soundfont = find_soundfont(self.soundfont_choice)
        self._audio_up()
        self.filter = ""
        self._pick_start()
        self._rebuild_rows()
        self.scroll = self._target_scroll()
        self.bar_y = self.row_y[self._sel_row()] if self.rows else 0
        self.detail_changed = time.monotonic()
        self._warm_cache()
        _settle_heap()
        if opts.presets:
            self._sound("open")
            if announce:
                count = len(opts.presets)
                loaded = (tr("toast.loaded_from", count=count, launcher=opts.launcher) if opts.launcher
                          else tr("toast.loaded", count=count, source=""))
                self._notify(loaded, MUTED)
        else:
            self._sound("error")

    # ---------- launcher picker ----------

    def _open_picker(self) -> None:
        if not self.launchers:
            return
        # Startup already discovered these choices. Re-scanning and loading every settings file here made F4 stall.
        choices = self.launchers.choices
        self.picker = [*choices, None]
        current = self.launchers.current
        self.picker_sel = next((i for i, c in enumerate(choices) if current and c.id == current.id), 0)
        self.picker_opened = time.monotonic()
        self.mode = "launcher"
        self._sound("open")

    def _on_picker_action(self, action: Action, *, repeat: bool = False) -> None:
        if action in (Action.UP, Action.DOWN):
            step = -1 if action == Action.UP else 1
            target = self.picker_sel + step
            sel = max(0, min(len(self.picker) - 1, target)) if repeat else target % len(self.picker)
            if sel != self.picker_sel:
                self.picker_sel = sel
                self._sound("move")
        elif action == Action.CONFIRM:
            self._picker_pick(self.picker_sel)
        elif action == Action.BACK:
            self._close_overlay()

    def _picker_hover(self, i: int) -> None:
        if i != self.picker_sel:
            self.picker_sel = i
            self._sound("move")

    def _picker_pick(self, i: int) -> None:
        self.picker_sel = i
        choice = self.picker[i]
        if choice is None:
            self._open_browser()
            return
        current = self.launchers.current
        if current and choice.id == current.id and not self.problem:
            self._close_overlay()
            return
        self._choose(choice)

    # ---------- what's new after an update ----------

    def _poll_whats_new(self, now: float) -> None:
        """Open once the list is showing, so the launcher picker or a problem screen comes first."""
        if not self.whats_new or self.mode != "list":
            return
        if self.force_update and self.update_job is not None:
            return
        if self.blocked or now < self.ignore_until:
            return
        self.whats_new_opened = now
        self.whats_new_scroll = self.whats_new_view = 0.0
        self.mode = "whatsnew"
        self._sound("open")

    def _close_whats_new(self) -> None:
        self.whats_new = None
        self.whats_new_scroll = self.whats_new_view = 0.0
        self._close_overlay()

    # ---------- update notice ----------

    def _open_update(self, info: dict) -> None:
        self._update_pending_prompt = None
        self.update = info
        packaged = bool(getattr(sys, "frozen", False))
        choices = update_choices(info, packaged)
        # First row is the update itself: install when this build can, otherwise open the release.
        self.update_sel = next(i for i, item in enumerate(choices) if item[0] in ("install", "open"))
        self.update_choice = None
        self.update_opened = time.monotonic()
        self.mode = "update"
        self._sound("open")
        if self.force_update and packaged and info.get("asset"):
            self._start_update_install()

    def _update_cancellable(self) -> bool:
        return self.update_install_job is not None and self.update_progress[0] != "preparing"

    def _on_update_action(self, action: Action) -> None:
        choices = update_choices(self.update, bool(getattr(sys, "frozen", False)))
        if action == Action.BACK and self._update_cancellable() and self.update_cancel:
            self.update_cancel.set()
            return
        if self.update_install_job is not None:
            return
        if action in (Action.UP, Action.DOWN):
            sel = max(0, min(len(choices) - 1, self.update_sel + (-1 if action == Action.UP else 1)))
            if sel != self.update_sel:
                self.update_sel = sel
                self._sound("move")
        elif action == Action.CONFIRM:
            self._update_pick(self.update_sel)
        elif action == Action.BACK:
            self._update_pick(next(i for i, item in enumerate(choices) if item[0] == "later"))

    def _update_hover(self, i: int) -> None:
        if i != self.update_sel:
            self.update_sel = i
            self._sound("move")

    def _update_pick(self, i: int) -> None:
        choices = update_choices(self.update, bool(getattr(sys, "frozen", False)))
        if not 0 <= i < len(choices):
            return
        self.update_sel = i
        self.update_choice = choices[i][0]
        info = self.update or {}
        if self.update_install_job is not None and self.update_choice != "install":
            return
        if self.update_choice == "install":
            if self.update_install_job is not None:
                if self._update_cancellable() and self.update_cancel:
                    self.update_cancel.set()
                return
            self._start_update_install()
            return
        if self.update_choice == "open" and info.get("url"):
            try:
                webbrowser.open(info["url"])
            except webbrowser.Error:
                pass
            # Counts as "later": if they don't update, the notice returns next launch.
        elif self.update_choice == "skip" and info.get("version"):
            self.state.skip_update(info["version"])
            self.update_offer = {**info, "remind": False}
        self._close_overlay()

    def _start_update_install(self) -> None:
        info = self.update or {}
        asset = info.get("asset")
        if not asset or self.update_install_job and not self.update_install_job.done():
            return
        install_path = self_update.installation_path(Path(sys.executable), asset.target)
        if install_path is None:
            self.update_error = tr("update.packaged_only")
            return
        self.update_error = None
        self.update_progress = ("checking", 0, None)
        self.update_cancel = threading.Event()
        if self.update_pool is None:
            self.update_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="update")

        def progress(phase: str, done: int, total: int | None) -> None:
            self.update_progress = (phase, done, total)
            if phase == "verifying":
                time.sleep(UPDATE_VERIFY_HOLD_SECONDS)  # the hash is ready at the last byte; let the step read

        self.update_install_job = self.update_pool.submit(
            self_update.download_and_prepare, asset, info["version"], staging_root=install_path.parent,
            platform=asset.target, progress=progress, cancel=self.update_cancel)

    def _start_update_check(self, now: float) -> None:
        if not self.force_update and (not self.state.update_check or updates.disabled()):
            return
        self.update_started = now
        self.update_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="update")  # apart from the art pool: a slow network must not stall title art
        self.update_job = self.update_pool.submit(updates.check, __version__, self.state.update_skip, force=self.force_update)

    def _poll_update(self, now: float) -> None:
        """Show the notice once, a few seconds in, and only from the plain list so it never interrupts anything."""
        install_job = self.update_install_job
        if install_job is not None and install_job.done():
            self.update_install_job = None
            staged = None
            cancelled = bool(self.update_cancel and self.update_cancel.is_set())
            try:
                staged = install_job.result()
                if cancelled:
                    self_update.discard_staged(staged)
                    self.update_error = tr("update.cancelled")
                    return
                # Only a process spawn here: the job already unpacked and copied everything.
                info = self.update or {}
                install_path = self_update.installation_path(Path(sys.executable), info["asset"].target)
                self_update.launch_apply_helper(staged, install_path, os.getpid(), info["asset"].target,
                                                config.STATE_DIR / self_update.RESULT_FILE)
                # The helper waits for this process to exit. Leave via os._exit once pygame is down:
                # interpreter shutdown frees tinysoundfont, and the unpatched Intel build aborts there.
                # That crash dialog is the update "exiting with a crash" before the new copy opens.
                self.update_handoff = True
                self.running = False
            except Exception as exc:
                if staged:
                    self_update.discard_staged(staged)
                if cancelled:
                    self.update_error = tr("update.cancelled")
                else:
                    self.update_error = str(exc)
                    self._sound("error")
        job = self.update_job
        if job is not None and job.done():
            self.update_job = None
            try:
                info = job.result()
            except Exception:
                info = None
            if info:
                self.update_offer = info
                # Offering the same update right after saying it failed reads as a contradiction. Help still has it.
                if (info.get("remind", True) or self.force_update) and not self.update_failed:
                    self._update_pending_prompt = info
        self._keep_update_notes_in_language()
        pending = getattr(self, "_update_pending_prompt", None)
        if pending is not None and now - self.update_started >= UPDATE_DELAY_SECONDS:
            if self.mode == "list" and now >= self.ignore_until:
                self._update_pending_prompt = None
                self._open_update(pending)

    def _keep_update_notes_in_language(self) -> None:
        """The notice's notes were translated when it was fetched. Fetch them again if the language changed since."""
        info, job = getattr(self, "update_offer", None), getattr(self, "update_notes_job", None)
        if job is not None:
            if not job.done():
                return
            self.update_notes_job = None
            if info:
                try:
                    info.update(job.result())
                except Exception as exc:
                    log.write("translated notes failed", f"{type(exc).__name__}: {exc}")
                    info["language"] = current_language()  # don't ask again every frame
        # An older language's notes may have just arrived, so this looks again. A failed download leaves English.
        if (info and getattr(self, "update_pool", None) is not None and self.update_install_job is None
                and info.get("language", current_language()) != current_language()):
            self.update_notes_job = self.update_pool.submit(updates.notes_in, info, current_language())

    def _accept_update(self, info: dict | None) -> None:
        if not info:
            return
        self.update_offer = info
        if info.get("remind", True) or self.force_update:
            self._open_update(info)

    def _report_update_result(self) -> None:
        result = self_update.take_result(config.STATE_DIR / self_update.RESULT_FILE)
        if result is None:
            return
        if result["ok"]:
            if self.whats_new:
                return  # the What's new screen already says which version this is
            self.toast = Toast(tr("toast.updated", version=__version__), self.theme.label, time.monotonic(), ttl=6.0)
        else:
            self.update_failed = True
            log.write("update failed", str(result.get("error", "")))
            self.toast = Toast(tr("toast.update_failed"), ERROR, time.monotonic(), ttl=8.0)

    def _choose(self, choice: Choice, added: bool = False) -> None:
        try:
            opts = self.launchers.choose(choice, added)
        except OptionsError as exc:
            self._notify(exc.title, ERROR)
            self._sound("error")
            return
        self.mode = "list"
        self._apply(opts)

    def _open_browser(self, directory: Path | None = None) -> None:
        names = {name for source in SOURCES for name in (*source.module.EXES, *source.module.SETTINGS_NAMES)}
        names.update(easter_eggs.SELF_EXECUTABLE_NAMES)
        if config.FROZEN:
            names.update(path.name for path in easter_eggs.self_paths())
        start = directory or config.self_location() or (config.PROJECT_ROOT if config.SOURCE_TREE else None)
        labels = {".zdl": "ZDL"}
        for source in SOURCES:
            for name in (*source.module.EXES, *source.module.SETTINGS_NAMES):
                # Both Doom Launchers share a database name; the first keeps it.
                labels.setdefault(name, getattr(source.module, "LABELS", {}).get(name, source.module.NAME))
        self.file_browser = FileBrowser(start=start, names=names, include=easter_eggs.self_matcher(), labels=labels)
        self.browser_scroll = 0
        self.mode = "browse"
        self._sound("open")

    def _browser_action(self, action: Action, *, wrap: bool = True) -> None:
        browser = self.file_browser
        if browser is None:
            self.mode = "launcher"
            return
        before = browser.directory, browser.selected, browser.show_all
        if action == Action.UP:
            browser.move(-1, wrap=wrap)
        elif action == Action.DOWN:
            browser.move(1, wrap=wrap)
        elif action in (Action.PAGE_UP, Action.LEFT):
            page_size = self._browser_page_size()
            browser.move(-page_size, wrap=False)
            self.browser_scroll = max(0, self.browser_scroll - page_size)
        elif action in (Action.PAGE_DOWN, Action.RIGHT):
            page_size = self._browser_page_size()
            browser.move(page_size, wrap=False)
            self.browser_scroll += page_size
        elif action == Action.HOME:
            browser.move(-browser.selected, wrap=False)
            self.browser_scroll = 0
        elif action == Action.END:
            browser.move(len(browser.entries) - 1 - browser.selected, wrap=False)
            self.browser_scroll = max(0, len(browser.entries) - self._browser_page_size())
        elif action == Action.ALT:
            browser.toggle_all()
            self.browser_scroll = 0
        elif action == Action.CONFIRM:
            entry = browser.entries[browser.selected] if browser.entries else None
            if entry is not None and entry.root_selector:
                browser.select_root(entry.path)
                self.browser_scroll = 0
            elif entry is not None and entry.parent_selector:
                browser.back()
            else:
                if entry is not None and not entry.is_dir and (reaction := easter_eggs.react_to_pick(entry.path)):
                    self._show_reaction(reaction)
                    return
                path = browser.open_selected()
                if path is not None:
                    self.file_browser = None
                    self.mode = "launcher"
                    self._on_drop(path)
        elif action == Action.BACK:
            if browser.back():
                browser.move(0)
            else:
                self.file_browser = None
                self.mode = "launcher"
                self._sound("close")
        page_size = self._browser_page_size()
        if browser.selected < self.browser_scroll:
            self.browser_scroll = browser.selected
        elif browser.selected >= self.browser_scroll + page_size:
            self.browser_scroll = browser.selected - page_size + 1
        self.browser_scroll = max(0, min(self.browser_scroll, max(0, len(browser.entries) - page_size)))
        if self.mode == "browse" and before != (browser.directory, browser.selected, browser.show_all):
            self._sound("move")

    def _browser_head_h(self) -> int:
        """Title plus the folder path; the drive list has no path line."""
        browser = self.file_browser
        return int((64 if browser is not None and browser.selecting_root else 92) * self.s)

    def _browser_page_size(self) -> int:
        pad, row_h, head_h = int(28 * self.s), int(54 * self.s), self._browser_head_h()
        max_height = self.h - self.footer_h - int(32 * self.s)
        return max(1, min(16, (max_height - 2 * pad - head_h) // row_h))

    def _on_drop(self, path: Path) -> None:
        """A file or folder dropped on the window, or picked in the browser: use the launcher it belongs to."""
        if reaction := easter_eggs.react_to_pick(path):
            self._show_reaction(reaction)
            return
        if not self.launchers:
            if path.is_dir() and (reaction := easter_eggs.react_to_folder(path)):
                self._show_reaction(reaction)
            return
        choice = self.launchers.add(path)
        if choice is None:
            if path.is_dir() and (reaction := easter_eggs.react_to_folder(path)):
                self._show_reaction(reaction)
                return
            exe = next((s for s in SOURCES if path.name.lower() in s.module.EXES), None)
            if exe:
                self._notify(tr("toast.no_settings", name=exe.name), ERROR)
            else:
                self._notify(tr("toast.not_launcher", name=path.name), ERROR)
            self._sound("error")
            return
        self._choose(choice, added=True)

    def _show_reaction(self, reaction: easter_eggs.Reaction) -> None:
        """The only place an easter egg is presented, so handlers stay free of message and sound details."""
        self._notify(tr(reaction.key) if reaction.key else reaction.message, self.theme.label)
        if reaction.sound and self.state.menu_sounds and self.sfx:
            self.sfx.play(reaction.sound)

    def _summon_caco(self, on: bool) -> None:
        """Easter egg: the sofa is a cacodemon everywhere, until the app closes or Help sends it away."""
        self._caco = on
        self._caco_born = time.monotonic()
        self._sound("caco" if on else "secret")

    def _blit_sofa(self, sofa: pygame.Surface, spot: pygame.Rect, now: float) -> None:
        """The sofa, teleporting in when the cacodemon has just come or gone: a green flash, and it springs up."""
        t = (now - self._caco_born) / CACO_SECONDS
        if not 0 <= t < 1:
            self.screen.blit(sofa, spot)
            return
        fog = getattr(self, "_caco_fog", None)
        if fog is None:
            fog = self._caco_fog = pygame.Surface((48, 48), pygame.SRCALPHA)
            for x in range(48):
                for y in range(48):
                    fog.set_at((x, y), (110, 255, 90, round(255 * _smoothstep(1 - math.hypot(x - 23.5, y - 23.5) / 23.5))))
        size = int(spot.width * (0.9 + 0.9 * _ease_out(t)))
        cloud = pygame.transform.smoothscale(fog, (size, size))
        cloud.set_alpha(int(255 * (1 - t) ** 1.5))
        rise = min(1.0, t / 0.6) - 1
        tall = 1 + 2.7 * rise ** 3 + 1.7 * rise ** 2  # past full height and back
        body = pygame.transform.smoothscale(sofa, (max(1, int(spot.width * (1.25 - 0.25 * tall))), max(1, int(spot.height * tall))))
        self.screen.blit(body, body.get_rect(midbottom=spot.midbottom))
        self.screen.blit(cloud, cloud.get_rect(center=spot.center))

    # ---------- audio ----------

    def _audio_up(self) -> None:
        if not pygame.mixer.get_init():
            try:
                pygame.mixer.init(44100, 32, 2, 1024)
            except pygame.error:
                return
        pygame.mixer.set_num_channels(8)
        pygame.mixer.set_reserved(3)
        self.music = MusicPlayer(self.soundfont, tuple(pygame.mixer.Channel(c) for c in MUSIC_CHANNELS))
        self.sfx = Sfx(self.opts, pygame.mixer.Channel(MOVE_CHANNEL))

    def _audio_down(self) -> None:
        """Release the audio device while a game runs; some engines open it exclusively."""
        if self.music:
            self.music.shutdown()
        self.music = self.sfx = None
        self._music_sel = None
        pygame.mixer.quit()

    def _sound(self, name: str) -> bool:
        if self.state.menu_sounds and self.sfx:
            return self.sfx.play(name)
        return False

    def _set_music_volume_scale(self, scale: float, fade_ms: int = 0) -> None:
        setter = getattr(getattr(self, "music", None), "set_volume_scale", None)
        if setter is None:
            return
        try:
            setter(scale, fade_ms=fade_ms)
        except TypeError:
            setter(scale)

    def _update_music(self, now: float) -> None:
        if not self.music:
            return
        self.music.update()
        if not self.state.music:
            self._set_music_volume_scale(1.0)
            self.music.request(None)
            return
        if getattr(self, "_attract_active", False):
            mode = getattr(self, "_attract_music_mode", "slide")
            if mode == "off":
                self._set_music_volume_scale(1.0)
                self.music.request(None)
                return
            if mode == "slide":
                # Fade down after normalization so tracks stay level but quieter in attract mode.
                self._set_music_volume_scale(ATTRACT_MUSIC_VOLUME, fade_ms=1200)
                curr = getattr(self, "_attract_curr", None)
                if curr is not None and curr.idx < len(self.opts.presets):
                    if curr.idx >= 0:  # the cover wall has no track: the last game's plays on
                        p = self.opts.presets[curr.idx]
                        self.music.request(("attract", curr.idx), soundfont=self._music_font(p), preset=p)
                    # Render the next slide's track during this slide, not on the transition frame.
                    if now - curr.born >= ATTRACT_CROSSFADE_SECONDS + ATTRACT_PREFETCH_DELAY:
                        nxt = getattr(self, "_attract_next_ready", None)
                        warm = getattr(self.music, "warm", None)
                        if nxt is not None and warm is not None:
                            nidx = nxt[0]
                            if 0 <= nidx < len(self.opts.presets) and nidx != curr.idx:
                                pn = self.opts.presets[nidx]
                                warm(("attract", nidx), soundfont=self._music_font(pn), preset=pn)
                return
            # "keep": leave whatever was playing before attract mode started untouched.
            self._set_music_volume_scale(1.0)
            return
        self._set_music_volume_scale(1.0, fade_ms=800)
        moved = self.current != self._music_sel
        if moved:
            self._music_sel, self._music_since = self.current, now
        if not self.rows or self._category_selected():
            self.music.request(None)
        elif self.music.want == self.current:
            # Playing (tracks repeat until the selection moves on) or loading.
            # Meanwhile render the neighbours, so the next move starts from the cache.
            self._warm_nearby_music()
        elif now - self._music_since >= DWELL_SECONDS:
            p = self.opts.presets[self.current]
            self.music.request(self.current, soundfont=self._music_font(p), preset=p)
        elif moved:
            # A track the next preset doesn't share fades now rather than trailing through the dwell and the
            # next track's preparation.
            p = self.opts.presets[self.current]
            self.music.leave(self.current, soundfont=self._music_font(p), preset=p)

    def _warm_nearby_music(self) -> None:
        """One neighbour at a time, the one below the selection first: that is where a held direction goes."""
        music = self.music
        if not music or music.job or music.pending or not self.rows:
            return
        sel = self._sel_row()
        if self.rows[sel].kind != "preset":
            return
        seen: list[int] = []
        rows = self.rows
        # Below first, then above; stepping by index rather than copying the whole list every frame.
        for i in _outward(sel, len(rows)):
            row = rows[i]
            if row.kind == "preset" and row.preset != self.current and row.preset not in seen:
                seen.append(row.preset)
                if len(seen) == 2:
                    break
        for idx in seen:
            p = self.opts.presets[idx]
            music.warm(idx, soundfont=self._music_font(p), preset=p)
            if music.job:
                return

    def _music_font(self, preset: Preset) -> Path | None:
        overrides = (self.soundfont_choice, os.environ.get("DOOMRUNNER_SOUNDFONT"))
        engine_font = None
        if not any(font and Path(font).is_file() for font in overrides):
            engine_font = self._engine_soundfont_for(self.opts.engine_for(preset))
        return engine_font or self.soundfont

    def _set_music(self, on: bool) -> None:
        if self.state.music == on:
            return
        self.state.set_music(on)
        self._music_sel = None
        self._sound("open" if on else "close")
        log.write("music: toggled", "Title music on" if on else "Title music off")

    def _toggle_favorite(self) -> None:
        if not self.rows:
            return
        sel = self._sel_row()
        was_fav, old_y = self.rows[sel].fav, self.row_y[sel]
        next_below = next((row.preset for row in self.rows[sel + 1:] if row.kind == "preset"), None) if was_fav else None
        on = self.state.toggle_favorite(self.opts.presets[self.current].name)
        self._rebuild_rows()
        if not on and next_below is not None:
            self.current = next_below
        copies = [i for i, r in enumerate(self.rows) if r.kind == "preset" and r.preset == self.current]
        if copies:
            self.cur_row = next((i for i in copies if self.rows[i].fav == was_fav), copies[0])
            # Rows above may have appeared or vanished; shift the view with them so the cursor stays put.
            shift = self.row_y[self.cur_row] - old_y
            self.scroll += shift
            self.bar_y += shift
        self._sound("open" if on else "close")
        self._notify(tr("toast.added_favorite") if on else tr("toast.removed_favorite"), self.theme.label if on else MUTED)

    # ---------- window / layout ----------

    def _open_window(self) -> None:
        # Right after a game exits, Windows may still be freeing its window objects, and creating ours fails with
        # "used all of its system allowance of handles". That clears within seconds, so wait instead of crashing.
        for attempt in range(WINDOW_RETRIES):
            try:
                return self._create_window()
            except pygame.error as exc:
                if attempt == WINDOW_RETRIES - 1:
                    raise
                if attempt == 0:
                    log.write("window retry", f"{exc}\nTrying again for up to {WINDOW_RETRIES // 2} seconds.")
                time.sleep(0.5)
                self._close_window()
                pygame.display.init()
                pygame.display.set_caption("CouchDoom")

    def _close_window(self) -> None:
        """Release Pygame's display surface before destroying its window or video subsystem."""
        if isinstance(self.screen, canvas.Canvas):
            self.screen.close()  # textures and renderer first: SDL frees them with the window
        self.screen = None
        if self.window is not None:
            self.window.destroy()
            self.window = None
        pygame.display.quit()

    def _create_window(self) -> None:
        _set_window_icon()  # display.quit() after a game forgets it
        size = self._windowed_size() if self.windowed else pygame.display.get_desktop_sizes()[0]
        self.window = None
        self.dpi = 1.0
        if sys.platform == "darwin":
            # display.set_mode renders in points and macOS upscales it on Retina; draw at backing pixels instead.
            self.window = pygame.Window("CouchDoom", size, allow_high_dpi=True, resizable=self.windowed)
            if not self.windowed:
                # A borderless window sits under the menu bar and Dock; fullscreen hides them.
                self.window.set_fullscreen(desktop=True)
                for _ in range(30):
                    pygame.event.pump()
                    time.sleep(0.01)
                _disable_macos_fullscreen_shadow()
                _macos_hide_menu_bar(self.window, True)
            self._arm_window_resize()
            if self.windowed:
                _macos_apply_windowed_style(self.window)  # creation can still omit the resize bit on Tahoe
            self.screen = self._pick_window_target(self.window)
            self.dpi = self.screen.get_width() / self.window.size[0]
            _set_window_icon(self.window)  # Window() just installed pygame's Dock icon
        else:
            # Windows and Linux get a pygame.Window too, so the canvas can draw into it. Borderless at the desktop's
            # size, not exclusive fullscreen: that would change the display mode, and the window should track the
            # desktop's refresh the way a normal one does. The windowed one has a resize frame, so it can snap.
            self.window = pygame.Window("CouchDoom", size, allow_high_dpi=True, borderless=not self.windowed,
                                        resizable=self.windowed,
                                        position=pygame.WINDOWPOS_UNDEFINED if self.windowed else (0, 0))
            self._arm_window_resize()
            self.screen = self._pick_window_target(self.window)
            self.dpi = self.screen.get_width() / self.window.size[0]
            _set_window_icon(self.window)  # the taskbar shows pygame's logo otherwise
        self.refresh_hz = display_refresh_rate()  # per window: get_current_refresh_rate needs the window to exist
        log.write("display refresh", f"{self.refresh_hz} Hz")
        self._mouse_off()
        pygame.key.start_text_input()
        self._layout()
        _force_foreground(self.window.handle or None)

    def _desktop_size(self) -> tuple[int, int] | None:
        try:
            sizes = pygame.display.get_desktop_sizes()
        except pygame.error:
            return None
        if not sizes or sizes[0][0] < 1 or sizes[0][1] < 1:
            return None
        return sizes[0]

    def _windowed_minimum(self) -> tuple[int, int]:
        desktop = self._desktop_size()
        if desktop is None:
            return WINDOWED_MIN
        return (min(WINDOWED_MIN[0], desktop[0]), min(WINDOWED_MIN[1], desktop[1]))

    def _windowed_size(self) -> tuple[int, int]:
        """The size to open a window at: the last one the player left, else 1440×810, kept on the desktop."""
        saved = getattr(getattr(self, "state", None), "window_size", None)
        width, height = WINDOWED_SIZE if saved is None else (int(saved[0]), int(saved[1]))
        least = self._windowed_minimum()
        width, height = max(width, least[0]), max(height, least[1])
        desktop = self._desktop_size()
        if desktop is not None:
            width, height = min(width, desktop[0]), min(height, desktop[1])
        return (width, height)

    def _arm_window_resize(self) -> None:
        """A resize frame only on the windowed mode. Borderless stays pinned to the desktop."""
        if self.window is None:
            return
        self.window.resizable = bool(self.windowed)
        if self.windowed:
            self.window.minimum_size = self._windowed_minimum()

    def _note_window_size(self) -> None:
        window = getattr(self, "window", None)
        if window is None or not getattr(self, "windowed", False):
            return
        raw = window.size
        size = (int(raw[0]), int(raw[1]))
        if size[0] < 1 or size[1] < 1:
            return
        if size == getattr(self, "_saved_window_size", None):
            self._pending_window_size = None
            return
        self._pending_window_size = size
        self._pending_window_size_at = time.monotonic()

    def _flush_window_size(self, now: float | None = None, force: bool = False) -> None:
        """Write the windowed size once a drag has paused. Forcing it covers Alt+Enter and quit."""
        if force and getattr(self, "windowed", False):
            self._note_window_size()
        pending = getattr(self, "_pending_window_size", None)
        if pending is None:
            return
        if not force:
            noted = getattr(self, "_pending_window_size_at", 0.0)
            clock = time.monotonic() if now is None else now
            if clock - noted < WINDOW_SIZE_SAVE_DELAY:
                return
        self._pending_window_size = None
        if pending == getattr(self, "_saved_window_size", None):
            return
        # The default size is what a missing value already means. Keep an untouched file untouched.
        if pending == WINDOWED_SIZE and getattr(self, "_saved_window_size", None) is None:
            return
        self._saved_window_size = pending
        save = getattr(getattr(self, "state", None), "set_window_size", None)
        if save is not None:
            save(pending)

    def _on_window_resized(self) -> None:
        """Drag, snap, or maximize. Draw at the new size. Remember it only while windowed, so a
        borderless display change does not become the next window."""
        screen = self.screen
        if screen is None:
            return
        size = screen.get_size()
        if size == getattr(self, "_size", None) or size[0] < 1 or size[1] < 1:
            return
        if isinstance(screen, canvas.Canvas):
            screen.set_clip(None)  # a clip saved at the old size would keep painting into that corner
        self._layout()
        if self.windowed:
            self._note_window_size()

    def _centered_window_position(self) -> tuple[int, int]:
        desktop = self._desktop_size()
        width, height = self._windowed_size()
        if desktop is None:
            return (80, 48)
        return (max(0, (desktop[0] - width) // 2), max(0, (desktop[1] - height) // 2))

    def _place_windows_window(self) -> None:
        """Same HWND. A new window would eat Enter's key-up and the keyboard reset would forget a held Alt,
        so a second Alt+Enter would arrive as a plain Enter."""
        if self.windowed:
            self.window.borderless = False
            self._arm_window_resize()
            self.window.size = self._windowed_size()
            self.window.position = getattr(self, "_windowed_position", None) or self._centered_window_position()
        else:
            self._windowed_position = (int(self.window.position[0]), int(self.window.position[1]))
            bounds = _monitor_bounds(getattr(self.window, "handle", None))
            origin, size = bounds if bounds is not None else ((0, 0), pygame.display.get_desktop_sizes()[0])
            # Move onto that monitor before the resize, or Windows clamps the new size to the old one.
            self.window.resizable = False
            self.window.position = origin
            self.window.borderless = True
            self.window.size = size
            self.window.position = origin

    def _fit_borderless_to_monitor(self) -> None:
        """Win+Shift+Arrow moves a borderless window and leaves its old size. Fill the monitor it landed on."""
        window = getattr(self, "window", None)
        if window is None or getattr(self, "windowed", True) or sys.platform != "win32":
            return
        bounds = _monitor_bounds(getattr(window, "handle", None))
        if bounds is None:
            return
        origin, size = bounds
        current = (int(window.position[0]), int(window.position[1]))
        current_size = (int(window.size[0]), int(window.size[1]))
        if current == origin and current_size == size:
            return
        window.position = origin
        window.size = size
        window.position = origin
        if getattr(self, "screen", None) is not None:
            self._on_window_resized()

    def _sync_resized_window(self) -> None:
        self._frame_period = 0.0
        self.refresh_hz = display_refresh_rate()
        self.dpi = self.screen.get_width() / (self.window.size[0] or 1)
        self.screen.set_clip(None)  # a clip saved at the old size would keep painting into that corner
        self._layout()

    def _forget_keys_lost_with_the_window(self) -> None:
        """The replacement window never receives the key-up. Drop SDL's stuck keys, or the next Enter is
        another Alt+Enter and a held direction keeps recreating the window."""
        self._alt_enter_held = False
        reset = getattr(getattr(self, "input", None), "reset", None)
        if reset is not None:
            reset()
        _release_keyboard()

    def _toggle_window(self) -> None:
        """Alt+Enter. Borderless at the desktop size, or a resizable window. Not exclusive fullscreen:
        that changes the display mode and its refresh."""
        if self.window is None:
            return
        if self.windowed:
            self._flush_window_size(force=True)  # the size is about to be replaced by the desktop
        self.windowed = not self.windowed
        if sys.platform == "linux":
            # X11 ignores a move on a window that already exists, so a borderless window grown in place
            # stays centred and runs off the screen. A new window is placed at creation.
            self._close_window()
            pygame.display.init()
            pygame.display.set_caption("CouchDoom")
            self._open_window()
            self._frame_period = 0.0
            self._forget_keys_lost_with_the_window()
        else:
            if sys.platform == "darwin":
                if self.windowed:
                    _macos_hide_menu_bar(self.window, False)
                    # SDL_SetWindowResizable does nothing while the fullscreen flag is set, and does not
                    # even store the flag. Leave fullscreen first, then ask for the resize frame.
                    self.window.set_windowed()
                    self._arm_window_resize()
                    _macos_apply_windowed_style(self.window)
                    self.window.size = self._windowed_size()
                else:
                    self.window.resizable = False
                    self.window.size = pygame.display.get_desktop_sizes()[0]
                    self.window.set_fullscreen(desktop=True)
                    _disable_macos_fullscreen_shadow()
                    _macos_hide_menu_bar(self.window, True)
            else:
                self._place_windows_window()
            self._sync_resized_window()
        save = getattr(getattr(self, "state", None), "set_windowed", None)
        if save is not None:
            save(self.windowed)

    def _pick_window_target(self, window: pygame.Window) -> canvas.Canvas | pygame.Surface:
        renderer = getattr(getattr(self, "state", None), "renderer", "auto")
        if renderer in ("gpu", "software") and self._window_target == App._window_target:
            return self._window_target(window, renderer)
        return self._window_target(window)

    @staticmethod
    def _window_target(window: pygame.Window, renderer: str = "auto") -> canvas.Canvas | pygame.Surface:
        """The GPU canvas when the system has one, else the window's own software surface."""
        if _effective_use_gpu(renderer):
            try:
                target = canvas.Canvas(window)
            except canvas.ERRORS as exc:
                log.write("gpu renderer unavailable", f"{exc}\nDrawing in software instead.")
            else:
                log.write("gpu renderer", f"driver: {target.driver}")
                return target
        return window.get_surface()

    def _frame_cap(self) -> int:
        """clock.tick's ceiling. On the canvas vsync paces the present, so the cap sits above the display: a
        reported 119 for a 119.88 Hz mode would otherwise drift a sleep past a vblank about once a second."""
        if isinstance(self.screen, canvas.Canvas):
            return round(self.refresh_hz * 1.25)
        return self.refresh_hz

    def _on_window_event(self, event) -> bool:
        """Window lifecycle events; True when handled. The canvas's hidden format window is not the app's."""
        source = getattr(event, "window", None)
        if isinstance(self.screen, canvas.Canvas) and source is not None and source is self.screen.format_window:
            return event.type in WINDOW_EVENTS
        if event.type == pygame.QUIT or event.type == pygame.WINDOWCLOSE:
            # With the format window open, the close button and Alt+F4 post WINDOWCLOSE and never QUIT.
            self.running = False
        elif event.type in (pygame.WINDOWMINIMIZED, pygame.WINDOWHIDDEN):
            self.hidden = True
        elif event.type in (pygame.WINDOWRESTORED, pygame.WINDOWSHOWN, pygame.WINDOWEXPOSED):
            self.hidden = False
        elif event.type == pygame.WINDOWDISPLAYCHANGED:
            self.refresh_hz = display_refresh_rate()
            self._frame_period = 0.0  # the new panel's vblank is learned again; the old period would oversleep it
            self._fit_borderless_to_monitor()
        elif event.type == pygame.WINDOWMOVED:
            self._fit_borderless_to_monitor()
        elif event.type in (pygame.WINDOWRESIZED, pygame.WINDOWSIZECHANGED):
            self._on_window_resized()
        elif event.type == pygame.RENDER_DEVICE_RESET:
            # The GPU dropped every texture (driver update, D3D device lost). A new window re-uploads them all.
            log.write("gpu device reset", "Recreating the window.")
            self._close_window()
            pygame.display.init()
            pygame.display.set_caption("CouchDoom")
            self._open_window()
            self._forget_keys_lost_with_the_window()
            self.hidden = False
        else:
            return False
        return True

    def _vblank_period(self) -> float:
        """Seconds between vblanks. The desktop's fastest rate is only the first guess: this window may be on
        the slower panel, and a compositor may not block in present() at all. `_learn_vblank` replaces the guess."""
        return self._frame_period or 1 / self.refresh_hz

    def _sleep_until_vblank(self) -> bool:
        """Release the GIL until just before the next vblank. False when this frame is already late."""
        if getattr(self, "_attract_active", False) or getattr(self, "_attract_fade_out", None) is not None:
            time.sleep(0.001)  # brief GIL release; let present() pace to the real vblank (no cadence guessing)
            return False
        if not self._presented_at:
            return False
        delay = self._presented_at + self._vblank_period() - VSYNC_MARGIN - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
            return True
        return False

    def _learn_vblank(self, slept: bool, blocked: float) -> None:
        """Steer the wait so present() blocks for about `VSYNC_MARGIN` and no longer.

        A small long block means we woke early, which is what a too-fast guess does on a 60 Hz panel. A large
        one is a compositor/GPU hitch, not vblank spacing: stretching the period for it would make the next
        dozen frames sleep through vblanks. Keep the learned spacing near the reported refresh rate.
        """
        if not slept:
            return
        period = self._vblank_period()
        if blocked < 0.0005:
            period -= VSYNC_MARGIN
        elif blocked > 0.020:
            return  # a compositor/GPU hitch, not the panel's vblank spacing: don't stretch the cadence
        else:
            period += 0.5 * (blocked - VSYNC_MARGIN)
        self._frame_period = min(1 / 24, max(1 / 360, period))

    def _flip(self) -> None:
        if isinstance(self.screen, canvas.Canvas):
            # present() waits for the vblank while holding the GIL, which starved the art and music threads.
            slept = self._sleep_until_vblank()
            started = time.perf_counter()
            self.screen.present()
            self._learn_vblank(slept, time.perf_counter() - started)
            self._presented_at = time.perf_counter()
        elif self.window is not None:
            self.window.flip()
        else:
            pygame.display.flip()

    def _font(self, size: float, bold: bool = False, mono: bool = False, brand: bool = False) -> pygame.font.Font:
        px = max(9, int(size * self.s))
        key = (px, bold, mono, brand)
        if key not in self._fonts:
            # Bundled files with a real bold, so every OS looks the same; SDL_ttf's synthetic bold has jagged edges.
            # ScriptFont falls back to the bundled Roboto, Plex and Noto fonts for Greek, Cyrillic, Arabic, Thai and CJK.
            if brand:
                name = "Oxanium-ExtraBold.ttf"
            elif mono:
                name = "JetBrainsMono-Regular.ttf"
            elif bold:
                name = "Barlow-Bold.ttf"
            else:
                name = "Barlow-Regular.ttf"
            self._fonts[key] = ScriptFont(name, px, bold=bold or brand, mono=mono)
        return self._fonts[key]

    def _notes_font(self, size: float) -> RichFont:
        """For release notes, which have **bold** in them."""
        key = ("notes", size)
        if key not in self._fonts:
            self._fonts[key] = RichFont(self._font(size), self._font(size, bold=True))
        return self._fonts[key]

    def _wrap_note(self, note: str, font: RichFont, width: int) -> list[str]:
        lines = wrap_bold(note, lambda text: self._wrap(text, font, width, None))
        return [("•  " if i == 0 else "    ") + line for i, line in enumerate(lines)]

    def _layout(self) -> None:
        w, h = self.screen.get_size()
        resized = (w, h) != getattr(self, "_size", None)
        self._size = self.w, self.h = w, h
        self.s = s = h / 1080
        self._fonts: dict = {}
        self._text_cache: dict = {}
        # Both caches key on Font objects, which were just replaced; drop the old fonts with them.
        App._fit.cache_clear()
        App._fit_start.cache_clear()
        App._wrap.cache_clear()
        self.glyphs = Glyphs(self._font, s)

        self.margin = int(72 * s)
        self.header_h = int(62 * s)
        self.preset_h = int(60 * s)
        self.footer_h = int(92 * s)
        list_top = self.margin + int(196 * s)
        self.list_edge = int(w * 0.50)
        self.scroll_w = max(2, int(4 * s))
        list_w = self.list_edge - self.scroll_w - int(28 * s) - self.margin
        self.list_rect = pygame.Rect(self.margin, list_top, list_w, h - list_top - self.footer_h - int(12 * s))
        detail_x = self.list_edge + self.margin
        self.detail_rect = pygame.Rect(detail_x, list_top, w - detail_x - self.margin, self.list_rect.height - int(8 * s))
        self.art_rect = pygame.Rect(self.list_edge, 0, w - self.list_edge, int(h * 0.72))

        self._compute_row_y()
        self._theme_bgs.clear()
        self._theme_bars.clear()
        self._theme_layers.clear()
        self._attract_cache.clear()
        self._attract_scrim = None
        self._attract_scrim_full = None
        self._attract_prev = None
        self._attract_curr = None
        self._attract_next_ready = None
        self._attract_wall = None
        if self._attract_art_job is not None:
            self._attract_art_job[1].cancel()
            self._attract_art_job = None
        self.theme_from = None
        self._masks = self._make_masks()
        self.bar_surface = self._bar_for(self.theme)
        if resized:
            self._drop_sized_renders()
            self.art_cache.clear()
            self.art_layers.clear()
            self.logos.clear()

    def _background_for(self, theme: Theme) -> pygame.Surface:
        return _theme_cache(self._theme_bgs, theme.key, lambda: self._make_background(theme))

    def _bar_for(self, theme: Theme) -> pygame.Surface:
        def create() -> pygame.Surface:
            w = self.list_rect.width + int(28 * self.s)
            left, right = theme.bar
            return draw.horizontal_ramp(w, self.preset_h, (*left, 240), (*right, 0), curve=1.3)
        return _theme_cache(self._theme_bars, theme.key, create)

    def _make_background(self, theme: Theme) -> pygame.Surface:
        # One column, then a nearest-neighbour scale. Blending the scanlines into the column first matches
        # blending them after the scale, and the canvas can draw the column instead of uploading the copy.
        column = pygame.Surface((1, self.h))
        top, bottom = theme.bg_top, theme.bg_bottom
        span = max(1, self.h - 1)
        for y in range(self.h):
            t = (y / span) ** 1.6
            column.set_at((0, y), [int(_lerp(top[i], bottom[i], t)) for i in range(3)])
        column = column.convert(_OPAQUE)
        lines = pygame.Surface((1, self.h), pygame.SRCALPHA)
        step = max(3, int(4 * self.s))
        for y in range(0, self.h, step):
            lines.set_at((0, y), (0, 0, 0, 30))
        column.blit(lines, (0, 0))
        bg = pygame.transform.scale(column, (self.w, self.h))
        if not hasattr(self, "_bg_columns"):
            self._bg_columns = weakref.WeakKeyDictionary()
        self._bg_columns[bg] = column
        return bg

    def _blit_background(self, surf: pygame.Surface, pos, alpha: float) -> None:
        """Draw a background. On the canvas, stretch its column: uploading the full surface stalls the frame."""
        column = self._bg_columns.get(surf) if isinstance(self.screen, canvas.Canvas) else None
        if column is not None:
            self.screen.blit_scaled(column, column.get_rect(), pygame.Rect(pos, (self.w, self.h)), alpha)
            return
        if alpha < 1:
            surf.set_alpha(int(255 * alpha))
            self.screen.blit(surf, pos)
            _reset_alpha(surf)
            return
        self.screen.blit(surf, pos)

    def _alpha_mask(self, size: tuple[int, int], fn) -> pygame.Surface:
        """White mask whose alpha is fn(u, v) in 0..1, computed coarse then smoothly upscaled."""
        lw, lh = 64, 48
        low = pygame.Surface((lw, lh), pygame.SRCALPHA)
        for j in range(lh):
            for i in range(lw):
                low.set_at((i, j), (255, 255, 255, int(255 * max(0.0, min(1.0, fn(i / (lw - 1), j / (lh - 1)))))))
        return pygame.transform.smoothscale(low, size)

    def _bg_overlay(self, bg: pygame.Surface, rect: pygame.Rect, mask: pygame.Surface) -> pygame.Surface:
        surf = pygame.Surface(rect.size, pygame.SRCALPHA)
        surf.blit(bg, (0, 0), rect)
        surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        return surf

    def _make_masks(self) -> dict[str, tuple[pygame.Rect, pygame.Surface]]:
        """Alpha shapes of the background-coloured overlays; they're filled from whatever background is current."""
        lr, s = self.list_rect, self.s
        fade_h = int(44 * s)
        x = lr.x - int(28 * s)
        width = self.list_edge - x
        top_rect = pygame.Rect(x, lr.y - int(4 * s), width, fade_h)
        bottom_rect = pygame.Rect(x, lr.bottom - fade_h + int(4 * s), width, fade_h)

        # Veil so the title art dissolves into the page at the bottom. Left and right stay crisp crop
        # edges: fading only one side made off-centre art look lopsided.
        def veil(u: float, v: float) -> float:
            bottom = _smoothstep((v - 0.16) / 0.50)
            top = 0.75 * (1 - _smoothstep(v / 0.16))
            return max(0.30, bottom, top)

        return {
            "top": (top_rect, self._alpha_mask(top_rect.size, lambda u, v: 1 - _smoothstep(v))),
            "bottom": (bottom_rect, self._alpha_mask(bottom_rect.size, lambda u, v: _smoothstep(v))),
            "veil": (self.art_rect, self._alpha_mask(self.art_rect.size, veil)),
        }

    def _layers_for(self, theme: Theme) -> dict[str, tuple[pygame.Surface, tuple[int, int]]]:
        """Background plus the overlays that must match it, cached per theme."""
        def create() -> dict[str, tuple[pygame.Surface, tuple[int, int]]]:
            bg = self._background_for(theme)
            return self._make_theme_layers(bg)
        return _theme_cache(self._theme_layers, theme.key, create)

    def _make_theme_layers(self, bg: pygame.Surface) -> dict[str, tuple[pygame.Surface, tuple[int, int]]]:
        layers = {"bg": (bg, (0, 0))}
        for name, (rect, mask) in self._masks.items():
            layers[name] = (self._bg_overlay(bg, rect, mask), rect.topleft)
        return layers

    def _blit_layer(self, name: str) -> None:
        """Mid-change, the old theme's layer goes down first and the new one fades in over it."""
        surf, pos = self._layers_for(self.theme)[name]
        if name == "bg":
            if self.theme_from is None:
                self._blit_background(surf, pos, 1.0)
            else:
                old = self._layers_for(self.theme_from)[name][0]
                self._blit_background(old, pos, 1.0)
                self._blit_background(surf, pos, self.theme_t)
            return
        if self.theme_from is None:
            self.screen.blit(surf, pos)
            return
        old = self._layers_for(self.theme_from)[name][0]
        # Masked overlays share one alpha shape: stacking the new over the old would thicken it mid-fade
        # (it snaps back thin when the fade ends), so mix their colours and keep the alpha as is.
        if isinstance(self.screen, canvas.Canvas):
            self.screen.blit_mix(old, surf, self.theme_t, pos)
            return
        k = int(255 * self.theme_t)
        mixed = old.copy()
        mixed.fill((255 - k, 255 - k, 255 - k, 255), special_flags=pygame.BLEND_RGBA_MULT)
        incoming = surf.copy()
        incoming.fill((k, k, k, 255), special_flags=pygame.BLEND_RGBA_MULT)
        mixed.blit(incoming, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        self.screen.blit(mixed, pos)

    def _update_theme(self, now: float) -> None:
        """Follow the title art on screen; the background crossfades in step with the art itself."""
        if self.blocked:  # no game, so no game's colors
            self.theme, self.theme_from = self._effective_theme(-1, False), None
            return
        if not self.art_layers:
            return
        idx, surf, born = self.art_layers[-1]
        target = self._effective_theme(idx, surf is not None)
        if target != self.theme:
            # Changed again mid-fade: continue from whichever theme dominated the screen.
            if self.theme_from is None or self.theme_t >= 0.5:
                self.theme_from = self.theme
            self.theme = target
            self.theme_born = born
            self.bar_surface = self._bar_for(target)
        if self.theme_from is not None:
            self.theme_t = _smoothstep((now - self.theme_born) / ART_FADE_SECONDS)
            if self.theme_t >= 1 or self.theme_from == self.theme:
                self.theme_from = None

    def _current_palette_key(self) -> str:
        key = getattr(self.state, "color_palette", "auto")
        return key if key in {palette for palette, _ in PALETTES} else "auto"

    def _effective_theme(self, idx: int, has_art: bool) -> Theme:
        override = theme_for_palette(self._current_palette_key())
        if override is not None:
            return override
        if idx < 0 or not has_art:
            return HOUSE
        return self.themes.get(idx, HOUSE)

    def _apply_palette(self, key: str) -> None:
        self.state.set_color_palette(key)
        idx, surf = (self.art_layers[-1][0], self.art_layers[-1][1]) if self.art_layers else (self.current, None)
        has_art = surf is not None or (0 <= idx < len(self.opts.presets) and idx in self.themes)
        target = self._effective_theme(idx, has_art)
        self.theme_from = None
        self.theme = target
        self.theme_t = 1.0
        self.bar_surface = self._bar_for(target)

    # ---------- rows / selection ----------

    def _library(self) -> tuple[list[str], dict[str, list[int]], dict[str, int]]:
        """Per-preset search text, presets by section and the index for each name, built once per preset list.

        Search used to format and lower-case every preset's text once per section on every keystroke."""
        presets = self.opts.presets
        cached = getattr(self, "_library_cache", None)
        if cached is not None and cached[0] is presets and cached[1] == len(presets):
            return cached[2]
        # The files a preset loads count too, so "brutal" finds the preset that loads brutalv22.pk3 whatever its name.
        # The IWAD doesn't: nearly every preset shares one, and searching "doom2" should not match them all.
        hay = [" ".join((p.name, p.section, *(f.name for f in (*getattr(p, "mappacks", ()), *getattr(p, "mods", ())))))
               .lower() for p in presets]
        by_section: dict[str, list[int]] = {}
        for i, p in enumerate(presets):
            by_section.setdefault(p.section, []).append(i)
        names = {p.name: i for i, p in enumerate(presets)}
        self._library_cache = (presets, len(presets), (hay, by_section, names))
        return hay, by_section, names

    def _matches(self, idx: int, terms: list[str]) -> bool:
        hay = self._library()[0][idx]
        return all(t in hay for t in terms)

    def _rebuild_rows(self) -> None:
        terms = self.filter.lower().split()
        hay, by_section, names = self._library()

        def matching(indices) -> list[int]:
            return [i for i in indices if all(t in hay[i] for t in terms)] if terms else list(indices)

        rows: list[Row] = []
        favs = matching(names[f] for f in self.state.favorites if f in names)
        if favs:
            collapsed = not terms and FAVORITES_ID in self.collapsed_sections
            rows.append(Row("header", tr("group.favorites"), count=len(favs), collapsed=collapsed, group_id=FAVORITES_ID))
            if not collapsed:
                rows += [Row("preset", self.opts.presets[i].name, i, fav=True) for i in favs]
        if getattr(self.state, "recent_group", False):
            recent = matching(names[name] for name in getattr(self.state, "history", []) if name in names)
            if recent:
                collapsed = not terms and RECENT_ID in self.collapsed_sections
                rows.append(Row("header", tr("group.recent"), count=len(recent), collapsed=collapsed, group_id=RECENT_ID))
                if not collapsed:
                    rows += [Row("preset", self.opts.presets[i].name, i) for i in recent]
        shown = 0  # the header's "n matching": every section hit, folded or not, without the Favorites copies
        for section in dict.fromkeys(self.opts.sections):
            hits = matching(by_section.get(section, ()))
            if hits:
                shown += len(hits)
                collapsed = not terms and section in self.collapsed_sections
                rows.append(Row("header", section, count=len(hits), collapsed=collapsed))
                if not collapsed:
                    rows += [Row("preset", self.opts.presets[i].name, i) for i in hits]
        self.rows = rows
        self._shown_count = shown
        self.cur_row = -1
        self.free_scroll = None
        visible = {r.preset for r in rows if r.kind == "preset"}
        if visible and self.current not in visible:
            self.current = next(r.preset for r in rows if r.kind == "preset")
        if hasattr(self, "s"):
            self._compute_row_y()

    def _compute_row_y(self) -> None:
        y = 0
        self.row_y: list[int] = []
        for i, r in enumerate(self.rows):
            if r.kind == "header" and i > 0:
                y += int(20 * self.s)
            self.row_y.append(y)
            y += self.header_h if r.kind == "header" else self.preset_h
        self.content_h = y

    def _row_index(self) -> tuple[list[int], dict[int, int]]:
        """Preset rows in order, and the first row of each preset, for the current rows."""
        rows = self.rows
        cached = getattr(self, "_row_index_cache", None)
        if cached is not None and cached[0] is rows and cached[1] == len(rows):
            return cached[2]
        preset_rows = [i for i, r in enumerate(rows) if r.kind == "preset"]
        first: dict[int, int] = {}
        for i in preset_rows:
            first.setdefault(rows[i].preset, i)
        self._row_index_cache = (rows, len(rows), (preset_rows, first))
        return preset_rows, first

    def _preset_rows(self) -> list[int]:
        return list(self._row_index()[0])

    def _category_selected(self) -> bool:
        return bool(self.rows and self.rows[self._sel_row()].kind == "header")

    def _sel_row(self) -> int:
        """Called many times a frame: the selected copy, else the preset's first row, found without a scan."""
        rows, cur = self.rows, self.cur_row
        if 0 <= cur < len(rows):
            row = rows[cur]
            if row.kind == "header" or row.preset == self.current:
                return cur
        return self._row_index()[1].get(self.current, 0)

    def _select_row(self, row: int) -> None:
        if 0 <= row < len(self.rows):
            self.cur_row = row
            if self.rows[row].kind == "preset" and self.rows[row].preset != self.current:
                self.current = self.rows[row].preset
            self.detail_changed = time.monotonic()
            self._sound("move")

    @staticmethod
    def _step_index(index: int, count: int, delta: int, *, wrap: bool) -> int:
        if count <= 0:
            return 0
        target = index + delta
        return target % count if wrap else max(0, min(count - 1, target))

    def _move(self, delta: int, *, wrap: bool = True) -> None:
        if not self.rows:
            return
        self.free_scroll = None
        sel = self._sel_row()
        selected = self._step_index(sel, len(self.rows), delta, wrap=wrap)
        if selected != sel:
            self._select_row(selected)

    def _copies_of(self, idx: int) -> dict[str, int]:
        """First visible row of this game in each group."""
        found: dict[str, int] = {}
        group: str | None = None
        for i, row in enumerate(self.rows):
            if row.kind == "header":
                group = _header_key(row)
            elif row.preset == idx and group is not None and group not in found:
                found[group] = i
        return found

    def _reveal_group(self, key: str) -> None:
        if key in self.collapsed_sections:
            self.collapsed_sections.discard(key)
            self._rebuild_rows()

    def _jump_to_last_played(self) -> None:
        """L3 or Ctrl: select the last game played.

        With Recently Played on, the game is listed there and in its own group. Pressing again
        switches between those two rows, so a list that opened on the recent copy can still
        reach the game where it lives.
        """
        name = getattr(self.state, "last_played", None)
        if not name:
            return
        idx = next((i for i, preset in enumerate(self.opts.presets) if preset.name == name), None)
        if idx is None:
            return
        if self.filter and not any(row.kind == "preset" and row.preset == idx for row in self.rows):
            self._set_filter("")  # the search hides it
        section = self.opts.presets[idx].section
        history = getattr(self.state, "history", ())
        if getattr(self.state, "recent_group", False) and name in history:
            self._toggle_last_played(idx, section)
            return
        if not any(row.kind == "preset" and row.preset == idx for row in self.rows):
            if section not in self.collapsed_sections:
                return
            self._reveal_group(section)
        if any(i == self._sel_row() and row.kind == "preset" and row.preset == idx for i, row in enumerate(self.rows)):
            return
        target = next((i for i, row in enumerate(self.rows) if row.kind == "preset" and row.preset == idx), None)
        if target is None:
            return
        self.free_scroll = None
        self._select_row(target)

    def _toggle_last_played(self, idx: int, section: str) -> None:
        sel = self._sel_row() if self.rows else -1
        dest = section if self._copies_of(idx).get(RECENT_ID) == sel else RECENT_ID
        self._reveal_group(dest)
        target = self._copies_of(idx).get(dest)
        if target is None and dest == RECENT_ID:
            self._reveal_group(section)
            target = self._copies_of(idx).get(section)
        if target is None or target == self._sel_row():
            return
        self.free_scroll = None
        self._select_row(target)

    def _jump_section(self, direction: int) -> None:
        headers = [i for i, r in enumerate(self.rows) if r.kind == "header"]
        if not headers:
            return
        self.free_scroll = None
        sel = self._sel_row()
        current_header = sel if self.rows[sel].kind == "header" else max((h for h in headers if h < sel), default=headers[0])
        candidates = [h for h in headers if h < current_header] if direction < 0 else [h for h in headers if h > current_header]
        target = candidates[-1] if direction < 0 and candidates else candidates[0] if candidates else current_header
        self._select_row(target)

    def _toggle_section(self, row: int) -> None:
        if not 0 <= row < len(self.rows) or self.rows[row].kind != "header":
            return
        if self.filter:
            self._notify(tr("toast.clear_search_fold"), self.theme.label)
            return
        key = _header_key(self.rows[row])
        if key in self.collapsed_sections:
            self.collapsed_sections.remove(key)
        else:
            self.collapsed_sections.add(key)
        self._rebuild_rows()
        self.cur_row = next((i for i, row in enumerate(self.rows) if row.kind == "header" and _header_key(row) == key), -1)
        self.detail_changed = time.monotonic()
        self._sound("move")

    def _all_header_names(self) -> set[str]:
        names = set(self.opts.sections)
        if self.state.favorites:
            names.add(FAVORITES_ID)
        if getattr(self.state, "recent_group", False) and getattr(self.state, "history", None):
            names.add(RECENT_ID)
        return names

    def _bulk_fold_label(self) -> str:
        headers = self._all_header_names()
        if headers - self.collapsed_sections:
            return tr("hint.collapse_all")
        return tr("hint.expand_all")

    def _focus_header_after_bulk(self, prefer: str | None = None) -> None:
        if prefer:
            match = next((i for i, row in enumerate(self.rows) if row.kind == "header" and _header_key(row) == prefer), None)
            if match is not None:
                self.cur_row = match
                self.detail_changed = time.monotonic()
                return
        header = next((i for i, row in enumerate(self.rows) if row.kind == "header"), -1)
        self.cur_row = header
        self.detail_changed = time.monotonic()

    def _collapse_all_groups(self) -> None:
        if self.filter:
            self._notify(tr("toast.clear_search_fold"), self.theme.label)
            return
        prefer = _header_key(self.rows[self._sel_row()]) if self.rows and self.rows[self._sel_row()].kind == "header" else None
        self.collapsed_sections = set(self._all_header_names())
        self._rebuild_rows()
        self._focus_header_after_bulk(prefer)
        self._sound("move")

    def _expand_all_groups(self) -> None:
        if self.filter:
            self._notify(tr("toast.clear_search_fold"), self.theme.label)
            return
        prefer = _header_key(self.rows[self._sel_row()]) if self.rows and self.rows[self._sel_row()].kind == "header" else None
        self.collapsed_sections.clear()
        self._rebuild_rows()
        self._focus_header_after_bulk(prefer)
        self._sound("move")

    def _bulk_fold_from_alt(self) -> None:
        headers = self._all_header_names()
        if headers - self.collapsed_sections:
            self._collapse_all_groups()
        else:
            self._expand_all_groups()

    def _category_presets(self, row: Row) -> list[int]:
        if row.kind != "header":
            return []
        terms = self.filter.lower().split()
        _, by_section, names = self._library()
        if row.group_id == FAVORITES_ID:
            indices = [names[name] for name in self.state.favorites if name in names]
        elif row.group_id == RECENT_ID:
            indices = [names[name] for name in getattr(self.state, "history", []) if name in names]
        else:
            indices = by_section.get(row.text, [])
        return [i for i in indices if self._matches(i, terms)] if terms else list(indices)

    def _category_preview_capacity(self, count: int, width: int, height: int, row_h: int) -> tuple[int, int, int]:
        columns = 2 if width >= int(520 * self.s) else 1
        row_capacity = max(0, height // max(1, row_h))
        capacity = columns * row_capacity
        if count > capacity and row_capacity:
            visible = columns * (row_capacity - 1)  # save the last row for the remainder note
        else:
            visible = min(count, capacity)
        return columns, visible, count - visible

    def _target_scroll(self) -> float:
        if not self.rows:
            return 0.0
        if self.free_scroll is not None:
            target = self.free_scroll
        else:
            sel = self._sel_row()
            target = self.row_y[sel] - self.list_rect.height * 0.38
            if sel > 0 and self.rows[sel - 1].kind == "header":
                target = min(target, self.row_y[sel - 1])
        return max(0.0, min(target, max(0, self.content_h - self.list_rect.height)))

    def _delete_filter_word(self) -> None:
        """Ctrl+Backspace: drop the trailing word (and spaces after the previous one)."""
        text = self.filter
        i = len(text)
        while i > 0 and text[i - 1].isspace():
            i -= 1
        while i > 0 and not text[i - 1].isspace():
            i -= 1
        if i != len(text):
            self._set_filter(text[:i])

    def _detail_subject(self) -> tuple[str, object] | None:
        """What the details panel is about: a group, a game, or nothing when no row matches."""
        if not self.rows:
            return None
        row = self.rows[self._sel_row()]
        return ("header", _header_key(row)) if row.kind == "header" else ("preset", self.current)

    def _caret(self) -> int:
        """Where typing lands. Only the on-screen keyboard shows a cursor, so without it this is the end."""
        cursor = getattr(self, "cursor", None)
        if cursor is None or self.mode != "search" or not self.input.pad_mode:
            return len(self.filter)
        return min(cursor, len(self.filter))

    def _move_caret(self, delta: int) -> None:
        at = self._caret()
        to = max(0, min(len(self.filter), at + delta))
        if to != at:
            self.cursor = to
            self._sound("move")

    def _type(self, text: str) -> None:
        at = self._caret()
        self._set_filter(self.filter[:at] + text + self.filter[at:], at + len(text))

    def _erase(self) -> None:
        if at := self._caret():
            self._set_filter(self.filter[:at - 1] + self.filter[at:], at - 1)

    def _set_filter(self, text: str, cursor: int | None = None) -> None:
        shown = self._detail_subject()
        self.filter = text
        self.cursor = cursor
        if text.casefold() == easter_eggs.CACODEMON:
            self._summon_caco(True)
        self._rebuild_rows()
        if self._detail_subject() != shown:  # only a different subject slides the panel in again
            self.detail_changed = time.monotonic()

    # ---------- title art ----------

    def _engine_soundfont_for(self, engine) -> Path | None:
        if engine is None:
            return None
        key = (engine.id, engine.name, engine.path, engine.config_dir)
        if key not in self._engine_soundfonts:
            self._engine_soundfonts[key] = find_engine_soundfont(engine)
        return self._engine_soundfonts[key]

    def _request_art(self, idx: int) -> None:
        if idx in self.art_cache or idx in self.art_jobs or idx in self.art_render_jobs or not (0 <= idx < len(self.opts.presets)):
            return
        self.art_jobs[idx] = self.art_pool.submit(_load_shown, self.opts.presets[idx], self.opts.presets)

    def _drop_sized_renders(self) -> None:
        """Forget renders sized for the old window; a running one can't be stopped, so its result is ignored."""
        for jobs in (self.art_render_jobs, self.logo_render_jobs):
            for job in jobs.values():
                job.cancel()
            jobs.clear()

    def _trim_art_cache(self) -> None:
        """Bound art by count and bytes; a preset's logo, readme, ENDOOM and theme leave with its art."""
        total = sum(_surface_bytes(surface) for surface in self.art_cache.values())
        while len(self.art_cache) > 1 and (len(self.art_cache) > ART_CACHE_SIZE or total > ART_CACHE_BYTES):
            _, evicted = self.art_cache.popitem(last=False)
            total -= _surface_bytes(evicted)
        # Extras of presets whose render was cancelled mid-way never reach art_cache; drop them too.
        keep = set(self.art_cache) | {self.current}
        for extras in (self.logos, self.readmes, self.endooms, self.themes):
            for idx in [idx for idx in extras if idx not in keep]:
                del extras[idx]

    def _should_show_title_text(self, idx: int) -> bool:
        """Keep the fallback title hidden until async asset loading decides whether a logo exists."""
        if idx in self.logos:
            return self.logos[idx] is None
        return not any(idx in jobs for jobs in (self.art_jobs, self.art_render_jobs, self.logo_render_jobs))

    def _logo_surface(self, logo: Art | None) -> pygame.Surface | None:
        """Menu logo scaled for the details panel, with a soft drop shadow like the text title's."""
        if logo is None:
            return None
        try:
            if logo.kind == "rgba":
                img = pygame.image.frombytes(logo.data, logo.size, "RGBA").convert_alpha()
            else:
                img = pygame.image.load(io.BytesIO(logo.data)).convert_alpha()
        except (pygame.error, ValueError):
            return None
        if _dark_backed(img):
            img = _key_out_dark(img)
        ink = img.get_bounding_rect()
        if ink.height < 4:
            return None
        img = img.subsurface(ink).copy()  # high-res logos often sit in a padded canvas
        w, h = img.get_size()
        aspect = 1.2 if logo.kind == "rgba" else 1.0  # Doom patches have tall pixels too
        if w < h:
            return None
        s = self.s
        scale = min(self.detail_rect.width / w, LOGO_MAX_H * s / (h * aspect))
        size = (max(1, int(w * scale)), max(1, int(h * aspect * scale)))
        if scale > 1:
            # Whole-number nearest-neighbour first, then smooth to the exact size: fractional nearest
            # scaling makes some pixel rows thicker than others, and smoothing straight up blurs.
            k = math.ceil(scale * aspect)
            img = pygame.transform.scale(img, (w * k, h * k))
        img = pygame.transform.smoothscale(img, size)
        off = max(2, int(4 * s))
        shadow = img.copy()
        shadow.fill((0, 0, 0, 150), special_flags=pygame.BLEND_RGBA_MULT)
        out = pygame.Surface((size[0] + off, size[1] + off), pygame.SRCALPHA)
        out.blit(shadow, (off, off))
        out.blit(img, (0, 0))
        return out

    @staticmethod
    def _art_image(art: Art) -> tuple[pygame.Surface, float] | None:
        """Decoded title art cropped to its 16:9 centre, and the vertical stretch its pixels need."""
        try:
            if art.kind == "encoded":
                img = pygame.image.load(io.BytesIO(art.data)).convert(_OPAQUE)
            else:
                img = pygame.image.frombytes(art.data, art.size, "P")
                img.set_palette([tuple(art.palette[i * 3 : i * 3 + 3]) for i in range(256)])
                img = img.convert(_OPAQUE)
        except (pygame.error, ValueError):
            return None
        w, h = img.get_size()
        # Doom-era art is 200 (or 400) lines tall at any width (320, KEX's 426 widescreen, ...) and the
        # engine stretches those lines 1.2x, so the pixels aren't square.
        aspect = 1.2 if h in (200, 400) else 1.0
        # Ultrawide title art (KEX's 560x200, Axolotl's 854x200) pads its sides for wider-than-16:9
        # displays; the 16:9 centre is what authors compose for. A 4:3 crop would go too far: Master
        # Levels, MyHouse and Technicolor put their logos out past it.
        width_169 = round(h * aspect * 16 / 9)
        if w > width_169:
            img = img.subsurface(pygame.Rect((w - width_169) // 2, 0, width_169, h)).copy()
        return img, aspect

    def _panel_fit(self, w: int, h: int, aspect: float) -> tuple[float, tuple[int, int]]:
        """How `_render_art` places w x h art in the panel: its scale, and where its top-left lands relative to
        the panel's. Fits the width; art that's still short after that may zoom up to 25% so it isn't a thin
        strip (short art dissolves at the bottom)."""
        tw, th = self.art_rect.size
        scale = tw / w
        if h * aspect * scale < th * ART_MIN_FILL:
            scale = min(th * ART_MIN_FILL / (h * aspect), scale * ART_MAX_ZOOM)
        size = (int(w * scale) + 1, int(h * aspect * scale) + 1)
        return scale, (-((size[0] - tw) // 2), -max(0, (size[1] - th) // 3))

    def _window_cover(self, w: int, h: int, aspect: float) -> tuple[float, tuple[int, int]]:
        """How the loading screen places w x h art across the window, like `_panel_fit`. Cropping 4:3 art to
        the window keeps more of the top, where title pictures put their logo."""
        scale = max(self.w / w, self.h / (h * aspect))
        cover = (math.ceil(w * scale), math.ceil(h * aspect * scale))
        return scale, ((self.w - cover[0]) // 2, -(cover[1] - self.h) // 6)

    def _render_art(self, art: Art | None):
        """Prepare selected art off-thread; return (theme, art, background, layers) for the UI thread to adopt."""
        lower_current_thread_priority()
        decoded = self._art_image(art) if art is not None else None
        if decoded is None:
            return None, None, None, None
        img, aspect = decoded
        w, h = img.get_size()
        theme = from_art(img)
        tw, th = self.art_rect.size
        scale, (ox, oy) = self._panel_fit(w, h, aspect)
        size = (int(w * scale) + 1, int(h * aspect * scale) + 1)
        scaled = pygame.transform.scale(img, size) if w <= 640 else pygame.transform.smoothscale(img, size)
        out = pygame.Surface((tw, th)).convert(_OPAQUE)
        background = self._make_background(theme)
        out.blit(background, (0, 0), self.art_rect)  # its own theme, for short art
        layers = self._make_theme_layers(background)
        crop = scaled.subsurface(pygame.Rect(-ox, -oy, tw, min(th, size[1])))
        if crop.get_height() < th:
            # Art shorter than the panel: dissolve its bottom edge instead of leaving a hard line.
            crop = crop.convert_alpha()
            crop.blit(self._alpha_mask(crop.get_size(), lambda u, v: 1 - _smoothstep((v - 0.55) / 0.45)), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        out.blit(crop, (0, 0))
        return theme, out, background, layers

    def _update_art(self, now: float) -> None:
        # A heading stands for a whole group, so no one game's art (and theme) speaks for it.
        if not self.rows or self._category_selected():
            wall = self._category_wall(self.rows[self._sel_row()], now) if self.rows else None
            if not self.art_layers or self.art_layers[-1][0] != -1 or self.art_layers[-1][1] is not wall:
                self.art_layers.append((-1, wall, now))
                self.art_layers = self.art_layers[-2:]
            return
        self._wall_want = None  # also tells a running wall job to stop
        selected = self.current
        for idx, job in list(self.art_jobs.items()):
            if idx != selected:
                job.cancel()
                del self.art_jobs[idx]
        for idx, job in list(self.art_render_jobs.items()):
            if idx != selected:
                job.cancel()
                del self.art_render_jobs[idx]
        for idx, job in list(self.logo_render_jobs.items()):
            if idx != selected:
                job.cancel()
                del self.logo_render_jobs[idx]

        if selected in self.art_jobs and self.art_jobs[selected].done():
            job = self.art_jobs.pop(selected)
            try:
                art, readme, endoom, logo = job.result()
            except Exception:
                art, readme, endoom, logo = None, None, None, None
            self.readmes[selected] = readme
            self.endooms[selected] = endoom
            self.logo_render_jobs[selected] = self.art_pool.submit(self._logo_surface, logo)
            self.art_render_jobs[selected] = self.art_pool.submit(self._render_art, art)

        if selected in self.logo_render_jobs and self.logo_render_jobs[selected].done():
            job = self.logo_render_jobs.pop(selected)
            try:
                self.logos[selected] = job.result()
            except Exception:
                self.logos[selected] = None

        if selected in self.art_render_jobs and self.art_render_jobs[selected].done():
            job = self.art_render_jobs.pop(selected)
            try:
                theme, surface, background, layers = job.result()
            except Exception:
                theme, surface, background, layers = None, None, None, None
            if theme is not None:
                self.themes[selected] = theme
                _theme_cache_put(self._theme_bgs, theme.key, background)
                _theme_cache_put(self._theme_layers, theme.key, layers)
            self.art_cache[selected] = surface
            self._trim_art_cache()

        self._request_art(selected)

        if selected in self.art_cache and (not self.art_layers or self.art_layers[-1][0] != selected):
            self.art_cache.move_to_end(selected)
            self.art_layers.append((selected, self.art_cache[selected], now))
            self.art_layers = self.art_layers[-2:]

    def _category_wall(self, row: Row, now: float) -> pygame.Surface | None:
        """The selected category's title pictures as a dim wall, or None until it's ready."""
        walls = getattr(self, "_walls", None)
        if walls is None:
            return None
        if self._wall_job is not None and self._wall_job[2].done():
            key, final, job = self._wall_job
            self._wall_job = None
            try:
                built = job.result()
            except Exception:
                built = None, True
            if built is not None:
                wall, complete = built
                walls[key] = wall, final or complete
                walls.move_to_end(key)
                while len(walls) > WALL_CACHE_SIZE:
                    walls.popitem(last=False)
        key = (tuple(self._category_presets(row)), self.art_rect.size)
        if self._wall_want is None or self._wall_want[0] != key:
            self._wall_want = key, now
        wall, final = walls.get(key, (None, False))
        # Built while the first cache pass was still running: covers may have been missing, so build it again after.
        warmed = self._warm_progress is None
        if not final and self._wall_job is None and now - self._wall_want[1] >= WALL_DWELL_SECONDS and (key not in walls or warmed):
            self._wall_job = key, warmed, self.art_pool.submit(self._render_wall, key, self.opts)
        return wall

    def _wall_cover(self, opts: Options, idx: int) -> tuple[bool, tuple[bytes, pygame.Surface, bool] | None]:
        """Whether a preset is in the asset cache, and its title picture cut to 16:9: an 8x8 thumbnail to tell
        copies apart, the picture, and whether it's only the base game's."""
        cached = True
        try:
            preset = opts.presets[idx]
            iwad, _ = presented_files(preset)
            assets = asset_cache.get(asset_cache.key_for(preset, iwad, load_order(preset)))
            cached = assets is not None
            art = assets.art if assets is not None else None
            if art is None or (decoded := self._art_image(art)) is None:
                return cached, None
        except Exception:
            return cached, None
        img, aspect = decoded
        return cached, (*self._art_look(img, aspect), art.fallback)

    @staticmethod
    def _art_look(img: pygame.Surface, aspect: float) -> tuple[bytes, pygame.Surface]:
        """A tiny thumbnail to tell pictures apart, and the 16:9 cut it was made from. The same picture often comes in
        several files (SIGIL and its soundtrack editions)."""
        iw, ih = img.get_size()
        crop_h = min(ih, max(1, round(iw * 9 / 16 / aspect)))  # 4:3 art keeps its top, where the logo is
        crop = img.subsurface(pygame.Rect(0, (ih - crop_h) // 4, iw, crop_h))
        return pygame.image.tobytes(pygame.transform.smoothscale(crop, (8, 8)), "RGB"), crop

    def _render_wall(self, key: tuple, opts: Options) -> tuple[pygame.Surface | None, bool] | None:
        """Off-thread. Only covers already in the asset cache: a wall is never worth parsing a WAD for.
        Returns the wall and whether every cover was available, or None when the player has moved on."""
        lower_current_thread_priority()
        indices, (w, h) = key
        most = len(_wall_slots(w, h, WALL_ACROSS[0], self.s)[1])
        covers, borrowed, seen, complete = [], [], [], True
        for idx in indices:
            if self._wall_want is None or self._wall_want[0] != key:
                return None
            cached, cover = self._wall_cover(opts, idx)
            complete = complete and cached
            if cover is None:
                continue
            look, crop, fallback = cover
            if any(_same_look(look, other) for other in seen):
                continue
            if fallback:
                borrowed.append((look, crop))
                continue
            seen.append(look)
            covers.append(crop)
            if len(covers) == most:
                break
            time.sleep(0.001)  # leave the interpreter to the frame being drawn
        if len(covers) < WALL_MIN_COVERS:  # gameplay mods rarely have art: the games they run on fill in
            for look, crop in borrowed:
                if not any(_same_look(look, other) for other in seen):
                    seen.append(look)
                    covers.append(crop)
        if len(covers) < WALL_MIN_COVERS:
            return None, complete
        # Every cover once. A smaller group gets bigger covers; places still left over are the dimmest ones.
        across, fewest = WALL_ACROSS
        while across - 0.1 >= fewest and len(_wall_slots(w, h, across - 0.1, self.s)[1]) >= len(covers):
            across -= 0.1
        size, slots = _wall_slots(w, h, across, self.s)
        mask = pygame.Surface(size, pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=max(2, int(10 * self.s)))
        wall = pygame.Surface((w, h), pygame.SRCALPHA)
        for cover, slot in zip(covers, slots, strict=False):
            tile = pygame.Surface(size, pygame.SRCALPHA)
            tile.blit(pygame.transform.smoothscale(cover, size), (0, 0))
            tile.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            red, green, blue = pygame.transform.average_color(cover)[:3]
            light = 0.3 * red + 0.59 * green + 0.11 * blue
            if light > WALL_MAX_LIGHT:  # a pale cover would swallow a long category name
                k = int(255 * WALL_MAX_LIGHT / light)
                tile.fill((k, k, k, 255), special_flags=pygame.BLEND_RGBA_MULT)
            wall.blit(tile, slot)
            time.sleep(0.001)
        # Brightest at the top right, where there is no text; quiet under the name and the list of games.
        wall.blit(self._alpha_mask((w, h), _wall_light),
                  (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        return wall, complete

    def _neighbors(self) -> list[int]:
        rows = self._preset_rows()
        sel = self._sel_row()
        if sel not in rows:
            return []
        pos = rows.index(sel)
        return [self.rows[rows[p]].preset for p in (pos - 1, pos + 1) if 0 <= p < len(rows)]

    def _warm_status(self, _now: float) -> str | None:
        """The walk's count: on a refresh from the menu, or when games have to be read from scratch, as on the
        first run or after an update. Opening the app with everything cached stays quiet."""
        progress = self._warm_progress
        if progress is None or not self._warm_immediate:
            return None
        done, total = progress
        if total <= 0:
            return None
        return tr("warm.progress", done=done, total=total)

    def _warm_order(self) -> list[int]:
        """Presets in the order a cache pass visits them: outward from the selection through the visible rows,
        then folded or filtered ones, which still count or their caches look stale."""
        rows = self._preset_rows()
        sel = self._sel_row() if self.rows else 0
        pos = rows.index(sel) if sel in rows else 0
        order: list[int] = []
        for step in range(len(rows)):
            for p in ((pos - step, pos + step) if step else (pos,)):
                if 0 <= p < len(rows):
                    order.append(self.rows[rows[p]].preset)
        targets = list(dict.fromkeys(order))
        visible = set(targets)
        return targets + [i for i in range(len(self.opts.presets)) if i not in visible]

    def _warm_cache(self) -> None:
        self._warm_generation += 1
        generation = self._warm_generation
        announce = self._warm_announce
        self._warm_announce = False
        self._warm_immediate = announce
        self._warm_begun = time.monotonic()
        # The count is visible on this frame. A retired worker must not clear a newer pass's count.
        self._warm_progress = (0, len(self.opts.presets)) if self.opts.presets else None
        # Snapshot on this thread: rows are rebuilt by search and folding, and a reload swaps opts underneath.
        try:
            opts, targets = self.opts, self._warm_order()
        except Exception:
            opts, targets = self.opts, list(range(len(self.opts.presets)))

        def finish() -> None:
            if self._warm_generation == generation:
                self._warm_progress = None
                self._warm_immediate = False

        def worker():
            try:
                lower_current_thread_priority()
                from . import music_cache
                present_keys = []
                music_keys = []
                previous = asset_cache.load_preset_keys()
                fresh: dict[str, str] = {}
                held_offline = False
                # An offline preset we have never cached while its drive was here has no key we can
                # protect. Skipping the sweep keeps every other file; the next online pass can prune.
                skip_asset_invalidate = False
                if self._warm_generation != generation:
                    return
                total = len(targets)
                self._warm_progress = (0, total)  # a slow first preset still counts as started
                completed = True
                built = 0
                for n, idx in enumerate(targets, 1):
                    self._warm_allowed.wait()  # paused while a game runs, so it can have the disk and CPU
                    if not self.running or self._warm_generation != generation:
                        completed = False
                        break
                    try:
                        preset = opts.presets[idx]
                        ident = asset_cache.preset_identity(preset)
                        if asset_cache.preset_offline(preset):
                            # The drive is gone, so size and time can't be read. A new key would look
                            # like a different preset, and the finished pass would delete the good file.
                            held_offline = True
                            old = previous.get(ident)
                            if old:
                                present_keys.append(old)
                                fresh[ident] = old
                            else:
                                skip_asset_invalidate = True
                        else:
                            unpack(preset)
                            files = load_order(preset)
                            iwad, shown = presented_files(preset)
                            key = asset_cache.key_for(preset, iwad, files)
                            present_keys.append(key)
                            fresh[ident] = key
                            music_keys.append(music_cache.selection_key(key, iwad, shown))
                            try:
                                stamp = beside_stamp(preset)
                            except Exception:
                                stamp = None
                            if stamp is not None and asset_cache.known_stamp(key) == stamp and asset_cache.touch(key):
                                # Nothing beside the game changed since this file was written: no need to parse it.
                                asset_cache.name_cache_file(key, asset_cache.cache_label(preset))
                            elif isinstance(cached := asset_cache.get(key), asset_cache.CachedAssets):
                                asset_cache.name_cache_file(key, asset_cache.cache_label(preset))
                                _sync_cached_readme(preset, cached, key, iwad, shown, files, stamp)
                            elif not cached and idx not in self.art_cache and idx not in self.art_jobs:
                                built += 1
                                if built >= WARM_NOTICE_BUILDS and self._warm_generation == generation:
                                    self._warm_immediate = True
                                _load_extras(preset)
                    except Exception:
                        pass
                    # A cache hit still counts. A newer pass, or quitting, owns the counter from here.
                    if self._warm_generation != generation or not self.running:
                        return
                    self._warm_progress = (n, total)
                if not completed:
                    return  # a partial pass would mistake every unvisited preset for a removed one
                try:
                    asset_cache.prune()
                    if not skip_asset_invalidate:
                        asset_cache.invalidate_missing(set(present_keys))
                    # Music keys include file times. An offline preset's old music key can't be rebuilt,
                    # so leave that cache until a pass where every preset is on a drive we can see.
                    if not held_offline:
                        music_cache.invalidate_selections(set(music_keys))
                    asset_cache.save_preset_keys(fresh)
                    asset_cache.save_stamps(set(present_keys))
                except Exception:
                    pass
                if self._warm_generation == generation:
                    finish()
                    if announce:
                        self.menu_status = tr("menu.refreshed")
                        self.menu_status_at = time.monotonic()
            except Exception as exc:
                log.write("cache pass failed", f"{type(exc).__name__}: {exc}")
                finish()  # a count stuck at 0 of N would sit in the header for the rest of the session

        try:
            threading.Thread(target=worker, daemon=True).start()
        except Exception:
            finish()

    def _draw_art(self, now: float) -> None:
        if not self.art_layers:
            return
        top_idx, top, born = self.art_layers[-1]
        t = _smoothstep((now - born) / ART_FADE_SECONDS)
        below = self.art_layers[-2][1] if len(self.art_layers) > 1 else None
        if t >= 1 and len(self.art_layers) > 1:
            self.art_layers = self.art_layers[-1:]
        if below is not None:
            if top is None or top_idx < 0:  # a category's wall is see-through, so it can't cover what it replaces
                below.set_alpha(int(255 * (1 - t)))
            self.screen.blit(below, self.art_rect)
            _reset_alpha(below)
        if top is not None:
            if t < 1:
                top.set_alpha(int(255 * t))
            self.screen.blit(top, self.art_rect)
            _reset_alpha(top)
        self._blit_layer("veil")
        if self._category_selected() and self.rows:
            self._draw_category_mural(self.rows[self._sel_row()])

    def _attract_eligible(self, *, allow_hidden: bool = False) -> bool:
        if getattr(self, "_attract_after", 0) <= 0:
            return False
        if (self.hidden and not allow_hidden) or self.blocked or self.quit_at is not None or self.mode != "list":
            return False
        if not self.opts or not self.opts.presets:
            return False
        if self.drag is not None:
            return False
        if getattr(self.input, "_held", None) or getattr(self.input, "left_y", 0) or getattr(self.input, "right_y", 0):
            return False
        return True

    def _attract_refill_deck(self) -> None:
        uncached = getattr(self, "_attract_uncached", None)
        if uncached:  # the scan may have cached them since
            self._attract_ineligible -= uncached
            uncached.clear()
        total = len(self.opts.presets) if self.opts and self.opts.presets else 0
        candidates = [i for i in range(total) if i not in self._attract_ineligible]
        if not candidates:
            self._attract_deck = []
            return
        if self._attract_seen.issuperset(candidates):  # everything has been on: a new round
            self._attract_seen.clear()
            self._attract_looks.clear()
        # Attract mode often stops long before the end of a big library, so the round goes on the next time it starts.
        candidates = [i for i in candidates if i not in self._attract_seen]
        random.shuffle(candidates)
        last = getattr(self, "_attract_last_idx", None)
        avoid = set()
        if last is not None:
            avoid.add(last)
        if 0 <= self.current < total:
            avoid.add(self.current)  # the selected preset can appear later, but never as the first slide
        if len(candidates) > 1 and candidates[0] in avoid:
            choices = [j for j in range(1, len(candidates)) if candidates[j] not in avoid] or list(range(1, len(candidates)))
            swap = random.choice(choices)
            candidates[0], candidates[swap] = candidates[swap], candidates[0]
        self._attract_deck = candidates

    def _attract_repeats(self, idx: int) -> bool:
        """Whether this round already showed the same picture under another name, as presets with add-ons often do."""
        look = self._attract_info[idx][0] if idx in self._attract_info else None
        return look is not None and any(_same_look(look, other) for other in self._attract_looks)

    def _attract_pop_next(self) -> int | None:
        if not self._attract_deck:
            self._attract_refill_deck()
        while self._attract_deck:
            idx = self._attract_deck.pop(0)
            if idx not in self._attract_ineligible and 0 <= idx < len(self.opts.presets):
                return idx
        return None

    def _pick_attract_motion(self, kind: str, *, can_pan_x: bool = True, can_pan_y: bool = True) -> tuple[float, float, float, float, float, float]:
        raw: list[tuple[int, float, float, float, float]] = []
        for i, motion in enumerate(ATTRACT_MOTIONS):
            z0, z1, px0, px1, py0, py1 = motion
            dx, dy = px1 - px0, py1 - py0
            if not can_pan_x:
                dx = 0.0
            if not can_pan_y:
                dy = 0.0
            if max(abs(dx), abs(dy)) <= 1e-6:
                continue
            raw.append((i, z0, z1, dx, dy))
        # Where both axes have room, prefer diagonal movement; where only one does, use that axis.
        diagonals = [r for r in raw if abs(r[3]) > 1e-6 and abs(r[4]) > 1e-6]
        if can_pan_x and can_pan_y and diagonals:
            raw = diagonals
        candidates: list[tuple[int, tuple[float, float, float, float, float, float]]] = []
        seen: set[tuple[float, float]] = set()
        for i, z0, z1, dx, dy in raw:
            scale = max(abs(dx), abs(dy))
            dx, dy = dx / scale, dy / scale  # same pixels/second along every active axis
            key = (round(dx, 3), round(dy, 3))
            if key in seen:
                continue
            seen.add(key)
            candidates.append((i, (z0, z1, -dx / 2, dx / 2, -dy / 2, dy / 2)))
        if not candidates:
            candidates = [(0, (1.0, 1.0, 0.0, 0.0, 0.0, 0.0))]
        last = getattr(self, "_attract_last_motion", -1)
        pool = [(i, m) for i, m in candidates if i != last] or candidates
        pick_i, motion = random.choice(pool)
        self._attract_last_motion = pick_i
        return motion

    def _enter_attract(self, now: float) -> None:
        self._attract_refill_deck()
        if not self._attract_deck:
            return
        self._attract_active = True
        self._attract_started = now
        self._attract_fade_out = None
        self._attract_prev = None
        self._attract_curr = None
        self._attract_next_ready = None
        self._attract_wall = None
        self._attract_since_wall = 0
        mode = getattr(self, "_attract_music_mode", "slide")
        if mode == "slide":
            self._set_music_volume_scale(ATTRACT_MUSIC_VOLUME, fade_ms=1200)
        self._attract_prefetch_next(now)

    def _exit_attract(self, now: float, reason: str = "") -> None:
        if not self._attract_active:
            return
        if reason:
            log.write("attract: exit", reason)
        self._attract_active = False
        self._attract_fade_out = now
        self._attract_next_ready = None
        self._attract_wall = None
        if self._attract_art_job is not None:
            self._attract_art_job[1].cancel()
            self._attract_art_job = None

    def _free_attract(self) -> None:
        """Let go of the full-screen pictures: nothing needs them on the list, or while a game runs."""
        self._attract_prev = self._attract_curr = None
        self._attract_cache.clear()
        if isinstance(getattr(self, "screen", None), canvas.Canvas):
            self.screen.drop_subpixel()

    def _bake_attract_dim(self, surf: pygame.Surface) -> None:
        """Off-thread. Without a GPU, blending a whole screen is most of a frame. Darkened here once, a slide is copied."""
        if isinstance(getattr(self, "screen", None), canvas.Canvas):
            return
        step, light = 64, round(255 * ATTRACT_DIM)
        for y in range(0, surf.get_height(), step):
            surf.fill((light, light, light), (0, y, surf.get_width(), step), pygame.BLEND_RGB_MULT)
            time.sleep(0.001)

    def _attract_click_blocked(self, event) -> bool:
        """Clicks outside the app (taskbar, another window) must not wake attract mode, nor the click that brings
        CouchDoom back to the front; any other click on it does."""
        if event.type != pygame.MOUSEBUTTONDOWN:
            return False
        if not getattr(self, "_focused", True):
            return True
        if time.monotonic() - getattr(self, "_focused_at", float("-inf")) < FOCUS_CLICK_SECONDS:
            return True
        window = getattr(self, "window", None)
        foreground = _foreground_is(getattr(window, "handle", None) if window is not None else None)
        if foreground is False:
            return True
        if foreground is None:
            try:
                if not pygame.key.get_focused():
                    return True
            except pygame.error:
                pass
        pos = getattr(event, "pos", None)
        if isinstance(pos, (tuple, list)) and len(pos) >= 2:
            if not (0 <= pos[0] < self.w and 0 <= pos[1] < self.h):
                return True
        return False

    def _attract_render(self, idx: int) -> tuple[pygame.Surface | None, pygame.Surface | None]:
        lower_current_thread_priority()
        preset = self.opts.presets[idx]
        iwad, files = presented_files(preset)
        art = logo = None
        try:
            from . import asset_cache
            key = asset_cache.key_for(preset, iwad, load_order(preset))
            assets = asset_cache.get(key)
            if assets is None:
                self._attract_uncached.add(idx)
            else:
                art, logo = assets.art, assets.logo
                logo = logo or _borrowed_logo(preset, self.opts.presets)
        except Exception:
            pass
        time.sleep(0.001)
        if art is None or art.fallback:
            return None, None
        art_surf = None
        decoded = self._art_image(art)
        time.sleep(0.001)  # yield the GIL between pixel work so the attract animation stays on cadence
        if decoded is not None:
            img, aspect = decoded
            w, h = img.get_size()
            self._attract_info[idx] = (self._art_look(img, aspect)[0], from_art(img))
            time.sleep(0.001)
            # Cover-fit by default (no zoom-in).
            base_scale = max(self.w / max(1, w), self.h / max(1, h * aspect))
            mult = None
            if base_scale > 1.0:
                mult = max(1, int(math.ceil(base_scale)))
                # Cap by pixel budget (~12M px) so widescreen 200px-tall Doom art still gets enough height.
                src_area = max(1, w) * max(1, int(math.ceil(h * aspect)))
                max_by_area = max(1, int((12_000_000 / src_area) ** 0.5))
                mult = max(1, min(mult, max_by_area))
                cover_w, cover_h = max(1, w * mult), max(1, int(math.ceil(h * aspect * mult)))
                if cover_w < self.w or cover_h < self.h:
                    # Capped: scale up to exact cover with nearest (still crisp, not bilinear).
                    scale = max(self.w / max(1, w), self.h / max(1, h * aspect))
                    cover_w, cover_h = max(1, math.ceil(w * scale)), max(1, math.ceil(h * aspect * scale))
                    mult = None
            else:
                # Source already large enough: downscale (nearest) to the cover size. Keeping its full
                # resolution would make the 1:1 crop show only the centre (a 4K source would look 2x zoomed).
                cover_w = max(1, int(math.ceil(w * base_scale)))
                cover_h = max(1, int(math.ceil(h * aspect * base_scale)))
            # If neither axis has enough margin for the fixed pan travel (ATTRACT_PAN_FRACTION), zoom
            # minimally so the cheaper axis gets exactly that room. Images with a roomy axis (e.g. 4:3
            # art's vertical overscan, or wider art's horizontal overscan) need no extra zoom.
            min_pan = math.ceil(min(self.w, self.h) * ATTRACT_PAN_FRACTION) + 1
            if cover_w - self.w < min_pan and cover_h - self.h < min_pan:
                zoom = min((self.w + min_pan) / max(1, cover_w), (self.h + min_pan) / max(1, cover_h))
                cover_w = max(1, int(math.ceil(cover_w * zoom)))
                cover_h = max(1, int(math.ceil(cover_h * zoom)))
            exact_up = (mult is not None and cover_w == w * mult
                        and abs(cover_h - h * aspect * mult) < 1e-6)
            if exact_up:
                # Scale in small source-row strips with GIL yields: an integer nearest upscale otherwise
                # holds the GIL for a whole frame's worth mid-slide and makes the pan hitch.
                time.sleep(0.001)
                art_surf = pygame.Surface((cover_w, cover_h), 0, 32)  # skip convert(): it copies 10+ MB under the GIL
                step = 10 if abs(aspect - 1.0) > 0.01 else 16  # keep strip dest height integral
                prev_dy = 0
                for y in range(0, h, step):
                    sy = min(h, y + step)
                    dy = cover_h if sy == h else int(round(sy * aspect * mult))
                    strip = img.subsurface(pygame.Rect(0, y, w, sy - y))
                    piece = pygame.transform.scale(strip, (cover_w, max(1, dy - prev_dy)))
                    art_surf.blit(piece, (0, prev_dy))
                    prev_dy = dy
                    time.sleep(0.001)
            else:
                if cover_w == w and cover_h == h and abs(aspect - 1.0) <= 0.01:
                    scaled = img
                else:
                    scaled = pygame.transform.scale(img, (cover_w, cover_h))
                time.sleep(0.001)
                art_surf = pygame.Surface((cover_w, cover_h), 0, 32)
                art_surf.blit(scaled, (0, 0))
                time.sleep(0.001)
        if art_surf is None:
            return None, None
        self._bake_attract_dim(art_surf)
        logo_surf = self._logo_surface(logo) if logo is not None else None
        return art_surf, logo_surf

    def _attract_wall_render(self, order: list[int], opts: Options) -> tuple[pygame.Surface | None, list[int]]:
        """Off-thread. A wall of title pictures wider than the screen, and the order for the next one, which
        starts with the presets this one didn't reach. No wall when there isn't enough different art."""
        lower_current_thread_priority()
        rows = ATTRACT_WALL_ROWS[0]
        most = _attract_wall_grid(self.w, self.h, self.s, 10_000)
        most = len(most[1]) if most else rows
        covers, seen, used = [], [], 0
        for idx in order:
            if not self._attract_active or len(covers) == most:
                break
            used += 1
            _, cover = self._wall_cover(opts, idx)
            time.sleep(0.001)
            if cover is None or cover[2] or any(_same_look(cover[0], other) for other in seen):
                continue
            seen.append(cover[0])
            covers.append(cover[1])
        order = order[used:] + order[:used]
        grid = _attract_wall_grid(self.w, self.h, self.s, len(covers))
        if grid is None:
            log.write("attract: no wall", f"{len(covers)} different covers in {len(opts.presets)} presets")
            return None, order
        size, places, width = grid
        wall = pygame.Surface((width, self.h), 0, 32)
        wall.fill((8, 6, 6))
        mask = pygame.Surface(size, pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=max(2, int(12 * self.s)))
        for n, place in zip(_attract_wall_spread(len(covers), places), places, strict=True):
            tile = pygame.Surface(size, pygame.SRCALPHA)
            tile.blit(pygame.transform.smoothscale(covers[n], size), (0, 0))
            tile.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            wall.blit(tile, place)
            time.sleep(0.001)
        _soften_sideways(wall)
        self._bake_attract_dim(wall)
        return wall, order

    def _brand_mark(self, size: int) -> pygame.Surface:
        """The sofa and the name side by side, as in the Steam art."""
        font = self._font(size, brand=True)
        couch, doom = self._shadowed("Couch", font, TEXT), self._shadowed("Doom", font, HOUSE.accent)
        left = font.size("Couch")[0]
        sofa = self._sofa(int(1.75 * size * self.s))
        x = up = 0
        if sofa:
            sofa = sofa.subsurface(sofa.get_bounding_rect())
            x = sofa.get_width() + int(0.3 * size * self.s)
            up = max(0, sofa.get_height() - font.get_ascent())
        mark = pygame.Surface((x + left + doom.get_width(), up + couch.get_height()), pygame.SRCALPHA)
        if sofa:  # its feet stand on the line the letters stand on
            mark.blit(sofa, (0, up + font.get_ascent() - sofa.get_height()))
        mark.blit(couch, (x, up))
        mark.blit(doom, (x + left, up))
        return mark

    def _build_attract_caption(self, idx: int, logo_surf: pygame.Surface | None) -> pygame.Surface | None:
        """A slide's logo or name, with the line it stands on ATTRACT_CAPTION_DROP above the bottom of the surface."""
        if idx < 0:
            mark = self._brand_mark(88)
            return self._stood(mark, mark.get_height() - self._shadowed("Couch", self._font(88, brand=True), TEXT).get_height()
                               + self._font(88, brand=True).get_ascent())
        if logo_surf is not None:
            lw, lh = logo_surf.get_size()
            scale = min(1.0, (self.w * 0.42) / max(1, lw), (self.h * 0.16) / max(1, lh))
            if scale < 1.0:
                logo_surf = pygame.transform.smoothscale(logo_surf, (max(1, round(lw * scale)), max(1, round(lh * scale))))
            return self._stood(logo_surf, logo_surf.get_height() - round(max(2, int(4 * self.s)) * scale))  # its shadow hangs below
        if 0 <= idx < len(self.opts.presets):
            font = self._font(52, bold=True)
            return self._stood(self._shadowed(self.opts.presets[idx].name, font, TEXT), font.get_ascent())
        return None

    def _stood(self, surf: pygame.Surface, base: int) -> pygame.Surface:
        out = pygame.Surface((surf.get_width(), base + int(ATTRACT_CAPTION_DROP * self.s)), pygame.SRCALPHA)
        out.blit(surf, (0, 0))
        return out

    def _attract_baseline(self) -> int:
        """Where "Press any button" stands; the captions across from it share the line."""
        return self.h - int(52 * self.s) - self._font(28).get_height() + self._font(28).get_ascent()

    def _promote_attract_slide(self, payload: tuple[int, pygame.Surface, pygame.Surface | None], now: float) -> None:
        idx, surf, caption_surf = payload
        min_margin = math.ceil(min(self.w, self.h) * ATTRACT_PAN_FRACTION) + 1
        can_pan_x = surf.get_width() - self.w >= min_margin
        can_pan_y = surf.get_height() - self.h >= min_margin
        motion = self._pick_attract_motion("art", can_pan_x=can_pan_x, can_pan_y=can_pan_y)
        if self._attract_curr is not None:
            self._attract_prev = self._attract_curr
        if idx < 0:  # the wall slides one way or the other
            motion = random.choice(((1.0, 1.0, 0.0, 1.0, 0.0, 0.0), (1.0, 1.0, 1.0, 0.0, 0.0, 0.0)))
        self._attract_curr = _AttractSlide(idx=idx, kind="wall" if idx < 0 else "art", surf=surf, caption_surf=caption_surf,
                                           born=now, motion=motion)
        if idx < 0:
            self._attract_since_wall = 0
            return
        self._attract_since_wall += 1
        self._attract_last_idx = idx
        self._attract_seen.add(idx)
        if idx in self._attract_info:
            self._attract_looks.append(self._attract_info[idx][0])

    def _queue_attract_next(self, idx: int, art_surf: pygame.Surface, logo_surf: pygame.Surface | None) -> None:
        """Prepare the next slide away from the crossfade: build its caption and upload its GPU textures once."""
        caption = self._build_attract_caption(idx, logo_surf)
        if idx < 0:
            self._attract_wall = (idx, art_surf, caption)
        else:
            self._attract_next_ready = (idx, art_surf, caption)
        screen = getattr(self, "screen", None)
        if isinstance(screen, canvas.Canvas):
            try:
                screen.prepare_subpixel(art_surf)  # upload now; no texture creation hitch on transition
                if caption is not None:
                    screen.texture(caption)
            except Exception:
                pass

    def _attract_take_ready(self) -> tuple[int, pygame.Surface, pygame.Surface | None] | None:
        if self._attract_wall is not None:
            payload, self._attract_wall = self._attract_wall, None
        else:
            payload, self._attract_next_ready = self._attract_next_ready, None
        return payload

    def _attract_prefetch_next(self, now: float) -> None:
        if self._attract_art_job is not None or self._attract_next_ready is not None:
            return
        # The wall also closes a round, once every game has been on, and sets it apart from the next one.
        round_over = not self._attract_deck and self._attract_since_wall > 0
        if self._attract_since_wall >= ATTRACT_WALL_EVERY or round_over:
            order = self._attract_wall_order
            if len(order) != len(self.opts.presets):
                order = random.sample(range(len(self.opts.presets)), len(self.opts.presets))
            self._attract_art_job = (-1, self.art_pool.submit(self._attract_wall_render, order, self.opts))
            return
        while True:
            idx = self._attract_pop_next()
            if idx is None:
                return
            if self._attract_repeats(idx):
                self._attract_seen.add(idx)
                if not self._attract_deck:
                    self._attract_prefetch_next(now)
                    return
                continue
            if idx in self._attract_cache:
                art_surf, logo_surf = self._attract_cache[idx]
                self._attract_cache.move_to_end(idx)
                if art_surf is not None:
                    self._queue_attract_next(idx, art_surf, logo_surf)
                    return
                self._attract_ineligible.add(idx)
                continue
            self._attract_art_job = (idx, self.art_pool.submit(self._attract_render, idx))
            return

    def _update_attract(self, now: float) -> None:
        if self._attract_fade_out is not None and now - self._attract_fade_out >= ATTRACT_FADE_SECONDS * 0.4:
            self._attract_fade_out = None
            self._free_attract()
        if not self._attract_active:
            if (self._attract_eligible() and now - getattr(self, "_last_activity", now) >= self._attract_after
                    and now >= getattr(self, "_attract_retry_at", 0.0)):
                self._enter_attract(now)
            return
        if not self._attract_eligible(allow_hidden=True):
            why = []
            if getattr(self, "_attract_after", 0) <= 0:
                why.append("disabled")
            if self.blocked:
                why.append("blocked")
            if self.quit_at is not None:
                why.append("quit_at")
            if self.mode != "list":
                why.append(f"mode={self.mode}")
            if self.drag is not None:
                why.append("drag")
            if getattr(self.input, "_held", None) or getattr(self.input, "left_y", 0) or getattr(self.input, "right_y", 0):
                why.append("input")
            self._exit_attract(now, ", ".join(why) or "ineligible")
            return
        if self._attract_art_job is not None and self._attract_art_job[1].done():
            idx, job = self._attract_art_job
            self._attract_art_job = None
            if idx < 0:
                try:
                    wall, self._attract_wall_order = job.result()
                except Exception:
                    wall = None
                self._attract_since_wall = 0
                if wall is not None:
                    self._queue_attract_next(idx, wall, None)
                # The game after the wall gets ready now too, so nothing runs in the background while the wall slides.
                self._attract_prefetch_next(now)
                return
            try:
                art_surf, logo_surf = job.result()
            except Exception:
                art_surf, logo_surf = None, None
            if idx not in getattr(self, "_attract_uncached", ()):
                self._attract_cache[idx] = (art_surf, logo_surf)
            while len(self._attract_cache) > ATTRACT_KEEP:
                self._attract_cache.popitem(last=False)
            if art_surf is not None and self._attract_repeats(idx):
                self._attract_seen.add(idx)
                self._attract_prefetch_next(now)
            elif art_surf is not None:
                self._queue_attract_next(idx, art_surf, logo_surf)
            else:
                self._attract_ineligible.add(idx)
                if self._attract_curr is None and len(self._attract_ineligible) >= len(self.opts.presets):
                    self._attract_retry_at = now + ATTRACT_RETRY_SECONDS
                    self._exit_attract(now)
                    return
                self._attract_prefetch_next(now)
        if self._attract_curr is None:
            if (payload := self._attract_take_ready()) is not None:
                self._promote_attract_slide(payload, now)
            elif self._attract_art_job is None:
                self._attract_prefetch_next(now)
            return
        # Let the crossfade finish before starting the next slide's render/upload, so its GIL time and texture
        # upload don't land on the transition frames.
        if now - self._attract_curr.born >= ATTRACT_CROSSFADE_SECONDS + ATTRACT_PREFETCH_DELAY:
            if self._attract_next_ready is None and self._attract_art_job is None:
                self._attract_prefetch_next(now)
        if now - self._attract_curr.born >= ATTRACT_SLIDE_SECONDS and (payload := self._attract_take_ready()) is not None:
            self._promote_attract_slide(payload, now)

    def _blit_attract_slide(self, slide: _AttractSlide, now: float, alpha: float) -> None:
        if alpha <= 0.004:
            return
        sw, sh = slide.surf.get_size()
        if not sw or not sh:
            return
        total_life = ATTRACT_SLIDE_SECONDS + ATTRACT_CROSSFADE_SECONDS
        p = min(1.0, max(0.0, (now - slide.born) / max(0.1, total_life)))
        _z0, _z1, px0, px1, py0, py1 = slide.motion
        px = _lerp(px0, px1, p)
        py = _lerp(py0, py1, p)
        # Fixed screen-space pan amplitude (independent of image/source size) with sub-pixel GPU positioning:
        # smooth pacing, and linear sampling at 1:1 only softens ~1 screen pixel at art-pixel edges.
        pan = min(self.w, self.h) * ATTRACT_PAN_FRACTION
        mx = max(0, sw - self.w)
        my = max(0, sh - self.h)
        sx = min(float(mx), max(0.0, mx * 0.5 + px * pan))
        sy = min(float(my), max(0.0, my * 0.5 + py * pan))
        if slide.kind == "wall":
            travel = min(mx, self.w * ATTRACT_WALL_SPEED * total_life)
            sx = (mx - travel) / 2 + travel * px
        if isinstance(self.screen, canvas.Canvas):
            if self.screen.blit_attract(slide.surf, sx, sy, alpha):
                return
            if self.screen.subpixel_uploading(slide.surf):
                return  # texture still uploading in strips; skip this layer this frame instead of a slow copy
        ix = max(0, min(mx, int(round(sx))))
        iy = max(0, min(my, int(round(sy))))
        src = pygame.Rect(ix, iy, min(self.w, sw - ix), min(self.h, sh - iy))
        dest_pos = (max(0, (self.w - src.w) // 2), max(0, (self.h - src.h) // 2))
        if alpha >= 1.0:
            slide.surf.set_alpha(None)  # a plain copy; at 255 SDL still blends every pixel
        else:
            slide.surf.set_alpha(max(0, min(255, round(255 * alpha))))
        self.screen.blit(slide.surf, dest_pos, src)
        _reset_alpha(slide.surf)

    def _blit_attract_caption(self, slide: _AttractSlide | None, alpha: float) -> None:
        if slide is None or slide.caption_surf is None or alpha <= 0.004:
            return
        cap = slide.caption_surf
        cap.set_alpha(max(0, min(255, round(255 * alpha))))
        self.screen.blit(cap, (int(64 * self.s), self._attract_baseline() + int(ATTRACT_CAPTION_DROP * self.s) - cap.get_height()))
        _reset_alpha(cap)

    def _draw_attract(self, now: float) -> None:
        if self._attract_active:
            fade = _smoothstep((now - self._attract_started) / ATTRACT_FADE_SECONDS)
        elif self._attract_fade_out is not None:
            fade = 1.0 - _smoothstep((now - self._attract_fade_out) / (ATTRACT_FADE_SECONDS * 0.4))
        else:
            return
        if fade <= 0.004:
            return
        scrim = getattr(self, "_attract_scrim", None)
        if scrim is None or scrim.get_height() != max(1, self.h):
            h = max(1, self.h)
            scrim = pygame.Surface((1, h), pygame.SRCALPHA)  # 1-px column stretched horizontally on draw
            for y in range(h):
                t = y / max(1, h - 1)
                band = 0.0 if t < 0.50 else _smoothstep((t - 0.50) / 0.50) * ATTRACT_SCRIM
                scrim.set_at((0, y), (8, 6, 6, round(255 * band)))
            self._attract_scrim = scrim
            self._attract_scrim_full = None

        base = getattr(self, "_attract_base", None)
        if base is None:
            base = pygame.Surface((1, 1))
            base.fill((8, 6, 6))
            self._attract_base = base
        if isinstance(self.screen, canvas.Canvas):
            self.screen.blit_scaled(base, base.get_rect(), pygame.Rect(0, 0, self.w, self.h), fade)
        elif fade >= 1.0:
            self.screen.fill((8, 6, 6))
        else:
            scaled_base = pygame.transform.scale(base, (max(1, self.w), max(1, self.h)))
            scaled_base.set_alpha(round(255 * fade))
            self.screen.blit(scaled_base, (0, 0))

        curr = self._attract_curr
        prev = self._attract_prev
        if curr is not None:
            age = max(0.0, now - curr.born)
            cross = _smoothstep(age / ATTRACT_CROSSFADE_SECONDS) if prev is not None else 1.0
        else:
            cross = 0.0
        dim = (ATTRACT_DIM if isinstance(self.screen, canvas.Canvas) else 1.0) * fade  # see _bake_attract_dim

        if prev is not None and cross < 1.0:
            # Without a GPU the last picture is copied and only the next one blended: half the work.
            self._blit_attract_slide(prev, now, dim * (1.0 - cross) if isinstance(self.screen, canvas.Canvas) else dim)
        if curr is not None:
            self._blit_attract_slide(curr, now, dim * cross)

        if isinstance(self.screen, canvas.Canvas):
            self.screen.blit_scaled(scrim, scrim.get_rect(), pygame.Rect(0, 0, self.w, self.h), fade)
        else:
            full = getattr(self, "_attract_scrim_full", None)
            if full is None or full.get_size() != (self.w, self.h):
                full = pygame.transform.scale(scrim, (max(1, self.w), max(1, self.h)))
                self._attract_scrim_full = full
            full.set_alpha(round(255 * fade))
            self.screen.blit(full, (0, self.h // 2), (0, self.h // 2, self.w, self.h))  # clear above the middle
            _reset_alpha(full)

        if prev is not None and cross < 1.0:
            self._blit_attract_caption(prev, fade * (1.0 - cross))
        if curr is not None:
            self._blit_attract_caption(curr, fade * cross)

        if curr is not None or prev is not None:
            pulse = 0.45 + 0.50 * (0.5 + 0.5 * math.sin(now * 2.0))
            hint = self._shadowed(tr("attract.press_any"), self._font(28), TEXT)
            hint.set_alpha(max(0, min(255, round(255 * fade * pulse))))
            self.screen.blit(hint, (self.w - int(64 * self.s) - hint.get_width(), self._attract_baseline() - self._font(28).get_ascent()))
            _reset_alpha(hint)

    def _category_count_label(self, row: Row) -> str:
        key = "group.n_presets" if row.count == 1 else "group.n_presets_plural"
        return tr(key, count=row.count)

    def _draw_category_mural(self, row: Row) -> None:
        """Category name over its wall of covers: kind, title, then preset count."""
        ar, s = self.art_rect, self.s
        pad_x = int(72 * s)
        pad_top = int(96 * s)
        max_w = ar.width - pad_x - int(48 * s)
        max_bottom = self.detail_rect.y - int(12 * s)
        kind = tr("header.favorites_kind") if row.group_id == FAVORITES_ID else tr("header.category_kind")
        count = self._shadowed(self._category_count_label(row), self._font(24), (206, 194, 178))

        y = ar.y + pad_top
        kind_surf = self._tracked(kind, 16, self.theme.label, tracking=0.21)
        self.screen.blit(kind_surf, (ar.x + pad_x, y))
        y += kind_surf.get_height() + int(14 * s)

        budget = max(40, max_bottom - y - self._font(24).get_height() - int(12 * s))
        size = 72
        lines: tuple[str, ...] = ()
        font = self._font(size, bold=True)
        while size >= 48:
            font = self._font(size, bold=True)
            lines = self._wrap(row.text, font, max_w, 2)
            tall = len(lines) * font.get_height() + (len(lines) - 1) * int(2 * s)
            wide = max((font.size(line)[0] for line in lines), default=0)
            if tall <= budget and wide <= max_w:
                break
            size -= 2
        # A long name shrinks to fit. It keeps the full-size baseline, so the count stays put between categories.
        full = self._font(72, bold=True)
        if len(lines) == 1:
            y += full.get_ascent() - font.get_ascent()
        for n, line in enumerate(lines):
            self.screen.blit(self._shadowed(line, font, TEXT), (ar.x + pad_x, y))
            y += font.get_height() + (int(2 * s) if n + 1 < len(lines) else 0)
        if len(lines) == 1:
            y += (full.get_height() - full.get_ascent()) - (font.get_height() - font.get_ascent())
        self.screen.blit(count, (ar.x + pad_x, y + int(12 * s)))

    # ---------- actions ----------

    def _notify(self, text: str, color=TEXT) -> None:
        self.toast = Toast(text, color, time.monotonic())

    def _on_action(self, action: Action, now: float, *, repeat: bool = False) -> None:
        if self.quit_at is not None:
            return
        if self.mode == "menu":
            self._on_menu_action(action, repeat=repeat)
            return
        if self.mode == "browse":
            if action == Action.MENU:
                self.file_browser = None
                self.mode = "launcher"
                self._sound("close")
            else:
                self._browser_action(action, wrap=not repeat)
            return
        if self.mode == "launcher":
            self._on_picker_action(Action.BACK if action == Action.MENU else action, repeat=repeat)
            return
        if self.mode == "whatsnew":
            self._on_whats_new_action(action)
            return
        if self.mode == "update":
            self._on_update_action(Action.BACK if action == Action.MENU else action)
            return
        if self.mode == "help":
            self._on_help_action(Action.BACK if action == Action.MENU else action)
            return
        if action == Action.MENU:
            if self.mode == "list" and not self.blocked:
                self.menu_sel = 0
                self.menu_opened = now
                self.mode = "menu"
                self._sound("open")
            elif self.blocked:
                self.running = False
            elif self.mode == "search" and self.input.pad_mode:  # Start is done, Escape cancels
                self._close_overlay()
            else:
                self._on_action(Action.BACK, now, repeat=repeat)
            return
        if action == Action.HELP:
            self._open_help(now)
            return
        if action == Action.LAUNCHER:
            # The notice screen's hint names this button. Without it there was no way from a pad or keyboard to
            # "Find it myself…" when nothing was detected: the menu is closed there and A only reloads. On the list
            # the menu has Choose launcher, so here L3 is free for the last game played.
            if self.mode == "list":
                if not self.blocked:
                    self._jump_to_last_played()
                elif self.launchers:
                    self._open_picker()
            return
        if self.blocked:
            if action == Action.CONFIRM:
                if self.launchers and self.launchers.must_pick:
                    self._open_picker()  # several launchers found and none picked yet: reloading can't help
                else:
                    self._reload()
            elif action == Action.BACK:
                self.running = False  # nothing to lose here, so no press-twice guard
            return
        if action == Action.FAVORITE:
            if self.mode == "list" and self.rows and self.rows[self._sel_row()].kind == "preset":
                self._toggle_favorite()
            return
        if self.mode == "search":
            self._on_search_action(Action.BACK if action == Action.MENU else action, now)
            return
        if self.mode == "info":
            self._on_info_action(Action.BACK if action == Action.MENU else action, now)
            return
        if action == Action.UP:
            self._move(-1, wrap=not repeat)
        elif action == Action.DOWN:
            self._move(1, wrap=not repeat)
        elif action == Action.DELETE:
            self._set_filter(self.filter[:-1])
        elif action == Action.PAGE_UP:
            self._move(-8, wrap=not repeat)
        elif action == Action.PAGE_DOWN:
            self._move(8, wrap=not repeat)
        elif action == Action.HOME:
            self._move(-self._sel_row(), wrap=False)
        elif action == Action.END:
            self._move(len(self.rows), wrap=False)
        elif action == Action.LEFT:
            selected = self._sel_row()
            if self.rows and self.rows[selected].kind != "header":
                header = max((i for i in range(selected, -1, -1) if self.rows[i].kind == "header"), default=None)
                if header is not None:
                    self._select_row(header)
                else:
                    self._jump_section(-1)
            else:
                self._jump_section(-1)
        elif action == Action.PREV_SECTION:
            self._jump_section(-1)
        elif action in (Action.RIGHT, Action.NEXT_SECTION):
            self._jump_section(1)
        elif action == Action.CONFIRM:
            row = self._sel_row()
            if self.rows and self.rows[row].kind == "header":
                self._toggle_section(row)
            else:
                self._launch_selected()
        elif action == Action.ALT:
            row = self._sel_row()
            if self.rows and self.rows[row].kind == "header":
                self._bulk_fold_from_alt()
            elif self.rows and self.rows[row].kind == "preset":
                self._open_info(now)
        elif action == Action.SEARCH:
            self._open_search(now)
        elif action == Action.BACK and self.filter:
            self._set_filter("")

    def _on_menu_action(self, action: Action, *, repeat: bool = False) -> None:
        if action in (Action.MENU, Action.BACK):
            self._close_overlay()
        elif action == Action.UP:
            self._move_menu(-1, repeat=repeat)
        elif action == Action.DOWN:
            self._move_menu(1, repeat=repeat)
        elif action == Action.LEFT:
            self._set_menu_option(-1, repeat=repeat)
        elif action == Action.RIGHT:
            self._set_menu_option(1, repeat=repeat)
        elif action == Action.HELP:
            self._open_help(time.monotonic())
        elif action == Action.CONFIRM:
            self._menu_pick(self.menu_sel)

    def _move_menu(self, delta: int, *, repeat: bool = False) -> None:
        selected = self._step_index(self.menu_sel, len(self._menu_items()), delta, wrap=not repeat)
        if selected != self.menu_sel:
            self.menu_sel = selected
            self._sound("move")

    def _menu_items(self) -> list[tuple[str, str]]:
        items = [
            ("back", tr("menu.back")),
            ("refresh", tr("menu.refresh")),
            ("music", tr("menu.music")),
            ("sounds", tr("menu.sounds")),
            ("recent", tr("menu.recent")),
            ("fullscreen", tr("menu.fullscreen")),
            ("attract", tr("menu.attract")),
        ]
        items.append(("colors", tr("menu.colors")))
        items.append(("language", tr("menu.language")))
        if self.launchers:
            items.append(("launcher", tr("menu.launcher")))
        items.extend((("help", tr("menu.help")), ("quit", tr("menu.quit"))))
        return items

    def _cycle_attract(self, delta: int) -> None:
        presets = (0, 30, 60, 120, 300)
        cur = int(round(self._attract_after))
        if cur in presets:
            nxt = presets[(presets.index(cur) + delta) % len(presets)]
        elif delta > 0:
            nxt = next((p for p in presets if p > cur), presets[0])
        else:
            nxt = next((p for p in reversed(presets) if p < cur), presets[-1])
        self.state.set_attract_seconds(nxt)
        self._attract_after = float(nxt)
        self._last_activity = time.monotonic()
        self._sound("open")

    def _cycle_color_palette(self, delta: int) -> None:
        keys = [key for key, _ in PALETTES]
        current = self._current_palette_key()
        index = keys.index(current) if current in keys else 0
        self._apply_palette(keys[(index + delta) % len(keys)])
        self._sound("open")

    def _cycle_language(self, delta: int) -> None:
        codes = [code for code, _ in LANGUAGES]
        cur = current_language()
        i = codes.index(cur) if cur in codes else 0
        code = codes[(i + delta) % len(codes)]
        self.state.set_language(code)
        set_language(code)
        self._rebuild_rows()
        self._sound("open")

    def _set_menu_option(self, delta: int = 1, *, repeat: bool = False) -> None:
        key = self._menu_items()[self.menu_sel][0]
        if key == "music":
            self._set_music(not self.state.music)
        elif key == "sounds":
            self.state.set_menu_sounds(not self.state.menu_sounds)
            self._sound("open")
        elif key == "recent":
            self.state.set_recent_group(not self.state.recent_group)
            self._rebuild_rows()
            self._sound("open")
        elif key == "fullscreen":
            if repeat:
                return  # one nudge is one toggle; a held key would flip it again every repeat
            self._toggle_window()
            self._sound("open")
        elif key == "attract":
            self._cycle_attract(delta)
        elif key == "colors":
            self._cycle_color_palette(delta)
        elif key == "language":
            self._cycle_language(delta)

    def _menu_pick(self, index: int) -> None:
        key = self._menu_items()[index][0]
        if key == "back":
            self._close_overlay()
        elif key == "refresh":
            if not self.reload:
                return
            self.menu_status = ""
            self._reload()
        elif key == "music":
            self._set_music(not self.state.music)
        elif key == "sounds":
            self.state.set_menu_sounds(not self.state.menu_sounds)
            self._sound("open")
        elif key == "recent":
            self.state.set_recent_group(not self.state.recent_group)
            self._rebuild_rows()
            self._sound("open")
        elif key == "fullscreen":
            self._toggle_window()
            self._sound("open")
        elif key == "attract":
            self._cycle_attract(1)
        elif key == "colors":
            self._cycle_color_palette(1)
        elif key == "language":
            self._cycle_language(1)
        elif key == "launcher":
            self._open_picker()
        elif key == "help":
            self._open_help(time.monotonic())
        elif key == "quit":
            if self._sound("quit"):
                self.quit_at = time.monotonic() + 0.7
            else:
                self.running = False

    def _button_name(self, button: str) -> str:
        return BUTTON_NAMES[self.input.family].get(button, button)

    def _open_search(self, now: float) -> None:
        self.mode = "search"
        self.cursor = None
        self.osk = [1, 0]
        self.osk_moved = now
        self._sound("open")

    def _open_info(self, now: float) -> None:
        self.mode = "info"
        self.info_scroll = self.info_view = 0.0
        self.info_scrolls = [0.0] * INFO_TAB_COUNT
        self.info_tab = 0
        self.info_opened = now
        self._tube_on_at = None
        self._sound("open")

    def _help_buttons(self) -> list[tuple[str, str, Callable]]:
        """Header chips: glyph, label, click. The footer does not repeat these."""
        pad = self.input.pad_mode
        buttons: list[tuple[str, str, Callable]] = []
        if self.update_offer:
            buttons.append(("A" if pad else "KEY:ENTER", tr("help.update", version=self.update_offer.get("version", "")), lambda: self._open_update(self.update_offer)))
        buttons.append(("Y" if pad else "KEY:F5", tr("help.feedback"), lambda: webbrowser.open(REPO_URL)))
        buttons.append(("X" if pad else "KEY:TAB", tr("help.donate"), lambda: webbrowser.open(DONATE_URL)))
        return buttons

    def _on_whats_new_action(self, action: Action) -> None:
        if action in (Action.CONFIRM, Action.BACK, Action.MENU):
            self._close_whats_new()
            return
        if action in (Action.UP, Action.DOWN) and self.input.left_y:
            return
        if action in (Action.UP, Action.DOWN):
            step = self._whats_new_line_h() * (-3 if action == Action.UP else 3)
            self.whats_new_scroll = max(0.0, min(self._whats_new_max_scroll(), self.whats_new_scroll + step))
        elif action in (Action.PAGE_UP, Action.PAGE_DOWN):
            _, body, _, _, _ = self._whats_new_metrics()
            page = max(self._whats_new_line_h(), body.height - 2 * self._whats_new_line_h())
            self.whats_new_scroll = max(0.0, min(self._whats_new_max_scroll(), self.whats_new_scroll + (-page if action == Action.PAGE_UP else page)))

    def _on_help_action(self, action: Action) -> None:
        if action in (Action.UP, Action.DOWN) and self.input.left_y:
            return  # analog scrolling is handled smoothly in tick()
        if action in (Action.UP, Action.DOWN):
            step = self._help_line_h() * (-3 if action == Action.UP else 3)
            self.help_scroll = max(0, min(self._help_max_scroll(), self.help_scroll + step))
        elif action in (Action.PAGE_UP, Action.PAGE_DOWN):
            _, body, _, _, _ = self._help_metrics()
            page = max(self._help_line_h(), body.height - 2 * self._help_line_h())
            self.help_scroll = max(0, min(self._help_max_scroll(), self.help_scroll + (-page if action == Action.PAGE_UP else page)))
        elif action == Action.CONFIRM and self.update_offer:
            self._open_update(self.update_offer)
        elif action == Action.CONFIRM:
            self._summon_caco(not self._caco)  # nothing else to confirm here, and nothing says so
        elif action in (Action.LEFT, Action.RIGHT, Action.PREV_SECTION, Action.NEXT_SECTION):
            self._set_help_tab(1 - self.help_tab)
        elif action in (Action.SEARCH, Action.ISSUES):
            webbrowser.open(REPO_URL)
        elif action == Action.ALT:
            webbrowser.open(DONATE_URL)
        elif action in (Action.BACK, Action.HELP):
            self._close_overlay()

    def _open_help(self, now: float) -> None:
        self.mode = "help"
        self.help_tab = 0
        self.help_scrolls = [0.0, 0.0]
        self.help_scroll = self.help_view = 0.0
        self.info_opened = now
        self._sound("open")

    def _set_help_tab(self, tab: int) -> None:
        """0 is the guide, 1 every release's notes: the screen after an update shows only once."""
        if tab == self.help_tab:
            return
        self.help_scrolls[self.help_tab] = self.help_scroll
        self.help_tab = tab
        self.help_scroll = self.help_view = self.help_scrolls[tab]
        self._sound("move")

    def _close_overlay(self) -> None:
        self.mode = "list"
        self._sound("close")

    def _arm_quit(self, now: float, button: str) -> None:
        if now < self.quit_armed_until:
            self.running = False
        else:
            self.quit_armed_until = now + QUIT_CONFIRM_SECONDS
            self._notify(tr("toast.quit_again", button=button), self.theme.label)
            self._sound("open")

    def _on_info_action(self, action: Action, now: float) -> None:
        page = max(1, self._info_visible_lines() - 2)
        steps = {Action.UP: -3, Action.DOWN: 3, Action.PAGE_UP: -page, Action.PAGE_DOWN: page}
        if action in (Action.UP, Action.DOWN) and self.input.left_y:
            return  # the left stick scrolls analog in tick(); its stepped UP/DOWN would stutter on top
        if action in steps:
            self.info_scroll = max(0.0, min(self._info_max_scroll(), self.info_scroll + steps[action]))
        elif action in (Action.LEFT, Action.RIGHT, Action.PREV_SECTION, Action.NEXT_SECTION):
            step = -1 if action in (Action.LEFT, Action.PREV_SECTION) else 1
            tabs = self._info_tabs()
            self._set_info_tab(tabs[(tabs.index(self.info_tab) + step) % len(tabs)])
        elif action == Action.CONFIRM:
            self.mode = "list"
            self._launch_selected()
        elif action in (Action.BACK, Action.ALT):
            self._close_overlay()

    def _set_info_tab(self, tab: int) -> None:
        if tab == self.info_tab:
            return
        self.info_scrolls[self.info_tab] = self.info_scroll
        self.info_tab = tab
        self._tube_on_at = None
        self.info_scroll = self.info_view = self.info_scrolls[tab]
        self._sound("move")

    # ---------- mouse ----------

    def _mouse_on(self) -> None:
        if not self.mouse_on:
            self.mouse_on = True
            pygame.mouse.set_visible(True)

    def _mouse_off(self) -> None:
        """The pad or keyboard took over: a pointer parked over the art is just clutter."""
        self.mouse_on = False
        self.mouse_travel = 0
        pygame.mouse.set_visible(False)

    def _hit_at(self, pos: tuple[int, int]) -> Hit | None:
        return next((h for h in reversed(self.hits) if h.rect.collidepoint(pos)), None)

    def _update_hot(self) -> None:
        """Find what the pointer is over before the next frame replaces the areas, so what's drawn can light up.
        Done per frame, not per motion: lists scroll and panels open under a pointer that stays put."""
        hit = self._hit_at(self.mouse_pos) if self.mouse_on and self.drag is None and pygame.mouse.get_focused() else None
        self.hot_rect = hit.rect if hit else None
        hand = hit is not None and hit.hand
        if self.mouse_on and hand != self._hand:
            self._hand = hand
            pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_HAND if hand else pygame.SYSTEM_CURSOR_ARROW)

    def _hot(self, *rects: pygame.Rect) -> bool:
        hot = getattr(self, "hot_rect", None)
        return hot is not None and hot in rects

    def _hot_fill(self, rect: pygame.Rect) -> None:
        self.screen.blit(draw.rounded_rect(rect.width, rect.height, 8 * self.s, (255, 255, 255, 16)), rect)

    def _act(self, action: Action) -> Callable[[], None]:
        return lambda: self._on_action(action, time.monotonic())

    def _on_mouse(self, event: pygame.event.Event, now: float) -> None:
        t = event.type
        if self.dpi != 1.0:
            if hasattr(event, "pos"):
                event.pos = (int(event.pos[0] * self.dpi), int(event.pos[1] * self.dpi))
            if hasattr(event, "rel"):
                event.rel = (event.rel[0] * self.dpi, event.rel[1] * self.dpi)
        if hasattr(event, "pos"):
            self.mouse_pos = event.pos
        if t == pygame.MOUSEMOTION:
            if not self.mouse_on:
                # Windows nudges the pointer on focus changes; only a deliberate move brings it back.
                self.mouse_travel += abs(event.rel[0]) + abs(event.rel[1])
                if self.mouse_travel < 12 * self.s:
                    return
                self._mouse_on()
            if self.drag and not event.buttons[0]:
                self.drag = None  # the release happened outside the window or while it lost focus
            if self.drag:
                self._drag_to(event.pos[1])
                return
            hit = self._hit_at(event.pos)
            if hit and hit.hover:
                hit.hover()
        elif t == pygame.MOUSEWHEEL:
            self._mouse_on()
            # SDL already applies OS natural-scrolling direction to event.y; event.flipped only
            # flags that SDL flipped it (for apps wanting raw physical wheel direction).
            notches = -event.y
            if self.blocked or not notches:
                return
            if self.mode == "list" and self.rows:
                self.free_scroll = self._target_scroll() + notches * 3 * self.preset_h
                self.free_scroll = self._target_scroll()  # clamped, so scrolling back from an end responds at once
            elif self.mode == "info":
                self.info_scroll = max(0.0, min(self._info_max_scroll(), self.info_scroll + 3 * notches))
            elif self.mode == "help":
                self.help_scroll = max(0, min(self._help_max_scroll(), self.help_scroll + 3 * self._help_line_h() * notches))
            elif self.mode == "whatsnew":
                self.whats_new_scroll = max(0.0, min(self._whats_new_max_scroll(), self.whats_new_scroll + 3 * self._whats_new_line_h() * notches))
            elif self.mode == "browse" and self.file_browser:
                self._browser_action(Action.UP if notches < 0 else Action.DOWN, wrap=False)
        elif t == pygame.MOUSEBUTTONDOWN:
            self._mouse_on()
            if event.button == pygame.BUTTON_LEFT:
                if hit := self._hit_at(event.pos):
                    hit.click()
            elif event.button in (pygame.BUTTON_RIGHT, pygame.BUTTON_X1):
                self._on_action(Action.BACK, now)
        elif t == pygame.MOUSEBUTTONUP and event.button == pygame.BUTTON_LEFT:
            self.drag = None

    def _scrollbar(self, kind: str, track: pygame.Rect, thumb_h: int, max_scroll: float) -> None:
        self.scrollbars[kind] = (track, thumb_h, max_scroll)
        self.hits.append(Hit(self._bar_area(track), lambda: self._start_drag(kind), hand=False))

    def _bar_area(self, track: pygame.Rect) -> pygame.Rect:
        """The bar is a few pixels wide; give the pointer a fair target, mostly outward so rows keep their clicks."""
        return pygame.Rect(track.x - int(6 * self.s), track.y, track.width + int(22 * self.s), track.height)

    def _bar_lit(self, kind: str, track: pygame.Rect) -> bool:
        return (self.drag is not None and self.drag[0] == kind) or self._hot(self._bar_area(track))

    def _scroll_value(self, kind: str) -> float:
        if kind == "list":
            return self.scroll
        if kind == "browser":
            return float(self.browser_scroll)
        if kind == "whatsnew":
            return getattr(self, "whats_new_view", 0.0)
        return self.help_view if kind == "help" else self.info_view

    def _start_drag(self, kind: str) -> None:
        track, thumb_h, max_scroll = self.scrollbars[kind]
        y = self.mouse_pos[1]
        thumb_y = track.y + (track.height - thumb_h) * min(1.0, self._scroll_value(kind) / max_scroll)
        # On the thumb: keep the grab point. On the track: jump so the thumb centres under the pointer.
        grab = int(y - thumb_y) if thumb_y <= y <= thumb_y + thumb_h else thumb_h // 2
        self.drag = (kind, grab)
        self._drag_to(y)

    def _drag_to(self, y: int) -> None:
        kind, grab = self.drag
        if kind not in self.scrollbars:  # the sheet closed or the list emptied mid-drag
            self.drag = None
            return
        track, thumb_h, max_scroll = self.scrollbars[kind]
        frac = (y - grab - track.y) / max(1, track.height - thumb_h)
        value = max(0.0, min(1.0, frac)) * max_scroll
        if kind == "list":
            self.free_scroll = self.scroll = value
        elif kind == "browser":
            self.browser_scroll = int(round(value))
        elif kind == "help":
            self.help_scroll = self.help_view = value
        elif kind == "whatsnew":
            self.whats_new_scroll = self.whats_new_view = value
        else:
            self.info_scroll = self.info_view = value

    def _click_row(self, row: int) -> None:
        """First click selects (title art and music follow), a click on the selected preset plays it."""
        if self.rows[row].kind == "header":
            if row == self._sel_row():
                self._toggle_section(row)
            else:
                self._select_row(row)
            return
        if row == self._sel_row():
            self._launch_selected()
        else:
            self._select_row(row)

    def _osk_hover(self, r: int, c: int) -> None:
        if self.osk != [r, c]:
            self.osk = [r, c]
            self.osk_moved = time.monotonic()
            self._sound("move")

    def _osk_click(self, r: int, c: int) -> None:
        self.osk = [r, c]
        self._osk_press(OSK_ROWS[r][c])

    def _on_search_action(self, action: Action, now: float) -> None:
        r, c = self.osk
        if not self.input.pad_mode and action in (Action.UP, Action.DOWN, Action.PAGE_UP, Action.PAGE_DOWN):
            step = {Action.UP: -1, Action.DOWN: 1, Action.PAGE_UP: -8, Action.PAGE_DOWN: 8}[action]
            self._move(step, wrap=abs(step) == 1)
            return
        if action in (Action.UP, Action.DOWN, Action.LEFT, Action.RIGHT):
            if action in (Action.UP, Action.DOWN):
                nr = (r + (-1 if action == Action.UP else 1)) % len(OSK_ROWS)
                c = round(c * (len(OSK_ROWS[nr]) - 1) / max(1, len(OSK_ROWS[r]) - 1))
                r = nr
            else:
                c = (c + (-1 if action == Action.LEFT else 1)) % len(OSK_ROWS[r])
            self.osk = [r, min(c, len(OSK_ROWS[r]) - 1)]
            self.osk_moved = now
            self._sound("move")
        elif action == Action.CONFIRM:
            self._osk_press(OSK_ROWS[r][c])
        elif action == Action.PREV_SECTION:
            self._move_caret(-1)
        elif action == Action.NEXT_SECTION:
            self._move_caret(1)
        elif action == Action.SEARCH:
            self._type(" ")
            self._sound("move")
        elif action == Action.DONE:
            self._close_overlay()
        elif action == Action.BACK:
            if not self.input.pad_mode:
                self._set_filter("")  # no on-screen keyboard to put away first
            self._close_overlay()  # on a pad the search stays, and B on the list clears it
        elif action in (Action.ALT, Action.DELETE):
            self._erase()

    def _osk_press(self, key: str) -> None:
        if key == "SPACE":
            self._type(" ")
        elif key == "DELETE":
            self._erase()
        elif key == "CLEAR":
            self._set_filter("")
        elif key == "DONE":
            self._close_overlay()
            return
        else:
            self._type(key.lower())
        self._sound("move")

    def _ctrl_keys(self) -> set[int]:
        held = getattr(self, "_ctrl_held", None)
        if held is None:
            held = self._ctrl_held = set()
            self._ctrl_tap = False
        return held

    def _release_ctrl(self, key: int, *, jump: bool = True) -> None:
        """A bare Ctrl jumps to the last game. Ctrl+Backspace is a chord, so it does not."""
        held = self._ctrl_keys()
        held.discard(key)
        tap = jump and getattr(self, "_ctrl_tap", False) and not held and self.mode == "list" and not self.blocked
        if not held:
            self._ctrl_tap = False
        if not tap:
            return
        self._jump_to_last_played()

    def _on_key(self, event: pygame.event.Event) -> bool:
        """Keyboard-only behaviour that does not map onto pad actions. Returns True if consumed."""
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and event.mod & pygame.KMOD_ALT:
            if not self._alt_enter_held:
                self._alt_enter_held = True
                self._toggle_window()
            return True
        if event.key in (pygame.K_LCTRL, pygame.K_RCTRL):
            held = self._ctrl_keys()
            if not held:
                self._ctrl_tap = self.mode == "list" and not self.blocked
            held.add(event.key)
            return True
        self._ctrl_tap = False
        if event.key == pygame.K_ESCAPE and self.mode == "list" and self.filter and not self.blocked:
            self._set_filter("")  # Escape clears the search before it reaches the menu.
            return True
        if event.key == pygame.K_BACKSPACE and getattr(event, "mod", 0) & pygame.KMOD_CTRL:
            if self.mode in ("list", "search") and not self.blocked:
                self._delete_filter_word()
                return True
        if event.key == pygame.K_BACKSPACE:
            return self.mode not in ("list", "search", "info", "help")
        if self.mode == "search" and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._close_overlay()
            return True
        return False

    def _on_text(self, text: str, now: float) -> None:
        if self.mode not in ("list", "search"):
            return
        if not text.isprintable() or (not self.filter and text.isspace()):
            return
        self._type(text.lower())

    # ---------- launching ----------

    def _park_for_game(self) -> bool:
        """Get this window off the desktop before we block on the game. True when it stays alive, minimized.

        Windows and Linux destroy the window; that actually removes it. On Mac, destroying it and then
        blocking in ``proc.wait()`` never pumps Cocoa, and the last frame — the loading screen — stays there.
        """
        if sys.platform != "darwin" or self.window is None:
            self._close_window()
            return False
        _macos_hide_menu_bar(self.window, False)
        _macos_prepare_miniaturize(self.window)
        try:
            self.window.minimize()
        except pygame.error:
            try:
                self.window.hide()
            except pygame.error:
                self._close_window()
                return False
        self._wait_until_miniaturized()
        self.hidden = True
        return True

    def _wait_until_miniaturized(self) -> None:
        """miniaturize: is animated. Without a pump the window is still on screen when we block."""
        handle = getattr(self.window, "handle", None) or 0
        for _ in range(40):
            pygame.event.pump()
            if not handle or _macos_is_miniaturized(handle):
                return
            time.sleep(0.01)

    def _reopen_after_game(self) -> None:
        pygame.display.init()
        pygame.display.set_caption("CouchDoom")
        self._open_window()
        self.hidden = False  # a fresh window; any minimize event belonged to the old one

    def _unpark_after_game(self) -> None:
        """Bring the minimized Mac window back. Minimize leaves desktop fullscreen, so re-enter it."""
        window = self.window
        if window is None:
            self._reopen_after_game()
            return
        try:
            window.restore()
        except pygame.error:
            self._close_window()
            self._reopen_after_game()
            return
        try:
            window.show()  # a hide() fallback never sets the minimized flag, so restore() would leave it hidden
        except pygame.error:
            pass
        handle = getattr(window, "handle", None) or 0
        for _ in range(20):
            pygame.event.pump()
            if not handle or not _macos_is_miniaturized(handle):
                break
            time.sleep(0.01)
        if not self.windowed:
            # Restore already puts a surviving fullscreen window back over the whole screen.
            # Leaving and re-entering here would flash a normal window on the way back from a game.
            if not _macos_is_borderless(handle):
                try:
                    window.set_windowed()
                    window.set_fullscreen(desktop=True)
                except pygame.error:
                    pass
            _disable_macos_fullscreen_shadow()
            _macos_hide_menu_bar(window, True)
        else:
            self._arm_window_resize()
            _macos_apply_windowed_style(window)
        if getattr(self, "screen", None) is not None:
            self._sync_resized_window()
        self.hidden = False
        # Drop keys that arrived while the game was up. Apply a resize from the restore first.
        for event in pygame.event.get():
            if event.type in (pygame.WINDOWRESIZED, pygame.WINDOWSIZECHANGED,
                              pygame.WINDOWDISPLAYCHANGED, pygame.WINDOWMOVED):
                self._on_window_event(event)
        self.hidden = False
        _force_foreground(getattr(window, "handle", None) or None)

    def _launch_selected(self) -> None:
        if not self.rows:
            return
        preset = self.opts.presets[self.current]
        cmd = self.commands[self.current]
        if not cmd.ok:
            log.write(f"not started: {preset.name}", "\n".join(f"{m} ({m.args['path']})" if "path" in m.args else str(m) for m in cmd.issues))
            self._notify(str(cmd.issues[0]), ERROR)
            self._sound("error")
            return
        if error := prepare(preset):
            self._notify(error, ERROR)
            self._sound("error")
            return
        try:
            for folder in cmd.folders:
                folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._notify(tr("toast.could_not_start", exc=exc), ERROR)
            self._sound("error")
            return
        self._drop_tube()

        self._sound("confirm")
        if self.music:
            self.music.stop(int(LAUNCH_WIPE_SECONDS * 1000))
        self._play_wipe(preset.name)
        self._warm_allowed.clear()
        allow_running(cmd.program)
        try:
            proc = spawn(cmd.argv, cmd.cwd, cmd.env, preset.name, cmd.display())
        except OSError as exc:
            self._warm_allowed.set()
            if self.music:
                self.music.request(None)  # the wipe faded the title track out; let the dwell bring it back
            self._notify(tr("toast.could_not_start", exc=exc), ERROR)
            self._sound("error")
            return
        self.state.record(preset.name)
        self._audio_down()
        self.input.suspend()
        # The engine inherits foreground rights from the spawn above. Keep our loading frame up until it has a
        # window of its own, or a large WAD would show the desktop for as long as it takes to load.
        self._hold_loading(preset.name, proc)
        parked = self._park_for_game()
        code, elapsed = proc.wait()
        if needs_extract_retry(cmd.argv, cmd.env, proc.output, code, elapsed):
            # No FUSE on this system: run the AppImage by unpacking it instead, and say so in the log.
            retry = {**cmd.env, "APPIMAGE_EXTRACT_AND_RUN": "1"}
            try:
                proc = spawn(cmd.argv, cmd.cwd, retry, preset.name + " (retry without FUSE)", cmd.display())
                code, elapsed = proc.wait()
            except OSError:
                pass
        self._warm_allowed.set()
        if not closed_early(code, elapsed):
            self.playtime.record(preset.name, elapsed)

        # The window comes back before audio and pads: both can take a moment, and every one of those
        # milliseconds is desktop showing through after the engine has already torn its own window down.
        if parked:
            self._unpark_after_game()
        else:
            self._reopen_after_game()
        self.hidden = False
        self._audio_up()
        self.input.resume()
        pygame.event.clear()  # drop everything queued while the game was up
        # The replacement window never gets key-ups for keys held across the game: SDL would keep them down,
        # repeating their key-downs forever (and refreshing idle time so attract never starts). Clear only the
        # reset's synthetic key-ups afterwards so real input arriving now isn't lost.
        self._forget_keys_lost_with_the_window()
        pygame.event.clear(pygame.KEYUP)
        self._last_activity = time.monotonic()  # returning from a game is not idle time: start the attract clock fresh
        self.ignore_until = self._last_activity + INPUT_COOLDOWN
        self._back_from_game = True
        self.scroll = self._target_scroll()
        self.bar_y = self.row_y[self._sel_row()]
        if closed_early(code, elapsed):
            why = last_line(proc.output)
            if why:
                why_low = why.lower()
                # Keep it short for the toast; full output is in couch-doom.log
                if why_low.startswith("[mvk-") or "vkinstance" in why_low or "destroying" in why_low and "vulkan" in why_low:
                    self._notify(tr("toast.closed_log", name=preset.name, code=code), ERROR)
                else:
                    if len(why) > 60:
                        why = why[:57] + "..."
                    self._notify(tr("toast.closed_why", name=preset.name, code=code, why=why), ERROR)
            else:
                self._notify(tr("toast.closed_log", name=preset.name, code=code), ERROR)
        else:
            self._notify(tr("toast.back_from", name=preset.name), MUTED)

    def _melt_cancelled(self) -> bool:
        """Check for skip/cancel input during a screen-melt without blocking or dropping QUIT events."""
        cancel_keys = (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
        for event in pygame.event.get((pygame.QUIT, pygame.KEYDOWN, pygame.JOYBUTTONDOWN, pygame.CONTROLLERBUTTONDOWN)):
            if event.type == pygame.QUIT:
                pygame.event.post(event)
                return True
            if event.type == pygame.KEYDOWN and event.key in cancel_keys:
                return True
            if event.type in (pygame.JOYBUTTONDOWN, pygame.CONTROLLERBUTTONDOWN):
                return True
        return False

    def _play_wipe(self, name: str) -> None:
        """Authentic 160-column Doom f_wipe.c screen-melt from the list into the loading screen.
        Waits for slow HD art while gently shading the list, then melts straight into the loading screen."""
        clock = pygame.time.Clock()
        start = time.monotonic()
        poll = self._start_loading_backdrop()
        self._draw(start)
        ui_shot = self.screen.copy()
        melt = DoomMelt(self.w, self.h)
        melt_src = ui_shot
        final = None
        melt_at = dim = 0.0
        cancelled = False
        pygame.key.set_repeat()  # Enter still held from choosing the game must not repeat into a skip
        while True:
            now = time.monotonic()
            pygame.event.pump()
            if self._melt_cancelled():
                cancelled = True
            if final is None and ((ready := poll()) is not None or now - start >= LAUNCH_ART_WAIT_SECONDS or cancelled):
                backdrop = ready[0] if ready is not None else self._plain_backdrop()
                final = self._loading_screen(name, backdrop)[0]
                melt_at = now
                if dim > 0.0:
                    melt_src = ui_shot.copy()
                    k = 255 - int(215 * dim)
                    melt_src.fill((k, k, k), special_flags=pygame.BLEND_MULT)
            if cancelled and final is not None:
                break
            if final is None:
                dim = max(dim, 0.6 * _smoothstep((now - start) / max(1e-4, LAUNCH_WIPE_SECONDS)))
                self.screen.blit(ui_shot, (0, 0))
                k = 255 - int(215 * dim)
                self.screen.fill((k, k, k), special_flags=pygame.BLEND_MULT)
            else:
                progress = (now - melt_at) / max(1e-4, LAUNCH_WIPE_SECONDS)
                if melt.render(self.screen, melt_src, final, progress):
                    break
            self._flip()
            clock.tick(self._frame_cap())
        pygame.key.set_repeat(*keyboard_repeat_timing())
        self.screen.blit(final, (0, 0))
        self._flip()

    def _hold_loading(self, name: str, launched: log.Launched) -> None:
        """Keep the LOADING screen up until the engine has a window, so a big WAD does not show the desktop.

        Windows, X11/XWayland and macOS. A native-Wayland game cannot be seen, so covering stops once the engine
        is known to be using Wayland; a pure Wayland session without XWayland releases the display immediately.
        """
        if not handover.available():
            return
        # Our own window is not the game's: the cover must ignore it. Handle is 0 on Wayland, which reads as None.
        own = (self.window.handle or None) if self.window is not None else None
        started = time.monotonic()

        def ready() -> bool:
            if handover.engine_uses_wayland(launched.proc.pid):
                return True  # native Wayland hides other apps' windows: stop covering and let the compositor show it
            return handover.engine_window_visible(launched.proc.pid, own)

        def frame() -> None:
            pygame.event.pump()  # keep Windows from calling the window unresponsive during a long load
            self._draw_loading(name, time.monotonic() - started)

        # The screen only changes when the dots tick, so it is painted a few dozen times a second rather than every
        # vblank: the engine loading behind it gets that CPU and GPU time.
        hz = max(1, min(self.refresh_hz, LOADING_FPS))
        # The cover is a duration. A faster display paints more frames in that same span, it does not lift sooner.
        reason = handover.hold(launched.proc.poll, ready, frame, HANDOVER_TIMEOUT_SECONDS,
                               grace_frames=max(1, math.ceil(HANDOVER_GRACE_SECONDS * hz)),
                               frame_seconds=1 / hz)
        if reason == "timeout":
            log.write("handover timeout", f"{name}: no engine window after {HANDOVER_TIMEOUT_SECONDS:.0f} seconds")

    def _loading_backdrop(self, index: int, bg: pygame.Surface) -> tuple[pygame.Surface, tuple | None]:
        """The game's title art across the whole window, dissolving into the theme at the bottom, and the art's
        (width, height, aspect) for the launch transition (None without art). No text, so it can be built off
        the main thread while the transition starts: HD art takes tens of milliseconds."""
        size = (self.w, self.h)
        surf = bg.copy()
        try:
            art = _load_extras(self.opts.presets[index])[0]
        except Exception:
            art = None
        decoded = self._art_image(art) if art is not None else None
        if decoded is None:
            return surf, None
        img, aspect = decoded
        w, h = img.get_size()
        scale, at = self._window_cover(w, h, aspect)
        cover = (math.ceil(w * scale), math.ceil(h * aspect * scale))
        scaled = pygame.transform.scale(img, cover) if w <= 640 else pygame.transform.smoothscale(img, cover)
        surf.blit(scaled, at)

        def scrim(u: float, v: float) -> float:
            return max(0.15, 0.97 * _smoothstep((v - 0.36) / 0.48), 0.55 * (1 - _smoothstep(u / 0.6)) * _smoothstep((v - 0.25) / 0.5))

        surf.blit(self._bg_overlay(bg, pygame.Rect((0, 0), size), self._alpha_mask(size, scrim)), (0, 0))
        return surf, (w, h, aspect)

    def _plain_backdrop(self) -> pygame.Surface:
        return self._layers_for(self.theme)["bg"][0].copy()

    def _start_loading_backdrop(self) -> Callable[[], tuple[pygame.Surface, tuple | None, pygame.Surface | None] | None]:
        """Build the backdrop on a thread; the returned poll gives it, the art's dimensions and a copy feathered
        at the left and bottom for the launch zoom (both None without art), or None until they're ready."""
        bg = self._layers_for(self.theme)["bg"][0]
        index = self.current
        done: list[tuple[pygame.Surface, tuple | None, pygame.Surface | None]] = []

        def work() -> None:
            try:
                surf, dims = self._loading_backdrop(index, bg)
                soft = None
                if dims is not None:
                    soft = surf.convert_alpha()
                    feather = self._alpha_mask(soft.get_size(), lambda u, v: _smoothstep(u / 0.12) * _smoothstep((1 - v) / 0.15))
                    soft.blit(feather, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                done.append((surf, dims, soft))
            except Exception:
                done.append((bg.copy(), None, None))

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        return lambda: done[0] if done else None

    def _loading_screen(self, name: str, backdrop: pygame.Surface | None = None) -> tuple[pygame.Surface, tuple[int, int]]:
        """The backdrop with the game's name over it, plus where the ticking dots go. Built once per launch:
        the handover redraws it every frame."""
        key = (self.current, name, self.w, self.h, self.theme.key)
        if self._loading_cache and self._loading_cache[0] == key:
            return self._loading_cache[1]
        s, m = self.s, self.margin
        surf = backdrop if backdrop is not None else self._loading_backdrop(self.current, self._layers_for(self.theme)["bg"][0])[0]
        room = self.w - 2 * m
        for pt in range(96, 39, -8):
            font = self._font(pt, bold=True)
            if font.size(name)[0] <= room:
                break
        title = self._shadowed(name, font, TEXT)
        word = self._tracked(tr("loading.label"), 22, self.theme.label, tracking=0.22)
        title_y = self.h - int(m * 1.4) - title.get_height()
        word_y = title_y - word.get_height() + int(4 * s)
        pygame.draw.rect(surf, self.theme.accent, (m, word_y - int(24 * s), int(56 * s), max(2, int(3 * s))))
        surf.blit(word, (m, word_y))
        surf.blit(title, (m - int(4 * s), title_y))
        result = surf, (m + word.get_width() + int(4 * s), word_y)
        self._loading_cache = (key, result)
        return result

    def _draw_loading(self, name: str, elapsed: float) -> None:
        """The wipe's end frame, kept alive with a ticking ellipsis while the engine starts."""
        surf, dots_at = self._loading_screen(name)
        self.screen.blit(surf, (0, 0))
        dots = "." * (int(elapsed * 2) % 4)
        if dots:
            self.screen.blit(self._tracked(dots, 22, self.theme.label, tracking=0.22), dots_at)
        self._flip()

    # ---------- text helpers ----------

    def _text(self, text: str, font: pygame.font.Font, color) -> pygame.Surface:
        key = (text, id(font), tuple(color))
        surf = self._text_cache.get(key)
        if surf is None:
            if len(self._text_cache) > 3000:
                self._text_cache.clear()
            surf = font.render(text, True, color)
            self._text_cache[key] = surf
        return surf

    def _star(self, color) -> pygame.Surface:
        key = ("star", tuple(color), self.s)
        surf = self._text_cache.get(key)
        if surf is None:
            d = max(8, int(18 * self.s))

            def p(big: pygame.Surface, k: int) -> None:
                c, r_out = d * k / 2, d * k / 2
                pts = [
                    (c + (r_out if j % 2 == 0 else r_out * 0.42) * math.sin(j * math.pi / 5),
                     c - (r_out if j % 2 == 0 else r_out * 0.42) * math.cos(j * math.pi / 5) + r_out * 0.08)
                    for j in range(10)
                ]
                pygame.draw.polygon(big, color, pts)

            surf = self._text_cache[key] = draw.paint(d, d, p)
        return surf

    def _browser_icon(self, kind: str, color) -> pygame.Surface:
        """Line icon for a browser row: "folder", "drive", "file", or "launcher" (a solid file)."""
        key = ("icon", kind, tuple(color), self.s)
        surf = self._text_cache.get(key)
        if surf is None:
            d = max(10, int(22 * self.s))
            stroke = max(1.0, 1.7 * self.s)

            def p(big: pygame.Surface, k: int) -> None:
                def pts(*uv: tuple[float, float]) -> list[tuple[float, float]]:
                    return [(u * d * k, v * d * k) for u, v in uv]
                w = max(1, int(stroke * k))
                if kind == "folder":
                    pygame.draw.lines(big, color, True, pts((.06, .86), (.06, .16), (.38, .16), (.48, .3), (.94, .3), (.94, .86)), w)
                elif kind == "drive":
                    draw.rr_on(big, pygame.Rect(*(int(c * d * k) for c in (.04, .28, .92, .5))), color, (3 * k,) * 4)
                    draw.rr_on(big, pygame.Rect(*(int(c * d * k) + w for c in (.04, .28)), *(int(c * d * k) - 2 * w for c in (.92, .5))),
                               (0, 0, 0, 0), (2 * k,) * 4)
                    pygame.draw.circle(big, color, (int(.76 * d * k), int(.53 * d * k)), max(1, int(.07 * d * k)))
                else:
                    page = pts((.2, .06), (.6, .06), (.82, .28), (.82, .94), (.2, .94))
                    if kind == "launcher":
                        pygame.draw.polygon(big, color, page)
                    else:
                        pygame.draw.lines(big, color, True, page, w)
                        pygame.draw.lines(big, color, False, pts((.6, .06), (.6, .28), (.82, .28)), w)

            surf = self._text_cache[key] = draw.paint(d, d, p)
        return surf

    def _tracked(self, text: str, size: float, color, bold: bool = True, tracking: float = 0.11) -> pygame.Surface:
        """Uppercase label with letter spacing."""
        key = ("trk", text, size, tuple(color), bold, tracking, self.s)
        surf = self._text_cache.get(key)
        if surf is None:
            font = self._font(size, bold=bold)
            if needs_complex_shaping(text):
                # Arabic joining and CJK/Thai runs can't be split into spaced single glyphs.
                surf = self._text_cache[key] = font.render(text.upper(), True, color)
                return surf
            chars = [font.render(ch, True, color) for ch in text.upper()]
            gap = size * self.s * tracking
            width = int(sum(c.get_width() for c in chars) + gap * max(0, len(chars) - 1)) + 1
            surf = pygame.Surface((max(1, width), font.get_height()), pygame.SRCALPHA)
            x = 0.0
            for c in chars:
                surf.blit(c, (int(x), 0))
                x += c.get_width() + gap
            self._text_cache[key] = surf
        return surf

    def _text_top(self, font: pygame.font.Font, cy: float) -> int:
        """Top y that puts the middle of the cap height on cy; the line box adds descender space below."""
        cap = font.metrics("H")[0][3]
        return math.floor(cy - font.get_ascent() + cap / 2 + 0.5)  # round() sends halves to the even pixel, so equal rows would alternate

    def _two_lines(self, rect: pygame.Rect, name_font: pygame.font.Font, sub_font: pygame.font.Font) -> tuple[float, float]:
        """Cap-height centres, for `_text_top`, of a name and the line under it, centred in `rect` as one block."""
        name_cap, sub_cap = (font.metrics("H")[0][3] for font in (name_font, sub_font))
        gap = 20 * self.s  # name's baseline to the top of the second line
        top = rect.centery - (name_cap + gap + sub_cap) / 2
        return top + name_cap / 2, top + name_cap + gap + sub_cap / 2

    def _shadowed(self, text: str, font: pygame.font.Font, color) -> pygame.Surface:
        key = ("shd", text, id(font), tuple(color))
        surf = self._text_cache.get(key)
        if surf is None:
            fg = font.render(text, True, color)
            sh = font.render(text, True, (0, 0, 0))
            sh.set_alpha(150)
            # In step with the letters: a title's shadow under small, thin text reads as a second copy of it.
            off = max(1, min(int(3 * self.s), font.get_height() // 20))
            surf = pygame.Surface((fg.get_width() + off, fg.get_height() + off), pygame.SRCALPHA)
            surf.blit(sh, (off, off))
            surf.blit(fg, (0, 0))
            self._text_cache[key] = surf
        return surf

    @staticmethod
    @lru_cache(maxsize=512)
    def _fit(text: str, font: pygame.font.Font, max_w: int) -> str:
        width = font.size(text)[0]
        if width <= max_w:
            return text
        length = min(len(text), max(0, int(len(text) * max_w / width)))
        while length:
            candidate = text[:length].rstrip() + "…"
            candidate_width = font.size(candidate)[0]
            if candidate_width <= max_w:
                return candidate
            shorter = int(length * max_w / candidate_width)
            length = min(length - 1, shorter)
        return "…"

    @staticmethod
    @lru_cache(maxsize=64)
    def _fit_start(text: str, font: pygame.font.Font, max_w: int) -> str:
        """Like _fit, but drops the start: a path's last folders are the ones that say where you are."""
        if font.size(text)[0] <= max_w:
            return text
        for start in range(1, len(text)):
            candidate = "…" + text[start:]
            if font.size(candidate)[0] <= max_w:
                return candidate
        return "…"

    @staticmethod
    @lru_cache(maxsize=512)
    def _wrap(text: str, font: pygame.font.Font, max_w: int, max_lines: int | None = None) -> tuple[str, ...]:
        # A tuple, because lru_cache hands every caller the same object.
        # max_lines cuts the rest off with an ellipsis. None keeps the whole text.
        lines, line = [], ""
        for word in text.split():
            trial = f"{line} {word}".strip()
            if font.size(trial)[0] <= max_w:
                line = trial
                continue
            if broken := break_spaceless(line, word, lambda part: font.size(part)[0] <= max_w):
                lines += broken[:-1]
                line = broken[-1]
                if max_lines is not None and len(lines) >= max_lines:
                    lines = lines[:max_lines]
                    lines[-1] = App._fit(lines[-1] + " …", font, max_w)
                    return tuple(lines)
                continue
            if line:
                lines.append(line)
                if max_lines is not None and len(lines) == max_lines:
                    lines[-1] = App._fit(lines[-1] + " …", font, max_w)
                    return tuple(lines)
                line = ""
            if font.size(word)[0] <= max_w:
                line = word
                continue
            if any(is_cjk(ch) for ch in word):
                # A Korean word wider than the line: wrap between characters.
                for ch in word:
                    if line and font.size(line + ch)[0] > max_w:
                        lines.append(line)
                        if max_lines is not None and len(lines) == max_lines:
                            lines[-1] = App._fit(lines[-1] + " …", font, max_w)
                            return tuple(lines)
                        line = ch
                    else:
                        line += ch
            else:
                line = word
        if line:
            lines.append(line)
        if max_lines is not None and len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = App._fit(lines[-1] + " …", font, max_w)
        return tuple(lines)

    def _wrap_items(self, items: list[str], font: pygame.font.Font, max_w: int, max_lines: int) -> list[str]:
        """Join items with separators across lines; the last line reports what didn't fit."""
        sep = "   ·   "
        lines: list[str] = []
        line = ""
        for i, item in enumerate(items):
            trial = f"{line}{sep}{item}" if line else item
            if font.size(trial)[0] <= max_w:
                line = trial
                continue
            if len(lines) + 1 == max_lines:
                rest = len(items) - i
                more = sep + tr("tag.n_more", count=rest)
                while line and font.size(line + more)[0] > max_w:
                    line = line.rsplit(sep, 1)[0] if sep in line else ""
                    rest += 1
                    more = sep + tr("tag.n_more", count=rest)
                lines.append(line + more if line else tr("tag.n_more", count=rest))
                return lines
            lines.append(line)
            line = self._fit(item, font, max_w)
        if line:
            lines.append(line)
        return lines

    # ---------- drawing ----------

    def _draw(self, now: float) -> None:
        if self._attract_active and now - self._attract_started >= ATTRACT_FADE_SECONDS:
            # The attract screen is fully opaque; skip painting the hidden list/detail behind it so the
            # frame has headroom at high refresh rates.
            self.hits = []
            self.scrollbars = {}
            self.hot_rect = None
            self._draw_attract(now)
            self._track_song(now)
            self._draw_song_card(now)
            self._draw_fps()
            return
        self._update_hot()
        self.hits = []
        self.scrollbars = {}
        self.glyphs.family = self.input.family
        self._update_theme(now)
        self._blit_layer("bg")
        if not self.blocked:
            self._draw_art(now)
        self._draw_header(now)
        if self.blocked:
            self._draw_notice()
        else:
            self._draw_list(now)
            self._draw_detail(now)
        self._draw_footer()
        self._track_song(now)
        self._draw_song_line(now)
        if self.mode != "info":
            self._prepare_tube(now)
        if self.mode == "search":
            if self.input.pad_mode:  # on a keyboard the header's filter field is all typing needs
                self._draw_osk(now)
        elif self.mode == "menu":
            self._draw_menu(now)
        elif self.mode == "info":
            self._draw_info(now)
        elif self.mode == "help":
            self._draw_help(now)
        elif self.mode == "launcher":
            self._draw_picker(now)
        elif self.mode == "browse":
            self._draw_browser(now)
        elif self.mode == "update":
            self._draw_update(now)
        elif self.mode == "whatsnew":
            self._draw_whats_new(now)
        self._draw_toast(now)
        if self._attract_active or self._attract_fade_out is not None:
            self._draw_attract(now)
            self._draw_song_card(now)
        self._draw_fps()

    def _draw_fps(self) -> None:
        """Presents per second, and the Hz the loop is capped at. Top-right, only for COUCHDOOM_SHOW_FPS=1."""
        clock = self._fps_clock
        if clock is None:
            return
        fps = clock.get_fps()
        path = "gpu" if isinstance(self.screen, canvas.Canvas) else "software"
        text = f"{'—' if fps <= 0 else round(fps):>3} fps · {self._fps_hz} Hz · {path}"
        surf = self._text(text, self._font(18, mono=True), TEXT)
        pad = max(6, int(8 * self.s))
        box = surf.get_rect(topright=(self.w - pad, pad))
        self.screen.fill((0, 0, 0), box.inflate(pad, pad // 2))
        self.screen.blit(surf, box)

    def _note_fps_target(self, rate: int) -> None:
        if self._fps_clock is None or rate == self._fps_hz:
            return
        self._fps_hz = rate
        log.write("fps", f"aiming at {rate} Hz")

    def _draw_header(self, now: float) -> None:
        s, m = self.s, self.margin
        brand_font = self._font(88, brand=True)
        brand_couch = self._shadowed("Couch", brand_font, TEXT)  # brand stays English
        brand_doom = self._shadowed("Doom", brand_font, self.theme.accent)
        couch_w = brand_font.size("Couch")[0]
        brand_w = couch_w + brand_doom.get_width()
        brand_pos = (m - int(4 * s), m - int(18 * s))
        self.screen.blit(brand_couch, brand_pos)
        self.screen.blit(brand_doom, (brand_pos[0] + couch_w, brand_pos[1]))
        ver = self._tracked(f"v{__version__}", 18, MUTED, tracking=0.12)
        baseline = brand_pos[1] + brand_font.get_ascent()
        self.screen.blit(ver, (brand_pos[0] + brand_w + int(10 * s), baseline - self._font(18, bold=True).get_ascent()))
        tag_y = baseline + int(24 * s)
        tag_text = tr("header.from_launcher", launcher=self.opts.launcher) if self.opts.launcher else tr("header.couch_launcher")
        tag = self._tracked(tag_text, 18, self.theme.accent, tracking=0.22)
        tag_pos = (m, tag_y - tag.get_height() // 2)
        if self.launchers and self.mode == "list":
            area = tag.get_rect(topleft=tag_pos).inflate(int(24 * s), int(20 * s))
            if self._hot(area):
                tag = self._tracked(tag_text, 18, TEXT, tracking=0.22)
            self.hits.append(Hit(area, self._open_picker))
        self.screen.blit(tag, tag_pos)

        if self.blocked:
            return
        total = len(self.opts.presets)
        count = tr("picker.n_presets", count=total) if total == 1 else tr("picker.n_presets_plural", count=total)
        # Leading space and one tracking gap: the count reads as the same line, not a second label.
        self.screen.blit(self._tracked(f" · {count}", 18, MUTED, tracking=0.22),
                         (tag_pos[0] + tag.get_width() + round(18 * s * 0.22), tag_pos[1]))
        if status := self._warm_status(now):
            surf = self._text(status, self._font(18), MUTED)
            self.screen.blit(surf, (self.list_rect.right - surf.get_width(), tag_pos[1]))
        if self.filter or self.mode == "search":
            fy = self.list_rect.top - int(64 * s)
            lab = self._tracked(tr("header.filter"), 17, self.theme.label, tracking=0.22)
            self.screen.blit(lab, (m, fy + int(12 * s)))
            caret = "|" if int(time.monotonic() * 2) % 2 == 0 else ""
            value_font = self._font(32)
            value = self._text((self.filter + caret) or " ", value_font, TEXT)
            self.screen.blit(value, (m + lab.get_width() + int(20 * s), fy))
            # Each matching game once: Favorites and Recently Played repeat games listed in their own section.
            shown = getattr(self, "_shown_count", None)
            if shown is None:
                shown = sum(1 for r in self.rows if r.kind == "preset" and not r.fav)
            count_font = self._font(22)
            count = self._text(tr("header.n_matching", shown=shown, total=len(self.opts.presets)), count_font, MUTED)
            cy = fy + value_font.get_ascent() - value_font.metrics("H")[0][3] / 2
            self.screen.blit(count, (self.list_rect.right - count.get_width(), self._text_top(count_font, cy)))

    def _draw_notice(self) -> None:
        """Stands in for list and details when there's nothing to pick: say what's wrong and how to fix it."""
        s, m = self.s, self.margin
        pick = "L3" if self.input.pad_mode else "F4"
        if self.problem:
            title, detail, paths = self.problem.title, self.problem.detail, self.problem.tried
            if self.problem.hint:
                hint = self.problem.hint.format(pick=pick)
            elif len(paths) > 1:
                hint = tr("empty.multi_hint", pick=pick)
            else:
                who = self.problem.launcher or tr("empty.the_launcher")
                hint = tr("empty.single_hint", who=who)
        else:
            # Cap form is nominative (detail); _in is for "in {who}" so German can use dem Launcher.
            named = self.opts.launcher
            who = named or tr("empty.the_launcher_cap")
            who_in = named or tr("empty.the_launcher_in")
            title, detail, paths = tr("empty.no_presets_title"), tr("empty.no_presets_detail", who=who), [self.opts.path]
            hint = tr("empty.no_presets_hint", who=who_in)
        width = self.w - 2 * m
        y = self.list_rect.top
        sofa = self._sofa(int(560 * s)) if width > 1400 * s else None  # an empty couch, unless the window is too narrow
        floor = self.h - self.footer_h - int(44 * s)
        if sofa:
            self.screen.blit(sofa, sofa.get_rect(bottomright=(self.w - m, floor)))
        for line in self._wrap(title, self._font(56, bold=True), width, 2):
            surf = self._shadowed(line, self._font(56, bold=True), TEXT)
            self.screen.blit(surf, (m, y))
            y += surf.get_height() - int(8 * s)
        y += int(26 * s)
        beside = width - sofa.get_width() - int(60 * s) if sofa else width
        for line in self._wrap(detail, self._font(27), width, 3):
            self.screen.blit(self._text(line, self._font(27), MUTED), (m, y))
            y += int(38 * s)
        y += int(10 * s)
        mono = self._font(22, mono=True)
        for p in paths:
            room = width if not sofa or y + int(34 * s) < floor - sofa.get_height() else beside
            self.screen.blit(self._text(self._fit(str(p), mono, room), mono, TEXT), (m + int(4 * s), y))
            y += int(34 * s)
        y += int(26 * s)
        canvas.rect(self.screen, self.theme.accent, (m, y, int(56 * s), max(2, int(3 * s))))
        y += int(22 * s)
        for line in self._wrap(hint, self._font(25), min(beside, int(1100 * s)), 3):
            self.screen.blit(self._text(line, self._font(25), (206, 194, 178)), (m, y))
            y += int(36 * s)

    def _draw_list(self, now: float) -> None:
        lr, s = self.list_rect, self.s
        if not self.rows:
            msg = self._text(tr("empty.filter"), self._font(32), MUTED)
            self.screen.blit(msg, (lr.x, lr.y + int(20 * s)))
            if self._caco and self.filter.casefold() == easter_eggs.CACODEMON and (sofa := self._sofa(int(380 * s))):
                self._blit_sofa(sofa, sofa.get_rect(topleft=(lr.x, lr.y + int(90 * s))), now)
            return

        prev_clip = self.screen.get_clip()
        self.screen.set_clip(pygame.Rect(lr.x - int(28 * s), lr.y, self.list_edge - lr.x + int(28 * s), lr.height))
        bar_x = lr.x - int(28 * s)
        bar_top = lr.y + int(self.bar_y - self.scroll)
        pulse = 0.82 + 0.18 * math.sin(now * 3.2)
        stripe = tuple(int(c * pulse) for c in self.theme.accent)
        sel = self._sel_row()
        sel_row = self.rows[sel]
        # A heading's selection is the same bar as a game's, filling the bottom of its taller row.
        band_h = self.preset_h
        band_y = bar_top + self.header_h - band_h if sel_row.kind == "header" else bar_top
        glow = pygame.Rect(0, 0, self.bar_surface.get_width(), band_h)
        self.screen.blit(self.bar_surface, (bar_x, band_y), glow)

        name_font = self._font(33)
        sel_font = self._font(33, bold=True)
        # Only the rows near the view: a big library is thousands of rows, and this runs every frame.
        top = int(self.scroll)
        first = max(0, bisect.bisect_left(self.row_y, top - max(self.header_h, self.preset_h)))
        last = bisect.bisect_right(self.row_y, top + lr.height)
        # Past the tags that end at the list's right edge, short of the scrollbar.
        hot_right = self.list_edge - self.scroll_w - int(12 * s) - max(2, int(4 * s))
        for i in range(first, last):
            row = self.rows[i]
            y = lr.y + self.row_y[i] - int(self.scroll)
            h = self.header_h if row.kind == "header" else self.preset_h
            if y + h < lr.y or y > lr.bottom:
                continue
            if row.kind == "preset":
                area = pygame.Rect(bar_x, y, self.list_edge - self.scroll_w - bar_x, h).clip(lr.x - int(28 * s), lr.y, self.w, lr.height)
                self.hits.append(Hit(area, lambda i=i: self._click_row(i)))
                hot = self._hot(area)
                if hot:
                    # Full height: the clip trims it at the edges.
                    self._hot_fill(pygame.Rect(area.x, y, hot_right - area.x, h))
            if row.kind == "header":
                area = pygame.Rect(lr.x - int(28 * s), y, lr.width - self.scroll_w + int(28 * s), h).clip(lr.x - int(28 * s), lr.y, self.w, lr.height)
                self.hits.append(Hit(area, lambda i=i: self._click_row(i)))
                marker_rect = pygame.Rect(lr.x - int(20 * s), y, int(20 * s), h)
                hot = self._hot(area, marker_rect)
                if hot:
                    self._hot_fill(pygame.Rect(area.x, y + h - self.preset_h, hot_right - area.x, self.preset_h))
                selected = i == sel
                cy = y + h - self.preset_h / 2
                t = self._tracked(row.text, 18, TEXT if selected or hot else self.theme.label, tracking=0.16)
                ty = self._text_top(self._font(18, bold=True), cy)
                self.screen.blit(t, (lr.x, ty))
                if row.collapsed:  # an open group shows its games; on a closed one the count says what is inside
                    cnt_font = self._font(22)
                    cnt = self._text(str(row.count), cnt_font, TEXT if selected or hot else MUTED)
                    self.screen.blit(cnt, (lr.right - cnt.get_width(), self._text_top(cnt_font, cy)))
                marker_size = max(4, int(4 * s))
                marker_x = lr.x - int(12 * s)
                marker_y = int(cy)
                self.hits.append(Hit(marker_rect, lambda i=i: self._toggle_section(i)))
                marker_color = TEXT if hot else self.theme.accent if selected else self.theme.label
                if row.collapsed:
                    points = [(marker_x - marker_size // 2, marker_y - marker_size),
                              (marker_x + marker_size // 2, marker_y),
                              (marker_x - marker_size // 2, marker_y + marker_size)]
                else:
                    points = [(marker_x - marker_size, marker_y - marker_size // 2),
                              (marker_x, marker_y + marker_size // 2),
                              (marker_x + marker_size, marker_y - marker_size // 2)]
                canvas.lines(self.screen, marker_color, False, points, max(1, int(1.5 * s)))
                continue

            selected = i == sel
            ok = self.commands[row.preset].ok
            color = TEXT if selected or hot and ok else MUTED if ok or hot else DIM
            right_pad = 0
            if row.text == self.state.last_played:
                tag = self._tracked(tr("tag.last"), 18, self.theme.label if selected else MUTED, tracking=0.15)
                self.screen.blit(tag, (lr.right - tag.get_width(), self._text_top(self._font(18, bold=True), y + h / 2)))
                right_pad = tag.get_width() + int(16 * s)
            if not ok:
                warn = self._tracked(tr("tag.missing"), 18, ERROR, tracking=0.15)
                self.screen.blit(warn, (lr.right - right_pad - warn.get_width(), self._text_top(self._font(18, bold=True), y + h / 2)))
                right_pad += warn.get_width() + int(16 * s)
            font = sel_font if selected else name_font
            starred = not row.fav and row.text in self.state.favorites
            star = self._star(self.theme.label if selected else DIM) if starred else None
            star_w = star.get_width() + int(12 * s) if star else 0
            label = self._fit(row.text, font, lr.width - int(30 * s) - right_pad - star_w)
            t = self._text(label, font, color)
            tx = lr.x + int(10 * s)
            self.screen.blit(t, (tx, self._text_top(font, y + h / 2)))
            if star:
                self.screen.blit(star, (tx + t.get_width() + int(12 * s), int(y + (h - star.get_height()) / 2)))

        canvas.rect(self.screen, stripe, (bar_x, band_y, int(6 * s), band_h))
        self.screen.set_clip(prev_clip)
        if self.scroll > 1:
            self._blit_layer("top")
        max_scroll = self.content_h - lr.height
        if self.scroll < max_scroll - 1:
            self._blit_layer("bottom")

        if max_scroll > 0:
            tw = self.scroll_w
            track_x = self.list_edge - tw - int(12 * s)
            thumb_h = max(int(48 * s), int(lr.height * lr.height / self.content_h))
            thumb_y = lr.y + int((lr.height - thumb_h) * (self.scroll / max_scroll))
            grabbed = self._bar_lit("list", pygame.Rect(track_x, lr.y, tw, lr.height))
            if abs(self.scroll - self.thumb_scroll) > 0.5 or grabbed:
                self.thumb_scroll, self.thumb_moved = self.scroll, now
            # Quiet at rest, lit while the list moves. Alpha in steps so the cached surfaces stay few.
            lit = 1.0 - _ease_out(max(0.0, now - self.thumb_moved - 0.6) / 0.4)
            alpha = 95 + 32 * round(lit * 5)
            self.screen.blit(draw.rounded_rect(tw, lr.height, tw / 2, (255, 255, 255, 14)), (track_x, lr.y))
            self.screen.blit(draw.rounded_rect(tw, thumb_h, tw / 2, TEXT if grabbed else (*MUTED, alpha)), (track_x, thumb_y))
            self._scrollbar("list", pygame.Rect(track_x, lr.y, tw, lr.height), thumb_h, max_scroll)

    def _draw_detail(self, now: float) -> None:
        if not self.rows:
            return
        selected = self._sel_row()
        if self.rows[selected].kind == "header":
            self._draw_category_detail(now, self.rows[selected])
            return
        preset = self.opts.presets[self.current]
        cmd = self.commands[self.current]
        engine = self.opts.engine_for(preset)
        readme = self.readmes.get(self.current)
        logo = self.logos.get(self.current)
        show_title = not logo and self._should_show_title_text(self.current)
        # The list's group header beside it already names the section, unless it's Favorites or Recently played.
        header = next((self.rows[i] for i in range(selected, -1, -1) if self.rows[i].kind == "header"), None)
        show_section = header is None or header.group_id in (FAVORITES_ID, RECENT_ID)
        store = getattr(self, "playtime", None)
        stats = playtime.summary(store.get(preset.name)) if store is not None else ""
        panel = self._cached_detail_panel(
            (preset, cmd, engine, readme, logo),
            (show_title, show_section, self.theme.label, self.detail_rect.size, self.s, current_language(), stats),
            lambda: self._build_detail_panel(preset, cmd, engine, readme, logo, show_title, show_section, stats),
        )
        self._blit_detail_panel(now, panel)

    def _cached_detail_panel(self, objects: tuple, values: tuple, build: Callable[[], pygame.Surface]) -> pygame.Surface:
        """The composed detail panel, rebuilt only when what it shows changes. Objects match by
        identity (a reload replaces them wholesale); holding them keeps their ids from being reused."""
        cached = self._detail_panel
        if cached is None or cached[1] != values or any(a is not b for a, b in zip(cached[0], objects, strict=True)):
            cached = self._detail_panel = (objects, values, build())
        return cached[2]

    def _blit_detail_panel(self, now: float, panel: pygame.Surface) -> None:
        """`panel` may be the inked part of a full-size panel (a subsurface); its offset puts it back in place."""
        dr, s = self.detail_rect, self.s
        t = _ease_out((now - self.detail_changed) / ART_FADE_SECONDS)
        ox, oy = panel.get_offset()
        panel.set_alpha(int(255 * t))
        self.screen.blit(panel, (dr.x + ox + int(32 * s * (1 - t)), dr.y + oy))

    def _build_detail_panel(self, preset: Preset, cmd, engine, readme, logo: pygame.Surface | None, show_title: bool,
                            show_section: bool = False, stats: str = "") -> pygame.Surface:
        dr, s = self.detail_rect, self.s
        w = dr.width
        blocks: list[tuple[pygame.Surface, int]] = []  # (surface, gap after)

        if show_section:
            blocks.append((self._tracked(preset.section, 18, self.theme.label, tracking=0.16), int(10 * s)))
        title_font = self._font(64, bold=True)
        lines = self._wrap(preset.name, title_font, w, 3)
        byline = " · ".join(x for x in ((tr("tag.by", author=readme.author) if readme.author else ""), readme.year) if x) if readme else ""
        blurb = readme.blurb if readme else ""
        title_gap = int(8 * s) if byline or blurb else int(26 * s)
        if logo:
            blocks.append((logo, title_gap + int(10 * s)))
        elif show_title:
            for n, line in enumerate(lines):
                blocks.append((self._shadowed(line, title_font, TEXT), title_gap if n == len(lines) - 1 else -int(8 * s)))
        if byline:
            font = self._font(25)
            blocks.append((self._text(self._fit(byline, font, w), font, self.theme.label), int(12 * s) if blurb else int(26 * s)))
        if blurb:
            font = self._font(25)
            line_h = int(34 * s)
            blurb_lines = self._wrap(blurb, font, w, 6)
            surf = pygame.Surface((w, len(blurb_lines) * line_h), pygame.SRCALPHA)
            for n, line in enumerate(blurb_lines):
                surf.blit(self._text(line, font, (206, 194, 178)), (0, n * line_h))
            blocks.append((surf, int(28 * s)))

        if stats:  # time played here and when, once a preset has been launched from CouchDoom
            font = self._font(20)
            blocks.append((self._text(self._fit(stats, font, w), font, self.theme.label), int(10 * s)))

        # Setup details matter less to the player than the blurb: one small, dim run of
        # engine · IWAD · files. Full detail lives in the info sheet's Command tab.
        items = [engine.name if engine else preset.engine_id or "—", preset.iwad.name if preset.iwad else "—"]
        items += [p.name for p in preset.mappacks] + [p.name for p in preset.mods]
        if preset.additional_args:
            items.append(_pretty_args(preset.additional_args))
        font = self._font(20)
        row_h = int(28 * s)
        meta_lines = self._wrap_items(items, font, w, 2)
        meta = pygame.Surface((w, len(meta_lines) * row_h), pygame.SRCALPHA)
        for n, line in enumerate(meta_lines):
            meta.blit(self._text(line, font, MUTED), (0, n * row_h))
        blocks.append((meta, int(22 * s)))
        label_gap = int(30 * s)

        if cmd.issues:
            font = self._font(24)
            issues = cmd.issues[:3]
            surf = pygame.Surface((w, label_gap + len(issues) * int(32 * s)), pygame.SRCALPHA)
            surf.blit(self._tracked(tr("tag.problems"), 16, ERROR, tracking=0.19), (0, 0))
            for n, issue in enumerate(issues):
                surf.blit(self._text(self._fit(str(issue), font, w), font, ERROR), (0, label_gap + n * int(32 * s)))
            blocks.append((surf, int(26 * s)))

        total = sum(b.get_height() + gap for b, gap in blocks) - blocks[-1][1]
        panel = pygame.Surface(dr.size, pygame.SRCALPHA)
        top = y = max(0, dr.height - total)
        for surf, gap in blocks:
            panel.blit(surf, (0, y))
            y += surf.get_height() + gap
        # Only the inked rows: the empty top would be uploaded to the GPU on every selection change.
        return panel.subsurface(pygame.Rect(0, top, dr.width, max(1, min(total, dr.height - top))))

    def _draw_category_detail(self, now: float, row: Row) -> None:
        presets = self._category_presets(row)
        panel = self._cached_detail_panel(
            (self.opts,),
            (row.group_id, row.text, row.count, row.collapsed, bool(self.filter), tuple(presets),
             self.theme.label, self.detail_rect.size, self.s, current_language()),
            lambda: self._build_category_panel(row, presets),
        )
        self._blit_detail_panel(now, panel)

    def _build_category_panel(self, row: Row, presets: list[int]) -> pygame.Surface:
        """Roster under the mural; open/collapse hint stays at the bottom of the card."""
        dr, s = self.detail_rect, self.s
        w = dr.width
        preview_label = self._tracked(tr("group.in_this"), 15, self.theme.label, tracking=0.19)
        preview_font = self._font(23)
        if self.filter:
            state_text = tr("group.search_keeps")
        else:
            state_text = tr("group.state_collapsed") if row.collapsed else tr("group.state_open")
        state = self._text(state_text, self._font(20), MUTED)
        top = int(24 * s)
        bottom_pad = int(24 * s)
        row_h = preview_font.get_linesize() + int(9 * s)
        fixed_h = preview_label.get_height() + int(12 * s) + state.get_height() + bottom_pad
        available_h = max(0, dr.height - top - fixed_h)
        columns, visible, more = self._category_preview_capacity(len(presets), w, available_h, row_h)
        col_gap = int(28 * s)
        col_w = max(1, (w - col_gap * (columns - 1)) // columns)
        preview_rows = math.ceil(visible / columns) if visible else 0
        preview = pygame.Surface((w, preview_rows * row_h), pygame.SRCALPHA)
        for n, idx in enumerate(presets[:visible]):
            col, line = n % columns, n // columns
            title = self._fit(self.opts.presets[idx].name, preview_font, col_w - int(12 * s))
            ink = self._text(f"•  {title}", preview_font, (206, 194, 178))
            preview.blit(ink, (col * (col_w + col_gap), line * row_h))

        blocks: list[tuple[pygame.Surface, int]] = [(preview_label, int(12 * s))]
        if visible:
            blocks.append((preview, int(8 * s)))
        if more:
            blocks.append((self._text(tr("group.and_more", count=more), self._font(20), MUTED), int(8 * s)))
        panel = pygame.Surface(dr.size, pygame.SRCALPHA)
        y = top
        for surf, gap in blocks:
            panel.blit(surf, (0, y))
            y += surf.get_height() + gap
        panel.blit(state, (0, dr.height - state.get_height() - bottom_pad))
        return panel

    def _footer_hints(self) -> list[tuple[tuple[str, ...], str, tuple[Action, ...]]]:
        """(glyphs, label, actions): one action for the whole hint, or one per glyph (LB = previous, RB = next)."""
        pad = self.input.pad_mode
        A = Action
        if self.mode == "browse":
            browser = self.file_browser
            label = tr("hint.doom_files") if browser and browser.show_all else tr("hint.all_files")
            toggle = [] if browser is None or browser.selecting_root else [(("X",) if pad else ("KEY:TAB",), label, (A.ALT,))]
            pages = browser is not None and len(browser.entries) > self._browser_page_size()
            page = [(("LT", "RT") if pad else ("KEY:LEFT", "KEY:RIGHT"), tr("hint.page"), (A.PAGE_UP, A.PAGE_DOWN))] if pages else []
            return [(("A",) if pad else ("KEY:ENTER",), tr("hint.open"), (A.CONFIRM,)), *toggle, *page,
                    (("B",) if pad else ("KEY:ESC",), tr("hint.back"), (A.BACK,))]
        if self.mode == "launcher":
            return [(("A",) if pad else ("KEY:ENTER",), tr("hint.choose"), (A.CONFIRM,)), (("B",) if pad else ("KEY:ESC",), tr("hint.close"), (A.BACK,))]
        if self.mode == "whatsnew":
            scrolls = self._whats_new_max_scroll() > 0
            if pad:
                scroll = [(("RS",), tr("hint.scroll"), ())] if scrolls else []
                return [(("A",), tr("hint.continue"), (A.CONFIRM,)), *scroll]
            scroll = [(("KEY:UP", "KEY:DOWN"), tr("hint.scroll"), (A.UP, A.DOWN))] if scrolls else []
            return [(("KEY:ENTER",), tr("hint.continue"), (A.CONFIRM,)), *scroll]
        if self.mode == "update":
            if self.update_install_job is not None:
                return [(("B",) if pad else ("KEY:ESC",), tr("hint.cancel"), (A.BACK,))] if self._update_cancellable() else []
            return [(("A",) if pad else ("KEY:ENTER",), tr("hint.choose"), (A.CONFIRM,)), (("B",) if pad else ("KEY:ESC",), tr("hint.later"), (A.BACK,))]
        if self.mode == "menu":
            return [(("A",) if pad else ("KEY:ENTER",), tr("hint.choose"), (A.CONFIRM,)),
                    (("B",) if pad else ("KEY:ESC",), tr("hint.close"), (A.BACK,))]
        if self.mode == "help":
            # Update and GITHUB wear their glyphs on the header buttons.
            if pad:
                return [(("RS",), tr("hint.scroll"), ()), (("B",), tr("hint.close"), (A.BACK,))]
            return [(("KEY:UP", "KEY:DOWN"), tr("hint.scroll"), (A.UP, A.DOWN)), (("KEY:ESC",), tr("hint.close"), (A.BACK,))]
        if self.blocked:
            picking = self.launchers is not None and self.launchers.must_pick
            reload = [(("A",) if pad else ("KEY:ENTER",), tr("hint.choose") if picking else tr("hint.reload"), (A.CONFIRM,))]
            find = [] if picking or not self.launchers else [(("L3",) if pad else ("KEY:F4",), tr("menu.launcher"), (A.LAUNCHER,))]
            return [*(reload if self.reload else []), *find, (("B",) if pad else ("KEY:ESC",), tr("hint.quit"), (A.BACK,))]
        if self.mode == "search":
            if pad:
                return [(("A",), tr("hint.type"), (A.CONFIRM,)), (("X",), tr("hint.delete"), (A.ALT,)),
                        (("Y",), tr("osk.space"), (A.SEARCH,)), (("START",), tr("hint.done"), (A.DONE,)),
                        (("LB", "RB"), tr("hint.cursor"), (A.PREV_SECTION, A.NEXT_SECTION)), (("B",), tr("hint.close"), (A.BACK,))]
            return [(("KEY:A-Z",), tr("hint.type"), ()), (("KEY:BKSP",), tr("hint.delete"), (A.ALT,)), (("KEY:ENTER",), tr("hint.done"), (A.DONE,)),
                    (("KEY:ESC",), tr("hint.cancel"), (A.BACK,))]
        # A prompt shown elsewhere on screen (the sheet's tab glyphs) is not repeated here.
        if self.mode == "info":
            scrolls = self._info_max_scroll() > 0
            if pad:
                scroll = [(("RS",), tr("hint.scroll"), ()), (("LT", "RT"), tr("hint.page"), (A.PAGE_UP, A.PAGE_DOWN))] if scrolls else []
                return [(("A",), tr("hint.play"), (A.CONFIRM,)), *scroll, (("B",), tr("hint.close"), (A.BACK,))]
            scroll = [(("KEY:UP", "KEY:DOWN"), tr("hint.scroll"), (A.UP, A.DOWN))] if scrolls else []
            return [(("KEY:ENTER",), tr("hint.play"), (A.CONFIRM,)), *scroll, (("KEY:ESC",), tr("hint.close"), (A.BACK,))]
        category_selected = self._category_selected()
        fav = tr("hint.unfavorite") if self.rows and self.opts.presets[self.current].name in self.state.favorites else tr("hint.favorite")
        section = (A.PREV_SECTION, A.NEXT_SECTION)
        primary = tr("hint.open_close") if category_selected else tr("hint.play")
        if category_selected:
            info_hint = [(('X',) if pad else ('KEY:TAB',), self._bulk_fold_label(), (A.ALT,))]
        else:
            info_hint = [(('X',) if pad else ('KEY:TAB',), tr("hint.info"), (A.ALT,))]
        favorite_hint = [] if category_selected else [(('R3',) if pad else ('KEY:F3',), fav, (A.FAVORITE,))]
        played = bool(getattr(self.state, "last_played", None))
        if pad:
            last_hint = [(("L3",), tr("hint.last"), (A.LAUNCHER,))] if played else []
            clear_hint = [(("B",), tr("hint.clear"), (A.BACK,))] if self.filter else []
            # A first, then by how often it is used; going back next, the system buttons last.
            return [(("A",), primary, (A.CONFIRM,)), *info_hint, (("Y",), tr("hint.search"), (A.SEARCH,)),
                    (("LB", "RB"), tr("hint.section"), section), *favorite_hint, *last_hint, *clear_hint,
                    (("START",), tr("hint.menu"), (A.MENU,)), (("BACK",), tr("hint.help"), (A.HELP,))]
        escape = (("KEY:ESC",), tr("hint.clear"), (A.BACK,)) if self.filter else (("KEY:ESC",), tr("hint.menu"), (A.MENU,))
        last_hint = [(("KEY:CTRL",), tr("hint.last"), (A.LAUNCHER,))] if played and not self.filter else []
        return [(("KEY:ENTER",), primary, (A.CONFIRM,)), *info_hint, (("KEY:LEFT", "KEY:RIGHT"), tr("hint.section"), section),
                *([] if category_selected else [(("KEY:F3",), fav, (A.FAVORITE,))]), *last_hint,
                escape, (("KEY:F1",), tr("hint.help"), (A.HELP,))]

    def _dim_backdrop(self, alpha: int) -> pygame.Rect:
        """Darken everything above the footer as black at `alpha` would, in place.

        Multiplying by (255 - alpha) gives the same pixels as blending a black overlay, without allocating
        and blending a full-screen alpha surface every frame (about 8 ms per frame at 4K).
        """
        area = pygame.Rect(0, 0, self.w, self.h - self.footer_h)
        k = 255 - max(0, min(255, alpha))
        self.screen.fill((k, k, k), area, special_flags=pygame.BLEND_MULT)
        return area

    def _draw_footer(self) -> None:
        s = self.s
        top = self.h - self.footer_h
        band = self._footer_band
        if band is None or band.get_size() != (self.w, self.footer_h):
            band = self._footer_band = pygame.Surface((self.w, self.footer_h), pygame.SRCALPHA)
            band.fill((8, 6, 5, 150))
            pygame.draw.line(band, (255, 255, 255, 14), (0, 0), (self.w, 0))
        self.screen.blit(band, (0, top))

        cy = top + self.footer_h // 2
        hints = self._footer_hints()
        available = self.w - 2 * self.margin
        font_size = 23
        prepared = []
        while True:
            font = self._font(font_size)
            prepared = [(specs, label, actions, self.glyphs.row(specs), self._text(label, font, MUTED))
                        for specs, label, actions in hints]
            inner_gap = int(12 * s)
            widths = [g.get_width() + inner_gap + label_surf.get_width() for _, _, _, g, label_surf in prepared]
            gap = max(int(8 * s), min(int(26 * s), (available - sum(widths)) // max(1, len(widths) - 1)))
            if sum(widths) + gap * max(0, len(widths) - 1) <= available or font_size <= 15:
                break
            font_size -= 1
        x = self.margin
        for specs, label, actions, g, t in prepared:
            start = x
            width = g.get_width() + inner_gap + t.get_width()
            whole = pygame.Rect(start - gap // 2, top, width + gap, self.footer_h)
            part = g.get_width() // max(1, len(actions))
            # Each glyph is its own button; the label repeats the last one (RB, RT: next).
            parts = [pygame.Rect(start + n * part, top, part, self.footer_h) for n in range(len(actions))] if len(actions) > 1 else []
            if actions and self._hot(whole, *parts):
                pill = pygame.Rect(0, 0, width + int(16 * s), int(56 * s))
                pill.center = (start + width // 2, cy)
                self._hot_fill(pill)
                t = self._text(label, font, TEXT)
            self.screen.blit(g, (x, cy - g.get_height() // 2))
            x += g.get_width() + inner_gap
            self.screen.blit(t, (x, self._text_top(font, cy)))
            x += t.get_width()
            if actions:
                self.hits.append(Hit(whole, self._act(actions[-1])))
                self.hits.extend(Hit(area, self._act(action)) for area, action in zip(parts, actions))
            self._footer_end = x
            x += gap

    def _menu_hover(self, index: int) -> None:
        if index != self.menu_sel:
            self.menu_sel = index
            self._sound("move")

    def _draw_menu(self, now: float) -> None:
        s = self.s
        t = _ease_out((now - self.menu_opened) / 0.2)
        items = self._menu_items()
        pad, row_h, head_h = int(26 * s), int(55 * s), int(64 * s)
        width = min(self.w - 2 * self.margin, int(760 * s))
        height = 2 * pad + head_h + len(items) * row_h
        box = pygame.Rect(0, 0, width, height)
        box.center = (self.w // 2, (self.h - self.footer_h) // 2 + int(18 * s * (1 - t)))

        shade = self._dim_backdrop(int(155 * t))
        self.screen.blit(draw.rounded_rect(box.width, box.height, 18 * s, (*PANEL, 250), (78, 62, 55), 1.5 * s), box)
        self.hits.append(Hit(shade, self._act(Action.BACK), hand=False))
        self.hits.append(Hit(box, lambda: None, hand=False))

        x, y = box.x + pad, box.y + pad
        self.screen.blit(self._text(tr("menu.title"), self._font(36, bold=True), TEXT), (x + int(12 * s), y))
        y += head_h
        font = self._font(27)
        selected_font = self._font(27, bold=True)
        for index, (key, name) in enumerate(items):
            rect = pygame.Rect(box.x + int(12 * s), y, box.width - int(24 * s), row_h)
            pill = pygame.Rect(rect.x, rect.y, rect.width, rect.height - int(5 * s))  # what shows; the rest is the gap between rows
            selected = index == self.menu_sel
            enabled = key != "refresh" or self.reload is not None
            if selected:
                self.screen.blit(draw.rounded_rect(pill.width, pill.height, 9 * s, (255, 255, 255, 16)), pill)
                canvas.rect(self.screen, self.theme.accent,
                                 (pill.x, pill.y + int(10 * s), int(5 * s), pill.height - 2 * int(10 * s)))
            self.hits.append(Hit(rect, lambda i=index: self._menu_pick(i), lambda i=index: self._menu_hover(i)))
            ink = TEXT if selected and enabled else MUTED if enabled else DIM
            row_font = selected_font if selected else font
            self.screen.blit(self._text(name, row_font, ink),
                             (x + int(12 * s), self._text_top(row_font, pill.centery)))
            if key == "refresh" and (live := self._warm_status(now) or (
                    self.menu_status if self.menu_status and now - self.menu_status_at < 2.0 else "")):
                status = self._text(live, self._font(16), self.theme.label)
                if live == self.menu_status:
                    age = max(0.0, now - self.menu_status_at)
                    status.set_alpha(int(255 * max(0.0, 1.0 - age / 2.0)))
                self.screen.blit(status, (rect.right - status.get_width() - int(22 * s), pill.centery - status.get_height() // 2))
            value, on = None, False
            if key in ("music", "sounds", "recent", "fullscreen"):
                on = {
                    "music": self.state.music,
                    "sounds": self.state.menu_sounds,
                    "recent": self.state.recent_group,
                    "fullscreen": not self.windowed,
                }[key]
                value = tr("menu.on") if on else tr("menu.off")
            elif key == "attract":
                sec = int(round(self._attract_after))
                on = sec > 0
                if not on:
                    value = tr("menu.off")
                elif sec >= 60 and sec % 60 == 0:
                    value = tr("menu.minutes", count=sec // 60)
                else:
                    value = tr("menu.seconds", count=sec)
            elif key == "colors":
                palette = self._current_palette_key()
                value = tr(f"palette.{palette}") if palette else tr("palette.auto")
            elif key == "language":
                value = tr(f"lang.{current_language()}")
            if value:
                value_font = self._font(22)
                badge = self._text(value, value_font, self.theme.label if on else TEXT if selected else MUTED)
                self.screen.blit(badge, (rect.right - badge.get_width() - int(22 * s), self._text_top(value_font, pill.centery)))
            y += row_h

    def _draw_picker(self, now: float) -> None:
        s = self.s
        t = _ease_out((now - self.picker_opened) / 0.25)
        pad, row_h, head_h, note_h = int(34 * s), int(84 * s), int(76 * s), int(58 * s)
        width = min(self.w - 2 * self.margin, int(1040 * s))
        box = pygame.Rect(0, 0, width, 2 * pad + head_h + len(self.picker) * row_h + note_h)
        box.center = (self.w // 2, (self.h - self.footer_h) // 2 + int(24 * s * (1 - t)))

        shade = self._dim_backdrop(int(150 * t))
        self.screen.blit(draw.rounded_rect(box.width, box.height, 18 * s, (*PANEL, 248), (78, 62, 55), 1.5 * s), box)
        self.hits.append(Hit(shade, self._act(Action.BACK), hand=False))
        self.hits.append(Hit(box, lambda: None, hand=False))

        x, y = box.x + pad, box.y + pad
        inner = box.width - 2 * pad
        title_font = self._font(40, bold=True)
        self.screen.blit(self._text(tr("picker.title"), title_font, TEXT), (x, y))
        y += head_h

        current = self.launchers.current if self.launchers else None
        name_font, sel_font, side_font, mono = self._font(31), self._font(31, bold=True), self._font(21), self._font(17, mono=True)
        for i, choice in enumerate(self.picker):
            rect = pygame.Rect(box.x + int(12 * s), y, box.width - int(24 * s), row_h - int(6 * s))
            selected = i == self.picker_sel
            name_cy, sub_cy = self._two_lines(rect, name_font, mono)
            if selected:
                self.screen.blit(draw.rounded_rect(rect.width, rect.height, 10 * s, (255, 255, 255, 16)), rect)
                canvas.rect(self.screen, self.theme.accent, (rect.x, rect.y + int(10 * s), int(5 * s), rect.height - int(20 * s)))
            self.hits.append(Hit(rect, lambda i=i: self._picker_pick(i), lambda i=i: self._picker_hover(i)))
            if choice is None:
                name, sub, side, side_color = tr("picker.find_myself"), tr("picker.find_sub", program=PROGRAM), "", MUTED
            else:
                result = self.launchers.cached_preview(choice)
                name, sub = choice.name, str(choice.path)
                if result is None:
                    side, side_color = "", DIM
                elif isinstance(result, OptionsError):
                    side, side_color = tr("picker.cant_read"), ERROR
                else:
                    n = len(result.presets)
                    if not n:
                        side = tr("picker.no_presets")
                    elif n == 1:
                        side = tr("picker.n_presets", count=n)
                    else:
                        side = tr("picker.n_presets_plural", count=n)
                    side_color = MUTED if n else DIM
            side_surf = self._text(side, side_font, side_color) if side else None
            right = rect.right - int(22 * s)
            if side_surf:
                self.screen.blit(side_surf, (right - side_surf.get_width(), self._text_top(side_font, rect.centery)))
                right -= side_surf.get_width() + int(18 * s)
            if current and choice is not None and choice.id == current.id:
                tag = self._tracked(tr("picker.current"), 15, self.theme.label, tracking=0.19)
                self.screen.blit(tag, (right - tag.get_width(), self._text_top(self._font(15, bold=True), rect.centery)))
                right -= tag.get_width() + int(18 * s)
            font = sel_font if selected else name_font
            room = right - x  # the text on the right is centred on the row, so both lines stop before it
            self.screen.blit(self._text(self._fit(name, font, room), font, TEXT if selected else MUTED), (x, self._text_top(font, name_cy)))
            self.screen.blit(self._text(self._fit(sub, mono, room), mono, MUTED), (x, self._text_top(mono, sub_cy)))
            y += row_h

        note = tr("picker.not_listed", program=PROGRAM)
        note_font = self._font(21)
        self.screen.blit(self._text(self._fit(note, note_font, inner), note_font, MUTED), (x, y + int(18 * s)))

    def _browser_pick(self, index: int) -> None:
        if not self.file_browser or not 0 <= index < len(self.file_browser.entries):
            return
        self.file_browser.selected = index
        self._browser_action(Action.CONFIRM)

    def _browser_hover(self, index: int) -> None:
        browser = self.file_browser
        if browser and index != browser.selected and 0 <= index < len(browser.entries):
            browser.selected = index
            self._sound("move")

    def _draw_browser(self, now: float) -> None:
        browser = self.file_browser
        if browser is None:
            return
        s = self.s
        page = self._browser_page_size()
        shown = browser.entries[self.browser_scroll:self.browser_scroll + page]
        pad, row_h, head_h = int(28 * s), int(54 * s), self._browser_head_h()
        width = min(self.w - 2 * self.margin, int(1120 * s))
        rows = max(1, len(shown)) + (1 if browser.empty else 0)
        height = min(self.h - self.footer_h - int(32 * s), 2 * pad + head_h + rows * row_h)
        box = pygame.Rect(0, 0, width, height)
        box.center = (self.w // 2, (self.h - self.footer_h) // 2)
        shade = self._dim_backdrop(155)
        self.screen.blit(draw.rounded_rect(box.width, box.height, 18 * s, (*PANEL, 250), (78, 62, 55), 1.5 * s), box)
        self.hits.append(Hit(shade, self._act(Action.BACK), hand=False))
        self.hits.append(Hit(box, lambda: None, hand=False))

        x, y = box.x + pad, box.y + pad
        inner = box.width - 2 * pad
        title = tr("browser.choose_root") if browser.selecting_root else tr("picker.find_sub", program=PROGRAM)
        title_font = self._font(35, bold=True)
        self.screen.blit(self._text(self._fit(title, title_font, inner), title_font, TEXT), (x, y))
        if not browser.selecting_root:
            path_font = self._font(17, mono=True)
            path = self._fit_start(str(browser.directory), path_font, inner)
            self.screen.blit(self._text(path, path_font, MUTED), (x, y + int(48 * s)))
        y += head_h

        if not shown:
            self.screen.blit(self._text(tr("browser.empty"), self._font(24), MUTED), (x, y + int(12 * s)))
        for offset, entry in enumerate(shown):
            index = self.browser_scroll + offset
            scrollbar = len(browser.entries) > page
            right_reserve = int(16 * s) if scrollbar else 0
            rect = pygame.Rect(box.x + int(12 * s), y, box.width - int(24 * s) - right_reserve, row_h - int(4 * s))
            selected = index == browser.selected
            if selected:
                self.screen.blit(draw.rounded_rect(rect.width, rect.height, 9 * s, (255, 255, 255, 18)), rect)
                canvas.rect(self.screen, self.theme.accent, (rect.x, rect.y + int(8 * s), int(5 * s), rect.height - int(16 * s)))
            self.hits.append(Hit(rect, lambda i=index: self._browser_pick(i), lambda i=index: self._browser_hover(i)))
            if offset and shown[offset - 1].launcher and not entry.launcher:
                canvas.line(self.screen, (44, 37, 34), (x, y - int(2 * s)), (rect.right - int(16 * s), y - int(2 * s)), max(1, int(s)))
            label = entry.display_name
            font = self._font(25, bold=selected and not entry.parent_selector)
            chevron = int(6 * s)
            icon_d = max(10, int(22 * s))
            name_x = x + icon_d + int(14 * s)
            # Folders and drives open into more rows; the way back up points the other way.
            enters = entry.is_dir and not entry.parent_selector
            room = rect.right - name_x - int(16 * s) - (3 * chevron if enters else 0)
            detail_font = self._font(20)
            detail_color = self.theme.label if entry.launcher else MUTED
            detail = self._text(self._fit(entry.detail, detail_font, room // 2), detail_font, detail_color) if entry.detail else None
            gap = int(18 * s)
            name_room = room - (detail.get_width() + gap if detail else 0)
            other = browser.show_all and not entry.is_dir and not entry.launcher
            color = TEXT if selected else self.theme.label if entry.launcher else DIM if other else MUTED
            name = self._text(self._fit(label, font, name_room), font, color)
            self.screen.blit(name, (name_x, self._text_top(font, rect.centery)))
            if detail:
                self.screen.blit(detail, (name_x + name.get_width() + gap, self._text_top(detail_font, rect.centery)))
            if not entry.parent_selector:
                kind = "drive" if entry.root_selector and entry.path != Path.home() else "folder" if entry.is_dir else "launcher" if entry.launcher else "file"
                icon = self._browser_icon(kind, color)
                self.screen.blit(icon, (x, rect.centery - icon.get_height() // 2))
            if entry.parent_selector or enters:
                mark = TEXT if selected else MUTED
                cx = x + icon_d // 2 if entry.parent_selector else rect.right - int(16 * s) - chevron
                d = -1 if entry.parent_selector else 1
                points = [(cx - d * chevron // 2, rect.centery - chevron), (cx + d * chevron // 2, rect.centery),
                          (cx - d * chevron // 2, rect.centery + chevron)]
                canvas.lines(self.screen, mark, False, points, max(1, int(2 * s)))
            y += row_h
        if browser.empty:
            self.screen.blit(self._text(tr("browser.empty"), self._font(22), MUTED), (x, self._text_top(self._font(22), y + row_h // 2)))

        if len(browser.entries) > page:
            track_w = self.scroll_w
            track = pygame.Rect(box.right - pad - track_w, box.y + pad + head_h,
                                track_w, max(1, len(shown) * row_h - int(4 * s)))
            thumb_h = min(track.height, max(int(48 * s), int(track.height * page / len(browser.entries))))
            max_scroll = max(1, len(browser.entries) - page)
            thumb_y = track.y + int((track.height - thumb_h) * self.browser_scroll / max_scroll)
            grabbed = self._bar_lit("browser", track)
            self.screen.blit(draw.rounded_rect(track.width, track.height, track.width / 2,
                                               (255, 255, 255, 18)), track)
            self.screen.blit(draw.rounded_rect(track.width, thumb_h, track.width / 2,
                                               TEXT if grabbed else MUTED), (track.x, thumb_y))
            self._scrollbar("browser", track, thumb_h, max_scroll)

    def _update_status(self) -> tuple[str, float | None]:
        """The install's current step, and how far along it is when that's known."""
        phase, done, total = self.update_progress
        if phase == "downloading":
            if total:
                return tr("update.downloading_mb_of", done=_mb(done), total=_mb(total)), done / total
            return tr("update.downloading_mb", done=_mb(done)), None
        if phase == "unpacking" and total:
            return tr("update.unpacking", done=done, total=total), done / total
        return tr({"verifying": "update.verifying", "preparing": "update.preparing"}.get(phase, "update.checking")), None

    def _draw_update(self, now: float) -> None:
        s = self.s
        info = self.update or {}
        choices = update_choices(info, bool(getattr(sys, "frozen", False)))
        t = _ease_out((now - self.update_opened) / 0.25)
        pad, row_h, head_h = int(34 * s), int(84 * s), int(112 * s)
        width = min(self.w - 2 * self.margin, int(980 * s))
        inner = width - 2 * pad
        notes_font = self._notes_font(23)
        notes: list[str] = []
        for item in info.get("notes", [])[:updates.MAX_NOTES]:
            notes += self._wrap_note(item, notes_font, inner - int(26 * s))
        notes_h = (int(34 * s) + len(notes) * int(32 * s) + int(18 * s)) if notes else 0
        if info.get("more_notes"):
            notes_h += int(28 * s)
        also = update_also(info)
        if also:
            notes_h += int(28 * s) if notes else int(46 * s)
        downloading = self.update_install_job is not None
        cancellable = self._update_cancellable()
        status, fraction = self._update_status() if downloading else ("", None)
        status_h = int(28 * s) if self.update_error else int(48 * s) if downloading else 0
        if downloading and fraction is not None:
            status_h += int(20 * s)
        box = pygame.Rect(0, 0, width, 2 * pad + head_h + notes_h + status_h + len(choices) * row_h)
        box.center = (self.w // 2, (self.h - self.footer_h) // 2 + int(24 * s * (1 - t)))

        shade = self._dim_backdrop(int(150 * t))
        self.screen.blit(draw.rounded_rect(box.width, box.height, 18 * s, (*PANEL, 248), (78, 62, 55), 1.5 * s), box)
        later = next(i for i, item in enumerate(choices) if item[0] == "later")
        self.hits.append(Hit(shade, lambda: self._update_pick(later), hand=False))
        self.hits.append(Hit(box, lambda: None, hand=False))

        x, y = box.x + pad, box.y + pad
        title = update_title(info)
        if info.get("arch_switch"):
            subtitle = tr("update.native_sub", other=info.get("running_label", ""))
        else:
            subtitle = tr("update.youre_on", current=info.get("current", __version__))
        title_font = self._font(40, bold=True)
        self.screen.blit(self._text(self._fit(title, title_font, inner), title_font, TEXT), (x, y))
        self.screen.blit(self._text(self._fit(subtitle, self._font(22), inner), self._font(22), MUTED), (x, y + int(52 * s)))
        y += head_h

        if notes:
            self.screen.blit(self._tracked(tr("update.whats_new"), 15, self.theme.label, tracking=0.19), (x, y))
            y += int(34 * s)
            for line in notes:
                self.screen.blit(self._text(line, notes_font, MUTED), (x, y))
                y += int(32 * s)
            if info.get("more_notes"):
                more_font = self._font(18)
                self.screen.blit(self._text(tr("update.more_notes"), more_font, self.theme.label), (x, y))
                y += int(28 * s)
        if also:
            also_font = self._font(18)
            self.screen.blit(self._text(self._fit(also, also_font, inner), also_font, self.theme.label), (x, y))
            y += int(28 * s)
        if notes or also:
            y += int(18 * s)

        name_font, sel_font, sub_font = self._font(31), self._font(31, bold=True), self._font(21)
        if self.update_error:
            self.screen.blit(self._text(self._fit(self.update_error, sub_font := self._font(20), inner), sub_font, ERROR), (x, y))
            y += int(28 * s)
        elif downloading:
            y += int(14 * s)
            status_font = self._font(22)
            self.screen.blit(self._text(self._fit(status, status_font, inner), status_font, MUTED), (x, y))
            y += int(34 * s)
            if fraction is not None:
                bar_h = max(2, int(6 * s))
                canvas.rect(self.screen, KEY_IDLE, (x, y, inner, bar_h), border_radius=bar_h // 2)
                if fill := int(inner * max(0.0, min(1.0, fraction))):
                    canvas.rect(self.screen, self.theme.accent, (x, y, fill, bar_h), border_radius=bar_h // 2)
                y += int(20 * s)
        for i, (_, name, sub) in enumerate(choices):
            rect = pygame.Rect(box.x + int(12 * s), y, box.width - int(24 * s), row_h - int(6 * s))
            selected = i == self.update_sel
            installing_row = downloading and choices[i][0] == "install"
            name_cy, sub_cy = self._two_lines(rect, name_font, sub_font)
            if selected and (cancellable or not installing_row):
                self.screen.blit(draw.rounded_rect(rect.width, rect.height, 10 * s, (255, 255, 255, 16)), rect)
                canvas.rect(self.screen, self.theme.accent, (rect.x, rect.y + int(10 * s), int(5 * s), rect.height - int(20 * s)))
            if not downloading or installing_row and cancellable:
                self.hits.append(Hit(rect, lambda i=i: self._update_pick(i), lambda i=i: self._update_hover(i)))
            font = sel_font if selected else name_font
            label = tr("update.cancel") if installing_row else name
            color = DIM if installing_row and not cancellable else TEXT if selected else MUTED
            self.screen.blit(self._text(label, font, color), (x, self._text_top(font, name_cy)))
            sub = sub.replace("{v}", str(info.get("version", "")))
            self.screen.blit(self._text(self._fit(sub, sub_font, inner), sub_font, MUTED), (x, self._text_top(sub_font, sub_cy)))
            y += row_h

    def _whats_new_line_h(self) -> int:
        return max(1, int(32 * self.s))

    def _whats_new_metrics(self) -> tuple[pygame.Rect, pygame.Rect, list[tuple[str, str]], list[int], int]:
        s = self.s
        info = self.whats_new or {}
        sections = info.get("sections", [])
        pad, head_h, row_h = int(34 * s), int(112 * s), int(84 * s)
        label_h, line_h, gap_h = int(34 * s), int(32 * s), int(14 * s)
        width = min(self.w - 2 * self.margin, int(980 * s))
        inner = width - 2 * pad
        notes_font = self._notes_font(23)

        labelled = len(sections) > 1
        rows: list[tuple[str, str]] = []  # ("label" | "note" | "gap", text)
        heights: list[int] = []
        for version, notes in sections:
            if not notes:
                continue
            notes = whats_new.translated(version, notes)
            if labelled:
                rows.append(("label", tr("whats_new.version", version=version)))
                heights.append(label_h)
            for note in notes:
                for line in self._wrap_note(note, notes_font, inner - int(26 * s)):
                    rows.append(("note", line))
                    heights.append(line_h)
            rows.append(("gap", ""))
            heights.append(gap_h)
        if rows and rows[-1][0] == "gap":
            rows.pop()
            heights.pop()
        total = sum(heights)

        max_body_h = max(line_h, self.h - self.footer_h - 2 * self.margin - 2 * pad - head_h - gap_h - row_h)
        body_h = min(total, max_body_h)
        box_h = 2 * pad + head_h + body_h + gap_h + row_h
        box = pygame.Rect(0, 0, width, box_h)
        box.center = (self.w // 2, (self.h - self.footer_h) // 2)
        body = pygame.Rect(box.x + pad, box.y + pad + head_h, inner, body_h)
        return box, body, rows, heights, total

    def _whats_new_max_scroll(self) -> int:
        if not hasattr(self, "s") or not getattr(self, "whats_new", None):
            return 0
        _, body, _, _, total = self._whats_new_metrics()
        return max(0, total - body.height)

    def _draw_whats_new(self, now: float) -> None:
        s = self.s
        info = self.whats_new or {}
        t = _ease_out((now - self.whats_new_opened) / 0.25)
        pad, row_h, gap_h = int(34 * s), int(84 * s), int(14 * s)
        notes_font = self._notes_font(23)

        box, body, rows, heights, total = self._whats_new_metrics()
        box = box.move(0, int(24 * s * (1 - t)))
        body = body.move(0, int(24 * s * (1 - t)))
        max_scroll = max(0, total - body.height)
        view = max(0.0, min(float(max_scroll), getattr(self, "whats_new_view", 0.0)))

        shade = self._dim_backdrop(int(150 * t))
        self.screen.blit(draw.rounded_rect(box.width, box.height, 18 * s, (*PANEL, 248), (78, 62, 55), 1.5 * s), box)
        self.hits.append(Hit(shade, self._close_whats_new, hand=False))
        self.hits.append(Hit(box, lambda: None, hand=False))

        x, y = box.x + pad, box.y + pad
        self.screen.blit(self._text(tr("whats_new.title", version=info.get("version", "")), self._font(40, bold=True), TEXT), (x, y))
        previous = info.get("previous")
        sub = tr("whats_new.from", previous=previous) if previous else tr("whats_new.updated")
        self.screen.blit(self._text(sub, self._font(22), MUTED), (x, y + int(52 * s)))

        old_clip = self.screen.get_clip()
        self.screen.set_clip(body)
        line_y = body.y - int(view)
        for (kind, text), rh in zip(rows, heights):
            if line_y + rh >= body.y and line_y <= body.bottom:
                if text:
                    ink = self._tracked(text, 15, self.theme.label, tracking=0.19) if kind == "label" else self._text(text, notes_font, MUTED)
                    self.screen.blit(ink, (self._line_x(text, ink, body), line_y))
            line_y += rh
        self.screen.set_clip(old_clip)

        if max_scroll > 0:
            track_x = body.right + int(12 * s)
            tw = max(2, int(4 * s))
            thumb_h = max(int(40 * s), int(body.height * body.height / total))
            thumb_y = body.y + int((body.height - thumb_h) * min(1.0, view / max_scroll))
            self.screen.blit(draw.rounded_rect(tw, body.height, 2 * s, (255, 255, 255, 18)), (track_x, body.y))
            track = pygame.Rect(track_x, body.y, tw, body.height)
            self.screen.blit(draw.rounded_rect(tw, thumb_h, 2 * s, TEXT if self._bar_lit("whatsnew", track) else MUTED), (track_x, thumb_y))
            self._scrollbar("whatsnew", track, thumb_h, max_scroll)

        btn_y = body.bottom + gap_h
        rect = pygame.Rect(box.x + int(12 * s), btn_y, box.width - int(24 * s), row_h - int(6 * s))
        self.screen.blit(draw.rounded_rect(rect.width, rect.height, 10 * s, (255, 255, 255, 34 if self._hot(rect) else 16)), rect)
        canvas.rect(self.screen, self.theme.accent, (rect.x, rect.y + int(10 * s), int(5 * s), rect.height - int(20 * s)))
        self.hits.append(Hit(rect, self._close_whats_new))
        font = self._font(31, bold=True)
        self.screen.blit(self._text(tr("whats_new.continue"), font, TEXT), (x, self._text_top(font, rect.centery)))

    def _help_rows(self, width: int) -> list[tuple[str, bool]]:
        body_font = self._font(21)
        rows: list[tuple[str, bool]] = []
        if self.help_tab == 1:
            for version, notes in whats_new.history(__version__):
                rows.append((tr("whats_new.version", version=version), True))
                for note in whats_new.translated(version, notes):
                    rows.extend((line, False) for line in self._wrap_note(note, self._notes_font(21), width - int(24 * self.s)))
                rows.append(("", False))
            return rows
        for heading, paragraph in help_sections():
            rows.append((heading, True))
            rows.extend((line, False) for line in self._wrap(paragraph, body_font, width, 100))
            rows.append(("", False))
        return rows

    def _help_metrics(self) -> tuple[pygame.Rect, pygame.Rect, list[tuple[str, bool]], list[int], int]:
        s = self.s
        width = min(self.w - 2 * self.margin, int(1040 * s))
        height = min(self.h - self.footer_h - int(2 * self.margin), int(766 * s))
        box = pygame.Rect(0, 0, width, height)
        box.center = (self.w // 2, (self.h - self.footer_h) // 2)
        pad = int(38 * s)
        head_h = int(158 * s)  # the title, then the tabs
        foot_h = int(68 * s)  # the button row under the text
        body = pygame.Rect(box.x + pad, box.y + head_h, box.width - 2 * pad, box.height - head_h - foot_h - pad)
        rows = self._help_rows(body.width)
        heights = [int((26 if is_head else 28 if text else 24) * s) for text, is_head in rows]
        return box, body, rows, heights, sum(heights)

    def _help_max_scroll(self) -> int:
        if not hasattr(self, "s"):
            return 0
        _, body, _, _, total = self._help_metrics()
        return max(0, total - body.height)

    def _help_line_h(self) -> int:
        return max(1, int(28 * self.s))

    def _draw_help(self, now: float) -> None:
        s = self.s
        box, body, rows, heights, total = self._help_metrics()
        t = _ease_out((now - self.info_opened) / 0.25) if self.info_opened else 1.0
        shade = self._dim_backdrop(int(155 * t))
        panel = draw.rounded_rect(box.width, box.height, 18 * s, (*PANEL, 250), (78, 62, 55), 1.5 * s)
        self.screen.blit(panel, box)
        self.hits.append(Hit(shade, self._close_overlay, hand=False))
        self.hits.append(Hit(box, lambda: None, hand=False))

        x, y = box.x + int(38 * s), box.y + int(34 * s)
        title_font = self._font(40, bold=True)
        gap, inner, glyph_gap = int(12 * s), int(12 * s), int(8 * s)
        placed: list[tuple[pygame.Rect, pygame.Surface, pygame.Surface, Callable]] = []
        self._draw_brand_title(tr("help.how_to") if self.help_tab == 0 else f"CouchDoom {__version__}", title_font, x, y)
        if sofa := self._sofa(int(96 * s)):
            spot = sofa.get_rect(midright=(box.right - int(38 * s), y + title_font.get_height() // 2))
            self._blit_sofa(sofa, spot, now)
            self.hits.append(Hit(spot, lambda: self._summon_caco(not self._caco), hand=False))  # a secret, so nothing gives it away
        self._draw_help_tabs(box, x, box.y + int(116 * s))
        # The buttons get their own row: beside the title they cut it off in most languages.
        left, buttons_cy = x, box.bottom - int(54 * s)
        logo = self._author_logo()
        faces = [(self.glyphs.get(spec), self._tracked(text, 15, TEXT, tracking=0.15), click) for spec, text, click in self._help_buttons()]
        room = box.width - 2 * int(38 * s) - (logo.get_width() + gap if logo else 0)
        if sum(2 * inner + g.get_width() + glyph_gap + l.get_width() + gap for g, l, _ in faces) > room:
            gap = inner = glyph_gap = int(6 * s)  # with an update waiting, French needs the whole row
        for glyph, label, click in faces:
            rect = pygame.Rect(
                0, 0,
                inner + glyph.get_width() + glyph_gap + label.get_width() + inner,
                max(glyph.get_height(), label.get_height()) + int(12 * s),
            )
            rect.midleft = (left, buttons_cy)
            left = rect.right + gap
            placed.append((rect, glyph, label, click))
        for rect, glyph, label, click in placed:
            # A neutral fill: the face buttons keep their colours and the label stays readable on every theme.
            self.screen.blit(draw.rounded_rect(rect.width, rect.height, 8 * s, KEY_HOT if self._hot(rect) else KEY_IDLE), rect)
            gx = rect.x + inner
            self.screen.blit(glyph, (gx, rect.centery - glyph.get_height() // 2))
            self.screen.blit(label, (gx + glyph.get_width() + glyph_gap, rect.centery - label.get_height() // 2))
            self.hits.append(Hit(rect, click))
        if logo:  # the author's signature, across from the buttons
            spot = logo.get_rect(midright=(box.right - int(38 * s), buttons_cy))
            self.screen.blit(logo, spot)
            by = self._text(tr("help.made_by"), self._font(19), MUTED)
            by_spot = by.get_rect(midright=(spot.left - glyph_gap, buttons_cy))
            if by_spot.left > left:  # four buttons leave no room for the words in some languages; the logo stays
                self.screen.blit(by, by_spot)
            self.hits.append(Hit(spot.inflate(gap, gap), lambda: webbrowser.open(AUTHOR_URL)))

        old_clip = self.screen.get_clip()
        self.screen.set_clip(body)
        line_y = body.y - int(self.help_view)
        body_font = self._notes_font(21) if self.help_tab == 1 else self._font(21)
        for (text, is_head), row_h in zip(rows, heights):
            if line_y + row_h >= body.y and line_y <= body.bottom:
                if text:
                    ink = self._tracked(text, 15, self.theme.label, tracking=0.19) if is_head else self._text(text, body_font, (206, 194, 178))
                    self.screen.blit(ink, (self._line_x(text, ink, body), line_y))
            line_y += row_h
        self.screen.set_clip(old_clip)
        if total > body.height:
            track_x = body.right + int(12 * s)
            thumb_h = max(int(40 * s), int(body.height * body.height / total))
            max_scroll = max(1, total - body.height)
            thumb_y = body.y + int((body.height - thumb_h) * min(1.0, self.help_view / max_scroll))
            self.screen.blit(draw.rounded_rect(max(2, int(4 * s)), body.height, 2 * s, (255, 255, 255, 18)), (track_x, body.y))
            track = pygame.Rect(track_x, body.y, max(2, int(4 * s)), body.height)
            self.screen.blit(draw.rounded_rect(track.width, thumb_h, 2 * s, TEXT if self._bar_lit("help", track) else MUTED), (track_x, thumb_y))
            self._scrollbar("help", track, thumb_h, max_scroll)

    @staticmethod
    def _line_x(text: str, ink: pygame.Surface, body: pygame.Rect) -> int:
        """Arabic reads from the right edge."""
        return body.right - ink.get_width() if any(is_arabic(ch) for ch in text) else body.x

    def _draw_help_tabs(self, box: pygame.Rect, x: int, cy: int) -> None:
        """The guide and the release notes, switched like the info sheet's tabs."""
        s = self.s
        pad_mode = self.input.pad_mode
        font = self._font(17, bold=True)

        def hit(width: int, click: Callable[[], None]) -> bool:
            area = pygame.Rect(x - int(10 * s), cy - int(20 * s), width + int(20 * s), int(40 * s))
            self.hits.append(Hit(area, click))
            if hot := self._hot(area):
                self.screen.blit(draw.rounded_rect(area.width, area.height, 8 * s, (255, 255, 255, 20)), area)
            return hot

        for side, action in (("left", Action.PREV_SECTION), ("right", Action.NEXT_SECTION)):
            glyph = self.glyphs.get({"left": "LB", "right": "RB"}[side] if pad_mode else f"KEY:{side.upper()}")
            if side == "right":
                x -= int(8 * s)
            hit(glyph.get_width(), self._act(action))
            self.screen.blit(glyph, (x, cy - glyph.get_height() // 2))
            x += glyph.get_width() + int(20 * s)
            if side == "right":
                break
            for i, name in enumerate((tr("menu.help"), tr("update.whats_new"))):
                name = name.upper()
                active = i == self.help_tab
                width = self._tracked(name, 17, TEXT, tracking=0.16).get_width()
                lit = hit(width, lambda i=i: self._set_help_tab(i))
                self.screen.blit(self._tracked(name, 17, TEXT if active or lit else DIM, tracking=0.16), (x, self._text_top(font, cy)))
                if active:
                    canvas.rect(self.screen, self.theme.accent, (x, cy + int(18 * s), width, max(2, int(3 * s))))
                x += width + int(30 * s)
        line_y = cy + int(24 * s)
        canvas.rect(self.screen, (44, 37, 34), (box.x + int(38 * s), line_y, box.width - 2 * int(38 * s), max(1, int(s))))

    def _sofa(self, width: int) -> pygame.Surface | None:
        """CouchDoom's mark on its own, without the icon's tile."""
        name = "caco-sofa.svg" if self._caco else "sofa.svg"
        key = (name, width)
        if key not in self._text_cache:
            try:
                image = pygame.image.load_sized_svg(str(ASSET_DIR / name), (width, width))
            except (pygame.error, OSError, ValueError):
                return None
            self._text_cache[key] = image.convert_alpha()
        return self._text_cache[key]

    def _author_logo(self, size: int = 32) -> pygame.Surface | None:
        key = ("author-logo", size, self.s)
        if key not in self._text_cache:
            height = max(1, int(size * self.s))
            try:  # rasterized at the size drawn, so it stays sharp; the box is wide enough that height decides
                image = pygame.image.load_sized_svg(str(ASSET_DIR / "krisenigma.svg"), (height * 8, height))
            except (pygame.error, OSError, ValueError):
                return None
            self._text_cache[key] = image.convert_alpha()
        return self._text_cache[key]

    def _draw_brand_title(self, text: str, font: pygame.font.Font, x: int, y: int) -> None:
        """A heading with "CouchDoom" in the logo's face and colours; the rest keeps the UI font, which has every script."""
        brand = self._font(42, brand=True)
        before, name, after = text.partition("CouchDoom")
        parts = [(before, font, TEXT), ("Couch" if name else "", brand, TEXT), ("Doom" if name else "", brand, self.theme.accent),
                 (after, font, TEXT)]
        if any(is_arabic(ch) for ch in text):  # right to left: the name that ends the sentence sits on its left
            parts = [parts[3], parts[1], parts[2], parts[0]]
        baseline = y + font.get_ascent()
        for part, face, color in parts:  # the sentence's own spaces stay, so a suffix stays attached to the name
            if part:
                self.screen.blit(self._text(part, face, color), (x, baseline - face.get_ascent()))
                x += face.size(part)[0]

    def _draw_osk(self, now: float) -> None:
        s = self.s
        gap, pad = int(8 * s), int(30 * s)
        cols = max(len(r) for r in OSK_ROWS)
        # Docked over the details column so the list, and what matches, stays in view while typing.
        column = pygame.Rect(self.list_edge, 0, self.w - self.list_edge, self.h - self.footer_h)
        cell_w = min(int(76 * s), (column.width - 2 * self.margin - 2 * pad - (cols - 1) * gap) // cols)
        cell_h = min(int(64 * s), int(cell_w * 0.85))
        grid_w = cols * cell_w + (cols - 1) * gap
        grid_h = len(OSK_ROWS) * cell_h + (len(OSK_ROWS) - 1) * gap
        field_h = int(78 * s)
        box = pygame.Rect(0, 0, grid_w + 2 * pad, field_h + grid_h + 2 * pad)
        box.midbottom = (column.centerx, column.bottom - int(24 * s))

        self.screen.fill((125, 125, 125), column, special_flags=pygame.BLEND_MULT)
        shade = pygame.Rect(0, 0, self.w, self.h - self.footer_h)
        self.screen.blit(draw.rounded_rect(box.width, box.height, 18 * s, (*PANEL, 248), (78, 62, 55), 1.5 * s), box)
        self.hits.append(Hit(shade, self._act(Action.DONE), hand=False))  # click outside: done, keep the filter
        self.hits.append(Hit(box, lambda: None, hand=False))

        fx, fy = box.x + pad, box.y + pad
        self.screen.blit(self._tracked(tr("hint.search"), 16, self.theme.label, tracking=0.22), (fx, fy))
        font, at, start = self._font(34), self._caret(), 0
        bar = max(2, int(2 * s))
        while start < at and font.size(self.filter[start:at])[0] > grid_w - bar:
            start += 1  # a long search scrolls so the cursor stays in the field
        field = self._text(self._fit(self.filter[start:], font, grid_w), font, TEXT)
        self.screen.blit(field, (fx, fy + int(22 * s)))
        if int(now * 2) % 2 == 0:
            canvas.rect(self.screen, TEXT, (fx + font.size(self.filter[start:at])[0], fy + int(22 * s), bar, font.get_height()))
        canvas.rect(self.screen, self.theme.accent, (fx, fy + field_h - int(12 * s), grid_w, max(2, int(3 * s))))

        gy = fy + field_h
        pop = 1 + 0.07 * _ease_out((now - self.osk_moved) / 0.14)
        # Light accents (teal, green, gold) wash out light lettering on the selected key.
        on_accent = max((TEXT, PANEL), key=lambda ink: contrast_ratio(ink, self.theme.accent))
        for r, row in enumerate(OSK_ROWS):
            row_cell_w = (grid_w - (len(row) - 1) * gap) // len(row)
            for c, key in enumerate(row):
                rect = pygame.Rect(fx + c * (row_cell_w + gap), gy + r * (cell_h + gap), row_cell_w, cell_h)
                self.hits.append(Hit(rect.inflate(gap, gap), lambda r=r, c=c: self._osk_click(r, c), lambda r=r, c=c: self._osk_hover(r, c)))
                selected = [r, c] == self.osk
                if selected:
                    big = rect.inflate(int(rect.width * (pop - 1)), int(rect.height * (pop - 1)))
                    self.screen.blit(draw.rounded_rect(big.width, big.height, 9 * s, self.theme.accent), big)
                else:
                    self.screen.blit(draw.rounded_rect(rect.width, rect.height, 9 * s, KEY_IDLE), rect)
                if len(key) == 1:
                    t = self._text(key, self._font(30, bold=True), on_accent if selected else MUTED)
                else:
                    t = self._tracked(tr(OSK_LABELS[key]), 15, on_accent if selected else (self.theme.label if key == "DONE" else MUTED), tracking=0.15)
                ink = t.get_bounding_rect()
                self.screen.blit(t, (rect.centerx - ink.centerx, rect.centery - ink.centery))

    # ---------- info sheet ----------

    def _info_tabs(self) -> list[int]:
        """The ENDOOM tab only exists for games and mods with a screen of their own."""
        return [0, ENDOOM_TAB] if self.endooms.get(self.current) else [0]

    def _ready_tube(self, endoom: Endoom, room: tuple[int, int]) -> Tube:
        """The monitor for this ENDOOM screen. A worker thread draws it, so it may still be missing parts."""
        tube = self._tube
        resizing = tube is not None and tube.room != room and (self._tube_job is None or self._tube_job.done())
        if tube is None or tube.endoom is not endoom or resizing:
            tube = self._tube = Tube(endoom, room)
            self._tube_job = self.art_pool.submit(tube.render)
        elif self._tube_job is not None and self._tube_job.done():
            self._tube_job.result()
            self._tube_job = None
        return tube

    def _draw_tube(self, tube: Tube, pos: tuple[int, int], alpha: float, now: float) -> None:
        """The monitor switching on, then its picture with any blinking text."""
        if tube.dark is None:
            return
        if tube.shown and self._tube_on_at is None:
            self._tube_on_at = now
        t = now - self._tube_on_at if self._tube_on_at is not None else -1.0
        if t < TUBE_SECONDS:
            self._blit_faded(tube.dark, pos, alpha)
        if t < 0:
            return
        opened = max(0.0, min(1.0, (t - TUBE_LINE_SECONDS) / TUBE_OPEN_SECONDS))
        glow = max(0.0, min(1.0, (t - TUBE_LINE_SECONDS - TUBE_OPEN_SECONDS) / TUBE_GLOW_SECONDS))
        glass = tube.glass.move(pos)
        if 0 < opened and glow < 1:
            area = pygame.Rect(0, 0, glass.width, max(2, int(glass.height * _ease_out(opened))))
            area.center = glass.center
            self._blit_stretched(tube.lit, area, alpha)
        if glow > 0:
            shown = tube.shown[int(t / BLINK_SECONDS) % len(tube.shown)]
            self._blit_faded(shown, pos, alpha * glow)
        if opened < 1:
            line = pygame.Rect(0, 0, max(2, int(glass.width * _ease_out(t / TUBE_LINE_SECONDS))), tube.spark.get_height())
            line.center = glass.center
            self._blit_stretched(tube.spark, line, alpha * (1 - opened))

    def _blit_faded(self, surf: pygame.Surface, pos: tuple[int, int], alpha: float) -> None:
        surf.set_alpha(int(255 * alpha))
        self.screen.blit(surf, pos)

    def _blit_stretched(self, surf: pygame.Surface, area: pygame.Rect, alpha: float) -> None:
        if isinstance(self.screen, canvas.Canvas):
            self.screen.blit_scaled(surf, surf.get_rect(), area, alpha)
        else:
            self._blit_faded(pygame.transform.scale(surf, area.size), area.topleft, alpha)

    def _info_layout(self) -> tuple[pygame.Rect, pygame.Rect]:
        """Sheet rect in screen space, body rect relative to the sheet."""
        s = self.s
        x = int(self.w * 0.5)
        sheet = pygame.Rect(x, self.margin, self.w - self.margin - x, self.h - self.footer_h - int(24 * s) - self.margin)
        pad, header_h = int(36 * s), int(92 * s)
        body = pygame.Rect(pad, header_h + int(18 * s), sheet.width - 2 * pad - int(18 * s), sheet.height - header_h - int(18 * s) - pad)
        return sheet, body

    def _info_font(self) -> pygame.font.Font:
        """Largest mono size that fits the readme's own width (80-100 columns), so its layout survives."""
        cols = 80
        readme = self.readmes.get(self.current) if self.info_tab == 0 else None
        if readme:
            if readme.width is None:
                # A couple of runaway lines shouldn't shrink the whole text; let those wrap.
                lengths = sorted(len(line) for line in readme.shown.split("\n"))
                readme.width = lengths[int(len(lengths) * 0.98)] if lengths else 0
            cols = min(100, max(cols, readme.width))
        width = self._info_layout()[1].width
        for size in range(19, 13, -1):
            font = self._font(size, mono=True)
            if font.size("M")[0] * cols <= width:
                return font
        return self._font(14, mono=True)

    def _info_line_h(self) -> int:
        return int(self._info_font().get_linesize() * 1.12)

    def _info_visible_lines(self) -> int:
        return max(1, self._info_layout()[1].height // self._info_line_h())

    def _info_content(self) -> list[str]:
        mono = self._info_font()
        body = self._info_layout()[1]
        per_line = max(20, body.width // max(1, mono.size("M")[0]))
        key = (self.current, self.info_tab, per_line, self.current in self.readmes)
        if self.info_lines[0] == key:
            return self.info_lines[1]
        if self.info_tab == 0:
            readme = self.readmes.get(self.current)
            lines = _wrap_mono(readme.shown, per_line) if readme else []
        else:
            lines = []  # ENDOOM is drawn as a picture and never scrolls
        self.info_lines = (key, lines)
        return lines

    def _info_max_scroll(self) -> float:
        return float(max(0, len(self._info_content()) - self._info_visible_lines()))

    def _drop_tube(self) -> None:
        self._tube = self._tube_job = self._tube_on_at = None

    def _prepare_tube(self, now: float) -> None:
        """Draws the selected game's monitor once the selection has rested, so its info sheet opens with it ready."""
        endoom = getattr(self, "endooms", {}).get(self.current)
        tube = getattr(self, "_tube", None)
        if tube is not None and tube.endoom is not endoom:
            self._drop_tube()
        rested = now - getattr(self, "_last_activity", now) >= TUBE_REST_SECONDS
        if endoom and rested and not self._attract_active:
            self._ready_tube(endoom, self._tube_room())

    def _tube_room(self) -> tuple[int, int]:
        """The sheet's body, and the scrollbar's space too: there is none here, so the monitor sits centred."""
        rect, body = self._info_layout()
        return rect.width - 2 * body.x, body.height

    def _draw_info(self, now: float) -> None:
        s = self.s
        rect, body = self._info_layout()
        t = _ease_out((now - self.info_opened) / INFO_SLIDE_SECONDS)

        shade = self._dim_backdrop(int(150 * t))
        self.hits.append(Hit(shade, self._close_overlay, hand=False))  # click outside the sheet closes it
        self.hits.append(Hit(rect, lambda: None, hand=False))

        # The sheet is composed into one surface, then faded and slid in. Composing it is a half-screen allocation,
        # every visible line blitted and, on the GPU canvas, a fresh texture upload, so it is only redone when
        # something on it moved: at rest, and while it slides open, the last one is shown again.
        tabs = self._info_tabs()
        endoom = self.endooms.get(self.current)
        lines = self._info_content()
        scroll_key: tuple = ()
        hot = tuple(self.hot_rect) if self.hot_rect and rect.contains(self.hot_rect) else None
        if not (self.info_tab == ENDOOM_TAB and endoom) and lines:
            line_h = self._info_line_h()
            first = int(self.info_view)
            ink = (self.info_view - first) * line_h
            grabbed = self.drag is not None and self.drag[0] == "info"
            scroll_key = (first, math.floor(ink), math.ceil(ink), line_h, self._info_max_scroll(), grabbed)
        key = (rect.topleft, rect.size, body.topleft, body.size, s, tuple(tabs), self.info_tab, self.input.pad_mode,
               self.glyphs.family, current_language(), self.theme.accent, self.current, id(endoom), id(lines),
               self.current in self.readmes, scroll_key, hot)
        cached = getattr(self, "_info_sheet", None)
        if cached is None or cached[0] != key:
            hits: list[Hit] = []
            bars: list[tuple] = []
            sheet = self._compose_info_sheet(rect, body, tabs, endoom, lines, hits, bars)
            cached = self._info_sheet = (key, sheet, hits, bars)
        _, sheet, hits, bars = cached
        self.hits.extend(hits)
        for bar in bars:
            self._scrollbar(*bar)
        sheet.set_alpha(int(255 * t))
        at = (rect.x + int(60 * s * (1 - t)), rect.y)
        self.screen.blit(sheet, at)
        on_tube = endoom and self.info_tab == ENDOOM_TAB
        if endoom:  # drawn ahead of its tab
            tube = self._ready_tube(endoom, self._tube_room())
            if on_tube:
                w, h = tube.size
                self._draw_tube(tube, (at[0] + (rect.width - w) // 2, at[1] + body.y + (body.height - h) * 2 // 5), t, now)

    def _compose_info_sheet(self, rect: pygame.Rect, body: pygame.Rect, tabs: list[int], endoom, lines: list[str],
                            hits: list[Hit], bars: list[tuple]) -> pygame.Surface:
        """The info sheet's pixels, with the clickable areas and scrollbar it puts on screen."""
        s = self.s
        sheet = draw.rounded_rect(rect.width, rect.height, 18 * s, (*PANEL, 250), (78, 62, 55), 1.5 * s).copy()
        pad = int(36 * s)
        tab_cy = int(48 * s)
        pad_mode = self.input.pad_mode
        left = self.glyphs.get("LB" if pad_mode else "KEY:LEFT")
        right = self.glyphs.get("RB" if pad_mode else "KEY:RIGHT")
        band = int(36 * s)

        def tab_hit(x0: int, width: int, click: Callable[[], None]) -> bool:
            """Record a clickable area in the tab row; lights it and says so when the pointer is over it."""
            area = pygame.Rect(rect.x + x0 - int(10 * s), rect.y + tab_cy - band, width + int(20 * s), 2 * band)
            hits.append(Hit(area, click))
            if hot := self._hot(area):
                pill = area.move(-rect.x, -rect.y).inflate(0, -int(26 * s))
                sheet.blit(draw.rounded_rect(pill.width, pill.height, 8 * s, (255, 255, 255, 20)), pill)
            return hot

        x = pad
        if len(tabs) > 1:
            tab_hit(x, left.get_width(), self._act(Action.PREV_SECTION))
            sheet.blit(left, (x, tab_cy - left.get_height() // 2))
            x += left.get_width() + int(22 * s)
        tab_font = self._font(20, bold=True)
        for i in tabs:
            name = info_tabs()[i]
            active = i == self.info_tab
            label = self._tracked(name, 20, TEXT if active else DIM, tracking=0.16)
            if tab_hit(x, label.get_width(), lambda i=i: self._set_info_tab(i)) and not active:
                label = self._tracked(name, 20, TEXT, tracking=0.16)
            sheet.blit(label, (x, self._text_top(tab_font, tab_cy)))
            if active:
                pygame.draw.rect(sheet, self.theme.accent, (x, tab_cy + int(22 * s), label.get_width(), max(2, int(3 * s))))
            x += label.get_width() + int(34 * s)
        x -= int(12 * s)
        if len(tabs) > 1:
            tab_hit(x, right.get_width(), self._act(Action.NEXT_SECTION))
            sheet.blit(right, (x, tab_cy - right.get_height() // 2))

        # Opaque: draw.line on an alpha surface replaces pixels instead of blending, which would punch a see-through stripe.
        pygame.draw.line(sheet, (44, 37, 34), (pad, int(92 * s)), (rect.width - pad, int(92 * s)), max(1, int(s)))

        if self.info_tab == ENDOOM_TAB and endoom:
            pass  # the monitor moves, so it's drawn over the sheet
        elif not lines:
            msg = tr("info.looking") if self.info_tab == 0 and self.current not in self.readmes else tr("info.no_readme")
            sheet.blit(self._text(msg, self._font(24), MUTED), body.topleft)
        else:
            mono = self._info_font()
            line_h = self._info_line_h()
            first = int(self.info_view)
            frac = self.info_view - first
            sheet.set_clip(body)
            color = (214, 204, 190)
            for n in range(first, min(len(lines), first + self._info_visible_lines() + 2)):
                if lines[n].strip():
                    y = body.y + int((n - first - frac) * line_h)
                    sheet.blit(self._text(lines[n], mono, color), (body.x, y))
            sheet.set_clip(None)
            max_scroll = self._info_max_scroll()
            if max_scroll > 0:
                track_x = body.right + int(12 * s)
                tw = max(2, int(4 * s))
                thumb_h = max(int(40 * s), int(body.height * self._info_visible_lines() / len(lines)))
                thumb_y = body.y + int((body.height - thumb_h) * min(1.0, self.info_view / max_scroll))
                grabbed = self._bar_lit("info", pygame.Rect(rect.x + track_x, rect.y + body.y, tw, body.height))
                sheet.blit(draw.rounded_rect(tw, body.height, tw / 2, (255, 255, 255, 18)), (track_x, body.y))
                sheet.blit(draw.rounded_rect(tw, thumb_h, tw / 2, TEXT if grabbed else MUTED), (track_x, thumb_y))
                bars.append(("info", pygame.Rect(rect.x + track_x, rect.y + body.y, tw, body.height), thumb_h, max_scroll))
        return sheet

    def _track_song(self, now: float) -> None:
        """Notes the title track as it changes: its name and artist, or the game it's from when the file has neither."""
        playing = getattr(self.music, "playing", None) if self.music else None
        if playing != self._song_seen:
            self._song_seen = playing
            if playing is not None:
                song = _song_credit(self.music.song, self.music.archive, self.opts.presets)
                self._song_card = SongCard(song, self._attract_theme() if self._attract_active else None, now)
            elif self._song_card is not None:  # moved on: leave with the track
                self._song_card.left = now
        card = self._song_card
        if card is not None and card.left is not None and now - card.left >= SONG_LEAVE_SECONDS:
            self._song_card = None

    def _attract_theme(self) -> Theme:
        slide = self._attract_curr
        info = self._attract_info.get(slide.idx) if slide is not None else None
        return theme_for_palette(self._current_palette_key()) or (info[1] if info else HOUSE)

    def _draw_song_line(self, now: float) -> None:
        """The track in one line at the end of the footer, for as long as attract mode shows its card."""
        card = self._song_card
        if card is None or now - card.born >= SONG_CARD_SECONDS:
            return
        s = self.s
        icon, right = int(36 * s), self.w - self.margin
        room = right - self._footer_end - int(40 * s) - icon
        if room < int(120 * s):
            return  # long button names, or a narrow window
        key = (card.song, s, room)
        cached = getattr(self, "_song_line", None)
        if cached is None or cached[0] != key:
            cached = self._song_line = (key, self._song_line_surface(card.song, room))
        surf = cached[1]
        alpha = int(255 * card.shown(now))
        surf.set_alpha(alpha)
        cy = self.h - self.footer_h // 2
        x = right - surf.get_width()
        self.screen.blit(surf, (x, cy - surf.get_height() // 2))
        self._draw_song_bars(x - icon, cy + int(10 * s), int(22 * s), tuple(self.theme.label), alpha, now)

    def _song_line_surface(self, song: tuple[str, str], room: int) -> pygame.Surface:
        """Title and artist side by side. What doesn't fit gets a little smaller, and then loses the artist of a named
        track, or the words that stand in for a name."""
        title, credit = song
        for size in (23, 22, 21, 20):
            font = self._font(size)
            parts = [self._text(title or tr("menu.music"), font, TEXT)]
            if credit:
                parts.append(self._text(" · " + credit, font, MUTED))
            if credit == known.AUTHOR_ALIAS and (logo := self._author_logo(size + 1)):  # easter egg, as on the card
                parts += [self._text(" AKA ", font, MUTED), logo]
            if sum(part.get_width() for part in parts) <= room:
                break
        else:
            font = self._font(23)
            whole = f"{title} · {credit}"
            if title and credit and font.size(whole)[0] <= room:
                parts = [self._text(title, font, TEXT), self._text(" · " + credit, font, MUTED)]
            else:
                parts = [self._text(self._fit(title or credit, font, room), font, TEXT if title else MUTED)]
        line = pygame.Surface((sum(part.get_width() for part in parts), max(part.get_height() for part in parts)), pygame.SRCALPHA)
        x = 0
        for part in parts:
            line.blit(part, (x, (line.get_height() - part.get_height()) // 2))
            x += part.get_width()
        return line

    def _draw_song_card(self, now: float) -> None:
        """Attract mode has no footer: a card in the corner names the track as it starts, then leaves."""
        card = self._song_card
        if card is None or card.theme is None or now - card.born >= SONG_CARD_SECONDS:
            return
        age = now - card.born
        s = self.s
        title, credit = card.song[0] or tr("menu.music"), card.song[1]
        theme = card.theme
        key = (title, credit, theme, s)
        cached = getattr(self, "_song_surface", None)
        if cached is None or cached[0] != key:
            font, small = self._font(26), self._font(21)
            lines = [self._text(self._fit(title, font, int(self.w * 0.3)), font, TEXT)]
            if credit:
                lines.append(self._text(self._fit(credit, small, int(self.w * 0.3)), small, MUTED))
            pad_x, pad_y, icon_w = int(24 * s), int(14 * s), int(24 * s)
            if credit == known.AUTHOR_ALIAS and (logo := self._author_logo(24)):  # easter egg: CouchDoom's author wrote it
                lines.append(self._signed("AKA", small, logo))
            text_h = sum(line.get_height() for line in lines)
            w = pad_x * 2 + icon_w + int(16 * s) + max(line.get_width() for line in lines)
            surf = draw.rounded_rect(w, text_h + 2 * pad_y, 12 * s, (*_mix(theme.bg_bottom, (0, 0, 0), 0.35), 230), _mix(theme.bg_bottom, theme.accent, 0.4), 1.2 * s).copy()
            y = pad_y
            for line in lines:
                surf.blit(line, (pad_x + icon_w + int(16 * s), y))
                y += line.get_height()
            cached = self._song_surface = (key, surf)
        surf = cached[1]
        alpha = int(255 * card.shown(now))
        surf.set_alpha(alpha)
        x = self.w - self.margin - surf.get_width()
        y = self.margin - int(14 * s * (1 - _ease_out(age / 0.3)))
        self.screen.blit(surf, (x, y))
        tall = int(26 * s)
        self._draw_song_bars(x + int(24 * s), y + surf.get_height() // 2 + tall // 2, tall, tuple(theme.label), alpha, now)

    def _draw_song_bars(self, left: int, base: int, tall: int, color: tuple, alpha: int, now: float) -> None:
        """Three bars that move with the music, standing on `base`."""
        s = self.s
        bar_w, gap = max(2, int(5 * s)), max(1, int(4 * s))
        for n, speed in enumerate((7.3, 9.1, 6.1)):
            level = 0.35 + 0.65 * abs(math.sin(now * speed / 2 + n * 1.7))
            bar = self._song_bar(bar_w, max(2, int(tall * round(8 * level) / 8)), color)
            bar.set_alpha(alpha)
            self.screen.blit(bar, (left + n * (bar_w + gap), base - bar.get_height()))

    def _signed(self, text: str, font: pygame.font.Font, logo: pygame.Surface) -> pygame.Surface:
        """A line of text followed by the author's logo, with a little air above."""
        label, gap, air = self._text(text, font, MUTED), int(10 * self.s), int(8 * self.s)
        h = max(label.get_height(), logo.get_height())
        line = pygame.Surface((label.get_width() + gap + logo.get_width(), h + air), pygame.SRCALPHA)
        line.blit(label, (0, air + (h - label.get_height()) // 2))
        line.blit(logo, (label.get_width() + gap, air + (h - logo.get_height()) // 2))
        return line

    def _song_bar(self, w: int, h: int, color: tuple) -> pygame.Surface:
        bars = getattr(self, "_song_bars", None)
        if bars is None or bars[0] != color:
            bars = self._song_bars = (color, {})
        if (w, h) not in bars[1]:
            bars[1][w, h] = draw.rounded_rect(w, h, w / 2, color).copy()
        return bars[1][w, h]

    def _draw_toast(self, now: float) -> None:
        if not self.toast:
            return
        age = now - self.toast.born
        if age > self.toast.ttl:
            self.toast = None
            return
        s = self.s
        alpha = min(1.0, age / 0.15) * min(1.0, (self.toast.ttl - age) / 0.6)
        # Composed once per toast and size, not every frame: a new surface each frame is a new GPU texture each frame.
        key = (self.toast.text, tuple(self.toast.color), s)
        cached = getattr(self, "_toast_surface", None)
        if cached is None or cached[0] != key:
            t = self._text(self.toast.text, self._font(26), TEXT)
            dot = draw.disc(max(4, int(10 * s)), self.toast.color)
            pad_x, pad_y = int(24 * s), int(16 * s)
            w = dot.get_width() + int(14 * s) + t.get_width() + 2 * pad_x
            h = t.get_height() + 2 * pad_y
            surf = draw.rounded_rect(w, h, 12 * s, (*PANEL, 240), (70, 56, 50), 1.2 * s).copy()
            surf.blit(dot, (pad_x, (h - dot.get_height()) // 2))
            surf.blit(t, (pad_x + dot.get_width() + int(14 * s), self._text_top(self._font(26), h / 2)))
            cached = self._toast_surface = (key, surf)
        surf = cached[1]
        surf.set_alpha(int(255 * alpha))
        slide = int(14 * s * (1 - _ease_out(age / 0.25)))
        self.screen.blit(surf, (self.w - self.margin - surf.get_width(), self.margin - slide))

    # ---------- loop ----------

    def run(self) -> int:
        clock = pygame.time.Clock()
        self._fps_clock = clock if show_fps(getattr(getattr(self, "state", None), "show_fps", False)) else None
        self._fps_hz = 0
        if sys.getswitchinterval() > 0.001:
            sys.setswitchinterval(0.001)  # quick GIL handoff so background music/art work never delays a frame
        try:
            self._focused = bool(pygame.key.get_focused())
        except pygame.error:
            self._focused = True
        last = time.monotonic()
        try:
            while self.running:
                now = time.monotonic()
                if self.quit_at is not None and now >= self.quit_at:
                    self.running = False
                    break
                dt = now - last
                last = now
                if dt >= ASLEEP_SECONDS:
                    self._last_activity = now  # Windows' clock runs on during sleep, and that is not idle time either
                mode = getattr(self, "mode", None)

                events, self._carried = [*getattr(self, "_carried", ()), *pygame.event.get()], []
                for event in events:
                    if self._back_from_game:
                        break  # the rest came with the press that launched the game
                    if event.type in FOCUS_GAINED_EVENTS:
                        self._focused, self._focused_at = True, now
                    elif event.type in FOCUS_LOST_EVENTS:
                        self._focused = False
                    if getattr(self, "_attract_active", False):
                        if self._on_window_event(event):
                            continue
                        if _attract_wakes(event) and not self._attract_click_blocked(event):
                            self._last_activity = now
                            self._exit_attract(now, f"wake event {pygame.event.event_name(event.type)}")
                            continue  # swallow the wake press so waking the TV never launches a game
                        if event.type == pygame.DROPFILE:
                            self._exit_attract(now, "drop file")
                            self._on_drop(Path(event.file))
                            continue
                        if event.type not in MOUSE_EVENTS and event.type != pygame.KEYDOWN:
                            self.input.handle(event, now)
                        continue
                    if _wakes(event):
                        self._last_activity = now
                    if self._on_window_event(event):
                        continue
                    if event.type == pygame.DROPFILE:
                        self._on_drop(Path(event.file))
                        continue
                    actions = self.input.handle(event, now)
                    if event.type == pygame.KEYUP and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        self._alt_enter_held = False
                    if event.type == pygame.KEYUP and event.key in (pygame.K_LCTRL, pygame.K_RCTRL):
                        self._release_ctrl(event.key, jump=now >= self.ignore_until)
                        continue
                    if now < self.ignore_until:
                        continue
                    if event.type in MOUSE_EVENTS:
                        self._on_mouse(event, now)
                        continue
                    if self.mouse_on and (actions or event.type == pygame.KEYDOWN):
                        self._mouse_off()
                    if event.type == pygame.KEYDOWN and self._on_key(event):
                        continue
                    if event.type == pygame.TEXTINPUT:
                        self._on_text(event.text, now)
                        continue
                    for action in actions:
                        self._on_action(action, now)
                        if not self.running:
                            break
                if now >= self.ignore_until:
                    for action in self.input.update(now):
                        self._last_activity = now
                        if self.mouse_on:
                            self._mouse_off()
                        self._on_action(action, now, repeat=True)
                if self._back_from_game:
                    # `now` is from before the game: used any further, the whole session would count as idle time
                    # and attract mode would start at once.
                    self._back_from_game = False
                    last = time.monotonic()
                    continue

                self.tick(now, dt)
                if getattr(self, "mode", None) != mode:
                    self._last_activity = now  # a notice or sheet opened on its own: let it animate in smoothly
                if self.hidden:
                    clock.tick(HIDDEN_FPS)  # minimized: keep music, art and update checks moving without painting
                    continue
                self._note_fps_target(self.refresh_hz)  # as many presents as the display takes; motion is in dt
                self._draw(now)
                self._flip()
                if self._attract_active:
                    clock.tick(self._frame_cap())
                elif self._settled(now):
                    self._idle_wait(now)
                else:
                    clock.tick(self._frame_cap())
            log.write("closed", "Normal exit.")  # a log that ends without this ended in a crash or was killed
        finally:
            self._flush_window_size(force=True)
            self.art_pool.shutdown(wait=False, cancel_futures=True)
            if self.update_pool:
                self.update_pool.shutdown(wait=False, cancel_futures=True)
            if self.music:
                self.music.shutdown()
            self._close_window()
            pygame.quit()
            if self.update_handoff:
                os._exit(0)  # Py_Finalize is where the Intel quit abort happens; the helper only needs us gone
        return 0

    def _settled(self, now: float) -> bool:
        """Nothing on screen is moving, nothing was touched for a moment, and nothing is about to change."""
        if not getattr(self, "_idle_fps", 0) or self.hidden or self.quit_at is not None:
            return False
        if getattr(self, "_attract_active", False) or getattr(self, "_attract_fade_out", None) is not None:
            return False
        if now - getattr(self, "_last_activity", now) < IDLE_AFTER_SECONDS:
            return False
        if getattr(self.input, "_held", None) or getattr(self.input, "left_y", 0) or getattr(self.input, "right_y", 0):
            return False  # a held direction repeats on a timer; a tilted stick scrolls
        if self.toast is not None or self.drag is not None or self.theme_from is not None:
            return False
        card = getattr(self, "_song_card", None)
        if card is not None and now - card.born < SONG_CARD_SECONDS:
            return False  # its bars move, and it fades
        if self.menu_status and now - self.menu_status_at < 2.0:
            return False  # "Refreshed" fades out
        if self.art_jobs or self.art_render_jobs or self.logo_render_jobs or getattr(self, "_wall_job", None) is not None:
            return False  # art is on its way, and fades in when it lands
        if len(self.art_layers) > 1 or (self.art_layers and now - self.art_layers[-1][2] < ART_FADE_SECONDS):
            return False
        if self.rows:
            if abs(self.scroll - self._target_scroll()) > 0.5 or abs(self.bar_y - self.row_y[self._sel_row()]) > 0.5:
                return False
        if self.mode == "info" and abs(self.info_view - self.info_scroll) > 0.01:
            return False
        if self.mode == "info" and self.info_tab == ENDOOM_TAB and self.endooms.get(self.current):
            if self._tube_on_at is None or now - self._tube_on_at < TUBE_SECONDS:
                return False  # the monitor is switching on
        if self.mode == "help" and abs(self.help_view - self.help_scroll) > 0.5:
            return False
        if self.mode == "whatsnew" and abs(getattr(self, "whats_new_view", 0.0) - getattr(self, "whats_new_scroll", 0.0)) > 0.5:
            return False
        return True

    def _idle_wait(self, frame_start: float) -> None:
        """Sleep out the rest of an idle frame in SDL's event wait, so input still gets the next frame at once.
        Events seen here are handled by the next iteration, in order."""
        deadline = frame_start + 1 / self._idle_fps
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            event = pygame.event.wait(max(1, int(remaining * 1000)))
            if event.type == pygame.NOEVENT:
                return
            self._carried.append(event)
            if _wakes(event):
                return

    def tick(self, now: float, dt: float) -> None:
        screen = getattr(self, "screen", None)
        if isinstance(screen, canvas.Canvas):
            screen.pump_uploads()  # spread texture uploads across frames so they never hitch motion
        self._flush_window_size(now)
        self._poll_whats_new(now)
        self._poll_update(now)
        self._update_art(now)
        self._update_attract(now)
        self._update_music(now)
        if self.mode == "info":
            stick = max(self.input.right_y, self.input.left_y, key=abs) if now >= self.ignore_until else 0.0
            if stick:
                # Squared response: small tilts read line by line, full tilt flies.
                self.info_scroll += stick * abs(stick) * INFO_STICK_LINES_PER_SEC * dt
            self.info_scroll = max(0.0, min(self.info_scroll, self._info_max_scroll()))
            if stick:
                self.info_view = self.info_scroll
            else:
                self.info_view = _approach(self.info_view, self.info_scroll, 18, dt)
        elif self.mode == "whatsnew":
            stick = max(self.input.right_y, self.input.left_y, key=abs) if now >= self.ignore_until else 0.0
            if stick:
                self.whats_new_scroll += stick * abs(stick) * INFO_STICK_LINES_PER_SEC * self._whats_new_line_h() * dt
            self.whats_new_scroll = max(0.0, min(self._whats_new_max_scroll(), self.whats_new_scroll))
            if stick:
                self.whats_new_view = self.whats_new_scroll
            else:
                self.whats_new_view = _approach(self.whats_new_view, self.whats_new_scroll, 18, dt)
        elif self.mode == "help":
            stick = max(self.input.right_y, self.input.left_y, key=abs) if now >= self.ignore_until else 0.0
            if stick:
                self.help_scroll += stick * abs(stick) * INFO_STICK_LINES_PER_SEC * self._help_line_h() * dt
            self.help_scroll = max(0.0, min(self._help_max_scroll(), self.help_scroll))
            if stick:
                self.help_view = self.help_scroll
            else:
                self.help_view = _approach(self.help_view, self.help_scroll, 18, dt)
        if self.rows:
            self.scroll = _approach(self.scroll, self._target_scroll(), 14, dt)
            self.bar_y = _approach(self.bar_y, self.row_y[self._sel_row()], 20, dt)
