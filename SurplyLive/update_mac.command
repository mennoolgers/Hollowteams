#!/bin/bash
# Double-click after saving a new SurplyLive ZIP in your Downloads folder.
# It updates this folder, keeps your own files, and tells macOS to trust them
# (so you are not asked to approve every script again).
cd "$(dirname "$0")"
HERE="$(pwd)"
pause() { read -n 1 -s -r -p "Press any key to close."; echo; }

# This script may replace itself during the update; run from a temporary copy so that is safe.
if [ -z "$SURPLYLIVE_UPDATE_COPY" ]; then
  COPY="$(mktemp "${TMPDIR:-/tmp}/surplylive-update.XXXXXX")"
  cp "$0" "$COPY"
  SURPLYLIVE_UPDATE_COPY=1 SURPLYLIVE_HERE="$HERE" exec bash "$COPY"
fi
HERE="$SURPLYLIVE_HERE"
cd "$HERE" || exit 1
trap 'rm -f "$0"' EXIT

ZIP="$(ls -t "$HOME"/Downloads/SurplyLive*.zip "$HOME"/Downloads/presenter-cam*.zip 2>/dev/null | head -1)"
if [ -z "$ZIP" ]; then
  echo "No SurplyLive ZIP found in your Downloads folder."
  echo "Save the new ZIP there (do not unzip it), then double-click this file again."
  pause; exit 1
fi
echo "Updating from: $ZIP"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"; rm -f "$0"' EXIT
unzip -q "$ZIP" -d "$TMP" || { echo "Could not unzip this file."; pause; exit 1; }
SRC="$(dirname "$(ls "$TMP"/*/app.py 2>/dev/null | head -1)")"
if [ ! -f "$SRC/app.py" ]; then
  echo "This ZIP does not look like a SurplyLive update."
  pause; exit 1
fi

# Keep your own things: take them out of the new copy before copying it over.
cp "$SRC/config.yaml" "$SRC/config.example.yaml"
rm -rf "$SRC/.venv" "$SRC/config.yaml" "$SRC/slides" "$SRC/timelines" "$SRC/people" "$SRC/music" "$SRC/assets/logo.png" \
       "$SRC/.state.json" "$SRC/zoom_chat_probe.txt" "$SRC/teams_chat_probe.txt" "$SRC/people_probe.txt" "$SRC/sprints.json" "$SRC/sprint_images" "$SRC/jira.json"
cp -R "$SRC"/. "$HERE"/ || { echo "Copying failed."; pause; exit 1; }
mkdir -p "$HERE/slides" "$HERE/timelines" "$HERE/people" "$HERE/music"

# Tell macOS these are your own files (removes the "downloaded from the internet" flag).
xattr -dr com.apple.quarantine "$HERE" 2>/dev/null
chmod +x "$HERE"/*.command

# Bring the helpers up to date (quick when nothing changed).
if [ -x .venv/bin/python ]; then
  echo "Checking helpers..."
  ./.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt \
    || echo "Could not update the helpers. Is the internet connected? Run setup_mac.command later."
else
  echo "Run setup_mac.command once to finish."
fi

echo
echo "Update finished. Your config.yaml, slides, timelines, people photos and logo were kept."
echo "New example settings, if any, are in config.example.yaml."
if [ "$(basename "$HERE")" != "SurplyLive" ] && [ -f rename_to_surplylive.command ]; then
  echo
  echo "ONE MORE STEP: double-click rename_to_surplylive.command to rename this folder to SurplyLive."
fi
echo "You can now delete the ZIP from Downloads."
pause
