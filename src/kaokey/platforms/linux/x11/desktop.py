"""X11 window tracking and popup activation."""

import ctypes
from collections.abc import Iterator
from contextlib import contextmanager

from kaokey.geometry import Rect
from kaokey.platforms.linux.x11.xlib import (
    ATOM,
    DISPLAY,
    PROP_MODE_REPLACE,
    PROPERTY_CHANGE_MASK,
    WINDOW,
    X11Connection,
    XErrorEvent,
    XErrorHandler,
    XEvent,
)


class X11Desktop:
    def __init__(self) -> None:
        self.connection = X11Connection()
        connection = self.connection
        # An unmapped private window supplies PropertyNotify server timestamps
        # for EWMH activation. Wall-clock time is not an X server timestamp.
        self._time_window = int(connection.x11.lib.XCreateSimpleWindow(
            connection.display, connection.root_window, 0, 0, 1, 1, 0, 0, 0,
        ))
        connection.x11.lib.XSelectInput(
            connection.display, self._time_window, PROPERTY_CHANGE_MASK,
        )

    def close(self) -> None:
        if self.connection.display and self._time_window:
            self.connection.x11.lib.XDestroyWindow(
                self.connection.display, self._time_window,
            )
            self._time_window = 0
        self.connection.close()

    def server_timestamp(self) -> int:
        connection = self.connection
        value = ctypes.c_ubyte(0)
        connection.x11.lib.XChangeProperty(
            connection.display, self._time_window,
            connection._atom("_KAOKEY_TIMESTAMP"), connection._atom("INTEGER"),
            8, PROP_MODE_REPLACE, ctypes.byref(value), 1,
        )
        event = XEvent()
        connection.x11.lib.XWindowEvent(
            connection.display, self._time_window,
            PROPERTY_CHANGE_MASK, ctypes.byref(event),
        )
        return int(event.xproperty.time)

    @contextmanager
    def _checked(self) -> Iterator[None]:
        """Handle windows disappearing while querying X11."""
        lib = self.connection.x11.lib
        errors: list[int] = []

        @XErrorHandler
        def handler(_display: DISPLAY, error: ctypes.c_void_p) -> int:
            event = ctypes.cast(error, ctypes.POINTER(XErrorEvent)).contents
            errors.append(int(event.error_code))
            return 0

        previous = lib.XSetErrorHandler(ctypes.cast(handler, ctypes.c_void_p))
        try:
            yield
        finally:
            lib.XSync(self.connection.display, 0)
            lib.XSetErrorHandler(previous)
        if errors:
            raise OSError(f"X11 window is no longer available (error {errors[0]}).")

    def _property(self, window: int, name: str) -> int | None:
        connection = self.connection
        value = ctypes.POINTER(ctypes.c_ubyte)()
        actual_type = ATOM()
        actual_format = ctypes.c_int()
        count = ctypes.c_ulong()
        remaining = ctypes.c_ulong()
        status = connection.x11.lib.XGetWindowProperty(
            connection.display, window, connection._atom(name), 0, 1, 0, 0,
            ctypes.byref(actual_type), ctypes.byref(actual_format),
            ctypes.byref(count), ctypes.byref(remaining), ctypes.byref(value),
        )
        try:
            if status != 0 or actual_format.value != 32 or count.value != 1 or not value:
                return None
            return int(ctypes.cast(value, ctypes.POINTER(ctypes.c_ulong))[0])
        finally:
            if value:
                connection.x11.lib.XFree(value)

    def active_window(self) -> int | None:
        with self._checked():
            window = self._property(self.connection.root_window, "_NET_ACTIVE_WINDOW")
        return window if window and window > 1 else None

    def window_process_id(self, window: int) -> int | None:
        with self._checked():
            return self._property(window, "_NET_WM_PID") or None

    def request_window_activation(self, window: int, timestamp: int | None = None) -> None:
        with self._checked():
            self.connection.request_window_activation(window, timestamp or self.server_timestamp())

    def pointer_rect(self) -> Rect | None:
        connection = self.connection
        root, child = WINDOW(), WINDOW()
        root_x, root_y = ctypes.c_int(), ctypes.c_int()
        win_x, win_y = ctypes.c_int(), ctypes.c_int()
        mask = ctypes.c_uint()
        with self._checked():
            found = connection.x11.lib.XQueryPointer(
                connection.display, connection.root_window,
                ctypes.byref(root), ctypes.byref(child),
                ctypes.byref(root_x), ctypes.byref(root_y),
                ctypes.byref(win_x), ctypes.byref(win_y), ctypes.byref(mask),
            )
        return Rect(root_x.value, root_y.value, 1, 1) if found else None
