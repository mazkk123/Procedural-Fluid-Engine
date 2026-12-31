"""Places the panel in a host window. In Maya that is a dockable tab."""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Optional

from ..scene.base import SceneAdapter
from ..session import FluidSession
from .panel import FluidPanel
from .qt import QtWidgets, wrapInstance

TITLE = "Coffee Works"


class DockHost(ABC):
    """Shows a single instance of the panel somewhere."""

    # Shared by all hosts, and keeps the panel's Python side alive.
    panel: Optional[FluidPanel] = None

    def show(self) -> FluidPanel:
        """Reveal the panel, creating it if needed."""
        if not self._reveal():
            self._open()
        return DockHost.panel

    def _new_panel(self) -> FluidPanel:
        DockHost.panel = FluidPanel(FluidSession(self._make_scene()))
        return DockHost.panel

    @abstractmethod
    def _make_scene(self) -> SceneAdapter:
        """The scene that the panel will control."""

    @abstractmethod
    def _reveal(self) -> bool:
        """Bring an open panel to the front. Returns False if there is none."""

    @abstractmethod
    def _open(self) -> None:
        """Create the window and put a new panel in it."""


class MayaDock(DockHost):
    """A workspace control: it can float, dock or tab, and Maya remembers
    where it was the next time it starts."""

    CONTROL = "coffeeWorksWorkspaceControl"

    def _make_scene(self):
        from ..scene.maya_scene import MayaScene

        return MayaScene()

    def _reveal(self):
        from maya import cmds

        if not cmds.workspaceControl(self.CONTROL, query=True, exists=True):
            return False
        if DockHost.panel is None:
            # Left over from a panel that failed to load.
            cmds.deleteUI(self.CONTROL)
            return False
        cmds.workspaceControl(self.CONTROL, edit=True, visible=True)
        cmds.workspaceControl(self.CONTROL, edit=True, restore=True)
        return True

    def _open(self):
        from maya import cmds

        options = {}
        if cmds.workspaceControl("AttributeEditor", query=True, exists=True):
            options["tabToControl"] = ("AttributeEditor", -1)
        cmds.workspaceControl(
            self.CONTROL,
            label=TITLE,
            retain=False,
            initialWidth=400,
            minimumWidth=340,
            widthProperty="preferred",
            uiScript=self._restore_script(),
            **options
        )
        cmds.workspaceControl(self.CONTROL, edit=True, restore=True)

    def fill(self) -> None:
        """Put a new panel into the control. Called by Maya through uiScript."""
        from maya import OpenMayaUI

        pointer = OpenMayaUI.MQtUtil.findControl(self.CONTROL)
        control = wrapInstance(int(pointer), QtWidgets.QWidget)
        panel = self._new_panel()
        panel.widget.destroyed.connect(lambda *_: self._forget(panel))
        control.layout().addWidget(panel.widget)

    @staticmethod
    def _restore_script() -> str:
        """Python that Maya runs to fill the control, now and after a restart."""
        scripts = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        return (
            "import sys\n"
            "path = {!r}\n"
            "if path not in sys.path: sys.path.append(path)\n"
            "from fluid_engine.ui.dock import MayaDock\n"
            "MayaDock().fill()\n"
        ).format(os.path.abspath(scripts).replace("\\", "/"))

    @staticmethod
    def _forget(panel) -> None:
        """The user closed the tab, so the next ``show`` has to start afresh."""
        # Maya destroys tabs late, by which time a new panel may be open.
        if DockHost.panel is panel:
            DockHost.panel = None
