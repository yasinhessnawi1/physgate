"""A real whole-design export for the what-if rows, and doctored copies of it.

``whole_design_export`` holds the answer and the record the whole-design exporter wrote for a
recorded design's law: a recorded run's event log, the graph built through the store's own
writer with that design's coefficients, and its law file committed in a throwaway repository,
exactly as the exporter's own rows build them. The two files are the exporter's bytes, unedited.

A doctored copy changes the answer and names the new bytes' digest in the record, so a row
reaches the rule it is for instead of stopping at the digest.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from physgate.evaluation.whole.whatif import whole_design

EXPORT = Path(__file__).resolve().parent / "whole_design_export"
ANSWER_NAME = "answer.json"
RECORD_NAME = "answer.json.record.json"
ANSWER = (EXPORT / ANSWER_NAME).read_bytes()
RECORD = (EXPORT / RECORD_NAME).read_bytes()


@dataclass(frozen=True)
class Ask:
    """One change, as a caller asks for it."""

    name: str
    value: Any
    unit: str | None = None


def design(
    answer: bytes = ANSWER,
    record: bytes = RECORD,
    plant: bytes = whole_design.FROZEN_PLANT,
    answer_name: str = ANSWER_NAME,
) -> whole_design.Design:
    """The design of the export given, on the plant given."""
    return whole_design.read_design(
        answer, record, plant, answer_name=answer_name, record_name=RECORD_NAME
    )


def what_if(*asked: Ask, **source: Any) -> whole_design.WholeDesignWhatIf:
    """The what-if of the export with ``asked`` changed."""
    return whole_design.run_whole_design(design(**source), list(asked))


def doctored(
    change: Callable[[dict[str, Any]], None] | None = None,
    record_change: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[bytes, bytes]:
    """The export with its answer changed by ``change``, the record naming the new digest."""
    answer: dict[str, Any] = copy.deepcopy(json.loads(ANSWER))
    if change is not None:
        change(answer)
    raw = (json.dumps(answer, indent=2, sort_keys=True) + "\n").encode()
    record: dict[str, Any] = json.loads(RECORD)
    record["answer_sha256"] = hashlib.sha256(raw).hexdigest()
    if record_change is not None:
        record_change(record)
    return raw, json.dumps(record).encode()


def place(directory: Path, answer: bytes = ANSWER, record: bytes = RECORD) -> Path:
    """The export's two files written into ``directory``; the answer's path."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / ANSWER_NAME).write_bytes(answer)
    (directory / RECORD_NAME).write_bytes(record)
    return directory / ANSWER_NAME
