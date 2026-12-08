#!/bin/bash
# Build "Research Command Center.app" into /Applications (or $RCC_APP_DIR).
# Needs only the Command Line Tools (swiftc, iconutil, codesign).
set -euo pipefail
cd "$(dirname "$0")"
DEST="${RCC_APP_DIR:-/Applications}"
APP="$DEST/Research Command Center.app"
BUILD=build

rm -rf "$BUILD"
mkdir -p "$BUILD"
echo "icon…"
swiftc -O icon.swift -o "$BUILD/icon"
"$BUILD/icon" "$BUILD/AppIcon.iconset"
iconutil -c icns "$BUILD/AppIcon.iconset" -o "$BUILD/AppIcon.icns"

echo "webpdf…"                                     # the hub's PDF printer (WebKit), for slide exports
mkdir -p ../hub/tools
swiftc -O -target arm64-apple-macos13.0 -framework Cocoa -framework WebKit webpdf.swift -o ../hub/tools/webpdf
echo "webshot…"                                    # read-only WebKit screenshots, for docs/guide
swiftc -O -target arm64-apple-macos13.0 -framework Cocoa -framework WebKit webshot.swift -o ../hub/tools/webshot

echo "app…"
swiftc -O -target arm64-apple-macos13.0 -framework Cocoa -framework WebKit RCC.swift \
  -o "$BUILD/Research Command Center"

if pgrep -xq "Research Command Center"; then
  echo "note: the app is running; quit and reopen it to use the new build."
fi
mkdir -p "$DEST"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp Info.plist "$APP/Contents/Info.plist"
# This copy of the project, and the app's identifier from site.env (keep one you used before: its settings stay).
PROJECT="$(cd .. && pwd)"
BUNDLE_ID="$( { grep -E '^RCC_BUNDLE_ID=' ../site.env 2>/dev/null || true; } | tail -n 1 | sed -E 's/^RCC_BUNDLE_ID="?([^"]*)"?.*/\1/')"
plutil -replace RCCProjectDir -string "$PROJECT" "$APP/Contents/Info.plist"
plutil -replace CFBundleIdentifier -string "${BUNDLE_ID:-local.research-control-center}" "$APP/Contents/Info.plist"
cp "$BUILD/Research Command Center" "$APP/Contents/MacOS/"
cp "$BUILD/AppIcon.icns" "$APP/Contents/Resources/"
codesign --force -s - "$APP"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP"
echo "built: $APP"
