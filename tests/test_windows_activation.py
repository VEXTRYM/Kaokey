from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kaokey.platforms.popup_backend import PopupContext, PopupHotkeyActivation
from kaokey.platforms.windows import popup_backend, window_activation
from kaokey.ui.coordinators.popup_coordinator import PopupCoordinator


@pytest.mark.parametrize("foreground,expected", [(300, True), (100, False)])
def test_native_activation_pins_picker_and_checks_foreground(monkeypatch, foreground, expected):
    user32 = Mock()
    user32.GetForegroundWindow.return_value = foreground
    monkeypatch.setattr(window_activation, "_load_user32", lambda: user32)
    monkeypatch.setattr(window_activation.sys, "platform", "win32")
    assert window_activation.activate_popup_window(300) is expected
    user32.SetForegroundWindow.assert_called_once()
    assert user32.SetForegroundWindow.call_args.args[0].value == 300
    assert user32.SetWindowPos.call_count == 2
    for call in user32.SetWindowPos.call_args_list:
        assert call.args[0].value == 300
        assert call.args[-1] == 0x13


def test_native_activation_rejects_destroyed_window(monkeypatch):
    user32 = Mock()
    user32.IsWindow.return_value = False
    monkeypatch.setattr(window_activation, "_load_user32", lambda: user32)
    monkeypatch.setattr(window_activation.sys, "platform", "win32")
    assert not window_activation.activate_popup_window(300)
    user32.SetForegroundWindow.assert_not_called()


def test_initial_open_activates_without_an_insertion_guard(qapp, monkeypatch):
    activate = Mock(return_value=True)
    monkeypatch.setattr(popup_backend, "activate_popup_window", activate)
    backend = popup_backend.WindowsPopupBackend(qapp)
    popup = Mock()
    popup.winId.return_value = 300
    callbacks = []
    monkeypatch.setattr(
        "kaokey.ui.coordinators.popup_coordinator.QTimer.singleShot",
        lambda delay, callback: callbacks.append(callback),
    )
    activation = PopupHotkeyActivation()
    picker = SimpleNamespace(
        session_id=1, pending_context_session_id=1,
        backend=backend, popup_window=popup, host_window=Mock(),
    )
    picker._request_popup_activation = lambda session, data: (
        PopupCoordinator._request_popup_activation(picker, session, data)
    )
    picker._finish_popup_activation = lambda session, data: (
        PopupCoordinator._finish_popup_activation(picker, session, data)
    )
    PopupCoordinator._finish_show_popup(
        picker, 1, PopupContext(target=100), False, activation,
    )
    popup.suspend_auto_close.assert_called_once()
    popup.show_popup.assert_called_once()
    activate.assert_called_once_with(300)
    popup.resume_auto_close.assert_not_called()
    callbacks.pop(0)()
    assert activate.call_count == 2
    popup.focus_search.assert_called_once()
    popup.resume_auto_close.assert_not_called()
    callbacks.pop(0)()
    popup.resume_auto_close.assert_called_once()
