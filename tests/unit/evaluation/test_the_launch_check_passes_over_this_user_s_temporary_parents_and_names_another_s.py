"""The launch check passes over this user's temporary parents, and names what it finds in another's.

Each user of the machine has its own two temporary parents (``/var/tmp/pgs-<uid>``,
``/var/tmp/pgh-<uid>``), and every measured session of this user is refused its own two and the
two as they were named before each user had its own (``/var/tmp/pgs``, ``/var/tmp/pgh``), where
one is left. Those the check passes over. Another user's parents no session of this user is
refused by rule: what lies there is read like any other place, and one this user cannot list is
named as not established, as every folder it cannot list is.

The source half reads the repository in a store the harness makes beneath its own temporary
place. Where that place cannot be made, the source is named unread in a finding, and every other
finding is still printed: the check never ends in a traceback.

A stand-in home, store and source repository, as the launch check's own rows use, and stand-in
parents beneath the test's own directory.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_the_launch_check_names_what_a_measured_session_could_read import _check, _stand_in

from physgate.evaluation.launch_check import launch_findings
from physgate.oslayer import harness_temp, session_temp


@pytest.fixture
def s(outside_tmp: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    monkeypatch.setattr("physgate.evaluation.launch_check.MACHINE_PLACES", ())
    base = Path(os.path.realpath(outside_tmp))
    # In place of /var/tmp, named before anything is made: walked as the machine's place is.
    var_tmp = base / "var-tmp"
    var_tmp.mkdir()
    monkeypatch.setattr(session_temp, "SESSION_TEMPS", str(var_tmp / "pgs"))
    monkeypatch.setattr(harness_temp, "HARNESS_TEMPS", str(var_tmp / "pgh"))
    monkeypatch.setattr(harness_temp, "_OWN", {})
    stand_in = _stand_in(base)
    stand_in.var_tmp = var_tmp
    return stand_in


def _material(place: Path, name: str = "run.json") -> Path:
    left = place / "c0ffee0123"
    left.mkdir(parents=True)
    (left / name).write_text("{}\n")
    return left


def _found(s: SimpleNamespace) -> list[tuple[str, str]]:
    found = launch_findings(store=s.store, source=s.source, home=s.home, also=(s.var_tmp,))
    return [(f.kind, f.place) for f in found]


def test_this_user_s_own_parents_and_the_ones_as_named_before_are_passed_over(
    s: SimpleNamespace,
) -> None:
    me = os.getuid()
    for name in (f"pgs-{me}", f"pgh-{me}", "pgs", "pgh"):
        (s.var_tmp / name).mkdir(mode=0o700)
        _material(s.var_tmp / name)
    assert _found(s) == []


def test_material_in_another_user_s_parent_this_user_can_list_is_named(
    s: SimpleNamespace,
) -> None:
    other = os.getuid() + 1
    left = _material(s.var_tmp / f"pgs-{other}", "raw.json")
    assert _found(s) == [("run_material_readable", str(left))]


def test_another_user_s_parent_this_user_cannot_list_is_named_not_established(
    s: SimpleNamespace,
) -> None:
    # As another user's parent, mode 700 and not this user's, is to this user: not listable.
    other = os.getuid() + 1
    closed = s.var_tmp / f"pgh-{other}"
    _material(closed)
    closed.chmod(0)
    try:
        if os.access(closed, os.R_OK):
            pytest.skip("this user lists a folder of mode 0 (a superuser)")
        assert _found(s) == [("not_established", str(closed))]
    finally:
        closed.chmod(0o700)


def test_the_check_prints_its_findings_when_its_store_cannot_be_made(
    s: SimpleNamespace,
) -> None:
    left = _material(s.home / "old")
    # The harness's temporary place is open to others, so no store is made beneath it: as
    # before each user had its own, and at this user's own name now.
    for name in ("pgh", f"pgh-{os.getuid()}"):
        (s.var_tmp / name).mkdir()
        (s.var_tmp / name).chmod(0o755)
    try:
        code, lines = _check(s)
    except OSError as exc:
        pytest.fail(f"the check ended in a traceback and printed nothing: {exc}")
    assert code == 1, lines
    assert f"finding: run_material_readable: {left}: it holds run.json" in lines, lines
    # Both reads that need a store: the branch's tree, and the objects no reference reaches.
    unread = [line for line in lines if line.startswith("finding: source_unreadable: ")]
    assert len(unread) == 2, lines
    assert all("the harness could not read it in a store of its own" in u for u in unread), lines
    assert all(f"pgh-{os.getuid()}" in u for u in unread), lines
    assert lines[-1] == f"launch check: {len(lines) - 1} finding(s)", lines
