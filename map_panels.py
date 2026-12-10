"""Floating panels drawn over the map canvas (same behaviour as nodesqc):

- MovablePanel: a framed box with a title bar; drag the title to move it,
  drag the corner grip to resize it, x to close it. Used for LAYER ORDER.
- DraggableLegend: a QLabel showing a pixmap; drag anywhere to move it,
  double-click to send it back to its default corner, x to close it.

Both only report changes through callbacks; the main window decides what
to persist.
"""
from PyQt5.QtWidgets import (QFrame, QLabel, QToolButton, QVBoxLayout,
                             QHBoxLayout)
from PyQt5.QtCore import Qt, QPoint, QObject, QEvent


MARGIN = 5


def clamp_to_parent(widget, pos):
    """Keep `widget` fully inside its parent when moved to `pos`."""
    parent = widget.parentWidget()
    if parent is None:
        return pos
    max_x = max(MARGIN, parent.width() - widget.width() - MARGIN)
    max_y = max(MARGIN, parent.height() - widget.height() - MARGIN)
    return QPoint(max(MARGIN, min(pos.x(), max_x)),
                  max(MARGIN, min(pos.y(), max_y)))


class _CloseButtonPlacer(QObject):
    """Keeps the x button in the top-right corner of its owner."""
    def __init__(self, btn, parent):
        QObject.__init__(self, parent)
        self.btn = btn

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Resize, QEvent.Show):
            self.btn.move(max(obj.width() - self.btn.width() - 2, 0), 2)
            self.btn.raise_()
        return False


def add_close_button(widget, on_close, tip="Fechar"):
    btn = QToolButton(widget)
    btn.setText("×")
    btn.setToolTip(tip)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setFixedSize(18, 18)
    btn.setStyleSheet(
        "QToolButton { border: none; color: #444; background: rgba(255,255,255,170);"
        " border-radius: 9px; font-weight: bold; font-size: 13px; }"
        " QToolButton:hover { background: #c62828; color: white; }")
    btn.clicked.connect(lambda checked=False: on_close())
    placer = _CloseButtonPlacer(btn, widget)
    widget.installEventFilter(placer)
    widget._closePlacer = placer
    btn.show()
    return btn


class _ResizeGrip(QLabel):
    """Corner handle that resizes `target` (QSizeGrip would resize the
    whole main window instead)."""

    def __init__(self, target, on_resized, min_w=200, min_h=120):
        QLabel.__init__(self, "◢")
        self._target = target
        self._on_resized = on_resized
        self._min = (min_w, min_h)
        self._start = None
        self.setCursor(Qt.SizeFDiagCursor)
        self.setToolTip("Arraste para esticar (largura e altura)")
        self.setStyleSheet("QLabel { color: rgb(70,70,70); background: transparent;"
                           " font-size: 18px; padding: 0px 1px; border: none; }")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._start = (e.globalPos(), self._target.size())

    def mouseMoveEvent(self, e):
        if self._start is None:
            return
        p0, sz = self._start
        d = e.globalPos() - p0
        parent = self._target.parentWidget()
        max_w = parent.width() - self._target.x() - MARGIN if parent else 2000
        max_h = parent.height() - self._target.y() - MARGIN if parent else 2000
        w = max(self._min[0], min(sz.width() + d.x(), max(self._min[0], max_w)))
        h = max(self._min[1], min(sz.height() + d.y(), max(self._min[1], max_h)))
        self._target.resize(w, h)

    def mouseReleaseEvent(self, e):
        if self._start is not None:
            self._start = None
            self._on_resized(self._target.size())


class _DragTitle(QLabel):
    """Title bar of a MovablePanel: dragging it moves the whole panel."""

    def __init__(self, text, panel):
        QLabel.__init__(self, text)
        self._panel = panel
        self._offset = None
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Arraste para mover")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._offset = e.globalPos() - self._panel.pos()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._offset is not None:
            self._panel.move(clamp_to_parent(self._panel,
                                             e.globalPos() - self._offset))
            self._panel.raise_()

    def mouseReleaseEvent(self, e):
        if self._offset is not None:
            self._offset = None
            self.setCursor(Qt.OpenHandCursor)
            self._panel.on_moved(self._panel.pos())


class MovablePanel(QFrame):
    """Framed box over the canvas: title (drag to move), a content widget,
    a resize grip and a close button."""

    STYLE = ("QFrame#panel { background-color: rgb(220, 220, 220);"
             " border: 1px solid rgb(150, 150, 150); border-radius: 5px; }"
             " QLabel { color: rgb(40, 40, 40); background: transparent; }"
             " QListWidget { background-color: rgb(235, 235, 235); color: rgb(40, 40, 40);"
             " border: 1px solid rgb(180, 180, 180); border-radius: 3px; padding: 2px; }"
             " QListWidget::item { color: rgb(40, 40, 40); padding: 3px 5px; border-radius: 3px; }"
             " QListWidget::item:selected { background-color: rgb(190, 205, 220);"
             " color: rgb(20, 20, 20); }")

    def __init__(self, parent, title, content, on_moved, on_resized, on_close):
        QFrame.__init__(self, parent)
        self.setObjectName("panel")
        self.setStyleSheet(self.STYLE)
        self.on_moved = on_moved
        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 6, 7, 4)
        layout.setSpacing(3)
        self.title = _DragTitle(title, self)
        self.title.setStyleSheet("QLabel { font-weight: bold; padding: 0 2px 2px 2px; }")
        layout.addWidget(self.title)
        layout.addWidget(content, 1)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(_ResizeGrip(self, on_resized))
        layout.addLayout(row)
        add_close_button(self, on_close, "Fechar (reabrir em View)")


class DraggableLegend(QLabel):
    """Pixmap label over the canvas that can be dragged with the mouse."""

    def __init__(self, parent, on_moved, on_reset, on_close):
        QLabel.__init__(self, parent)
        self._on_moved = on_moved
        self._on_reset = on_reset
        self._drag = None
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Arraste para mover a legenda; duplo clique volta ao canto")
        add_close_button(self, on_close, "Fechar a legenda (reabrir em View > Legend)")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.pos()
            self.setCursor(Qt.ClosedHandCursor)
        e.accept()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(clamp_to_parent(self, self.mapToParent(e.pos() - self._drag)))
            self.raise_()
        e.accept()

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.setCursor(Qt.OpenHandCursor)
            self._on_moved(self.pos())
        e.accept()

    def mouseDoubleClickEvent(self, e):
        self._on_reset()
        e.accept()
