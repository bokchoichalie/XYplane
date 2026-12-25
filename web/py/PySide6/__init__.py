"""Stand-in for PySide6 in the browser build of XYplane.

XYplane's renderer, graph editor and panels are written against Qt. This package gives them the same class
names with no Qt behind them: geometry and painting are pure Python (a painter records what it draws, and the
page replays the record on a canvas), and widgets are a tree of plain objects that the page shows as HTML.
"""

__version__ = "6.12.1"
