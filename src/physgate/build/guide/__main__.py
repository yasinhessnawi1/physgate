"""``python -m physgate.build.guide``: see :mod:`physgate.build.guide.components`."""

from __future__ import annotations

import sys

from physgate.build.guide.components import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
