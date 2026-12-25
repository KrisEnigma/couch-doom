# Changelog

Each release's notes on GitHub are its own section below, behind the download instructions in `packaging/release-header.md`. Keep the `**New in X.Y.Z**` heading format: the release workflow and the in-app update notice both look for it. A little **bold** in a bullet helps to scan it: the label before its colon, or a few words. The app draws it, and the translations in `src/couch_doom/locales/release_notes` mark the same thing. After editing those, run `packaging/plain_notes.py`.

**New in 1.4.6**

- **Fixed on Linux and Steam Deck**: after CouchDoom updated itself, games could close right away until you closed and reopened it.
- Release notes now have the key parts in **bold**, so they're quicker to read.
- **Fixed**: after you changed the language, the update notice kept its notes in the old one until you restarted CouchDoom.

**New in 1.4.5**

- **Fixed on Linux and Steam Deck**: presets from the Windows version of DoomRunner, run with Proton, showed files as missing or failed with "Permission denied". CouchDoom now starts them with the UZDoom or GZDoom you have installed on Linux.
- **Fixed on macOS**: the Cmd+Tab app switcher was hidden behind CouchDoom in full screen.

**New in 1.4.4**

- **Attract mode**: the wall of covers now shows up in small libraries too, from six games with different title art.
- **Fixed**: the title music card sometimes named the wrong game, like Plutonia for DOOM II's track, or showed your preset's name.
- **Fixed**: when DoomRunner keeps each preset's saves, settings and screenshots in a folder of its own, CouchDoom now uses that folder too.
- **Fixed**: presets from DoomRunner 1.9.1 or older wouldn't start.
- **Fixed**: some ZDL and Doom Launcher presets left mods out, or loaded ones you had switched off.

**New in 1.4.3**

- **Coming in 2.0**: CouchDoom becomes its own launcher. Build presets, pick mods and set their order, all with your controller, or import the ones you already have.
- **Fixed on Linux and Steam Deck**: UZDoom and GZDoom from Discover or Flathub couldn't open WADs and mods in your own folders or on the SD card.
- **Fixed on Linux and macOS**: a port you had just downloaded failed with "Permission denied".
- **Fixed**: some DoomRunner presets showed files as missing when they were there.
- Mods in **.pk7** now show their art, music and info, and readmes are found under more names, like "MyMap README.txt".

**New in 1.4.2**

- **Fixed**: Attract mode started by itself when you came back from a game or the computer woke from sleep.
- B now closes the on-screen keyboard first and keeps your search. Press it again to clear it.

**New in 1.4.1**

- **If you skipped 1.4.0**: it brought Attract mode, Doom's screen melt, 32 languages and classic source ports without a launcher.
- **Linux and Steam Deck**: RetroDECK works as a launcher. CouchDoom lists the `.doom` files and IWADs in its `roms/doom` folder and starts them through RetroDECK.
- Release notes now come **in your language**, from 1.4.0 on. Help has a What's new tab to read them again.
- The update notice names the releases you skipped, since their changes come with it too.
- **Fixed**: on Windows, updating failed after almost a minute if a File Explorer window was open in a subfolder of CouchDoom.
- **Fixed**: on Linux, CouchDoom didn't notice the window of a game installed from Discover or Flathub, so it kept drawing the loading screen behind it for up to 45 seconds.

Coming from 1.3.0 or older? 1.4.0 was the big one: [see everything it added](https://github.com/KrisEnigma/CouchDoom/releases/tag/v1.4.0).

**New in 1.4.0**

- **Attract mode**: after two idle minutes, your games' title art fills the screen with their logos and music, and now and then your library passes by as a wall of covers. Change the timer or turn it off in the menu.
- Starting a game now **melts the screen** into its loading art, like Doom's own screen wipe.
- **27 more languages**, 32 in total, including Italian, Polish, Russian, Japanese and Chinese.
- Classic source ports work **without a launcher**: DSDA-Doom, Woof!, Nugget Doom, Crispy Doom, Chocolate Doom, PrBoom+, Doom Retro and Eternity Engine.
- **ENDOOM** screens now appear on a 1993-style PC monitor that switches on, with the DOS font and blinking text. The original games show theirs too.
- **Controller**: L3 now jumps to the last game played, which used to be B. On the on-screen keyboard, LB and RB now move a cursor through the text, Y types a space and Start is done.
- The title track's name shows for a few seconds as it starts, with its artist when known.
- Title music now repeats while you stay on a game, instead of playing once.
- Title music keeps a more even volume between games. MP3, OGG and other recorded tracks are now leveled too, not only MIDI.
- **Steam Deck**: the Linux download now includes a `steam-deck` folder with an Add to Steam script and optional library art.
- **Linux and Steam Deck**: UZDoom installed from Discover or Flathub is now found automatically, like GZDoom's was.
- Categories show their games' covers behind the name.
- **Cleaner list**: the selected game no longer shifts to the right, and the number of games beside a group shows only when it is closed.
- New CouchDoom logo and icon.
- Text is easier to read on the colors taken from a game's art, mainly yellows, greens, blues and purples.
- The game list, buttons, tabs, scrollbars and button hints now light up under the mouse, like menus already did.
- What's new now scrolls and lists every change, not just the first five.
- Readmes written in **Markdown** now show without their markup.
- **SIGIL** can use the logo from another copy of it in your list.
- Help has a **Donate** button, and GITHUB there opens the project page instead of its issues. It also offers a pending update after you choose Later, not only after Don't remind me again.
- `state/settings.ini` has new options for Attract mode music, the idle frame rate, the renderer and an FPS counter. The last three used to need environment variables.
- **Fixed**: with CouchDoom in the background, the first click on it only brought it to the front. Now it also does what you clicked.
- **Fixed**: title music could get quieter as you browsed, or keep playing under the next track.
- **Fixed**: a typo in `state/settings.ini` reset your settings and favorites, and saving the file in another encoding could stop CouchDoom from starting. If part of the file can't be read, a copy is now kept as `settings-damaged.ini`.
- **Fixed**: mods that only include a copy of a game's ENDOOM showed it as their own.
- **Fixed**: on macOS, scrolling went backwards with natural scrolling on.
- The first launch after updating prepares title art and music again, once. A count shows how far along it is.

**New in 1.3.0**

- Big libraries **load much faster**. With hundreds of games in one folder, opening CouchDoom and Refresh list take seconds instead of minutes, and scrolling and search do far less work per frame.
- Each game shows **how long you've played it** from CouchDoom and when you last did. A game that fails to start doesn't count.
- Search also finds a preset **by the files it loads**, so `brutal` finds the one with `brutalv22.pk3`.
- CouchDoom draws less often while nothing moves, which **saves power** on laptops and the Steam Deck, and leaves more CPU to a game while it loads.
- The notice shown when no launcher is found is in your language, and L3 or F4 now opens the **launcher picker** it mentions.

**New in 1.2.11**

- **Windows**: if antivirus or another program briefly locks a cache file, CouchDoom retries the write instead of stalling Refresh or dropping titles and readmes. This also helps when `cache_dir` sits next to the install.
- Release notes now lead with **direct download links** (Windows, then macOS, Linux, Steam Deck), so you do not have to dig through the alphabetical asset list.

**New in 1.2.10**

- **Windows**: when an update can't replace the CouchDoom folder because another program still has it open, CouchDoom waits longer and explains what went wrong more clearly.
- **Windows**: title music keeps caching even if the old cache folder was moved or deleted.
- Settings are stored in `state/settings.ini`, with comments for each option. If you still have `last_played.json`, CouchDoom converts it on first launch.
- Art and music cache normally live in your user folder. Set **`cache_dir`** in that settings file if you want them somewhere else, such as next to CouchDoom.

**New in 1.2.9**

- **macOS**: drag the window's edges to resize it. It minimizes while a game runs, so the loading screen doesn't stay up when you switch desktops.
- The caching count shows after Refresh list, not every time CouchDoom opens.

**New in 1.2.8**

- **Title music is back**. The earlier 1.2.7 downloads were built without the MIDI player.
- The window **can be resized**, and it opens at the size you left it.
- On Windows, moving a full-screen window to another monitor corrects its size and resolution to fit that monitor.
- A release you chose not to be reminded about can still be installed from Help. `--force-update` reinstalls the latest release.
- **Refresh list** counts the games it is caching, picks up edits to a text file beside a game or to descriptions.json, and says Refreshed when it finishes. Cache files are named after the preset.

**New in 1.2.6**

- The 60 frames-per-second cap is gone. CouchDoom now **draws through your graphics card** on Mac, Windows and Linux, and scrolling keeps up with the display, including high refresh rate screens.
- **Alt+Enter** switches between full screen and a window, and the menu has a Full screen option. CouchDoom remembers your choice for next time.
- **Title music** now starts with the artwork instead of trailing behind it. Moving to the next preset starts its music sooner.
- Presets made of several files **show the right art**: the title art, logo and description come from the first file that has them, so a mod loaded after a map no longer covers that map's logo.
- **macOS**: an Intel copy running on Apple Silicon is offered the native Apple Silicon download, and installing it no longer crashes.
- The update notice and What's new show each change in full, and list five of them.
- Selecting a game in Recently Played no longer also slides that game in its own group.

**New in 1.2.5**

- The **Last** hint jumps to the last game you played. With Recently Played on, pressing it again moves between that group and the game's own group.
- **Windows and Linux**: an update keeps files you added in the CouchDoom folder, such as a note or the installer. The program itself is still replaced.
- **macOS**: the Dock keeps CouchDoom's icon instead of switching to pygame's when the window opens and after a game. On Intel Macs, quitting after title music no longer crashes. An Intel copy on Apple Silicon is offered the Apple Silicon download even when the version number is the same, and installing an update no longer ends in a crash report.

**New in 1.2.4**

- **Refresh list** now picks up a readme you've edited beside a game. Title art stays cached.
- If a mod bundle can't be read, the log names the game and the bundle that listed the missing file, including a bundle inside another bundle.

**New in 1.2.3**

- Games added through a DoomRunner .dmb bundle now show their readme, and a readme you add later shows up without clearing anything.
- After an update, a **What's new** screen lists every change since the version you had, even if you skipped a few releases.
- Moving between games **crossfades the title art faster** and without a dark film that flashed over it mid-change.
- **Updates on Windows** install reliably, and CouchDoom closes straight away instead of showing a restart screen.
- Installing an update on a Mac no longer fails the certificate check.
- The first launch after updating rescans title art and music once, so it can take a little longer than usual.

**New in 1.2.2**

- Starting a game **zooms its title art** up to fill the screen, and the loading screen shows that art instead of a plain red one.
- **Selecting a category** shows its name in large type, with the games in it listed below, instead of one game's art.
- **Larger, brighter text** that's easier to read from the couch, and simpler titles on menus and dialogs.
- **Search** keeps the list in view while you type. Ctrl+Backspace deletes a whole word, and the file browser shows folder and drive icons.
- **Title music** fades as soon as you move to a game with different music.
- Future **in-app updates** show each step, can be cancelled while unpacking, and tell you whether they installed.

**New in 1.2.1**

- The **launcher browser** lists launcher programs and settings files first, labeled with their launcher, shows your drives' names, and tells you when a folder has nothing to open.
- **Clearer help** in every language: it covers the menu, uses the menu's real names, and tells you where to find the log when reporting a bug.
- Problems with a game's setup, such as a missing IWAD or mod, now appear in your language.
- **Smoother browsing** with less work per frame, and CouchDoom no longer draws while minimized.
- **More reliable**: changing a setting can't crash CouchDoom when another program briefly holds the settings file, and artwork for games in collapsed groups stays cached between launches.

**New in 1.2.0**

- Escape or Start **opens a menu** for refresh, title music, menu sounds, Language, choosing a launcher, Help, and Quit. Colors can follow each game's art or lock one look for the whole app.
- Menus, help, and prompts in **English, Spanish, Brazilian Portuguese, French, and German**; the first run starts in your system's display language.
- Optional **Recently Played** group (off by default). On a group heading, Tab or X expands or collapses every group at once.
- Home and End jump to the ends of the list and file browser; the browser uses Parent and Drives & Home instead of shoulder cycling. Selecting games feels snappier and big libraries use far less memory, and leftover folders from an interrupted update are cleaned up on the next launch.

**New in 1.1.0**

- A new **in-app help guide** explains how to find games, use favorites and controls, and get help or report a problem.
- Organize large game lists by **collapsing groups**. Favorites stay near the top, and search still finds games inside collapsed groups.
- The launcher browser can enter linked folders and hides hidden files unless you choose to show them.
- DoomRunner `.dmb` bundles and relative configuration paths are handled more reliably.
- SoundFont discovery and in-app update checks are more reliable, with clearer update-check logs.
- macOS downloads include a styled drag-to-Applications installer image.

**New in 1.0.0**

- **Browse for launchers** right inside CouchDoom, using your controller to navigate folders and choose files.
- **Menu sounds** are available even when no Doom IWAD is installed.
- Improved macOS window cleanup to prevent crashes.
- Fixed title music detection for standalone game archives.

**New in 0.8.0**

- **Update CouchDoom from inside the app** on Windows, macOS and Linux; it restarts when the update is done.
- More games and mods now play the **right title music**, and music starts faster.
- CouchDoom stays visible while games start and close, with edge-to-edge fullscreen on Mac.
- CouchDoom finds portable DoomRunner and UZDoom settings more reliably; controller prompts follow your last-used device.
- **Steam Deck** setup and library shortcut art are improved, and closing a game no longer shows unnecessary warnings.

**New in 0.7.4**

- **Windows**: fixed a crash when coming back from long play sessions with a gamepad, and the taskbar keeps CouchDoom's icon after a game.
- **MIDI title music** plays at an even volume, presets that share a track keep it playing, and Strife plays its real title song.
- Far more mods show their own **title screen, logo and music**, including Abysm, Elementalism, Doom Infinite, Bloom, Square, Brutal Wolfenstein and Simon's Destiny.
- Mods without title art use their loading screen as the background. Deathkings and Strife: Veteran Edition show their base game's title screen.

**New in 0.7.3**
- **Title music** now plays for mods that start it from a script instead of declaring it, such as Castlevania: Simon's Destiny: a pk3 track named like a title song is used when nothing else is found.
- **Readmes are found more often**: a readme beside the file with a slightly different name (spacing or a version number) now matches, a lone "readme" next to a single game file is used, and inside a pk3 the readme is chosen over the credits file.
- **Descriptions for mods** downloaded through the in-game mod browser: its `metadata` file (title, author, date and the full English description) is now read, and a text file a WAD carries inside itself (such as BTSX's) is used when there is no other readme.
- Readmes in the newer **idgames layout** for single maps (Map creator, Map description, Commentary) now show their author, title and description.
- **Built-in descriptions** for popular community projects (Harmony, Abysm, Ashes, Bloom, Elementalism, DoomRL Arsenal and more). They fill in when a mod's own readme has no description, and the readme's text stays below.
- **Your own descriptions**: put a `descriptions.json` in the state folder to give any mod a title, author, year and description. It takes priority over every other source (see the README).

**New in 0.7.2**
- **Linux**: games no longer fail to start with errors like "GLIBCXX not found". CouchDoom's own libraries were leaking into the games it launched; they now start with a clean environment.

**New in 0.7.1**
- **A troubleshooting log**: every game launch is recorded in `couch-doom.log` with its command line, exit code and the engine's last output, so a port that won't start can be diagnosed. It is capped at about 512 KB.
- If a game closes right away, CouchDoom now says so and shows the engine's own last message, instead of just returning to the list.
- **Linux**: an AppImage engine that fails to start because the system lacks FUSE is now retried automatically by unpacking itself.

**New in 0.7.0**
- **Intel Macs and Linux on ARM** now have their own downloads, and the Linux builds run on older distributions (glibc 2.28 or newer, such as Ubuntu 20.04).
- **Fixed**: on macOS older than the build machine, the title music silently didn't play. The Mac builds now support macOS 10.15 (Intel) and 11 (Apple Silicon) or newer.

**New in 0.6.0**
- The official games now have **credits and a description** in the info sheet: Doom, Doom II, Final Doom, No Rest for the Living, Master Levels, Legacy of Rust, SIGIL, Heretic, Hexen, Strife, Freedoom, Hacx, Chex Quest 3, Blasphemer and The Adventures of Square. The texts come from their store pages, readmes and official sites.
- The info sheet always opens on the readme, and the command-line tab is gone. The file path is no longer shown.
- **Title music** now plays for games that rename their tracks through Dehacked (Hacx) or set it in an included MAPINFO file (The Adventures of Square).
- **Music starts faster**: title tracks are capped at 30 seconds and fade out at the cut, so long MIDI songs no longer take seconds to start.
- A notice when a **newer release** is out, shown once per launch: open the release page, remind me next time, or don't remind me about that version. It can be turned off (see the README).
- A new **app icon**, and the taskbar now shows it instead of Python's.

**New in 0.5.0**
- **macOS and Linux downloads**, alongside Windows.
- **No launcher needed**: point it at GZDoom, UZDoom or VKDoom (or let it find them) and it lists your IWADs exactly like the port's own startup picker, including Steam, GOG and Bethesda.net copies.
- **macOS support**: Retina rendering, the window comes to the front, fullscreen stays on the current Space, and **Find it myself…** uses the native file dialog.
- **Doom Launcher**: only actual games are listed. Patches, music WADs and engine files that Doom Launcher keeps in its library no longer show up as extra entries.
- **Crisper text** on every OS: real Barlow Bold and JetBrains Mono fonts are bundled instead of synthetic bold.
- The line under the title now reads "From DoomRunner" (or whichever launcher you use).

**New in 0.4.0**
- **Linux support**: finds DoomRunner (including Flatpak) and qZDL settings in their standard Linux folders, recognises their programs and AppImages when dropped on the window, and uses zenity or kdialog for **Find it myself…**. Tested on Arch Linux with DSDA-Doom.
- Installed copies (pip, AUR) keep their state in your user folder instead of beside the code.
- The version is shown next to the CouchDoom title.

**New in 0.3.1**
- DSDA-Doom, PrBoom+, Woof, Nugget, Chocolate/Crispy Doom, EDGE and other non-ZDoom ports now get the **same per-engine flags** DoomRunner gives them (`-save`, `-complevel`, `-merge` and so on), instead of ZDoom-only ones that could stop them from starting.
- DoomRunner's custom-argument entries in the mod list are passed along, and ZDoom compatibility options now match DoomRunner's command line.

**New in 0.3.0**
- Works with **ZDL, Doom Launcher and Doom Launcher 667**, not just DoomRunner.
- **First-run picker** when more than one launcher is found; switch any time with L3 / F4.
- Finds **portable launchers** through your Start Menu, Desktop and taskbar shortcuts. If it still can't, pick **Find it myself…** or drag the launcher's exe onto the window.
