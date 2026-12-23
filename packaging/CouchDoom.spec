# Personal build: docs/building.md
# PyInstaller build: pyinstaller packaging/CouchDoom.spec
#   Windows/Linux -> dist/CouchDoom/ (CouchDoom.exe or CouchDoom)   macOS -> dist/CouchDoom.app
# One folder rather than one file: starts instantly (no unpack to %TEMP%) and trips fewer antivirus heuristics.
import importlib.util
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH).parent
sys.path.insert(0, str(root / "src"))
from couch_doom import __version__  # noqa: E402

# MIDI title music is optional: a platform without a tinysoundfont wheel still builds, just without it.
tsf_datas, tsf_binaries, tsf_hidden = collect_all("tinysoundfont") if importlib.util.find_spec("tinysoundfont") else ([], [], [])
certifi_datas, certifi_binaries, certifi_hidden = collect_all("certifi")
# Arabic shaping and bidi: python-bidi carries a compiled module, so collect both explicitly.
bidi_datas, bidi_binaries, bidi_hidden = collect_all("bidi")
reshaper_datas, reshaper_binaries, reshaper_hidden = collect_all("arabic_reshaper")
mac = sys.platform == "darwin"

datas = [
    (str(root / "src" / "couch_doom" / "assets"), "assets"),
    (str(root / "src" / "couch_doom" / "locales"), "locales"),
    (str(root / "CHANGELOG.md"), "."),  # the after-update "What's new" screen reads every release's notes
    *tsf_datas,
    *certifi_datas,
    *bidi_datas,
    *reshaper_datas,
]

a = Analysis(
    [str(root / "packaging" / "couch_doom_entry.py")],
    pathex=[str(root / "src")],
    binaries=[*tsf_binaries, *certifi_binaries, *bidi_binaries, *reshaper_binaries],
    datas=datas,
    hiddenimports=[*tsf_hidden, *certifi_hidden, *bidi_hidden, *reshaper_hidden],
    # The app uses none of these, but pygame and the Arabic shaper pull them in where they happen to be installed.
    excludes=["tkinter", "unittest", "pydoc", "pyaudio", "numpy", "PIL", "cv2", "fontTools"],
)
if sys.platform == "win32":
    # pygame loads the DLLs in its own folder; the second and third copies of SDL at the top level are dead weight.
    own = {Path(dest).name.lower() for dest, _, _ in a.binaries if Path(dest).parent.name == "pygame"}
    a.binaries = [b for b in a.binaries if Path(b[0]).parent.name or (Path(b[0]).name.lower() not in own and b[0] != "SDL2")]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CouchDoom",
    console=False,
    icon=str(root / "packaging" / "couch-doom.ico") if sys.platform == "win32" else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CouchDoom")
if mac:
    app = BUNDLE(
        coll,
        name="CouchDoom.app",
        icon=str(root / "packaging" / "couch-doom.png"),  # PyInstaller converts it to .icns (needs Pillow)
        bundle_identifier="com.krisenigma.couchdoom",
        version=__version__,
        info_plist={"NSHighResolutionCapable": True, "LSApplicationCategoryType": "public.app-category.games"},
    )
