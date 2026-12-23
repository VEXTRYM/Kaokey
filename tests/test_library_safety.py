import json
from copy import deepcopy
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from kaokey import main
from kaokey.application.app_state import AppState, LibrarySaveError
from kaokey.core.models import KaomojiList
from kaokey.persistence import list_io, storage
from kaokey.ui.desktop_share_dialog import DesktopShareDialog


@pytest.fixture
def profile(tmp_path, monkeypatch):
    path = tmp_path / "kaomoji.json"
    seed = tmp_path / "seed.json"
    storage.write_library_file(storage.create_default_data(), seed)
    monkeypatch.setattr(storage, "DATA_PATH", path)
    monkeypatch.setattr(storage, "DEFAULT_DATA_PATH", seed)
    monkeypatch.setattr(main, "DATA_PATH", path)
    storage.ensure_user_data_file()
    return path


def collection() -> KaomojiList:
    return {"name": "Work", "main_tags": ["a", "b"], "kaomoji": [
        {"name": "Hi", "text": ":)", "tags": ["a"], "favorite": False},
    ]}


@pytest.mark.parametrize("operation", [
    "delete_list", "delete_item", "edit", "add", "favorite", "merge", "reset",
    "import", "rename", "switch", "create", "add_tag", "remove_tag", "move_tag",
])
def test_failed_change_preserves_references_and_next_save(profile, operation, monkeypatch):
    state = AppState.load()
    active = state.import_as_new_list(collection())
    faces, tags = state.kaomoji, state.main_tags
    face = faces[0]
    before = deepcopy(state.data)
    incoming = collection()
    incoming["kaomoji"][0]["text"] = ":D"
    actions = {
        "delete_list": lambda: state.delete_list("Work"),
        "delete_item": lambda: state.delete_kaomoji(face),
        "edit": lambda: state.update_kaomoji(face, {"name": "X", "text": "Y", "tags": []}),
        "add": lambda: state.add_kaomoji({"name": "X", "text": "Y", "tags": []}),
        "favorite": lambda: state.toggle_favorite(face),
        "merge": lambda: state.merge_into_current_list(incoming),
        "reset": lambda: state.reset_all_lists(incoming),
        "import": lambda: state.import_as_new_list(incoming),
        "rename": lambda: state.rename_list("Work", "New"),
        "switch": lambda: state.switch_list("Default"),
        "create": lambda: state.create_list("Extra"),
        "add_tag": lambda: state.add_main_tag("c"),
        "remove_tag": lambda: state.remove_main_tag("a"),
        "move_tag": lambda: state.move_main_tag("b", 0),
    }
    with monkeypatch.context() as fault:
        fault.setattr(storage.os, "replace", Mock(side_effect=PermissionError("locked")))
        with pytest.raises(LibrarySaveError, match="locked"):
            actions[operation]()
    assert state.data == before == storage.load_data()
    assert state.current_list is active and state.main_tags is tags
    assert state.kaomoji is faces and state.kaomoji[0] is face
    assert state.next_favorite_order == 1
    state.toggle_favorite(face)
    assert face.get("favorite_order") == 1
    before["lists"][1]["kaomoji"][0].update(favorite=True, favorite_order=1)
    assert AppState.load().data == before


@pytest.mark.parametrize("place", ["list", "active", "main_tag", "name", "text", "tag"])
def test_rejects_unpaired_surrogates_in_every_import_field(tmp_path, place):
    data = storage.create_default_data()
    entry = collection()
    data["lists"] = [entry]
    data["active_list"] = entry["name"]
    invalid = chr(0xD800)
    if place == "list":
        entry["name"] = invalid
    elif place == "active":
        data["active_list"] = invalid
    elif place == "main_tag":
        entry["main_tags"].append(invalid)
    elif place == "tag":
        entry["kaomoji"][0]["tags"].append(invalid)
    elif place == "name":
        entry["kaomoji"][0]["name"] = invalid
    else:
        entry["kaomoji"][0]["text"] = invalid
    source = tmp_path / "bad.json"
    source.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid Unicode"):
        list_io.import_kaomoji_list(str(source))


def test_export_blocks_profile_and_seed(profile):
    for path in (profile, profile.with_suffix(""), storage.DEFAULT_DATA_PATH):
        with pytest.raises(ValueError, match="different file"):
            list_io.export_kaomoji_list(str(path), collection())
    assert storage.load_data() == storage.create_default_data()


def test_hard_link_alias_is_rejected(profile, tmp_path):
    alias = tmp_path / "alias.json"
    try:
        alias.hardlink_to(profile)
    except PermissionError:
        pytest.skip("This Windows sandbox disallows creating hard links")
    with pytest.raises(ValueError, match="different file"):
        list_io.export_kaomoji_list(str(alias), collection())


def test_export_confirm_actual_target(qapp, tmp_path, monkeypatch):
    chosen = tmp_path / "output.v2"
    old = tmp_path / "output.json"
    target = tmp_path / "output.v2.json"
    old.write_bytes(b"original")
    target.write_bytes(b"previous")
    dialog = DesktopShareDialog(storage.create_default_data())
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(chosen), ""))
    confirm = Mock(side_effect=[QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question", confirm)
    draft = {"kind": "kaomoji", "kaomoji": collection()["kaomoji"][0]}
    dialog.save_json(draft)
    assert target.read_bytes() == b"previous"
    assert str(target) in confirm.call_args.args[2]
    dialog.save_json(draft)
    assert list_io.import_kaomoji_list(str(target))["name"] == "Hi"
    assert old.read_bytes() == b"original"
    dialog.deleteLater()


def test_startup_recovery_preserves_exact_bytes(profile, monkeypatch):
    original = b"{\xff"
    profile.write_bytes(original)
    buttons = QMessageBox.StandardButton
    monkeypatch.setattr(QMessageBox, "critical", Mock(side_effect=[buttons.Cancel, buttons.RestoreDefaults]))
    monkeypatch.setattr(QMessageBox, "question", Mock(return_value=buttons.Yes))
    monkeypatch.setattr(QMessageBox, "information", Mock())
    assert main.load_startup_state() is None
    assert profile.read_bytes() == original
    state = main.load_startup_state()
    assert state is not None and state.list_names == ["Default"]
    backup, = profile.parent.glob("kaomoji-backup-*.json")
    assert backup.read_bytes() == original


def test_failed_backup_never_replaces_original(profile, monkeypatch):
    profile.write_bytes(b"{")
    monkeypatch.setattr(storage.shutil, "copyfileobj", Mock(side_effect=OSError("full")))
    with pytest.raises(OSError, match="full"):
        storage.restore_default_library()
    assert profile.read_bytes() == b"{"
    assert not list(profile.parent.glob("kaomoji-backup-*"))


def test_compact_export_checks_utf8_bytes_before_replacing_file(tmp_path, monkeypatch):
    source = collection()
    source["kaomoji"][0]["text"] = "(◕‿◕) 😀"
    path = tmp_path / "output.json"
    list_io.export_kaomoji_list(str(path), source)
    size = path.stat().st_size
    assert b"\n" not in path.read_bytes()
    monkeypatch.setattr(list_io, "MAX_IMPORT_BYTES", size)
    list_io.export_kaomoji_list(str(path), source)
    assert list_io.import_kaomoji_list(str(path)) == source

    path.write_bytes(b"previous export")
    monkeypatch.setattr(list_io, "MAX_IMPORT_BYTES", size - 1)
    with pytest.raises(ValueError, match="exceeds"):
        list_io.export_kaomoji_list(str(path), source)
    assert path.read_bytes() == b"previous export"
    assert list(tmp_path.iterdir()) == [path]


def test_oversized_and_deep_files_are_rejected(tmp_path, monkeypatch):
    path = tmp_path / "input.json"
    path.write_bytes(b"[" * 5000 + b"]" * 5000)
    # Python versions differ in the maximum depth the JSON decoder accepts.
    with pytest.raises(ValueError, match="nested|Invalid Kaomyon library format"):
        list_io.import_kaomoji_list(str(path))
    monkeypatch.setattr(list_io, "MAX_IMPORT_BYTES", 100)
    with pytest.raises(ValueError, match="exceeds"):
        list_io.import_kaomoji_list(str(path))
