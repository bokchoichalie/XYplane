"""Settings: the Numbers and Export tabs, the number formats they set, transparent export and the size unit."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QPointF, QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from xyplane import prefs
from xyplane.model import Book, Column, Folder, Project, Sheet
from xyplane.plot.export import is_transparent
from xyplane.ui import analysis_picker as ap, board, graph, numbers, sheet
from xyplane.ui.analysis_core import Result
from xyplane.ui.mainwindow import MainWindow, iter_nodes
from xyplane.ui.settings_dialog import SettingsDialog


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def store(tmp_path):
    return QSettings(str(tmp_path / "own.ini"), QSettings.IniFormat)


@pytest.fixture
def window(qapp):
    w = MainWindow(Project(Folder("Project", [
        Book("DataBook", [Sheet("Sheet1", [
            Column("A", [1.0, 2.0, 3.0, 4.0], role="X"),
            Column("B", [10.0, 20.0, 30.0, 40.0]),
        ])]),
    ])))
    for mod in (graph, sheet, board):
        mod.install(w)
    w.resize(1280, 800)
    yield w
    w.setWindowModified(False)
    w.close()


def open_graph(w):
    book = next(n for n in iter_nodes(w.project.root) if isinstance(n, Book))
    g = graph.create_graph(w, book, book.sheets[0], book.sheets[0].columns, "line+symbol")
    return g, w.open_item(g)


# Prefs

def test_new_prefs_defaults_roundtrip_and_clamping(store):
    assert prefs.reader_digits(store) is None
    assert prefs.result_digits(store) == 4
    assert prefs.sci_exponent(store) == 5
    assert prefs.export_transparent(store) is False
    assert prefs.size_unit(store) == "mm"

    prefs.set_reader_digits(5, store)
    prefs.set_result_digits(7, store)
    prefs.set_sci_exponent(3, store)
    prefs.set_export_transparent(True, store)
    prefs.set_size_unit("inch", store)
    assert (prefs.reader_digits(store), prefs.result_digits(store), prefs.sci_exponent(store)) == (5, 7, 3)
    assert prefs.export_transparent(store) is True
    assert prefs.size_unit(store) == "inch"

    prefs.set_reader_digits(99, store)
    prefs.set_result_digits(1, store)
    prefs.set_sci_exponent(9, store)
    prefs.set_size_unit("furlong", store)
    assert prefs.reader_digits(store) == prefs.MAX_DIGITS
    assert prefs.result_digits(store) == prefs.MIN_DIGITS
    assert prefs.sci_exponent(store) == 6
    assert prefs.size_unit(store) == "mm"
    prefs.set_reader_digits(None, store)
    assert prefs.reader_digits(store) is None
    prefs.set_reader_digits("auto", store)
    assert prefs.reader_digits(store) is None


# Number formats

@pytest.mark.parametrize("value,digits,expected", [
    (2.20122, 3, "2.20"),
    (2.20122, 5, "2.2012"),
    (461.3812, 4, "461.4"),
    (9.99996, 4, "10.00"),
    (-0.0123, 3, "-0.0123"),
    (0.0, 4, "0.000"),
    (123456.0, 6, "123456"),
])
def test_fixed_digits_keep_trailing_zeros(value, digits, expected):
    assert numbers.format_value(value, digits, 7, keep_zeros=True) == expected


def test_format_value_digits_and_scientific_limit():
    assert numbers.format_value(2.20122, 3, 5, keep_zeros=True) == "2.20"
    assert numbers.format_value(2.20122, 5, 5, keep_zeros=True) == "2.2012"
    assert numbers.format_value(2.5, 4, 5) == "2.5"
    assert numbers.format_value(461.3812, 4, 5) == "461.4"
    assert numbers.format_value(0.0, 4, 5) == "0"
    assert numbers.format_value(float("nan"), 4, 5) == ""
    # Limit 1e5: 99999 stays plain, 1e5 and above is scientific, and so is anything below 1e-5.
    assert numbers.format_value(99999.0, 4, 5) == "99999"
    assert numbers.format_value(100000.0, 4, 5) == "1e5"
    assert numbers.format_value(123456.0, 4, 5) == "1.235e5"
    assert numbers.format_value(0.0000012, 4, 5) == "1.2e-6"
    assert numbers.format_value(0.0000123, 4, 5) == "0.0000123"
    assert numbers.format_value(-250000.0, 3, 5) == "-2.5e5"
    # Other limits.
    assert numbers.format_value(1500.0, 4, 3) == "1.5e3"
    assert numbers.format_value(1500.0, 4, 4) == "1500"
    assert numbers.format_value(150000.0, 4, 6) == "150000"
    assert numbers.format_value(0.0005, 4, 3) == "5e-4"


def test_reader_auto_follows_the_tick_step(store):
    assert numbers.tick_decimals(0.5) == 1
    assert numbers.tick_decimals(2) == 0
    assert numbers.tick_decimals(0.025) == 3
    assert numbers.format_reader(2.20122, 0.5) == "2.20"
    assert numbers.format_reader(2.20122, 1.0) == "2.2"
    assert numbers.format_reader(-0.001, 0.5) == "0.00"
    assert numbers.format_reader(2.20122, None) == "2.201"
    # A point on a curve shows its own value.
    assert numbers.format_reader(2.2012, 0.5, on_point=True) == "2.2012"
    assert numbers.format_reader(123456.789, 0.5, on_point=True) == "1.23457e5"


def test_reader_fixed_digits_and_scientific_limit():
    prefs.set_reader_digits(3)
    assert numbers.format_reader(2.20122, 0.5) == "2.20"
    assert numbers.format_reader(2.20122, 0.5, on_point=True) == "2.20"
    prefs.set_reader_digits(5)
    assert numbers.format_reader(2.20122, 0.5) == "2.2012"
    prefs.set_sci_exponent(3)
    assert numbers.format_reader(1500.0, 100.0) == "1.5000e3"
    prefs.set_reader_digits(None)
    assert numbers.format_reader(1500.0, 100.0) == "1.5e3"
    prefs.set_sci_exponent(6)
    assert numbers.format_reader(1500.0, 100.0) == "1500.0"


def test_result_digits_and_limit_follow_prefs():
    assert numbers.format_result(461.3812) == "461.4"
    prefs.set_result_digits(6)
    assert numbers.format_result(461.3812) == "461.381"
    prefs.set_result_digits(3)
    assert numbers.format_result(461.3812) == "461"
    prefs.set_sci_exponent(4)
    assert numbers.format_result(12345.0) == "1.23e4"


# The Data reader box

def reader_lines(w, ed, monkeypatch):
    boxes = []
    monkeypatch.setattr(ed.view, "_draw_reader_box", lambda p, at, frame, lines: boxes.append(lines))
    w.show()
    w.activateWindow()
    QApplication.processEvents()
    w.commands.run("graph.data_reader")
    ss = ed.scene.series[0]
    return boxes, ss


def test_reader_free_box_uses_the_tick_step_then_the_digits(window, monkeypatch):
    _, ed = open_graph(window)
    boxes, ss = reader_lines(window, ed, monkeypatch)
    p = ed.view.to_widget(QPointF(ss.px[1], ss.py[1])).toPoint()
    QTest.mouseMove(ed.view, p + QPointF(30, 20).toPoint())
    QTest.mouseMove(ed.view, p + QPointF(25, 20).toPoint())
    ed.view.repaint()
    x_step = ed.scene.axes["x"].ticks.step
    y_step = ed.scene.axes["y"].ticks.step
    vals = ed.scene.axis_values_at(ed.view._reader_free)
    assert boxes[-1] == [f"X = {numbers.format_reader(vals[0], x_step)}", f"Y = {numbers.format_reader(vals[1], y_step)}"]
    assert boxes[-1][0].split("= ")[1].count(".") == 1 and len(boxes[-1][0].split(".")[1]) == numbers.tick_decimals(x_step) + 1

    prefs.set_reader_digits(8)
    ed.view.repaint()
    shown = boxes[-1][0].split("= ")[1].lstrip("-")
    assert len(shown.replace(".", "").lstrip("0")) == 8


def test_reader_riding_box_shows_the_point_value_or_the_digits(window, monkeypatch):
    _, ed = open_graph(window)
    boxes, ss = reader_lines(window, ed, monkeypatch)
    QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, ed.view.to_widget(QPointF(ss.px[1], ss.py[1])).toPoint())
    assert ed.reader_point is not None
    ed.view.repaint()
    assert boxes[-1][1:] == ["X = 2", "Y = 20"]
    prefs.set_reader_digits(4)
    ed.view.repaint()
    assert boxes[-1][1:] == ["X = 2.000", "Y = 20.00"]


# Analysis result values

def test_values_line_follows_result_digits_and_limit():
    result = Result(tables=[("Item", ["Tensile Strength"]), ("Value", [461.3812])])
    assert ap.values_line(result, ["Item", "Value"]) == "Tensile Strength 461.4"
    prefs.set_result_digits(6)
    assert ap.values_line(result, ["Item", "Value"]) == "Tensile Strength 461.381"
    prefs.set_result_digits(4)
    big = Result(tables=[("Stress", [np.float64(123456.0)])])
    assert ap.values_line(big, ["Stress"]) == "Stress 1.235e5"
    prefs.set_sci_exponent(6)
    assert ap.values_line(big, ["Stress"]) == "Stress 123456"


# Settings dialog

def test_dialog_has_numbers_and_export_tabs_and_saves(qapp):
    dialog = SettingsDialog(QWidget())
    names = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
    assert "Numbers" in names and "Export" in names
    assert dialog.reader_digits.currentText() == "Auto"
    assert dialog.result_digits.value() == 4
    assert dialog.sci_exponent.currentText() == "1e5"
    assert dialog.size_unit.currentText() == "mm"
    assert not dialog.export_transparent.isChecked()
    assert "JPG" in dialog.export_transparent.toolTip()

    dialog.reader_digits.setCurrentIndex(dialog.reader_digits.findData(6))
    dialog.result_digits.setValue(5)
    dialog.sci_exponent.setCurrentIndex(dialog.sci_exponent.findData(4))
    dialog.export_format.setCurrentIndex(dialog.export_format.findData("tif"))
    dialog.export_dpi.setValue(450)
    dialog.export_transparent.setChecked(True)
    dialog.size_unit.setCurrentIndex(dialog.size_unit.findData("inch"))
    dialog.accept()

    assert prefs.reader_digits() == 6
    assert prefs.result_digits() == 5
    assert prefs.sci_exponent() == 4
    assert prefs.default_export_format() == "tif"
    assert prefs.default_export_dpi() == 450
    assert prefs.export_transparent() is True
    assert prefs.size_unit() == "inch"

    again = SettingsDialog(QWidget())
    assert again.reader_digits.currentData() == 6
    assert again.result_digits.value() == 5
    assert again.sci_exponent.currentData() == 4
    assert again.export_format.currentData() == "tif"
    assert again.export_dpi.value() == 450
    assert again.export_transparent.isChecked()
    assert again.size_unit.currentData() == "inch"
    prefs.set_reader_digits(None)
    assert SettingsDialog(QWidget()).reader_digits.currentText() == "Auto"


# Transparent export

def corner_alpha(path):
    image = QImage(str(path))
    return image.pixelColor(1, 1).alpha(), image.pixelColor(image.width() // 2, image.height() // 2).alpha()


@pytest.mark.parametrize("fmt", ["png", "tif"])
def test_graph_export_transparent_background(window, tmp_path, fmt):
    g, ed = open_graph(window)
    on, off = tmp_path / f"on.{fmt}", tmp_path / f"off.{fmt}"
    prefs.set_export_transparent(True)
    ed.export_format = fmt
    ed.export_dpi = 72
    assert ed.export_to(on)
    prefs.set_export_transparent(False)
    assert ed.export_to(off)
    assert corner_alpha(on)[0] == 0
    assert corner_alpha(off)[0] == 255


def test_graph_export_jpg_stays_white_and_svg_pdf_skip_the_page_fill(window, tmp_path):
    g, ed = open_graph(window)
    prefs.set_export_transparent(True)
    ed.export_format = "jpg"
    ed.export_dpi = 72
    assert ed.export_to(tmp_path / "a.jpg")
    image = QImage(str(tmp_path / "a.jpg"))
    assert image.pixelColor(1, 1).red() > 240
    assert is_transparent("jpg", True) is False
    assert is_transparent("png", True) is True

    ed.export_format = "svg"
    assert ed.export_to(tmp_path / "a.svg")
    prefs.set_export_transparent(False)
    assert ed.export_to(tmp_path / "b.svg")
    clear, filled = (tmp_path / "a.svg").read_text(encoding="utf-8"), (tmp_path / "b.svg").read_text(encoding="utf-8")
    assert len(clear) < len(filled)
    ed.export_format = "pdf"
    prefs.set_export_transparent(True)
    assert ed.export_to(tmp_path / "a.pdf") and (tmp_path / "a.pdf").stat().st_size > 0


def test_board_figure_export_transparent_background(window, tmp_path):
    open_graph(window)
    b = window.new_item("board")
    ed = window.open_item(b)
    ed.add_graphs([n for n in iter_nodes(window.project.root) if isinstance(n, graph.Graph)])
    prefs.set_export_transparent(True)
    ed.export_figure(tmp_path / "f.png", dpi=72)
    prefs.set_export_transparent(False)
    ed.export_figure(tmp_path / "g.png", dpi=72)
    assert corner_alpha(tmp_path / "f.png")[0] == 0
    assert corner_alpha(tmp_path / "g.png")[0] == 255
    prefs.set_export_transparent(True)
    ed.export_figure(tmp_path / "h.jpg", dpi=72)
    assert QImage(str(tmp_path / "h.jpg")).pixelColor(1, 1).red() > 240


# Size unit

def test_board_panel_shows_the_size_unit(window):
    b = window.new_item("board")
    ed = window.open_item(b)
    panel = ed.panel
    assert panel.width_mm.unit() == "mm" and panel.width_mm.value() == 90.0
    prefs.set_size_unit("inch")
    panel.load()
    assert panel.width_mm.unit() == "in"
    assert panel.width_mm.value() == pytest.approx(3.54, abs=0.005)
    assert panel.h_offset.value() == pytest.approx(5.0 / 25.4, abs=0.005)
    # What is typed is in inches, what is stored stays in mm.
    panel.width_mm.setValue(7.0)
    assert ed.export_settings()["width_mm"] == pytest.approx(7.0 * 25.4)
    prefs.set_size_unit("mm")
    panel.load()
    assert panel.width_mm.unit() == "mm"
    assert panel.width_mm.value() == pytest.approx(177.8, abs=0.05)


def test_board_panel_follows_the_unit_saved_in_settings(window, monkeypatch):
    panel = window.open_item(window.new_item("board")).panel
    assert [panel.width_preset.itemText(i) for i in (1, 2)] == ["90 mm", "180 mm"]

    def choose_inch(dialog):
        dialog.size_unit.setCurrentIndex(dialog.size_unit.findData("inch"))
        dialog.accept()

    # The window has no assistant tab content here, so the dialog has only its own settings.
    monkeypatch.setattr(window, "_assistant", None)
    monkeypatch.setattr(SettingsDialog, "exec", choose_inch)
    window.show_settings()
    assert panel.width_mm.unit() == "in"
    assert [panel.width_preset.itemText(i) for i in (1, 2)] == ["3.54 in", "7.09 in"]
    assert panel.width_preset.itemData(1) == 90.0
    assert panel.width_preset.currentIndex() == 1
    assert panel.width_mm.value() == pytest.approx(3.54, abs=0.005)
