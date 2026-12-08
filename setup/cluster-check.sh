#!/usr/bin/env bash
# Read-only readiness check for running Claude agents on a cluster.
# Run once on a login node, then once inside an interactive allocation, e.g.:
#   bash cluster-check.sh
#   srun -p <debug-partition> -A <account> -N1 -n1 -t 00:05:00 --pty bash cluster-check.sh
# Paste the full output back into the control-center chat.

where="login node"
[ -n "$SLURM_JOB_ID" ] && where="compute node (job $SLURM_JOB_ID)"
echo "== $(hostname) — $where"

echo "== Outbound HTTPS (HTTP code = reachable, 000 = blocked/timeout)"
for url in \
  https://api.anthropic.com \
  https://claude.ai \
  https://pypi.org/simple/ \
  https://export.arxiv.org/api/query \
  https://api.crossref.org/works \
  https://api.materialsproject.org
do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 "$url")
  printf '  %-40s %s\n' "$url" "$code"
done
env | grep -i '^https\?_proxy=' | sed 's/=.*/=<set>/' | sed 's/^/  proxy: /'

echo "== Tools"
for t in claude node python3 git tmux screen sbatch squeue sacct module; do
  if command -v "$t" >/dev/null 2>&1 || type "$t" >/dev/null 2>&1; then
    printf '  %-8s yes\n' "$t"
  else
    printf '  %-8s MISSING\n' "$t"
  fi
done
command -v claude  >/dev/null && echo "  claude  $(claude --version 2>/dev/null)"
command -v python3 >/dev/null && echo "  python  $(python3 -c 'import sys; print(sys.version.split()[0])')  (the station needs >= 3.6, stdlib only)"

echo "== Home space"
df -Ph "$HOME" 2>/dev/null | tail -1 | awk '{print "  " $4 " free on " $6}'
