"""``python -m physgate.evaluation.whole.whatif``: one what-if of a run's exported design."""

from __future__ import annotations

import sys

from physgate.evaluation.whole.whatif.cli import main

if __name__ == "__main__":
    sys.exit(main())
