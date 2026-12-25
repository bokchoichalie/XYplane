"""Pack what the page runs into web/dist/app.zip: python web/build.py

The archive unpacks to /app in the browser: the desktop code (xyplane/, unchanged), the stand-in toolkit and the
browser layer (py/), the pure-Python packages the browser's Python does not ship (site/), and the images the
interface loads at run time.
"""

import sys
import zipfile
from pathlib import Path

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
OUT = WEB / "dist" / "app.zip"
SITE_PACKAGES = ("openpyxl", "et_xmlfile")


def _site_dir():
    for entry in sys.path:
        if entry.endswith("site-packages") and (Path(entry) / "openpyxl").is_dir():
            return Path(entry)
    candidate = ROOT / ".venv" / "Lib" / "site-packages"
    if (candidate / "openpyxl").is_dir():
        return candidate
    raise SystemExit("openpyxl is not installed: run this with the project's Python (.venv)")


def _tree(folder, prefix, suffixes):
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.suffix.lower() in suffixes and "__pycache__" not in path.parts:
            yield path, f"{prefix}/{path.relative_to(folder).as_posix()}"


def entries():
    yield from _tree(ROOT / "xyplane", "xyplane", {".py"})
    yield from _tree(WEB / "py", "py", {".py", ".json"})
    site = _site_dir()
    for name in SITE_PACKAGES:
        yield from _tree(site / name, f"site/{name}", {".py"})
    yield from _tree(ROOT / "icons" / "ui24", "icons/ui24", {".svg"})
    yield from _tree(ROOT / "icons" / "plot48", "icons/plot48", {".svg"})
    yield from _tree(ROOT / "docs" / "img" / "guides", "guides", {".png"})
    for relative in ("branding/windows/xyplane-light.ico", "branding/png/light/xyplane-icon-light-128x128.png"):
        yield ROOT / relative, relative


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path, name in entries():
            archive.write(path, name)
            count += 1
    print(f"{OUT}: {count} files, {OUT.stat().st_size / 1024:.0f} KiB")


if __name__ == "__main__":
    main()
