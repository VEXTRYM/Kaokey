from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch

import pytest
from PySide6.QtCore import QSettings

from kaokey.config.popup_constants import POPUP_WINDOW_TITLE
from kaokey.config.settings import SettingsManager
from kaokey.core.models import Kaomoji
from kaokey.platforms.linux.wayland.kwin import KWinBridge
from kaokey.platforms.linux.wayland.popup_backend import WaylandPopupBackend
from kaokey.platforms.linux.x11.popup_backend import X11PopupBackend
from kaokey.platforms.popup_backend import PopupContext
from kaokey.ui.coordinators.popup_coordinator import PopupCoordinator
from kaokey.ui.popup.popup_window import PopupWindow


def test_wayland_captures_no_target(qapp):
    backend = WaylandPopupBackend(qapp)
    contexts = []
    backend.capture_context_async([], contexts.append)
    assert contexts == [PopupContext(target=None)]


@pytest.mark.parametrize("backend_type", [X11PopupBackend, WaylandPopupBackend])
@pytest.mark.parametrize("add_space", [False, True])
def test_linux_selection_only_copies_even_with_held_hotkey(qapp, backend_type, add_space):
    with patch("kaokey.platforms.linux.x11.popup_backend.X11Desktop"):
        backend = backend_type(qapp)
    assert not backend.capabilities.target_capture
    assert not backend.capabilities.text_insertion
    copy = Mock()
    popup = Mock()
    settings = Mock(add_space_after_insert=add_space)
    picker = PopupCoordinator(Mock(), popup, settings, Mock(), copy, backend=backend)
    picker.target = object()  # A stale target must never trigger insertion.
    with (
        patch.object(backend_type, "active_hotkey", new_callable=PropertyMock, return_value=object()),
        patch.object(backend, "hotkey_keys_released", return_value=False) as released,
        patch.object(backend, "insert_text") as insert,
    ):
        picker.try_popup_insertion({"name": "Happy", "text": "(≧▽≦)", "tags": []}, 0)
        released.assert_not_called()
        insert.assert_not_called()
    copy.assert_called_once_with("(≧▽≦)" + (" " if add_space else ""))
    popup.suspend_auto_close.assert_not_called()
    popup.restore_after_external_action.assert_not_called()
    picker.shutdown()


@pytest.mark.parametrize("backend_type", [X11PopupBackend, WaylandPopupBackend])
def test_linux_popup_buttons_replace_clipboard_on_each_selection(qapp, tmp_path, backend_type):
    settings = SettingsManager(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    items: list[Kaomoji] = [
        {"name": "Happy", "text": "ヾ(≧▽≦*)o", "tags": []},
        {"name": "Writing", "text": "φ(*￣0￣)", "tags": []},
    ]
    popup = PopupWindow([], items, settings)
    with patch("kaokey.platforms.linux.x11.popup_backend.X11Desktop"):
        backend = backend_type(qapp)
    clipboard = qapp.clipboard()
    picker = PopupCoordinator(Mock(), popup, settings, Mock(), clipboard.setText, backend=backend)
    try:
        popup.browser.apply_filters()
        for button, space in zip(popup.browser.kaomoji_buttons, (False, True), strict=True):
            settings.add_space_after_insert = space
            button.click()
            assert clipboard.text() == button.text() + (" " if space else "")
            assert not popup.auto_close_suspended
    finally:
        picker.shutdown()
        popup.deleteLater()


def test_kwin_cursor_placement_targets_only_picker_and_clamps():
    bridge = Mock(spec=KWinBridge)
    KWinBridge.place_at_cursor(bridge, POPUP_WINDOW_TITLE)
    script = bridge.execute.call_args.args[0]
    assert "workspace.cursorPos" in script
    assert "workspace.screenAt(p)" in script
    assert f'w.caption === "{POPUP_WINDOW_TITLE}"' in script
    assert "w.pid ===" in script
    assert "Math.max(a.x" in script
    assert "Math.max(a.y" in script


@pytest.mark.parametrize("visible", [False, True])
def test_wayland_placement_waits_for_exposure_and_skips_closed_windows(visible):
    window = Mock()
    window.title.return_value = POPUP_WINDOW_TITLE
    window.winId.return_value = 42
    window.isVisible.return_value = visible
    window.isExposed.side_effect = [False, True]
    backend = Mock(
        spec=WaylandPopupBackend,
        app=SimpleNamespace(allWindows=lambda: [window]),
        _kwin=SimpleNamespace(available=True, place_at_cursor=Mock()),
        _placement_window_id=42,
        _placement_attempts=20,
        _placement_timer=Mock(),
    )
    WaylandPopupBackend._place_exposed_popup(backend)
    backend._kwin.place_at_cursor.assert_not_called()
    if visible:
        backend._placement_timer.start.assert_called_once_with(16)
        WaylandPopupBackend._place_exposed_popup(backend)
        backend._kwin.place_at_cursor.assert_called_once_with(POPUP_WINDOW_TITLE)
    else:
        backend._placement_timer.start.assert_not_called()
