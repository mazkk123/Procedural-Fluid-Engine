import numpy as np
import pytest

from fluid_engine.cache import CacheReader, CacheWriter
from fluid_engine.session import FluidSession
from fluid_engine.settings import SimulationSettings
from fluid_engine.simulation import summarise

SMALL = dict(particle_count=150, frame_count=6, start_frame=10)


def test_cache_blends_and_clamps(tmp_path):
    path = str(tmp_path / "new" / "cache.npy")
    writer = CacheWriter(path, 3, 2)
    for frame in range(2):
        writer.write(frame, np.full((2, 3), float(frame)))
    reader = CacheReader(path)
    assert len(reader) == 3
    assert reader.sample(0.25, 2)[0, 0] == pytest.approx(0.25)
    assert reader.sample(-5, 2)[0, 0] == 0
    assert reader.sample(99, 2)[0, 0] == 1  # the third frame is not ready


def test_full_run(scene):
    session = FluidSession(scene)
    session.start(SimulationSettings(**SMALL))
    assert session.running and scene.fluid.start_frame == 10
    fractions = []
    while True:
        progress = session.tick()
        if progress is None:
            break
        fractions.append(progress.fraction)
    assert not session.running
    assert fractions == sorted(fractions) and fractions[-1] == pytest.approx(1.0)
    assert scene.frames == [(11, 2), (12, 3), (13, 4), (14, 5), (15, 6)]
    heights = [
        CacheReader(scene.fluid.cache_path).sample(f, 6)[:, 1].mean() for f in range(6)
    ]
    assert heights == sorted(heights, reverse=True)


def test_cancel_keeps_finished_frames(scene):
    session = FluidSession(scene)
    session.start(SimulationSettings(**SMALL))
    while not scene.frames:
        session.tick()
    session.cancel()
    assert not session.running and session.tick() is None
    assert scene.fluid is not None
    session.start(SimulationSettings(**SMALL))


def test_scene_failure_stops_the_run(scene):
    session = FluidSession(scene)
    session.start(SimulationSettings(**SMALL))

    def fail(*_):
        raise RuntimeError("node was deleted")

    scene.show_frame = fail
    with pytest.raises(RuntimeError, match="deleted"):
        while session.tick():
            pass
    assert not session.running


def test_problems_block_the_run(scene):
    assert summarise(SimulationSettings()).problems == []
    wide = SimulationSettings(emitter_radius=5.0)
    assert len(summarise(wide).problems) == 2
    with pytest.raises(ValueError, match="sticks out"):
        FluidSession(scene).start(wide)
    assert scene.fluid is None
    floor = summarise(SimulationSettings(container_type="Floor only"))
    assert floor.fill == 0 and not floor.problems
