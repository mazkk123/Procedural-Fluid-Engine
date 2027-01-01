import os
import subprocess
import sys

import numpy as np
import pytest

pytest.importorskip("numba")

from fluid_engine.core import cells  # noqa: E402
from fluid_engine.core.neighbours import BruteForceSearch  # noqa: E402
from fluid_engine.core.solver import SPHSolver  # noqa: E402
from fluid_engine.core.turbo import TurboSPHSolver  # noqa: E402
from fluid_engine.settings import SimulationSettings  # noqa: E402
from fluid_engine.simulation import make_solver  # noqa: E402

LAYOUTS = [cells.DenseGrid, cells.HashGrid, cells.AutomaticLayout]


def close_pairs(table, positions, size):
    """Every ordered pair closer than ``size`` that the table leads to."""
    pairs = []
    for place, i in enumerate(table.order):
        for start, stop in table.ranges[table.cell_of[place]]:
            for j in table.order[start:stop]:
                if i != j and np.linalg.norm(positions[i] - positions[j]) < size:
                    pairs.append((i, j))
    return pairs


def expected_pairs(positions, size):
    found = BruteForceSearch(size).find(positions)
    pairs = set(zip(found.first.tolist(), found.second.tolist()))
    return pairs | {(j, i) for i, j in pairs}


def test_layout_is_abstract():
    with pytest.raises(TypeError, match="abstract"):
        cells.CellLayout()


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("count,scale", [(1, 1.0), (2, 0.1), (400, 1.0), (400, 4.0)])
def test_every_close_pair_is_found_once(layout, count, scale):
    positions = np.random.default_rng(5).uniform(-scale, scale, (count, 3))
    table = layout().build(positions, 0.5)
    assert sorted(table.order) == list(range(count))
    pairs = close_pairs(table, positions, 0.5)
    assert len(pairs) == len(set(pairs))
    assert set(pairs) == expected_pairs(positions, 0.5)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_particles_in_one_cell_are_listed_once(layout):
    table = layout().build(np.full((5, 3), 7.0), 0.5)
    assert np.diff(table.ranges).sum() == 5


def test_hash_copes_with_enormous_distances():
    random = np.random.default_rng(1)
    # Clusters up to a billion cells apart, further than cells are numbered.
    middles = np.array([[0, 0, 0], [1e8, 0, 0], [0, -1e8, 3e7], [1e8, 0, 1e8]])
    positions = np.concatenate([m + random.uniform(-0.2, 0.2, (40, 3)) for m in middles])
    layout = cells.AutomaticLayout()
    assert layout.choose(positions, 0.1) is layout.hashed
    table = layout.build(positions, 0.1)
    pairs = close_pairs(table, positions, 0.1)
    assert len(pairs) == len(set(pairs)) > 100
    assert set(pairs) == expected_pairs(positions, 0.1)
    assert len(table.ranges) <= len(positions)


def test_compact_fluid_stays_on_the_dense_grid():
    layout = cells.AutomaticLayout()
    positions = np.random.default_rng(0).uniform(0, 1, (1000, 3))
    assert layout.choose(positions, 0.1) is layout.dense


@pytest.mark.parametrize("layout", [cells.DenseGrid, cells.HashGrid])
def test_layouts_give_the_same_spill_as_the_plain_solver(layout):
    settings = SimulationSettings(
        particle_count=800, container_type="Floor only", distribution="Random",
        emitter_center=(0, 1.5, 0), initial_velocity=(4, -2, 0),
    )  # fmt: skip
    plain = make_solver(settings, SPHSolver)
    turbo = make_solver(settings, TurboSPHSolver)
    turbo.layout = layout()
    for _ in range(25):
        list(plain.advance()), list(turbo.advance())
    np.testing.assert_allclose(turbo.positions, plain.positions, atol=1e-7)


@pytest.mark.parametrize("first", ["DenseGrid", "HashGrid", "TurboSplatter"])
def test_a_second_session_can_use_the_compiled_code(tmp_path, first):
    """Code from the cache must not rely on what the first session set up."""
    script = """
import numpy as np
from fluid_engine.core import cells, turbo
points = np.random.default_rng(0).uniform(0, 4, (50, 3))
if "{0}" == "TurboSplatter":
    turbo.TurboSplatter().splat(np.array([0, 50]), points, np.ones(50), 2.0, 9)
else:
    cells.{0}().build(points, 0.5)
""".format(first)
    paths = os.pathsep.join(sys.path)
    environment = dict(os.environ, NUMBA_CACHE_DIR=str(tmp_path), PYTHONPATH=paths)
    for _ in range(2):
        subprocess.run([sys.executable, "-c", script], env=environment, check=True)
