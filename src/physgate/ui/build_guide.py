"""The operator UI's read routes over a run's build guide: the guide, its models and its files.

A guide is written after the run into the run's ``build_guide`` folder
(:mod:`physgate.build.guide`). The first route answers one of three things: the run has none;
it has one that passed every rule, with the models the screen may draw; or it has one that is
refused, with the reasons and nothing of the guide. The rules are run here, on the bytes there
now, so a guide is shown because it passes and never because a record says it did.

**Read only through the allowlist, never through a link.** Every file is built from the run's
directory, the guide's folder and a name the guide's closed layout allows, and must be exactly
the path as built, so a link, even to another file of the same run, is refused.

**A file is asked for by its sha256**, the one the guide or the first answer names, never by a
path; a guide that is refused serves none of its files. No path of the machine is in any answer.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Mapping
from pathlib import Path

from physgate.build.guide.folder import GUIDE_DIR, GuideFileError, Loaded, Read, load
from physgate.ui.downloads import content_type, download_name
from physgate.ui.exceptions import GuardRefusedError, NotFoundError, UIError
from physgate.ui.models3d import GLB_TYPE
from physgate.ui.readers import run_dir_of
from physgate.ui.routes import Context, Response, json_response


def _reader(context: Context, run_dir: Path) -> Read:
    folder = run_dir / GUIDE_DIR

    def read(name: str, most: int) -> bytes | None:
        built = folder / name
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
            with built.open("rb") as handle:
                data = handle.read(most + 1)
        except OSError as exc:
            msg = f"the file cannot be read: {exc.strerror}"
            raise GuideFileError(msg) from None
        if len(data) > most:
            msg = f"the file is over {most} bytes"
            raise GuideFileError(msg)
        return data

    return read


def _loaded(context: Context, params: Mapping[str, str]) -> Loaded | None:
    return load(_reader(context, run_dir_of(context, params)))


def _shown(context: Context, params: Mapping[str, str]) -> Loaded:
    """The run's guide, once it passed.

    Raises:
        NotFoundError: the run has no guide, or one that is refused.
    """
    loaded = _loaded(context, params)
    if loaded is None or loaded.guide is None:
        msg = "the run has no build guide that is shown"
        raise NotFoundError(msg)
    return loaded


def guide(context: Context, params: Mapping[str, str]) -> Response:
    """The run's guide: none, refused with its reasons, or shown.

    Raises:
        NotFoundError: the run is not there.
    """
    loaded = _loaded(context, params)
    if loaded is None:
        return json_response({"state": "none"})
    if loaded.guide is None:
        return json_response({"state": "refused", "reasons": list(loaded.checked.reasons)})
    return json_response(
        {
            "state": "shown",
            "sha256": loaded.sha256,
            "guide": loaded.guide.model_dump(mode="json", by_alias=True),
            "models": {
                name: {"sha256": hashlib.sha256(data).hexdigest()}
                for name, data in loaded.models.items()
            },
            "checked": list(loaded.checked.ran),
        }
    )


def model(context: Context, params: Mapping[str, str]) -> Response:
    """One part's 3D model, by its sha256.

    Raises:
        NotFoundError: the run has no guide shown, or it has no model of that sha256.
    """
    for data in _shown(context, params).models.values():
        if hashlib.sha256(data).hexdigest() == params["file"]:
            return Response(200, data, GLB_TYPE)
    msg = "the guide has no model with that sha256"
    raise NotFoundError(msg, file=params["file"])


def file(context: Context, params: Mapping[str, str]) -> Response:
    """One file the guide names, by its sha256, as an attachment.

    Raises:
        NotFoundError: the run has no guide shown, or it names no file of that sha256.
    """
    loaded = _shown(context, params)
    if loaded.guide is not None:
        for one in loaded.guide.files:
            if one.sha256 == params["file"]:
                return Response(
                    200, loaded.files[one.file], content_type(one.file), download_name(one.file)
                )
    msg = "the guide names no file with that sha256"
    raise NotFoundError(msg, file=params["file"])
