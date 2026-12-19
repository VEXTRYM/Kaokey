# Third-Party Notices

Kaomyon includes and redistributes third-party open-source software.

## Qt and Qt for Python

Kaomyon uses Qt 6.11.2 and Qt for Python / PySide6 6.11.2, including Shiboken6.

These components are distributed under their respective open-source license terms. Kaomyon itself is distributed under the GNU General Public License version 3 only (GPL-3.0-only).

The corresponding upstream source releases are:

Qt 6.11.2
`qt-everywhere-src-6.11.2`

Qt for Python / PySide6 6.11.2
`pyside-setup-everywhere-src-6.11.2`

Qt contains third-party components distributed under additional open-source licenses. Their copyright notices and license terms are documented by the Qt Project for Qt 6.11.2.

## Noto fonts

Kaomyon redistributes bundled Noto font files under the SIL Open Font License
1.1 (`OFL-1.1`). The fonts and their license texts are included in source
packages and in the Windows and Linux executables' bundled resources. The font license
applies to the font files; Kaomyon's own code remains `GPL-3.0-only`.

| Bundled fonts | Upstream source | Full license text |
| --- | --- | --- |
| Noto Sans, Noto Serif, and other script, symbol, and music fonts | [notofonts/noto-fonts](https://github.com/notofonts/noto-fonts) | [`Noto-OFL.txt`](src/kaokey/resources/fonts/Noto-OFL.txt) |
| Noto Sans CJK collection | [notofonts/noto-cjk](https://github.com/notofonts/noto-cjk) | [`Noto-CJK-OFL.txt`](src/kaokey/resources/fonts/Noto-CJK-OFL.txt) |
| Noto Color Emoji | [googlefonts/noto-emoji](https://github.com/googlefonts/noto-emoji) | [`Noto-Emoji-OFL.txt`](src/kaokey/resources/fonts/Noto-Emoji-OFL.txt) |
| Monochrome Noto Emoji | [google/fonts](https://github.com/google/fonts/tree/main/ofl/notoemoji) | [`Noto-Emoji-Monochrome-OFL.txt`](src/kaokey/resources/fonts/Noto-Emoji-Monochrome-OFL.txt) |

The [per-font copyright notices](src/kaokey/resources/fonts/Noto-COPYRIGHTS.txt)
reproduce the notices embedded in the shipped font files. In particular, the
Noto Sans CJK collection identifies Adobe as its copyright holder, while the
emoji fonts identify Google. The complete OFL license texts and copyright
notices are bundled alongside the fonts.

## dbus-next

The Linux Wayland global shortcut client uses dbus-next 0.2.3 by Tony Crisci.
dbus-next is distributed under the MIT license. See
[`licenses/dbus-next-MIT.txt`](licenses/dbus-next-MIT.txt).

## Python

Kaomyon includes the CPython 3.14 runtime.

Python is distributed under the Python Software Foundation License Version 2 and other applicable licenses for incorporated software.

## OpenSSL

Kaomyon includes OpenSSL 3.x libraries.

OpenSSL 3.x is distributed under the Apache License 2.0.

## libffi

Kaomyon includes libffi.

libffi is distributed under its own permissive open-source license.

## Kaomyon

Kaomyon is licensed under the GNU General Public License version 3 only.

Copyright © 2026 VEXTRYM.

See `LICENSE` for the full GNU GPL v3 license text.
