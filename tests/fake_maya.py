"""A small stand-in for the parts of Maya that the tool uses.

It checks that the code runs, connects the right things and cleans up. It
cannot prove that the real Maya accepts every argument.
"""
import sys
import types

import numpy as np


class FakeCmds(types.ModuleType):
    """Tracks nodes, attributes and connections."""

    def __init__(self, folder):
        super().__init__("maya.cmds")
        self.folder = str(folder)
        self.nodes, self.parents, self.attrs, self.links = {}, {}, {}, {}
        self.keys, self.meshes = {}, {}
        self.members, self.selected, self.calls = {}, [], []
        self.undo, self.chunks, self.time = True, 0, 0
        self.controls, self.plugins = {}, set()
        self.viewport, self.textured = "default", False
        self.playback = {"minTime": 1, "maxTime": 24}

    def _new(self, name, kind, parent=None):
        base, number = name, 0
        while name in self.nodes:
            number += 1
            name = base + str(number)
        self.nodes[name], self.parents[name] = kind, parent
        return name

    def _need(self, plug):
        if plug.split(".")[0] not in self.nodes:
            raise ValueError("No object matches name: " + plug)

    def objExists(self, name):
        return name in self.nodes

    def createNode(self, kind, name=None, parent=None, skipSelect=False):
        if kind == "fluidParticleCache" and not self.plugins:
            raise RuntimeError("Unknown object type: " + kind)
        return self._new(name, kind, parent)

    def shadingNode(self, kind, name, asShader=False, asLight=False,
                    asTexture=False, asUtility=False, skipSelect=False):  # fmt: skip
        if not asLight:
            return self._new(name, kind)
        assert kind in ("spotLight", "directionalLight")
        transform = self._new(name, "transform")
        self._new(name + "Shape", kind, transform)
        self.selected = [transform]
        return transform

    def nodeType(self, name):
        return self.nodes[name]

    def listRelatives(self, name, shapes, fullPath):
        return [n for n, p in self.parents.items() if p == name]

    def duplicate(self, source, name):
        self._need(source)
        return [self._new(name, "transform")]

    def getPanel(self, type):
        return ["modelPanel4"]

    def modelEditor(self, panel, edit, displayLights=None, **options):
        self.viewport = displayLights or self.viewport
        self.textured = options.get("displayTextures", self.textured)

    def getAttr(self, plug):
        self._need(plug)
        return self.attrs[plug]

    def group(self, empty, name, parent):
        return self._new(name, "transform", parent)

    def curve(self, degree, point):
        assert all(len(p) == 3 for p in point)
        self.selected = [self._new("curve", "nurbsCurve")]
        return self.selected[0]

    def parent(self, children, target):
        self._need(target)
        for child in [children] if isinstance(children, str) else children:
            self._need(child)
            self.parents[child] = target

    def delete(self, name):
        self._need(name)
        for child in [n for n, p in self.parents.items() if p == name]:
            self.delete(child)
        del self.nodes[name], self.parents[name]
        self.meshes.pop(name, None)
        for links in (self.links, self.attrs, self.keys):
            for plug in [p for p in links if p.split(".")[0] == name]:
                del links[plug]

    def setAttr(self, plug, *values, **_):
        self._need(plug)
        if plug in self.links:
            raise RuntimeError("The attribute is locked or connected: " + plug)
        self.attrs[plug] = values if len(values) > 1 else values[0]

    def setKeyframe(self, node, attribute, time, value, inTangentType,
                    outTangentType):  # fmt: skip
        self._need(node)
        self.keys.setdefault("{}.{}".format(node, attribute), {})[time] = value

    def polySoftEdge(self, name, angle, constructionHistory):
        assert name in self.meshes

    def connectAttr(self, source, target):
        if not source.startswith("time1."):
            self._need(source)
        self._need(target)
        self.links[target] = source

    def sets(self, *members, **options):
        if options.get("empty"):
            return self._new(options["name"], "shadingEngine")
        self.members[options["forceElement"]] = members
        return None

    def ls(self, *names, selection=False, assemblies=False, **_):
        if selection:
            return list(self.selected)
        return [n for n in names[0] if n in self.nodes and not self.parents[n]]

    def select(self, *names, clear=False):
        self.selected = [] if clear else list(names[0])

    def exactWorldBoundingBox(self, _):
        return [0, 0, 0, 2, 3, 2]

    def undoInfo(self, query=False, state=None, stateWithoutFlush=None, **chunk):
        if query:
            return self.undo
        if stateWithoutFlush is not None:
            self.undo = stateWithoutFlush
        self.chunks += bool(chunk.get("openChunk")) - bool(chunk.get("closeChunk"))
        return None

    def currentTime(self, frame):
        self.time = frame

    def playbackOptions(self, query=False, **options):
        if query:
            return self.playback[next(iter(options))]
        self.playback.update(options)
        return None

    def workspace(self, query, rootDirectory):
        return self.folder + "/"

    def file(self, path, **_):
        shape = self._new("model", "transform")
        return [shape, self._new("modelMaterial", "lambert", "materials")]

    def pluginInfo(self, name, query, loaded):
        return name in self.plugins

    def loadPlugin(self, path, quiet=False):
        self.plugins.add(path.split("/")[-1].replace(".py", ""))

    def workspaceControl(self, name, **options):
        if options.get("query"):
            return name in self.controls
        if options.get("edit"):
            self.calls.append(options)
            return None
        self.controls[name] = options
        exec(options["uiScript"], {})
        return name

    def deleteUI(self, name):
        del self.controls[name]


class MObject:
    pass


class MTypeId(int):
    pass


class _Attribute:
    def create(self, name, _short, *_):
        return "attribute:" + name

    def addField(self, *_):
        pass

    def setMin(self, *_):
        pass

    setMax = setMin


class MTime(float):
    @staticmethod
    def uiUnit():
        return "film"

    def asUnits(self, _unit):
        return float(self)


class MFnMesh:
    def create(self, points, counts, connects, u=None, v=None, parent=None):
        assert sum(counts) == len(connects) and max(connects) == len(points) - 1
        parent.counts = list(counts)
        parent.points = np.array(points)
        parent.u = None if u is None else np.array(u)
        assert u is None or len(u) == len(v) == len(points)
        if len(set(counts)) == 1:
            parent.triangles = np.array(connects).reshape(-1, counts[0])

    def assignUVs(self, counts, connects):
        assert sum(counts) == len(connects)

    def setVertexNormals(self, normals, vertex_ids):
        assert len(normals) == len(vertex_ids)
        np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1.0)


class MPxNode:
    @staticmethod
    def addAttribute(_):
        pass

    @staticmethod
    def attributeAffects(*_):
        pass


class _Value:
    def __init__(self, value):
        self.value = value

    def __getattr__(self, name):
        if name.startswith("as"):
            return lambda: self.value
        raise AttributeError(name)

    def setMObject(self, data):
        self.value = data

    def setClean(self):
        pass


class DataBlock:
    """Hands attribute values to ``compute`` and collects the result."""

    def __init__(self, **values):
        self.values = {"attribute:" + k: _Value(v) for k, v in values.items()}
        self.output = _Value(None)

    def inputValue(self, attribute):
        return self.values[attribute]

    def outputValue(self, _):
        return self.output


def install(monkeypatch, folder):
    """Make ``import maya`` give the fakes for the rest of a test."""
    cmds = FakeCmds(folder)
    api = types.ModuleType("maya.api.OpenMaya")
    api.MPxNode, api.MTypeId, api.MTime, api.MFnMesh = MPxNode, MTypeId, MTime, MFnMesh
    api.MFnTypedAttribute = api.MFnEnumAttribute = _Attribute
    api.MFnNumericAttribute = _Attribute
    api.MFnUnitAttribute = type("MFnUnitAttribute", (_Attribute,), {"kTime": 1})
    api.MFnData = types.SimpleNamespace(kString=1, kMesh=2)
    api.MFnNumericData = types.SimpleNamespace(kInt=1, kFloat=2)
    api.MFnMeshData = lambda: types.SimpleNamespace(create=MObject)
    api.MPointArray = api.MIntArray = api.MVectorArray = list
    api.MFloatArray = list
    api.MGlobal = types.SimpleNamespace(displayWarning=cmds.calls.append)

    class MSelectionList:
        def add(self, name):
            self.name = name

        def getDependNode(self, index):
            return cmds.meshes.setdefault(self.name, MObject())

    api.MSelectionList = MSelectionList
    maya, package = types.ModuleType("maya"), types.ModuleType("maya.api")
    maya.cmds, maya.api, package.OpenMaya = cmds, package, api
    modules = {
        "maya": maya, "maya.cmds": cmds,
        "maya.api": package, "maya.api.OpenMaya": api,
    }  # fmt: skip
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.delitem(sys.modules, "fluid_engine.scene.maya_scene", raising=False)
    return cmds
