# -*- mode: python ; coding: utf-8 -*-

import sys

windows = sys.platform == "win32"
platform_excludes = (
    ["kaokey.platforms.linux", "dbus_next", "PySide6.QtDBus"]
    if windows else ["kaokey.platforms.windows"]
)

datas = [
    (
        "LICENSE",
        "kaokey/resources",
    ),
    (
        "THIRD_PARTY_NOTICES.md",
        "kaokey/resources",
    ),
    (
        "licenses",
        "kaokey/resources/licenses",
    ),
    (
        "src/kaokey/resources/data/kaomoji.json",
        "kaokey/resources/data",
    ),
    (
        "src/kaokey/resources/data/constructor_symbols.json",
        "kaokey/resources/data",
    ),
    (
        "src/kaokey/resources/translations",
        "kaokey/resources/translations",
    ),
    (
        "src/kaokey/resources/fonts",
        "kaokey/resources/fonts",
    ),
    (
        "src/kaokey/resources/icons/kaokey.ico",
        "kaokey/resources/icons",
    ),
]

a = Analysis(
    ["src/kaokey/main.py"],
    pathex=["src"],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=platform_excludes + [
        "PySide6.QtPdf",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtVirtualKeyboard",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(
    a.pure,
)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Kaomyon",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="src/kaokey/resources/icons/kaokey.ico" if windows else None,
    version="version_info.txt" if windows else None,
)
