#!/usr/bin/env bash
# Copy the cluster kit to a cluster and run the guard and station self-tests there (test_stage.py takes about 20 s;
# test_viz.py, rcc-structure's viewer exports, a few seconds).
#   hub/deploy.sh <cluster>              (a cluster listed in site.env: RCC_CLUSTERS, RCC_KIT_<CLUSTER>)
# Deletes nothing on the cluster except stale copies in config/memory/ (the researchers' memory, mirrored from the
# hub), so task outputs are safe.
set -euo pipefail
CLUSTER="$1"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$HERE/site.env" ] || { echo "No site.env: copy site.example.env to site.env and fill it in." >&2; exit 1; }
. "$HERE/site.env"                             # this lab's owner, accounts and places (stays on this Mac)
ENV_FILE="$HERE/cluster/config/clusters/$CLUSTER.env"
[ -f "$ENV_FILE" ] || { echo "No $ENV_FILE" >&2; exit 1; }

KIT_VAR="RCC_KIT_$(printf '%s' "$CLUSTER" | tr 'a-z-' 'A-Z_')"
[[ "$CLUSTER" =~ ^[a-z0-9][a-z0-9_-]*$ ]] && [ -n "${!KIT_VAR:-}" ] \
  || { echo "No remote path configured for $CLUSTER (site.env: $KIT_VAR)" >&2; exit 1; }
REMOTE_RCC="${!KIT_VAR}"

ssh "$CLUSTER" "mkdir -p $REMOTE_RCC"
rsync -a --exclude='__pycache__' --exclude='.DS_Store' --exclude='clusters/' --exclude='tasks/' --exclude='run/' \
  "$HERE/cluster/" "$CLUSTER:$REMOTE_RCC/"
# The cluster's own settings, plus who the lab works for (the station and the researchers' guard name them).
OWNER="${RCC_OWNER:-PI}"; OWNER="${OWNER//[\\\"]/}"
{ cat "$ENV_FILE"; printf '\n# From site.env (hub/deploy.sh)\nRCC_OWNER="%s"\nRCC_CLUSTER="%s"\n' "$OWNER" "$CLUSTER"; } \
  | ssh "$CLUSTER" "cat > $REMOTE_RCC/config/local.env"
# The researchers' instructions name the lab's owner ({{OWNER}} and friends, from site.env): filled in here.
ROLES_OUT="$(mktemp -d)"; trap 'rm -rf "$ROLES_OUT"' EXIT
for f in "$HERE"/cluster/config/roles/*.md; do python3 "$HERE/hub/site_config.py" render "$f" > "$ROLES_OUT/$(basename "$f")"; done
rsync -a "$ROLES_OUT/" "$CLUSTER:$REMOTE_RCC/config/roles/"
rsync -a "${ENV_FILE%.env}.resources.json" "$CLUSTER:$REMOTE_RCC/config/resources.json"   # partitions and billing, for rcc-usage plan
[ -f "${ENV_FILE%.env}.md" ] && python3 "$HERE/hub/site_config.py" render "${ENV_FILE%.env}.md" \
  | ssh "$CLUSTER" "cat > $REMOTE_RCC/config/cluster-notes.md"
ssh "$CLUSTER" "mkdir -p $REMOTE_RCC/config/systems"                     # lab standards and system pages (rcc-run reads them)
[ -f "$HERE/hub/lab/STANDARDS.md" ] && rsync -a "$HERE/hub/lab/STANDARDS.md" "$CLUSTER:$REMOTE_RCC/config/standards.md"
mkdir -p "$HERE/hub/lab/systems"                                          # a new lab has no system pages yet
rsync -a --include='*.md' --exclude='*' "$HERE/hub/lab/systems/" "$CLUSTER:$REMOTE_RCC/config/systems/"
if [ -d "$HERE/hub/lab/memory/cluster" ]; then                           # the researchers' memory (only this folder is mirrored)
  rsync -a --delete "$HERE/hub/lab/memory/cluster/" "$CLUSTER:$REMOTE_RCC/config/memory/"
fi
# chmod 700: task folders hold POTCARs, so the kit is owner-only (after rsync, which copies modes).
ssh "$CLUSTER" "cd $REMOTE_RCC && chmod 700 . && chmod +x bin/* hooks/guard.py && mkdir -p tasks .tmp \
  && for t in hooks/test_guard.py station/test_qe.py station/test_steps.py station/test_viz.py station/test_stage.py station/test_vasp_launch.py; do printf '%s: ' \$t; TMPDIR=\$PWD/.tmp python3 \$t | tail -1; done; rm -rf .tmp"
# Restart a running station so it runs the new code.
if ssh "$CLUSTER" "$REMOTE_RCC/bin/rcc-station status" | grep -q "^station   RUNNING"; then
  # Wait until the old station has really exited (it may be mid-check, or on another login node).
  ssh "$CLUSTER" "$REMOTE_RCC/bin/rcc-station stop >/dev/null; for i in \$(seq 1 30); do $REMOTE_RCC/bin/rcc-station status | grep -q '^station   NOT RUNNING' && break; sleep 3; done; $REMOTE_RCC/bin/rcc-station start" | head -2
fi
