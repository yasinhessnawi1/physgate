"""Every call of a set is the run's own decomposition call, sent the run's prompt first.

A set makes its calls through ``decompose.call``, so each answer is judged by the validator a run's
plan is judged by, all but how a module's directory is written, and each stream is written,
redacted and sealed as a run's is. What the binary is given on its standard input is, for the first
call, the prompt a run's first call is sent for the same brief and parameters, byte for byte (the
library section included); for each later call, those same bytes and then one sentence, which names
the earlier validated alternatives by their modules, roles and interface nodes and nothing else of
them.

The package spawns nothing itself and holds no validator of its own: read from its source.
"""

from __future__ import annotations

import ast
import hashlib
import uuid
from pathlib import Path

import pytest
from concepts_rig import (
    BRIEF,
    DOMAIN_ROLES,
    FIRST,
    SECOND,
    SEED,
    made,
    request_of,
    stand_in_binary,
    stream,
    the_run_s_call,
)

import physgate.concepts
from physgate.concepts.propose import (
    ConceptsError,
    added_sentence,
    prompt_of,
    propose,
    session_id_of,
)
from physgate.orchestrator.credentials import REDACTED_TEXT
from physgate.orchestrator.decompose import PLANNER_LIBRARY_BEGIN, Outcome, prompt_a_run_sends
from physgate.orchestrator.trajectory import seal

PACKAGE = Path(physgate.concepts.__file__).resolve().parent

#: The sentence the second call is sent after an alternative that planned ``FIRST``, written
#: here word for word and not taken from the code.
AFTER_FIRST = (
    "This plan is one of several alternatives for the same brief: give an architecture, the "
    "division into modules and the interface nodes between them, that differs from each "
    "earlier alternative, named here by its modules with their roles and its interface nodes: "
    "alternative 1: modules drive (control), fw (firmware); interface nodes iface.drive."
)
AFTER_BOTH = AFTER_FIRST[:-1] + (
    "; alternative 2: modules balance (control), steer (control), loop (firmware); "
    "interface nodes iface.tilt, iface.torque."
)


def _run_prompt(library: Path | None, ceiling: int) -> str:
    return prompt_a_run_sends(
        BRIEF, list(DOMAIN_ROLES), parts=False, skills="on", library=library, token_ceiling=ceiling
    )


def test_the_first_call_is_sent_the_run_s_prompt_byte_for_byte_and_nothing_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, binary, request = made(tmp_path, monkeypatch, stream(FIRST))
    base = _run_prompt(request.library, request.config.token_ceiling)
    assert PLANNER_LIBRARY_BEGIN in base, "the run's prompt was built with no library section"
    (prompt,) = binary.prompts
    assert prompt.encode("utf-8") == base.encode("utf-8")
    (one,) = record.alternatives
    assert one.added_sentence == "" and one.differs_from == ()
    assert one.prompt_sha256 == hashlib.sha256(base.encode()).hexdigest()
    assert one.prompt_sha256 == record.run_prompt_sha256
    assert record.run_prompt_bytes.value == len(base.encode()) == one.prompt_bytes.value


def test_each_later_call_is_sent_the_same_bytes_and_then_the_one_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, binary, request = made(
        tmp_path, monkeypatch, stream(FIRST), stream(SECOND), stream(FIRST)
    )
    base = _run_prompt(request.library, request.config.token_ceiling)
    first, second, third = binary.prompts
    assert first == base
    assert second.encode() == (base + "\n" + AFTER_FIRST + "\n").encode()
    assert third.encode() == (base + "\n" + AFTER_BOTH + "\n").encode()
    assert [one.added_sentence for one in record.alternatives] == ["", AFTER_FIRST, AFTER_BOTH]
    assert [one.differs_from for one in record.alternatives] == [(), (1,), (1, 2)]
    for one, prompt in zip(record.alternatives, binary.prompts, strict=True):
        assert one.prompt_sha256 == hashlib.sha256(prompt.encode()).hexdigest()
        assert one.prompt_bytes.value == len(prompt.encode())
    assert {one.prompt_sha256 for one in record.alternatives[1:]}.isdisjoint(
        {record.run_prompt_sha256}
    )


def test_the_sentence_names_modules_roles_and_interface_nodes_and_no_specification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    told = dict(FIRST)
    told["modules"] = [
        {**entry, "spec": entry["spec"].replace("Do the work.", "UNIQUE-SPEC-WORDS do the work.")}
        for entry in FIRST["modules"]
    ]
    _, binary, _ = made(tmp_path, monkeypatch, stream(told), stream(SECOND))
    assert "UNIQUE-SPEC-WORDS" not in binary.prompts[1]


def test_with_no_earlier_plan_there_is_no_sentence_and_the_prompt_is_the_run_s_own() -> None:
    assert added_sentence([]) == ""
    assert prompt_of("base\n", "") == "base\n"
    assert prompt_of("base\n", "Differ.") == "base\n\nDiffer.\n"


def test_each_call_ran_as_the_run_s_call_runs_and_left_what_it_leaves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, binary, request = made(tmp_path, monkeypatch, stream(FIRST), stream(SECOND))
    assert len(binary.spawns) == 2
    for at, (one, spawn) in enumerate(zip(record.alternatives, binary.spawns, strict=True), 1):
        workdir = request.folder / "alternatives" / f"{at:02d}"
        # The call's own argument list: the plan's schema, the pinned model, this session.
        argv = spawn["argv"]
        assert "--json-schema" in argv and one.session_id in argv
        assert request.config.models.decomposition in argv
        assert spawn["cwd"] == workdir / "cwd"
        assert one.session_id == session_id_of(SEED, request.folder.name, at)
        # The stream the call wrote, sealed by the call over the bytes it wrote.
        written = (request.folder / one.stream.path).read_bytes()
        assert one.stream.path == f"alternatives/{at:02d}/stdout.jsonl"
        assert one.stream.seal == seal(written)
        assert (workdir / "settings.json").is_file()
        assert REDACTED_TEXT.encode() not in written  # nothing of the dummy secret was in it
    assert record.alternatives[0].session_id != record.alternatives[1].session_id


def test_the_package_spawns_nothing_and_judges_no_plan_itself() -> None:
    imported: set[str] = set()
    called: set[str] = set()
    for path in sorted(PACKAGE.glob("*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
                imported |= {f"{node.module}.{alias.name}" for alias in node.names}
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                called.add(f"{node.value.id}.{node.attr}")
    assert "subprocess" not in imported and "os.system" not in called
    # The one way to a model: the run's call, by its module's own name for it.
    assert "decompose.call" in called
    for name in ("judge", "plan_problems", "plan_model", "prompt_for", "planner_prompt"):
        assert f"physgate.orchestrator.decompose.{name}" not in imported, name
    assert not any(module.startswith("physgate.evaluation") for module in imported)


def test_the_session_ids_are_made_from_the_seed_the_set_and_the_place() -> None:
    one = session_id_of(SEED, "set-1", 1)
    assert uuid.UUID(one).version == 4 and one == session_id_of(SEED, "set-1", 1)
    others = {
        session_id_of(SEED + 1, "set-1", 1),
        session_id_of(SEED, "set-2", 1),
        session_id_of(SEED, "set-1", 2),
    }
    assert len(others) == 3 and one not in others


@pytest.mark.parametrize("left_out", ["stream_seal", "prompt_sha256", "another stream"])
def test_a_call_whose_stream_is_not_the_one_it_sealed_ends_the_set_with_nothing_recorded_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, left_out: str
) -> None:
    stand_in_binary(monkeypatch, stream(FIRST))
    request = request_of(tmp_path, 1)
    real = the_run_s_call(request.config)

    def changed(brief: str, *, workdir: Path, prompt: str, session_id: str) -> Outcome:
        outcome = real(brief, workdir=workdir, prompt=prompt, session_id=session_id)
        if left_out == "another stream":
            (workdir / "stdout.jsonl").write_text(stream(SECOND))
            return outcome
        return outcome.model_copy(update={left_out: None})

    with pytest.raises(ConceptsError) as caught:
        propose(request, changed)
    assert caught.value.context == {"alternative": "1"}
    assert not (request.folder / "concepts.json").exists()
