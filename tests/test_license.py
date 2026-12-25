import struct
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from xyplane import __version__
from xyplane.ui.mainwindow import COPYRIGHT, MainWindow, about_text


def test_about_shows_version_copyright_and_license():
    text = about_text()
    assert __version__ in text
    assert COPYRIGHT in text
    assert "GNU General Public License" in text
    assert "WITHOUT ANY WARRANTY" in text


def test_repository_ships_gpl3_license_and_notices():
    root = Path(__file__).resolve().parent.parent
    license_text = (root / "LICENSE").read_text(encoding="utf-8")
    assert "GNU GENERAL PUBLIC LICENSE" in license_text
    assert "Version 3, 29 June 2007" in license_text
    notices = (root / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
    assert "PySide6" in notices and "numpy" in notices


def test_windows_icon_has_all_seven_png_frames():
    root = Path(__file__).resolve().parent.parent
    ico_path = root / "branding" / "windows" / "xyplane-light.ico"
    data = ico_path.read_bytes()
    reserved, itype, count = struct.unpack_from("<HHH", data, 0)
    assert reserved == 0 and itype == 1 and count == 7
    sizes = []
    for i in range(count):
        w, h, _, _, _, _, blob_size, offset = struct.unpack_from("<BBBBHHII", data, 6 + i * 16)
        sizes.append(256 if w == 0 else w)
        assert w == h
        assert data[offset : offset + 8] == b"\x89PNG\r\n\x1a\n"
        assert blob_size > 0
    assert sizes == [16, 24, 32, 48, 64, 128, 256]


def test_two_tier_branding_svgs_exist_and_preserve_full_symbol():
    root = Path(__file__).resolve().parent.parent
    app_svg = root / "branding" / "svg" / "xyplane-app-icon-light.svg"
    favicon_svg = root / "docs" / "favicon.svg"
    full_svg = root / "branding" / "svg" / "xyplane-icon-light.svg"
    assert app_svg.is_file() and favicon_svg.is_file() and full_svg.is_file()
    app_svg_text = app_svg.read_text(encoding="utf-8")
    favicon_svg_text = favicon_svg.read_text(encoding="utf-8")
    assert 'stroke-width="32"' in app_svg_text
    assert 'stroke-width="48"' in favicon_svg_text
    assert app_svg_text.replace('stroke-width="32"', 'stroke-width="48"') == favicon_svg_text
    assert "polyline" in full_svg.read_text(encoding="utf-8")


def test_about_dialog_displays_full_symbol_pixmap():
    _ = QApplication.instance() or QApplication([])
    window = MainWindow()
    try:
        dialog = window._build_about_dialog()
        # Qt drops the title of a message box on macOS, as the system guidelines ask.
        assert dialog.windowTitle() == ("" if sys.platform == "darwin" else "About XYplane")
        assert dialog.text() == about_text()
        pm = dialog.iconPixmap()
        assert not pm.isNull()
        assert pm.width() == 96 and pm.height() == 96
    finally:
        window.setWindowModified(False)
        window.close()
