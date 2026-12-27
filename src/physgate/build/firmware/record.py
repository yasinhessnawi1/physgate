"""The record beside a firmware module's rebuilt image, and how a simulation record is told.

**The record** (``firmware.image.json``) says what the image is and what made it: the module,
the merge commit whose bytes were built, the PlatformIO environment built, the toolchain as its
programs answered and as the tool environment pins it, the ELF and the HEX by name, size and
sha256, which of the module's simulation records were read and the one ELF sha256 they name, and
whether the ELF built has that sha256, and every file of the module the merge commit holds by
its place in the module, size and sha256 (the build's input, so a file in the merged work that
the commit does not hold can be said to be so). It holds no time and no path of the machine. It
is closed: a field it does not name refuses it, and a ``matches_simulated`` that does not follow
from the two sha256 it sits beside refuses it too. A file of the commit that the build was not
given (:data:`FOR_GIT`: what a folder keeps for git alone) is no source and is named in
``left_out``, so the list of sources never looks whole where it is not; where every file was
given the field is not written, and a record without it is one of a build given every file.

**Which modules are firmware, and which commit is a module's** (:func:`is_firmware`,
:func:`firmware_merges`): one rule, here, that the command that builds an image and the screen
that serves it both take. A module directory is a firmware module's when a subtask's first plan
line names it with a role of the firmware domain; its merge commit is the last ``merged`` line
of the log for any such subtask, since that merge left the files the run's merged work holds.

**A simulation record** is a JSON object at the top of a firmware module that names the sha256
of the program it simulated as ``elf_sha256`` (the field the run's simulator ``avrsim`` writes
into every summary). The harness fixes no name for such a file; the example run's module keeps
its results as ``avrsim_results.json``. Its criteria, where it records any, are shown by the
operator UI as recorded and never judged.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    ValidationError,
    model_serializer,
    model_validator,
)

#: The folder of a run its firmware images are written into, one folder per module directory.
IMAGES = "firmware"
#: The image's two files and the record beside them, in that folder.
ELF_FILE = "firmware.elf"
HEX_FILE = "firmware.hex"
RECORD_FILE = "firmware.image.json"
#: The most a record may hold, and the most files of the module it names.
MAX_RECORD_BYTES = 1 << 20
MAX_SOURCES = 2048
#: The most of a simulation record that is read to find the sha256 it names.
MAX_SIMULATION_BYTES = 1 << 20
#: The field of a simulation record that names the program's sha256.
ELF_FIELD = "elf_sha256"

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Commit = Annotated[str, StringConstraints(pattern=r"^([0-9a-f]{40}|[0-9a-f]{64})$")]
#: A plain name of a module directory: no separator, no leading dot.
PLAIN = r"[A-Za-z0-9_][A-Za-z0-9._-]{0,127}"
ModuleDir = Annotated[str, StringConstraints(max_length=512, pattern=rf"^{PLAIN}(/{PLAIN})*$")]
#: A PlatformIO environment's name as ``platformio.ini`` gives one.
Environment = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$")]
#: A line a program answered or a pin names: printable ASCII, bounded.
Said = Annotated[str, StringConstraints(min_length=1, max_length=200, pattern=r"^[\x20-\x7e]+$")]
RecordName = Annotated[str, StringConstraints(pattern=rf"^{PLAIN}\.json$")]
#: A file's place in its module: plain names, joined.
Place = Annotated[str, StringConstraints(max_length=1024, pattern=rf"^{PLAIN}(/{PLAIN})*$")]
#: The files a folder keeps for git alone, by their whole name: a build is not given them.
FOR_GIT = (".gitignore", ".gitkeep")
#: The place of one of :data:`FOR_GIT` in its module: plain folders, then exactly that name.
LeftOutPlace = Annotated[
    str, StringConstraints(max_length=1024, pattern=rf"^({PLAIN}/)*\.git(ignore|keep)$")
]
_COMMIT = re.compile(r"^([0-9a-f]{40}|[0-9a-f]{64})$")
_MODULE_DIR = re.compile(rf"^{PLAIN}(/{PLAIN})*$")
#: The roles whose modules are firmware: the registered domain roles of the firmware domain, by
#: name. A test holds it to the role register; neither the command nor the server imports one.
FIRMWARE_ROLES = frozenset({"firmware"})


def is_firmware(role: str) -> bool:
    """Whether a plan line's ``role`` is a registered domain role of the firmware domain."""
    return role in FIRMWARE_ROLES


def firmware_merges(
    lines: Iterable[tuple[str, str, str | None, str | None, str | None]],
) -> dict[str, str]:
    """Each firmware module directory with its merge commit, in the order first planned.

    ``lines`` are the log's lines in order, each as (kind, subtask, role, module directory,
    merge commit), the fields a line does not hold ``None``. A subtask's first plan line gives
    its role and directory; a directory is a firmware module's when such a line names it with a
    firmware role; its commit is the last ``merged`` line of any of its firmware subtasks. A
    directory that is not plain names, a commit that is no object name, and a directory no
    firmware subtask merged are no firmware module here.
    """
    planned: dict[str, tuple[str, str]] = {}
    merged: dict[str, str] = {}
    for kind, subtask, role, module_dir, commit in lines:
        if kind == "subtask_planned" and role is not None and module_dir is not None:
            planned.setdefault(subtask, (role, module_dir))
        elif kind == "merged" and commit is not None and subtask in planned:
            role, module_dir = planned[subtask]
            if is_firmware(role) and _COMMIT.fullmatch(commit) is not None:
                merged.pop(module_dir, None)
                merged[module_dir] = commit
    order = [
        module_dir
        for role, module_dir in dict.fromkeys(planned.values())
        if is_firmware(role) and _MODULE_DIR.fullmatch(module_dir) is not None
    ]
    return {
        module_dir: merged[module_dir]
        for module_dir in dict.fromkeys(order)
        if module_dir in merged
    }


class ImageError(ValueError):
    """An image or its record is not one this package writes."""


class _Closed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class Bytes(_Closed):
    """A size: a count with its unit."""

    value: int = Field(ge=0)
    unit: Literal["byte"]


class ElfImage(_Closed):
    """The ELF by its name beside the record, its size and its sha256."""

    file: Literal["firmware.elf"]
    size: Bytes
    sha256: Sha256


class HexImage(_Closed):
    """The HEX by its name beside the record, its size and its sha256."""

    file: Literal["firmware.hex"]
    size: Bytes
    sha256: Sha256


class Toolchain(_Closed):
    """The toolchain: what ``pio`` and ``avr-gcc`` answered, and the environment's pins."""

    pio: Said
    avr_gcc: Said
    #: The PlatformIO platform, tools and libraries the tool environment pins, as it pins them.
    platformio: tuple[Said, ...] = Field(max_length=32)


class Source(_Closed):
    """A file of the module as the merge commit holds it: its place, size and sha256."""

    file: Place
    size: Bytes
    sha256: Sha256


class LeftOut(_Closed):
    """A file the merge commit holds and the build was not given: its place, size and sha256."""

    file: LeftOutPlace
    size: Bytes
    sha256: Sha256


class Simulated(_Closed):
    """The module's simulation records read, and the one ELF sha256 they name, if one."""

    records: tuple[RecordName, ...] = Field(max_length=8)
    #: ``None`` where no record names one, or two records name different ones.
    elf_sha256: Sha256 | None


class ImageRecord(_Closed):
    """What a firmware image is an image of, and what made it."""

    schema_: Literal[1] = Field(alias="schema")
    kind: Literal["firmware_image"]
    module: ModuleDir
    #: The module's merge commit, whose bytes of the module were built.
    commit: Commit
    environment: Environment
    toolchain: Toolchain
    elf: ElfImage
    hex: HexImage
    simulated: Simulated
    #: Whether the ELF's sha256 is the one the simulation records name; ``None``: they name none.
    matches_simulated: bool | None
    #: Every file of the module the build was given, by its place in the module, sorted: every
    #: one the merge commit holds but those in ``left_out``.
    sources: tuple[Source, ...] = Field(min_length=1, max_length=MAX_SOURCES)
    #: Every file of the module the merge commit holds and the build was not given, sorted. Empty
    #: only where the record does not name the field: a build given every file is told one way.
    left_out: tuple[LeftOut, ...] = Field(default=(), min_length=1, max_length=MAX_SOURCES)

    @model_serializer(mode="wrap")
    def _left_out_only_where_there_is_one(self, told: SerializerFunctionWrapHandler) -> object:
        held = told(self)
        if not self.left_out:
            held.pop("left_out")
        return held

    @model_validator(mode="after")
    def _matches_follows(self) -> ImageRecord:
        named = self.simulated.elf_sha256
        if self.matches_simulated != (None if named is None else named == self.elf.sha256):
            msg = "matches_simulated does not follow from the two sha256 it sits beside"
            raise ValueError(msg)
        places = [one.file for one in self.sources]
        if places != sorted(set(places)):
            msg = "the sources are not each named once, in order"
            raise ValueError(msg)
        left = [one.file for one in self.left_out]
        if left != sorted(set(left)):
            msg = "the files left out are not each named once, in order"
            raise ValueError(msg)
        return self


def sha256_of(data: bytes) -> str:
    """The sha256 of ``data``, as a record names a file's."""
    return hashlib.sha256(data).hexdigest()


#: A part's result record, which is read as a part and is never a simulation record.
PART_RECORD_SUFFIX = ".result.json"
_TOP_JSON = re.compile(rf"^{PLAIN}\.json$")


def simulation_candidate(name: str) -> bool:
    """Whether a file at the top of a module named ``name`` is read for a simulation record.

    A plain name ending ``.json`` that is not a part's result record: the one rule the command
    and the screen both take a module's simulation records by. No credential's name is one.
    """
    return _TOP_JSON.fullmatch(name) is not None and not name.endswith(PART_RECORD_SUFFIX)


def simulated_elf(data: bytes) -> str | None:
    """The ELF sha256 ``data`` names, when it is a simulation record; else ``None``.

    A simulation record is one JSON object, within :data:`MAX_SIMULATION_BYTES`, whose
    :data:`ELF_FIELD` is a sha256 in lower-case hex. Nothing else of it is read here.
    """
    if len(data) > MAX_SIMULATION_BYTES:
        return None
    try:
        parsed = json.loads(data)
    except (ValueError, RecursionError):
        return None
    named = parsed.get(ELF_FIELD) if isinstance(parsed, dict) else None
    return named if isinstance(named, str) and _SHA256.fullmatch(named) is not None else None


def simulated_of(records: Mapping[str, bytes]) -> Simulated:
    """What the module's top-level files, by name, say of the program they simulated.

    Only a :func:`simulation_candidate` is read; every other name is passed over.

    Raises:
        ImageError: a name is not one a record can hold.
    """
    named = {
        name: simulated_elf(data)
        for name, data in sorted(records.items())
        if simulation_candidate(name)
    }
    found = tuple(name for name, sha in named.items() if sha is not None)[:8]
    shas = {sha for sha in named.values() if sha is not None}
    try:
        return Simulated(records=found, elf_sha256=next(iter(shas)) if len(shas) == 1 else None)
    except ValidationError as exc:
        raise ImageError(_first(exc)) from exc


def _entries(files: Mapping[str, bytes]) -> tuple[dict[str, object], ...]:
    """Each file by its place, size and sha256, in the order of the places."""
    return tuple(
        {
            "file": place,
            "size": {"value": len(data), "unit": "byte"},
            "sha256": sha256_of(data),
        }
        for place, data in sorted(files.items())
    )


def record_of(  # noqa: PLR0913 - each is one fact of the record
    *,
    module: str,
    commit: str,
    environment: str,
    toolchain: Toolchain,
    elf: bytes,
    hex_image: bytes,
    simulated: Simulated,
    sources: Mapping[str, bytes],
    left_out: Mapping[str, bytes] | None = None,
) -> ImageRecord:
    """The record of the image ``elf`` and ``hex_image``, built from ``commit``'s module.

    ``sources`` are the files the build was given and ``left_out`` those of the commit it was not.

    Raises:
        ImageError: a fact is not one a record can hold.
    """
    elf_sha = sha256_of(elf)
    named = simulated.elf_sha256
    try:
        return ImageRecord.model_validate(
            {
                "schema": 1,
                "kind": "firmware_image",
                "module": module,
                "commit": commit,
                "environment": environment,
                "toolchain": toolchain,
                "elf": {
                    "file": ELF_FILE,
                    "size": {"value": len(elf), "unit": "byte"},
                    "sha256": elf_sha,
                },
                "hex": {
                    "file": HEX_FILE,
                    "size": {"value": len(hex_image), "unit": "byte"},
                    "sha256": sha256_of(hex_image),
                },
                "simulated": simulated,
                "matches_simulated": None if named is None else named == elf_sha,
                "sources": _entries(sources),
                **({"left_out": _entries(left_out)} if left_out else {}),
            }
        )
    except ValidationError as exc:
        raise ImageError(_first(exc)) from exc


def render(record: ImageRecord) -> bytes:
    """The record's bytes: sorted keys, one indent, a final newline.

    ``left_out`` is written only where it names a file, so the record of a build given every file
    is the same bytes as before the field.

    Raises:
        ImageError: they come to more than :data:`MAX_RECORD_BYTES`, the most the screen reads:
            a record the screen would refuse is never written.
    """
    told = record.model_dump(mode="json", by_alias=True)
    data = (json.dumps(told, indent=1, sort_keys=True) + "\n").encode("utf-8")
    if len(data) > MAX_RECORD_BYTES:
        msg = (
            f"the image's record comes to {len(data)} bytes and the screen reads at most "
            f"{MAX_RECORD_BYTES}, so nothing is written"
        )
        raise ImageError(msg)
    return data


def parse(data: bytes) -> ImageRecord:
    """The record ``data`` holds.

    Raises:
        ImageError: it is too large, not JSON, or not a record this version writes.
    """
    if len(data) > MAX_RECORD_BYTES:
        msg = f"the record is over {MAX_RECORD_BYTES} bytes"
        raise ImageError(msg)
    try:
        return ImageRecord.model_validate_json(data)
    except ValidationError as exc:
        raise ImageError(_first(exc)) from exc


def _first(exc: ValidationError) -> str:
    error = exc.errors()[0]
    where = ".".join(str(part) for part in error["loc"]) or "the top level"
    return f"not a firmware image's record: {where}: {error['msg']}"
