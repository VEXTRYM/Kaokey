import ctypes
from unittest.mock import Mock

import pytest

from kaokey.platforms.windows import insertion_guard
from kaokey.platforms.windows.insertion import INPUT_EXTRA_INFO, build_unicode_inputs


def make_guard():
    guard = insertion_guard.WindowsInsertionGuard()
    guard._user32 = Mock()
    guard._user32.CallNextHookEx.return_value = 42
    guard._hook = 123
    guard._popup = 300
    guard._target = 100
    guard._deadline = float("inf")
    return guard


def key_event(guard, key=27, flags=0, extra=0):
    event = insertion_guard.KeyboardHookEvent(
        vkCode=key, flags=flags, dwExtraInfo=extra,
    )
    return guard._keyboard_event(0, 0, ctypes.addressof(event))


def test_keys_are_blocked_until_release_even_after_focus_returns(qapp):
    guard = make_guard()
    assert key_event(guard) == 1  # Esc must not reach the target.
    guard._user32.GetForegroundWindow.return_value = 300
    guard._check_focus()
    assert guard._hook  # Still draining a held Esc.
    assert key_event(guard) == 1  # Auto-repeat cannot close the picker.
    assert key_event(guard, key=65) == 42  # New input works in the picker.
    assert key_event(guard, flags=0x80) == 1
    guard._check_focus()
    guard._user32.UnhookWindowsHookEx.assert_called_once_with(123)
    assert guard._hook is None


def test_only_kaokey_injection_passes_during_handoff(qapp):
    guard = make_guard()
    assert key_event(guard, flags=0x10, extra=INPUT_EXTRA_INFO) == 42
    assert key_event(guard, flags=0x10, extra=999) == 1
    # A modifier pressed before insertion must not remain logically held.
    assert key_event(guard, key=16, flags=0x80) == 42
    assert all(event.ki.dwExtraInfo == INPUT_EXTRA_INFO
               for event in build_unicode_inputs("(^_^)😀"))
    guard.stop()


@pytest.mark.parametrize("foreground,visible,expired", [
    (999, True, False), (100, False, False), (100, True, True),
])
def test_hook_is_removed_on_switch_close_or_timeout(qapp, foreground, visible, expired):
    guard = make_guard()
    guard._user32.GetForegroundWindow.return_value = foreground
    guard._user32.IsWindowVisible.return_value = visible
    if expired:
        guard._deadline = 0
    guard._check_focus()
    guard._user32.UnhookWindowsHookEx.assert_called_once_with(123)


def test_native_pin_and_hook_are_installed_before_handoff(qapp, monkeypatch):
    user32 = Mock()
    user32.GetForegroundWindow.return_value = 300
    user32.SetWindowsHookExW.return_value = 123
    monkeypatch.setattr(insertion_guard, "_load_user32", lambda: user32)
    monkeypatch.setattr(insertion_guard.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    guard = insertion_guard.WindowsInsertionGuard()
    assert guard.start(100, 300)
    pin = user32.SetWindowPos.call_args.args
    assert pin[0].value == 300 and pin[1].value == ctypes.c_void_p(-1).value
    assert pin[-1] == 0x13  # NOMOVE | NOSIZE | NOACTIVATE
    guard.stop()


def test_failed_hook_prevents_unprotected_handoff(qapp, monkeypatch):
    user32 = Mock()
    user32.GetForegroundWindow.return_value = 300
    user32.SetWindowsHookExW.return_value = None
    monkeypatch.setattr(insertion_guard, "_load_user32", lambda: user32)
    monkeypatch.setattr(insertion_guard.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    guard = insertion_guard.WindowsInsertionGuard()
    assert not guard.start(100, 300)
    assert not guard._timer.isActive()
