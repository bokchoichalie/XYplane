# Changelog

All notable changes to XYplane are documented in this file.

## [0.1.1] - 2026-12-11

### Added
- **Windows Installer & CI/CD**: Inno Setup 6 installer (`XYplane-0.1.1-Setup.exe`) with install directory choice, Start Menu/Desktop shortcuts, `.xyp` file association, and uninstaller; `SHA256SUMS.txt` checksum generation; GitHub Actions CI (`ci.yml`) and tag-triggered release build (`release.yml`).
- **Unified Settings & Workspace Persistence**: `File ▸ Settings` dialog (`General`, `Autosave`, `Assistant` tabs), `File ▸ Open Recent` (up to 10 projects with automatic pruning and `Clear Recent`), last used directory memory, and window/panel width persistence via `QSettings`.
- **Crash Logging & Recovery**: Automatic crash logs in `AppData\Local\XYplane\logs` (capped at 20 files), `Help ▸ Open Logs Folder`, periodic recovery backups in `AppData\Local\XYplane\recovery`, and startup recovery prompt (`Recover` / `Discard` / `Later`).
- **Usability & Update Checker**: Command-line `.xyp`/data file opening on startup (`sys.argv`) and asynchronous GitHub Releases version checking in `Help ▸ Check for Updates`.
- **Graph Tools & Formatting**: Graph toolbar tools (`Zoom` box, `Data reader`, `Mask points` / `Unmask points`), per-point formatting (`Points` section), inline double-click legend text editing, `All series` two-level formatting inheritance, hollow markers, 7 fill hatch patterns, and interactive `_FrameMinimap` dragging.
- **Branding**: Updated two-tier light app icon (`XYplane` monogram on 4-panel paper plane for OS/favicon sizes, full coordinate emblem for large branding).

## [0.1.0] - 2026-12-10

### Added
- Initial public release under `GPL-3.0-or-later`.
- Data worksheets with frozen 4-row metadata headers, formula engine, unit conversions, and CSV / Excel / `.opju` import.
- Publication-ready 2D, statistical, contour, surface, and multivariate plotting with 300 dpi raster and vector PDF/SVG export.
- Live-preview analysis engine (Fitting, Signal Processing, Calculus, Peaks, Statistics, DOE, Reliability).
- Overview workspace, Boards (`Fit` / `Grid` / `Free`), Full screen presentation, 2×2 split tabs, detached windows, and built-in AI Assistant + local Streamable HTTP MCP server.
