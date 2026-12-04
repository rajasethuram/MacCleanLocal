#!/bin/bash
# Maintainer only: rebuild prebuilt/MacCleanMenu.app after changing MacCleanMenu.swift or build.sh, then commit it.
# Friends' Macs use this copy, so they never need a working Swift compiler.
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf prebuilt/MacCleanMenu.app
mkdir -p prebuilt
bash menubar/build.sh prebuilt/MacCleanMenu.app
cat menubar/MacCleanMenu.swift menubar/build.sh | shasum -a 256 | cut -d' ' -f1 > prebuilt/source_hash
lipo -archs prebuilt/MacCleanMenu.app/Contents/MacOS/MacCleanMenu
