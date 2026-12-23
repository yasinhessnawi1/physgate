"""The operator UI's read routes over a run's build guide: the guide, its models and its files.

A guide is written after the run into the run's ``build_guide`` folder
(:mod:`physgate.build.guide`). The first route answers one of three things: the run has none;
it has one that passed every rule, with the models the screen may draw; or it has one that is
refused, with the reasons and nothing of the guide. Beside each it says how the writing of the
guide stands, where the writer's record says so. The rules are run here, on the bytes there
now, so a guide is shown because it passes and never because a record says it did.

**Read only through the allowlist, never through a link.** Every file is built from the run's
directory, the guide's folder and a name the guide's closed layout allows, and must be exactly
the path as built, so a link, even to another file of the same run, is refused.

**A file is asked for by its sha256**, the one the guide or the first answer names, never by a
path; a guide that is refused serves none of its files. Once a guide is known to pass, such a
request reads the guide and that one file, and nothing is served but the bytes named. No path
of the machine is in any answer.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from physgate.build.guide.folder import (
    GUIDE_DIR,
    MERGED_WORK,
    GuideFileError,
    Read,
    There,
    load,
    taken,
)
from physgate.build.guide.progress import (
    MAX_STATUS_BYTES,
    STATUS_FILE,
    as_seen,
    cleaned,
    read_progress,
)
from physgate.ui.downloads import DownloadRefusedError, content_type, download_name, read_once
from physgate.ui.exceptions import GuardRefusedError, NotFoundError, UIError
from physgate.ui.models3d import GLB_TYPE
from physgate.ui.readers import run_dir_of
from physgate.ui.routes import Context, Response, json_response


def _reader(context: Context, run_dir: Path) -> Read:
    def read(name: str, most: int) -> bytes | None:
        built = run_dir / GUIDE_DIR / name
        try:
            real = context.allowlist.resolve(built)
        except GuardRefusedError:
            raise
        except UIError as exc:
            raise GuideFileError(str(exc)) from None
        if real != built or os.path.islink(built):
            msg = "a link in the guide's folder is not followed"
            raise GuideFileError(msg)
        if not built.is_file():
            return None
        try:
            return read_once(built, f"{GUIDE_DIR}/{name}", most)
        except DownloadRefusedError as exc:
            raise GuideFileError(str(exc)) from None

    return read


def _progress(read: Read) -> dict[str, object] | None:
    """How the writing of the guide stands now, or none where no record says so."""
    try:
        held = read(STATUS_FILE, MAX_STATUS_BYTES)
    except GuideFileError:
        return None
    if held is not None:
        # One written before its writer took them out may still name a folder of this computer.
        held = cleaned(held.decode("utf-8", errors="replace")).encode("utf-8")
    progress = None if held is None else read_progress(held)
    if progress is None:
        return None
    return as_seen(progress, datetime.now(UTC)).model_dump(mode="json")


def _there(context: Context, run_dir: Path) -> There:
    """Whether a file is in the run's merged work, as the allowlist lets this server see it."""
    work = run_dir.joinpath(*MERGED_WORK)

    def there(name: str) -> bool:
        try:
            return context.allowlist.resolve(work / name) == work / name and (work / name).is_file()
        except GuardRefusedError:
            raise
        except UIError:
            return False

    return there


def guide(context: Context, params: Mapping[str, str]) -> Response:
    """The run's guide: none, refused with its reasons, or shown; and how its writing stands.

    The two are apart: a guide that was written before is shown while the next one is written.

    Raises:
        NotFoundError: the run is not there.
    """
    run_dir = run_dir_of(context, params)
    read = _reader(context, run_dir)
    progress = _progress(read)
    loaded = load(read, _there(context, run_dir))
    if loaded is None:
        return json_response({"state": "none", "progress": progress})
    if loaded.guide is None:
        reasons = list(loaded.checked.reasons)
        return json_response({"state": "refused", "reasons": reasons, "progress": progress})
    return json_response(
        {
            "state": "shown",
            "progress": progress,
            "sha256": loaded.sha256,
            "guide": loaded.guide.model_dump(mode="json", by_alias=True),
            "models": {
                name: {"sha256": hashlib.sha256(data).hexdigest()}
                for name, data in loaded.models.items()
            },
            "checked": list(loaded.checked.ran),
        }
    )


def _taken(
    context: Context, params: Mapping[str, str], kind: Literal["model", "file"]
) -> tuple[str, bytes]:
    run_dir = run_dir_of(context, params)
    found = taken(_reader(context, run_dir), _there(context, run_dir), params["file"], kind)
    if found is None:
        msg = f"the run has no build guide that is shown and names a {kind} with that sha256"
        raise NotFoundError(msg, file=params["file"])
    return found


def model(context: Context, params: Mapping[str, str]) -> Response:
    """One part's 3D model, by its sha256.

    Raises:
        NotFoundError: the run has no guide shown, or it has no model of that sha256.
    """
    _, data = _taken(context, params, "model")
    return Response(200, data, GLB_TYPE)


def file(context: Context, params: Mapping[str, str]) -> Response:
    """One file the guide names, by its sha256, as an attachment.

    Raises:
        NotFoundError: the run has no guide shown, or it names no file of that sha256.
    """
    name, data = _taken(context, params, "file")
    return Response(200, data, content_type(name), download_name(name))
