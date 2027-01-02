# PyInstaller spec. Run through packaging/build.ps1 on Windows and packaging/build_macos.sh on macOS.
import re
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
MACOS = sys.platform == "darwin"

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

# The graph kinds are imported by name while the app runs, so PyInstaller does not see them.
kinds = [f"xyplane.plot.kinds.{path.stem}" for path in (ROOT / "xyplane" / "plot" / "kinds").glob("*.py")
         if path.stem != "__init__"]

a = Analysis(
    [str(ROOT / "xyplane" / "__main__.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=["openpyxl", "scipy.special._cdflib", *kinds],
    excludes=excludes,
)
pyz = PYZ(a.pure)

icon = str(ROOT / "branding" / ("macos/xyplane-light.icns" if MACOS else "windows/xyplane-light.ico"))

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

if MACOS:
    version = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "xyplane" / "__init__.py").read_text(encoding="utf-8"))[1]
    project_type = "io.github.bokchoichalie.xyplane.project"
    app = BUNDLE(
        coll,
        name="XYplane.app",
        icon=icon,
        bundle_identifier="io.github.bokchoichalie.xyplane",
        version=version,
        info_plist={
            # Two programs share the bundle, and the console one would make PyInstaller hide the app from the Dock.
            "CFBundleExecutable": "XYplane",
            "LSBackgroundOnly": False,
            "NSHighResolutionCapable": True,
            "CFBundleVersion": version,
            # The version release.yml builds and runs the app on; build_macos.sh checks that nothing needs a newer one.
            "LSMinimumSystemVersion": "15.0",
            # The program has a light theme only, so the title bar must not turn dark.
            "NSRequiresAquaSystemAppearance": True,
            "NSDocumentsFolderUsageDescription": "XYplane keeps recovered projects and AI chat files in Documents/XYplane.",
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "XYplane Project",
                "CFBundleTypeRole": "Editor",
                "LSHandlerRank": "Owner",
                "LSItemContentTypes": [project_type],
            }],
            "UTExportedTypeDeclarations": [{
                "UTTypeIdentifier": project_type,
                "UTTypeDescription": "XYplane Project",
                "UTTypeConformsTo": ["public.data"],
                "UTTypeTagSpecification": {"public.filename-extension": ["xyp"]},
            }],
        },
    )
