"""Build the same widgets under the real Qt and under the stand-in, and list where they differ.

    python web/tools/qtcompare.py case.py [--out DIR] [--page 900x700] [--no-theme] [--tol 0] [--hints]

`case.py` defines `build()`, which returns one top-level widget, and may define `SIZE = (w, h)`. The widget
is shown in both toolkits with the application's theme. The tool writes `real.png`, `web.png`, `real.json`
and `web.json` into the output folder and prints each widget whose geometry (and, with --hints, size hint)
is not the same. Widgets are matched by class, object name and order among their siblings.
"""

import argparse
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent.parent


def _text_of(widget):
    for name in ("text", "title", "windowTitle"):
        getter = getattr(widget, name, None)
        if callable(getter):
            try:
                value = getter()
            except Exception:
                continue
            if isinstance(value, str) and value:
                return value
    return ""


def _node(widget, QWidget):
    geometry, hint, least = widget.geometry(), widget.sizeHint(), widget.minimumSizeHint()
    kids = [c for c in widget.children() if isinstance(c, QWidget) and not c.isWindow()]
    return {"cls": type(widget).__name__, "name": widget.objectName(),
            "g": [geometry.x(), geometry.y(), geometry.width(), geometry.height()],
            "vis": bool(widget.isVisible()), "hint": [hint.width(), hint.height()],
            "min": [least.width(), least.height()], "text": _text_of(widget),
            "kids": [_node(c, QWidget) for c in kids]}


def _run_side(side, case, out, page, theme):
    if side == "real":
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
        sys.path.insert(0, str(ROOT))
        from PySide6.QtWidgets import QApplication, QWidget
        app = QApplication.instance() or QApplication(["xyplane"])
        if theme:
            from xyplane.ui import theme as app_theme
            app_theme.apply(app)
        space = runpy.run_path(case)
        widget = space["build"]()
        if space.get("SIZE"):
            widget.resize(*space["SIZE"])
        widget.show()
        for _ in range(5):
            app.processEvents()
        tree = _node(widget, QWidget)
        widget.grab().save(str(out / "real.png"))
    else:
        sys.path.insert(0, str(TOOLS))
        from harness import Session
        from PySide6.QtWidgets import QWidget
        session = Session(*page)
        if theme:
            session.apply_theme()
        space = runpy.run_path(case)
        widget = space["build"]()
        size = space.get("SIZE")
        if size:
            widget.resize(*size)
        widget.show()
        if size and session.gui.main_window is widget:
            session.host.width, session.host.height = size
            session.send({"e": "viewport", "w": size[0], "h": size[1], "dpr": 1})
        session.pump()
        tree = _node(widget, QWidget)
        session.shot(out / "web.png")
        session.close()
    (out / f"{side}.json").write_text(json.dumps(tree, indent=1), encoding="utf-8")


def _differs(a, b, tol):
    return any(abs(x - y) > tol for x, y in zip(a, b))


def _compare(real, web, path, tol, hints, top, found):
    here = f"{path}/{real['cls']}" + (f"#{real['name']}" if real["name"] else "")
    label = f"{here}  {real['text'][:24]!r}" if real["text"] else here
    if real["vis"] != web["vis"]:
        found.append(f"{label}: visible real={real['vis']} web={web['vis']}")
    elif real["vis"]:
        a, b = (real["g"][2:], web["g"][2:]) if top else (real["g"], web["g"])
        if _differs(a, b, tol):
            found.append(f"{label}: geometry real={real['g']} web={web['g']}")
    if hints:
        if _differs(real["hint"], web["hint"], tol):
            found.append(f"{label}: sizeHint real={real['hint']} web={web['hint']}")
        if _differs(real["min"], web["min"], tol):
            found.append(f"{label}: minimumSizeHint real={real['min']} web={web['min']}")

    def keyed(kids):
        seen, out = {}, {}
        for kid in kids:
            base = (kid["cls"], kid["name"])
            seen[base] = seen.get(base, 0) + 1
            out[base + (seen[base],)] = kid
        return out

    ra, wa = keyed(real["kids"]), keyed(web["kids"])
    for key, kid in ra.items():
        if key in wa:
            _compare(kid, wa[key], here, tol, hints, False, found)
        else:
            found.append(f"{here}: only the real Qt has child {key[0]}#{key[1]} [{key[2]}] at {kid['g']}")
    for key, kid in wa.items():
        if key not in ra:
            found.append(f"{here}: only the stand-in has child {key[0]}#{key[1]} [{key[2]}] at {kid['g']}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("case")
    parser.add_argument("--out", default="")
    parser.add_argument("--page", default="900x700")
    parser.add_argument("--no-theme", action="store_true")
    parser.add_argument("--tol", type=int, default=0)
    parser.add_argument("--hints", action="store_true")
    parser.add_argument("--side", default="")
    args = parser.parse_args()
    case = str(Path(args.case).resolve())
    out = Path(args.out).resolve() if args.out else Path(case).with_suffix("")
    out.mkdir(parents=True, exist_ok=True)
    page = tuple(int(n) for n in args.page.lower().split("x"))
    if args.side:
        _run_side(args.side, case, out, page, not args.no_theme)
        return 0
    for side in ("real", "web"):
        command = [sys.executable, "-I", "-X", "utf8", __file__, case, "--out", str(out), "--page", args.page,
                   "--side", side]
        if args.no_theme:
            command.append("--no-theme")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        done = subprocess.run(command, env=env, capture_output=True, text=True, encoding="utf-8")
        if done.returncode:
            print(f"the {side} side failed:\n{done.stdout}\n{done.stderr}")
            return 2
    real = json.loads((out / "real.json").read_text(encoding="utf-8"))
    web = json.loads((out / "web.json").read_text(encoding="utf-8"))
    found = []
    _compare(real, web, "", args.tol, args.hints, True, found)
    for line in found[:200]:
        print(line)
    print(f"{len(found)} difference(s). Pictures: {out / 'real.png'} and {out / 'web.png'}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
