#!/usr/bin/env bash
#
# Rebuild kicanvas.js from KiCanvas's own source and say whether it is the file committed here.
#
# KiCanvas (https://github.com/theacodes/kicanvas, MIT, see LICENSE.md beside this script) is
# taken at one pinned commit, the changes in kicanvas.patch are applied, its own locked build
# dependencies are installed without running any install script, and its own esbuild setup
# bundles the entry the patch adds. Nothing of it is fetched when the page runs: the page loads
# the committed kicanvas.js from its own server.
#
#   ui/src/vendor/kicanvas/build.sh          rebuild in a temporary folder and compare
#   ui/src/vendor/kicanvas/build.sh --write  rebuild and replace the committed file
#
# Needs git, Node 22 and npm, and the network to reach GitHub and the npm registry.

set -euo pipefail

#: The pinned commit: "fix: file loading fails when path contains URL-encoded characters
#: (#192)", committed 2026-04-28.
COMMIT=b031159eb74aaa7eef2b026fd85d35bc05ff2095
REPOSITORY=https://github.com/theacodes/kicanvas.git

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

git clone --quiet "$REPOSITORY" "$work/kicanvas"
git -C "$work/kicanvas" checkout --quiet "$COMMIT"
git -C "$work/kicanvas" apply "$here/kicanvas.patch"
(cd "$work/kicanvas" && npm ci --ignore-scripts --no-audit --no-fund >/dev/null)

banner="/*! KiCanvas (c) 2022 Alethea Katherine Flowers, MIT License: see LICENSE.md and \
THIRD_PARTY_NOTICES.txt beside this file. Built from ${REPOSITORY} at ${COMMIT} with the \
changes in kicanvas.patch, by build.sh. */"

(
  cd "$work/kicanvas"
  BANNER="$banner" node --input-type=module -e '
    const { bundle } = await import("./scripts/bundle.js");
    const { context } = await bundle({
      entryPoints: ["src/embed-only.ts"],
      outfile: "out/kicanvas.js",
      minify: true,
      banner: { js: process.env.BANNER },
    });
    const result = await context.rebuild();
    await context.dispose();
    if (result.errors.length > 0 || result.warnings.length > 0) process.exit(1);
  ' >/dev/null
)

built="$work/kicanvas/out/kicanvas.js"
if [[ "${1:-}" == "--write" ]]; then
  cp "$built" "$here/kicanvas.js"
  shasum -a 256 "$here/kicanvas.js"
elif cmp -s "$built" "$here/kicanvas.js"; then
  echo "kicanvas.js is the file this script builds: $(shasum -a 256 "$built" | cut -d' ' -f1)"
else
  echo "kicanvas.js differs from the file this script builds" >&2
  exit 1
fi
