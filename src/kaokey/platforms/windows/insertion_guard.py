"""Keep the picker visible and isolate keyboard input during focus handoff."""

import ctypes
import sys
from time import monotonic
from typing import Any

from PySide6.QtCore import QObject, QTimer

from kaokey.platforms.windows.insertion import (
    DWORD,
    HWND,
    INPUT_EXTRA_INFO,
    LPARAM,
    LRESULT,
    ULONG_PTR,
    WPARAM,
    _load_user32,
)


class KeyboardHookEvent(ctypes.Structure):
    _fields_ = [
        ("vkCode", DWORD),
        ("scanCode", DWORD),
        ("flags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class WindowsInsertionGuard(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._user32: Any = None
        self._hook: Any = None
        self._callback: Any = None
        self._blocked_keys: set[int] = set()
        self._popup = 0
        self._target = 0
        self._deadline = 0.0
        self._restored = False
        self._timer = QTimer(self)
        self._timer.setInterval(10)
        self._timer.timeout.connect(self._check_focus)

    def start(self, target: int, popup: int) -> bool:
        if sys.platform != "win32":
            return True
        if self._hook:
            return False

        user32 = self._user32 = _load_user32()
        hook_type = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, hook_type, HWND, DWORD]
        user32.SetWindowsHookExW.restype = HWND
        user32.CallNextHookEx.argtypes = [HWND, ctypes.c_int, WPARAM, LPARAM]
        user32.CallNextHookEx.restype = LRESULT
        user32.UnhookWindowsHookEx.argtypes = [HWND]
        user32.UnhookWindowsHookEx.restype = ctypes.c_int
        user32.GetForegroundWindow.restype = HWND
        user32.SetForegroundWindow.argtypes = [HWND]
        user32.SetForegroundWindow.restype = ctypes.c_int
        user32.IsWindowVisible.argtypes = [HWND]
        user32.IsWindowVisible.restype = ctypes.c_int
        user32.SetWindowPos.argtypes = [
            HWND, HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, DWORD,
        ]
        user32.SetWindowPos.restype = ctypes.c_int
        self._popup = popup
        self._target = target
        if not popup or int(user32.GetForegroundWindow() or 0) != popup:
            return False

        # Do not recreate/remap the Qt window to change flags during insertion.
        # Pin the existing HWND without activation, movement or resizing.
        if not self.keep_popup_on_top():
            return False

        self._callback = hook_type(self._keyboard_event)
        self._hook = user32.SetWindowsHookExW(13, self._callback, None, 0)
        if not self._hook:
            self._callback = None
            return False
        self._restored = False
        self._blocked_keys.clear()
        self._deadline = monotonic() + 2
        self._timer.start()
        return True

    def keep_popup_on_top(self) -> bool:
        if sys.platform != "win32":
            return True
        return bool(self._user32.SetWindowPos(
            HWND(self._popup), HWND(-1), 0, 0, 0, 0, 0x13,
        ))

    def _keyboard_event(self, code: int, message: int, address: int) -> int:
        if code >= 0:
            event = KeyboardHookEvent.from_address(address)
            # Only Kaokey's own Unicode injection may reach the target.
            own_input = event.flags & 0x10 and event.dwExtraInfo == INPUT_EXTRA_INFO
            if not own_input:
                key = int(event.vkCode)
                key_up = bool(event.flags & 0x80)
                if not self._restored or key in self._blocked_keys:
                    if key_up:
                        # Let releases of keys pressed before the guard through
                        # so the destination does not retain a stuck modifier.
                        if key not in self._blocked_keys:
                            return self._user32.CallNextHookEx(
                                self._hook, code, message, address,
                            )
                        self._blocked_keys.discard(key)
                    else:
                        self._blocked_keys.add(key)
                    return 1
        return self._user32.CallNextHookEx(self._hook, code, message, address)

    def _check_focus(self) -> None:
        if not self._user32.IsWindowVisible(HWND(self._popup)):
            self.stop()
            return
        foreground = int(self._user32.GetForegroundWindow() or 0)
        if foreground == self._popup:
            self._restored = True
            # Drain held keys too: an Esc/Enter repeat must not reach the picker.
            if not self._blocked_keys:
                self.stop()
        elif self._restored or foreground != self._target:
            # A deliberate switch to another app ends the protected handoff.
            self.stop()
        if self._hook and not self._restored and monotonic() >= self._deadline:
            # Never leave a global hook blocking input after a failed restore.
            self.stop()

    def stop(self) -> None:
        self._timer.stop()
        if self._hook:
            self._user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
        self._blocked_keys.clear()

