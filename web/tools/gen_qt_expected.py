"""Write web/tests/qt_expected.json: what the real Qt returns for the corpus of web/tests/qt_corpus.py.

Run it with the desktop environment (the one that has the real PySide6):
    .venv\\Scripts\\python web\\tools\\gen_qt_expected.py
The stand-in tests evaluate the same expressions and compare.
"""

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TESTS = Path(__file__).resolve().parents[1] / "tests"
sys.path.insert(0, str(TESTS))

from PySide6 import QtCore, QtGui  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

import qt_corpus  # noqa: E402


def main():
    app = QGuiApplication([])  # noqa: F841  (the font classes need an application object)
    ns = qt_corpus.namespace(QtCore, QtGui)
    rows = []
    for expr in qt_corpus.build_cases():
        row = {"expr": expr}
        row.update(qt_corpus.evaluate(expr, ns))
        rows.append(row)
    for kind, build in qt_corpus.GRID_BUILDERS.items():
        rows += build(ns)
    out = TESTS / "qt_expected.json"
    out.write_text(json.dumps(rows, separators=(",", ":")), encoding="utf-8")
    errors = sum(1 for r in rows if "err" in r)
    print(f"{out}: {len(rows)} cases ({errors} raise in real Qt), {out.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    main()
