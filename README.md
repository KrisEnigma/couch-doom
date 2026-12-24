<div align="center">

<img src="docs/images/banner.png" alt="CouchDoom">

**Your Doom library on the big screen, with a gamepad in your hands.**

[![Latest release](https://img.shields.io/github/v/release/KrisEnigma/CouchDoom?label=release&color=de381e)](https://github.com/KrisEnigma/CouchDoom/releases/latest) [![Downloads](https://img.shields.io/github/downloads/KrisEnigma/CouchDoom/total?color=de381e)](https://github.com/KrisEnigma/CouchDoom/releases) [![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux%20%7C%20Steam%20Deck-444)](#install) [![MIT license](https://img.shields.io/github/license/KrisEnigma/CouchDoom?color=444)](LICENSE) [![Support on Ko-fi](https://img.shields.io/badge/Ko--fi-support-ff5e5b?logo=kofi&logoColor=white)](https://ko-fi.com/krisenigma)

[**Download**](https://github.com/KrisEnigma/CouchDoom/releases/latest) · [Website](https://couchdoom.krisenigma.com) · [Trailer](https://youtu.be/VKtDGIHg5BQ) · [What it works with](#what-it-works-with) · [Install](#install) · [Controls](#controls) · [Changelog](CHANGELOG.md) · [Report a problem](https://github.com/KrisEnigma/CouchDoom/issues)

</div>

CouchDoom puts your Doom presets on a big, controller-friendly screen. It reads presets from DoomRunner, ZDL, Doom Launcher and RetroDECK, or lists one preset for each IWAD found by UZDoom, GZDoom, VKDoom or a classic source port. Choose a preset to launch it with the same engine and files your usual setup uses.

Use it from the couch, at your desk or on a Steam Deck. Runs on Windows, macOS and Linux. CouchDoom reads your launcher settings but never changes them; keep setting up presets in your usual launcher.

[![Watch the CouchDoom trailer on YouTube](docs/images/trailer.jpg)](https://youtu.be/VKtDGIHg5BQ)

**Highlights**

- Title art, logos, title music and readmes straight from your WADs, with nothing to scrape or download
- Works with a gamepad, keyboard or mouse, with button prompts for Xbox, PlayStation and Switch
- Search, favorites, recently played and play time
- Doom's screen melt when a game starts, and an attract mode when you step away
- ENDOOM screens on a 1993-style PC monitor
- 32 languages, and colors that follow each game's art

<p>
  <img src="docs/screenshots/heretic.jpg" width="49%" alt="Heretic with its title art, logo and description">
  <img src="docs/screenshots/hexen.jpg" width="49%" alt="Hexen with its title art, logo and description">
</p>
<p>
  <img src="docs/screenshots/alien-vendetta.jpg" width="49%" alt="Alien Vendetta with its title art">
  <img src="docs/screenshots/valiant.jpg" width="49%" alt="Valiant with its title art and description">
</p>

<details>
<summary><b>More screenshots</b></summary>
<br>

<p>
  <img src="docs/screenshots/castlevania.jpg" width="49%" alt="Castlevania: Simon's Destiny with its own title art">
  <img src="docs/screenshots/elementalism.jpg" width="49%" alt="Elementalism with its art and logo">
</p>
<p>
  <img src="docs/screenshots/legacy-of-rust.jpg" width="49%" alt="Legacy of Rust with several files loaded">
  <img src="docs/screenshots/doom-2.jpg" width="49%" alt="Doom II with its title screen and description">
</p>
<p>
  <img src="docs/screenshots/loading.jpg" width="49%" alt="Harmony's loading screen, its title art filling the window">
  <img src="docs/screenshots/category.jpg" width="49%" alt="The Modern megawads category selected, listing the 20 presets in it">
</p>

</details>

## What it works with

| Your setup | What CouchDoom shows |
| --- | --- |
| [DoomRunner](https://github.com/Youda008/DoomRunner) | Your saved presets and launch options |
| [ZDL / qZDL](https://github.com/lcferrum/qzdl) | Your current setup and saved .zdl setups |
| [Doom Launcher](https://github.com/nstlaurent/DoomLauncher) | Presets from saved settings and profiles |
| [Doom Launcher 667](https://github.com/Realm667/DoomLauncher667) | Presets grouped by collection |
| [RetroDECK](https://retrodeck.net) (Linux and Steam Deck) | One preset for each `.doom` file in its `roms/doom` folder, plus the IWADs there |
| UZDoom, GZDoom or VKDoom | One preset for each IWAD that port can already find |
| DSDA-Doom, Woof!, Nugget Doom, Crispy/Chocolate Doom and other classic ports | One preset for each compatible IWAD the port can find |

If you use a launcher, CouchDoom uses its engine choices and settings. Without one, it lists the IWADs found by a supported source port. Classic ports look for IWADs beside the port and in `DOOMWADDIR` / `DOOMWADPATH`. You can also browse for a launcher, port or settings file yourself.

### Finding your setup

CouchDoom checks common install locations and follows Windows shortcuts, including portable installs. If it finds one setup, it opens it. If it finds several, choose one; CouchDoom remembers your choice. Switch later from the menu.

If nothing is found, choose **Find it myself…** and browse with a controller: D-pad or stick to move, **A** to open or choose, **B** to go up, and **X** to show all files. Select **Parent folder** to go up one folder; at a drive root, select **Drives & home** for the separate location list. On the keyboard, **Escape** closes the browser and Page Up/Down move by one visible page without wrapping. In an installed copy the browser starts in CouchDoom's own folder, so a launcher kept beside it is right there. You can also drag a file onto the window.

![The launcher picker showing DoomRunner, ZDL, Doom Launcher and UZDoom](docs/screenshots/launcher-picker.jpg)

## Install

Download a build from the [latest release](https://github.com/KrisEnigma/CouchDoom/releases/latest). You don't need Python. CouchDoom isn't code-signed, so your system may ask you to confirm the first launch.

- **Windows:** Download `windows-x64.zip`, extract it, and run `CouchDoom.exe`. If SmartScreen appears, choose **More info → Run anyway**.
- **macOS:** Download the disk image for your Mac:
  - Apple Silicon: `macos-arm64.dmg`
  - Intel: `macos-x64.dmg` (macOS 10.15 or later)

  Open the disk image and drag `CouchDoom.app` to Applications. The app isn't code-signed, so macOS may block its first launch. If it does, choose **System Settings → Privacy & Security → Open Anyway**. Matching ZIP downloads are available as a fallback.
- **Linux:** Download `linux-x64.tar.gz` for most PCs or `linux-arm64.tar.gz` for ARM boards, extract it, and run `./CouchDoom`. Requires glibc 2.28 or newer.
- **Steam Deck:** In Desktop Mode, extract the Linux x64 archive. Run `steam-deck/add-to-steam.sh` to install a menu entry and icon and open Steam's **Add a Non-Steam Game** dialog; optional library art (capsule, wide, hero, logo and icon) is in the same `steam-deck` folder. You can also add `CouchDoom` manually with **Add a Non-Steam Game**, then launch it from Game Mode. UZDoom, GZDoom, DoomRunner and RetroDECK installed from Discover are detected automatically.

### Run from source

For development or to run from a checkout, install Python 3.11 or later:

    git clone https://github.com/KrisEnigma/CouchDoom.git
    cd CouchDoom
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    PYTHONPATH=src .venv/bin/python -m couch_doom

MIDI playback support from source also needs tinysoundfont, installed with `python packaging/install_tinysoundfont.py` (a plain `pip install` still has a bug that crashes the Intel Mac build on quit). On macOS, if GZDoom was downloaded but never opened, launch it once from Finder so its first-run prompt doesn't appear behind CouchDoom.

## Controls

| Controller | Keyboard | Action |
| --- | --- | --- |
| D-pad / left stick up or down | Up / Down | Move through presets |
| D-pad / stick left or right | Left / Right | Left goes to the current group heading, then the previous group; Right goes to the next group |
| A | Enter | Play or open / close a section heading |
| — | Alt+Enter | Switch between the full screen and a window |
| Back / View | F1 | Quick help |
| Start | Esc | Open the menu |
| LB / RB (in Help) | Left / Right (in Help) | Switch between Help and What's new |
| Y (in Help) | F5 (in Help) | Open CouchDoom's GitHub page |
| X | Tab | Readme and ENDOOM info; on a group heading, expand or collapse every group |
| Y | / or type | Search |
| R3 | F3 | Add or remove a favorite |
| L3 | Ctrl | Jump to the last game played |
| L3 | F4 | On the "no launcher settings found" screen: choose a launcher |
| LB / RB | — | Jump between sections |
| LT / RT | PgUp / PgDn | Jump through the list |
| — | Home / End | Jump to the top / bottom of the list or file browser |
| B | — | Back from an open panel or the on-screen keyboard, or clear the search |
| X (in Help) | Tab (in Help) | Open CouchDoom's Ko-fi page to donate |

Escape or Start opens the menu. From there you can return to the list, refresh launcher data, choose a launcher, toggle title music or menu sounds with Left/Right, switch between full screen and a window, set the Attract mode timer, cycle Colors and Language, turn the optional Recently Played group on or off, open Help, or quit.

Language follows the OS on first run when CouchDoom supports it (32 languages: English, Spanish, Brazilian Portuguese, French, German, Italian, Polish, Dutch, Swedish, Czech, Turkish, Hungarian, Russian, Ukrainian, Bulgarian, Greek, Danish, Finnish, Norwegian, Romanian, Slovak, Indonesian, Vietnamese, Thai, Japanese, Korean, Simplified Chinese, Traditional Chinese, Arabic, Catalan, Croatian, Slovenian). Change it anytime from the menu. Colors can follow each preset's art or lock one look for the whole app.

![The menu open over Chex Quest 3](docs/screenshots/menu.jpg)

Fold a group heading when you want that section out of the way. Search still finds presets inside collapsed groups, and it matches the files a preset loads as well as its name, so `brutal` finds the preset that loads `brutalv22.pk3`. Favorites stay near the top.

![Searching for doom 2 with the on-screen keyboard, the matching presets listed beside it](docs/screenshots/search.jpg)

On the on-screen keyboard, **A** types, **X** deletes, **Y** adds a space, **LB / RB** move the cursor, **Start** is done and **B** cancels.

B always goes back: it closes an open panel or the on-screen keyboard, or clears the search on the main selector. Mouse and keyboard prompts are available too. CouchDoom hides while a game runs and returns when it closes.

## What you'll see and hear

- Each preset can show its title screen, logo, title music and readme. ENDOOM appears on a 1993-style PC monitor when the game or mod has its own. Title art and readmes are read from your files once and cached in a file named after the preset. Delete that file and refresh the list to rebuild one preset.
- Launching a preset uses an authentic 160-column Doom screen-melt transition into the game's loading screen. Press any gamepad button, Enter or Esc to skip it.
- Mods without their own title art can use their loading screen instead.
- Menu sounds come from a Doom-family IWAD when available, or from bundled Freedoom sounds when they aren't.
- After 120 seconds without input on the list, idle attract mode shows a full-bleed slideshow of your presets' title art with gentle panning, logos and each slide's title music. Every game comes up once before any repeats, and a wall of covers from your library slides past after every five games and at the end of each round (it needs about a dozen games with different title art). Any button, key or click wakes it; mouse motion and Alt-Tabbing don't. Change the timer from the menu, or set `attract_seconds` (0 turns it off) and `attract_music` (`slide`, `keep` or `off`) in `state/settings.ini`.
- As a title track starts, its name shows for a few seconds at the bottom of the list, or in a card in attract mode. The name and artist come from the file or a built-in list of known tracks; otherwise you see the game it's from.
- Title tracks are leveled to a consistent loudness, with smooth volume fades when attract mode starts and ends.
- WAD, PK3 and IPK3 files are supported; PK7 isn't.

![Ancient Aliens' readme in the info sheet](docs/screenshots/readme.jpg)

![Ancient Aliens' ENDOOM screen on a CRT monitor](docs/screenshots/endoom.jpg)

![Idle attract mode showing Sunlust full-bleed with its logo and the title track's card](docs/screenshots/attract.jpg)

![The wall of covers that passes between games in attract mode](docs/screenshots/attract-wall.jpg)

![Doom screen-melt transition launching Going Down](docs/screenshots/melt.jpg)

To write your own title, author, year, or description, add `descriptions.json` in the state folder. The key is the file name (`breach.wad`, `brutality.pk3`), and capitals don't matter. CouchDoom uses your text instead of that file's readme. Every field is optional. Refresh list picks up an edit here, and also a text file you change beside the game.

- macOS: `~/Library/Application Support/CouchDoom/state/descriptions.json`
- Windows: `%LOCALAPPDATA%\CouchDoom\state\descriptions.json`
- Linux: `~/.local/share/couch-doom/state/descriptions.json`

A source checkout uses `state/descriptions.json` in the project folder.

```json
{
  "breach.wad": {
    "title": "Breach",
    "author": "someone",
    "year": "2024",
    "description": "A megawad."
  }
}
```

## A few extras

- CouchDoom checks GitHub once after startup for updates. Packaged builds can install an update; source builds use the release page. "Don't remind me again" hides that release from the startup notice; Help's What's new tab keeps the notes of past releases, and Help has an Update button next to GITHUB that brings the window back. If an update can't be installed, the version you have reopens and tells you. Turn the check off with `update_check` in `state/settings.ini`. Leftover folders from an interrupted update are cleaned up on the next launch.
- Art and music cache normally live in your user folder. Set `cache_dir` in `state/settings.ini` if you want them somewhere else, such as next to CouchDoom. The file has a short comment on each option, and new options are filled in automatically. If you still have `last_played.json`, CouchDoom converts it on first launch.
- Each game you've launched from CouchDoom shows how long you've played it and when you last did, kept in `state/playtime.json`. A game that fails to start doesn't count.
- When nothing on screen moves for a moment, CouchDoom draws 30 frames a second instead of one per display refresh, which saves power on laptops and the Steam Deck; any input brings full speed back at once. Set `idle_fps` in `state/settings.ini` (or `COUCHDOOM_IDLE_FPS`) to change that rate, or to 0 to turn it off. The same file holds `renderer` (`auto`, `gpu` or `software`), `show_fps`, and the attract mode options.
- Favorites, language, colors, full screen or a window, Recently Played, and other preferences are saved locally. The troubleshooting log can include file paths and launch output, so review it before sharing.
- From source, `--windowed` opens a window, `--dry-run` prints launch commands, `--options` opens a settings file or supported port, and `--soundfont` selects MIDI music playback. `--force-update` downloads and installs the latest release even when this copy is already that version.

## Support

CouchDoom is free. If you enjoy it, you can support it on Ko-fi. Help in the app has a Donate button that opens the same page.

<a href="https://ko-fi.com/krisenigma"><img src="https://ko-fi.com/img/githubbutton_sm.svg" height="36" alt="Support CouchDoom on Ko-fi"></a>

## Credits and license

CouchDoom is MIT licensed; see [LICENSE](LICENSE).

- **Fonts:** [Oxanium](https://github.com/sevmeyer/oxanium), [Barlow](https://github.com/jpt/barlow), [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono), [Roboto](https://github.com/googlefonts/roboto-classic), [IBM Plex Sans Arabic](https://github.com/IBM/plex), [Noto Sans Thai](https://github.com/notofonts/noto-fonts) and [Noto Sans CJK](https://github.com/notofonts/noto-cjk) (cut down to everyday characters), all under their free font licenses. ENDOOM screens use [Unscii](http://viznut.fi/unscii/), public domain.
- **Arabic shaping and bidi:** [arabic-reshaper](https://github.com/mpcabd/python-arabic-reshaper) (MIT) and [python-bidi](https://github.com/MeirKriheli/python-bidi) (LGPL).
- **Controller icons:** [Kenney's Input Prompts](https://kenney.nl/assets/input-prompts), CC0. `third_party/kenney-input-prompts/` keeps the regular keycaps and the regular Xbox, PlayStation, and Switch buttons. The release only ships the glyphs the UI draws, under `src/couch_doom/assets/prompts/`.
- **Menu sounds:** [Freedoom](https://github.com/freedoom/freedoom), modified BSD license. See the bundled [notice](src/couch_doom/assets/freedoom/THIRD-PARTY-NOTICES.txt).
- **MIDI SoundFont:** [UZDoom](https://github.com/UZDoom/UZDoom).

---

<div align="center">

Made by

<a href="https://krisenigma.com"><img src="docs/images/krisenigma.svg" height="40" alt="KrisEnigma"></a>

</div>
