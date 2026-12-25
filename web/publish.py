"""Put the page where the project's web site serves it: python web/publish.py

GitHub Pages serves the docs/ folder of the main branch, so the browser version goes to docs/app/ and is reached
at <site>/app/. The script builds the archive and copies what the page loads. Commit and push docs/app/ after it.
"""

import shutil
from pathlib import Path

import build

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
OUT = ROOT / "docs" / "app"
PAGE = ("index.html", "coi-sw.js", "css", "js", "dist/app.zip")
SOURCE_URL = "https://github.com/bokchoichalie/XYplane"
NOTICE = f"""XYplane in the browser

XYplane is free software under the GNU General Public License, version 3 (XYplane-LICENSE.txt).
Source: {SOURCE_URL}

dist/app.zip holds the Python source that runs in the page. It also carries openpyxl and et_xmlfile; their
licences are in this folder.
At run time the page loads Pyodide, NumPy and SciPy from cdn.jsdelivr.net/pyodide/. Each comes with its own
licence there.
"""


def _licences(target):
    target.mkdir(parents=True)
    (target / "NOTICE.txt").write_text(NOTICE, encoding="utf-8")
    shutil.copyfile(ROOT / "LICENSE", target / "XYplane-LICENSE.txt")
    site = build._site_dir()
    for name in build.SITE_PACKAGES:
        found = [path for info in site.glob(f"{name}-*.dist-info") for path in info.rglob("LICEN*")]
        if not found:
            raise SystemExit(f"no licence file found for {name}")
        for path in found:
            shutil.copyfile(path, target / f"{name}-{path.name}.txt")


def main():
    if OUT.exists() and not (OUT / "coi-sw.js").is_file():
        raise SystemExit(f"{OUT} exists and is not a copy of the page: it is left alone")
    build.main()
    if OUT.exists():
        shutil.rmtree(OUT)
    for name in PAGE:
        source, target = WEB / name, OUT / name
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    # The repository ignores dist/ folders and archives; this one is the published archive.
    (OUT / ".gitignore").write_text("!dist/\n!dist/app.zip\n", encoding="utf-8")
    _licences(OUT / "licences")
    files = [path for path in OUT.rglob("*") if path.is_file()]
    print(f"{OUT}: {len(files)} files, {sum(path.stat().st_size for path in files) / 1024:.0f} KiB")


if __name__ == "__main__":
    main()
