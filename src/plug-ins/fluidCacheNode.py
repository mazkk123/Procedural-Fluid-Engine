"""Maya plug-in: a node that turns a particle cache into one mesh.

Because the result comes from a node, the fluid is saved with the scene,
scrubs with the timeline, renders in any renderer and exports to Alembic.
"""
import os
import sys
import traceback

import maya.api.OpenMaya as om
import numpy as np

try:
    import fluid_engine  # noqa: F401
except ImportError:
    # Maya does not define __file__ in plug-ins, but code objects know it.
    _here = os.path.dirname(os.path.abspath((lambda: 0).__code__.co_filename))
    sys.path.append(os.path.join(os.path.dirname(_here), "scripts"))

from fluid_engine.cache import CacheReader
from fluid_engine.representations import REPRESENTATIONS, DisplayOptions
from fluid_engine.shapes import PARTICLE_SHAPES


def maya_useNewAPI():
    """Tells Maya that this plug-in uses the Python API 2.0."""


class FluidParticleCache(om.MPxNode):
    NAME = "fluidParticleCache"
    ID = om.MTypeId(0x0007F1C0)  # from the range reserved for in-house plug-ins

    def __init__(self):
        super().__init__()
        self._path = None
        self._reader = None
        self._topology_key = None
        self._topology = None
        self._representations = [kind() for kind in REPRESENTATIONS.values()]

    @staticmethod
    def creator():
        return FluidParticleCache()

    @classmethod
    def initialize(cls):
        typed = om.MFnTypedAttribute()
        cls.cache_file = typed.create("cacheFile", "cf", om.MFnData.kString)
        typed.usedAsFilename = True

        unit = om.MFnUnitAttribute()
        cls.time = unit.create("time", "t", om.MFnUnitAttribute.kTime, 0.0)

        number = om.MFnNumericAttribute()
        kinds = om.MFnNumericData
        cls.start_frame = number.create("startFrame", "sf", kinds.kInt, 1)
        cls.cached_frames = number.create("cachedFrames", "cfr", kinds.kInt, 1)
        # Which part of the particles to show; a count of 0 means all of them.
        cls.first = number.create("firstParticle", "fp", kinds.kInt, 0)
        number.setMin(0)
        cls.count = number.create("particleCount", "pc", kinds.kInt, 0)
        number.setMin(0)
        cls.radius = number.create("particleRadius", "pr", kinds.kFloat, 0.05)
        number.setMin(0.0)
        number.keyable = True

        cls.spacing = number.create("particleSpacing", "psp", kinds.kFloat, 0.1)
        number.setMin(0.0001)
        cls.detail = number.create("surfaceDetail", "sd", kinds.kFloat, 1.5)
        number.setMin(0.5)
        number.setMax(4.0)
        cls.smoothing = number.create("surfaceSmoothing", "ss", kinds.kInt, 2)
        number.setMin(0)
        number.setMax(50)

        cls.percent = number.create("displayPercent", "dp", kinds.kInt, 100)
        number.setMin(1)
        number.setMax(100)

        enum = om.MFnEnumAttribute()
        cls.shape = enum.create("particleShape", "ps", 0)
        for index, name in enumerate(PARTICLE_SHAPES):
            enum.addField(name, index)
        cls.display_as = enum.create("displayAs", "da", 0)
        for index, name in enumerate(REPRESENTATIONS):
            enum.addField(name, index)

        cls.out_mesh = typed.create("outMesh", "om", om.MFnData.kMesh)
        typed.writable = False
        typed.storable = False

        inputs = (
            cls.cache_file,
            cls.time,
            cls.start_frame,
            cls.cached_frames,
            cls.first,
            cls.count,
            cls.radius,
            cls.shape,
            cls.percent,
            cls.spacing,
            cls.detail,
            cls.smoothing,
            cls.display_as,
        )
        for attribute in inputs + (cls.out_mesh,):
            cls.addAttribute(attribute)
        for attribute in inputs:
            cls.attributeAffects(attribute, cls.out_mesh)

    def compute(self, plug, block):
        if plug != self.out_mesh:
            return

        output = om.MFnMeshData()
        data = output.create()
        path = block.inputValue(self.cache_file).asString()
        if path:
            time = block.inputValue(self.time).asTime().asUnits(om.MTime.uiUnit())
            frame = time - block.inputValue(self.start_frame).asInt()
            try:
                particles = self._read(path).sample(
                    frame, block.inputValue(self.cached_frames).asInt()
                )
            except (OSError, ValueError) as error:
                om.MGlobal.displayWarning("Cannot read fluid cache: {}".format(error))
            else:
                first = block.inputValue(self.first).asInt()
                count = block.inputValue(self.count).asInt()
                if count:
                    particles = particles[first : first + count]
                options = DisplayOptions(
                    spacing=block.inputValue(self.spacing).asFloat(),
                    radius=block.inputValue(self.radius).asFloat(),
                    shape=block.inputValue(self.shape).asShort(),
                    percent=block.inputValue(self.percent).asInt(),
                    surface_detail=block.inputValue(self.detail).asFloat(),
                    surface_smoothing=block.inputValue(self.smoothing).asInt(),
                )
                kind = block.inputValue(self.display_as).asShort()
                mesh = self._representations[kind].build(particles, options)
                self._fill(data, mesh)
        handle = block.outputValue(self.out_mesh)
        handle.setMObject(data)
        handle.setClean()

    def _read(self, path):
        if path != self._path:
            self._reader = CacheReader(path)
            self._path = path
        return self._reader

    def _fill(self, data, mesh_data):
        """Copy a mesh into Maya's own data types."""
        if not len(mesh_data.points):
            return
        key = mesh_data.topology_key
        if key is None or key != self._topology_key:
            count, corners = mesh_data.faces.shape
            self._topology = (
                om.MIntArray([corners] * count),
                om.MIntArray(mesh_data.faces.ravel().tolist()),
                om.MVectorArray(mesh_data.normals.tolist()),
                om.MIntArray(list(range(len(mesh_data.points)))),
            )
            self._topology_key = key
        counts, connects, normals, vertex_ids = self._topology
        points = om.MPointArray(mesh_data.points.tolist())
        mesh = om.MFnMesh()
        if mesh_data.tints is None:
            mesh.create(points, counts, connects, parent=data)
        else:
            # The tint becomes the U coordinate, so that a ramp texture can turn
            # it into a colour in any renderer. Ramps wrap around at 0 and 1.
            tints = np.clip(mesh_data.tints, 0.002, 0.998).tolist()
            along, across = om.MFloatArray(tints), om.MFloatArray([0.5] * len(tints))
            mesh.create(points, counts, connects, along, across, parent=data)
            mesh.assignUVs(counts, connects)
        mesh.setVertexNormals(normals, vertex_ids)


def initializePlugin(plugin):
    function_set = om.MFnPlugin(plugin, "Procedural Fluid Engine", "2.0")
    try:
        function_set.registerNode(
            FluidParticleCache.NAME,
            FluidParticleCache.ID,
            FluidParticleCache.creator,
            FluidParticleCache.initialize,
        )
    except RuntimeError:
        traceback.print_exc()
        raise


def uninitializePlugin(plugin):
    om.MFnPlugin(plugin).deregisterNode(FluidParticleCache.ID)
