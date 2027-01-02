#!/usr/bin/env bash
#
# Build the operator UI and stamp the build with the digest of its sources.
#
# `physgate ui` refuses to serve a build whose stamp does not match the sources in the
# checkout, so a stale UI is never served; the stamp is written by the same Python code that
# checks it, so the two cannot disagree about what was hashed.
#
# The packages are installed first when they are not the ones the lockfile names: a pull can add
# a package, and a build without it stops with an import it cannot resolve. pnpm keeps a copy of
# the lockfile it installed from, so when the two are equal nothing is installed and no network
# is needed.

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

if ! cmp -s ui/pnpm-lock.yaml ui/node_modules/.pnpm/lock.yaml; then
  echo "The UI's packages are not the ones its lockfile names; installing them."
  (cd ui && pnpm install --frozen-lockfile)
fi
(cd ui && pnpm run build)
uv run python -m physgate.ui.assets stamp ui
