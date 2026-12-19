import json
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
)

from kaokey.config.constants import (
    APPLICATION_NAME,
    DATA_FORMAT_VERSION,
    LIST_FILE_FILTER,
)
from kaokey.core.library import get_active_list
from kaokey.core.models import KaokeyData, Kaomoji, KaomojiList
from kaokey.persistence.list_io import (
    export_kaomoji_list,
    export_path,
    make_export_list,
)
from kaokey.platforms.share_protocol import ShareLink, valid_share_token
from kaokey.ui.styling.style_constants import POPUP_HEIGHT, POPUP_WIDTH
from kaokey.ui.styling.widget_styles import style_popup_layout
from kaokey.ui.tabs.kaomoji_tab import KaomojiTab
from kaokey.ui.tabs.lists_tab import ListsTab


class DesktopShareDialog(QDialog):
    def __init__(
        self, data: KaokeyData, link: ShareLink | None = None, *, website: str | None = None
    ) -> None:
        super().__init__(f=Qt.WindowType.Window)
        self.setWindowTitle(f"{APPLICATION_NAME} — Export")
        self.resize(POPUP_WIDTH, POPUP_HEIGHT)
        self.link = link
        self.origin = link.origin if link is not None else website
        self.network = QNetworkAccessManager(self)
        self.lists = {item["name"]: item for item in data["lists"]}
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        layout = QVBoxLayout(self)
        style_popup_layout(layout)
        layout.addWidget(self.tabs)

        active = get_active_list(data)
        self.kaomoji = KaomojiTab(active["main_tags"], active["kaomoji"])
        self.kaomoji.copy_requested.connect(self.confirm_kaomoji)
        self.tabs.addTab(self.kaomoji, "Kaomoji")

        self.lists_tab = ListsTab(
            list(self.lists), active["name"], share_mode=True, share_label="Export"
        )
        self.lists_tab.use_list_requested.connect(self.choose_collection)
        self.lists_tab.export_list_requested.connect(self.confirm_list)
        self.tabs.addTab(self.lists_tab, "Lists")

    def choose_collection(self, name: str) -> None:
        selected = self.lists[name]
        if name != self.lists_tab.active_name:
            self.kaomoji.set_data(selected["main_tags"], selected["kaomoji"])
            self.lists_tab.set_lists(list(self.lists), name)
        self.tabs.setCurrentWidget(self.kaomoji)

    def confirm_kaomoji(self, item: Kaomoji) -> None:
        if self.confirm(item["text"]):
            self.send({
                "kind": "kaomoji",
                "kaomoji": {key: item[key] for key in ("name", "text", "tags")},
            })

    def confirm_list(self, name: str) -> None:
        if self.confirm(name):
            self.send({"kind": "list", "library": {
                "format_version": DATA_FORMAT_VERSION,
                "active_list": name,
                "lists": [make_export_list(self.lists[name])],
            }})

    def confirm(self, value: str) -> bool:
        title = APPLICATION_NAME
        if self.origin is not None:
            title = f"{title} — {QUrl(self.origin).authority()}"
        box = QMessageBox(QMessageBox.Icon.Question, title, "", parent=self)
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(
            "<p>Do you want to export this?</p>"
            f'<p style="font-size: 19pt; white-space: pre-wrap">{escape(value)}</p>'
        )
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes).setText("Export")
        box.button(QMessageBox.StandardButton.No).setText("Cancel")
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    def send(self, draft: dict) -> None:
        if self.origin is None:
            self.save_json(draft)
            return

        endpoint = "/desktop-shares/selection" if self.link is not None else "/desktop-exports"
        request = QNetworkRequest(QUrl(self.origin + "/api/v1" + endpoint))
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        if self.link is not None:
            request.setRawHeader(b"X-Kaokey-Share", self.link.token.encode("ascii"))
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.ManualRedirectPolicy,
        )
        request.setTransferTimeout(15_000)
        self.tabs.setEnabled(False)
        reply = self.network.post(request, json.dumps(draft, ensure_ascii=False).encode("utf-8"))
        reply.finished.connect(lambda: self.finish(reply))

    def save_json(self, draft: dict) -> None:
        if draft["kind"] == "list":
            collection: KaomojiList = draft["library"]["lists"][0]
        else:
            item = draft["kaomoji"]
            name = item["name"].strip() or item["text"]
            collection = {"name": name, "main_tags": [], "kaomoji": [item]}
        file_path, _ = QFileDialog.getSaveFileName(
            self, f"Save {APPLICATION_NAME} JSON", "", LIST_FILE_FILTER
        )
        if not file_path:
            return

        try:
            target = export_path(file_path)
            # The native dialog checks only the exact filename it returns.
            if target != Path(file_path) and target.exists():
                answer = QMessageBox.question(
                    self, "Replace file?", f"Replace the existing file {target}?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
            export_kaomoji_list(str(target), collection)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, APPLICATION_NAME, str(error))
            return
        self.accept()

    def finish(self, reply: QNetworkReply) -> None:
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        response = bytes(reply.readAll().data())
        reply.deleteLater()
        if status == 204 and self.link is not None:
            self.accept()
            return

        self.tabs.setEnabled(True)
        if status == 201 and self.link is None and self.origin is not None:
            try:
                token = json.loads(response)["token"]
            except (ValueError, TypeError, KeyError):
                token = ""
            if isinstance(token, str) and valid_share_token(token):
                url = QUrl(self.origin + "/#/desktop-export/" + token)
                if QDesktopServices.openUrl(url):
                    self.accept()
                    return
            message = f"Could not open the {APPLICATION_NAME} website."
        elif status == 409:
            message = "This export link has expired or was already used. Open Share on the website again."
        elif status == 413:
            message = "The selected list is too large to upload."
        elif status == 422:
            message = "The selected item cannot be published on the website."
        else:
            message = "Could not send the selected item. Try again."
        QMessageBox.warning(self, APPLICATION_NAME, message)
