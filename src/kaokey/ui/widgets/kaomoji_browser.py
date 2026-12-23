from html import escape

from PySide6.QtCore import (
    QEvent,
    QObject,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QKeyEvent,
    QResizeEvent,
    QShowEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from kaokey.core.kaomoji_search import searchable_kaomoji_text
from kaokey.core.models import Kaomoji
from kaokey.ui.layout.responsive_layout import (
    columns_for_width,
)
from kaokey.ui.styling.style_constants import (
    GRID_DEFAULT_COLUMNS,
    GRID_SPACING,
    KAOMOJI_GRID_MIN_COLUMN_WIDTH,
    TOOLTIP_DURATION,
)
from kaokey.ui.styling.widget_styles import (
    style_kaomoji_button,
    style_kaomoji_filters_layout,
    style_kaomoji_grid,
    style_kaomoji_grid_scroll,
    style_kaomoji_main_tag_button,
    style_kaomoji_main_tags_layout,
    style_kaomoji_main_tags_scroll,
    style_kaomoji_search_input,
)
from kaokey.ui.widgets.kaomoji_button import (
    KaomojiButton,
)
from kaokey.ui.widgets.page_bar import PageBar

KAOMOJI_REFRESH_DELAY_MS = 80


class KaomojiBrowser(QWidget):
    copy_requested = Signal(object)
    favorite_toggle_requested = Signal(object)

    # MainWindow uses this signal to stop
    # rotating help hints.
    interaction_started = Signal()

    def __init__(
        self,
        main_tags: list[str],
        kaomoji: list[Kaomoji],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.main_tags = main_tags
        self.kaomoji = kaomoji
        self._searchable_text_by_id = {
            id(item): searchable_kaomoji_text(item) for item in kaomoji
        }

        self.selected_main_tag: str | None = None

        # =========================
        # Keyboard navigation
        # =========================

        self.main_tag_buttons: list[QPushButton] = []

        self.kaomoji_buttons: list[KaomojiButton] = []

        self.kaomoji_sections: list[tuple[QLabel, list[KaomojiButton]]] = []

        self.main_tag_section_labels: dict[str, QLabel] = {}

        self.kaomoji_rows: list[list[KaomojiButton]] = []

        self.kaomoji_button_cache: dict[tuple[int, bool], KaomojiButton] = {}
        self._button_favorite_state: dict[tuple[int, bool], bool] = {}

        self.all_button: QPushButton | None = None

        self.refresh_timer = QTimer(self)

        self.refresh_timer.setSingleShot(True)

        self.refresh_timer.timeout.connect(self.apply_filters)

        self.grid_columns = GRID_DEFAULT_COLUMNS

        # =========================
        # Main layout
        # =========================

        layout = QVBoxLayout(self)

        # =========================
        # Search
        # =========================

        self.search_input = QLineEdit()

        style_kaomoji_search_input(self.search_input)

        layout.addWidget(self.search_input)

        # =========================
        # Filters
        # =========================

        filters_layout = QHBoxLayout()

        style_kaomoji_filters_layout(filters_layout)

        # =========================
        # Main tags
        # =========================

        self.main_tags_scroll_area = QScrollArea()

        style_kaomoji_main_tags_scroll(self.main_tags_scroll_area)

        filters_layout.addWidget(
            self.main_tags_scroll_area,
            1,
        )

        layout.addLayout(filters_layout)

        self.main_tag_group = QButtonGroup(self)

        self.main_tag_group.setExclusive(True)

        # =========================
        # Kaomoji grid
        # =========================

        self.grid_widget = QWidget()

        self.kaomoji_grid = QGridLayout(self.grid_widget)

        style_kaomoji_grid(self.kaomoji_grid)

        for column in range(self.grid_columns):
            self.kaomoji_grid.setColumnStretch(
                column,
                1,
            )

        self.scroll_area = QScrollArea()

        style_kaomoji_grid_scroll(self.scroll_area)

        self.scroll_area.setWidget(self.grid_widget)
        self.scroll_area.verticalScrollBar().rangeChanged.connect(self._reveal_selection)

        layout.addWidget(self.scroll_area)
        self.pager = PageBar(page_size=360)
        layout.addWidget(self.pager)
        self.pager.changed.connect(self._show_page)
        self._tag_positions: dict[str, tuple[int, int]] = {}

        # =========================
        # Signals
        # =========================

        self.search_input.textChanged.connect(self.on_search_changed)

        # =========================
        # Initial content
        # =========================

        self.fill_main_tag_bar()
        self.apply_filters()

        # =========================
        # Global event filter
        # =========================
        #
        # We need to catch text input even
        # while one of the buttons has focus.
        #
        # The filter ignores events that do
        # not belong to this tab.

        app = QApplication.instance()

        if app is not None:
            app.installEventFilter(self)

        self.retranslate_ui()
        self.search_input.setFocus()

    # =============================
    # Responsive grid
    # =============================

    def resizeEvent(
        self,
        event: QResizeEvent,
    ) -> None:
        super().resizeEvent(event)

        self.update_grid_columns()

    def showEvent(
        self,
        event: QShowEvent,
    ) -> None:
        super().showEvent(event)

        # A hidden QScrollArea can report a placeholder viewport width
        # unrelated to the window that will actually contain it.
        # Wait until the browser is visible and Qt has completed the layout.
        QTimer.singleShot(
            0,
            self.update_grid_columns,
        )

    def update_grid_columns(
        self,
    ) -> None:
        if not self.isVisible():
            return

        viewport_width = self.scroll_area.viewport().width()

        if viewport_width <= 0:
            return

        columns = columns_for_width(
            viewport_width,
            KAOMOJI_GRID_MIN_COLUMN_WIDTH,
            GRID_SPACING,
        )

        if columns == self.grid_columns:
            return

        previous_columns = self.grid_columns
        self.grid_columns = columns

        for column in range(
            max(
                previous_columns,
                self.grid_columns,
            )
        ):
            self.kaomoji_grid.setColumnStretch(
                column,
                0,
            )

        for column in range(self.grid_columns):
            self.kaomoji_grid.setColumnStretch(
                column,
                1,
            )

        self.relayout_kaomoji_sections()

    def relayout_kaomoji_sections(
        self,
    ) -> None:
        # Remove current positions without
        # destroying widgets.
        for (
            label,
            buttons,
        ) in self.kaomoji_sections:
            self.kaomoji_grid.removeWidget(label)

            for button in buttons:
                self.kaomoji_grid.removeWidget(button)

        self.kaomoji_rows = []

        layout_row = 0

        for (
            label,
            buttons,
        ) in self.kaomoji_sections:
            # =========================
            # Section title
            # =========================

            self.kaomoji_grid.addWidget(
                label,
                layout_row,
                0,
                1,
                self.grid_columns,
            )

            layout_row += 1

            # =========================
            # Kaomoji rows
            # =========================

            for start in range(
                0,
                len(buttons),
                self.grid_columns,
            ):
                row_buttons = buttons[start : start + self.grid_columns]

                for (
                    column,
                    button,
                ) in enumerate(row_buttons):
                    self.kaomoji_grid.addWidget(
                        button,
                        layout_row,
                        column,
                    )

                self.kaomoji_rows.append(row_buttons)

                layout_row += 1

        self.kaomoji_grid.invalidate()
        self.kaomoji_grid.activate()

        self.grid_widget.updateGeometry()
        self.grid_widget.update()

        self.scroll_area.viewport().update()

    # =============================
    # Translation
    # =============================

    def retranslate_ui(
        self,
    ) -> None:
        self.search_input.setPlaceholderText(self.tr("Search kaomoji..."))

        if self.all_button is not None:
            self.all_button.setText(self.tr("All"))

    def changeEvent(
        self,
        event: QEvent,
    ) -> None:
        super().changeEvent(event)

        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()

    # =============================
    # Event filter
    # =============================

    def eventFilter(
        self,
        watched: QObject,
        event: QEvent,
    ) -> bool:
        # Keyboard navigation belongs to
        # whichever KaomojiBrowser is in
        # the currently active window.
        #
        # This matters later when the main
        # window and popup both contain a
        # browser at the same time.

        if not self.isVisible() or not self.window().isActiveWindow():
            return super().eventFilter(
                watched,
                event,
            )

        # =========================
        # Keyboard
        # =========================
        #
        # The event may belong to QTabBar,
        # QMainWindow, or another widget in
        # the active window. We intentionally
        # do not require watched to be a child
        # of this browser. That makes
        # "type to search" reliable.

        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and self.handle_key_press(event)
        ):
            return True

        # =========================
        # Mouse
        # =========================
        #
        # Mouse interaction counts only when
        # the click actually happened inside
        # this browser.

        if not isinstance(
            watched,
            QWidget,
        ):
            return super().eventFilter(
                watched,
                event,
            )

        belongs_to_browser = watched is self or self.isAncestorOf(watched)

        # =============================
        # Main tags wheel scrolling
        # =============================
        #
        # The horizontal scrollbar itself is
        # hidden, but the scroll area can still
        # be moved programmatically.
        belongs_to_main_tags = (
            watched is self.main_tags_scroll_area
            or self.main_tags_scroll_area.isAncestorOf(watched)
        )

        if (
            belongs_to_main_tags
            and event.type() == QEvent.Type.Wheel
            and isinstance(
                event,
                QWheelEvent,
            )
        ):
            scroll_bar = self.main_tags_scroll_area.horizontalScrollBar()

            # Touchpads can provide pixel-precise
            # scrolling.
            pixel_delta = event.pixelDelta()

            if not pixel_delta.isNull():
                if pixel_delta.x() != 0:
                    delta = pixel_delta.x()
                else:
                    delta = pixel_delta.y()

                scroll_bar.setValue(scroll_bar.value() - delta)

                event.accept()
                return True

            # Ordinary mouse wheels usually
            # provide angleDelta().
            angle_delta = event.angleDelta()

            if angle_delta.x() != 0:
                delta = angle_delta.x()
            else:
                delta = angle_delta.y()

            if delta != 0:
                steps = delta / 120

                scroll_bar.setValue(
                    scroll_bar.value() - int(steps * scroll_bar.singleStep() * 3)
                )

                event.accept()
                return True

        if belongs_to_browser and event.type() == QEvent.Type.MouseButtonPress:
            self.interaction_started.emit()

        return super().eventFilter(
            watched,
            event,
        )

    # =============================
    # Keyboard input
    # =============================

    def handle_key_press(
        self,
        event: QKeyEvent,
    ) -> bool:
        key = event.key()
        if key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            if event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
                return False
            if self.search_input.hasFocus() and self.search_input.text():
                return False
            self.interaction_started.emit()
            if self.refresh_timer.isActive():
                self.apply_filters()
            last = key == Qt.Key.Key_End
            self.pager.go(self.pager.pages - 1 if last else 0)
            self.focus_kaomoji(len(self.kaomoji_buttons) - 1 if last else 0)
            return True

        if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown) and self.pager.pages > 1:
            if self.refresh_timer.isActive():
                self.apply_filters()
            direction = 1 if key == Qt.Key.Key_PageDown else -1
            if self.pager.go(self.pager.page + direction):
                self.focus_kaomoji(0)
            return True

        # Keyboard selection must use the current query even when the
        # debounced visual refresh has not run yet.
        if self.refresh_timer.isActive() and key in {
            Qt.Key.Key_Tab,
            Qt.Key.Key_Backtab,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
        }:
            self.apply_filters()

        # =========================
        # Tab / Shift+Tab
        # =========================

        if key == Qt.Key.Key_Tab:
            self.interaction_started.emit()

            reverse = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

            self.focus_adjacent_section(reverse=reverse)

            return True

        if key == Qt.Key.Key_Backtab:
            self.interaction_started.emit()

            self.focus_adjacent_section(reverse=True)

            return True

        # =========================
        # Enter
        # =========================

        if key in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
        ):
            self.interaction_started.emit()

            modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            if modifiers == Qt.KeyboardModifier.ShiftModifier:
                button = QApplication.focusWidget()
                if (
                    not event.isAutoRepeat()
                    and isinstance(button, KaomojiButton)
                    and button in self.kaomoji_buttons
                ):
                    self.favorite_toggle_requested.emit(button.item)
            else:
                self.activate_current_item()

            return True

        # =========================
        # Arrows
        # =========================

        if key in (
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
        ):
            section = self.get_current_section()

            # =========================
            # Search
            # =========================

            if section == "search":
                if key == Qt.Key.Key_Up:
                    return True

                if key == Qt.Key.Key_Down or (
                    key == Qt.Key.Key_Right
                    and event.modifiers() == Qt.KeyboardModifier.NoModifier
                    and not self.search_input.text()
                ):
                    self.interaction_started.emit()

                    self.focus_section("tags")

                    return True

                # Leave cursor movement and selection to the search field.
                return False

            # =========================
            # Main tags
            # =========================

            if section == "tags":
                if key == Qt.Key.Key_Left:
                    self.interaction_started.emit()

                    self.move_main_tag(-1)

                    return True

                if key == Qt.Key.Key_Right:
                    self.interaction_started.emit()

                    self.move_main_tag(1)

                    return True

                if key == Qt.Key.Key_Up:
                    self.interaction_started.emit()

                    self.focus_adjacent_section(reverse=True)

                    return True

                if key == Qt.Key.Key_Down:
                    self.interaction_started.emit()

                    self.focus_adjacent_section(reverse=False)

                    return True

            # =========================
            # Kaomoji
            # =========================

            if section == "kaomoji":
                self.interaction_started.emit()

                self.move_kaomoji(key)

                return True

            return False

        # =========================
        # Type to search
        # =========================

        modifiers = event.modifiers()

        blocked_modifiers = (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        )

        if modifiers & blocked_modifiers:
            return False

        text = event.text()

        if text and text.isprintable():
            self.interaction_started.emit()

            # If Search already has focus,
            # let QLineEdit process the
            # original event normally.

            if self.search_input.hasFocus():
                return False

            # Otherwise move to Search and
            # insert THIS first character,
            # so it is not lost.

            self.search_input.setFocus()

            self.search_input.insert(text)

            return True

        return False

    # =============================
    # Sections
    # =============================

    def get_current_section(
        self,
    ) -> str | None:
        focus_widget = QApplication.focusWidget()

        if focus_widget is self.search_input:
            return "search"

        if focus_widget in self.main_tag_buttons:
            return "tags"

        if focus_widget in self.kaomoji_buttons:
            return "kaomoji"

        return None

    def get_available_sections(
        self,
    ) -> list[str]:
        sections = [
            "search",
        ]

        if self.main_tag_buttons:
            sections.append("tags")

        if self.kaomoji_buttons:
            sections.append("kaomoji")

        return sections

    def focus_adjacent_section(
        self,
        reverse: bool,
    ) -> None:
        sections = self.get_available_sections()

        current = self.get_current_section()

        if current not in sections:
            if reverse:
                self.focus_section(sections[-1])

            else:
                self.focus_section(sections[0])

            return

        index = sections.index(current)

        if reverse:
            index = (index - 1) % len(sections)

        else:
            index = (index + 1) % len(sections)

        self.focus_section(sections[index])

    def focus_section(
        self,
        section: str,
    ) -> None:
        if section == "search":
            self.search_input.setFocus()
            return

        if section == "tags":
            self.focus_main_tag(0)

            return

        if section == "kaomoji":
            self.focus_first_visible_kaomoji()

    # =============================
    # Main tag keyboard navigation
    # =============================

    def focus_main_tag(
        self,
        index: int,
    ) -> None:
        if not self.main_tag_buttons:
            return

        index = max(
            0,
            min(
                index,
                len(self.main_tag_buttons) - 1,
            ),
        )

        button = self.main_tag_buttons[index]

        button.setFocus()

        self.main_tags_scroll_area.ensureWidgetVisible(button)

    def move_main_tag(
        self,
        direction: int,
    ) -> None:
        if not self.main_tag_buttons:
            return

        focus_widget = QApplication.focusWidget()

        if (
            isinstance(
                focus_widget,
                QPushButton,
            )
            and focus_widget in self.main_tag_buttons
        ):
            index = self.main_tag_buttons.index(focus_widget)

        else:
            index = 0

        index += direction
        while 0 <= index < len(self.main_tag_buttons):
            if self.main_tag_buttons[index].isEnabled():
                self.focus_main_tag(index)
                return
            index += direction

    # =============================
    # Kaomoji keyboard navigation
    # =============================

    def focus_first_visible_kaomoji(
        self,
    ) -> None:
        if not self.kaomoji_buttons:
            return

        scrollbar = self.scroll_area.verticalScrollBar()
        visible_top = scrollbar.value()
        viewport_height = self.scroll_area.viewport().height()
        # If only a section heading is visible, use the next row.
        button = next(
            (item for item in self.kaomoji_buttons if item.y() + item.height() > visible_top),
            self.kaomoji_buttons[-1],
        )
        button.setFocus()

        # Keep the existing position when possible, without Qt's extra scroll margins.
        top = button.y()
        bottom = top + button.height()
        if top < visible_top:
            scrollbar.setValue(top)
        elif bottom > visible_top + viewport_height:
            scrollbar.setValue(min(top, bottom - viewport_height))

    def focus_kaomoji(
        self,
        index: int,
    ) -> None:
        if not self.kaomoji_buttons:
            return

        index = max(
            0,
            min(
                index,
                len(self.kaomoji_buttons) - 1,
            ),
        )

        button = self.kaomoji_buttons[index]

        button.setFocus()
        self._reveal_selection()

    def _reveal_selection(self) -> None:
        # A rebuilt page can change the scrollbar range on the next Qt layout pass.
        button = QApplication.focusWidget()
        if not isinstance(button, KaomojiButton) or button not in self.kaomoji_buttons:
            return
        scrollbar = self.scroll_area.verticalScrollBar()
        if button is self.kaomoji_buttons[0]:
            scrollbar.setValue(scrollbar.minimum())
        elif button is self.kaomoji_buttons[-1]:
            scrollbar.setValue(scrollbar.maximum())
        else:
            self.scroll_area.ensureWidgetVisible(button)

    def move_kaomoji(
        self,
        key: int,
    ) -> None:
        if not self.kaomoji_rows:
            return

        focus_widget = QApplication.focusWidget()

        if not isinstance(
            focus_widget,
            KaomojiButton,
        ):
            self.focus_kaomoji(0)
            return

        current_row = -1
        current_column = -1

        # =============================
        # Current visual position
        # =============================

        for (
            row_index,
            row_buttons,
        ) in enumerate(self.kaomoji_rows):
            if focus_widget not in row_buttons:
                continue

            current_row = row_index

            current_column = row_buttons.index(focus_widget)

            break

        if current_row < 0:
            self.focus_kaomoji(0)
            return

        row_buttons = self.kaomoji_rows[current_row]

        # =============================
        # Left
        # =============================

        if key == Qt.Key.Key_Left:
            if current_column > 0:
                button = row_buttons[current_column - 1]

                button.setFocus()

                self.scroll_area.ensureWidgetVisible(button)

            return

        # =============================
        # Right
        # =============================

        if key == Qt.Key.Key_Right:
            if current_column + 1 < len(row_buttons):
                button = row_buttons[current_column + 1]

                button.setFocus()

                self.scroll_area.ensureWidgetVisible(button)

            return

        # =============================
        # Up
        # =============================

        if key == Qt.Key.Key_Up:
            if current_row == 0:
                if self.pager.go(self.pager.page - 1):
                    self.focus_kaomoji(len(self.kaomoji_buttons) - 1)
                else:
                    self.focus_section("tags")
                return

            target_row = self.kaomoji_rows[current_row - 1]

            target_column = min(
                current_column,
                len(target_row) - 1,
            )

            button = target_row[target_column]

            button.setFocus()

            self.scroll_area.ensureWidgetVisible(button)

            return

        # =============================
        # Down
        # =============================

        if key == Qt.Key.Key_Down:
            if current_row + 1 >= len(self.kaomoji_rows):
                if self.pager.go(self.pager.page + 1):
                    self.focus_kaomoji(0)
                return

            target_row = self.kaomoji_rows[current_row + 1]

            target_column = min(
                current_column,
                len(target_row) - 1,
            )

            button = target_row[target_column]

            button.setFocus()

            self.scroll_area.ensureWidgetVisible(button)

    # =============================
    # Enter
    # =============================

    def activate_current_item(
        self,
    ) -> None:
        section = self.get_current_section()

        if section == "search":
            if self.kaomoji_buttons:
                self.focus_kaomoji(0)

            return

        focus_widget = QApplication.focusWidget()

        if section == "tags":
            if (
                isinstance(
                    focus_widget,
                    QPushButton,
                )
                and focus_widget in self.main_tag_buttons
            ):
                focus_widget.click()

            return

        if (
            section == "kaomoji"
            and isinstance(focus_widget, KaomojiButton)
            and focus_widget in self.kaomoji_buttons
        ):
            focus_widget.click()

    # =============================
    # Data setters
    # =============================

    def set_main_tags(
        self,
        main_tags: list[str],
    ) -> None:
        self.main_tags = main_tags

        if self.selected_main_tag not in self.main_tags:
            self.selected_main_tag = None

        self.fill_main_tag_bar()
        self.apply_filters()

    def set_kaomoji(
        self,
        kaomoji: list[Kaomoji],
    ) -> None:
        self.kaomoji = kaomoji
        self._searchable_text_by_id = {
            id(item): searchable_kaomoji_text(item) for item in kaomoji
        }

        self.apply_filters()

    def set_data(
        self,
        main_tags: list[str],
        kaomoji: list[Kaomoji],
    ) -> None:
        self.pager.page = 0
        self.main_tags = main_tags
        self.kaomoji = kaomoji
        self._searchable_text_by_id = {
            id(item): searchable_kaomoji_text(item) for item in kaomoji
        }

        if self.selected_main_tag not in main_tags:
            self.selected_main_tag = None

        self.fill_main_tag_bar()
        self.apply_filters()

    def refresh(
        self,
    ) -> None:
        self.request_refresh()

    # =============================
    # Main tags
    # =============================

    def fill_main_tag_bar(
        self,
    ) -> None:
        for button in self.main_tag_group.buttons():
            self.main_tag_group.removeButton(button)

        old_widget = self.main_tags_scroll_area.takeWidget()

        if old_widget is not None:
            old_widget.deleteLater()

        self.main_tag_buttons = []

        self.main_tags_widget = QWidget()

        self.main_tags_layout = QHBoxLayout(self.main_tags_widget)

        style_kaomoji_main_tags_layout(self.main_tags_layout)

        # =========================
        # All
        # =========================

        all_button = QPushButton()

        self.all_button = all_button

        style_kaomoji_main_tag_button(all_button)

        all_button.setText(self.tr("All"))

        all_button.setCheckable(True)

        self.main_tag_group.addButton(all_button)

        self.main_tag_buttons.append(all_button)

        if self.selected_main_tag is None:
            all_button.setChecked(True)

        all_button.clicked.connect(lambda checked=False: self.select_main_tag(None))

        self.main_tags_layout.addWidget(all_button)

        # =========================
        # Tags
        # =========================

        for tag in self.main_tags:
            button = QPushButton(tag.replace("&", "&&"))

            style_kaomoji_main_tag_button(button)

            button.setCheckable(True)

            self.main_tag_group.addButton(button)

            self.main_tag_buttons.append(button)

            if tag == self.selected_main_tag:
                button.setChecked(True)

            button.clicked.connect(
                lambda checked=False, item=tag: self.select_main_tag(item)
            )

            self.main_tags_layout.addWidget(button)

        self.main_tags_widget.adjustSize()

        self.main_tags_scroll_area.setWidget(self.main_tags_widget)

    def select_main_tag(
        self,
        tag: str | None,
    ) -> None:
        # Clicking the currently selected main tag
        # returns navigation to All.
        if tag is not None and tag == self.selected_main_tag:
            self.selected_main_tag = None

            if self.all_button is not None:
                self.all_button.setChecked(True)

            self.scroll_to_main_tag(None)
            return

        self.selected_main_tag = tag

        if tag is None and self.all_button is not None:
            self.all_button.setChecked(True)

        self.scroll_to_main_tag(tag)

    def scroll_to_main_tag(
        self,
        tag: str | None,
    ) -> None:
        scrollbar = self.scroll_area.verticalScrollBar()

        if self.refresh_timer.isActive():
            self.apply_filters()
        if tag is None:
            self.pager.go(0)
            scrollbar.setValue(scrollbar.minimum())
            return

        position = self._tag_positions.get(tag)
        if position is None:
            return
        offset, item_id = position
        self.pager.go(offset // self.pager.page_size)
        label = self.main_tag_section_labels.get(tag)
        if label is not None:
            scrollbar.setValue(label.y())
        else:
            # A secondary tag and a search result have no section heading.
            button = self.kaomoji_button_cache.get((item_id, False))
            if button is not None:
                scrollbar.setValue(button.y())
                self.scroll_area.ensureWidgetVisible(button)

    def _show_page(self) -> None:
        self.apply_filters()
        self.scroll_area.verticalScrollBar().setValue(0)

    # =============================
    # Filters
    # =============================

    def on_search_changed(
        self,
        _text: str,
    ) -> None:
        self.pager.page = 0
        self.request_refresh()

    def request_refresh(self) -> None:
        self.refresh_timer.start(KAOMOJI_REFRESH_DELAY_MS)

    def _toggled_item_offset(
        self, sections: list[tuple[str, str | None, list[Kaomoji]]],
    ) -> int | None:
        button = QApplication.focusWidget()
        if not isinstance(button, KaomojiButton) or button not in self.kaomoji_buttons:
            return None

        item = button.item
        was_in_favorites = self.kaomoji_button_cache.get((id(item), True)) is button
        if self._button_favorite_state.get((id(item), was_in_favorites)) == item.get("favorite", False):
            return None

        # A favorite adds a second button before the regular entries. Follow
        # the original item even if that moves it across a page boundary.
        offset = 0
        for kind, _, entries in sections:
            if kind != "favorites":
                for index, entry in enumerate(entries, offset):
                    if entry is item:
                        return index
            offset += len(entries)
        return None

    def apply_filters(
        self,
    ) -> None:
        self.refresh_timer.stop()
        search_text = self.search_input.text().strip().lower()

        filtered_kaomoji = (
            [
                item
                for item in self.kaomoji
                if search_text in self._searchable_text_by_id[id(item)]
            ]
            if search_text
            else self.kaomoji
        )

        sections: list[
            tuple[
                str,
                str | None,
                list[Kaomoji],
            ]
        ]
        
        if search_text:
            sections = [
                (
                    "search_results",
                    None,
                    filtered_kaomoji,
                )
            ]
        else:
            sections = self.group_kaomoji(filtered_kaomoji)

        focus_offset = self._toggled_item_offset(sections)
        if focus_offset is not None:
            self.pager.page = focus_offset // self.pager.page_size
        total = sum(len(items) for _, _, items in sections)
        start, stop = self.pager.bounds(total)
        page = []
        self._tag_positions.clear()
        main_tags = set(self.main_tags)
        offset = 0
        for kind, tag, items in sections:
            if kind != "favorites":
                for index, item in enumerate(items, offset):
                    for item_tag in item["tags"]:
                        if item_tag in main_tags:
                            self._tag_positions.setdefault(item_tag, (index, id(item)))
                if tag is not None and tag in main_tags and items:
                    self._tag_positions[tag] = (offset, id(items[0]))
            if offset < stop and offset + len(items) > start:
                page.append((kind, tag, items[max(0, start - offset):stop - offset]))
            offset += len(items)
        for tag, button in zip(self.main_tags, self.main_tag_buttons[1:]):
            button.setEnabled(tag in self._tag_positions)
        if self.selected_main_tag not in self._tag_positions and self.all_button is not None:
            self.selected_main_tag = None
            self.all_button.setChecked(True)
        self.fill_kaomoji_grid(page)
        if focus_offset is not None:
            self.focus_kaomoji(focus_offset - start)

    # =============================
    # Grid
    # =============================

    def fill_kaomoji_grid(
        self,
        sections: list[
            tuple[
                str,
                str | None,
                list[Kaomoji],
            ]
        ],
    ) -> None:
        scrollbar = self.scroll_area.verticalScrollBar()

        scroll_value = scrollbar.value()

        # =============================
        # Visible items
        # =============================

        # Each favorite has its own button as well as its regular button.
        visible_keys = {
            (id(kaomoji), section_type == "favorites")
            for section_type, _tag, items in sections
            for kaomoji in items
        }
        active_keys = {(id(kaomoji), False) for kaomoji in self.kaomoji}
        active_keys.update(
            (id(kaomoji), True)
            for kaomoji in self.kaomoji
            if kaomoji.get("favorite", False)
        )

        # =============================
        # Remove previous sections
        # =============================

        for (
            label,
            buttons,
        ) in self.kaomoji_sections:
            self.kaomoji_grid.removeWidget(label)

            label.hide()
            label.deleteLater()

            for button in buttons:
                self.kaomoji_grid.removeWidget(button)

        self.kaomoji_sections = []
        self.kaomoji_rows = []
        self.main_tag_section_labels = {}

        # =============================
        # Remove deleted kaomoji
        # =============================

        if len(active_keys) > self.pager.page_size:
            active_keys = visible_keys
        for key in list(self.kaomoji_button_cache):
            if key in active_keys:
                continue

            button = self.kaomoji_button_cache.pop(key)
            self._button_favorite_state.pop(key, None)

            button.hide()
            button.deleteLater()

        # =============================
        # Hide filtered kaomoji
        # =============================

        for (
            key,
            button,
        ) in self.kaomoji_button_cache.items():
            if key not in visible_keys:
                button.hide()

        visible_buttons: list[KaomojiButton] = []

        # =============================
        # Build sections
        # =============================

        for (
            section_type,
            tag,
            items,
        ) in sections:
            label = QLabel(
                self.get_kaomoji_section_title(
                    section_type,
                    tag,
                ),
                self.grid_widget,
            )

            label.setTextFormat(Qt.TextFormat.PlainText)
            if section_type == "search_results":
                label.hide()

            if section_type == "tag" and tag in self.main_tags:
                assert tag is not None
                self.main_tag_section_labels[tag] = label

            section_buttons: list[KaomojiButton] = []

            for kaomoji in items:
                key = (id(kaomoji), section_type == "favorites")

                button = self.kaomoji_button_cache.get(key)
                new_button = button is None

                caption = kaomoji["text"].replace("&", "&&")
                if button is None:
                    button = KaomojiButton(kaomoji, self.grid_widget)

                    button.setToolTipDuration(TOOLTIP_DURATION)

                    button.clicked.connect(
                        lambda checked=False, item=kaomoji: self.copy_requested.emit(
                            item
                        )
                    )

                    button.right_clicked.connect(
                        lambda item=kaomoji: self.favorite_toggle_requested.emit(item)
                    )

                    self.kaomoji_button_cache[key] = button

                text_changed = button.text() != caption

                if text_changed:
                    button.setText(caption)

                if new_button or text_changed:
                    button.setToolTip("<pre>" + escape(kaomoji["text"]) + "</pre>")

                favorite = kaomoji.get("favorite", False)

                if (
                    new_button
                    or text_changed
                    or self._button_favorite_state.get(key) != favorite
                ):
                    style_kaomoji_button(button, favorite)
                    self._button_favorite_state[key] = favorite

                if button.isHidden():
                    button.show()

                section_buttons.append(button)

                visible_buttons.append(button)

            self.kaomoji_sections.append(
                (
                    label,
                    section_buttons,
                )
            )

        self.kaomoji_buttons = visible_buttons

        self.relayout_kaomoji_sections()

        scrollbar.setValue(
            min(
                scroll_value,
                scrollbar.maximum(),
            )
        )

    # kaomoji display

    def get_kaomoji_section(
        self,
        kaomoji: Kaomoji,
        main_tags: set[str],
    ) -> tuple[str, str | None]:
        tags = kaomoji.get(
            "tags",
            [],
        )

        # Find the first main tag in the
        # kaomoji's OWN tag order.
        for tag in tags:
            if tag in main_tags:
                return (
                    "tag",
                    tag,
                )

        # No main tags: use the first
        # ordinary tag.
        if tags:
            return (
                "tag",
                tags[0],
            )

        return (
            "untagged",
            None,
        )

    def group_kaomoji(
        self,
        kaomoji_items: list[Kaomoji],
    ) -> list[
        tuple[
            str,
            str | None,
            list[Kaomoji],
        ]
    ]:
        groups: dict[
            tuple[str, str | None],
            list[Kaomoji],
        ] = {}

        main_tags = set(self.main_tags)

        for kaomoji in kaomoji_items:
            if kaomoji.get("favorite", False):
                groups.setdefault(("favorites", None), []).append(kaomoji)

            section = self.get_kaomoji_section(kaomoji, main_tags)

            groups.setdefault(
                section,
                [],
            ).append(kaomoji)

        sections: list[
            tuple[
                str,
                str | None,
                list[Kaomoji],
            ]
        ] = []

        # =============================
        # Favorites
        # =============================

        favorites_key = (
            "favorites",
            None,
        )

        favorites = groups.pop(
            favorites_key,
            None,
        )

        if favorites:
            favorites.sort(
                key=lambda kaomoji: kaomoji.get(
                    "favorite_order",
                    0,
                )
            )

            sections.append(
                (
                    "favorites",
                    None,
                    favorites,
                )
            )

        # =============================
        # Main tags
        # =============================
        #
        # HERE self.main_tags order
        # controls SECTION ORDER.
        #

        for main_tag in self.main_tags:
            key = (
                "tag",
                main_tag,
            )

            items = groups.pop(
                key,
                None,
            )

            if items:
                sections.append(
                    (
                        "tag",
                        main_tag,
                        items,
                    )
                )

        # =============================
        # Other tags
        # =============================

        other_tags = [
            tag
            for section_type, tag in groups
            if (section_type == "tag" and tag is not None)
        ]

        other_tags.sort(
            key=lambda tag: (
                tag.casefold(),
                tag,
            )
        )

        for tag in other_tags:
            key = (
                "tag",
                tag,
            )

            items = groups.pop(key)

            sections.append(
                (
                    "tag",
                    tag,
                    items,
                )
            )

        # =============================
        # Untagged
        # =============================

        untagged = groups.pop(
            (
                "untagged",
                None,
            ),
            None,
        )

        if untagged:
            sections.append(
                (
                    "untagged",
                    None,
                    untagged,
                )
            )

        return sections

    def get_kaomoji_section_title(
        self,
        section_type: str,
        tag: str | None,
    ) -> str:
        if section_type == "search_results":
            return ""

        if section_type == "favorites":
            return self.tr("Favorites")

        if section_type == "untagged":
            return self.tr("Untagged")

        assert tag is not None

        return tag
