"""A guide's verdict is worked out once for its bytes, and no other guide waits for it."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor

import pytest
from ui_guide_rig import FILES, guide_data

from physgate.build.guide import folder
from physgate.build.guide.check import Checked
from physgate.build.guide.schema import Guide

WAIT = 10.0
HELD = {name: data for name, (data, _) in FILES.items()}
GUIDE = Guide.model_validate_json(json.dumps(guide_data()))
OTHER = Guide.model_validate_json(json.dumps({**guide_data(), "title": "Another stand"}))


class Rules:
    """Rules that take until ``go`` for the first guide, and no time for the other."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.started, self.go = threading.Event(), threading.Event()

    def __call__(self, guide: Guide, _files: Mapping[str, bytes], _sha256: str) -> Checked:
        self.asked.append(guide.title)
        if guide.title == GUIDE.title:
            self.started.set()
            assert self.go.wait(WAIT)
        return Checked((), (guide.title,))


@pytest.fixture
def rules(monkeypatch: pytest.MonkeyPatch) -> Iterator[Rules]:
    held = Rules()
    monkeypatch.setattr(folder, "check", held)
    monkeypatch.setattr(folder, "_verdicts", {})
    yield held
    held.go.set()


def test_a_slow_guide_does_not_hold_up_another_one(rules: Rules) -> None:
    with ThreadPoolExecutor(2) as pool:
        slow = pool.submit(folder.verdict, GUIDE, "a", HELD)
        try:
            assert rules.started.wait(WAIT)
            quick = pool.submit(folder.verdict, OTHER, "b", HELD)
            assert quick.result(WAIT / 2).ran == ("Another stand",)
            assert not slow.done()
        finally:
            rules.go.set()
        assert slow.result(WAIT).ran == (GUIDE.title,)


def test_requests_for_one_guide_at_once_share_one_answer(rules: Rules) -> None:
    with ThreadPoolExecutor(4) as pool:
        asked = [pool.submit(folder.verdict, GUIDE, "a", HELD) for _ in range(4)]
        try:
            assert rules.started.wait(WAIT)
        finally:
            rules.go.set()
        answers = [one.result(WAIT) for one in asked]
    assert rules.asked == [GUIDE.title]
    assert all(answer is answers[0] for answer in answers)


def test_the_oldest_answers_are_dropped_and_asked_for_again(rules: Rules) -> None:
    for n in range(20):
        folder.verdict(OTHER, str(n), HELD)
    assert len(folder._verdicts) <= folder._KEPT + 1
    folder.verdict(OTHER, "19", HELD)
    assert len(rules.asked) == 20
    folder.verdict(OTHER, "0", HELD)
    assert len(rules.asked) == 21


def test_rules_that_break_off_leave_no_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(folder, "_verdicts", {})

    def broken(_guide: Guide, _files: Mapping[str, bytes], _sha256: str) -> Checked:
        msg = "broken off"
        raise RuntimeError(msg)

    monkeypatch.setattr(folder, "check", broken)
    with pytest.raises(RuntimeError, match="broken off"):
        folder.verdict(OTHER, "c", HELD)
    monkeypatch.setattr(folder, "check", lambda _guide, _files, _sha256: Checked((), ("again",)))
    assert folder.verdict(OTHER, "c", HELD).ran == ("again",)
