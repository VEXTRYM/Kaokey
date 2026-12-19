from unittest.mock import Mock

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton

from kaokey.application.app_state import AppState
from kaokey.config.i18n import TranslationManager
from kaokey.config.settings import SettingsManager
from kaokey.core.models import Kaomoji, KaomojiInput
from kaokey.persistence.storage import create_default_data
from kaokey.platforms.popup_backend import UnavailablePopupBackend
from kaokey.platforms.startup import UnavailableStartupBackend
from kaokey.ui.coordinators import popup_coordinator, settings_coordinator
from kaokey.ui.desktop_share_dialog import DesktopShareDialog
from kaokey.ui.main_window import MainWindow
from kaokey.ui.tabs.constructor_tab import ConstructorTab
from kaokey.ui.tabs.edit_tab import EditTab
from kaokey.ui.tray import TrayController
from kaokey.ui.widgets.kaomoji_browser import KaomojiBrowser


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


def test_large_list_search_and_tag_navigation_cross_pages(qapp):
    items: list[Kaomoji] = [
        {"name": str(i), "text": str(i), "tags": ["first"]} for i in range(800)
    ]
    items[-1]["tags"].append("last")
    browser = KaomojiBrowser(["first", "last"], items)
    assert len(browser.kaomoji_buttons) == browser.pager.page_size
    browser.main_tag_buttons[-1].click()
    assert browser.pager.page == 2
    assert (id(items[-1]), False) in browser.kaomoji_button_cache
    assert len(browser.kaomoji_button_cache) <= browser.pager.page_size
    browser.pager.previous.click()
    assert browser.pager.page == 1
    browser.search_input.setText("last")
    browser.apply_filters()
    assert browser.pager.page == 0 and len(browser.kaomoji_buttons) == 1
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
    browser.deleteLater()
    edit.deleteLater()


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
