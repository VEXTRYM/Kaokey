import logging
from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QGuiApplication, QScreen

from kaokey.config.popup_constants import POPUP_CONTEXT_CAPTURE_TIMEOUT_MS
from kaokey.geometry import Rect
from kaokey.platforms.linux.common_popup_backend import (
    LinuxPopupBackendBase,
)
from kaokey.platforms.linux.x11.coordinates import native_rect_to_qt
from kaokey.platforms.linux.x11.desktop import X11Desktop
from kaokey.platforms.linux.x11.hotkey import (
    X11GlobalHotkey,
    X11HotkeyError,
    x11_hotkeys_available,
)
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
)

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class X11Activation:
    timestamp: int


class X11PopupBackend(LinuxPopupBackendBase):
    """X11 hotkeys and caret or pointer positioning for the clipboard picker."""

    def __init__(
        self,
        app: QGuiApplication,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(
            app,
            parent,
        )

        self._hotkey_available = x11_hotkeys_available()
        self._hotkey: X11GlobalHotkey | None = None
        try:
            self._desktop: X11Desktop | None = X11Desktop()
        except OSError:
            self._desktop = None

    @property
    def capabilities(
        self,
    ) -> PopupCapabilities:
        common = super().capabilities

        return PopupCapabilities(
            hotkey=self._hotkey_available,
            caret_positioning=self._desktop is not None or common.caret_positioning,
            window_positioning=common.window_positioning,
            reposition_after_show=True,
        )

    def _native_context(self) -> tuple[int | None, Rect | None, int | None]:
        if self._desktop is None:
            return None, None, None
        try:
            window = self._desktop.active_window()
            process_id = self._desktop.window_process_id(window) if window else None
            return window, self._desktop.pointer_rect(), process_id
        except OSError:
            return None, None, None

    def _merge_context(
        self,
        context: PopupContext,
        pointer: Rect | None,
        screens: Sequence[QScreen],
    ) -> PopupContext:
        rect = context.caret_rect or pointer
        screen = context.fallback_screen
        if rect is not None:
            rect, screen = native_rect_to_qt(rect, screens)
        _LOG.debug(
            "Popup anchor source=%s native caret=%s Qt anchor=%s",
            "caret" if context.caret_rect is not None else "pointer fallback",
            context.caret_rect,
            rect,
        )
        return PopupContext(target=None, caret_rect=rect, fallback_screen=screen)

    def capture_context(
        self,
        screens: Sequence[QScreen],
        *,
        process_id: int | None = None,
    ) -> PopupContext:
        _, pointer, native_process_id = self._native_context()
        context = super().capture_context(screens, process_id=native_process_id or process_id)
        return self._merge_context(context, pointer, screens)

    def capture_context_async(
        self,
        screens: Sequence[QScreen],
        callback: PopupContextCallback,
        *,
        process_id: int | None = None,
    ) -> None:
        # Keep the pointer position as a fallback if AT-SPI times out.
        _, pointer, native_process_id = self._native_context()
        completed = False

        def finish(context: PopupContext) -> None:
            nonlocal completed
            if completed:
                return
            completed = True
            callback(self._merge_context(context, pointer, screens))

        QTimer.singleShot(
            max(0, POPUP_CONTEXT_CAPTURE_TIMEOUT_MS - 100),
            lambda: finish(PopupContext(target=None)),
        )
        super().capture_context_async(screens, finish, process_id=native_process_id or process_id)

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

        try:
            candidate = X11GlobalHotkey(
                modifier,
                key,
                lambda timestamp: callback(
                    PopupHotkeyActivation(
                        X11Activation(timestamp),
                    )
                ),
                self,
            )
        except X11HotkeyError as error:
            on_error(
                PopupHotkeyRegistrationError(
                    str(error),
                    previous_hotkey_restored=previous_hotkey is not None,
                )
            )
            return

        if previous_hotkey is not None:
            previous_hotkey.unregister()

        try:
            candidate.register()
        except X11HotkeyError as error:
            candidate.close()

            restored = False

            if previous_hotkey is not None:
                try:
                    previous_hotkey.register()
                    restored = True
                except X11HotkeyError:
                    previous_hotkey.close()
                    self._hotkey = None

            on_error(
                PopupHotkeyRegistrationError(
                    str(error),
                    previous_hotkey_restored=restored,
                )
            )
            return

        self._hotkey = candidate
        self.prepare_accessibility()

        if previous_hotkey is not None:
            previous_hotkey.close()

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
        hotkey = self._hotkey

        if self._desktop is not None:
            self._desktop.close()
            self._desktop = None

        if hotkey is None:
            return

        hotkey.close()
        hotkey.deleteLater()
        self._hotkey = None

    def hotkey_keys_released(
        self,
    ) -> bool:
        hotkey = self._hotkey

        if hotkey is None:
            return True

        return hotkey.keys_released()

    def activation_requires_retry(
        self,
        activation: PopupHotkeyActivation,
    ) -> bool:
        return isinstance(activation.payload, X11Activation)

    def request_popup_activation(
        self,
        window_id: int,
        activation: PopupHotkeyActivation,
    ) -> bool:
        hotkey = self._hotkey
        payload = activation.payload
        timestamp = payload.timestamp if isinstance(payload, X11Activation) else None

        try:
            if self._desktop is not None:
                self._desktop.request_window_activation(window_id, timestamp)
            elif hotkey is not None and timestamp is not None and timestamp > 0:
                hotkey.request_window_activation(window_id, timestamp)
            else:
                return False
        except OSError:
            return False

        return True
