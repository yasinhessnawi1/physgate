"""``python -m physgate.build.schematics``: see :mod:`physgate.build.schematics.run`."""

from __future__ import annotations

import sys

from physgate.build.schematics.run import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
