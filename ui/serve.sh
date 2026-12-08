#!/usr/bin/env bash
# Open the office: starts the local server (page + live lab state + panel buttons) and opens
# it in your browser. Run `ssh <cluster>` first (on its VPN if you need one) for live data from that cluster.
cd "$(dirname "$0")/.."
(sleep 1.5; open "http://127.0.0.1:8765/ui/office.html") &
exec python3 hub/server.py
