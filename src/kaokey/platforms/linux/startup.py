import os
import sys
from pathlib import Path

from kaokey.config.constants import (
    APPLICATION_ID,
    LINUX_DESKTOP_ICON_NAME,
)
from kaokey.platforms.startup import (
    STARTUP_LAUNCH_ARGUMENT,
)

AUTOSTART_DIRECTORY_NAME = "autostart"


def _entry_fields(lines: list[str]) -> dict[str, tuple[int, str]]:
    """Keep the original lines so desktop-specific options and comments survive updates."""
    fields: dict[str, tuple[int, str]] = {}
    in_entry = False
    for index, line in enumerate(lines):
        line = line.strip()
        if line.startswith("["):
            in_entry = line == "[Desktop Entry]"
        elif in_entry and not line.startswith("#"):
            key, separator, value = line.partition("=")
            if separator:
                fields[key.strip()] = (index, value.strip())
    return fields


def _enabled(fields: dict[str, tuple[int, str]]) -> bool:
    hidden = fields.get("Hidden")
    if hidden and hidden[1].casefold() == "true":
        return False
    gnome = fields.get("X-GNOME-Autostart-enabled")
    if gnome and gnome[1].casefold() == "false":
        return False
    return "Exec" in fields


class LinuxStartupBackend:
    """XDG Autostart implementation shared by X11 and Wayland."""

    @property
    def available(
        self,
    ) -> bool:
        return True

    def initialize(
        self,
        app_name: str,
        icon_path: Path,
    ) -> None:
        del icon_path

        path = self._entry_path()
        if not path.is_file():
            return
        lines = path.read_text(encoding="utf-8", errors="surrogateescape").splitlines()
        fields = _entry_fields(lines)
        if not _enabled(fields):
            return

        updated = _entry_fields(_desktop_entry(app_name, *_startup_target()).splitlines())
        changed = False
        for key in ("Name", "Exec", "Path", "Icon"):
            if key in fields:
                index, old = fields[key]
                value = updated[key][1]
                if old != value:
                    lines[index] = f"{key}={value}"
                    changed = True
        if changed:
            path.write_text("\n".join(lines) + "\n", encoding="utf-8", errors="surrogateescape")

    def is_enabled(
        self,
        app_name: str,
    ) -> bool:
        del app_name
        path = self._entry_path()
        if not path.is_file():
            return False
        lines = path.read_text(encoding="utf-8", errors="surrogateescape").splitlines()
        return _enabled(_entry_fields(lines))

    def set_enabled(
        self,
        app_name: str,
        enabled: bool,
        icon_path: Path,
    ) -> None:
        del icon_path
        entry_path = self._entry_path()

        if enabled:
            self._write_entry(app_name)
            return

        try:
            entry_path.unlink()
        except FileNotFoundError:
            pass

    def _write_entry(
        self,
        app_name: str,
    ) -> None:
        entry_path = self._entry_path()
        entry_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        executable, arguments, working_directory = _startup_target()
        entry_path.write_text(
            _desktop_entry(
                app_name,
                executable,
                arguments,
                working_directory,
            ),
            encoding="utf-8",
        )

    @staticmethod
    def _entry_path() -> Path:
        return (
            _xdg_config_home()
            / AUTOSTART_DIRECTORY_NAME
            / f"{APPLICATION_ID}.desktop"
        )


def _xdg_config_home() -> Path:
    configured = os.environ.get("XDG_CONFIG_HOME")

    if configured:
        return Path(configured).expanduser()

    return Path.home() / ".config"


def _startup_target() -> tuple[
    Path,
    tuple[str, ...],
    Path,
]:
    """Return executable, arguments and working directory for autostart."""
    if getattr(
        sys,
        "frozen",
        False,
    ):
        executable = Path(sys.executable)
        return (
            executable,
            (STARTUP_LAUNCH_ARGUMENT,),
            executable.parent,
        )

    source_root = Path(__file__).resolve().parents[3]

    return (
        Path(sys.executable),
        (
            "-m",
            "kaokey.main",
            STARTUP_LAUNCH_ARGUMENT,
        ),
        source_root,
    )


def _desktop_entry(
    app_name: str,
    executable: Path,
    arguments: tuple[str, ...],
    working_directory: Path,
) -> str:
    exec_line = " ".join(
        _quote_exec_token(token)
        for token in (
            str(executable),
            *arguments,
        )
    )

    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={app_name}\n"
        f"Exec={exec_line}\n"
        f"Path={working_directory}\n"
        f"Icon={LINUX_DESKTOP_ICON_NAME}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def _quote_exec_token(
    value: str,
) -> str:
    """Quote one token according to Desktop Entry Exec field rules."""
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("`", "\\`")
        .replace("$", "\\$")
        .replace("%", "%%")
    )

    return f'"{escaped}"'
