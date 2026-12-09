# Packaging

Builds the Windows executable with PyInstaller (onedir, no installer).

## Build

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\packaging\build.ps1          # add -Clean to remove build/ and dist/ first
```

## Output

- `dist\XYplane\XYplane.exe`
- `dist\XYplane-<version>-win64.zip` (version from `xyplane\__init__.py`)

`build/` and `dist/` are ignored by git.
