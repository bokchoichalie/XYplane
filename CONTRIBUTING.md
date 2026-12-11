# Contributing to XYplane

Thank you for your interest in contributing to XYplane!

## Development Setup

XYplane targets **Windows 10/11 (x64)** with **Python 3.13** and **PySide6**:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\python.exe -m xyplane
```

## Running Tests

Before committing or opening a pull request, run the full offscreen test suite:

```powershell
$env:QT_QPA_PLATFORM='offscreen'
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

## Project Conventions

- **Architecture**: Keep UI (`xyplane/ui/`), calculation (`xyplane/calc/`), plotting (`xyplane/plot/`), file I/O (`xyplane/io/`), and data models (`xyplane/model.py`) cleanly separated.
- **Undo/Redo**: User-visible model or graph changes must push reversible `QUndoCommand` steps rather than mutating state silently.
- **UI**: Keep UI labels in English using the light theme defined in `xyplane/ui/theme.py` and matching the mockups in `docs/mockups/`.
- **Clean IP**: Do not copy third-party code comments or use commercial competitor product names in code identifiers or UI strings.
- **Tests**: Add regression tests alongside bug fixes or new calculation/UI features.

## Pull Requests

1. Fork the repository and create a topic branch from `main`.
2. Ensure all offscreen tests pass locally.
3. Update `docs/HANDOFF.md` or `CHANGELOG.md` if appropriate and describe the verification steps in your PR.
