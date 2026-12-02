"""A GLB file, read and held to what the operator's screen may be handed.

A GLB file is a 12-byte header, a JSON chunk that describes the scene, and one binary chunk of
vertices and indices (glTF 2.0, section 4.4). The screen draws one only when it is entirely
self-contained: every buffer inside the file, no image, no reference to anything by address, and
no extension a viewer would have to fetch code for (a compressed mesh needs a decoder that
another site serves). Such a file draws from its own bytes and asks for nothing.

What is read from it is what the screen lists beside the picture: the parts, by the name the
STEP file gave each, with the colours their faces are painted, and how many triangles the
whole has. Nothing here needs the CAD kernel: the converter's output is held to these rules
after it is made, and the operator UI holds a file to them again before it serves the bytes.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from typing import Any

#: The most bytes a GLB file may have, made or served: the cap the converter writes to and the
#: bound the server reads with. A screen view of a desk-sized robot is a few megabytes.
MAX_GLB_BYTES = 48 * 1024 * 1024
#: The most parts a record lists; a model with more is listed by its first ones, and says so.
MAX_LISTED_PARTS = 200
#: The most distinct colours listed for one part.
MAX_COLOURS = 4

_MAGIC = b"glTF"
_VERSION = 2
_JSON_CHUNK = 0x4E4F534A
_BIN_CHUNK = 0x004E4942
_HEADER = 12
_CHUNK_HEAD = 8
_TRIANGLES = 4


class GlbError(ValueError):
    """The bytes are not a self-contained GLB file the screen may draw: why, in words."""


@dataclass(frozen=True)
class Part:
    """One part as the model names it: its name, its colours (``#rrggbb``), how often placed."""

    name: str
    colours: tuple[str, ...]
    instances: int


@dataclass(frozen=True)
class Facts:
    """What the screen lists of a GLB file."""

    parts: tuple[Part, ...]
    triangles: int
    more_parts: int


def _srgb(linear: float) -> int:
    """A linear colour component (glTF's base colour) as the 0-255 sRGB a swatch is painted in."""
    clamped = min(max(float(linear), 0.0), 1.0)
    shown = clamped * 12.92 if clamped <= 0.0031308 else 1.055 * clamped ** (1 / 2.4) - 0.055
    return round(shown * 255)


def _colour(material: Any) -> str | None:  # noqa: ANN401 - a JSON value
    if not isinstance(material, dict):
        return None
    pbr = material.get("pbrMetallicRoughness")
    factor = pbr.get("baseColorFactor") if isinstance(pbr, dict) else None
    if not isinstance(factor, list) or len(factor) < 3:
        return None
    if not all(isinstance(c, int | float) and not isinstance(c, bool) for c in factor[:3]):
        return None
    return "#" + "".join(f"{_srgb(c):02x}" for c in factor[:3])


def _chunks(data: bytes) -> tuple[bytes, int]:
    """The JSON chunk's bytes and the binary chunk's length (0 when there is none).

    Raises:
        GlbError: the header or the chunks are not a GLB file's.
    """
    if len(data) < _HEADER + _CHUNK_HEAD:
        msg = "it is shorter than a GLB file's header and first chunk"
        raise GlbError(msg)
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != _MAGIC:
        msg = "it does not start as a GLB file does (glTF)"
        raise GlbError(msg)
    if version != _VERSION:
        msg = f"it is a GLB file of version {version}, not 2"
        raise GlbError(msg)
    if length != len(data):
        msg = f"its header says {length} bytes and it holds {len(data)}"
        raise GlbError(msg)
    at, found = _HEADER, []
    while at < len(data):
        if at + _CHUNK_HEAD > len(data):
            msg = "a chunk's header is cut off"
            raise GlbError(msg)
        size, kind = struct.unpack_from("<II", data, at)
        if at + _CHUNK_HEAD + size > len(data):
            msg = "a chunk runs past the end of the file"
            raise GlbError(msg)
        found.append((kind, data[at + _CHUNK_HEAD : at + _CHUNK_HEAD + size]))
        at += _CHUNK_HEAD + size
    kinds = [kind for kind, _ in found]
    if kinds not in ([_JSON_CHUNK], [_JSON_CHUNK, _BIN_CHUNK]):
        msg = "its chunks are not one JSON chunk followed by at most one binary chunk"
        raise GlbError(msg)
    return found[0][1], len(found[1][1]) if len(found) > 1 else 0


def _scene(chunk: bytes) -> dict[str, Any]:
    try:
        held = json.loads(chunk.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        msg = "its JSON chunk is not JSON"
        raise GlbError(msg) from None
    if not isinstance(held, dict):
        msg = "its JSON chunk is not an object"
        raise GlbError(msg)
    asset = held.get("asset")
    if not isinstance(asset, dict) or asset.get("version") != "2.0":
        msg = "it does not say it is glTF 2.0"
        raise GlbError(msg)
    return held


def _self_contained(scene: dict[str, Any], binary: int) -> None:
    """Refuse anything that would make a viewer fetch or decode what the file does not hold.

    Raises:
        GlbError: an extension is required, a buffer or an image is named by an address, there
            is any image at all, or a buffer is not the file's own binary chunk.
    """
    required = scene.get("extensionsRequired")
    if required not in (None, []):
        msg = f"it requires the extensions {required}, which the screen does not load"
        raise GlbError(msg)
    if scene.get("images") not in (None, []):
        msg = "it holds images, and a view of a part holds none"
        raise GlbError(msg)
    buffers = scene.get("buffers", [])
    if not isinstance(buffers, list) or len(buffers) > 1:
        msg = "it names more than the file's own binary chunk as its buffers"
        raise GlbError(msg)
    for buffer in buffers:
        if not isinstance(buffer, dict) or "uri" in buffer:
            msg = "a buffer is named by an address, not held in the file"
            raise GlbError(msg)
        stated = buffer.get("byteLength")
        if not isinstance(stated, int) or isinstance(stated, bool) or stated > binary:
            msg = "its buffer is longer than the file's binary chunk"
            raise GlbError(msg)


def _list(scene: dict[str, Any], key: str) -> list[Any]:
    found = scene.get(key, [])
    if not isinstance(found, list):
        msg = f"its {key} are not a list"
        raise GlbError(msg)
    return found


def _triangles(scene: dict[str, Any], mesh: dict[str, Any]) -> int:
    accessors = _list(scene, "accessors")
    total = 0
    for primitive in mesh.get("primitives", []) or []:
        if not isinstance(primitive, dict) or primitive.get("mode", _TRIANGLES) != _TRIANGLES:
            continue
        index = primitive.get("indices")
        if isinstance(index, int) and 0 <= index < len(accessors):
            count = accessors[index].get("count") if isinstance(accessors[index], dict) else None
            total += count // 3 if isinstance(count, int) else 0
    return total


def read_glb(data: bytes) -> Facts:
    """The parts and triangles of the GLB file ``data``, once it is one the screen may draw.

    Each mesh is a part, named as the file names it (the STEP file's product name), with the
    distinct colours of its faces, most painted first, and how many nodes place it. Parts with
    the same name and colours are one line.

    Raises:
        GlbError: ``data`` is not a self-contained GLB file of glTF 2.0.
    """
    chunk, binary = _chunks(data)
    scene = _scene(chunk)
    _self_contained(scene, binary)
    meshes, materials, nodes = (_list(scene, k) for k in ("meshes", "materials", "nodes"))
    placed = [0] * len(meshes)
    for node in nodes:
        mesh = node.get("mesh") if isinstance(node, dict) else None
        if isinstance(mesh, int) and 0 <= mesh < len(meshes):
            placed[mesh] += 1
    lines: dict[tuple[str, tuple[str, ...]], int] = {}
    triangles = 0
    for at, mesh in enumerate(meshes):
        if not isinstance(mesh, dict):
            msg = "a mesh is not an object"
            raise GlbError(msg)
        triangles += _triangles(scene, mesh) * max(placed[at], 1)
        painted: dict[str, int] = {}
        for primitive in mesh.get("primitives", []) or []:
            index = primitive.get("material") if isinstance(primitive, dict) else None
            ok = isinstance(index, int) and 0 <= index < len(materials)
            colour = _colour(materials[index]) if ok and isinstance(index, int) else None
            if colour is not None:
                painted[colour] = painted.get(colour, 0) + 1
        colours = tuple(sorted(painted, key=lambda c: (-painted[c], c))[:MAX_COLOURS])
        name = mesh.get("name")
        key = (name if isinstance(name, str) and name.strip() else f"part {at + 1}", colours)
        lines[key] = lines.get(key, 0) + max(placed[at], 1)
    parts = tuple(Part(name, colours, count) for (name, colours), count in lines.items())
    return Facts(parts[:MAX_LISTED_PARTS], triangles, max(len(parts) - MAX_LISTED_PARTS, 0))
