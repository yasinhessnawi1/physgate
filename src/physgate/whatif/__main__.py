"""``python -m physgate.whatif``: the what-if command."""

from __future__ import annotations

import sys

from physgate.whatif.cli import main

if __name__ == "__main__":
    sys.exit(main())
