"""A stand-in ``restart-role --replan`` process: the re-plan's call made as the command makes it.

``python replan_stop_child.py <run dir> <fake binary>``. The re-plan's dry run, then its call
under the digest the dry run printed, inside the run's stop-signal guard, as the command runs
them: the call is the re-plan's real invoke, its binary the fake one, which says its pid and
runs until it is stopped. The run is a subscription run, so its login file is on disk while the
call runs. Every credential here is a dummy: no real one is ever loaded, no model is asked.
"""

from __future__ import annotations

import signal
import sys
from pathlib import Path

from loop_fakes import FakeMaterial
from test_a_person_restarts_a_module_that_ended_without_a_merge import NOTE
from test_a_person_s_restart_may_re_plan_its_module_once import BRIEF, ReplanStore

import physgate.orchestrator.replan as replan
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.events import read_events
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import RunConfig
from physgate.orchestrator.stop_signals import on_stop_signals

#: Fake content: no credential, only a stand-in for where one is put.
DUMMY = Credential(mode="subscription", secret="sk-ant-oat-dummy-not-a-credential")


def main(run_dir: Path, fake: Path) -> int:
    # As a command in the foreground of a terminal has them, whatever this test was started under.
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGHUP, signal.SIG_DFL)
    head = replay(read_events(run_dir / "events.jsonl")).run_head
    assert head is not None
    store = ReplanStore(head_at=head)

    def caller(config: RunConfig) -> replan.Caller:
        def make(prompt: str, workdir: Path, session_id: str) -> replan.Called:
            vars(replan).update(
                claude_binary=lambda: str(fake),
                binary_version=lambda binary=None: config.claude_version,
            )
            return replan.invoke(
                prompt,
                config=config,
                workdir=workdir,
                base_url=None,
                credential=DUMMY,
                session_id=session_id,
            )

        return make

    args = {
        "store_for": lambda _config: store,
        "subtask": "s2",
        "role": None,
        "note": NOTE,
        "by": "a person",
        "brief": BRIEF,
        "material": FakeMaterial(),
        "caller": caller,
    }
    with on_stop_signals():
        shown = replan.replan_role(run_dir, dry_run=True, sha256=None, **args)  # type: ignore[arg-type]
        replan.replan_role(run_dir, dry_run=False, sha256=shown.bound.sha256, **args)  # type: ignore[arg-type]
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
