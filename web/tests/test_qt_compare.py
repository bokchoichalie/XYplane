"""The stand-in against the real Qt: every expression of the corpus must give the same result."""

import json
from pathlib import Path

import pytest

import conftest  # noqa: F401  (puts the stand-in PySide6 first on sys.path)
import qt_corpus
from PySide6 import QtCore
try:
    from PySide6 import QtGui
except ImportError:
    QtGui = None

EXPECTED = Path(__file__).with_name("qt_expected.json")
ROWS = json.loads(EXPECTED.read_text(encoding="utf-8")) if EXPECTED.exists() else []
EXPR_ROWS = [r for r in ROWS if "expr" in r]
CHUNK = 250


def mismatches(rows):
    ns = qt_corpus.namespace(QtCore, QtGui)
    bad = []
    for row in rows:
        if "err" in row:
            continue  # Qt rejects the call; the stand-in may be lenient
        got = qt_corpus.evaluate(row["expr"], ns)
        if "err" in got:
            bad.append((row["expr"], row["out"], got["err"]))
        elif not qt_corpus.same(got["out"], row["out"]):
            bad.append((row["expr"], row["out"], got["out"]))
    return bad


@pytest.mark.parametrize("start", range(0, len(EXPR_ROWS), CHUNK))
def test_matches_real_qt(start):
    bad = mismatches(EXPR_ROWS[start:start + CHUNK])
    assert not bad, f"{len(bad)} differ; first:\n" + "\n".join(f"{e}\n   qt:  {w}\n   got: {g}" for e, w, g in bad[:12])


def test_corpus_is_big_enough():
    assert len(EXPR_ROWS) > 300


if __name__ == "__main__":
    import collections
    import sys

    per = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    include = sys.argv[2] if len(sys.argv) > 2 else ""
    exclude = sys.argv[3] if len(sys.argv) > 3 else None
    rows = [r for r in EXPR_ROWS if include in r["expr"] and not (exclude and exclude in r["expr"])]
    bad = mismatches(rows)
    print(len(bad), "of", len(rows))
    seen = collections.Counter()
    for e, w, g in bad:
        key = e.split("(")[0][:40] + "|" + (e.split(".")[-1].split("(")[0] if "." in e else "")
        seen[key] += 1
        if seen[key] <= per:
            if isinstance(w, list) and isinstance(g, list) and len(w) == len(g) and len(w) > 50:
                diff = [i for i in range(1, len(w)) if w[i] != g[i]]
                print(e[:200], "\n   differs at", len(diff), "of", len(w) - 1, "first", diff[:12])
            else:
                print(e[:200], "\n   qt: ", str(w)[:420], "\n   got:", str(g)[:420])
