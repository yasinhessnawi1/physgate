"""R-OR-04's evidence redaction (CRITERIA section 8b): home path to `~`, host name to `<host>`.

The script copies one phase's records into the evidence, replaces the home directory's path by
`~` and the host name by `<host>`, and changes no other byte. It writes `SHA256SUMS` over the
redacted files and a second listing over the raw files outside the repository. It refuses, and
writes nothing, where a rule would have to reach further than those two replacements.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "experiment" / "r_or_04"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import redact_evidence  # noqa: E402

HOME = "/Users/quillfeather"
HOST = "quills-Laptop-Nine.local"


def record(arm: str) -> bytes:
    stamp = {
        "arm": arm,
        "claude_bin": f"{HOME}/pinned/claude",
        "out": f"{HOME}/runs/registered/{arm}",
        "machine": {"host": HOST, "macos": "27.2"},
        "heartbeat": "/private/var/tmp/pgs-501/abc/heartbeat.log",
    }
    return (json.dumps(stamp) + "\n").encode()


def phase(root: Path) -> Path:
    source = root / "out" / "registered"
    for arm in redact_evidence.ARMS:
        (source / arm).mkdir(parents=True)
        (source / f"{arm}.log").write_bytes(record(arm) + b"a stderr line naming " + HOST.encode())
        (source / arm / "results.json").write_bytes(record(arm))
    return source


def repo(root: Path) -> Path:
    (root / "repo" / ".git").mkdir(parents=True)
    return root / "repo"


def test_the_home_and_the_host_are_replaced_and_no_other_byte_changes(tmp_path: Path) -> None:
    source = phase(tmp_path)
    dest = repo(tmp_path) / "experiments" / "R-OR-04" / "evidence" / "registered"
    raw_sums = tmp_path / "private" / "registered.raw.SHA256SUMS"

    report = redact_evidence.run(source, dest, raw_sums, HOME, [HOST])

    fake = (dest / "fake_results.json").read_bytes()
    assert HOME.encode() + b"/" not in fake
    assert b'"claude_bin": "~/pinned/claude"' in fake
    assert b'"host": "<host>"' in fake
    assert b"/private/var/tmp/pgs-501/abc/heartbeat.log" in fake
    # Undoing the two replacements gives the raw bytes back: nothing else was changed.
    raw = (source / "fake" / "results.json").read_bytes()
    restored = fake.replace(b'"~/', f'"{HOME}/'.encode()).replace(b"<host>", HOST.encode())
    assert restored == raw
    assert report["files"]["fake_results.json"] == {"home": 2, "host": 1}  # type: ignore[index]
    assert report["files"]["fake.log"] == {"home": 2, "host": 2}  # type: ignore[index]
    assert report["home_replaced"] == 2 * 2 * len(redact_evidence.ARMS)
    assert report["host_replaced"] == 3 * len(redact_evidence.ARMS)


def _by_name(sums: str) -> dict[str, str]:
    """Read a SHA256SUMS text as {file name: digest}."""
    out: dict[str, str] = {}
    for line in sums.splitlines():
        digest, name = line.split("  ", 1)
        out[name] = digest
    return out


def test_the_sums_are_over_the_redacted_files_and_the_raw_sums_are_kept_apart(
    tmp_path: Path,
) -> None:
    source = phase(tmp_path)
    dest = repo(tmp_path) / "evidence"
    raw_sums = tmp_path / "private" / "raw.SHA256SUMS"

    report = redact_evidence.run(source, dest, raw_sums, HOME, [HOST])

    listed = _by_name((dest / "SHA256SUMS").read_text())
    names = sorted(p.name for p in dest.iterdir() if p.name != "SHA256SUMS")
    assert sorted(listed) == names
    assert len(names) == 2 * len(redact_evidence.ARMS)
    for name in names:
        assert listed[name] == hashlib.sha256((dest / name).read_bytes()).hexdigest()
    raw_listed = _by_name(raw_sums.read_text())
    assert raw_listed["torn.log"] == hashlib.sha256((source / "torn.log").read_bytes()).hexdigest()
    assert report["raw_sums_sha256"] == hashlib.sha256(raw_sums.read_bytes()).hexdigest()
    assert HOME not in raw_sums.read_text()


def test_the_bare_host_name_is_replaced_as_well_as_the_full_one() -> None:
    data = b"on quills-Laptop-Nine.local and on quills-Laptop-Nine, not quills-Laptop-Nine-2"
    out, home_n, host_n = redact_evidence.redact(data, HOME, [HOST])
    assert out == b"on <host> and on <host>, not quills-Laptop-Nine-2"
    assert (home_n, host_n) == (0, 2)


def test_a_path_that_only_starts_like_the_home_is_left_as_it_is() -> None:
    data = b'"/Users/quillfeather/a" "/Users/quillfeather" "/Users/quillfeather2/b"'
    out, home_n, _ = redact_evidence.redact(data, HOME, [HOST])
    assert out == b'"~/a" "~" "/Users/quillfeather2/b"'
    assert home_n == 2
    # Such a path still names the user, so a whole run of the script refuses it.
    assert redact_evidence.leftovers(out, HOME, [HOST]) == ["the user's name"]


def test_a_user_name_outside_the_home_path_is_refused_and_nothing_is_written(
    tmp_path: Path,
) -> None:
    source = phase(tmp_path)
    (source / "torn.log").write_bytes(b'{"user": "quillfeather"}\n')
    dest = repo(tmp_path) / "evidence"

    with pytest.raises(redact_evidence.RefusedError, match="user's name"):
        redact_evidence.run(source, dest, tmp_path / "raw.SUMS", HOME, [HOST])
    assert not dest.exists()
    assert not (tmp_path / "raw.SUMS").exists()


def test_raw_sums_inside_the_repository_are_refused(tmp_path: Path) -> None:
    source = phase(tmp_path)
    root = repo(tmp_path)
    with pytest.raises(redact_evidence.RefusedError, match="outside the repository"):
        redact_evidence.run(source, root / "evidence", root / "raw.SUMS", HOME, [HOST])
    assert not (root / "evidence").exists()


def test_a_missing_record_or_a_filled_destination_is_refused(tmp_path: Path) -> None:
    source = phase(tmp_path)
    root = repo(tmp_path)
    (source / "detached" / "results.json").unlink()
    with pytest.raises(redact_evidence.RefusedError, match="missing record: detached_results.json"):
        redact_evidence.run(source, root / "a", tmp_path / "raw1", HOME, [HOST])

    (root / "b").mkdir()
    (root / "b" / "old").write_text("x")
    with pytest.raises(redact_evidence.RefusedError, match="already holds files"):
        redact_evidence.run(source, root / "b", tmp_path / "raw2", HOME, [HOST])


def test_the_command_prints_its_counts_and_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = phase(tmp_path)
    dest = repo(tmp_path) / "evidence"
    code = redact_evidence.main(
        [
            "--source",
            str(source),
            "--dest",
            str(dest),
            "--raw-sums",
            str(tmp_path / "raw.SUMS"),
            "--home",
            HOME,
            "--host",
            HOST,
        ]
    )
    assert code == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["home_replaced"] == 4 * len(redact_evidence.ARMS)
    assert (dest / "SHA256SUMS").is_file()
