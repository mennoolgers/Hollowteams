#!/bin/bash
# One time only: renames this folder (for example "presenter-cam") to "SurplyLive"
# and rebuilds the SurplyLive app for the new location. Your files all move along.
cd "$(dirname "$0")"
HERE="$(pwd)"
pause() { read -n 1 -s -r -p "Press any key to close."; echo; }

if [ "$(basename "$HERE")" = "SurplyLive" ]; then
  echo "This folder is already called SurplyLive. Nothing to do."
  pause; exit 0
fi
if curl -s -m 1 http://127.0.0.1:8765/status >/dev/null 2>&1; then
  echo "SurplyLive is still running. Quit it first (Cmd+Q), then double-click this file again."
  pause; exit 1
fi
NEW="$(dirname "$HERE")/SurplyLive"
if [ -e "$NEW" ]; then
  echo "There is already a folder called SurplyLive here:"
  echo "  $NEW"
  echo "Rename or remove that one first, then double-click this file again."
  pause; exit 1
fi

mv "$HERE" "$NEW" || { echo "Renaming failed."; pause; exit 1; }
cd "$NEW" || exit 1
# Put the new update script in place (it came along under a temporary name).
if [ -f update_mac.command.new ]; then
  mv update_mac.command.new update_mac.command && chmod +x update_mac.command
fi
[ -f presenter-cam.log ] && mv presenter-cam.log surplylive.log
echo "Folder renamed to: $NEW"
echo
echo "Now rebuilding the SurplyLive app for the new folder..."
echo
exec bash ./make_app_mac.command
