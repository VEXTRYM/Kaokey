from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent, QPainter, QPaintEvent, QPalette, QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from kaokey.core.models import Kaomoji
from kaokey.ui.styling.widget_styles import (
    style_edit_action_button,
    style_edit_row_layout,
    style_unicode_text,
)


class _EditCell(QLabel):
    """Keep long or multiline values accessible without expanding the row."""

    def __init__(self, value: str) -> None:
        super().__init__()
        self._value = value
        self._line = " ".join(value.splitlines())
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        )
        # A fallback glyph (including the ellipsis) can inflate QLabel's size
        # hint. Keep every row aligned with the two fixed-size action buttons.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setMinimumHeight(self.fontMetrics().height())
        self.setContentsMargins(0, 0, 6, 0)
        self.setAccessibleName(value)
        self.setText(self._line)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        text = self.fontMetrics().elidedText(
            self._line, Qt.TextElideMode.ElideRight, self.contentsRect().width()
        )
        self.setText(text)
        self.setToolTip(f"<pre>{escape(self._value)}</pre>" if text != self._value else "")


class EditRow(QWidget):
    edit_requested = Signal(object)
    delete_requested = Signal(object)

    def __init__(self, item: Kaomoji, *, show_names: bool) -> None:
        super().__init__()
        self.item = item
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        layout = QHBoxLayout(self)
        style_edit_row_layout(layout)

        text = _EditCell(f"\u2066{item['text']}\u2069")
        style_unicode_text(text, item["text"])
        name = _EditCell(item.get("name", ""))
        tags = _EditCell(", ".join(item.get("tags", [])))
        tags.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        layout.addWidget(text, 4)
        layout.addWidget(name, 3)
        name.setVisible(show_names)
        layout.addWidget(tags, 3 if show_names else 5)

        edit = QPushButton("✎")
        delete = QPushButton("×")
        for button, label in ((edit, self.tr("Edit kaomoji")), (delete, self.tr("Delete kaomoji"))):
            style_edit_action_button(button)
            button.setAccessibleName(label)
            button.setToolTip(label)
            layout.addWidget(button)
        edit.clicked.connect(self._edit)
        delete.clicked.connect(self._delete)

    def _edit(self) -> None:
        self.edit_requested.emit(self.item)

    def _delete(self) -> None:
        self.delete_requested.emit(self.item)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._edit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        if self.underMouse():
            highlight = self.palette().highlight().color()
            highlight.setAlpha(38)
            painter.fillRect(self.rect(), highlight)
        divider = self.palette().text().color()
        divider.setAlpha(22)
        painter.setPen(divider)
        painter.drawLine(self.rect().bottomLeft(), self.rect().bottomRight())
        painter.end()
