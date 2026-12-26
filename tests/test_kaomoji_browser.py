import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from kaokey.core.models import Kaomoji
from kaokey.ui.widgets import kaomoji_browser as browser_module
from kaokey.ui.widgets.kaomoji_browser import KaomojiBrowser


def test_browser_groups_favorites_and_main_tags_in_display_order(
    qapp: QApplication,
) -> None:
    del qapp
    items: list[Kaomoji] = [
        {"name": "Later", "text": "(1)", "tags": ["cute"],
         "favorite": True, "favorite_order": 5},
        {"name": "Earlier", "text": "(2)", "tags": [],
         "favorite": True, "favorite_order": 2},
        {"name": "Two tags", "text": "(3)", "tags": ["happy", "cute"]},
        {"name": "Cute", "text": "(4)", "tags": ["cute"]},
        {"name": "Other", "text": "(5)", "tags": ["night"]},
        {"name": "Bare", "text": "(6)", "tags": []},
    ]
    browser = KaomojiBrowser(["cute", "happy"], items)
    sections = browser.group_kaomoji(items)
    assert [(kind, tag, [item["name"] for item in group]) for kind, tag, group in sections] == [
        ("favorites", None, ["Earlier", "Later"]),
        ("tag", "cute", ["Later", "Cute"]),
        ("tag", "happy", ["Two tags"]),
        ("tag", "night", ["Other"]),
        ("untagged", None, ["Earlier", "Bare"]),
    ]
    browser.deleteLater()


def test_browser_search_reuses_kaomoji_buttons(qapp: QApplication) -> None:
    del qapp
    items: list[Kaomoji] = [
        {"name": "Sun", "text": "(sun)", "tags": ["day"]},
        {"name": "Moon", "text": "(moon)", "tags": ["night"]},
    ]
    browser = KaomojiBrowser([], items)
    original = dict(browser.kaomoji_button_cache)
    assert len(original) == 2

    browser.search_input.setText("night")
    browser.refresh_timer.stop()
    browser.apply_filters()
    assert len(browser.kaomoji_buttons) == 1
    assert browser.kaomoji_button_cache[(id(items[1]), False)] is original[(id(items[1]), False)]

    browser.search_input.clear()
    browser.refresh_timer.stop()
    browser.apply_filters()
    assert browser.kaomoji_button_cache == original
    browser.deleteLater()


def test_browser_updates_search_index_and_rebuilds_once_for_list_switch(
    qapp: QApplication,
) -> None:
    del qapp

    class CountingBrowser(KaomojiBrowser):
        rebuilds = 0

        def fill_kaomoji_grid(
            self,
            sections: list[tuple[str, str | None, list[Kaomoji]]],
        ) -> None:
            self.rebuilds += 1
            super().fill_kaomoji_grid(sections)

    old: Kaomoji = {"name": "Old", "text": "(old)", "tags": []}
    new: Kaomoji = {"name": "New", "text": "(new)", "tags": ["fresh"]}
    browser = CountingBrowser(["old"], [old])
    initial_rebuilds = browser.rebuilds

    browser.refresh_timer.start()
    browser.set_data(["fresh"], [new])
    assert browser.rebuilds == initial_rebuilds + 1
    assert not browser.refresh_timer.isActive()
    assert (id(old), False) not in browser.kaomoji_button_cache
    assert (id(new), False) in browser.kaomoji_button_cache

    browser.search_input.setText("fresh")
    browser.refresh_timer.stop()
    browser.apply_filters()
    assert len(browser.kaomoji_buttons) == 1

    new["tags"] = ["changed"]
    browser.set_kaomoji([new])
    assert browser.kaomoji_buttons == []
    browser.deleteLater()


def test_browser_styles_buttons_only_when_content_or_favorite_changes(
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del qapp
    item: Kaomoji = {"name": "One", "text": "(one)", "tags": []}
    browser = KaomojiBrowser([], [item])
    styled: list[bool] = []
    original_style = browser_module.style_kaomoji_button

    def record_style(button: QPushButton, favorite: bool) -> None:
        styled.append(favorite)
        original_style(button, favorite)

    monkeypatch.setattr(browser_module, "style_kaomoji_button", record_style)
    browser.apply_filters()
    assert styled == []

    item["favorite"] = True
    browser.apply_filters()
    assert styled == [True, True]
    browser.apply_filters()
    assert styled == [True, True]

    item["text"] = "(changed)"
    browser.set_kaomoji([item])
    assert styled == [True, True, True, True]
    assert browser.kaomoji_button_cache[(id(item), False)].text() == "(changed)"
    browser.deleteLater()


def test_right_arrow_moves_from_empty_search_to_categories(qapp: QApplication) -> None:
    browser = KaomojiBrowser(["day"], [{"name": "Sun", "text": "(sun)", "tags": ["day"]}])
    try:
        browser.show()
        browser.search_input.setFocus()
        qapp.processEvents()
        assert browser.search_input.hasFocus()

        QTest.keyClick(browser.search_input, Qt.Key.Key_Right)
        assert qapp.focusWidget() is browser.all_button
        QTest.keyClick(browser.main_tag_buttons[0], Qt.Key.Key_Right)
        assert qapp.focusWidget() is browser.main_tag_buttons[1]
    finally:
        browser.close()
        browser.deleteLater()


def test_right_arrow_edits_search_until_cleared(qapp: QApplication) -> None:
    browser = KaomojiBrowser([], [])
    try:
        browser.show()
        search = browser.search_input
        search.setFocus()
        qapp.processEvents()
        search.setText("ab")
        search.setCursorPosition(1)
        QTest.keyClick(search, Qt.Key.Key_Right)
        assert search.cursorPosition() == 2
        QTest.keyClick(search, Qt.Key.Key_Right)
        assert search.hasFocus()

        search.clear()
        QTest.keyClick(search, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        assert search.hasFocus()
        QTest.keyClick(search, Qt.Key.Key_Right)
        assert qapp.focusWidget() is browser.all_button
    finally:
        browser.close()
        browser.deleteLater()


def test_home_end_scroll_to_edges_after_grid_relayout(qapp: QApplication) -> None:
    items: list[Kaomoji] = [{"name": "", "text": str(i), "tags": []} for i in range(75)]
    browser = KaomojiBrowser([], items)
    try:
        browser.resize(420, 270)
        browser.show()
        browser.search_input.setFocus()
        qapp.processEvents()
        scrollbar = browser.scroll_area.verticalScrollBar()
        QTest.keyClick(browser.search_input, Qt.Key.Key_End)
        QTest.qWait(40)
        assert browser.kaomoji_buttons[-1].hasFocus()
        assert scrollbar.value() == scrollbar.maximum() > 0
        QTest.keyClick(browser.kaomoji_buttons[-1], Qt.Key.Key_Home)
        QTest.qWait(40)
        assert browser.kaomoji_buttons[0].hasFocus()
        assert scrollbar.value() == 0
    finally:
        browser.close()
        browser.deleteLater()


def test_long_grid_scrolls_continuously_with_bounded_widget_count(qapp: QApplication) -> None:
    items: list[Kaomoji] = [
        {"name": "", "text": str(i), "tags": ["first" if i < 5400 else "last"]}
        for i in range(10_000)
    ]
    browser = KaomojiBrowser(["first", "last"], items)
    try:
        browser.scroll_to_main_tag("last")
        assert (id(items[5400]), False) in browser.kaomoji_button_cache
        browser.resize(420, 340)
        browser.show()
        QTest.qWait(50)
        scroll = browser.scroll_area.verticalScrollBar()
        limit = scroll.maximum()
        assert limit > 0
        for position in (0, limit // 2, limit // 2 + 100, limit):
            scroll.setValue(position)
            qapp.processEvents()
            assert scroll.value() == position and scroll.maximum() == limit
            assert any(not button.visibleRegion().isEmpty() for button in browser.kaomoji_buttons)
            assert len(browser.kaomoji_button_cache) < 200
        assert browser.kaomoji_buttons[-1].item is items[-1]
        browser.main_tag_buttons[-1].click()
        browser.focus_main_tag(2)
        QTest.keyClick(browser.main_tag_buttons[-1], Qt.Key.Key_Down)
        assert qapp.focusWidget() is browser.kaomoji_button_cache[(id(items[5400]), False)]
        browser.resize(680, 380)
        QTest.qWait(40)
        assert qapp.focusWidget() is browser.kaomoji_button_cache[(id(items[5400]), False)]

        browser.search_input.setFocus()
        browser.search_input.setText("first")
        QTest.keyClick(browser.search_input, Qt.Key.Key_Return)
        QTest.keyClick(browser.kaomoji_buttons[0], Qt.Key.Key_End)
        assert browser.kaomoji_buttons[-1].item is items[5399]
        assert browser.kaomoji_buttons[-1].hasFocus()
        QTest.keyClick(browser.kaomoji_buttons[-1], Qt.Key.Key_Home)
        assert browser.kaomoji_buttons[0].item is items[0]
        assert browser.kaomoji_buttons[0].hasFocus()
    finally:
        browser.close()
        browser.deleteLater()


def test_shift_enter_requires_a_selection_and_uses_filtered_item(qapp: QApplication) -> None:
    items: list[Kaomoji] = [
        {"name": "Sun", "text": "(sun)", "tags": []},
        {"name": "Moon", "text": "(moon)", "tags": []},
    ]
    browser = KaomojiBrowser([], items)
    favorites: list[Kaomoji] = []
    browser.favorite_toggle_requested.connect(favorites.append)
    try:
        browser.show()
        browser.search_input.setFocus()
        qapp.processEvents()
        browser.search_input.setText("moon")
        QTest.keyClick(browser.search_input, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        assert not favorites and browser.search_input.hasFocus()

        QTest.keyClick(browser.search_input, Qt.Key.Key_Return)
        button = browser.kaomoji_buttons[0]
        assert button.hasFocus()
        QTest.keyClick(button, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        assert len(favorites) == 1 and favorites[0] is items[1]
        repeat = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier, "", True
        )
        assert browser.handle_key_press(repeat)
        assert len(favorites) == 1
    finally:
        browser.close()
        browser.deleteLater()


def test_browser_flushes_pending_search_before_keyboard_selection(
    qapp: QApplication,
) -> None:
    del qapp
    items: list[Kaomoji] = [
        {"name": "Sun", "text": "(sun)", "tags": []},
        {"name": "Moon", "text": "(moon)", "tags": []},
    ]
    browser = KaomojiBrowser([], items)
    browser.search_input.setText("moon")
    assert browser.refresh_timer.isActive()

    browser.handle_key_press(
        QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Return,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert not browser.refresh_timer.isActive()
    assert len(browser.kaomoji_buttons) == 1
    assert browser.kaomoji_buttons[0] is browser.kaomoji_button_cache[(id(items[1]), False)]
    browser.deleteLater()


def test_favorite_keeps_regular_button_and_shares_item_actions(
    qapp: QApplication,
) -> None:
    del qapp
    item: Kaomoji = {"name": "One", "text": "(one)", "tags": ["cute"]}
    browser = KaomojiBrowser(["cute"], [item])
    regular = browser.kaomoji_buttons[0]

    item["favorite"] = True
    browser.apply_filters()
    favorite, original = browser.kaomoji_buttons
    assert original is regular
    assert favorite is not original
    assert [buttons for _, buttons in browser.kaomoji_sections] == [
        [favorite], [regular],
    ]
    assert browser.kaomoji_grid.indexOf(favorite) >= 0
    assert browser.kaomoji_grid.indexOf(regular) >= 0

    copied: list[Kaomoji] = []
    toggled: list[Kaomoji] = []
    browser.copy_requested.connect(copied.append)
    browser.favorite_toggle_requested.connect(toggled.append)
    for button in (favorite, regular):
        button.click()
        button.right_clicked.emit()
    assert len(copied) == len(toggled) == 2
    assert all(value is item for value in copied + toggled)

    browser.search_input.setText("one")
    browser.apply_filters()
    assert browser.kaomoji_buttons == [regular]
    assert favorite.isHidden()
    browser.search_input.clear()
    browser.apply_filters()
    assert browser.kaomoji_buttons == [favorite, regular]

    item["favorite"] = False
    browser.apply_filters()
    assert browser.kaomoji_buttons == [regular]
    assert (id(item), True) not in browser.kaomoji_button_cache
    assert not browser._button_favorite_state[(id(item), False)]

    item["favorite"] = True
    browser.apply_filters()
    browser.set_kaomoji([])
    assert browser.kaomoji_buttons == []
    assert browser.kaomoji_button_cache == {}
    assert browser._button_favorite_state == {}
    browser.deleteLater()
