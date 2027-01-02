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
        self.lights = []
        self.models = []
        self.frames = []
        self.colour = None
        self.assets = []
        self.guides = None
        self.bounds = None

    def cache_directory(self):
        return self.folder

    def create_fluid(self, cache, settings):
        self.fluid, self.frames = cache, []

    def show_frame(self, frame, frames_done):
        self.frames.append((frame, frames_done))

    def update_look(self, settings):
        self.colour, self.look = settings.colour, settings.copy()

    def copy_mesh(self):
        if self.fluid is None:
            raise RuntimeError("There is no fluid to copy.")
        return "copy"

    def create_lights(self, lights):
        self.lights = lights

    def has_lights(self):
        return bool(self.lights)

    def delete_lights(self):
        found, self.lights = bool(self.lights), []
        return found

    def create_models(self, models):
        self.models = models

    def has_models(self):
        return bool(self.models)

    def delete_models(self):
        found, self.models = bool(self.models), []
        return found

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
