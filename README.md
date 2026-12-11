# XYplane

![XYplane](branding/svg/xyplane-logo-light.svg)

[![License: GPL-3.0-or-later](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg)](LICENSE)
[![Platform: Windows x64](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6.svg)](https://github.com/bokchoichalie/XYplane/releases)
[![Release: v0.1.1](https://img.shields.io/badge/Release-v0.1.1-0992AA.svg)](https://github.com/bokchoichalie/XYplane/releases)
[![CI](https://github.com/bokchoichalie/XYplane/actions/workflows/ci.yml/badge.svg)](https://github.com/bokchoichalie/XYplane/actions/workflows/ci.yml)

XYplane is a Windows desktop program for publication-ready scientific graphing and data analysis, built with Python and Qt (PySide6).

Project website & guide: **https://bokchoichalie.github.io/XYplane/**

## Screenshots

| Worksheet & Graph Properties | Overview Board |
|---|---|
| ![XYplane Workspace](docs/img/workspace.png) | ![XYplane Overview](docs/img/overview.png) |

## Download (Windows 10 / 11, 64-bit)

Download the latest release from [GitHub Releases](https://github.com/bokchoichalie/XYplane/releases):

- **Windows Installer (`XYplane-0.1.1-Setup.exe`, recommended)**: Choose install folder, create Start Menu / Desktop shortcuts, associate `.xyp` project files for double-click opening, and uninstall cleanly via Windows Apps & Features.
- **Portable Archive (`XYplane-0.1.1-win64.zip`)**: Extract and run `XYplane.exe` with no installation required.
- **Checksums (`SHA256SUMS.txt`)**: Verify file integrity with `(Get-FileHash .\XYplane-0.1.1-Setup.exe -Algorithm SHA256).Hash`.

> **Windows SmartScreen note**: Early open-source builds are unsigned. If SmartScreen shows *"Windows protected your PC"*, click **More info → Run anyway** (or verify `SHA256SUMS.txt` against the GitHub Actions release build).

## Key Features

| Area | Highlights |
|---|---|
| **Data & Worksheets** | Frozen 4-row metadata headers (`Long name`, `Unit`, `Comments`, `F(x)=`), formula engine, unit conversions, CSV / Excel / `.opju` import, drag-and-drop opening |
| **Graphing** | 2D, statistical, contour/surface, multivariate plots; `All series` + per-series + per-point styling; hollow markers & hatch fills; `Zoom`, `Data reader`, `Mask/Unmask points`; inline legend editing |
| **Analysis & DOE** | Live-preview Curve Fitting, Signal Processing, Calculus, Peaks, Statistics, DOE (including Taguchi L16 Ross defaults), Reliability, and Multivariate analysis |
| **Workspace** | Overview board & saved Boards (`Fit` / `Grid` / `Free`), Full screen mode, 2×2 split panes, detached windows, unified Undo/Redo, 300 dpi raster & vector PDF/SVG export |
| **Safety & Desktop** | Unified `File ▸ Settings` dialog, `Open Recent`, window/panel state memory, periodic autosave backups with crash recovery, crash logs (`Help ▸ Open Logs Folder`), GitHub update checker |
| **Assistant & MCP** | Built-in AI Assistant panel (Anthropic, Google, OpenAI-compatible, Local) + local Streamable HTTP MCP server sharing one approval-gated Undo command registry |

## Run from source

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m xyplane
```

## Run tests

```powershell
$env:QT_QPA_PLATFORM='offscreen'
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

## Build the Windows package

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1 -Clean
```

This creates:
- `dist\XYplane\XYplane.exe`
- `dist\XYplane-<version>-win64.zip`
- `dist\XYplane-<version>-Setup.exe` (when [Inno Setup 6](https://jrsoftware.org/isinfo.php) `ISCC.exe` is installed; pass `-SkipInstaller` to build the portable ZIP only)
- `dist\SHA256SUMS.txt`

## License & Contributing

Copyright (C) 2026 bokchoichalie

XYplane is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any
later version. See [LICENSE](LICENSE).

XYplane bundles third-party software under their own licenses. See
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt). Regenerate it with
`.venv\Scripts\python.exe tools\third_party_notices.py` after changing dependencies.

See [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md) for project history, contribution guidelines, and security reporting.
