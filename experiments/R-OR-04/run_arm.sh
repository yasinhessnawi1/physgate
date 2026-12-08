#!/usr/bin/env bash
#
# One arm of R-OR-04, one phase, on the laptop:
#
#   run_arm.sh <arm> <phase> <out-root> <pin>
#
#   arm    fake | real | tool | session-request | session-tool | torn | detached
#   phase  shakedown (seeds 991-992) | registered (seeds 43-52)
#   pin    the pinned master commit of CRITERIA.md section 2, its full hash
#
# The seeds are the criteria's (CRITERIA.md section 5) and are not an argument, so a
# registered cycle cannot be run on another seed by a slip. The driver refuses, before any
# cycle, a dirty tree, src/ other than src/ at the pin, a run commit that changes anything
# outside tests/ and experiments/R-OR-04/ against the pin, a binary other than the pinned
# 2.1.301 (real-binary arms), an output directory that exists, and a failed point-7
# positive control.
#
# Its records go to <out-root>/<phase>/<arm>/ (results.json, one directory per seed) and its
# log to <out-root>/<phase>/<arm>.log; copy both into evidence/ unchanged afterwards.

set -euo pipefail

arm="${1:?arm: fake | real | tool | session-request | session-tool | torn | detached}"
phase="${2:?phase: shakedown | registered}"
out_root="${3:?an output directory outside the repository}"
pin="${4:?the pinned commit, its full hash (CRITERIA.md section 2)}"

case "$phase" in
  shakedown) seeds="991-992" ;;
  registered) seeds="43-52" ;;
  *) echo "phase must be shakedown or registered, not $phase" >&2; exit 2 ;;
esac

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

export PHYSGATE_CLAUDE_BIN="${PHYSGATE_CLAUDE_BIN:-$HOME/pinned/claude-2.1.301-macos}"
export DISABLE_AUTOUPDATER=1

mkdir -p "$out_root/$phase"
log="$out_root/$phase/$arm.log"
if [ -e "$log" ]; then
  echo "refused: $log already exists" >&2
  exit 2
fi

uv run --frozen python tests/integration/orchestrator/kill_cycles.py \
  --arm "$arm" --seeds "$seeds" --pin "$pin" --out "$out_root/$phase" 2>&1 | tee "$log"
exit "${PIPESTATUS[0]}"
