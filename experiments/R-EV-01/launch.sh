#!/usr/bin/env bash
# R-EV-01's launch (CRITERIA.md §4.6): from a clean checkout of the run commit, at a plain
# terminal (never inside a harness or Claude Code session), in the account that holds the store.
#
#   launch.sh run --store STORE              one launch: the refusals, then the attempt the
#                                            launch records allow, its seeds and its reading
#   launch.sh practice                       the same launch on a practice store built by
#                                            `physgate tiers practice` in a new temporary folder
#   launch.sh lines --store STORE --out FILE the exit-0 lines, once the experiment has its ending
#
# It runs probe_launch.py beside this file with the evaluation environment's interpreter, synced
# at the run commit beforehand (UV_PROJECT_ENVIRONMENT=.venv-evaluation uv sync --frozen --group
# evaluation); what it refuses, records and prints is in that file's module text.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
python="$repo/.venv-evaluation/bin/python"
if [ ! -x "$python" ]; then
  echo '{"refused_because": "evaluation_environment_missing"}'
  echo "refused before seed 1: sync the evaluation environment at the run commit first"
  # A launch refused here is written to the log of refused launches too, as the module writes one.
  store="" prev=""
  for arg in "$@"; do
    case "$arg" in --store=*) store="${arg#--store=}" ;; esac
    if [ "$prev" = "--store" ]; then store="$arg"; fi
    prev="$arg"
  done
  withheld="$store/control/withheld"
  if [ "${1:-}" = "run" ] && [ -n "$store" ] && [ -d "$withheld" ] && [ ! -L "$withheld" ]; then
    (
      umask 077
      mkdir -p "$withheld/r-ev-01"
      printf '{"at": "%s", "attempt": null, "ends_experiment": false, "mode": "real", "refused_because": "evaluation_environment_missing", "words": "the evaluation environment is missing"}\n' \
        "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$withheld/r-ev-01/refused-launches.jsonl"
    )
  fi
  exit 1
fi
exec "$python" -I -B "$here/probe_launch.py" "$@"
