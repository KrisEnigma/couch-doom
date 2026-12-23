#!/usr/bin/env bash
# Helper to register CouchDoom as a non-Steam game on Linux / Steam Deck.
# Works both from the extracted release folder (steam-deck/) and from a repo checkout.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [ -x "$SCRIPT_DIR/../CouchDoom" ]; then
    APP_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
    APP_BIN="$APP_DIR/CouchDoom"
    ART_DIR="$SCRIPT_DIR"
elif [ -x "$SCRIPT_DIR/CouchDoom" ]; then
    APP_DIR="$SCRIPT_DIR"
    APP_BIN="$APP_DIR/CouchDoom"
    ART_DIR="$SCRIPT_DIR"
elif [ -x "$SCRIPT_DIR/../../dist/CouchDoom/CouchDoom" ]; then
    APP_DIR="$(cd "$SCRIPT_DIR/../../dist/CouchDoom" && pwd)"
    APP_BIN="$APP_DIR/CouchDoom"
    ART_DIR="$(cd "$SCRIPT_DIR/../steam" && pwd)"
else
    echo "Could not find the CouchDoom binary next to this script." >&2
    echo "Run this script from the extracted CouchDoom/steam-deck folder." >&2
    exit 1
fi

chmod +x "$APP_BIN"

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS_DIR="$DATA_HOME/applications"
ICON_DIR="$DATA_HOME/icons/hicolor/256x256/apps"
DESKTOP_FILE="$APPS_DIR/couch-doom.desktop"

mkdir -p "$APPS_DIR" "$ICON_DIR"

if [ -f "$ART_DIR/icon.png" ]; then
    cp "$ART_DIR/icon.png" "$ICON_DIR/couch-doom.png"
fi

cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=CouchDoom
GenericName=Doom launcher
Comment=Play your DoomRunner, ZDL and Doom Launcher presets from the couch with a gamepad
Exec="$APP_BIN"
Path=$APP_DIR
Icon=couch-doom
Terminal=false
Categories=Game;ActionGame;
Keywords=doom;gzdoom;uzdoom;dsda;launcher;gamepad;
EOF

echo "Installed desktop entry: $DESKTOP_FILE"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

if command -v xdg-open >/dev/null 2>&1; then
    ENCODED="$(python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$DESKTOP_FILE" 2>/dev/null || printf '%s' "$DESKTOP_FILE")"
    touch /tmp/addnonsteamgamefile 2>/dev/null || true  # Steam ignores the link without it, as in SteamOS's own steamos-add-to-steam
    echo "Opening Steam's Add Non-Steam Game dialog..."
    xdg-open "steam://addnonsteamgame/$ENCODED" >/dev/null 2>&1 || true
fi

cat <<EOF

Next steps:
1. If Steam didn't open automatically, open Steam in Desktop Mode -> Games -> Add a Non-Steam Game -> select CouchDoom.
2. Optional Steam library artwork is in: $ART_DIR
   - Vertical capsule (600x900):  capsule.png
   - Wide capsule (920x430):      wide.png
   - Hero background (1920x620):  hero.png
   - Logo (1262x163):             logo.png
   - Icon (256x256):              icon.png
EOF
