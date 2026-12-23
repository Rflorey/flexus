"""The bottom panel's Plot tab."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy

from .chrome import Themed


class PlotTab(Themed, QLabel):
    def __init__(self, parent=None):
        super().__init__("Select a member to plot the forces along it.", parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
