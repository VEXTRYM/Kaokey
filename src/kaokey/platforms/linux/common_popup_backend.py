import logging
import threading
import time
from collections.abc import Sequence

from PySide6.QtCore import (
    QObject,
    QPoint,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QGuiApplication,
    QScreen,
)

from kaokey.geometry import Rect
from kaokey.platforms.linux.dbus import ensure_accessibility_enabled
from kaokey.platforms.linux.native_accessibility import LinuxAccessibility
from kaokey.platforms.popup_backend import (
    PopupCapabilities,
    PopupContext,
    PopupContextCallback,
    UnavailablePopupBackend,
)

_LOG = logging.getLogger(__name__)


class LinuxPopupBackendBase(UnavailablePopupBackend):
    """Read the caret position for popup placement without retaining a target."""

    _context_captured = Signal(int, object)

    def __init__(
        self,
        app: QGuiApplication,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)

        self.app = app
        self.accessibility = LinuxAccessibility()
        self._accessibility_available = self.accessibility.available
        self._accessibility_requested = False
        self._context_capture_serial = 0
        self._context_capture_in_progress = False
        self._context_capture_request: tuple[
            int,
            tuple[QScreen, ...],
            PopupContextCallback,
        ] | None = None
        self._context_captured.connect(self._finish_context_capture)

    def prepare_accessibility(self) -> bool:
        """Activate toolkit accessibility when the user enables the picker."""
        if self._accessibility_requested:
            return True
        if not self._accessibility_available:
            return False
        self._accessibility_requested = ensure_accessibility_enabled()
        _LOG.debug("Toolkit accessibility enabled: %s", self._accessibility_requested)
        return self._accessibility_requested

    @property
    def capabilities(
        self,
    ) -> PopupCapabilities:
        return PopupCapabilities(
            caret_positioning=self._accessibility_available,
            window_positioning=True,
        )

    def capture_context(
        self,
        screens: Sequence[QScreen],
        *,
        process_id: int | None = None,
    ) -> PopupContext:
        caret_rect = _capture_caret(self.accessibility, process_id)
        return PopupContext(
            target=None,
            caret_rect=caret_rect,
            fallback_screen=_screen_for_rect(
                caret_rect,
                screens,
            ),
        )

    def capture_context_async(
        self,
        screens: Sequence[QScreen],
        callback: PopupContextCallback,
        *,
        process_id: int | None = None,
    ) -> None:
        # A single hung AT-SPI provider must not create an unbounded number of
        # blocked worker threads if the user presses the hotkey repeatedly.
        if self._context_capture_in_progress:
            callback(PopupContext(target=None))
            return

        self._context_capture_serial += 1
        serial = self._context_capture_serial

        self._context_capture_in_progress = True
        self._context_capture_request = (
            serial,
            tuple(screens),
            callback,
        )

        threading.Thread(
            target=self._capture_context_worker,
            args=(serial, process_id),
            name=f"kaokey-atspi-capture-{serial}",
            daemon=True,
        ).start()

    def _capture_context_worker(
        self,
        serial: int,
        process_id: int | None = None,
    ) -> None:
        accessibility = LinuxAccessibility()
        caret_rect: Rect | None = None
        started = time.monotonic()

        try:
            caret_rect = _capture_caret(accessibility, process_id)
        except Exception:  # noqa: BLE001 - external provider may fail unpredictably
            _LOG.debug("Caret capture failed", exc_info=True)
        finally:
            accessibility.close()
            _LOG.debug("Caret capture took %.0f ms; rect=%s", (time.monotonic() - started) * 1000, caret_rect)

        self._context_captured.emit(serial, caret_rect)

    @Slot(int, object)
    def _finish_context_capture(
        self,
        serial: int,
        caret_rect: Rect | None,
    ) -> None:
        request = self._context_capture_request

        if request is None or request[0] != serial:
            return

        _, screens, callback = request
        self._context_capture_request = None
        self._context_capture_in_progress = False

        callback(
            PopupContext(
                target=None,
                caret_rect=caret_rect,
                fallback_screen=_screen_for_rect(
                    caret_rect,
                    screens,
                ),
            )
        )


def _capture_caret(accessibility: LinuxAccessibility, process_id: int | None) -> Rect | None:
    target = accessibility.capture_target(process_id=process_id)
    if target is None:
        return None
    try:
        return accessibility.caret_rect(target)
    finally:
        target.close()


def _screen_for_rect(
    rect: Rect | None,
    screens: Sequence[QScreen],
) -> QScreen | None:
    if rect is None:
        return None

    point = QPoint(
        rect.x,
        rect.y,
    )

    for screen in screens:
        if screen.geometry().contains(point):
            return screen

    return None
