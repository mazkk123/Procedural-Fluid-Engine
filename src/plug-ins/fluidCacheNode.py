"""Maya plug-in: a node that turns a particle cache into one mesh.

Because the result comes from a node, the fluid is saved with the scene,
scrubs with the timeline, renders in any renderer and exports to Alembic.
"""
import os
import sys
import traceback

import maya.api.OpenMaya as om

try:
    import fluid_engine  # noqa: F401
except ImportError:
    # Maya does not define __file__ in plug-ins, but code objects know it.
    _here = os.path.dirname(os.path.abspath((lambda: 0).__code__.co_filename))
    sys.path.append(os.path.join(os.path.dirname(_here), "scripts"))

from fluid_engine.cache import CacheReader
from fluid_engine.shapes import PARTICLE_SHAPES
from fluid_engine.surface import Surface

SHAPES = list(PARTICLE_SHAPES.items())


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
        cls.radius = number.create("particleRadius", "pr", kinds.kFloat, 0.05)
        number.setMin(0.0)
        number.keyable = True

        enum = om.MFnEnumAttribute()
        cls.shape = enum.create("particleShape", "ps", 0)
        for index, (name, _) in enumerate(SHAPES):
            enum.addField(name, index)

        cls.smoothing = number.create("surfaceSmoothing", "ss", kinds.kFloat, 1.5)
        number.setMin(0.1)
        number.keyable = True
        cls.detail = number.create("surfaceDetail", "sd", kinds.kFloat, 1.0)
        number.setMin(0.1)

        cls.out_mesh = typed.create("outMesh", "om", om.MFnData.kMesh)
        typed.writable = False
        typed.storable = False

        inputs = (
            cls.cache_file,
            cls.time,
            cls.start_frame,
            cls.cached_frames,
            cls.radius,
            cls.shape,
            cls.smoothing,
            cls.detail,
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
                centres = self._read(path).sample(
                    frame, block.inputValue(self.cached_frames).asInt()
                )
            except (OSError, ValueError) as error:
                om.MGlobal.displayWarning("Cannot read fluid cache: {}".format(error))
            else:
                radius = block.inputValue(self.radius).asFloat()
                index = block.inputValue(self.shape).asShort()
                shape = SHAPES[index][1]
                if isinstance(shape, Surface):
                    smoothing = block.inputValue(self.smoothing).asFloat()
                    detail = block.inputValue(self.detail).asFloat()
                    surface = shape.mesh(centres, radius, smoothing, detail)
                    self._fill_surface(data, surface)
                else:
                    self._fill(data, centres, radius, index)
        handle = block.outputValue(self.out_mesh)
        handle.setMObject(data)
        handle.setClean()

    def _read(self, path):
        if path != self._path:
            self._reader = CacheReader(path)
            self._path = path
        return self._reader

    def _fill(self, data, centres, radius, shape_index):
        shape = SHAPES[shape_index][1]
        counts, connects, normals, vertex_ids = self._build_topology(
            shape_index, len(centres)
        )
        points = om.MPointArray(shape.points(centres, radius).tolist())
        mesh = om.MFnMesh()
        mesh.create(points, counts, connects, parent=data)
        # Outward normals make the few triangles shade like a sphere.
        mesh.setVertexNormals(normals, vertex_ids)

    @staticmethod
    def _fill_surface(data, surface):
        if not len(surface.quads):
            return
        mesh = om.MFnMesh()
        mesh.create(
            om.MPointArray(surface.points.tolist()),
            om.MIntArray([4] * len(surface.quads)),
            om.MIntArray(surface.quads.ravel().tolist()),
            parent=data,
        )
        mesh.setVertexNormals(
            om.MVectorArray(surface.normals.tolist()),
            om.MIntArray(list(range(len(surface.points)))),
        )

    def _build_topology(self, shape_index, count):
        """Everything about the mesh that stays the same from frame to frame."""
        key = (shape_index, count)
        if key != self._topology_key:
            shape = SHAPES[shape_index][1]
            triangles = shape.triangles(count)
            vertices = len(shape.vertices) * count
            self._topology = (
                om.MIntArray([3] * len(triangles)),
                om.MIntArray(triangles.ravel().tolist()),
                om.MVectorArray(shape.vertices.tolist() * count),
                om.MIntArray(list(range(vertices))),
            )
            self._topology_key = key
        return self._topology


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
