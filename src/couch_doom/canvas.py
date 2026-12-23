"""GPU stand-in for the window surface.

The UI is drawn as a pile of cached pygame surfaces. On a software window surface every frame re-blends all of
them on the CPU, which costs more than a 120 Hz frame at Retina and 4K sizes. A Canvas takes the same calls,
uploads each surface once as a texture, and lets the GPU do the blending, so a frame costs about the same at any
resolution and refresh rate.

It covers what ui.py does to the screen: blit, fill (plain and BLEND_MULT), clip, copy and the few pygame.draw
shapes, through rect(), lines() and line() below. A surface must not be drawn onto after its first blit to a
Canvas: its texture would go stale. The UI already builds a surface once and then only blits it.
"""
from __future__ import annotations

import ctypes
import sys
import weakref
from collections import OrderedDict
from pathlib import Path

import pygame
from pygame._sdl2 import video

_ZERO, _ONE, _ONE_MINUS_SRC_ALPHA, _ADD = 1, 2, 6, 1  # SDL_BlendFactor / SDL_BlendOperation
_SHAPE_CACHE_SIZE = 256
SUBPIXEL_TEXTURES = 4  # attract mode's last, current and next pictures, and the wall: each fills the screen
# SDL's software renderer is slower than blitting to the window surface, so a machine without a GPU gets the
# surface instead. The dummy video driver only has the software renderer: smoke sets -1 to exercise the canvas.
ACCELERATED = 1
# Renderer failures raise pygame._sdl2.sdl2.error, a RuntimeError that is not a pygame.error.
ERRORS = (pygame.error, RuntimeError)
# SDL's default on Windows is Direct3D 9 (-1 picks it). Direct3D 11 is what the port is measured on. pygame has no
# SDL hint API, so the driver is chosen by its index in get_drivers(); a missing name falls back to SDL's choice.
PREFERRED_DRIVER = {"win32": "direct3d11"}


class _FPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_float), ("y", ctypes.c_float)]


class _SdlColor(ctypes.Structure):
    _fields_ = [("r", ctypes.c_uint8), ("g", ctypes.c_uint8), ("b", ctypes.c_uint8), ("a", ctypes.c_uint8)]


class _GeomVertex(ctypes.Structure):
    _fields_ = [("position", _FPoint), ("color", _SdlColor), ("tex_coord", _FPoint)]


class _SdlRect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("w", ctypes.c_int), ("h", ctypes.c_int)]


class _SdlPixelFormat(ctypes.Structure):
    _fields_ = [("format", ctypes.c_uint32)]


class _SdlSurfaceHead(ctypes.Structure):
    _fields_ = [("flags", ctypes.c_uint32), ("format", ctypes.POINTER(_SdlPixelFormat))]


def driver_index() -> int:
    """Index of the preferred render driver for this platform, or -1 to let SDL choose."""
    want = PREFERRED_DRIVER.get(sys.platform)
    if want:
        for index, info in enumerate(video.get_drivers()):
            if info.name == want:
                return index
    return -1


def vendored_sdl(site_packages: Path) -> Path | None:
    """pygame-ce's Linux wheel puts SDL in `pygame_ce.libs` under a hashed name and loads it privately, so the
    process-wide namespace has no SDL_GetRenderer. `libSDL2-` is that library; `libSDL2_image` and the other
    addons only share the text up to the underscore."""
    directory = Path(site_packages) / "pygame_ce.libs"
    if not directory.is_dir():
        return None
    found = [path for path in directory.iterdir() if path.is_file() and path.name.startswith("libSDL2-")]
    return sorted(found)[0] if found else None


def _windows_sdl_path() -> Path | None:
    """pygame's own SDL2.dll. Loading 'SDL2' by name can pick a second copy bundled elsewhere, which has
    none of pygame's windows or renderer state."""
    path = Path(pygame.__file__).resolve().parent / "SDL2.dll"
    return path if path.is_file() else None


def _sdl_library():
    if sys.platform == "win32":
        path = _windows_sdl_path()
        return ctypes.WinDLL(str(path)) if path is not None else ctypes.WinDLL("SDL2")
    vendored = vendored_sdl(Path(pygame.__file__).resolve().parent.parent)
    if vendored is not None:
        return ctypes.CDLL(str(vendored))
    return ctypes.CDLL(None)


def _sdl_pinned():
    """Same SDL library through ctypes.PyDLL: calls do NOT release the GIL, so a background worker that
    grabs the GIL in that window can't stall the frame thread for a whole chunk."""
    if sys.platform == "win32":
        path = _windows_sdl_path()
        return ctypes.PyDLL(str(path)) if path is not None else ctypes.PyDLL("SDL2")
    vendored = vendored_sdl(Path(pygame.__file__).resolve().parent.parent)
    if vendored is not None:
        return ctypes.PyDLL(str(vendored))
    return ctypes.PyDLL(None)


def driver_name(window: pygame.Window) -> str:
    """The backend SDL actually picked (direct3d11, opengl...) for `window`'s renderer. pygame does not expose it,
    so ask SDL. Only used for the log line, so any failure just reads "unknown".
    """
    try:
        sdl = _sdl_library()

        class RendererInfo(ctypes.Structure):  # SDL_RendererInfo
            _fields_ = [("name", ctypes.c_char_p), ("flags", ctypes.c_uint32), ("num_texture_formats", ctypes.c_uint32),
                        ("texture_formats", ctypes.c_uint32 * 16), ("max_texture_width", ctypes.c_int),
                        ("max_texture_height", ctypes.c_int)]

        sdl.SDL_GetWindowFromID.restype = ctypes.c_void_p
        sdl.SDL_GetWindowFromID.argtypes = [ctypes.c_uint32]
        sdl.SDL_GetRenderer.restype = ctypes.c_void_p
        sdl.SDL_GetRenderer.argtypes = [ctypes.c_void_p]
        sdl.SDL_GetRendererInfo.restype = ctypes.c_int
        sdl.SDL_GetRendererInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(RendererInfo)]
        info = RendererInfo()
        sdl_window = sdl.SDL_GetWindowFromID(window.id)
        if sdl.SDL_GetRendererInfo(sdl.SDL_GetRenderer(sdl_window), ctypes.byref(info)) != 0 or not info.name:
            return "unknown"
        return info.name.decode("ascii", "replace")
    except (AttributeError, OSError, ValueError, TypeError):
        return "unknown"


class Canvas:
    def __init__(self, window: pygame.Window):
        # convert() and convert_alpha() take their format from a window surface, and a window with a renderer has
        # none. A hidden 1x1 window lends its surface for that, and must outlive every convert. utility keeps it
        # out of the Windows and X11 taskbar.
        self.format_window = pygame.Window("CouchDoom", (1, 1), hidden=True, utility=True)
        self.format_window.get_surface()
        try:
            self.renderer = video.Renderer(window, driver_index(), accelerated=ACCELERATED, vsync=True)
        except ERRORS:
            self.format_window.destroy()
            raise
        self.driver = driver_name(window)
        self._textures: weakref.WeakKeyDictionary[pygame.Surface, video.Texture] = weakref.WeakKeyDictionary()
        self._shapes: OrderedDict[tuple, pygame.Surface] = OrderedDict()
        self._clip: pygame.Rect | None = None
        # Sub-pixel pan textures (SDL_RenderGeometry): pygame's Texture.draw truncates float rects, so the
        # attract pan uses SDL's geometry call directly with normalized UVs for true fractional movement.
        self._window_id = window.id
        self._subpixel_ready = False
        self._subpixel_sdl = None
        self._subpixel_renderer = None
        self._subpixel_textures: OrderedDict[int, tuple[pygame.Surface, int]] = OrderedDict()
        self._subpixel_uploading: set[int] = set()
        # Pending strip uploads: [key, tex, view, ptr, row, width, height, pitch]
        self._subpixel_pending: list[list] = []
        self._subpixel_formats: dict[tuple, int] = {}
        self._hint_sdl = None
        self._hint_sdl_checked = False
        # Darkens what's under an alpha shape to (1 - alpha), keeping the colour for an ADD pass to fill in.
        self._cut = video.Renderer.compose_custom_blend_mode((_ZERO, _ONE_MINUS_SRC_ALPHA, _ADD), (_ZERO, _ONE, _ADD))
        self._clear()

    def close(self) -> None:
        """Free textures before the renderer, and the renderer before its window: SDL frees them with the window."""
        self._textures.clear()
        self._shapes.clear()
        self.drop_subpixel()
        self.renderer = None
        if self.format_window is not None:
            self.format_window.destroy()
            self.format_window = None

    # ---------- surface-like queries ----------

    def get_size(self) -> tuple[int, int]:
        return self.renderer.get_viewport().size

    def get_width(self) -> int:
        return self.get_size()[0]

    def get_height(self) -> int:
        return self.get_size()[1]

    def get_rect(self) -> pygame.Rect:
        return pygame.Rect((0, 0), self.get_size())

    def get_clip(self) -> pygame.Rect:
        return self._clip.copy() if self._clip else self.get_rect()

    def set_clip(self, rect) -> None:
        # A clip covering the whole target is no clip. Storing that rect would pin later frames to its size,
        # so growing the window keeps painting into the old corner and leaves the rest black.
        if rect is None:
            self._clip = None
            return
        clipped = pygame.Rect(rect).clip(self.get_rect())
        self._clip = None if clipped == self.get_rect() else clipped

    def copy(self) -> pygame.Surface:
        """What has been drawn this frame, read back from the GPU. Slow: for one-off snapshots only."""
        return self.renderer.to_surface()

    # ---------- drawing ----------

    def _get_hint_sdl(self):
        if not self._hint_sdl_checked:
            self._hint_sdl_checked = True
            try:
                sdl = _sdl_library()
                sdl.SDL_GetHint.restype = ctypes.c_char_p
                sdl.SDL_GetHint.argtypes = [ctypes.c_char_p]
                sdl.SDL_SetHint.restype = ctypes.c_int
                sdl.SDL_SetHint.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
                self._hint_sdl = sdl
            except (AttributeError, OSError, ValueError, TypeError):
                self._hint_sdl = None
        return self._hint_sdl

    def texture(self, surface: pygame.Surface) -> video.Texture:
        tex = self._textures.get(surface)
        if tex is None:
            sdl = self._get_hint_sdl()
            prev = None
            if sdl is not None:
                try:
                    prev = sdl.SDL_GetHint(b"SDL_RENDER_SCALE_QUALITY")
                    sdl.SDL_SetHint(b"SDL_RENDER_SCALE_QUALITY", b"0")
                except (AttributeError, OSError, ValueError, TypeError):
                    sdl = None
            try:
                tex = self._textures[surface] = video.Texture.from_surface(self.renderer, surface)
            finally:
                if sdl is not None:
                    try:
                        sdl.SDL_SetHint(b"SDL_RENDER_SCALE_QUALITY", prev if prev is not None else b"0")
                    except (AttributeError, OSError, ValueError, TypeError):
                        pass
        return tex

    def _subpixel_setup(self) -> bool:
        if self._subpixel_ready:
            return self._subpixel_renderer is not None
        self._subpixel_ready = True
        try:
            sdl = _sdl_pinned()
            sdl.SDL_GetWindowFromID.argtypes = [ctypes.c_uint32]
            sdl.SDL_GetWindowFromID.restype = ctypes.c_void_p
            sdl.SDL_GetRenderer.argtypes = [ctypes.c_void_p]
            sdl.SDL_GetRenderer.restype = ctypes.c_void_p
            sdl.SDL_CreateRGBSurfaceFrom.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
            ]
            sdl.SDL_CreateRGBSurfaceFrom.restype = ctypes.c_void_p
            sdl.SDL_CreateTexture.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_int, ctypes.c_int]
            sdl.SDL_CreateTexture.restype = ctypes.c_void_p
            sdl.SDL_UpdateTexture.argtypes = [ctypes.c_void_p, ctypes.POINTER(_SdlRect), ctypes.c_void_p, ctypes.c_int]
            sdl.SDL_UpdateTexture.restype = ctypes.c_int
            sdl.SDL_FreeSurface.argtypes = [ctypes.c_void_p]
            sdl.SDL_FreeSurface.restype = None
            sdl.SDL_DestroyTexture.argtypes = [ctypes.c_void_p]
            sdl.SDL_DestroyTexture.restype = None
            sdl.SDL_SetTextureBlendMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
            sdl.SDL_SetTextureBlendMode.restype = ctypes.c_int
            sdl.SDL_SetTextureScaleMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
            sdl.SDL_SetTextureScaleMode.restype = ctypes.c_int
            sdl.SDL_RenderGeometry.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_GeomVertex), ctypes.c_int,
                ctypes.POINTER(ctypes.c_int), ctypes.c_int,
            ]
            sdl.SDL_RenderGeometry.restype = ctypes.c_int
            window = sdl.SDL_GetWindowFromID(self._window_id)
            renderer = sdl.SDL_GetRenderer(window) if window else None
            if not renderer:
                return False
            self._subpixel_sdl = sdl
            self._subpixel_renderer = renderer
        except (AttributeError, OSError, ValueError, TypeError):
            self._subpixel_sdl = None
            self._subpixel_renderer = None
        return self._subpixel_renderer is not None

    def _surface_pixel_format(self, ptr: int, w: int, h: int, bits: int, pitch: int, masks: tuple) -> int | None:
        cached = self._subpixel_formats.get(masks)
        if cached is not None:
            return cached
        sdl = self._subpixel_sdl
        probe = sdl.SDL_CreateRGBSurfaceFrom(ptr, w, h, bits, pitch, *masks)
        if not probe:
            return None
        try:
            fmt = ctypes.cast(probe, ctypes.POINTER(_SdlSurfaceHead)).contents.format.contents.format
        except (AttributeError, ValueError, TypeError):
            return None
        finally:
            sdl.SDL_FreeSurface(probe)
        self._subpixel_formats[masks] = int(fmt)
        return int(fmt)

    def subpixel_uploading(self, surface: pygame.Surface) -> bool:
        """Whether `surface` will be ready shortly. If not, and blit_attract failed, callers use the crop path."""
        return id(surface) in self._subpixel_uploading

    def drop_subpixel(self) -> None:
        """Free every sub-pixel texture, and the surfaces they came from."""
        self._subpixel_pending.clear()
        self._subpixel_uploading.clear()
        if self._subpixel_sdl is not None:
            for _, tex in self._subpixel_textures.values():
                try:
                    self._subpixel_sdl.SDL_DestroyTexture(tex)
                except (AttributeError, OSError, ValueError, TypeError):
                    pass
        self._subpixel_textures.clear()

    def prepare_subpixel(self, surface: pygame.Surface) -> None:
        """Create the sub-pixel texture and queue strip uploads (spread across frames by pump_uploads)."""
        if not self._subpixel_setup():
            return
        key = id(surface)
        entry = self._subpixel_textures.get(key)
        if entry is not None and entry[0] is surface:
            self._subpixel_textures.move_to_end(key)
            return
        sdl = self._subpixel_sdl
        w, h = surface.get_size()
        if w <= 0 or h <= 0:
            return
        try:
            view = memoryview(surface.get_buffer())
            bytesize = surface.get_bytesize()
            pitch = len(view) // h
            if pitch <= 0 or len(view) < pitch * h or bytesize <= 0:
                return
            ptr = ctypes.addressof(ctypes.c_char.from_buffer(view))
            masks = tuple(surface.get_masks())
            fmt = self._surface_pixel_format(ptr, w, h, bytesize * 8, pitch, masks)
            if fmt is None:
                return
            tex = sdl.SDL_CreateTexture(self._subpixel_renderer, fmt, 0, w, h)
            if not tex:
                return
            sdl.SDL_SetTextureBlendMode(tex, 1)  # SDL_BLENDMODE_BLEND
            try:
                sdl.SDL_SetTextureScaleMode(tex, 1)  # SDL_ScaleModeLinear
            except (AttributeError, OSError, ValueError, TypeError):
                pass
        except (pygame.error, AttributeError, OSError, ValueError, TypeError):
            return
        self._subpixel_textures[key] = (surface, tex)
        self._subpixel_pending.append([key, tex, view, ptr, 0, w, h, pitch])
        self._subpixel_uploading.add(key)
        while len(self._subpixel_textures) > SUBPIXEL_TEXTURES:
            old_key = next(iter(self._subpixel_textures))
            if old_key in self._subpixel_uploading:
                break
            old = self._subpixel_textures.pop(old_key)
            try:
                sdl.SDL_DestroyTexture(old[1])
            except (AttributeError, OSError, ValueError, TypeError):
                pass

    def pump_uploads(self, max_pixels: int = 180_000) -> None:
        """Upload a bounded strip of pending sub-pixel textures per frame (no full-frame hitch)."""
        if not self._subpixel_pending:
            return
        sdl = self._subpixel_sdl
        if sdl is None or self._subpixel_renderer is None:
            self._subpixel_pending.clear()
            self._subpixel_uploading.clear()
            return
        budget = max(1, max_pixels)
        while budget > 0 and self._subpixel_pending:
            item = self._subpixel_pending[0]
            key, tex, view, ptr, row, w, h, pitch = item
            rows = max(1, min(h - row, budget // max(1, w)))
            rect = _SdlRect(0, row, w, rows)
            failed = False
            try:
                rc = sdl.SDL_UpdateTexture(tex, ctypes.byref(rect), ctypes.c_void_p(ptr + row * pitch), pitch)
                failed = rc != 0
            except (AttributeError, OSError, ValueError, TypeError):
                failed = True
            item[4] += rows
            budget -= rows * w
            if failed:
                self._subpixel_pending.pop(0)
                self._subpixel_uploading.discard(key)
                entry = self._subpixel_textures.get(key)
                if entry is not None and entry[1] == tex:
                    self._subpixel_textures.pop(key, None)
                try:
                    sdl.SDL_DestroyTexture(tex)
                except (AttributeError, OSError, ValueError, TypeError):
                    pass
            elif item[4] >= h:
                self._subpixel_pending.pop(0)
                self._subpixel_uploading.discard(key)
                self._warm_geometry(tex)

    def _warm_geometry(self, tex: int) -> None:
        """Run the geometry pipeline once for a new texture mid-slide, so its first visible draw doesn't hitch."""
        sdl = self._subpixel_sdl
        if sdl is None:
            return
        verts = (_GeomVertex * 4)(
            _GeomVertex(_FPoint(0.0, 0.0), _SdlColor(255, 255, 255, 0), _FPoint(0.0, 0.0)),
            _GeomVertex(_FPoint(1.0, 0.0), _SdlColor(255, 255, 255, 0), _FPoint(1.0, 0.0)),
            _GeomVertex(_FPoint(1.0, 1.0), _SdlColor(255, 255, 255, 0), _FPoint(1.0, 1.0)),
            _GeomVertex(_FPoint(0.0, 1.0), _SdlColor(255, 255, 255, 0), _FPoint(0.0, 1.0)),
        )
        indices = (ctypes.c_int * 6)(0, 1, 2, 2, 3, 0)
        try:
            sdl.SDL_RenderGeometry(self._subpixel_renderer, tex, verts, 4, indices, 6)
        except (AttributeError, OSError, ValueError, TypeError):
            pass

    def blit_attract(self, source: pygame.Surface, sx: float, sy: float, alpha: float) -> bool:
        """Draw the viewport-sized window of `source` at fractional (sx, sy) with linear filtering."""
        key = id(source)
        if key in self._subpixel_uploading:
            return False
        entry = self._subpixel_textures.get(key)
        if entry is None or entry[0] is not source:
            return False
        tex = entry[1]
        self._subpixel_textures.move_to_end(key)
        sw, sh = source.get_size()
        vw, vh = self.get_size()
        if sw < vw or sh < vh or vw <= 0 or vh <= 0:
            return False
        sx = max(0.0, min(float(sw - vw), sx))
        sy = max(0.0, min(float(sh - vh), sy))
        u0, v0 = sx / sw, sy / sh
        u1, v1 = (sx + vw) / sw, (sy + vh) / sh
        a = max(0, min(255, round(255 * alpha)))
        verts = (_GeomVertex * 4)(
            _GeomVertex(_FPoint(0.0, 0.0), _SdlColor(255, 255, 255, a), _FPoint(u0, v0)),
            _GeomVertex(_FPoint(float(vw), 0.0), _SdlColor(255, 255, 255, a), _FPoint(u1, v0)),
            _GeomVertex(_FPoint(float(vw), float(vh)), _SdlColor(255, 255, 255, a), _FPoint(u1, v1)),
            _GeomVertex(_FPoint(0.0, float(vh)), _SdlColor(255, 255, 255, a), _FPoint(u0, v1)),
        )
        indices = (ctypes.c_int * 6)(0, 1, 2, 2, 3, 0)
        try:
            return self._subpixel_sdl.SDL_RenderGeometry(self._subpixel_renderer, tex, verts, 4, indices, 6) == 0
        except (AttributeError, OSError, ValueError, TypeError):
            return False

    def blit(self, source: pygame.Surface, dest, area=None, special_flags: int = 0) -> pygame.Rect:
        if special_flags:
            raise NotImplementedError("Canvas.blit has no special_flags; see blit_mix for the one blend it needs")
        bounds = source.get_rect()
        src = pygame.Rect(area).clip(bounds) if area is not None else bounds
        dst = pygame.Rect(int(dest[0]), int(dest[1]), src.w, src.h)
        shown = dst.clip(self.get_clip())
        if not shown.w or not shown.h:
            return pygame.Rect(dst.topleft, (0, 0))
        src = pygame.Rect(src.x + shown.x - dst.x, src.y + shown.y - dst.y, shown.w, shown.h)
        tex = self.texture(source)
        alpha = source.get_alpha()
        tex.alpha = 255 if alpha is None else alpha
        tex.blend_mode = pygame.BLENDMODE_BLEND
        tex.draw(srcrect=src, dstrect=shown)
        return shown

    def blit_scaled(self, source: pygame.Surface, area: pygame.Rect, dest: pygame.Rect, alpha: float = 1.0) -> None:
        """`area` of `source` stretched to `dest`, nearest-neighbour, inside the clip. The launch zoom uses it to scale
        on the GPU instead of rescaling a full-screen slice every frame."""
        clip = self.get_clip()
        shown = pygame.Rect(dest).clip(clip)
        if not shown.w or not shown.h or not area.w or not area.h:
            return
        kx, ky = area.w / dest.w, area.h / dest.h
        src = pygame.FRect(area.x + (shown.x - dest.x) * kx, area.y + (shown.y - dest.y) * ky, shown.w * kx, shown.h * ky)
        tex = self.texture(source)
        tex.alpha = max(0, min(255, round(255 * alpha)))
        tex.blend_mode = pygame.BLENDMODE_BLEND
        tex.draw(srcrect=src, dstrect=shown)

    def blit_mix(self, old: pygame.Surface, new: pygame.Surface, k: float, pos) -> None:
        """Two overlays that share one alpha shape, colours mixed `k` of the way to `new`, alpha left as is.

        Stacking them with alpha would thicken the shape mid-fade. Instead: darken what's below by the shape once,
        then add each overlay's colour weighted by its share.
        """
        dst = pygame.Rect((int(pos[0]), int(pos[1])), new.get_size())
        shown = dst.clip(self.get_clip())
        if not shown.w or not shown.h:
            return
        src = pygame.Rect(shown.x - dst.x, shown.y - dst.y, shown.w, shown.h)
        k = max(0.0, min(1.0, k))
        cut = self.texture(new)
        cut.blend_mode, cut.alpha = self._cut, 255
        cut.draw(srcrect=src, dstrect=shown)
        for surface, share in ((old, 1 - k), (new, k)):
            tex = self.texture(surface)
            tex.blend_mode, tex.alpha = pygame.BLENDMODE_ADD, round(255 * share)
            tex.draw(srcrect=src, dstrect=shown)

    def fill(self, color, rect=None, special_flags: int = 0) -> pygame.Rect:
        area = (pygame.Rect(rect) if rect is not None else self.get_rect()).clip(self.get_clip())
        if not area.w or not area.h:
            return area
        if special_flags == pygame.BLEND_MULT:
            mode = pygame.BLENDMODE_MOD
        elif not special_flags:
            mode = pygame.BLENDMODE_NONE
        else:
            raise NotImplementedError(f"Canvas.fill special_flags={special_flags}")
        self.renderer.draw_blend_mode = mode
        self.renderer.draw_color = (*pygame.Color(color)[:3], 255)
        self.renderer.fill_rect(area)
        return area

    def shape(self, key: tuple, size: tuple[int, int], paint) -> pygame.Surface:
        """A small transparent surface painted once by `paint(surface)` and kept by `key`, for pygame.draw shapes."""
        surf = self._shapes.get(key)
        if surf is None:
            surf = pygame.Surface((max(1, size[0]), max(1, size[1])), pygame.SRCALPHA)
            paint(surf)
            self._shapes[key] = surf
            while len(self._shapes) > _SHAPE_CACHE_SIZE:
                self._shapes.popitem(last=False)
        else:
            self._shapes.move_to_end(key)
        return surf

    def present(self) -> None:
        self.renderer.present()
        self._clear()

    def _clear(self) -> None:
        self.renderer.draw_blend_mode = pygame.BLENDMODE_NONE
        self.renderer.draw_color = (0, 0, 0, 255)
        self.renderer.clear()


# pygame.draw only takes real surfaces; these send the same shapes to either target.

def rect(target, color, area, width: int = 0, border_radius: int = 0) -> None:
    if not isinstance(target, Canvas):
        pygame.draw.rect(target, color, area, width, border_radius=border_radius)
        return
    area = pygame.Rect(area)
    if not width and not border_radius:
        target.fill(color, area)
        return
    key = ("rect", area.size, tuple(pygame.Color(color)), width, border_radius)
    surf = target.shape(key, area.size, lambda s: pygame.draw.rect(s, color, s.get_rect(), width, border_radius=border_radius))
    target.blit(surf, area.topleft)


def lines(target, color, closed: bool, points, width: int = 1) -> None:
    if not isinstance(target, Canvas):
        pygame.draw.lines(target, color, closed, points, width)
        return
    pad = width
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    left, top = int(min(xs)) - pad, int(min(ys)) - pad
    size = (int(max(xs)) - left + pad + 1, int(max(ys)) - top + pad + 1)
    rel = tuple((p[0] - left, p[1] - top) for p in points)
    key = ("lines", rel, tuple(pygame.Color(color)), closed, width)
    surf = target.shape(key, size, lambda s: pygame.draw.lines(s, color, closed, rel, width))
    target.blit(surf, (left, top))


def line(target, color, start, end, width: int = 1) -> None:
    if not isinstance(target, Canvas):
        pygame.draw.line(target, color, start, end, width)
        return
    lines(target, color, False, [start, end], width)
