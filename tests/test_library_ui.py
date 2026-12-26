from unittest.mock import Mock

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton, QWidget

from kaokey.application.app_state import AppState
from kaokey.config.i18n import TranslationManager
from kaokey.config.settings import SettingsManager
from kaokey.core.models import Kaomoji, KaomojiInput
from kaokey.persistence.storage import create_default_data
from kaokey.platforms.popup_backend import PopupHotkey, UnavailablePopupBackend
from kaokey.platforms.startup import UnavailableStartupBackend
from kaokey.ui.browser_help_dialog import BrowserHelpDialog
from kaokey.ui.coordinators import popup_coordinator, settings_coordinator
from kaokey.ui.desktop_share_dialog import DesktopShareDialog
from kaokey.ui.main_window import MainWindow
from kaokey.ui.tabs.constructor_tab import ConstructorTab
from kaokey.ui.tabs.edit_tab import EditTab
from kaokey.ui.tray import TrayController
from kaokey.ui.widgets.kaomoji_browser import KaomojiBrowser
from kaokey.ui.widgets.page_bar import PageBar


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(popup_coordinator, "create_popup_backend", lambda app, parent: UnavailablePopupBackend(parent))
    monkeypatch.setattr(settings_coordinator, "create_startup_backend", UnavailableStartupBackend)
    monkeypatch.setattr(TrayController, "is_available", lambda: False)
    state = AppState(create_default_data(kaomoji=[
        {"name": "One", "text": "(o_o)", "tags": ["a"]},
    ]), lambda _: None)
    settings = SettingsManager(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    host = MainWindow(settings, TranslationManager(qapp), state)
    yield host
    host.close()
    host.deleteLater()


@pytest.mark.parametrize("popup", [False, True])
@pytest.mark.parametrize("key", [Qt.Key.Key_Down, Qt.Key.Key_Tab])
def test_entering_grid_from_tags_scrolls_only_as_needed(window, qapp, popup, key):
    window.state.main_tags[:] = ["cat"]
    window.state.kaomoji[:] = [
        {"name": "", "text": str(i), "tags": ["cat"]} for i in range(35)
    ]
    window.library_coordinator.refresh_active_list_views()
    window.show()
    if popup:
        window.popup_window.show_popup()
    browser = window.popup_window.browser if popup else window.kaomoji_tab
    QTest.qWait(50)
    tag = browser.main_tag_buttons[1]
    area = browser.scroll_area
    scrollbar = area.verticalScrollBar()

    def enter_grid(start, target, expected):
        tag.setFocus()
        scrollbar.setValue(start)
        assert tag.hasFocus() and scrollbar.value() == start
        QTest.keyClick(tag, key)
        qapp.processEvents()
        assert target.hasFocus()
        assert scrollbar.value() == expected
        assert 0 <= target.y() - expected <= area.viewport().height() - target.height()

    second_row = browser.kaomoji_rows[1][0]
    enter_grid(second_row.y() + 14, second_row, second_row.y())
    enter_grid(second_row.y() - 2, second_row, second_row.y() - 2)

    # A short viewport fits the button, but not the heading above it as well.
    first = browser.kaomoji_rows[0][0]
    area.setFixedHeight(first.height() + 2 * area.frameWidth() + 3)
    qapp.processEvents()
    bottom_aligned = first.y() + first.height() - area.viewport().height()
    assert bottom_aligned > 0
    enter_grid(0, first, bottom_aligned)


@pytest.mark.parametrize("popup", [False, True])
@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_shift_enter_toggles_only_focused_kaomoji_without_copying(window, qapp, popup, key):
    window.state.kaomoji.append({"name": "Two", "text": "(*_*)", "tags": []})
    window.library_coordinator.refresh_kaomoji_views()
    window.show()
    if popup:
        window.popup_window.show_popup()
    browser = window.popup_window.browser if popup else window.kaomoji_tab
    copied = Mock()
    browser.copy_requested.connect(copied)
    window.state._save_callback = Mock()
    qapp.processEvents()
    browser.focus_kaomoji(1)
    button = browser.kaomoji_buttons[1]
    assert button.hasFocus()
    modifiers = Qt.KeyboardModifier.ShiftModifier
    if key == Qt.Key.Key_Enter:
        modifiers |= Qt.KeyboardModifier.KeypadModifier

    QTest.keyClick(button, key, modifiers)
    first, second = window.state.kaomoji
    assert second.get("favorite") and not first.get("favorite")
    QTest.keyClick(button, key, modifiers)
    assert not second["favorite"] and "favorite_order" not in second
    assert window.state._save_callback.call_count == 2
    copied.assert_not_called()
    assert button.hasFocus()
    QTest.keyClick(button, Qt.Key.Key_Return)
    copied.assert_called_once_with(second)


@pytest.mark.parametrize("popup", [False, True])
def test_shift_enter_follows_regular_item_in_continuous_list(window, qapp, popup):
    browser = window.popup_window.browser if popup else window.kaomoji_tab
    items = [{"name": "", "text": str(i), "tags": []} for i in range(360)]
    first, last = items[0], items[-1]
    window.state.kaomoji[:] = items
    window.state.toggle_favorite(first)
    window.library_coordinator.refresh_kaomoji_views()
    window.show()
    if popup:
        window.popup_window.show_popup()
    qapp.processEvents()
    assert browser.findChild(PageBar) is None
    assert len(browser.kaomoji_buttons) == len(items) + 1
    browser.focus_kaomoji(len(items))
    for expected in [True, False]:
        button = qapp.focusWidget()
        assert button.item is last
        QTest.keyClick(button, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        browser.apply_filters()
        qapp.processEvents()
        assert qapp.focusWidget().item is last
        assert last["favorite"] is expected
        assert first["favorite"]


@pytest.mark.parametrize("popup", [False, True])
@pytest.mark.parametrize("mouse", [False, True])
@pytest.mark.parametrize("remove_last", [False, True])
def test_removing_favorite_keeps_scrolled_slot(window, qapp, popup, mouse, remove_last):
    browser = window.popup_window.browser if popup else window.kaomoji_tab
    items = window.state.kaomoji
    items[:] = [{"name": "", "text": str(i), "tags": []} for i in range(1200)]
    window.library_coordinator.refresh_kaomoji_views()
    window.show()
    if popup:
        window.popup_window.show_popup()
    QTest.qWait(50)
    # Leave only one button on the last row, which disappears on removal.
    last = browser.grid_columns * 15
    favorites = items[-(last + 1):]
    for item in favorites:
        window.state.toggle_favorite(item)
    browser.apply_filters()
    slot = last if remove_last else last - 5
    browser.focus_kaomoji(slot)
    button = qapp.focusWidget()
    assert button.item is favorites[slot]
    scroll = browser.scroll_area.verticalScrollBar()
    scroll.setValue(button.y() - 3)
    position = scroll.value()
    assert position > 0
    if mouse:
        QTest.mouseClick(button, Qt.MouseButton.RightButton)
    else:
        QTest.keyClick(button, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    browser.apply_filters()
    qapp.processEvents()
    assert not favorites[slot]["favorite"]
    selected = qapp.focusWidget()
    assert selected.item is favorites[slot - 1 if remove_last else slot + 1]
    height = browser.scroll_area.viewport().height()
    assert 0 <= selected.y() - scroll.value() <= height - selected.height()
    if not remove_last:
        assert scroll.value() == position


@pytest.mark.parametrize("popup", [False, True])
def test_home_end_follow_full_list_and_search_results(window, qapp, popup):
    browser = window.popup_window.browser if popup else window.kaomoji_tab
    items = window.state.kaomoji
    items[:] = [{"name": "", "text": str(i), "tags": ["match"] if i % 2 else []} for i in range(10)]
    window.state.toggle_favorite(items[2])
    window.library_coordinator.refresh_kaomoji_views()
    window.show()
    if popup:
        window.popup_window.show_popup()
    qapp.processEvents()
    search = browser.search_input
    search.setFocus()
    QTest.keyClick(search, Qt.Key.Key_End)
    assert qapp.focusWidget().item is items[8]
    QTest.keyClick(qapp.focusWidget(), Qt.Key.Key_Home)
    assert qapp.focusWidget().item is items[2]

    search.setFocus()
    search.setText("match")
    QTest.keyClick(search, Qt.Key.Key_Home)
    assert search.hasFocus() and search.cursorPosition() == 0
    QTest.keyClick(search, Qt.Key.Key_End)
    assert search.hasFocus() and search.cursorPosition() == 5
    QTest.keyClick(search, Qt.Key.Key_Return)
    QTest.keyClick(qapp.focusWidget(), Qt.Key.Key_End)
    assert qapp.focusWidget().item is items[9]
    QTest.keyClick(qapp.focusWidget(), Qt.Key.Key_Home)
    assert qapp.focusWidget().item is items[1]
    search.setFocus()
    search.clear()
    QTest.keyClick(search, Qt.Key.Key_End)
    assert qapp.focusWidget().item is items[8]


@pytest.mark.parametrize("popup", [False, True])
def test_removing_last_favorite_selects_previous_then_first_regular(window, qapp, popup):
    browser = window.popup_window.browser if popup else window.kaomoji_tab
    item: Kaomoji = {"name": "Two", "text": "(*_*)", "tags": []}
    window.state.kaomoji.append(item)
    window.library_coordinator.refresh_kaomoji_views()
    window.library_coordinator.toggle_favorite(item)
    window.library_coordinator.toggle_favorite(window.state.kaomoji[0])
    browser.apply_filters()
    window.show()
    if popup:
        window.popup_window.show_popup()
    qapp.processEvents()
    previous, favorite, first, regular = browser.kaomoji_buttons
    browser.focus_kaomoji(1)
    assert favorite.hasFocus()

    QTest.keyClick(favorite, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    browser.apply_filters()
    assert not window.state.kaomoji[0]["favorite"]
    assert previous.hasFocus()
    QTest.keyClick(previous, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    browser.apply_filters()
    assert item.get("favorite") is False
    assert browser.kaomoji_buttons == [first, regular]
    assert first.hasFocus()


@pytest.mark.parametrize("save", [False, True])
def test_finish_edit_returns_to_filtered_list(window, save):
    edit = window.edit_tab
    form = window.constructor_tab
    window.tabs.setCurrentWidget(edit)
    edit.search_input.setText("One")
    edit.apply_search_filter()
    edit._edit_rows[0][0].findChildren(QPushButton)[0].click()
    assert window.tabs.currentWidget() is form

    form.kaomoji_input.setPlainText("changed")
    (form.submit_button if save else form.clear_button).click()

    assert window.tabs.currentWidget() is edit
    assert edit.search_input.text() == "One"
    assert window.state.kaomoji[0]["text"] == ("changed" if save else "(o_o)")
    assert window.library_coordinator.editing_kaomoji is None
    assert not form.edit_mode and not form.kaomoji_input.toPlainText()


def test_saving_edit_preserves_page_and_scroll_position(window, qapp):
    edit = window.edit_tab
    edit.pager.page_size = 20
    window.state.kaomoji.extend(
        {"name": str(i), "text": f"({i})", "tags": []} for i in range(40)
    )
    edit.set_kaomoji(window.state.kaomoji)
    window.tabs.setCurrentWidget(edit)
    window.show()
    qapp.processEvents()
    edit.pager.next_button.click()
    qapp.processEvents()
    qapp.processEvents()
    scroll = edit.edit_scroll_area.verticalScrollBar()
    assert scroll.maximum() > 0
    scroll.setValue(scroll.maximum())
    position = scroll.value()
    edit._edit_rows[-1][0].findChildren(QPushButton)[0].click()
    window.constructor_tab.kaomoji_input.setPlainText("changed")
    window.constructor_tab.submit_button.click()
    qapp.processEvents()
    qapp.processEvents()
    assert window.tabs.currentWidget() is edit
    assert edit.pager.page == 1 and scroll.value() == position


def test_failed_edit_stays_in_constructor_for_retry(window, monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", Mock())
    window.library_coordinator.start_edit_kaomoji(window.state.kaomoji[0])
    form = window.constructor_tab
    form.kaomoji_input.clear()
    form.submit_button.click()
    assert form.edit_mode and window.tabs.currentWidget() is form

    window.state._save_callback = Mock(side_effect=PermissionError("locked"))
    form.kaomoji_input.setPlainText("changed")
    form.submit_button.click()
    assert form.edit_mode and window.tabs.currentWidget() is form
    assert form.kaomoji_input.toPlainText() == "changed"


def test_list_change_during_edit_and_new_item_do_not_redirect_to_edit(window):
    window.library_coordinator.start_edit_kaomoji(window.state.kaomoji[0])
    window.tabs.setCurrentWidget(window.lists_tab)
    window.lists_tab.new_list_input.setText("Second")
    window.lists_tab.create_list_button.click()
    assert window.tabs.currentWidget() is window.lists_tab
    assert not window.constructor_tab.edit_mode
    window.tabs.setCurrentWidget(window.constructor_tab)
    window.constructor_tab.kaomoji_input.setPlainText("new")
    window.constructor_tab.submit_button.click()
    assert window.tabs.currentWidget() is window.constructor_tab


def test_draft_survives_new_list_and_edited_item_is_detached(window):
    form = window.constructor_tab
    form.kaomoji_input.setPlainText("new draft")
    window.lists_tab.new_list_input.setText("Second")
    window.lists_tab.create_list_button.click()
    assert window.state.active_list_name == "Second"
    assert form.kaomoji_input.toPlainText() == "new draft"
    form.reset_form()
    window.lists_coordinator.switch_list("Default")
    original = window.state.kaomoji[0]
    window.library_coordinator.start_edit_kaomoji(original)
    form.kaomoji_input.setPlainText("changed")
    window.lists_coordinator.switch_list("Second")
    assert not form.edit_mode and window.library_coordinator.editing_kaomoji is None
    form.submit_button.click()
    assert original["text"] == "(o_o)"
    assert window.state.kaomoji[0]["text"] == "changed"


def test_failed_save_in_qt_slot_preserves_user_form(window, monkeypatch):
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)
    window.state._save_callback = Mock(side_effect=PermissionError("locked"))
    window.constructor_tab.kaomoji_input.setPlainText("draft")
    window.constructor_tab.submit_button.click()
    assert window.constructor_tab.kaomoji_input.toPlainText() == "draft"
    assert len(window.state.kaomoji) == 1
    assert "locked" in warning.call_args.args[2]
    window.lists_tab.new_list_input.setText("Next")
    window.lists_tab.create_list_button.click()
    assert window.state.list_names == ["Default"]
    assert window.lists_tab.new_list_input.text() == "Next"
    assert warning.call_count == 2


def test_constructor_round_trips_imported_values(qapp):
    form = ConstructorTab({})
    original: KaomojiInput = {"name": "original", "text": "hello\nworld", "tags": ["a,b", 'a"b']}
    submitted = []
    form.submit_requested.connect(submitted.append)
    form.load_for_edit(original)
    form.submit_button.click()
    assert submitted == [original]
    form.tags_input.setText(form.tags_input.text() + ", more")
    form.submit_button.click()
    assert submitted[-1]["tags"] == [*original["tags"], "more"]
    assert submitted[-1]["text"] == original["text"]
    form.deleteLater()


def test_literal_button_text_and_secondary_tags(qapp):
    item: Kaomoji = {"name": "<b>face</b>", "text": "A&B", "tags": ["x", "y&z"]}
    browser = KaomojiBrowser(["x", "y&z", "missing"], [item])
    opened = []
    browser.copy_requested.connect(opened.append)
    button = browser.kaomoji_buttons[0]
    assert button.shortcut().isEmpty()
    button.click()
    assert opened == [item]
    secondary = browser.main_tag_buttons[2]
    assert secondary.shortcut().isEmpty() and secondary.isEnabled()
    assert not browser.main_tag_buttons[3].isEnabled()
    browser.search_input.setText("absent")
    browser.apply_filters()
    assert not secondary.isEnabled()
    browser.search_input.setText("face")
    browser.apply_filters()
    assert secondary.isEnabled()
    edit = EditTab([], [item])
    labels = edit._edit_rows[0][0].findChildren(QLabel)
    assert len(labels) == 3
    assert all(label.textFormat() == Qt.TextFormat.PlainText for label in labels)
    edit.deleteLater()
    browser.deleteLater()


def test_large_list_search_and_tag_navigation(qapp):
    items: list[Kaomoji] = [
        {"name": str(i), "text": str(i), "tags": ["first"]} for i in range(800)
    ]
    items[-1]["tags"].append("last")
    browser = KaomojiBrowser(["first", "last"], items)
    browser.resize(420, 340)
    browser.show()
    QTest.qWait(50)
    assert browser.findChild(PageBar) is None
    assert [button.item for button in browser.kaomoji_buttons] == items
    scroll = browser.scroll_area.verticalScrollBar()
    assert scroll.maximum() > 0
    browser.main_tag_buttons[-1].click()
    assert scroll.value() == scroll.maximum()
    assert (id(items[-1]), False) in browser.kaomoji_button_cache
    assert browser.all_button is not None
    browser.all_button.click()
    assert scroll.value() == 0
    browser.search_input.setText("last")
    browser.apply_filters()
    assert len(browser.kaomoji_buttons) == 1
    browser.close()
    browser.deleteLater()


def test_edit_still_pages_large_lists_and_searches_all_entries(qapp):
    items: list[Kaomoji] = [
        {"name": str(i), "text": str(i), "tags": ["first"]} for i in range(800)
    ]
    items[-1]["tags"].append("last")
    edit = EditTab([], items)
    assert len(edit._edit_rows) == edit.pager.page_size
    edit.pager.next_button.click()
    assert edit.pager.page == 1
    edit.search_input.setText("last")
    edit.apply_search_filter()
    assert len(edit._edit_rows) == 1 and edit.pager.page == 0
    selected = []
    edit.edit_kaomoji_requested.connect(selected.append)
    edit._edit_rows[0][0].findChildren(QPushButton)[0].click()
    assert selected[0] is items[-1]
    edit.deleteLater()


def test_about_opens_browser_help_and_returns_on_escape(window, qapp):
    window.tabs.setCurrentWidget(window.about_tab)
    window.show()
    button = window.about_tab.how_to_use_button
    assert button.text() == "How to use"
    group = window.about_tab.about_group
    assert button.parentWidget() is group.parentWidget()
    assert button.y() > group.geometry().bottom()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    qapp.processEvents()

    dialog = qapp.activeModalWidget()
    assert isinstance(dialog, BrowserHelpDialog)
    labels = {label.text() for label in dialog.findChildren(QLabel)}
    assert {"Action", "Keyboard", "Mouse", "Shift", "Enter", "Toggle favorite ★", "Esc"} <= labels
    assert "Unavailable" in labels
    assert {"Home", "End"} <= labels
    assert not any("page" in label.lower() for label in labels)
    assert {"Left click", "Right click", "Mouse wheel"} <= {
        widget.accessibleName() for widget in dialog.findChildren(QWidget)
    }
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert qapp.activeModalWidget() is None
    assert window.tabs.currentWidget() is window.about_tab


def test_browser_help_uses_active_shortcut(window, qapp, monkeypatch):
    backend = Mock(
        active_hotkey=PopupHotkey("Alt", "K", "Ctrl+F8", system_managed=True),
    )
    monkeypatch.setattr(window.popup_coordinator, "backend", backend)
    window.open_browser_help()
    dialog = qapp.activeModalWidget()
    assert isinstance(dialog, BrowserHelpDialog)
    labels = {label.text() for label in dialog.findChildren(QLabel)}
    assert {"Ctrl", "F8"} <= labels
    assert "Alt" not in labels
    assert not any(label.startswith("Main window") for label in labels)
    dialog.close()


def test_visible_application_name(window):
    assert window.windowTitle() == "Kaomyon"
    assert window.popup_window.windowTitle() == "Kaomyon picker"
    assert window.about_tab.about_group.title() == "About Kaomyon"
    assert window.settings_tab.startup_checkbox.text() == "Start Kaomyon with the system"
    tray = TrayController(window)
    assert tray.open_action.text() == "Open Kaomyon"
    assert tray.close_action.text() == "Close Kaomyon"
    assert tray.tray_icon.toolTip() == "Kaomyon"
    dialog = DesktopShareDialog(window.state.data)
    assert dialog.windowTitle() == "Kaomyon — Export"
    dialog.deleteLater()
