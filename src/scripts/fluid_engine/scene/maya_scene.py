"""The Maya implementation of the scene."""
from __future__ import annotations

import os
from contextlib import contextmanager

from maya import cmds

from ..representations import REPRESENTATIONS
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
LIGHTS = "coffeeWorks_lights"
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


def restore_selection(names) -> None:
    if names:
        cmds.select(names)
    else:
        cmds.select(clear=True)


class MayaScene(SceneAdapter):
    """Shows the whole fluid as one mesh, generated from the cache by a node."""

    def cache_directory(self):
        root = cmds.workspace(query=True, rootDirectory=True)
        return os.path.join(root, "cache", "coffeeWorks")

    def create_fluid(self, cache, settings):
        self._load_plugin()
        with undo_chunk():
            self.delete_fluid()
            transform = cmds.createNode("transform", name=FLUID, skipSelect=True)
            mesh = cmds.createNode(
                "mesh", name=FLUID + "Shape", parent=transform, skipSelect=True
            )
            node = cmds.createNode(NODE_TYPE, name=CACHE_NODE, skipSelect=True)
            cmds.setAttr(node + ".cacheFile", cache.path, type="string")
            cmds.setAttr(node + ".startFrame", cache.start_frame)
            cmds.setAttr(node + ".cachedFrames", 1)
            cmds.setAttr(node + ".particleSpacing", cache.spacing)
            cmds.connectAttr("time1.outTime", node + ".time")
            cmds.connectAttr(node + ".outMesh", mesh + ".inMesh")
            self._assign_material(mesh)
            self._apply_look(settings)

            end = cache.start_frame + cache.frame_count - 1
            first = cmds.playbackOptions(query=True, minTime=True)
            last = cmds.playbackOptions(query=True, maxTime=True)
            cmds.playbackOptions(
                minTime=min(first, cache.start_frame), maxTime=max(last, end)
            )
            cmds.currentTime(cache.start_frame)

    def show_frame(self, frame, frames_done):
        with undo_disabled():
            cmds.setAttr(CACHE_NODE + ".cachedFrames", frames_done)
            cmds.currentTime(frame)

    def update_look(self, settings):
        with undo_disabled():
            self._apply_look(settings)

    def copy_mesh(self):
        if not cmds.objExists(FLUID):
            raise RuntimeError("There is no fluid to copy. Simulate one first.")
        # A duplicate leaves the cache node behind, so it no longer animates.
        return cmds.duplicate(FLUID, name=FLUID + "_mesh1")[0]

    def create_lights(self, lights):
        with undo_disabled():
            self._delete_light_nodes()
            selected = cmds.ls(selection=True, long=True)
            cmds.createNode("transform", name=LIGHTS, skipSelect=True)
            for light in lights:
                self._add_light(light)
            restore_selection(selected)
            self._light_viewports(True)

    def has_lights(self):
        return cmds.objExists(LIGHTS)

    def delete_lights(self):
        with undo_disabled():
            found = self._delete_light_nodes()
            if found:
                self._light_viewports(False)
            return found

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
    def _draw_guide(name, lines):
        selected = cmds.ls(selection=True, long=True)
        group = cmds.group(empty=True, name=name, parent=GUIDES)
        for line in lines:
            curve = cmds.curve(degree=1, point=[tuple(map(float, p)) for p in line])
            cmds.parent(curve, group)
        # Reference display makes the guides visible but impossible to select.
        cmds.setAttr(group + ".overrideEnabled", True)
        cmds.setAttr(group + ".overrideDisplayType", 2)
        restore_selection(selected)

    @staticmethod
    def _apply_look(settings):
        surface = settings.display_as == "Surface"
        if cmds.objExists(MATERIAL):
            cmds.setAttr(MATERIAL + ".color", *settings.colour, type="double3")
            # Thousands of see-through particles would only look like noise.
            clear = [settings.clarity if surface else 0.0] * 3
            cmds.setAttr(MATERIAL + ".transparency", *clear, type="double3")
            # A liquid has small, sharp highlights.
            cmds.setAttr(MATERIAL + ".eccentricity", 0.1 if surface else 0.3)
        if cmds.objExists(CACHE_NODE):
            spacing = cmds.getAttr(CACHE_NODE + ".particleSpacing")
            values = {
                "displayAs": list(REPRESENTATIONS).index(settings.display_as),
                "particleRadius": 0.5 * settings.particle_size * spacing,
                "particleShape": list(PARTICLE_SHAPES).index(settings.particle_shape),
                "displayPercent": settings.viewport_percent,
                "surfaceDetail": settings.surface_detail,
                "surfaceSmoothing": settings.surface_smoothing,
            }
            for name, value in values.items():
                cmds.setAttr("{}.{}".format(CACHE_NODE, name), value)

    @staticmethod
    def _add_light(light):
        # shadingNode, unlike createNode, also registers it as a scene light.
        transform = cmds.shadingNode(
            light.kind + "Light",
            asLight=True,
            name="coffeeWorks_{}Light".format(light.name),
        )
        if cmds.nodeType(transform) != "transform":
            transform = cmds.listRelatives(transform, parent=True, fullPath=True)[0]
        shape = cmds.listRelatives(transform, shapes=True, fullPath=True)[0]
        cmds.setAttr(shape + ".intensity", light.intensity)
        cmds.setAttr(shape + ".color", *light.colour, type="double3")
        cmds.setAttr(shape + ".useRayTraceShadows", True)
        if light.kind == "spot":
            cmds.setAttr(shape + ".coneAngle", light.cone)
            cmds.setAttr(shape + ".penumbraAngle", 0.25 * light.cone)
            cmds.setAttr(shape + ".lightRadius", light.softness)
        cmds.setAttr(transform + ".translate", *light.position, type="double3")
        cmds.setAttr(transform + ".rotate", *light.rotation, type="double3")
        cmds.parent(transform, LIGHTS)

    @staticmethod
    def _delete_light_nodes():
        return delete_nodes(LIGHTS)

    @staticmethod
    def _light_viewports(use_scene_lights):
        """Viewports ignore scene lights until they are told to use them."""
        mode = "all" if use_scene_lights else "default"
        for panel in cmds.getPanel(type="modelPanel") or []:
            cmds.modelEditor(
                panel, edit=True, displayLights=mode, shadows=use_scene_lights
            )

    @staticmethod
    def _load_plugin():
        if not cmds.pluginInfo(PLUGIN_NAME, query=True, loaded=True):
            cmds.loadPlugin(PLUGIN_PATH)

    @staticmethod
    def _assign_material(mesh):
        material = cmds.shadingNode(
            "blinn", asShader=True, name=MATERIAL, skipSelect=True
        )
        group = cmds.sets(
            name=SHADING_GROUP, renderable=True, noSurfaceShader=True, empty=True
        )
        cmds.connectAttr(material + ".outColor", group + ".surfaceShader")
        cmds.sets(mesh, edit=True, forceElement=group)
