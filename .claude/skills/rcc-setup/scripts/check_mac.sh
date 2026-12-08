#!/usr/bin/env bash
# Is this Mac ready for the Research Control Center? Read-only: one line per check, then, with --tests, the tool's
# tests once with each file's time (a failing file is run again alone, and its last lines shown).
#   bash .claude/skills/rcc-setup/scripts/check_mac.sh [--tests]
# Lines: "ok", "MISSING" (setup can't go on without it), "note" (works, but read it). Exit 1 if anything is MISSING
# or a test fails.
set -u
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)" || exit 2
[ -f hub/server.py ] && [ -f site.example.env ] || { echo "Run this inside the Research Control Center folder."; exit 2; }

missing=0
say() { printf '%-8s %s\n' "$1" "$2"; [ "$1" = MISSING ] && missing=$((missing + 1)); return 0; }

echo "== This Mac"
if [ "$(uname -s)" = Darwin ]; then say ok "macOS $(sw_vers -productVersion 2>/dev/null)"
else say note "not macOS: the app and the office window are Mac-only; the hub and agents may still run"; fi
case "$(uname -m)" in
  arm64) say ok "Apple silicon" ;;
  *) say note "$(uname -m): app/build.sh targets arm64; change its -target arm64-... to x86_64-... first" ;;
esac
if command -v python3 >/dev/null 2>&1; then
  v=$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])')
  if python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then say ok "python3 $v"
  else say MISSING "python3 $v: the hub needs 3.9 or newer"; fi
else say MISSING "python3: install Python 3.9 or newer"; fi
if xcode-select -p >/dev/null 2>&1 && xcrun --find swiftc >/dev/null 2>&1; then say ok "Command Line Tools (swiftc builds the app)"
else say MISSING "Command Line Tools: xcode-select --install (app/build.sh compiles the app with swiftc)"; fi

echo "== Claude Code"
if command -v claude >/dev/null 2>&1; then
  say ok "claude $(claude --version 2>/dev/null | head -1)"
  if claude auth status 2>/dev/null | grep -q '"loggedIn": *true'; then say ok "signed in"
  else say MISSING "not signed in: run claude, then /login"; fi
else say MISSING "claude: install Claude Code (every agent runs on it)"; fi

echo "== Optional"
if command -v pdftoppm >/dev/null 2>&1; then say ok "poppler (Fock and Hartree can read PDF pages)"
else say note "no poppler: brew install poppler, so Fock and Hartree can read PDFs of papers"; fi
if command -v jupyter >/dev/null 2>&1 || [ -n "${RCC_JUPYTER:-}" ]; then say ok "jupyter (reading lists also as HTML notebooks)"
else say note "no jupyter: reading lists come as Markdown only"; fi
if python3 -c 'import pptx, PIL' 2>/dev/null; then say ok "python-pptx (PowerPoint export)"
else say note "no python-pptx: only the PowerPoint export needs it (pip install python-pptx pillow)"; fi

echo "== Already here"
app="${RCC_APP_DIR:-/Applications}/Research Command Center.app"
if [ -e "$app" ]; then
  say note "$app exists: app/build.sh replaces it. If it is another lab's, build yours with RCC_APP_DIR=~/Applications"
else say ok "no app built yet in ${RCC_APP_DIR:-/Applications}"; fi
port="${RCC_PORT:-8765}"
if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
  say note "something listens on 127.0.0.1:$port (a hub already running?): if it isn't this folder's, use RCC_PORT=8766 python3 hub/server.py"
else say ok "port $port is free"; fi
if [ -f site.env ]; then say note "site.env exists: edit it rather than copying the example over it"
else say ok "no site.env yet (step 3 makes it)"; fi
push=$(git remote -v 2>/dev/null | awk '$3 == "(push)" && $2 != "no-push" {print $1 " " $2}' | head -1)
if [ -n "$push" ]; then say note "git can push to $push: cut it before the lab holds anything (git remote set-url --push <remote> no-push)"
else say ok "no git remote to push to"; fi

rc=0
[ "$missing" -gt 0 ] && rc=1
if [ "${1:-}" = --tests ]; then
  echo "== The tool's tests (a few minutes in all)"
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/rcc-tests.XXXXXX")
  start=$(date +%s)
  for t in hub/test_*.py hub/lab/test_guard.py cluster/hooks/test_guard.py cluster/station/test_*.py; do
    [ -f "$t" ] || continue
    log="$tmp/$(echo "$t" | tr / _).log"
    s=$(date +%s)
    if TMPDIR="$tmp" python3 "$t" >"$log" 2>&1 </dev/null; then
      printf 'ok   %4ss  %s\n' $(( $(date +%s) - s )) "$t"
    elif TMPDIR="$tmp" python3 "$t" >"$log.again" 2>&1 </dev/null; then
      printf 'ok   %4ss  %s  (failed once in the loop, passed alone: timing-sensitive, not a setup problem)\n' $(( $(date +%s) - s )) "$t"
    else
      printf 'FAIL %4ss  %s; its last lines:\n' $(( $(date +%s) - s )) "$t"
      grep -v '^ok ' "$log.again" | tail -12 | sed 's/^/       /'
      rc=1
    fi
  done
  echo "   $(( $(date +%s) - start ))s in all"
  rm -rf "$tmp"
fi
exit "$rc"
