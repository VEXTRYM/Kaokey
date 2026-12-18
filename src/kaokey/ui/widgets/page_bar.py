"""Bound the number of live Qt widgets without limiting search or editing."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget


class PageBar(QWidget):
    changed = Signal()

    def __init__(self, page_size: int = 160) -> None:
        super().__init__()
        self.page_size = page_size
        self.page = 0
        self.pages = 1
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.previous = QPushButton(self.tr("Previous"))
        self.next_button = QPushButton(self.tr("Next"))
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for button in (self.previous, self.next_button):
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(self.previous)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.next_button)
        self.previous.clicked.connect(lambda: self.go(self.page - 1))
        self.next_button.clicked.connect(lambda: self.go(self.page + 1))
        self.hide()

    def bounds(self, total: int) -> tuple[int, int]:
        self.pages = max(1, (total + self.page_size - 1) // self.page_size)
        self.page = min(self.page, self.pages - 1)
        self.setVisible(self.pages > 1)
        self.previous.setEnabled(self.page > 0)
        self.next_button.setEnabled(self.page + 1 < self.pages)
        self.label.setText(f"{self.page + 1} / {self.pages}")
        start = self.page * self.page_size
        return start, start + self.page_size

    def go(self, page: int) -> bool:
        if not 0 <= page < self.pages or self.page == page:
            return False
        self.page = page
        self.changed.emit()
        return True
