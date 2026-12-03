#!/bin/bash
# Double-click in Finder to start Mac Clean Local. Close this window to stop it.
cd "$(dirname "$0")"
lsof -ti tcp:8765 -sTCP:LISTEN >/dev/null 2>&1 && { open "http://127.0.0.1:8765/"; exit 0; }
exec /usr/bin/python3 "$PWD/server.py"
