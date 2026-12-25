"""The application's main window with an empty project, for a whole-window comparison with the real Qt."""

import os
import tempfile

SIZE = (1280, 800)


def build():
    # Both toolkits start from empty settings and an empty data folder, not from this computer's.
    data = tempfile.mkdtemp(prefix="xyplane-case-")
    os.environ["LOCALAPPDATA"] = data
    os.environ["APPDATA"] = data
    from PySide6.QtCore import QSettings
    if hasattr(QSettings, "setPath"):
        QSettings.setDefaultFormat(QSettings.IniFormat)
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, data)
    from xyplane import app
    return app.build_window()
