#!/bin/bash
# Builds "Mac Clean Menu.app" next to server.py. Needs Xcode Command Line Tools (swiftc).
set -euo pipefail
cd "$(dirname "$0")/.."
APP="${1:-Mac Clean Menu.app}"   # optional: output path (used to make prebuilt/)
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
# Universal binary (Apple Silicon + Intel), runs on macOS 14+.
TMPB="$(mktemp -d)"
for arch in arm64 x86_64; do
  swiftc -O -swift-version 5 -target "$arch-apple-macos14.0" menubar/MacCleanMenu.swift \
    -o "$TMPB/MacCleanMenu-$arch" -framework AppKit -framework WebKit
done
lipo -create "$TMPB/MacCleanMenu-arm64" "$TMPB/MacCleanMenu-x86_64" -output "$APP/Contents/MacOS/MacCleanMenu"
rm -rf "$TMPB"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Mac Clean Menu</string>
  <key>CFBundleDisplayName</key><string>Mac Clean Menu</string>
  <key>CFBundleIdentifier</key><string>local.macclean.menu</string>
  <key>CFBundleExecutable</key><string>MacCleanMenu</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
  <key>NSAppTransportSecurity</key>
  <dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict>
</plist>
PLIST
codesign --force --sign - "$APP" >/dev/null 2>&1 || true
echo "Built: $(pwd)/$APP"
