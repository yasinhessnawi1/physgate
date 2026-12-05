"""``python -m physgate.build.firmware``: see :mod:`physgate.build.firmware.run`."""

from __future__ import annotations

import sys

from physgate.build.firmware.run import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
