"""Keeps Python's cyclic garbage collector on the thread that owns the Qt objects.

An automatic collection runs on whichever thread happens to allocate. On a worker thread it deletes unreachable
QObjects and timers there while the GUI thread may be using them, and the process dies in native code. So the
automatic collector is off, and the owning thread collects at points where no Qt call is under way.
"""

import gc

from PySide6.QtCore import QTimer

# A generation is collected at most once per tick, so a full collection stays rare and its pause goes unnoticed.
INTERVAL_MS = 1000


def hold():
    """Turn the automatic collector off. The caller then calls collect_due() from its own thread."""
    gc.disable()


def collect_due():
    """Collect the oldest generation that is over its threshold, as the automatic collector would."""
    for generation in (2, 1, 0):
        if gc.get_count()[generation] > gc.get_threshold()[generation]:
            gc.collect(generation)
            return


def install(app):
    """Collect from the event loop of `app` from now on. Returns the timer, a child of `app`."""
    hold()
    timer = QTimer(app)
    timer.setInterval(INTERVAL_MS)
    timer.timeout.connect(collect_due)
    timer.start()
    return timer
