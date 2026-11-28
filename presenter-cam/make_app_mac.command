#!/bin/bash
# Double-click once to create "Presenter Cam.app" in your personal Applications folder.
# Run it again if you move this presenter-cam folder somewhere else.
cd "$(dirname "$0")"
HERE="$(pwd)"
APP="$HOME/Applications/Presenter Cam.app"
pause() { read -n 1 -s -r -p "Press any key to close."; echo; }

if [ ! -x .venv/bin/python ]; then
  echo "First run setup_mac.command (double-click it), then try again."
  pause; exit 1
fi

echo "Making Presenter Cam.app ..."
mkdir -p "$HOME/Applications"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

# 1. The icon (made with macOS's own sips and iconutil tools).
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
ICONSET="$TMP/AppIcon.iconset"
mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s assets/app-icon.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2))
  sips -z $d $d assets/app-icon.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns" \
  || echo "(The icon could not be made; the app still works.)"

# 2. The app's description for macOS (name, icon, why it uses the camera).
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Presenter Cam</string>
  <key>CFBundleDisplayName</key><string>Presenter Cam</string>
  <key>CFBundleIdentifier</key><string>local.presentercam.app</string>
  <key>CFBundleExecutable</key><string>PresenterCam</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.video</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>LSArchitecturePriority</key><array><string>arm64</string><string>x86_64</string></array>
  <key>NSCameraUsageDescription</key>
  <string>Presenter Cam shows your webcam with effects and sends it to OBS Virtual Camera.</string>
</dict>
</plist>
PLIST

# 3. The starter: opens the app from this folder, with the private Python environment.
printf '#!/bin/bash\n# Starts Presenter Cam from its folder. Made by make_app_mac.command.\nAPP_DIR=%q\n' "$HERE" \
  > "$APP/Contents/MacOS/PresenterCam"
cat >> "$APP/Contents/MacOS/PresenterCam" <<'STARTER'
if ! cd "$APP_DIR" 2>/dev/null || [ ! -x .venv/bin/python ]; then
  osascript -e 'display alert "Presenter Cam" message "The presenter-cam folder was moved or is not set up. Open the folder and double-click make_app_mac.command again."'
  exit 1
fi
LOG="$APP_DIR/presenter-cam.log"
[ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 1000000 ] && mv "$LOG" "$LOG.old"
echo "=== $(date) ===" >> "$LOG"
# Finder may start this script in Intel mode (Rosetta). The helpers are made for this Mac's own
# chip, so on Apple Silicon ask for the native (arm64) mode explicitly.
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = "1" ]; then
  exec /usr/bin/arch -arm64 ./.venv/bin/python launch.py >> "$LOG" 2>&1
fi
exec ./.venv/bin/python launch.py >> "$LOG" 2>&1
STARTER
chmod +x "$APP/Contents/MacOS/PresenterCam"

# 4. Made on this Mac, so it is trusted; a local signature keeps macOS permissions stable.
xattr -dr com.apple.quarantine "$APP" 2>/dev/null
codesign --force --sign - "$APP" >/dev/null 2>&1 || true
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" >/dev/null 2>&1 || true
touch "$APP"

echo
echo "Done! Presenter Cam is in your Applications folder:"
echo "  $APP"
echo "Start it from Launchpad or Spotlight (Cmd+Space, type Presenter Cam),"
echo "and drag it to your Dock if you like."
open -R "$APP"
pause
