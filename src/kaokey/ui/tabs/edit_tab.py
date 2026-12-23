from PySide6.QtCore import (
    QPoint,
    QTimer,
    Signal,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from kaokey.config.constants import MAX_MAIN_TAGS
from kaokey.core.kaomoji_search import searchable_kaomoji_text
from kaokey.core.models import Kaomoji
from kaokey.ui.styling.widget_styles import (
    style_compact_symbol_button,
    style_edit_list_layout,
    style_edit_list_scroll,
    style_kaomoji_search_input,
)
from kaokey.ui.widgets.edit_row import EditRow
from kaokey.ui.widgets.main_tags_editor import MainTagsEditor
from kaokey.ui.widgets.page_bar import PageBar


class EditTab(QWidget):

    edit_kaomoji_requested = Signal(object)

    delete_kaomoji_requested = Signal(object)

    add_main_tag_requested = Signal(str)

    remove_main_tag_requested = Signal(str)

    move_main_tag_requested = Signal(str, int)

    def __init__(
        self,
        main_tags: list[str],
        kaomoji: list[Kaomoji],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.main_tags = main_tags
        self.kaomoji = kaomoji
        self._edit_rows: list[tuple[QWidget, str]] = []
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(80)
        self.search_timer.timeout.connect(self.apply_search_filter)

        layout = QVBoxLayout(self)

        tag_bar = QHBoxLayout()
        self.main_tags_editor = MainTagsEditor(self.main_tags)
        self.main_tags_editor.setAccessibleName(self.tr("Main tags"))
        self.add_main_tag_button = QPushButton("+")
        style_compact_symbol_button(self.add_main_tag_button)
        self.add_main_tag_button.setAccessibleName(self.tr("Add main tag"))
        self.main_tag_menu = QMenu(self.add_main_tag_button)
        self.main_tag_menu.triggered.connect(
            lambda action: self.add_main_tag_requested.emit(action.data())
        )
        self.add_main_tag_button.clicked.connect(self.show_main_tag_menu)
        tag_bar.addWidget(self.main_tags_editor, 1)
        tag_bar.addWidget(self.add_main_tag_button)
        layout.addLayout(tag_bar)

        search_bar = QHBoxLayout()
        self.search_input = QLineEdit()
        style_kaomoji_search_input(self.search_input)
        self.search_input.setPlaceholderText(self.tr("Search kaomoji..."))
        self.pager = PageBar(compact=True)
        self.pager.changed.connect(self.fill_edit_list)
        search_bar.addWidget(self.search_input, 1)
        search_bar.addWidget(self.pager)
        layout.addLayout(search_bar)

        self.edit_list_widget = QWidget()
        self.edit_list_layout = QVBoxLayout(self.edit_list_widget)
        style_edit_list_layout(self.edit_list_layout)
        self.edit_scroll_area = QScrollArea()
        style_edit_list_scroll(self.edit_scroll_area)
        self.edit_scroll_area.setWidget(self.edit_list_widget)
        layout.addWidget(self.edit_scroll_area, 1)

        self.main_tags_editor.remove_requested.connect(
            self.remove_main_tag_requested.emit
        )
        self.main_tags_editor.move_requested.connect(
            self.move_main_tag_requested.emit
        )

        self.search_input.textChanged.connect(self.on_search_changed)

        # =========================
        # Initial UI
        # =========================

        self.refresh_main_tag_menu()
        self.fill_edit_list()

    # =============================
    # Public data
    # =============================

    def set_main_tags(
        self,
        main_tags: list[str],
    ) -> None:
        self.main_tags = main_tags

        self.main_tags_editor.set_tags(main_tags)
        self.refresh_main_tag_menu()

    def set_kaomoji(
        self,
        kaomoji: list[Kaomoji],
    ) -> None:
        self.kaomoji = kaomoji

        self.fill_edit_list(reset_scroll=False)
        self.refresh_main_tag_menu()

    def set_data(
        self,
        main_tags: list[str],
        kaomoji: list[Kaomoji],
    ) -> None:
        self.main_tags = main_tags
        self.kaomoji = kaomoji
        self.pager.page = 0
        self.main_tags_editor.set_tags(main_tags)
        self.fill_edit_list()
        self.refresh_main_tag_menu()

    # =============================
    # Tags
    # =============================

    def refresh_main_tag_menu(self) -> None:
        self.main_tag_menu.hide()
        self.main_tag_menu.clear()
        available = {tag for item in self.kaomoji for tag in item.get("tags", [])}
        available.difference_update(self.main_tags)
        self._available_tags = sorted(available, key=str.casefold)
        at_limit = len(self.main_tags) >= MAX_MAIN_TAGS
        self.add_main_tag_button.setEnabled(bool(available) and not at_limit)
        if at_limit:
            hint = self.tr("Maximum number of main tags reached")
        elif not available:
            hint = self.tr("No tags available")
        else:
            hint = self.tr("Add main tag")
        self.add_main_tag_button.setToolTip(hint)

    def show_main_tag_menu(self) -> None:
        if not self.main_tag_menu.actions():
            for tag in self._available_tags:
                action = self.main_tag_menu.addAction(tag.replace("&", "&&"))
                action.setData(tag)
        button = self.add_main_tag_button
        x = button.width() - self.main_tag_menu.sizeHint().width()
        self.main_tag_menu.popup(button.mapToGlobal(QPoint(x, button.height())))

    # =============================
    # Search
    # =============================

    def on_search_changed(
        self,
        _text: str,
    ) -> None:
        self.pager.page = 0
        self.search_timer.start()

    def apply_search_filter(self) -> None:
        if len(self.kaomoji) > self.pager.page_size:
            self.fill_edit_list()
            return
        self._filter_rows()

    def _filter_rows(self) -> None:
        query = self.search_input.text().strip().lower()

        for row_widget, searchable_text in self._edit_rows:
            matches = not query or query in searchable_text
            if row_widget.isHidden() == matches:
                row_widget.setVisible(matches)

    # =============================
    # Edit list
    # =============================

    def fill_edit_list(
        self,
        *,
        reset_scroll: bool = True,
    ) -> None:
        self.search_timer.stop()
        self._edit_rows.clear()

        while self.edit_list_layout.count():
            layout_item = self.edit_list_layout.takeAt(0)

            if layout_item is None:
                continue

            widget = layout_item.widget()

            if widget is not None:
                widget.hide()
                widget.deleteLater()

        items = self.kaomoji
        paged = len(items) > self.pager.page_size
        if paged:
            query = self.search_input.text().strip().lower()
            if query:
                items = [item for item in items if query in searchable_kaomoji_text(item)]
        start, stop = self.pager.bounds(len(items))
        page = items[start:stop]
        show_names = any(item.get("name") for item in page)
        for kaomoji in page:
            row_widget = EditRow(kaomoji, show_names=show_names)
            row_widget.edit_requested.connect(self.edit_kaomoji_requested.emit)
            row_widget.delete_requested.connect(self.delete_kaomoji_requested.emit)
            self.edit_list_layout.addWidget(row_widget)
            self._edit_rows.append(
                (row_widget, searchable_kaomoji_text(kaomoji))
            )

        if not paged:
            self._filter_rows()
        elif reset_scroll:
            self.edit_scroll_area.verticalScrollBar().setValue(0)
