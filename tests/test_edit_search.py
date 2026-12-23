from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from kaokey.core.models import Kaomoji
from kaokey.ui.styling.style_constants import (
    EDIT_ACTION_BUTTON_SIZE,
    EDIT_MAIN_TAG_REMOVE_BUTTON_SIZE,
)
from kaokey.ui.tabs.edit_tab import EditTab


def test_edit_search_reuses_rows_and_keeps_actions_connected(
    qapp: QApplication,
) -> None:
    del qapp
    items: list[Kaomoji] = [
        {"name": f"Name {index}", "text": f"face {index}", "tags": ["common"]}
        for index in range(120)
    ]
    tab = EditTab([], items)
    initial_rows = [row for row, _ in tab._edit_rows]
    assert tab.edit_list_layout.count() == len(items)

    tab.search_input.setText("name 11")
    assert tab.search_timer.isActive()
    assert [row for row, _ in tab._edit_rows] == initial_rows
    assert tab.edit_list_layout.count() == len(items)

    QTest.qWait(120)
    assert not tab.search_timer.isActive()
    visible_indices = [
        index for index, (row, _) in enumerate(tab._edit_rows) if not row.isHidden()
    ]
    assert visible_indices == list(range(11, 12)) + list(range(110, 120))

    requested: list[Kaomoji] = []
    tab.edit_kaomoji_requested.connect(requested.append)
    initial_rows[11].findChildren(QPushButton)[0].click()
    assert requested == [items[11]]
    assert requested[0] is items[11]

    tab.search_input.clear()
    tab.search_timer.stop()
    tab.apply_search_filter()
    assert all(not row.isHidden() for row in initial_rows)
    assert [row for row, _ in tab._edit_rows] == initial_rows


def test_edit_search_refreshes_cached_text_when_library_changes(
    qapp: QApplication,
) -> None:
    del qapp
    tab = EditTab([], [{"name": "Old", "text": "old", "tags": []}])
    tab.search_input.setText("new-tag")
    tab.set_kaomoji([
        {"name": "New", "text": "new", "tags": ["new-tag"]},
        {"name": "Other", "text": "other", "tags": []},
    ])

    assert not tab.search_timer.isActive()
    assert [not row.isHidden() for row, _ in tab._edit_rows] == [True, False]
    assert len(tab._edit_rows) == 2


def test_compact_edit_rows_fit_narrow_windows_and_keep_actions(qapp: QApplication) -> None:
    items: list[Kaomoji] = [
        {"name": "", "text": "(o_o)", "tags": []},
        {"name": "Long name " * 12, "text": "<&>" * 55, "tags": ["Happy", "Cute"]},
    ]
    tab = EditTab(["Happy"], items)
    edited: list[Kaomoji] = []
    deleted: list[Kaomoji] = []
    tab.edit_kaomoji_requested.connect(edited.append)
    tab.delete_kaomoji_requested.connect(deleted.append)
    try:
        tab.resize(360, 250)
        tab.show()
        qapp.processEvents()
        first, second = [row for row, _ in tab._edit_rows]
        assert tab.edit_scroll_area.horizontalScrollBar().maximum() == 0
        assert first.height() == second.height()
        assert first.height() <= EDIT_ACTION_BUTTON_SIZE + 8
        assert [label.text() for label in first.findChildren(QLabel)][1:] == ["", ""]
        face, name, tags = second.findChildren(QLabel)
        assert "…" in face.text() and "&lt;&amp;&gt;" in face.toolTip()
        assert "…" in name.text()
        assert tags.accessibleName() == "Happy, Cute"
        assert face.y() == name.y() == tags.y()

        edit, delete = second.findChildren(QPushButton)
        for button in (edit, delete):
            assert button.width() == button.height() == EDIT_ACTION_BUTTON_SIZE
        QTest.mouseDClick(face, Qt.MouseButton.LeftButton)
        assert len(edited) == 1 and edited[0] is items[1]
        QTest.mouseDClick(first, Qt.MouseButton.RightButton)
        assert len(edited) == 1 and not deleted
        edit.click()
        delete.click()
        assert edited == [items[1], items[1]]
        assert deleted == [items[1]]
    finally:
        tab.close()
        tab.deleteLater()


def test_edit_plus_menu_only_offers_unused_tags(qapp: QApplication) -> None:
    tab = EditTab(["Happy"], [{"name": "", "text": ":)", "tags": ["Happy", "Cute", "A&B"]}])
    added: list[str] = []
    removed: list[str] = []
    tab.add_main_tag_requested.connect(added.append)
    tab.remove_main_tag_requested.connect(removed.append)
    try:
        tab.show()
        qapp.processEvents()
        tab.add_main_tag_button.click()
        menu = tab.main_tag_menu
        assert [action.data() for action in menu.actions()] == ["A&B", "Cute"]
        menu.actions()[0].trigger()
        assert added == ["A&B"]
        tab.set_main_tags(["Happy", "A&B", "Cute"])
        assert not tab.add_main_tag_button.isEnabled()
        remove = tab.main_tags_editor.findChildren(QPushButton)[0]
        assert remove.width() == remove.height() == EDIT_MAIN_TAG_REMOVE_BUTTON_SIZE
        remove.click()
        assert removed == ["Happy"]
        tab.set_main_tags(["A&B", "Cute"])
        tab.add_main_tag_button.click()
        assert [action.data() for action in menu.actions()] == ["Happy"]
    finally:
        tab.main_tag_menu.close()
        tab.close()
        tab.deleteLater()


def test_edit_paging_shares_search_row_and_hides_for_one_page(qapp: QApplication) -> None:
    items: list[Kaomoji] = [
        {"name": "", "text": str(i), "tags": ["Happy"]} for i in range(161)
    ]
    tab = EditTab([], items)
    try:
        tab.resize(400, 280)
        tab.show()
        qapp.processEvents()
        assert tab.pager.isVisible() and tab.pager.x() > tab.search_input.x()
        assert tab.pager.geometry().top() <= tab.search_input.geometry().center().y() <= tab.pager.geometry().bottom()
        assert tab.pager.previous.text() == "‹" and tab.pager.next_button.text() == "›"
        tab.pager.next_button.click()
        assert tab.pager.label.text() == "2 / 2"
        tab.search_input.setText("160")
        tab.apply_search_filter()
        assert tab.pager.isHidden()
        assert len(tab._edit_rows) == 1
        tab.search_input.clear()
        tab.apply_search_filter()
        assert tab.pager.isVisible() and tab.pager.label.text() == "1 / 2"
    finally:
        tab.close()
        tab.deleteLater()
