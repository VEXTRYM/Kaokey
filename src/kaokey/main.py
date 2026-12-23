import logging
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from kaokey.application.app_state import AppState
from kaokey.application.single_instance import (
    SingleInstanceCoordinator,
)
from kaokey.config.constants import (
    APPLICATION_ID,
    APPLICATION_NAME,
    DATA_PATH,
    ICON_PATH,
    LINUX_DESKTOP_ICON_NAME,
    ORGANIZATION_NAME,
    SINGLE_INSTANCE_SERVER_NAME,
)
from kaokey.config.i18n import TranslationManager
from kaokey.config.settings import SettingsManager
from kaokey.persistence.storage import load_data, restore_default_library
from kaokey.platforms.share_protocol import (
    SHARE_SCHEME,
    ShareLink,
    register_windows_handler,
)
from kaokey.platforms.startup import STARTUP_LAUNCH_ARGUMENT
from kaokey.ui.desktop_share_dialog import DesktopShareDialog
from kaokey.ui.main_window import MainWindow
from kaokey.ui.styling.styles import KaokeyStyle
from kaokey.ui.styling.unicode_fonts import font_with_unicode_fallbacks


def load_startup_state() -> AppState | None:
    buttons = QMessageBox.StandardButton
    while True:
        try:
            return AppState.load()
        except (OSError, ValueError, RecursionError) as error:
            options = buttons.Retry | buttons.Cancel
            if isinstance(error, (ValueError, RecursionError)) and DATA_PATH.is_file():
                options |= buttons.RestoreDefaults
            choice = QMessageBox.critical(
                None, f"Could not open the {APPLICATION_NAME} library",
                f"{DATA_PATH}\n\n{error}", options, buttons.Cancel,
            )
        if choice == buttons.Retry:
            continue
        if choice != buttons.RestoreDefaults:
            return None
        if QMessageBox.question(
            None, "Restore default library?",
            "Keep a backup of the unreadable file and replace it with the default library?",
            buttons.Yes | buttons.No, buttons.No,
        ) != buttons.Yes:
            continue
        try:
            backup = restore_default_library()
        except (OSError, ValueError, RecursionError) as error:
            QMessageBox.warning(None, "Restore failed", str(error))
        else:
            QMessageBox.information(None, APPLICATION_NAME, f"Original saved to {backup}")


def main() -> None:
    start_hidden = STARTUP_LAUNCH_ARGUMENT in sys.argv[1:]

    app = QApplication([])

    app.setOrganizationName(ORGANIZATION_NAME)
    app.setApplicationName(APPLICATION_NAME)
    app.setApplicationDisplayName(APPLICATION_NAME)
    app.setDesktopFileName(APPLICATION_ID)

    app_icon = QIcon(str(ICON_PATH))

    if app_icon.isNull():
        app_icon = QIcon.fromTheme(
            LINUX_DESKTOP_ICON_NAME
        )

    app.setWindowIcon(app_icon)

    share_uri = next((arg for arg in sys.argv[1:] if arg.lower().startswith(SHARE_SCHEME)), None)
    if share_uri is not None:
        try:
            link = ShareLink.parse(share_uri)
        except ValueError as error:
            QMessageBox.warning(None, APPLICATION_NAME, str(error))
            return

        try:
            data = load_data(read_only=True)
        except (OSError, ValueError, RecursionError):
            logging.getLogger(__name__).exception("Could not read the library for desktop share")
            QMessageBox.warning(None, APPLICATION_NAME, f"Could not open the {APPLICATION_NAME} library.")
            return
        app.setStyle(KaokeyStyle(app.style()))
        app.setFont(font_with_unicode_fallbacks(app.font()))
        DesktopShareDialog(data, link).exec()
        return

    try:
        single_instance = SingleInstanceCoordinator(SINGLE_INSTANCE_SERVER_NAME)
        if not single_instance.claim_primary_instance():
            return
    except OSError as error:
        QMessageBox.critical(None, APPLICATION_NAME, str(error))
        return

    try:
        run_primary(app, single_instance, start_hidden)
    finally:
        single_instance.close()


def run_primary(
    app: QApplication, single_instance: SingleInstanceCoordinator, start_hidden: bool,
) -> None:
    state = load_startup_state()
    if state is None:
        return
    try:
        register_windows_handler()
    except OSError:
        logging.getLogger(__name__).exception("Could not register the %s link handler", APPLICATION_NAME)

    settings = SettingsManager.create_default()

    translations = TranslationManager(app)
    translations.apply_language(settings.language)

    app.setStyle(KaokeyStyle(app.style()))
    app.setFont(font_with_unicode_fallbacks(app.font()))

    window = MainWindow(
        settings,
        translations,
        state,
    )
    single_instance.activation_requested.connect(window.show_main_window)

    # A normal launch opens the main window. Platform autostart integrations
    # pass --startup, in which case Kaokey quietly lives in the tray. If the tray
    # is unavailable, showing the window is safer than becoming unreachable.
    if not start_hidden or window.tray_controller is None:
        window.show()

    app.exec()


if __name__ == "__main__":
    main()
