"""The view cube at the top right of the 3D view, drawn as the mockups' SVG: a cube with its
front, left and top faces showing, each named in slanted capitals. It is a drawing, and
doesn't turn with the camera; pressing a face looks at the model from there (viewChosen
with "Front", "Left" or "Top"), and Enter on it, with the keyboard, gives the isometric
view ("3D").

Over VTK's window it is painted opaque like the cards, on the view's background where it
stands (overlays.Backdrop), the cube's faces over that.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath, QPolygonF, QTransform

from .chrome import _Button, text_width
from .look import device_width, unhinted
from .overlays import Backdrop

#: The cube's box, and where it stands: px from the view's top and right.
SIZE, TOP, RIGHT = 76, 8, 22
#: What it is called, for a screen reader, as the mockup's aria-label has it.
NAME = "View cube: front, left and top faces visible; select a face to orient the view"
#: The faces, in the mockup's order, which paints the front over the left and the top over
#: both: (view, the corners in the 76 px box, the look's colour of its fill).
FACES = (("Left", ((30.6, 67), (30.6, 33), (12.1, 17.5), (12.1, 51.5)), "cubeL"),
         ("Front", ((30.6, 67), (63.9, 58.5), (63.9, 24.5), (30.6, 33)), "cubeF"),
         ("Top", ((30.6, 33), (63.9, 24.5), (45.4, 9), (12.1, 17.5)), "cubeT"))
#: What each face says, in the mockup's slant: (view, text, size, the matrix a b c d e f that
#: puts it on its face, the baseline). The text is centred on x = 0.
LABELS = (("Front", "FRONT", 7.5, (0.979, -0.25, 0.0, 1.0, 47.2, 45.8), 2.8),
          ("Top", "TOP", 8.5, (0.979, -0.25, 0.542, 0.458, 38.0, 21.0), 2.8),
          ("Left", "LEFT", 7.0, (0.542, 0.458, 0.0, 1.0, 21.4, 42.2), 2.6))
#: The letters are spaced 0.06 em apart, and set at this many times their size, then drawn
#: smaller, which keeps Qt from setting a font of 7 or 8.5 px at a whole px.
SPACING, ZOOM = 0.06, 8
#: The boldest weight a look's UI font is bundled in where that isn't 700: Chrome sets a 700 in
#: the SemiBold, and Qt would thicken it again.
BOLD = {"IBM Plex Sans": 600}


class ViewCube(Backdrop, _Button):
    """The cube. ``viewChosen`` says which view a press chose; the face under the pointer
    is tinted in the look's soft accent."""

    viewChosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(SIZE, SIZE)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setMouseTracking(True)
        self.setAccessibleName(NAME)
        self.setAccessibleDescription("Press a face to look at it, or Enter for the "
                                      "isometric view")
        self.setToolTip("View cube: choose a face to look at it, Enter for the isometric view")
        self.hover = None  # the view of the face under the pointer
        self.clicked.connect(lambda: self.viewChosen.emit("3D"))

    def sizeHint(self):  # noqa: N802
        return QSize(SIZE, SIZE)

    @staticmethod
    def path(corners):
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(x, y) for x, y in corners]))
        path.closeSubpath()
        return path

    def face_at(self, point):
        """The view of the face at ``point`` (QPointF, in the cube's px), or None, which
        the cube's corners and the room round it are."""
        # Painted last is on top: the top face over the front over the left.
        for view, corners, _ in reversed(FACES):
            if self.path(corners).contains(point):
                return view
        return None

    def ring(self):
        box, _, color = super().ring()
        return box, (self.look.px("r"),) * 4, color

    # ---- the pointer ----------------------------------------------------------------------
    def _hover_at(self, point):
        view = self.face_at(point) if point is not None else None
        if view != self.hover:
            self.hover = view
            self.setCursor(Qt.CursorShape.PointingHandCursor if view else
                           Qt.CursorShape.ArrowCursor)
            self.update()

    def mouseMoveEvent(self, event):  # noqa: N802
        self._hover_at(event.position())

    def leaveEvent(self, event):  # noqa: N802
        self._hover_at(None)
        super().leaveEvent(event)

    def event(self, event):
        if event.type() == QEvent.Type.HoverLeave:
            self._hover_at(None)
        return super().event(event)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            view = self.face_at(event.position())
            if view is not None:
                self.viewChosen.emit(view)
        event.accept()  # a press is never the base's click, which gives the isometric view

    def mouseReleaseEvent(self, event):  # noqa: N802
        event.accept()

    # ---- painting -------------------------------------------------------------------------
    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self.backdrop_gradient())
        pen = painter.pen()
        pen.setColor(look.color("cubeEdge"))
        pen.setWidthF(device_width(painter, 1.0))
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        for view, corners, color in FACES:
            fill = look.color("accentSoft") if view == self.hover else look.color(color)
            painter.setBrush(fill)
            painter.drawPath(self.path(corners))
        painter.setPen(Qt.PenStyle.NoPen)
        for _, text, size, matrix, baseline in LABELS:
            self._paint_label(painter, text, size, matrix, baseline)

    def _paint_label(self, painter, text, size, matrix, baseline):
        """``text`` centred on x = 0 at ``baseline``, in bold muted capitals, put on its face
        by ``matrix`` (SVG's a b c d e f)."""
        look = self.look
        font = look.font(size * ZOOM, BOLD.get(look.theme.families("ui")[0], 700))
        font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, SPACING * size * ZOOM)
        font = unhinted(font)
        width = text_width(font, text)  # the spacing after the last letter counts, as in SVG
        painter.save()
        painter.setWorldTransform(QTransform(*matrix) * painter.worldTransform())
        painter.scale(1 / ZOOM, 1 / ZOOM)
        painter.setFont(font)
        painter.setPen(look.color("muted"))
        painter.drawText(QPointF(-width / 2, baseline * ZOOM), text)
        painter.restore()
