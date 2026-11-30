"""Native foreground activation for the Windows picker."""

import ctypes
import sys

from kaokey.platforms.windows.insertion import DWORD, HWND, _load_user32


def activate_popup_window(window_id: int) -> bool:
    """Raise the existing picker HWND and direct keyboard input to it."""
    if sys.platform != "win32" or not window_id:
        return False

    user32 = _load_user32()
    user32.IsWindow.argtypes = [HWND]
    user32.IsWindow.restype = ctypes.c_int
    user32.SetWindowPos.argtypes = [
        HWND, HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, DWORD,
    ]
    user32.SetWindowPos.restype = ctypes.c_int
    user32.SetForegroundWindow.argtypes = [HWND]
    user32.SetForegroundWindow.restype = ctypes.c_int
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = HWND

    hwnd = HWND(window_id)
    if not user32.IsWindow(hwnd):
        return False

    # Qt's activateWindow() alone can leave a browser in the foreground.
    # Pin without remapping, resizing or moving the picker, then explicitly
    # request foreground focus in response to the user's hotkey.
    flags = 0x0001 | 0x0002 | 0x0010  # NOSIZE | NOMOVE | NOACTIVATE
    if not user32.SetWindowPos(hwnd, HWND(-1), 0, 0, 0, 0, flags):
        return False
    user32.SetForegroundWindow(hwnd)
    # Activation can reorder topmost windows (including fullscreen browsers).
    user32.SetWindowPos(hwnd, HWND(-1), 0, 0, 0, 0, flags)
    return int(user32.GetForegroundWindow() or 0) == window_id
