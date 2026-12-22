"""The guide's geometry against volumes and distances worked out by hand."""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Sequence
from typing import Any

import pytest
from pydantic import TypeAdapter
from ui_guide_rig import Triangle, at, box_triangles, mesh_glb, mm, turn
from ui_models_rig import glb_bytes

from physgate.build.guide import solids
from physgate.build.guide.schema import Rotation, Solid
from physgate.build.guide.solids import (
    IDENTITY,
    MAX_READ,
    Budget,
    Mesh,
    MeshError,
    Placed,
    Shapes,
    glb_mesh,
    overlap,
    rotation,
    touches,
    turned,
)

SOLID: TypeAdapter[Any] = TypeAdapter(Solid)


def _shape(**given: Any) -> Placed:  # noqa: ANN401
    solid = Shapes([SOLID.validate_python(_tupled(given))])
    return Placed.put(solid, IDENTITY, (0.0, 0.0, 0.0))


def _tupled(held: Any) -> Any:  # noqa: ANN401
    """A strict model takes tuples from Python; JSON's lists become them."""
    if isinstance(held, dict):
        return {key: _tupled(value) for key, value in held.items()}
    if isinstance(held, list):
        return tuple(_tupled(one) for one in held)
    return float(held) if isinstance(held, int) else held


def _box(size: tuple[float, float, float], *, turned_by: dict[str, Any] | None = None) -> Placed:
    given: dict[str, Any] = {"kind": "box", "size": at(*size), "centre": at(0, 0, 0)}
    return _shape(**given, **({} if turned_by is None else {"rotation": turned_by}))


def _cylinder(radius: float, length: float, bore: float | None = None) -> Placed:
    given = {"radius": mm(radius), "length": mm(length), "centre": at(0, 0, 0)}
    return _shape(kind="cylinder", **given, **({} if bore is None else {"bore": mm(bore)}))


def _cube_mesh() -> Mesh:
    return glb_mesh(mesh_glb(box_triangles((-5.0, -5.0, -5.0), (5.0, 5.0, 5.0))))


def test_two_boxes_share_the_box_between_them() -> None:
    a, b = _box((10, 10, 10)), _box((10, 10, 10)).moved((8.0, 7.0, 6.0))
    assert overlap(a, b) == pytest.approx(2 * 3 * 4, rel=0.02)
    assert overlap(a, _box((10, 10, 10)).moved((10.0, 0.0, 0.0))) == 0
    assert overlap(a, _box((10, 10, 10)).moved((0.0, 0.0, 10.0))) == 0


def test_a_rod_in_a_block_shares_its_own_volume_and_one_in_a_bore_shares_none() -> None:
    rod = _cylinder(2, 6)
    assert overlap(_box((10, 10, 10)), rod) == pytest.approx(math.pi * 4 * 6, rel=0.05)
    assert overlap(_cylinder(5, 10, 4.2), rod) == 0
    assert overlap(_cylinder(5, 10, 3), rod) == pytest.approx(math.pi * (4 - 2.25) * 6, rel=0.12)


def test_a_mesh_answers_as_the_plain_shape_it_was_made_of() -> None:
    mesh = Placed.put(_cube_mesh(), IDENTITY, (0.0, 0.0, 0.0))
    other = _box((10, 10, 10)).moved((8.0, 7.0, 6.0))
    assert overlap(mesh, other) == pytest.approx(24, rel=0.02)
    assert mesh.bounds == ((-5.0, -5.0, -5.0), (5.0, 5.0, 5.0))


def test_a_turned_box_is_where_its_turn_puts_it() -> None:
    flat = _box((20, 2, 2), turned_by=turn(0, 0, 90))
    assert flat.bounds[1] == pytest.approx((1, 10, 1))
    assert overlap(flat, _box((2, 20, 2))) == pytest.approx(80, rel=0.02)


def test_a_rotation_turns_about_z_then_y_then_x() -> None:
    matrix = rotation(Rotation(value=(90.0, 0.0, 90.0), unit="deg"))
    # x goes to y about z, and y to z about x.
    assert turned(matrix, (1.0, 0.0, 0.0)) == pytest.approx((0, 0, 1), abs=1e-12)


@pytest.mark.parametrize("way", [(1, 0, 0), (0, 1, 0), (0, 0, 1)])
def test_two_parts_touch_across_a_gap_no_wider_than_the_one_allowed(
    way: tuple[int, int, int],
) -> None:
    a = _box((10, 10, 10))

    def beside(gap: float) -> Placed:
        far = 10 + gap
        return _box((10, 10, 10)).moved((way[0] * far, way[1] * far, way[2] * far))

    assert touches(a, beside(0.0), 0.6)
    assert touches(a, beside(0.5), 0.6)
    assert not touches(a, beside(0.8), 0.6)


def test_a_file_with_no_triangle_gives_no_solid() -> None:
    with pytest.raises(MeshError, match="no triangle"):
        glb_mesh(mesh_glb([((0.0, 0.0, 0.0),) * 3]))


CUBE = box_triangles((-5.0, -5.0, -5.0), (5.0, 5.0, 5.0))


def _with_nodes(
    nodes: list[dict[str, Any]],
    roots: list[int],
    triangles: Sequence[Triangle] = CUBE,
) -> bytes:
    """The triangles' file with other nodes over its one mesh."""
    data = mesh_glb(list(triangles))
    size = struct.unpack_from("<I", data, 12)[0]
    scene = json.loads(data[20 : 20 + size])
    scene["nodes"], scene["scenes"] = nodes, [{"nodes": roots}]
    return glb_bytes(scene, data[20 + size + 8 :])


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The accessors a file's reading asked for, in order."""
    asked: list[int] = []
    column = solids._column

    def counted(scene: Any, body: bytes, index: int, budget: Budget) -> Any:  # noqa: ANN401
        found = column(scene, body, index, budget)
        asked.append(index)
        return found

    monkeypatch.setattr(solids, "_column", counted)
    return asked


def test_a_tree_of_nodes_is_read() -> None:
    glb_mesh(_with_nodes([{"children": [1, 2]}, {"mesh": 0}, {"mesh": 0}], [0]))


@pytest.mark.parametrize(
    ("nodes", "roots"),
    [
        ([{"children": [1, 2]}, {"children": [3]}, {"children": [3]}, {"mesh": 0}], [0]),
        ([{"children": [1, 1]}, {"mesh": 0}], [0]),
        ([{"mesh": 0}], [0, 0]),
    ],
    ids=["two parents", "one parent twice", "a root twice"],
)
def test_a_shared_child_refuses_the_file(
    nodes: list[dict[str, Any]], roots: list[int], reads: list[int]
) -> None:
    with pytest.raises(MeshError, match="reached twice"):
        glb_mesh(_with_nodes(nodes, roots))
    assert len(reads) <= 2


@pytest.mark.parametrize(
    "nodes",
    [[{"children": [0]}], [{"children": [1]}, {"children": [0]}]],
    ids=["its own child", "a circle of two"],
)
def test_a_circle_of_nodes_refuses_the_file(nodes: list[dict[str, Any]]) -> None:
    with pytest.raises(MeshError, match="reached twice"):
        glb_mesh(_with_nodes(nodes, [0]))


def test_a_node_counted_from_the_end_is_no_second_name_for_it() -> None:
    with pytest.raises(MeshError, match="does not have"):
        glb_mesh(_with_nodes([{"children": [-1]}, {"mesh": 0}], [0]))


def test_numbers_read_again_by_many_nodes_are_charged_each_time_before_they_are_read(
    reads: list[int],
) -> None:
    """Triangles of no size too, which leave no triangle and so met no limit before."""
    flat: list[Triangle] = [((0.0, 0.0, 0.0),) * 3] * 100
    many = _with_nodes([{"mesh": 0} for _ in range(1000)], list(range(1000)), flat)
    # Each node costs 1, its primitive 1, 300 points and 300 indices: 602, so 4 fit in 2700
    # with 292 left, which the fifth node's 300 points do not.
    with pytest.raises(MeshError, match="more points and triangles"):
        glb_mesh(many, Budget(2700))
    assert reads == [0, 1] * 4


def test_the_files_of_one_guide_share_one_budget() -> None:
    cube = mesh_glb(CUBE)
    budget = Budget(2 * 74)
    glb_mesh(cube, budget)
    glb_mesh(cube, budget)
    assert budget.left == 0
    with pytest.raises(MeshError, match="more points and triangles"):
        glb_mesh(cube, budget)


def test_a_count_over_the_whole_budget_is_refused_unread(reads: list[int]) -> None:
    data = mesh_glb(CUBE)
    size = struct.unpack_from("<I", data, 12)[0]
    scene = json.loads(data[20 : 20 + size])
    scene["accessors"][0]["count"] = MAX_READ + 1
    with pytest.raises(MeshError, match="more points and triangles"):
        glb_mesh(glb_bytes(scene, data[20 + size + 8 :]))
    assert reads == []


def test_a_surface_that_does_not_close_gives_no_solid() -> None:
    """Whichever side is missing, and also when one triangle faces the wrong way."""
    for gone in range(0, 12, 2):
        with pytest.raises(MeshError, match="not closed"):
            glb_mesh(mesh_glb(CUBE[:gone] + CUBE[gone + 2 :]))
    a, b, c = CUBE[0]
    with pytest.raises(MeshError, match="not closed"):
        glb_mesh(mesh_glb([(a, c, b), *CUBE[1:]]))


def test_a_sheet_folded_back_on_itself_gives_no_solid() -> None:
    flat = [((0.0, 0.0, 0.0), (9.0, 0.0, 0.0), (0.0, 9.0, 0.0))]
    with pytest.raises(MeshError, match="encloses nothing"):
        glb_mesh(mesh_glb([*flat, *((a, c, b) for a, b, c in flat)]))
