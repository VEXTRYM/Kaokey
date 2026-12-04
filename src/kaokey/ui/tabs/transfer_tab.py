from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget


class TransferTab(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.share_button = QPushButton()
        self.save_button = QPushButton()
        self.import_button = QPushButton()

        layout = QVBoxLayout(self)
        layout.addWidget(self.share_button)
        layout.addWidget(self.save_button)
        layout.addWidget(self.import_button)
        layout.addStretch()

    def retranslate_ui(self) -> None:
        self.share_button.setText(self.tr("Share on website"))
        self.save_button.setText(self.tr("Export JSON"))
        self.import_button.setText(self.tr("Import JSON"))
