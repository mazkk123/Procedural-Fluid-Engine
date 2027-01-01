import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from fluid_engine.scene.base import SceneAdapter  # noqa: E402


class MemoryScene(SceneAdapter):
    """Records what it is asked to do instead of talking to Maya."""

    def __init__(self, folder):
        self.folder = str(folder)
        self.fluid = None
        self.frames = []
        self.colour = None
        self.shape = None
        self.assets = []
        self.guides = None
        self.bounds = None

    def cache_directory(self):
        return self.folder

    def create_fluid(self, display):
        self.fluid, self.frames = display, []

    def show_frame(self, frame, frames_done):
        self.frames.append((frame, frames_done))

    def set_colour(self, colour):
        self.colour = colour

    def set_shape(self, shape, smoothing, detail):
        self.shape = (shape, smoothing, detail)

    def delete_fluid(self):
        found, self.fluid = self.fluid is not None, None
        return found

    def load_asset(self, asset):
        self.assets.append(asset.name)

    def show_guides(self, guides):
        self.guides = guides

    def hide_guides(self):
        self.guides = None

    def selection_bounds(self):
        return self.bounds


@pytest.fixture
def scene(tmp_path):
    return MemoryScene(tmp_path)
