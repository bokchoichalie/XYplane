# PyInstaller spec. Run through packaging/build.ps1.
from pathlib import Path

ROOT = Path(SPECPATH).parent

# theme.ROOT is derived from __file__, so these folders must sit beside the
# xyplane package inside the bundle.
datas = [
    (str(ROOT / "branding"), "branding"),
    (str(ROOT / "icons" / "ui24"), "icons/ui24"),
    (str(ROOT / "icons" / "plot48"), "icons/plot48"),
    (str(ROOT / "docs" / "img" / "guides"), "guides"),
]

# The app imports only QtCore, QtGui, QtWidgets and QtSvg.
excludes = [
    "tkinter",
    "pytest",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DExtras",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtNetwork",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtBluetooth",
    "PySide6.QtLocation",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtWebSockets",
    "PySide6.QtWebChannel",
]

a = Analysis(
    [str(ROOT / "xyplane" / "__main__.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=["openpyxl", "scipy.special._cdflib"],
    excludes=excludes,
)
pyz = PYZ(a.pure)

icon = str(ROOT / "branding" / "windows" / "xyplane-light.ico")

exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="XYplane",
    console=False,
    icon=icon,
)

# A windowed exe has no stdin/stdout, so --background and --mcp need this
# console twin. Both exes share one COLLECT and therefore one _internal.
exe_cli = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="xyplane-cli",
    console=True,
    icon=icon,
)
coll = COLLECT(exe, exe_cli, a.binaries, a.datas, name="XYplane")
