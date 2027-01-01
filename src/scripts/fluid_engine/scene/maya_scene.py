"""The Maya implementation of the scene."""
from __future__ import annotations

import os
from contextlib import contextmanager

from maya import cmds

from ..shapes import PARTICLE_SHAPES
from .assets import PROJECT_ROOT
from .base import SceneAdapter

PLUGIN_NAME = "fluidCacheNode"
PLUGIN_PATH = "{}/src/plug-ins/{}.py".format(
    PROJECT_ROOT.replace("\\", "/"), PLUGIN_NAME
)
NODE_TYPE = "fluidParticleCache"

FLUID = "coffeeWorks_fluid"
CACHE_NODE = FLUID + "_cache"
MATERIAL = FLUID + "_material"
SHADING_GROUP = FLUID + "_SG"
GUIDES = "coffeeWorks_guides"
ASSET_GROUP = "coffeeWorks_{}"


@contextmanager
def undo_chunk():
    """Make everything inside a single step in Maya's undo queue."""
    cmds.undoInfo(openChunk=True, chunkName="Coffee Works")
    try:
        yield
    finally:
        cmds.undoInfo(closeChunk=True)


@contextmanager
def undo_disabled():
    """Keep automatic updates out of the undo queue without clearing it."""
    was_on = cmds.undoInfo(query=True, state=True)
    cmds.undoInfo(stateWithoutFlush=False)
    try:
        yield
    finally:
        cmds.undoInfo(stateWithoutFlush=was_on)


def delete_nodes(*names) -> bool:
    deleted = False
    for name in names:
        # Maya may already have removed a node together with an earlier one.
        if cmds.objExists(name):
            cmds.delete(name)
            deleted = True
    return deleted


class MayaScene(SceneAdapter):
    """Shows the whole fluid as one mesh, generated from the cache by a node."""

    def cache_directory(self):
        root = cmds.workspace(query=True, rootDirectory=True)
        return os.path.join(root, "cache", "coffeeWorks")

    def create_fluid(self, display):
        self._load_plugin()
        with undo_chunk():
            self.delete_fluid()
            transform = cmds.createNode("transform", name=FLUID, skipSelect=True)
            mesh = cmds.createNode(
                "mesh", name=FLUID + "Shape", parent=transform, skipSelect=True
            )
            node = cmds.createNode(NODE_TYPE, name=CACHE_NODE, skipSelect=True)
            cmds.setAttr(node + ".cacheFile", display.cache_path, type="string")
            cmds.setAttr(node + ".startFrame", display.start_frame)
            cmds.setAttr(node + ".cachedFrames", 1)
            cmds.setAttr(node + ".particleRadius", display.radius)
            self._set_shape(
                display.shape, display.surface_smoothing, display.surface_detail
            )
            cmds.connectAttr("time1.outTime", node + ".time")
            cmds.connectAttr(node + ".outMesh", mesh + ".inMesh")
            self._assign_material(mesh, display.colour)

            end = display.start_frame + display.frame_count - 1
            first = cmds.playbackOptions(query=True, minTime=True)
            last = cmds.playbackOptions(query=True, maxTime=True)
            cmds.playbackOptions(
                minTime=min(first, display.start_frame), maxTime=max(last, end)
            )
            cmds.currentTime(display.start_frame)

    def show_frame(self, frame, frames_done):
        with undo_disabled():
            cmds.setAttr(CACHE_NODE + ".cachedFrames", frames_done)
            cmds.currentTime(frame)

    def set_colour(self, colour):
        if cmds.objExists(MATERIAL):
            with undo_disabled():
                cmds.setAttr(MATERIAL + ".color", *colour, type="double3")

    def set_shape(self, shape, smoothing, detail):
        if cmds.objExists(CACHE_NODE):
            with undo_disabled():
                self._set_shape(shape, smoothing, detail)

    def delete_fluid(self):
        with undo_chunk():
            return delete_nodes(FLUID, CACHE_NODE, SHADING_GROUP, MATERIAL)

    def load_asset(self, asset):
        # Maya reads OBJ files through the plug-in that also exports them.
        cmds.loadPlugin("objExport", quiet=True)
        nodes = cmds.file(
            asset.model_path,
            i=True,
            type="OBJ",
            ignoreVersion=True,
            returnNewNodes=True,
        )
        # Only remove the old model once the new one has loaded.
        group = ASSET_GROUP.format(asset.kind)
        delete_nodes(group)
        cmds.createNode("transform", name=group, skipSelect=True)
        imported = cmds.ls(nodes, assemblies=True)
        if imported:
            cmds.parent(imported, group)

    def show_guides(self, guides):
        with undo_disabled():
            self.hide_guides()
            cmds.createNode("transform", name=GUIDES, skipSelect=True)
            for name, lines in guides.items():
                self._draw_guide("{}_{}".format(GUIDES, name), lines)

    def hide_guides(self):
        with undo_disabled():
            delete_nodes(GUIDES)

    def selection_bounds(self):
        selected = cmds.ls(selection=True, long=True, objectsOnly=True)
        if not selected:
            return None
        box = cmds.exactWorldBoundingBox(selected)
        return tuple(box[:3]), tuple(box[3:])

    @staticmethod
    def _set_shape(shape, smoothing, detail):
        index = list(PARTICLE_SHAPES).index(shape)
        cmds.setAttr(CACHE_NODE + ".particleShape", index)
        cmds.setAttr(CACHE_NODE + ".surfaceSmoothing", smoothing)
        cmds.setAttr(CACHE_NODE + ".surfaceDetail", detail)

    @staticmethod
    def _draw_guide(name, lines):
        selected = cmds.ls(selection=True, long=True)
        group = cmds.group(empty=True, name=name, parent=GUIDES)
        for line in lines:
            curve = cmds.curve(degree=1, point=[tuple(map(float, p)) for p in line])
            cmds.parent(curve, group)
        # Reference display makes the guides visible but impossible to select.
        cmds.setAttr(group + ".overrideEnabled", True)
        cmds.setAttr(group + ".overrideDisplayType", 2)
        if selected:
            cmds.select(selected)
        else:
            cmds.select(clear=True)

    @staticmethod
    def _load_plugin():
        if not cmds.pluginInfo(PLUGIN_NAME, query=True, loaded=True):
            cmds.loadPlugin(PLUGIN_PATH)

    @staticmethod
    def _assign_material(mesh, colour):
        material = cmds.shadingNode(
            "blinn", asShader=True, name=MATERIAL, skipSelect=True
        )
        cmds.setAttr(material + ".color", *colour, type="double3")
        group = cmds.sets(
            name=SHADING_GROUP, renderable=True, noSurfaceShader=True, empty=True
        )
        cmds.connectAttr(material + ".outColor", group + ".surfaceShader")
        cmds.sets(mesh, edit=True, forceElement=group)
