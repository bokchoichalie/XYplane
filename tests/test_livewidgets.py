import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent

# Unreachable widgets with children made in C++, and a collector set to run every few allocations: the state in
# which reading the raw list crashes.
_SCRIPT = """
import gc, os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, sys.argv[1])
from PySide6.QtWidgets import QApplication, QCalendarWidget
import livewidgets
app = QApplication([])
gc.disable()
live = [QCalendarWidget() for _ in range(200)]
for _ in range(200):
    w = QCalendarWidget()
    w.me = w
del w
gc.enable()
gc.set_threshold(50, 2, 2)
names = [type(w).__name__ for w in livewidgets.all_widgets()]
tops = [w for w in livewidgets.top_level_widgets() if isinstance(w, QCalendarWidget)]
assert gc.isenabled()
print("OK", len(tops))
"""


def test_listing_widgets_survives_a_collection_of_unreachable_widgets():
    done = subprocess.run([sys.executable, "-c", _SCRIPT, str(HERE)], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip() == "OK 200"


def test_no_test_lists_widgets_through_qapplication():
    raw = re.compile(r"\.(allWidgets|topLevelWidgets)\(")
    found = [f"{path.name}:{n}" for path in sorted(HERE.rglob("*.py")) if path.name != "livewidgets.py"
             for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if raw.search(line)]
    assert not found, found
