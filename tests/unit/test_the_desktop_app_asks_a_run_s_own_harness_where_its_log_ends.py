"""What the desktop app asks before it resumes a run answers with the run's own next step.

The app shows whether a run is finished before a person confirms a resume. It has no reading of
a log of its own: it hands a few lines of Python to the run's own checkout. Those lines are taken
from the app's source here and run on a recorded log, so a name they use that moves or changes
turns this red. They only read.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
STEERING = REPOSITORY / "desktop" / "src-tauri" / "src" / "steering.rs"
RECORDED = Path(__file__).parent / "orchestrator" / "recorded" / "run_done_with_a_rejected_role"


def _asked() -> str:
    """The lines the app hands over, as the compiler reads them."""
    found = re.search(
        r'const NEXT_STEP_ASKED: &str = "(.*?)";', STEERING.read_text(encoding="utf-8"), re.DOTALL
    )
    assert found is not None
    return re.sub(r"\\\n\s*", "", found.group(1)).replace("\\n", "\n")


def _answer(log: Path) -> str:
    done = subprocess.run(
        [sys.executable, "-I", "-B", "-c", _asked(), str(log)],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return done.stdout.strip()


def test_a_finished_run_s_log_answers_done_and_one_cut_short_does_not(tmp_path: Path) -> None:
    log = tmp_path / "events.jsonl"
    recorded = (RECORDED / "events.jsonl").read_bytes()
    log.write_bytes(recorded)
    assert _answer(log) == "done"
    assert log.read_bytes() == recorded
    assert [path.name for path in tmp_path.iterdir()] == ["events.jsonl"]
    # The same run while it still had work left: its first half.
    lines = recorded.splitlines(keepends=True)
    log.write_bytes(b"".join(lines[: len(lines) // 2]))
    assert _answer(log) != "done"
