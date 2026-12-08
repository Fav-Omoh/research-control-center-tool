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
for t in claude node python3 git rsync setsid tmux screen sbatch squeue sacct module; do
  if command -v "$t" >/dev/null 2>&1 || type "$t" >/dev/null 2>&1; then
    printf '  %-8s yes\n' "$t"
  else
    printf '  %-8s MISSING\n' "$t"
  fi
done
command -v claude  >/dev/null && echo "  claude  $(claude --version 2>/dev/null)"
command -v python3 >/dev/null && echo "  python  $(python3 -c 'import sys; print(sys.version.split()[0])')  (the station needs >= 3.6, stdlib only)"

echo "== Sandbox for researchers' scripts (rcc-py)"
if command -v bwrap >/dev/null 2>&1 && bwrap --ro-bind / / true 2>/dev/null; then
  echo "  bwrap    works (the default)"
else
  echo "  bwrap    NOT usable: set RCC_SANDBOX=\"singularity\" in <id>.env if singularity or apptainer works"
fi
for t in singularity apptainer; do
  command -v "$t" >/dev/null 2>&1 && echo "  $t  $($t --version 2>/dev/null | head -1)"
done
echo "  (singularity or apptainer may need a module load first: module avail 2>&1 | grep -iE 'singularity|apptainer')"

echo "== Home space"
df -Ph "$HOME" 2>/dev/null | tail -1 | awk '{print "  " $4 " free on " $6}'

# The rest is what <id>.resources.json and <id>.md need (login node only; all read-only).
[ -n "$SLURM_JOB_ID" ] && exit 0
echo "== Partitions: name, state, time limit, nodes, cores and memory (MB) per node, GPUs"
command -v sinfo >/dev/null 2>&1 && sinfo -o '  %-14P %-5a %-11l %-6D %-5c %-8m %G' 2>/dev/null          # * marks the default partition
command -v scontrol >/dev/null 2>&1 && scontrol show partition 2>/dev/null | tr ' ' '\n' \
  | grep -E '^(PartitionName|MaxNodes|MaxTime|DefMemPerCPU|MaxMemPerNode|TRESBillingWeights|QoS)=' \
  | paste -sd' ' - | sed 's/ PartitionName=/\n  PartitionName=/g; s/^PartitionName=/  PartitionName=/'
echo "== Your accounts, partitions and QOS"
command -v sacctmgr >/dev/null 2>&1 && sacctmgr -nP show assoc user="$USER" format=account,partition,qos 2>/dev/null | sed 's/^/  /'
echo "== After the time limit (seconds a job gets to copy results back)"
command -v scontrol >/dev/null 2>&1 && scontrol show config 2>/dev/null | grep -E '^(KillWait|OverTimeLimit) ' | sed 's/^/  /'
echo "== Quota commands here"
for t in getquota myquota quota lfs mmlsquota; do command -v "$t" >/dev/null 2>&1 && printf '  %s\n' "$t"; done
echo "== Modules (names vary: search for yours with module spider <program>)"
type module >/dev/null 2>&1 && echo "  module system: $(module --version 2>&1 | head -1 | tr -s ' ')" || echo "  no module command in this shell"
for m in poppler miniconda anaconda miniforge apptainer singularity; do
  type module >/dev/null 2>&1 && module -t avail "$m" 2>&1 | grep -iv -e '^/' -e ':$' -e '^$' | head -2 | sed "s/^/  $m: /"
done
