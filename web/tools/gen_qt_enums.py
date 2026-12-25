"""Write web/py/PySide6/_enumdata.json: the integer value of every enum member of the Qt classes.

Run it with the desktop environment (the one that has the real PySide6):
    .venv\\Scripts\\python web\\tools\\gen_qt_enums.py
The browser build has no Qt, so its stand-in classes read their enum values from this file.
"""

import enum
import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

OUT = Path(__file__).resolve().parents[1] / "py" / "PySide6" / "_enumdata.json"


def enums_of(cls):
    found = {}
    for name in dir(cls):
        if name.startswith("_"):
            continue
        try:
            member = getattr(cls, name)
        except Exception:
            continue
        if isinstance(member, type) and issubclass(member, enum.Enum):
            # Iterating an enum skips aliases (QFont.SansSerif) and the multi-bit members of a flag
            # (Qt.WindowType_Mask); __members__ has them all. Canonical names go first, so a lookup by value
            # answers with the canonical one.
            values, aliases = {}, {}
            for key, item in member.__members__.items():
                try:
                    (values if item.name == key else aliases)[key] = int(item.value)
                except (TypeError, ValueError):
                    pass
            values.update(aliases)
            if values:
                found[name] = values
    return found


def main():
    data = {}
    for module in (QtCore, QtGui, QtWidgets):
        # The Qt modules load their classes on first access, so vars() misses most of them.
        for name in dir(module):
            cls = getattr(module, name, None)
            if isinstance(cls, type) and not name.startswith("_"):
                found = enums_of(cls)
                if found:
                    data[name] = found
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"{OUT}: {len(data)} classes, {sum(len(v) for c in data.values() for v in c.values())} members, "
          f"{OUT.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    main()
