#!/bin/bash
# Double-click once to create "SurplyLive.app" in your personal Applications folder.
# Run it again if you move this SurplyLive folder somewhere else.
cd "$(dirname "$0")"
HERE="$(pwd)"
APP="$HOME/Applications/SurplyLive.app"
pause() { read -n 1 -s -r -p "Press any key to close."; echo; }

if [ ! -x .venv/bin/python ]; then
  echo "First run setup_mac.command (double-click it), then try again."
  pause; exit 1
fi

echo "Making SurplyLive.app ..."
mkdir -p "$HOME/Applications"
rm -rf "$APP"
rm -rf "$HOME/Applications/Presenter Cam.app"   # the app's earlier name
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

# 2. The app's own program: a copy of Python's real program file, so that macOS sees ONE
#    native app called SurplyLive (its own name, icon, camera and Accessibility permission).
BASE="$(./.venv/bin/python -c 'import sys; print(sys.base_prefix)')"
PYBIN="$BASE/Resources/Python.app/Contents/MacOS/Python"
if [ ! -x "$PYBIN" ]; then
  echo "Could not find Python's program at: $PYBIN"
  echo "Please send this message to your developer."
  pause; exit 1
fi
cp "$PYBIN" "$APP/Contents/MacOS/PresenterCam"
chmod +x "$APP/Contents/MacOS/PresenterCam"

# 3. The app's description for macOS: name, icon, why it uses the camera, and where this
#    SurplyLive folder is (mac/sitecustomize.py starts the app from here).
./.venv/bin/python - "$APP/Contents/Info.plist" "$HERE" <<'PY'
import plistlib, sys
path, here = sys.argv[1], sys.argv[2]
info = {
    "CFBundleName": "SurplyLive",
    "CFBundleDisplayName": "SurplyLive",
    "CFBundleIdentifier": "local.surplylive.app",
    "CFBundleExecutable": "PresenterCam",
    "CFBundleIconFile": "AppIcon",
    "CFBundlePackageType": "APPL",
    "CFBundleShortVersionString": "1.1",
    "CFBundleVersion": "2",
    "LSMinimumSystemVersion": "13.0",
    "LSApplicationCategoryType": "public.app-category.video",
    "NSHighResolutionCapable": True,
    "LSArchitecturePriority": ["arm64", "x86_64"],
    "NSCameraUsageDescription":
        "SurplyLive shows your webcam with effects and sends it to OBS Virtual Camera.",
    "NSMicrophoneUsageDescription":
        "SurplyLive records your voice with the picture when you press Record.",
    "LSEnvironment": {
        "SURPLYLIVE_DIR": here,
        "PYTHONPATH": here + "/mac",
        "PYTHONNOUSERSITE": "1",
    },
}
with open(path, "wb") as fh:
    plistlib.dump(info, fh)
PY

# 4. Made on this Mac, so it is trusted; a local signature keeps macOS permissions stable.
xattr -dr com.apple.quarantine "$APP" 2>/dev/null
codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || echo "(Signing gave a warning; the app may still work.)"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" >/dev/null 2>&1 || true
touch "$APP"

# 5. macOS ties the Accessibility permission (for reading the Zoom and Teams chat) to the exact
#    app. A rebuilt app keeps a switch that looks on but no longer works, so clear it: SurplyLive
#    asks again when it starts.
tccutil reset Accessibility local.surplylive.app >/dev/null 2>&1 || true

echo
echo "Done! SurplyLive is in your Applications folder:"
echo "  $APP"
echo "Start it from Launchpad or Spotlight (Cmd+Space, type SurplyLive),"
echo "and drag it to your Dock if you like."
echo
echo "When SurplyLive starts, macOS asks for Accessibility again (to read the Zoom and Teams chat):"
echo "click Open System Settings, switch SurplyLive on, then restart SurplyLive."
open -R "$APP"
pause
