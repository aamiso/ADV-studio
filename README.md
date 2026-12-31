<p align="center">
  <img src="assets/logo_icono.png" width="112" alt="ADV Studio logo">
</p>

<h1 align="center">ADV Studio</h1>

<p align="center">A Windows live production studio for church services and community events.</p>

<p align="center">
  <a href="https://github.com/aamiso/ADV-studio/releases/latest">Download the latest release</a> ·
  <a href="docs/USER_GUIDE.md">User guide</a> ·
  <a href="docs/DEVELOPMENT.md">Development guide</a> ·
  <a href="LICENSE">GPL v3 license</a>
</p>

## Overview

ADV Studio brings cameras, media, audio and on-screen text into one live production workspace. Prepare a scene in Preview, send it to Program when ready, and record or stream the production from the same application.

The Windows application uses the OBS engine (libobs) through [pylibobs](https://github.com/jonata/pylibobs). A separate OBS installation is not required. The current application interface is in Spanish; this documentation is in English and includes Spanish control labels where useful.

## Features

- **Live production** — Separate Preview and Program monitors, scene composition, layer ordering, visibility, positioning and transitions.
- **Video and media** — Add cameras, capture devices, displays, images, video, text and network media sources.
- **Audio mixing** — Adjust channel and master volume, mute, solo, switch to mono, route audio to mixes and apply filters.
- **Recording and streaming** — Record MP4 files and configure streaming destinations. Choose software encoding or available hardware encoding options.
- **Service presentation** — Display titles, Bible passages and timed SRT subtitles over the program. Manage media playback with the playlist. Bible text is loaded from a user-provided file.
- **Monitoring** — Open Multiview, view a clean output window and monitor production status.
- **Workflow** — Save presets and settings, configure shortcuts, and use the launcher to open or update Studio.

Hardware encoding and capture options depend on the devices and components available on the computer.

## Download and install

1. Open [Releases](https://github.com/aamiso/ADV-studio/releases/latest).
2. Download **ADV-Studio-Setup.exe** and run it.
3. Open **ADV Studio** from the Start menu or desktop shortcut if selected.

The installer installs for the current Windows user. For a portable copy, download **ADV-Launcher-windows.zip**, extract the entire archive and open **ADV-Launcher.exe**. Keep the extracted files together.

The launcher can notify you when an update is available. Close Studio before updating and follow the launcher's prompts.

## Quick start

1. Open ADV Studio from the launcher.
2. Select **Agregar input** (Add input) and choose a camera or media source.
3. Add the source to a scene and check **Vista previa** (Preview).
4. Use **Corte** (Cut) or **Fundido** (Fade) to send the scene to **En vivo** (Program).
5. Adjust audio levels in the mixer. Configure the recording folder or streaming destination in **Configuración** (Settings).
6. Select **Grabar** (Record) or **Transmitir** (Stream) when ready. Stop the output when finished.

See the [user guide](docs/USER_GUIDE.md) for scene setup, text tools, shortcuts and common issues.

## Repository guide

| Location | Purpose |
| --- | --- |
| `main.py`, `widgets.py`, `dialogs.py` | Desktop interface and controls |
| `engine.py`, `core/` | Media engine integration, scenes, mixing and outputs |
| `launcher.py`, `updater.py` | Launcher and application updates |
| `native/adv_core/` | Optional Rust extension for Python |
| `tests/` | Automated tests |
| `.github/workflows/` | Windows builds, tests and release packaging |
| `docs/` | User, development and historical engineering documentation |

## Develop and contribute

The application is written in Python with PySide6 and libobs integration. See the [development guide](docs/DEVELOPMENT.md) for setup, tests and Windows packaging. Historical experiments are indexed in the [engineering notes](docs/ENGINEERING_NOTES.md).

For a bug report or feature request, open an [issue](https://github.com/aamiso/ADV-studio/issues). Include the version, Windows version, steps to reproduce and expected behavior. Review logs before sharing them and remove stream keys or other private information.

## License

ADV Studio is distributed under the [GNU General Public License v3.0](LICENSE). OBS and other dependencies retain their respective licenses.
