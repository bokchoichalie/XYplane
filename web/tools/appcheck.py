"""Start the real application on the stand-in toolkit under CPython and report what happened.

    python web/tools/appcheck.py [--out DIR] [--size 1280x800] [--json]

It writes `boot.png` (the page as the fake host draws it) into DIR, then prints the crash logs the application
wrote, the widget modules that failed to load and the Qt members the application used that the stand-in does not
have. Exit code 0 when the main window is on screen and nothing of that list is present.

Run it in its own process: the application installs process-wide hooks.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

from harness import Session  # noqa: E402


def boot(width, height, data_dir):
    """(session, report) after the application's own start-up."""
    session = Session(width, height, make_app=False)
    report = {"window": False, "error": "", "logs": {}, "broken": {}, "missing": [], "errors": []}
    try:
        window = session.start_application(data_dir)
        session.pump()
        report["window"] = bool(window is not None and window.isVisible())
        report["title"] = session.host.title
    except BaseException as error:  # the report must come out whatever the start-up raised
        import traceback
        report["error"] = "".join(traceback.format_exception(error))
    from PySide6 import QtWidgets, _core
    report["broken"] = dict(QtWidgets.BROKEN)
    report["missing"] = sorted(getattr(_core, "UNIMPLEMENTED", ()))
    report["errors"] = list(session.gui.errors)
    for log in sorted(Path(data_dir).rglob("*.log")):
        text = log.read_text(encoding="utf-8", errors="replace")
        if "Traceback" in text:
            report["logs"][log.name] = text
    return session, report


def passed(report):
    return bool(report["window"]) and not (report["error"] or report["logs"] or report["broken"]
                                           or report["missing"] or report["errors"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="")
    parser.add_argument("--size", default="1280x800")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    width, height = (int(v) for v in args.size.lower().split("x"))
    out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="xyweb-check-"))
    out.mkdir(parents=True, exist_ok=True)
    data_dir = tempfile.mkdtemp(prefix="xyweb-data-")
    session, report = boot(width, height, data_dir)
    try:
        session.shot(str(out / "boot.png"))
        report["picture"] = str(out / "boot.png")
    except Exception as error:
        report["picture"] = f"no picture: {error}"
    finally:
        session.close()
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        print("main window on screen:", report["window"], "| title:", report.get("title", ""))
        print("picture:", report["picture"])
        for key in ("error",):
            if report[key]:
                print(f"--- {key}\n{report[key]}")
        for name, text in report["logs"].items():
            print(f"--- log {name}\n{text[-4000:]}")
        for text in report["errors"][:5]:
            print(f"--- error in a handler\n{text[-3000:]}")
        if report["broken"]:
            print("--- modules that did not load")
            for name, text in report["broken"].items():
                print(f"  {name}: {text}")
        if report["missing"]:
            print(f"--- {len(report['missing'])} Qt members the stand-in does not have")
            for name in report["missing"][:200]:
                print("  ", name)
    return 0 if passed(report) else 1


if __name__ == "__main__":
    sys.exit(main())
