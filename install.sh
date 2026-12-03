#!/usr/bin/env bash
# Build both apps and install them on the connected watch.
#   ./install.sh            build + install on the only connected device
#   ./install.sh SERIAL     pick a device (see `adb devices`)
#   ./install.sh --reset    also reinstall the face from scratch (needed after reordering
#                           ComplicationSlots in watchface.xml; resets the accent color)
#   ./install.sh --release  the release builds: the companion shrinks from ~34 MB to ~2.5 MB
#                           (quicker over wireless debugging), but has no DebugSettingsReceiver,
#                           which the emulator tests need
set -euo pipefail
cd "$(dirname "$0")"

ADB="${ANDROID_HOME:-$HOME/Library/Android/sdk}/platform-tools/adb"
RESET=false
BUILD=debug
SERIAL=""
for arg in "$@"; do
  case "$arg" in
    --reset) RESET=true ;;
    --release) BUILD=release ;;
    *) SERIAL="$arg" ;;
  esac
done

if [ -z "$SERIAL" ]; then
  SERIAL=$("$ADB" devices | awk 'NR > 1 && $2 == "device" { print $1 }' | grep -v '^emulator' | head -1 || true)
fi
if [ -z "$SERIAL" ]; then
  echo "No watch connected. Connect it via USB or wireless debugging (see README) and try again." >&2
  exit 1
fi
adb() { "$ADB" -s "$SERIAL" "$@"; }

if [ -z "${JAVA_HOME:-}" ] || [ ! -x "$JAVA_HOME/bin/java" ]; then
  JAVA_HOME=$(/usr/libexec/java_home -v 17 2>/dev/null || ls -d /opt/homebrew/Cellar/openjdk@17/*/libexec/openjdk.jdk/Contents/Home | tail -1)
  export JAVA_HOME
fi

echo "Building..."
./gradlew -q "assemble$(tr a-z A-Z <<<"${BUILD:0:1}")${BUILD:1}"

echo "Installing on $SERIAL..."
adb install -r "companion/build/outputs/apk/$BUILD/companion-$BUILD.apk"
if $RESET; then
  adb uninstall dev.lennard.calendial.watchface >/dev/null || true
fi
adb install -r "watchface/build/outputs/apk/$BUILD/watchface-$BUILD.apk"

adb shell am broadcast -a com.google.android.wearable.app.DEBUG_SURFACE \
  --es operation set-watchface --es watchFaceId dev.lennard.calendial.watchface >/dev/null
echo "Done. Calendial is the active watch face."
