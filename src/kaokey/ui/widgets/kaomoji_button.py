from PySide6.QtCore import (
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QMouseEvent,
)
from PySide6.QtWidgets import (
    QPushButton,
    QWidget,
)

from kaokey.core.models import Kaomoji


class KaomojiButton(QPushButton):
    right_clicked = Signal()

    def __init__(self, item: Kaomoji, parent: QWidget) -> None:
        super().__init__(parent)
        self.item = item

    def mousePressEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseReleaseEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()

            self.right_clicked.emit()

            return

        super().mouseReleaseEvent(event)
