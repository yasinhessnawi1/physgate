"""``python -m physgate.build.models3d``: see :mod:`physgate.build.models3d.convert`."""

from __future__ import annotations

import sys

from physgate.build.models3d.convert import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
