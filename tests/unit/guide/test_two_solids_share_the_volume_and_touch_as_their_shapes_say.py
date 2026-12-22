"""The guide's geometry against volumes and distances worked out by hand."""

from __future__ import annotations

import math
from typing import Any

import pytest
from pydantic import TypeAdapter
from ui_guide_rig import at, box_triangles, mesh_glb, mm, turn

from physgate.build.guide.schema import Rotation, Solid
from physgate.build.guide.solids import (
    IDENTITY,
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
