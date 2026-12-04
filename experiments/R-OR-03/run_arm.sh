#!/usr/bin/env bash
#
# One arm of R-OR-03, one phase, on the laptop: `run_arm.sh <arm> <phase> <out-root>`.
#
#   arm    fake | real | tool | session-request | session-tool | torn | detached
#   phase  shakedown (seeds 903-904) | registered (seeds 31-40)
#
# The seeds are the criteria's (CRITERIA.md section 5) and are not an argument, so a
# registered cycle cannot be run on another seed by a slip. The driver refuses, before any
# cycle, a dirty tree, src/ other than src/ at 1c5e988, a binary other than the pinned
# 2.1.301, an output directory that exists, and a failed point-7 positive control.
#
# Its records go to <out-root>/<phase>/<arm>/ (results.json, one directory per seed) and its
# log to <out-root>/<phase>/<arm>.log; copy both into evidence/ unchanged afterwards.

set -euo pipefail

arm="${1:?arm: fake | real | tool | session-request | session-tool | torn | detached}"
phase="${2:?phase: shakedown | registered}"
out_root="${3:?an output directory outside the repository}"

case "$phase" in
  shakedown) seeds="903-904" ;;
  registered) seeds="31-40" ;;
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
  --arm "$arm" --seeds "$seeds" --out "$out_root/$phase" 2>&1 | tee "$log"
exit "${PIPESTATUS[0]}"
