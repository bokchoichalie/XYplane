"""Lists of the application's widgets that are safe to read.

QApplication.allWidgets() and topLevelWidgets() hand over a list of C++ pointers and PySide then wraps them one by
one. Making the wrappers allocates, and that can start a garbage collection. A collection that frees an unreachable
widget still waiting in the list leaves a dangling pointer, and reading it corrupts the heap or crashes. Tests must
list widgets through here, never through QApplication directly.
"""

import gc

from PySide6.QtWidgets import QApplication


def _listed(call):
    gc.collect()
    enabled = gc.isenabled()
    gc.disable()
    try:
        return call()
    finally:
        if enabled:
            gc.enable()


def all_widgets():
    return _listed(QApplication.allWidgets)


def top_level_widgets():
    return _listed(QApplication.topLevelWidgets)
