"""The datum and the holes are read from a part's STEP file, the same bytes every time.

Four parts are built on a provisioned tool environment and exported with its own geometry
helper, as a part script does: the chassis fixture's plate, and the three of
``feature_part_scripts`` (a plate with nothing symmetric about it, a block with a rounded edge,
a block with a countersunk hole). Each STEP file is read back by the kernel's script, twice.
What the unit rows hold on the committed answers is held here on fresh ones: the committed
files are what this kernel prints, the plate's lower face is its datum, each hole of the offset
plate is where it was cut, blind or through, and the two blocks are refused.

``PHYSGATE_TOOL_ENVIRONMENT`` names a provisioned environment (``toolenv/provision.py``); with
none named one is built here, which needs the network once (``PHYSGATE_TOOLENV_CACHE`` keeps
the downloads).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from design_fixtures import GEOMETRY_HASH

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "unit" / "drawings"))

from feature_helpers import PARTS as COMMITTED  # noqa: E402
from feature_helpers import features as committed  # noqa: E402
from feature_helpers import lines, offset_plate  # noqa: E402
from feature_part_scripts import BUILD, OFFSET_PLATE_HOLES, PARTS  # noqa: E402

from physgate.build.drawings.check_features import (  # noqa: E402
    Features,
    FeaturesError,
    derive,
    features_file,
)
from physgate.build.drawings.features import (  # noqa: E402
    datum_and_holes,
    found_holes,
    measure,
    text,
)
from physgate.build.drawings.kernel import example_part, run_script  # noqa: E402
from physgate.toolenv.manifest import scan  # noqa: E402

pytestmark = pytest.mark.integration

NAMED = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")
EVERY = ("plate", *PARTS)


def _provision() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "toolenv_provision_for_features", REPO / "toolenv" / "provision.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _writable(root: Path) -> None:
    for directory, dirs, _ in os.walk(root):
        for name in [".", *dirs]:
            path = Path(directory, name)
            if not path.is_symlink():
                path.chmod(0o755)


@pytest.fixture(scope="module")
def env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    if NAMED:
        yield Path(NAMED)
        return
    built = tmp_path_factory.mktemp("built") / "env"
    kept = os.environ.get("PHYSGATE_TOOLENV_CACHE")
    cache = Path(kept) if kept else tmp_path_factory.mktemp("toolenv-cache")
    _provision().provision(built, cache)
    yield built
    _writable(built)


class Read:
    """The four parts built once, and each one's STEP file read back twice."""

    def __init__(self, env: Path, root: Path) -> None:
        self.modules = {name: root / name for name in EVERY}
        self.built: dict[str, object] = {}
        for name, module in self.modules.items():
            module.mkdir(parents=True)
            if name == "plate":
                self.built[name] = example_part(env, module, 110.0)
            else:
                told = run_script(env, BUILD, "BUILT", str(module.resolve()), name)
                self.built[name] = told["geometry_hash"]
        self.before_env = scan([env])
        self.first = {name: measure(env, self.step(name)) for name in EVERY}
        self.second = {name: measure(env, self.step(name)) for name in EVERY}
        self.after_env = scan([env])

    def step(self, name: str) -> Path:
        return self.modules[name] / "exports" / f"{name}.step"


@pytest.fixture(scope="module")
def read(env: Path, tmp_path_factory: pytest.TempPathFactory) -> Read:
    return Read(env, tmp_path_factory.mktemp("parts"))


def test_a_step_file_read_back_twice_gives_the_same_bytes(read: Read) -> None:
    for name in EVERY:
        assert text(read.first[name]) == text(read.second[name]), name
        assert text(read.first[name]).count("\n") == 1


def test_reading_a_part_back_changes_neither_the_tool_environment_nor_the_module(
    read: Read,
) -> None:
    assert read.after_env == read.before_env
    for name in EVERY:
        kept = sorted(str(p.relative_to(read.modules[name])) for p in read.modules[name].rglob("*"))
        assert [p for p in kept if "features" in p] == [], name


def test_the_features_are_of_the_step_file_and_of_the_hash_the_part_s_record_holds(
    read: Read,
) -> None:
    for name in EVERY:
        found = read.first[name]
        assert found.step_sha256 == hashlib.sha256(read.step(name).read_bytes()).hexdigest()
        assert found.geometry_hash == read.built[name], name
        assert found.solids == 1
    assert read.first["plate"].geometry_hash == GEOMETRY_HASH["plate"]
    # The helper gives a shape with a cone no hash and writes no record of it.
    assert read.built["countersunk_block"] is None
    assert not (read.modules["countersunk_block"] / "countersunk_block.result.json").exists()
    assert "CONE" in (read.first["countersunk_block"].unhashed or "")


def _same_reading(fresh: Features, kept: Features) -> None:
    """What a fresh reading must share with the committed one, whatever the platform's bytes."""
    assert fresh.geometry_hash == kept.geometry_hash
    assert fresh.other_faces == kept.other_faces
    assert (len(fresh.planes), len(fresh.cylinders)) == (len(kept.planes), len(kept.cylinders))
    assert fresh.box_mm == pytest.approx(kept.box_mm, abs=1e-3)
    for mine, theirs in zip(
        sorted(fresh.planes, key=lambda p: (p.normal, p.centre_mm)),
        sorted(kept.planes, key=lambda p: (p.normal, p.centre_mm)),
        strict=True,
    ):
        assert mine.area_mm2 == pytest.approx(theirs.area_mm2, abs=1e-2)
        assert mine.normal == pytest.approx(theirs.normal, abs=1e-6)
        assert mine.centre_mm == pytest.approx(theirs.centre_mm, abs=1e-3)


def test_what_this_environment_reads_is_what_the_committed_files_hold(read: Read) -> None:
    for name in EVERY:
        fresh, kept = read.first[name], committed(name)
        _same_reading(fresh, kept)
        if (fresh.libraries, fresh.step_sha256) == (kept.libraries, kept.step_sha256):
            # The same kernel on the same STEP file: the same bytes as were committed.
            held = (COMMITTED / features_file(name)).read_text(encoding="utf-8")
            assert text(fresh) == held, name
    for name in ("plate", "offset_plate"):
        assert derive(read.first[name]) == derive(committed(name))


def test_the_plate_s_datum_is_the_lower_of_its_two_equal_faces(read: Read) -> None:
    datum, holes = datum_and_holes(read.first["plate"])
    assert datum.face.normal.value == (0.0, 0.0, -1.0)
    assert datum.corner.value == (-55.0, -30.0, -1.5)
    assert [(h.position.u.value, h.position.v.value) for h in holes] == [
        (6.0, 6.0),
        (6.0, 54.0),
        (104.0, 6.0),
        (104.0, 54.0),
    ]
    assert {h.diameter.value for h in holes} == {3.2}


def test_each_hole_of_the_offset_plate_is_read_where_it_was_cut_blind_or_through(
    read: Read,
) -> None:
    datum, _holes = datum_and_holes(read.first["offset_plate"])
    assert datum.face.normal.value == (0.0, 0.0, 1.0)
    assert datum.corner.value == (-45.0, -25.0, 4.0)
    found = found_holes(read.first["offset_plate"])
    way = {
        "through": (0.0, 0.0, -1.0),
        "from above": (0.0, 0.0, -1.0),
        "from below": (0.0, 0.0, 1.0),
    }
    assert [(h.diameter_mm, h.u_mm, h.v_mm, h.depth_mm, h.kind, h.axis) for h in found] == [
        (
            cut.diameter,
            cut.x,
            cut.y,
            cut.depth,
            "through" if cut.cut == "through" else "blind",
            way[cut.cut],
        )
        for cut in OFFSET_PLATE_HOLES
    ]


def test_a_rounded_edge_and_a_countersink_are_refused_with_the_reason(read: Read) -> None:
    with pytest.raises(FeaturesError, match=r"a part of a cylinder \(radius 2 mm, 90.0 degrees"):
        datum_and_holes(read.first["rounded_block"])
    with pytest.raises(FeaturesError, match=r"neither planar nor cylindrical \(1 CONE\)"):
        datum_and_holes(read.first["countersunk_block"])


def test_a_record_written_from_a_fresh_reading_passes_the_datum_and_holes_lines(
    read: Read, tmp_path: Path
) -> None:
    part = json.loads(
        (read.modules["offset_plate"] / "offset_plate.result.json").read_text(encoding="utf-8")
    )
    kept = json.loads((COMMITTED / "offset_plate.result.json").read_text(encoding="utf-8"))
    assert part["geometry_hash"] == kept["geometry_hash"]
    context = offset_plate(tmp_path)
    fresh = read.first["offset_plate"]
    if fresh.step_sha256 != committed("offset_plate").step_sha256:
        pytest.skip("this platform writes other STEP bytes than the committed record names")
    (tmp_path / features_file("offset_plate")).write_text(text(fresh), encoding="utf-8")
    assert {name: verdict for name, (verdict, _said) in lines(context).items()} == {
        "datum": "passes",
        "holes": "passes",
    }
