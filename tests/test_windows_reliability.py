import ctypes
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtTest import QTest

from kaokey import main
from kaokey.application.single_instance import SingleInstanceCoordinator
from kaokey.core.models import Kaomoji
from kaokey.platforms.windows import insertion, popup_backend
from kaokey.platforms.windows.accessibility import Variant
from kaokey.platforms.windows.foreground import WindowsForegroundContext
from kaokey.ui.coordinators import popup_coordinator
from kaokey.ui.coordinators.popup_coordinator import PopupCoordinator


@pytest.mark.parametrize("primary", [False, True])
def test_only_primary_instance_registers_link_handler(qapp, monkeypatch, primary):
    instance = Mock()
    instance.claim_primary_instance.return_value = primary
    handler = Mock()
    monkeypatch.setattr(main.sys, "argv", ["Kaomyon.exe"])
    monkeypatch.setattr(main, "QApplication", Mock(return_value=Mock()))
    monkeypatch.setattr(main, "SingleInstanceCoordinator", Mock(return_value=instance))
    monkeypatch.setattr(main, "register_windows_handler", handler)
    monkeypatch.setattr(main, "load_startup_state", Mock(return_value=Mock()))
    monkeypatch.setattr(main, "SettingsManager", Mock())
    monkeypatch.setattr(main, "TranslationManager", Mock())
    monkeypatch.setattr(main, "KaokeyStyle", Mock())
    monkeypatch.setattr(main, "font_with_unicode_fallbacks", Mock())
    monkeypatch.setattr(main, "MainWindow", Mock())
    main.main()
    assert handler.call_count == int(primary)
    assert instance.close.call_count == int(primary)


def test_profile_lock_across_processes_and_crash(qapp, tmp_path):
    # The winner deliberately exits without cleanup after both have reported.
    code = """
import os, sys
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from kaokey.application.single_instance import SingleInstanceCoordinator
app = QCoreApplication([])
coordinator = SingleInstanceCoordinator("KaokeyTest", profile=Path(sys.argv[1]))
print("ready", flush=True)
input()
print(coordinator.claim_primary_instance(), flush=True)
input()
os._exit(0)
"""
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    processes = []
    try:
        for _ in range(2):
            processes.append(subprocess.Popen(
                [sys.executable, "-c", code, str(tmp_path)], env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            ))
        for process in processes:
            assert process.stdout is not None and process.stdout.readline().strip() == "ready"
        for process in processes:
            assert process.stdin is not None
            process.stdin.write("\n")
            process.stdin.flush()
        results = []
        for process in processes:
            assert process.stdout is not None
            results.append(process.stdout.readline().strip())
        assert sorted(results) == ["False", "True"]
    finally:
        for process in processes:
            try:
                process.communicate("\n", timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    owner = SingleInstanceCoordinator("KaokeyTest", profile=tmp_path)
    try:
        assert owner.claim_primary_instance()
    finally:
        owner.close()


def test_second_launch_activates_owner_and_profiles_are_independent(qapp, tmp_path):
    primary = SingleInstanceCoordinator("KaokeyTest", profile=tmp_path)
    other = SingleInstanceCoordinator("KaokeyTest", profile=tmp_path / "other")
    activation = Mock()
    primary.activation_requested.connect(activation)
    try:
        assert primary.claim_primary_instance()
        assert other.claim_primary_instance()
        secondary = SingleInstanceCoordinator("KaokeyTest", profile=tmp_path)
        assert not secondary.claim_primary_instance()
        QTest.qWait(50)
        activation.assert_called_once()
    finally:
        primary.close()
        other.close()


@pytest.mark.parametrize("action", ["close", "retarget", "shutdown", "held", "release"])
def test_pending_insertion_is_scoped_to_one_selection(qapp, monkeypatch, action):
    callbacks = []
    monkeypatch.setattr(popup_coordinator.QTimer, "singleShot", lambda ms, callback: callbacks.append(callback))
    backend = Mock()
    backend.hotkey_keys_released.return_value = False
    backend.insert_text.return_value = popup_backend.PopupInsertionResult(True)
    copy = Mock()
    picker = PopupCoordinator(Mock(), Mock(), Mock(add_space_after_insert=False), Mock(), copy, backend=backend)
    original = picker.target = object()
    item: Kaomoji = {"name": "", "text": "hello", "tags": []}
    picker.try_popup_insertion(item, 1)
    backend.insert_text.assert_not_called()
    if action == "close":
        picker.clear_target()
    if action == "retarget":
        picker.target = object()
    if action == "shutdown":
        picker.shutdown()
    backend.hotkey_keys_released.return_value = action != "held"
    callbacks.pop()()
    copy.assert_not_called()
    if action == "release":
        assert backend.insert_text.call_args.args == (original, "hello")
    else:
        backend.insert_text.assert_not_called()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows COM")
def test_variant_matches_native_abi():
    ole = ctypes.WinDLL("oleaut32")
    ole.SafeArrayCreateVector.argtypes = [ctypes.c_ushort, ctypes.c_long, ctypes.c_ulong]
    ole.SafeArrayCreateVector.restype = ctypes.c_void_p
    ole.SafeArrayGetElemsize.argtypes = [ctypes.c_void_p]
    ole.SafeArrayDestroy.argtypes = [ctypes.c_void_p]
    array = ole.SafeArrayCreateVector(12, 0, 1)  # VT_VARIANT
    assert array
    try:
        assert ctypes.sizeof(Variant) == ole.SafeArrayGetElemsize(array)
    finally:
        ole.SafeArrayDestroy(array)


def test_write_timeout_never_retries_as_keyboard_input(qapp, monkeypatch):
    native = Mock()
    native.SendMessageTimeoutW.side_effect = [1, 0]
    monkeypatch.setattr(insertion.sys, "platform", "win32")
    monkeypatch.setattr(insertion, "_load_user32", lambda: native)
    monkeypatch.setattr(insertion, "_get_window_class_name", lambda *args: "Edit")
    keyboard = Mock()
    monkeypatch.setattr(popup_backend, "insert_unicode_text", keyboard)
    backend = popup_backend.WindowsPopupBackend(qapp)
    result = backend.insert_text(
        popup_backend.WindowsPopupTarget(1, 2), "hi", before_focus_transfer=Mock(),
    )
    assert result.uncertain and not result.inserted
    assert [call.args[1] for call in native.SendMessageTimeoutW.call_args_list] == [
        insertion.EM_GETSEL, insertion.EM_REPLACESEL,
    ]
    assert native.SendMessageTimeoutW.call_args.args[5] == insertion.EDIT_TIMEOUT_MS
    keyboard.assert_not_called()


def test_slow_caret_probe_keeps_native_target_and_ignores_late_result(qapp, monkeypatch):
    release = threading.Event()
    completed = threading.Event()
    def capture(*, native_only=False):
        if native_only:
            return WindowsForegroundContext(10, 20, None, None)
        release.wait(3)
        completed.set()
        return WindowsForegroundContext(30, 40, None, None)

    monkeypatch.setattr(popup_backend, "capture_foreground_context", capture)
    monkeypatch.setattr(popup_backend, "POPUP_CONTEXT_CAPTURE_TIMEOUT_MS", 120)
    backend = popup_backend.WindowsPopupBackend(qapp)
    results = []
    try:
        backend.capture_context_async([], results.append)
        assert not completed.is_set()
        QTest.qWait(70)
        assert len(results) == 1
        assert results[0].target == popup_backend.WindowsPopupTarget(10, 20)
    finally:
        release.set()
        assert completed.wait(1)
        deadline = time.monotonic() + 2
        while backend._capture_busy and time.monotonic() < deadline:
            time.sleep(0.005)
            qapp.processEvents()
    assert len(results) == 1
    assert not backend._capture_busy


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows Edit control")
def test_native_edit_inserts_unicode_once_without_focus():
    # Standalone invisible control owned by the test, never a foreground app.
    api = ctypes.WinDLL("user32", use_last_error=True)
    hwnd = ctypes.c_void_p
    api.CreateWindowExW.argtypes = [
        ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        hwnd, hwnd, hwnd, hwnd,
    ]
    api.CreateWindowExW.restype = hwnd
    api.GetWindowTextW.argtypes = [hwnd, ctypes.c_wchar_p, ctypes.c_int]
    api.DestroyWindow.argtypes = [hwnd]
    handle = api.CreateWindowExW(0, "EDIT", "", 0, 0, 0, 200, 30, None, None, None, None)
    assert handle
    try:
        text = "(◕‿◕) 😀"
        assert insertion.insert_text_into_native_edit(handle, text) is True
        result = ctypes.create_unicode_buffer(128)
        api.GetWindowTextW(handle, result, len(result))
        assert result.value == text
    finally:
        api.DestroyWindow(handle)
