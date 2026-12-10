from xyplane import __version__
from xyplane.ui.mainwindow import COPYRIGHT, about_text


def test_about_shows_version_copyright_and_license():
    text = about_text()
    assert __version__ in text
    assert COPYRIGHT in text
    assert "GNU General Public License" in text
    assert "WITHOUT ANY WARRANTY" in text


def test_repository_ships_gpl3_license_and_notices():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    license_text = (root / "LICENSE").read_text(encoding="utf-8")
    assert "GNU GENERAL PUBLIC LICENSE" in license_text
    assert "Version 3, 29 June 2007" in license_text
    notices = (root / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
    assert "PySide6" in notices and "numpy" in notices
