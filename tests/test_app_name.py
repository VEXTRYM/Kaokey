from unittest.mock import Mock

import pytest
from PySide6 import QtCore

from kaokey.config import constants
from kaokey.config.settings import SettingsManager
from kaokey.platforms.share_protocol import ShareLink
from kaokey.platforms.windows import startup


def test_new_display_name_preserves_profile_and_protocol(monkeypatch):
    assert constants.APPLICATION_NAME == "Kaomyon"
    assert "Kaomyon list" in constants.LIST_FILE_FILTER
    assert constants.USER_DATA_DIR == constants.user_data_dir("Kaokey")
    settings = Mock()
    monkeypatch.setattr(QtCore, "QSettings", settings)
    SettingsManager.create_default()
    settings.assert_called_once_with("Kaokey", "Kaokey")
    token = "A" * 43
    link = ShareLink.parse(f"kaokey://share?origin=https://example.com&token={token}")
    assert link.token == token
    with pytest.raises(ValueError, match="Invalid Kaomyon link"):
        ShareLink.parse("kaokey://unknown")


@pytest.fixture
def startup_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(startup.sys, "platform", "win32")
    monkeypatch.setattr(startup, "startup_folder", lambda: tmp_path)
    registry = set()
    monkeypatch.setattr(startup, "_legacy_registry_entry_exists", registry.__contains__)
    monkeypatch.setattr(startup, "_delete_legacy_registry_entry", registry.discard)

    def create(name, icon):
        startup.startup_shortcut_path(name).write_text(name, encoding="utf-8")

    monkeypatch.setattr(startup, "_create_startup_shortcut", create)
    return registry


@pytest.mark.parametrize("old_entry", ["shortcut", "registry", "both", "none"])
def test_startup_preserves_previous_choice(tmp_path, startup_profile, old_entry):
    icon = tmp_path / "icon.ico"
    old = tmp_path / "Kaokey.lnk"
    new = tmp_path / "Kaomyon.lnk"
    if old_entry in ("shortcut", "both"):
        old.touch()
    if old_entry in ("registry", "both"):
        startup_profile.add("Kaokey")
    startup.migrate_legacy_startup_entry("Kaomyon", icon)
    assert new.exists() == (old_entry != "none")
    assert not old.exists()
    assert not startup_profile
    startup.set_startup_enabled("Kaomyon", False, icon)
    assert not startup.is_startup_enabled("Kaomyon")


def test_failed_shortcut_migration_keeps_previous_entry(tmp_path, startup_profile, monkeypatch):
    old = tmp_path / "Kaokey.lnk"
    old.touch()
    monkeypatch.setattr(startup, "_create_startup_shortcut", Mock(side_effect=OSError("locked")))
    with pytest.raises(OSError, match="locked"):
        startup.migrate_legacy_startup_entry("Kaomyon", tmp_path / "icon.ico")
    assert old.exists()
    assert startup.is_startup_enabled("Kaomyon")
