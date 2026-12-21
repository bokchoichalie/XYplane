# Packaging

Builds the Windows executable with PyInstaller (onedir, no installer).

## Build

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\packaging\build.ps1          # add -Clean to remove build/ and dist/ first
```

## Output

- `dist\XYplane\XYplane.exe` (windowed app)
- `dist\XYplane\xyplane-cli.exe` (console twin for `--background` and `--mcp`, which need stdin/stdout; shares `_internal` with `XYplane.exe`; not on PATH, no shortcuts). Register it in an MCP client with command `<install folder>\xyplane-cli.exe` and args `["--mcp"]`, or `claude mcp add xyplane -- "<install folder>\xyplane-cli.exe" --mcp`
- `dist\XYplane-<version>-win64.zip` (version from `xyplane\__init__.py`)

`build/` and `dist/` are ignored by git.

## Reproducible builds

CI installs pinned versions from equirements.lock (runtime) and equirements-dev.txt. Regenerate the lock from a clean venv after changing equirements.txt.

## Code signing (optional)

Set the certificate thumbprint before building to sign XYplane.exe, xyplane-cli.exe and Setup.exe with signtool (Windows SDK). The certificate must be in the certificate store. SHA256SUMS is computed after signing. Without the variable the build prints "Signing skipped".

```powershell
$env:XYPLANE_SIGN_CERT_SHA1 = '<thumbprint>'
.\packaging\build.ps1 -Clean
```
