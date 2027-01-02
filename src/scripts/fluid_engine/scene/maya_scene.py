"""The Maya implementation of the scene."""
from __future__ import annotations

import os
from contextlib import contextmanager

from maya import cmds
from maya.api import OpenMaya as om

from ..models import FINISHES
from ..recipes import (
    FROTHY,
    INGREDIENT_NAMES,
    blended_colour,
    liquid_called,
)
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
BUBBLES = "coffeeWorks_bubbles"
# The names of the nodes that belong to FLUID, or to one of its liquids.
CACHE_NODE = "{}_cache"
MATERIAL = "{}_material"
SHADING_GROUP = "{}_SG"
COLOUR_RAMP = "{}_colour"
CLARITY_RAMP = "{}_clarity"
PLACEMENT = "{}_placement"
VIEW_ANGLE = "{}_angle"
GUIDES = "coffeeWorks_guides"
LIGHTS = "coffeeWorks_lights"
MODELS = "coffeeWorks_models"
ASSET_GROUP = "coffeeWorks_{}"
RAMP_STOPS = 6
# How clear a bubble is, from where it is seen edge on to where it faces you.
FILM = ((0.0, 0.25), (0.45, 0.75), (1.0, 0.97))


def liquid_names() -> dict:
    """Name of the mesh of every liquid that could be in the scene."""
    return {name: "{}_{}".format(FLUID, name.lower()) for name in INGREDIENT_NAMES}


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
    """Shows the whole fluid as one mesh, generated from the cache by a node.

    If there are several liquids, each also has a mesh and a material of its
    own. Only one of the two versions is visible at a time.
    """

    def cache_directory(self):
        root = cmds.workspace(query=True, rootDirectory=True)
        return os.path.join(root, "cache", "coffeeWorks")

    def create_fluid(self, cache, settings):
        self._load_plugin()
        with undo_chunk():
            self.delete_fluid()
            self._create_mesh(FLUID, cache)
            names = liquid_names()
            for part in cache.parts:
                self._create_mesh(names[part.name], cache, part)
            if cache.bubbles:
                self._create_mesh(BUBBLES, cache, path=cache.bubbles)
                self._add_film()
            if cache.parts:
                self._add_ramps()
                # Viewports leave out textures until they are told otherwise.
                for panel in cmds.getPanel(type="modelPanel") or []:
                    cmds.modelEditor(panel, edit=True, displayTextures=True)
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
            for mesh in self._meshes():
                node = CACHE_NODE.format(mesh)
                cmds.setAttr(node + ".cachedFrames", frames_done)
            cmds.currentTime(frame)

    def update_look(self, settings):
        with undo_disabled():
            self._apply_look(settings)

    def copy_mesh(self):
        if not cmds.objExists(FLUID):
            raise RuntimeError("There is no fluid to copy. Simulate one first.")
        # A duplicate leaves the cache node behind, so it no longer animates.
        return ", ".join(
            cmds.duplicate(mesh, name=mesh + "_mesh1")[0]
            for mesh in self._meshes()
            if cmds.getAttr(mesh + ".visibility")
        )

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

    def create_models(self, models):
        with undo_disabled():
            selected = cmds.ls(selection=True, long=True)
            # Keep the materials, as the user may have changed them.
            delete_nodes(MODELS)
            cmds.createNode("transform", name=MODELS, skipSelect=True)
            for model in models:
                self._add_model(model)
            restore_selection(selected)

    def has_models(self):
        return cmds.objExists(MODELS)

    def delete_models(self):
        with undo_disabled():
            names = ["{}_{}".format(MODELS, finish.lower()) for finish in FINISHES]
            materials = [k.format(n) for n in names for k in (SHADING_GROUP, MATERIAL)]
            found = delete_nodes(MODELS)
            delete_nodes(*materials)
            return found

    def delete_fluid(self):
        with undo_chunk():
            kinds = (
                "{}",
                CACHE_NODE,
                SHADING_GROUP,
                MATERIAL,
                COLOUR_RAMP,
                CLARITY_RAMP,
                PLACEMENT,
                VIEW_ANGLE,
            )
            names = [FLUID, BUBBLES] + list(liquid_names().values())
            return delete_nodes(*[k.format(name) for name in names for k in kinds])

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
    def _meshes():
        names = [FLUID, BUBBLES] + list(liquid_names().values())
        return [name for name in names if cmds.objExists(CACHE_NODE.format(name))]

    def _create_mesh(self, name, cache, part=None, path=None):
        transform = cmds.createNode("transform", name=name, skipSelect=True)
        mesh = cmds.createNode(
            "mesh", name=name + "Shape", parent=transform, skipSelect=True
        )
        node = cmds.createNode(
            NODE_TYPE, name=CACHE_NODE.format(name), skipSelect=True
        )
        cmds.setAttr(node + ".cacheFile", path or cache.path, type="string")
        cmds.setAttr(node + ".startFrame", cache.start_frame)
        cmds.setAttr(node + ".cachedFrames", 1)
        cmds.setAttr(node + ".particleSpacing", cache.spacing)
        if part:
            cmds.setAttr(node + ".firstParticle", part.first)
            cmds.setAttr(node + ".particleCount", part.count)
        cmds.connectAttr("time1.outTime", node + ".time")
        cmds.connectAttr(node + ".outMesh", mesh + ".inMesh")
        self._assign_material(mesh, name)

    def _apply_look(self, settings):
        # Go by what is in the scene. The recipe may have changed since then.
        names = {
            name: mesh
            for name, mesh in liquid_names().items()
            if cmds.objExists(mesh)
        }
        surface = settings.display_as == "Surface"
        separate = bool(names) and settings.materials == "Separate"
        self._show_bubbles(settings, surface)
        for name, mesh in names.items():
            self._show(mesh, separate)
            self._style(mesh, liquid_called(name, settings), surface, name in FROTHY)
            self._shape(mesh, settings)
        if cmds.objExists(FLUID):
            self._show(FLUID, not separate)
        self._shape(FLUID, settings)
        if not cmds.objExists(COLOUR_RAMP.format(FLUID)):
            self._style(FLUID, liquid_called("", settings), surface)
            return
        # Tints run from the first liquid to the last one.
        present = list(names) or ["Coffee"]
        first, last = (liquid_called(present[i], settings) for i in (0, -1))
        for stop in range(RAMP_STOPS):
            amount = stop / (RAMP_STOPS - 1.0)
            clarity = first.clarity * (1.0 - amount) + last.clarity * amount
            self._set_stop(
                COLOUR_RAMP,
                stop,
                amount,
                blended_colour(first.colour, last.colour, amount),
            )
            self._set_stop(
                CLARITY_RAMP, stop, amount, [clarity if surface else 0.0] * 3
            )

    def _show_bubbles(self, settings, surface):
        node = CACHE_NODE.format(BUBBLES)
        if not cmds.objExists(node):
            return
        self._show(BUBBLES, surface and settings.bubbles > 0.0)
        cmds.setAttr(node + ".displayAs", list(REPRESENTATIONS).index("Bubbles"))
        cmds.setAttr(node + ".particleRadius", settings.bubble_size)
        percent = max(int(round(100 * settings.bubbles)), 1)
        cmds.setAttr(node + ".displayPercent", percent)

    @staticmethod
    def _add_film():
        """Make bubbles clear in the middle and milky around the edge."""
        material = MATERIAL.format(BUBBLES)
        angle = cmds.shadingNode(
            "samplerInfo",
            asUtility=True,
            name=VIEW_ANGLE.format(BUBBLES),
            skipSelect=True,
        )
        ramp = cmds.shadingNode(
            "ramp", asTexture=True, name=CLARITY_RAMP.format(BUBBLES), skipSelect=True
        )
        cmds.setAttr(ramp + ".type", 0)  # along V
        cmds.setAttr(ramp + ".interpolation", 4)  # smooth
        for stop, (position, clarity) in enumerate(FILM):
            entry = "{}.colorEntryList[{}]".format(ramp, stop)
            cmds.setAttr(entry + ".position", position)
            cmds.setAttr(entry + ".color", clarity, clarity, clarity, type="double3")
        cmds.connectAttr(angle + ".facingRatio", ramp + ".vCoord")
        cmds.connectAttr(ramp + ".outColor", material + ".transparency")
        cmds.setAttr(material + ".color", 0.95, 0.84, 0.68, type="double3")
        cmds.setAttr(material + ".specularColor", 0.9, 0.9, 0.9, type="double3")
        cmds.setAttr(material + ".eccentricity", 0.06)
        cmds.setAttr(BUBBLES + "Shape.castsShadows", False)

    @staticmethod
    def _show(mesh, visible):
        # Maya normally skips hidden meshes, so these cost next to nothing.
        cmds.setAttr(mesh + ".visibility", visible)

    @staticmethod
    def _style(mesh, liquid, surface, frothy=False):
        material = MATERIAL.format(mesh)
        if not cmds.objExists(material):
            return
        cmds.setAttr(material + ".color", *liquid.colour, type="double3")
        # Thousands of see-through particles would only look like noise.
        clear = [liquid.clarity if surface else 0.0] * 3
        cmds.setAttr(material + ".transparency", *clear, type="double3")
        # A liquid has small, sharp highlights, and froth hardly any.
        sharp = surface and not frothy
        cmds.setAttr(material + ".eccentricity", 0.1 if sharp else 0.3)
        shine = [0.15 if frothy else 0.5] * 3
        cmds.setAttr(material + ".specularColor", *shine, type="double3")

    @staticmethod
    def _shape(mesh, settings):
        node = CACHE_NODE.format(mesh)
        if not cmds.objExists(node):
            return
        spacing = cmds.getAttr(node + ".particleSpacing")
        values = {
            "displayAs": list(REPRESENTATIONS).index(settings.display_as),
            "particleRadius": 0.5 * settings.particle_size * spacing,
            "particleShape": list(PARTICLE_SHAPES).index(settings.particle_shape),
            "displayPercent": settings.viewport_percent,
            "surfaceDetail": settings.surface_detail,
            "surfaceSmoothing": settings.surface_smoothing,
        }
        for name, value in values.items():
            cmds.setAttr("{}.{}".format(node, name), value)

    @staticmethod
    def _add_ramps():
        """Colour the shared mesh by its U coordinate, which holds the tint."""
        placement = cmds.shadingNode(
            "place2dTexture",
            asUtility=True,
            name=PLACEMENT.format(FLUID),
            skipSelect=True,
        )
        material = MATERIAL.format(FLUID)
        for name, target in ((COLOUR_RAMP, "color"), (CLARITY_RAMP, "transparency")):
            ramp = cmds.shadingNode(
                "ramp", asTexture=True, name=name.format(FLUID), skipSelect=True
            )
            cmds.setAttr(ramp + ".type", 1)  # along U
            cmds.setAttr(ramp + ".interpolation", 1)  # linear
            cmds.connectAttr(placement + ".outUV", ramp + ".uvCoord")
            cmds.connectAttr(placement + ".outUvFilterSize", ramp + ".uvFilterSize")
            cmds.connectAttr(ramp + ".outColor", "{}.{}".format(material, target))
        cmds.setAttr(material + ".eccentricity", 0.15)

    @staticmethod
    def _set_stop(ramp, stop, position, colour):
        entry = "{}.colorEntryList[{}]".format(ramp.format(FLUID), stop)
        cmds.setAttr(entry + ".position", position)
        cmds.setAttr(entry + ".color", *colour, type="double3")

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

    def _add_model(self, model):
        name = "coffeeWorks_" + model.name.lower().replace(" ", "_")
        group = cmds.createNode(
            "transform", name=name, parent=MODELS, skipSelect=True
        )
        for part in model.parts:
            mesh = self._add_part("{}_{}".format(group, part.name), group, part)
            self._finish(mesh, part.finish)
        for pose in model.poses:
            values = dict(zip(("translateX", "translateY", "translateZ"), pose.position))
            # Turning forward around X takes the top towards -Z.
            values["rotateX"] = -pose.tilt
            for attribute, value in values.items():
                if len(model.poses) == 1:
                    cmds.setAttr("{}.{}".format(group, attribute), value)
                    continue
                cmds.setKeyframe(
                    group,
                    attribute=attribute,
                    time=pose.frame,
                    value=value,
                    inTangentType="auto",
                    outTangentType="auto",
                )

    @staticmethod
    def _add_part(name, group, part):
        transform = cmds.createNode(
            "transform", name=name, parent=group, skipSelect=True
        )
        selection = om.MSelectionList()
        selection.add(transform)
        om.MFnMesh().create(
            om.MPointArray(part.points),
            om.MIntArray([len(face) for face in part.faces]),
            om.MIntArray([index for face in part.faces for index in face]),
            parent=selection.getDependNode(0),
        )
        # Round things look round, and the edges of the metal stay crisp.
        cmds.polySoftEdge(transform, angle=35, constructionHistory=False)
        return transform

    def _finish(self, mesh, name):
        """Give a mesh one of the shared materials, which is made if needed."""
        finish = FINISHES[name]
        name = "{}_{}".format(MODELS, name.lower())
        material, group = MATERIAL.format(name), SHADING_GROUP.format(name)
        if cmds.objExists(material) and cmds.objExists(group):
            cmds.sets(mesh, edit=True, forceElement=group)
            return
        delete_nodes(material, group)
        self._assign_material(mesh, name)
        cmds.setAttr(material + ".color", *finish.colour, type="double3")
        cmds.setAttr(material + ".specularColor", *[finish.shine] * 3, type="double3")
        cmds.setAttr(material + ".eccentricity", finish.blur)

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
    def _assign_material(shape, name):
        material = cmds.shadingNode(
            "blinn", asShader=True, name=MATERIAL.format(name), skipSelect=True
        )
        group = cmds.sets(
            name=SHADING_GROUP.format(name),
            renderable=True,
            noSurfaceShader=True,
            empty=True,
        )
        cmds.connectAttr(material + ".outColor", group + ".surfaceShader")
        cmds.sets(shape, edit=True, forceElement=group)
