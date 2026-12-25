"""Write THIRD_PARTY_NOTICES.txt for the packages that requirements.txt pulls into the app bundle.

Run with the project's virtual environment: .venv\\Scripts\\python.exe tools\\third_party_notices.py
"""
import re
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "THIRD_PARTY_NOTICES.txt"
RULE = "=" * 78

# The Qt wheels only ship the commercial license reference; the app uses them under the open-source terms.
QT_PACKAGES = {"pyside6", "pyside6-essentials", "pyside6-addons", "pyside6-pdf", "pyside6-webengine", "shiboken6"}
QT_NOTE = (
    "Used under the GNU General Public License version 3 (one of the license options above).\n"
    "The full GPL-3.0 text is in LICENSE. Qt and PySide source code: https://code.qt.io\n"
)


def runtime_closure():
    env = default_environment()
    todo = []
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            todo.append(Requirement(line))
    seen = {}
    while todo:
        req = todo.pop()
        key = canonicalize_name(req.name)
        if key in seen:
            continue
        try:
            dist = metadata.distribution(req.name)
        except metadata.PackageNotFoundError:
            continue
        seen[key] = dist
        for spec in dist.requires or ():
            sub = Requirement(spec)
            # Extras are not installed for the bundle, so requirements gated on an extra are skipped.
            if sub.marker is not None:
                if "extra" in str(sub.marker) or not sub.marker.evaluate({**env, "extra": ""}):
                    continue
            todo.append(sub)
    return sorted(seen.values(), key=lambda d: canonicalize_name(d.metadata["Name"]))


def license_summary(dist):
    md = dist.metadata
    expr = md.get("License-Expression")
    if expr:
        return expr
    classifiers = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or () if c.startswith("License ::")]
    if classifiers:
        return "; ".join(classifiers)
    text = (md.get("License") or "").strip()
    return text.splitlines()[0] if text else "See license text"


def homepage(dist):
    md = dist.metadata
    if md.get("Home-page"):
        return md["Home-page"]
    for entry in md.get_all("Project-URL") or ():
        label, _, url = entry.partition(",")
        if re.search(r"home|source|repository", label, re.I):
            return url.strip()
    return ""


def license_texts(dist):
    texts = []
    for f in dist.files or ():
        name = f.name.upper()
        in_info = ".dist-info" in str(f.parent)
        if in_info and (name.startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS")) or "LICENSES" in str(f).upper()):
            path = Path(f.locate())
            if path.is_file():
                texts.append((f.name, path.read_text(encoding="utf-8", errors="replace").strip()))
    return texts


def main():
    parts = [
        "XYplane third-party notices",
        "",
        "The XYplane application bundle includes the software listed below. Each component is",
        "distributed under its own license, reproduced here.",
        "",
    ]
    # Windows keeps the license at the top of the install, other systems beside the standard library.
    python_license = next((p for p in (Path(sys.base_prefix) / "LICENSE.txt", Path(sysconfig.get_path("stdlib")) / "LICENSE.txt")
                           if p.is_file()), None)
    parts += [RULE, f"Python {sys.version.split()[0]}", "License: Python Software Foundation License", "https://www.python.org", RULE, ""]
    if python_license is not None:
        parts += [python_license.read_text(encoding="utf-8", errors="replace").strip(), ""]

    for dist in runtime_closure():
        key = canonicalize_name(dist.metadata["Name"])
        parts += [RULE, f"{dist.metadata['Name']} {dist.version}", f"License: {license_summary(dist)}"]
        url = homepage(dist)
        if url:
            parts.append(url)
        parts += [RULE, ""]
        if key in QT_PACKAGES:
            parts += [QT_NOTE]
            continue
        texts = license_texts(dist)
        if not texts and dist.metadata.get("License"):
            texts = [("License", dist.metadata["License"].strip())]
        for name, text in texts:
            parts += [f"--- {name} ---", text, ""]

    OUT.write_text("\n".join(parts).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
