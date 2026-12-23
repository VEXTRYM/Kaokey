from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontDatabase, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)


class _MouseIcon(QWidget):
    def __init__(self, button: Qt.MouseButton, name: str) -> None:
        super().__init__()
        self.button = button
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setFixedSize(20, 24)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        highlight = self.palette().highlight()
        painter.setPen(Qt.PenStyle.NoPen)
        if self.button == Qt.MouseButton.MiddleButton:
            painter.setBrush(highlight)
            painter.drawRoundedRect(QRectF(8, 3, 4, 8), 2, 2)
        else:
            painter.save()
            x = 2 if self.button == Qt.MouseButton.LeftButton else 10
            painter.setClipRect(x, 1, 8, 11)
            painter.setBrush(highlight)
            painter.drawRoundedRect(QRectF(2, 1, 16, 22), 8, 8)
            painter.restore()
        painter.setPen(QPen(self.palette().windowText(), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(2, 1, 16, 22), 8, 8)
        painter.drawLine(2, 12, 18, 12)
        if self.button != Qt.MouseButton.MiddleButton:
            painter.drawLine(10, 1, 10, 12)


def _keys(*parts: str) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(4)
    for part in parts:
        label = QLabel(part)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if part in {"←", "↑", "↓", "→"}:
            font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
            font.setBold(True)
            label.setFont(font)
            label.setMinimumWidth(28)
        if part not in {"+", "/"}:
            label.setStyleSheet(
                "background: palette(button); border: 1px solid palette(mid);"
                "border-bottom-width: 2px; border-radius: 4px; padding: 2px 6px;"
            )
        layout.addWidget(label)
    layout.addStretch()
    return layout


class BrowserHelpDialog(QDialog):
    def __init__(self, parent: QWidget, *, hotkey: str | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("How to use"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(16)
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(9)
        layout.addLayout(grid)

        for column, title in enumerate((self.tr("Action"), self.tr("Keyboard"), self.tr("Mouse"))):
            heading = QLabel(title)
            font = heading.font()
            font.setBold(True)
            heading.setFont(font)
            grid.addWidget(heading, 0, column)

        left = Qt.MouseButton.LeftButton
        right = Qt.MouseButton.RightButton
        wheel = Qt.MouseButton.MiddleButton
        if hotkey:
            modifier, separator, key = hotkey.partition("+")
            shortcut = _keys(modifier, "+", key) if separator and key else _keys(hotkey)
        else:
            shortcut = QLabel(self.tr("Unavailable"))

        rows = [
            (self.tr("Search"), QLabel(self.tr("Just type")), left, self.tr("Search field")),
            (self.tr("Navigate"), _keys("←", "↑", "↓", "→"), wheel, self.tr("Scroll")),
            (self.tr("First / last"), _keys("Home", "/", "End"), None, "—"),
            (self.tr("Switch sections"), _keys("Tab", "/", "Shift", "+", "Tab"), left, self.tr("Section")),
            (self.tr("Select"), _keys("Enter"), left, ""),
            (self.tr("Toggle favorite ★"), _keys("Shift", "+", "Enter"), right, ""),
            (self.tr("Open popup"), shortcut, None, "—"),
            (self.tr("Close popup"), _keys("Esc"), left, self.tr("Outside")),
        ]
        names = {left: self.tr("Left click"), right: self.tr("Right click"), wheel: self.tr("Mouse wheel")}
        for row, (action, keyboard, button, target) in enumerate(rows, start=1):
            grid.addWidget(QLabel(action), row, 0)
            if isinstance(keyboard, QHBoxLayout):
                grid.addLayout(keyboard, row, 1)
            else:
                grid.addWidget(keyboard, row, 1)
            mouse = QHBoxLayout()
            mouse.setSpacing(7)
            if button is not None:
                mouse.addWidget(_MouseIcon(button, names[button]))
            if target:
                mouse.addWidget(QLabel(target))
            mouse.addStretch()
            grid.addLayout(mouse, row, 2)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
