#!/usr/bin/env bash
# R-ROLE-01's launch, from the launch commit's clean checkout, in the round account's own terminal.
#
#   launch.sh check      --fills FILE   the pre-flight refusals and the launch checks; starts nothing
#   launch.sh shakedown  --fills FILE   the never-counted shakedown on a practice version, then the
#                                       time rule's first application, printed for a person to commit
#   launch.sh held-out   --fills FILE   the held-out cell at the committed trials, and its report
#   launch.sh rule-two   --fills FILE   the time rule's second application, printed to commit
#   launch.sh visible    --fills FILE   the visible block (with the ablation arm where it fits)
#   launch.sh halt       --run-dir DIR  a stopped trial's halt: its kind and cause, nothing else
#
# Every value comes from the fill file; the launch refuses to start while any is unfilled. The
# sequencing, the refusals, the stops and what is never shown are in launch.py beside this file,
# whose module text says each. A start after a stop goes on from the launch's own ledger.
#
# Environment: RROLE_PHYSGATE, the physgate command (default "uv run --frozen physgate");
# RROLE_PYTHON, the interpreter that runs launch.py (default "uv run --frozen python").
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
read -r -a python <<< "${RROLE_PYTHON:-uv run --frozen python}"
exec "${python[@]}" "$here/launch.py" "$@"
