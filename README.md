# Kaomyon

**A fast kaomoji picker for Windows and Linux.**

Kaomyon lets you quickly find kaomoji and use them in other applications.

## Features

* **Global popup hotkey** — open Kaomyon from almost anywhere with `Alt+K`
* **Quick selection** — insert into the active application on Windows or copy to the clipboard on Linux
* **Caret-aware popup** — the popup tries to appear near the current text cursor
* **Kaomoji library** — browse and manage your collection
* **Custom lists** — organize kaomoji into separate lists
* **Import and export** — move lists between installations using JSON files
* **Kaomoji constructor** — build your own kaomoji from individual parts
* **Text ench** — create up to 16 copyable Unicode character styles from your text
* **Bundled Unicode fonts** — Noto fonts cover many scripts, symbols, CJK, and emoji, with system font fallback
* **Configurable hotkey** — change the popup shortcut in Settings
* **System tray support** — keep Kaomyon running without keeping the main window open
* **Start with your desktop** — optionally launch Kaomyon automatically

## Download

Download Kaomyon from [GitHub Releases](https://github.com/VEXTRYM/Kaokey/releases/latest).

* **Windows x64** — run `Kaomyon.exe` or extract the Windows ZIP and run the included executable.
* **Linux x86-64** — install the DEB or RPM for your distribution. For a portable copy, extract the Linux `.tar.gz` and run `./Kaomyon`. Run `sh install.sh` in the extracted folder to add a per-user launcher.

> [!NOTE]
> Windows SmartScreen may show a warning because Kaomyon is currently distributed without a code-signing certificate.

Both builds include Python and Qt. Linux builds require glibc 2.35 or newer.
On Wayland, use the desktop launcher and a desktop portal with GlobalShortcuts support.

## Usage

1. Start Kaomyon.
2. Focus a text field in another application.
3. Press `Alt+K`.
4. Select a kaomoji.
5. On Windows, Kaomyon inserts it into the active application. On Linux, paste it from the clipboard when ready.

The default `Alt+K` shortcut can be changed in **Settings**.

In the main window or popup, use the arrow keys to highlight a kaomoji.
Press `Home` or `End` to jump to the first or last kaomoji in the list or search results.
When editing a search query, these keys move the text cursor.
Press `Shift+Enter` or right-click to add it to favorites. Repeat to remove it.
Neither action copies or inserts the kaomoji.

For fancy text, open **Text ench**, enter text, press **Enchance**, then use
**Copy** beside the version you want. This generator runs locally.

Kaomyon can also remain minimized to the system tray and start automatically
with your desktop session.

## Running from source

Kaomyon is written in Python using PySide6 and Qt.

Clone the repository:

```sh
git clone https://github.com/VEXTRYM/Kaokey.git Kaomyon
cd Kaomyon
```

Create and activate a virtual environment:

```sh
python -m venv .venv
# Linux: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
```

Install the dependencies:

```sh
python -m pip install -e .
```

Run Kaomyon:

```sh
kaomyon
```

On Linux, install your distribution's Qt display plugin dependencies.
X11 uses `libX11` for the global shortcut and `libatspi` for caret detection.
Wayland uses the desktop's **GlobalShortcuts portal**, which requires
`xdg-desktop-portal` and a portal backend that implements that interface.

For Debian 13 with an X11 desktop such as XFCE, install the runtime libraries
before following the virtual environment instructions above:

```sh
sudo apt install python3-venv at-spi2-core libatspi2.0-0t64 libx11-6 \
  libxcb-cursor0 libxkbcommon-x11-0
```

After updating the source, fully quit the running Kaomyon from its tray menu
and launch `.venv/bin/python -m kaokey.main` again. Launching a second copy only activates the
existing process; it does not load the updated code.

On Linux, install the desktop launcher before using the Wayland global
shortcut. The portal uses its desktop ID to identify Kaomyon:

```sh
python packaging/linux/install-source.py
```

The installer points the launcher at this checkout's `.venv`. Restart Kaomyon
from the launcher after installing it.

## Building the Windows and Linux executables

Install the development dependencies:

```powershell
python -m pip install -r requirements-dev.txt
```

This also installs the Linux portal dependency on Windows so Pylance can check
every platform module. Select the repository's `.venv` as the Python interpreter
in VS Code. Run the tests and type check with:

```sh
python -m pytest -q
pyright
```

Run PyInstaller on the target operating system:

```powershell
python -m PyInstaller --clean Kaokey.spec
```

On Windows the output is `dist\Kaomyon.exe`. On Linux the output is
`dist/Kaomyon`, a single executable for X11 and Wayland. Build on the oldest
Linux distribution you intend to support and install both sets of Qt display
dependencies there. Check the binary on both display servers before distributing it.

See [PACKAGING.md](PACKAGING.md) for Windows packaging instructions.

## Data

Kaomyon does not require an account or an online service.

The kaomoji library is stored locally at:

```text
%APPDATA%\Kaokey\kaomoji.json
```

On Linux it is stored at `~/.local/share/Kaokey/kaomoji.json`, or under
`$XDG_DATA_HOME/Kaokey/kaomoji.json` when `XDG_DATA_HOME` is set.

Application settings are also stored locally.

Libraries and exported lists use the same versioned JSON structure with
`format_version`, `active_list`, and `lists` fields. An exported individual
list is represented as a library containing exactly one list. Legacy JSON
layouts are no longer imported or migrated.

The main browser and popup show one continuous list, including favorites.
Use the scroll wheel or the tag bar to navigate. Search covers the entire list.
When you switch lists, unsaved edits stay in the constructor as a new draft.
Adding the draft saves it to the currently selected list.

Import and export support JSON files up to 16 MiB. Export adds `.json` to the full name
if needed and refuses to replace the working library or the bundled default.
If the library is unreadable, choose **Retry** after repairing the file or
**Cancel** to exit. For malformed data, **Restore Defaults** asks for
confirmation and preserves the original as `kaomoji-backup-*.json` in the
same directory before installing a fresh default library.

## Platform support

On Windows, the popup can insert a kaomoji into the active application.
On Linux (X11 and Wayland), selecting a kaomoji copies it to the clipboard
and keeps the popup open. You can enable a trailing space in Settings.
The popup leaves the original text field and the X11 primary selection untouched.

On X11, Kaomyon registers a global shortcut with XGrabKey and positions the
popup near the text caret when AT-SPI provides its location, accounting for
display scaling. If caret detection fails or times out, the popup opens near
the mouse pointer, clamped to the screen's work area.

On Wayland the desktop's GlobalShortcuts portal manages the shortcut. The
desktop may ask you to approve or choose a shortcut. On KDE Plasma 6, Kaomyon
uses KWin to place the picker near the pointer within the screen's work area.
Other compositors place the picker themselves.
If the GlobalShortcuts portal is unavailable, open Kaomyon from its launcher and
use the main window. The Start with system setting uses XDG autostart on Linux.

The X11 popup regression tests can run without pytest or a desktop connection:

```sh
.venv/bin/python -m unittest discover -s tests -p test_x11_popup.py -v
```

For a desktop check, focus a text field in Mousepad or a browser, press `Alt+K`,
and select two different kaomoji without closing the picker. The original
field should stay unchanged and the picker should retain keyboard focus.
Return to the field and paste manually. Only the last selection should appear,
with a trailing space if enabled. On X11, repeat near each screen edge and
check that apps without caret accessibility use mouse-relative placement.

X11 opens the picker after you release the shortcut keys, so GTK applications
have regained text focus before Kaomyon queries their caret. Placement includes
the window frame and uses the same small caret gap above and below.

When its shortcut is registered, Kaomyon requests toolkit accessibility through
the desktop's `org.a11y.Status.IsEnabled` property. Firefox and Chromium use
this setting to expose their accessibility trees. The `ScreenReaderEnabled`
setting is left unchanged. A browser started with accessibility disabled may
need to be fully closed and reopened after starting Kaomyon.

For Chromium, Kaomyon also requests the active window's accessibility metadata
to activate its web-content tree, and waits within the existing capture
deadline if that tree is still initializing. Focused text containers without
an insertion point are skipped in favor of the actual text field. Collapsed
text ranges supply caret bounds for empty fields and positions after a newline
when character bounds are unavailable.

To diagnose a caret-location problem on the actual desktop, run:

```sh
bash packaging/linux/diagnose-caret.sh
```

Switch to the affected application and focus the text field within eight
seconds. The report is written to `caret-diagnostics.log` in the repository;
it contains positions and accessibility metadata, without reading text or
window titles.

To keep separate browser captures, pass the browser name:

```sh
bash packaging/linux/diagnose-caret.sh firefox
bash packaging/linux/diagnose-caret.sh chrome
```

Focus a text field inside the browser page during each capture. These write
`caret-firefox.log` and `caret-chrome.log`. The diagnostic itself does not change
desktop accessibility settings; start Kaomyon first to enable browser support.

The browser regressions can also run without pytest:

```sh
.venv/bin/python -m unittest discover -s tests -p test_browser_caret.py -v
```

## License

Kaomyon is free software licensed under the **GNU General Public License version 3 only** (`GPL-3.0-only`).

Copyright © 2026 VEXTRYM.

See [LICENSE](LICENSE) for the full license text.

Kaomyon includes third-party open-source software. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and the [`licenses`](licenses/)
directory for additional licensing information. Bundled Noto fonts have
[separate OFL license texts and per-font copyright notices](THIRD_PARTY_NOTICES.md#noto-fonts).
