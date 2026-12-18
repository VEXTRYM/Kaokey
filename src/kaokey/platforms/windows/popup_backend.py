import logging
import threading
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass

from PySide6.QtCore import (
    QCoreApplication,
    QObject,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import QGuiApplication, QScreen

from kaokey.config.popup_constants import POPUP_CONTEXT_CAPTURE_TIMEOUT_MS
from kaokey.platforms.popup_backend import (
    PopupCapabilities,
    PopupContext,
    PopupContextCallback,
    PopupHotkey,
    PopupHotkeyActivation,
    PopupHotkeyActivationCallback,
    PopupHotkeyRegistrationCallback,
    PopupHotkeyRegistrationError,
    PopupHotkeyRegistrationErrorCallback,
    PopupInsertionResult,
)
from kaokey.platforms.windows.coordinates import (
    convert_native_rect,
    screen_for_native_rect,
)
from kaokey.platforms.windows.foreground import (
    WindowsForegroundContext,
    capture_foreground_context,
)
from kaokey.platforms.windows.hotkey import (
    HotkeyRegistrationError,
    WindowsGlobalHotkey,
)
from kaokey.platforms.windows.insertion import (
    get_foreground_window_handle,
    global_hotkey_keys_released,
    insert_text_into_native_edit,
    insert_unicode_text,
)
from kaokey.platforms.windows.insertion_guard import WindowsInsertionGuard
from kaokey.platforms.windows.window_activation import activate_popup_window


@dataclass(frozen=True)
class WindowsPopupTarget:
    """Native Windows target captured before the popup takes focus."""

    window_handle: int | None
    focus_handle: int | None


class WindowsPopupBackend(QObject):
    """Windows implementation of the services used by PopupCoordinator."""

    _captured = Signal(object)

    def __init__(
        self,
        app: QCoreApplication,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)

        self.app = app
        self._capture_busy = False
        self._pending_capture: tuple[WindowsForegroundContext, PopupContextCallback] | None = None
        self._captured.connect(self._finish_capture)
        self._capture_timer = QTimer(self)
        self._capture_timer.setSingleShot(True)
        self._capture_timer.timeout.connect(self._fallback_capture)
        self._hotkey: WindowsGlobalHotkey | None = None
        self._insertion_guard = WindowsInsertionGuard(self)
        app.aboutToQuit.connect(self._insertion_guard.stop)

    @property
    def capabilities(
        self,
    ) -> PopupCapabilities:
        return PopupCapabilities(
            hotkey=True,
            target_capture=True,
            caret_positioning=True,
            window_positioning=True,
            text_insertion=True,
        )

    @property
    def active_hotkey(
        self,
    ) -> PopupHotkey | None:
        hotkey = self._hotkey

        if hotkey is None:
            return None

        return PopupHotkey(
            modifier=hotkey.modifier,
            key=hotkey.key,
            label=hotkey.label,
        )

    def capture_context(
        self,
        screens: Sequence[QScreen],
    ) -> PopupContext:
        return self._to_context(capture_foreground_context(), screens)

    @staticmethod
    def _to_context(
        native_context: WindowsForegroundContext, screens: Sequence[QScreen],
    ) -> PopupContext:

        target = WindowsPopupTarget(
            window_handle=native_context.window_handle,
            focus_handle=native_context.focus_window_handle,
        )

        fallback_screen: QScreen | None = None

        if native_context.window_rect is not None:
            fallback_screen = screen_for_native_rect(
                native_context.window_rect,
                screens,
            )

        caret_rect = None

        if native_context.caret_rect is not None:
            converted = convert_native_rect(
                native_context.caret_rect,
                screens,
            )

            if converted is not None:
                caret_rect, caret_screen = converted
                fallback_screen = caret_screen

        return PopupContext(
            target=target,
            caret_rect=caret_rect,
            fallback_screen=fallback_screen,
        )

    def capture_context_async(
        self,
        screens: Sequence[QScreen],
        callback: PopupContextCallback,
    ) -> None:
        # Freeze the target before any worker starts. The worker's result can
        # improve placement, but cannot redirect insertion to a different HWND.
        native = capture_foreground_context(native_only=True)
        if self._capture_busy or native.window_handle is None:
            self._pending_capture = None
            self._capture_timer.stop()
            callback(self._to_context(native, screens))
            return
        self._pending_capture = (native, callback)
        self._capture_busy = True
        self._capture_timer.start(POPUP_CONTEXT_CAPTURE_TIMEOUT_MS - 100)
        threading.Thread(target=self._probe_caret, name="kaokey-caret", daemon=True).start()

    def _probe_caret(self) -> None:
        result = None
        try:
            # UIA and MSAA initialize and release COM on this same thread.
            result = capture_foreground_context()
        except Exception:
            logging.getLogger(__name__).exception("Could not query caret")
        try:
            self._captured.emit(result)
        except RuntimeError:
            # The application was closed while a provider was blocked.
            return

    def _fallback_capture(self) -> None:
        self._deliver_capture(None)

    @Slot(object)
    def _finish_capture(self, result: WindowsForegroundContext | None) -> None:
        self._capture_busy = False
        self._capture_timer.stop()
        self._deliver_capture(result)

    def _deliver_capture(self, result: WindowsForegroundContext | None) -> None:
        pending = self._pending_capture
        self._pending_capture = None
        if pending is None:
            return
        native, callback = pending
        if (result is not None and result.window_handle == native.window_handle
                and result.focus_window_handle == native.focus_window_handle
                and result.caret_rect is not None):
            native = result
        callback(self._to_context(native, QGuiApplication.screens()))

    def set_hotkey(
        self,
        modifier: str,
        key: str,
        callback: PopupHotkeyActivationCallback,
        on_registered: PopupHotkeyRegistrationCallback,
        on_error: PopupHotkeyRegistrationErrorCallback,
    ) -> None:
        previous_hotkey = self._hotkey

        if previous_hotkey is not None and (
            previous_hotkey.modifier,
            previous_hotkey.key,
        ) == (
            modifier,
            key,
        ):
            on_registered(
                PopupHotkey(
                    modifier=previous_hotkey.modifier,
                    key=previous_hotkey.key,
                    label=previous_hotkey.label,
                )
            )
            return

        if previous_hotkey is not None:
            previous_hotkey.unregister()

        candidate = WindowsGlobalHotkey(
            self.app,
            modifier,
            key,
            self,
        )

        def dispatch_activation() -> None:
            if self._hotkey is candidate:
                callback(PopupHotkeyActivation())

        # A native WM_HOTKEY filter is still on the Windows input dispatch
        # stack here. Capturing the caret may call COM/UI Automation, so run
        # that work after the native event has returned to Qt.
        candidate.activated.connect(
            lambda: QTimer.singleShot(0, dispatch_activation)
        )

        try:
            candidate.register()

        except HotkeyRegistrationError as error:
            candidate.deleteLater()

            restored = False

            if previous_hotkey is not None:
                try:
                    previous_hotkey.register()
                    restored = True
                except HotkeyRegistrationError:
                    self._hotkey = None

            on_error(
                PopupHotkeyRegistrationError(
                    str(error),
                    previous_hotkey_restored=restored,
                )
            )
            return

        self._hotkey = candidate

        if previous_hotkey is not None:
            previous_hotkey.deleteLater()

        on_registered(
            PopupHotkey(
                modifier=candidate.modifier,
                key=candidate.key,
                label=candidate.label,
            )
        )

    def clear_hotkey(
        self,
    ) -> None:
        self._capture_timer.stop()
        self._pending_capture = None
        self._insertion_guard.stop()
        hotkey = self._hotkey

        if hotkey is None:
            return

        hotkey.unregister()
        hotkey.deleteLater()

        self._hotkey = None

    def hotkey_keys_released(
        self,
    ) -> bool:
        hotkey = self._hotkey

        if hotkey is None:
            return True

        return global_hotkey_keys_released(
            hotkey.release_virtual_keys,
        )

    def activation_scope(
        self,
        activation: PopupHotkeyActivation,
    ) -> AbstractContextManager[None]:
        del activation
        return nullcontext()

    def activation_requires_retry(
        self,
        activation: PopupHotkeyActivation,
    ) -> bool:
        del activation
        # Run native activation after show(), then once more after Qt has
        # mapped the tool window. Suppress auto-close during that handoff.
        return True

    def request_popup_activation(
        self,
        window_id: int,
        activation: PopupHotkeyActivation,
    ) -> bool:
        del activation
        return activate_popup_window(window_id)

    def insert_text(
        self,
        target: object,
        text: str,
        *,
        before_focus_transfer: Callable[[], None],
    ) -> PopupInsertionResult:
        if not isinstance(
            target,
            WindowsPopupTarget,
        ):
            return PopupInsertionResult(inserted=False)

        direct_inserted = insert_text_into_native_edit(
            target.focus_handle,
            text,
        )

        if direct_inserted is None:
            return PopupInsertionResult(inserted=False, uncertain=True)

        if direct_inserted:
            return PopupInsertionResult(
                inserted=True,
                focus_transferred=False,
            )

        if target.window_handle is None:
            return PopupInsertionResult(inserted=False)

        popup = QGuiApplication.focusWindow()
        if popup is None or not self._insertion_guard.start(
            target.window_handle, int(popup.winId()),
        ):
            return PopupInsertionResult(inserted=False)

        try:
            before_focus_transfer()
            inserted = insert_unicode_text(
                target.window_handle,
                text,
                after_focus_transfer=self._insertion_guard.keep_popup_on_top,
            )
        except Exception:
            self._insertion_guard.stop()
            raise

        return PopupInsertionResult(
            inserted=inserted,
            focus_transferred=inserted,
        )

    def target_still_active(
        self,
        target: object,
    ) -> bool:
        if not isinstance(
            target,
            WindowsPopupTarget,
        ):
            return True

        if target.window_handle is None:
            return True

        foreground_handle = get_foreground_window_handle()

        if foreground_handle is None:
            return True

        return foreground_handle == target.window_handle
