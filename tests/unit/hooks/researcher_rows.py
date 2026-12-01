"""A researcher's install request, and a run-named block list, for the researcher's rows.

Every entry of the run-named list here is made up: no host, path or term names anything an
evaluation scores against. The list a real run names is read at run time from a file outside
the repository, whose path the run's parameters give.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from physgate.hooks.settings import BlockListFile, InstallRequest
from physgate.oslayer.session_temp import session_temps_root

#: The recording proxy's address a researcher is installed with in these rows.
PROXY = "127.0.0.1:18080"
#: A run-named list in the form an evaluation supplies, every entry made up.
RUN_LIST = b"""version = 1

[[madeup]]
kind = "host"
host = "whole-site-madeup.example"
reason = "a made-up site refused whole"

[[madeup]]
kind = "host"
host = "bench.lab-madeup.example"
reason = "a made-up site refused whole, beneath a domain that is not"

[[madeup]]
kind = "prefix"
host = "code.example"
path = "/MadeUpSuite"
reason = "a made-up repository"

[[madeup]]
kind = "term"
terms = ["MadeUpSuite", "0000.33333"]
reason = "the made-up names"
"""
#: The table that list is read under.
RUN_TABLE = "madeup"
#: Every text of the run-named list's entries: none of it may be written where a session reads.
RUN_ENTRIES = (
    "whole-site-madeup.example",
    "bench.lab-madeup.example",
    "code.example",
    "MadeUpSuite",
    "0000.33333",
)
#: The hosts that list refuses whole.
RUN_WHOLE_HOSTS = ("bench.lab-madeup.example", "whole-site-madeup.example")


def write_run_list(tmp: Path, data: bytes = RUN_LIST) -> Path:
    """The run-named list, in a private place apart from everything the session is given."""
    path = tmp / "private" / "run_list.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def researcher_fields(tmp: Path, **more: Any) -> dict[str, Any]:  # noqa: ANN401 - request fields
    """A complete researcher's install request's fields, rooted in ``tmp``."""
    given = tmp / "given"
    given.mkdir(parents=True, exist_ok=True)
    (given / "spec.md").write_text("# what the module needs\n")
    out = tmp / "out"
    out.mkdir(parents=True, exist_ok=True)
    ca = tmp / "proxy" / "ca.pem"
    ca.parent.mkdir(parents=True, exist_ok=True)
    ca.write_text("not a certificate\n")
    session = tmp / "session"
    record = web_record(tmp)
    fields: dict[str, Any] = {
        "profile": "researcher",
        "role": None,
        "worktree": str(out),
        "own_branch": None,
        "store_root": None,
        "state_dir": str(session / "state"),
        "target_dir": str(session / "settings"),
        "claude_config_dir": str(session / "config"),
        "user_home": str(session / "home"),
        "token_ceiling": 40960,
        "read_roots": (str(given),),
        "held_out": (str(tmp / "held"),),
        "answer_keys": (str(tmp / "keys"),),
        "sessions_root": str(tmp / "sessions"),
        "temp_dir": f"{session_temps_root()}/0123456789",
        "web_proxy": PROXY,
        "web_ca_file": str(ca),
        "web_endpoint": "https://api.anthropic.com",
        "web_block_lists": (BlockListFile(table=RUN_TABLE, path=str(write_run_list(tmp))),),
        "web_record": str(record),
    }
    fields.update(more)
    return fields


def web_record(tmp: Path) -> Path:
    """The session's web record, apart from everything the session reads or writes.

    In a run the recording proxy makes it when it opens the session, before the install.
    """
    record = tmp / "records" / "web"
    record.mkdir(parents=True, exist_ok=True)
    return record


def researcher_request(tmp: Path, **more: Any) -> InstallRequest:  # noqa: ANN401 - request fields
    """A researcher's install request rooted in ``tmp``."""
    return InstallRequest(**researcher_fields(tmp, **more))


def proxy_environment(ca_file: str, exempt: str, proxy: str = PROXY) -> dict[str, str]:
    """The environment a researcher's binary, and so its hooks, are started with."""
    through = f"http://researcher-1:token-1@{proxy}"
    return {
        "HTTPS_PROXY": through,
        "HTTP_PROXY": through,
        "https_proxy": through,
        "http_proxy": through,
        "NO_PROXY": exempt,
        "no_proxy": exempt,
        "NODE_EXTRA_CA_CERTS": ca_file,
    }


#: Every variable that says where a fetch goes: each row sets the ones it means and no other.
ALL_PROXY_NAMES = (
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "https_proxy",
    "http_proxy",
    "NO_PROXY",
    "no_proxy",
    "NODE_EXTRA_CA_CERTS",
    "ALL_PROXY",
    "all_proxy",
)
