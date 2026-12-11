import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from xyplane.model import Book, Column, Sheet
from xyplane.ui import picker as picker_mod
from xyplane.ui.kit import SegmentedButton
from xyplane.ui.picker import BY_ID, ChipToggle, PlotPicker, plot_settings


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def make(qapp, picked=(0, 1, 2)):
    x = np.arange(6.0)
    sheet = Sheet("S", [Column("A", x, role="X"), Column("B", x * 2), Column("C", x * 0.1, role="YErr"),
                        Column("E", x + 20, role="Z")])
    book = Book("Data", [sheet])
    seen = []
    p = PlotPicker((book, sheet, [sheet.columns[i] for i in picked]), lambda t: seen.append(t) or True)
    p.seen = seen
    return p, book, sheet


def chip(p, text):
    return next(c for c in p.chip_bar.findChildren(ChipToggle) if text in c.accessibleName() and not c.isHidden())


def option(p, label):
    # A replaced row is hidden and waits for deleteLater, so skip hidden controls.
    return next((s for s in p.options_box.findChildren(SegmentedButton)
                 if s.accessibleName() == label and s.isVisibleTo(p)), None)


def test_chips_show_selected_and_addable_columns(qapp):
    p, _, _ = make(qapp)
    names = [c.accessibleName() for c in p.chip_bar.findChildren(ChipToggle)]
    assert names == ["A A · X", "B B · Y", "C C · YErr", "D E · Z"]
    assert chip(p, "E · Z").isOn() is False
    assert chip(p, "C · YErr").isOn() is True


def test_toggling_a_chip_changes_availability_and_plotted_columns(qapp):
    p, _, _ = make(qapp)
    p._hovered(BY_ID["Scatter"])
    assert [c.name for c in p.selection[2]] == ["A", "B", "C"]
    chip(p, "C · YErr").toggled.emit(False)
    assert [c.name for c in p.selection[2]] == ["A", "B"]
    assert "YErr" not in p.mapping_text()
    assert p.selected_type is BY_ID["Scatter"]
    chip(p, "E · Z").toggled.emit(True)
    assert [c.name for c in p.selection[2]] == ["A", "B", "E"]
    assert "Z: E" in p.mapping_text()


def test_only_y_and_x_chips_cannot_be_turned_off(qapp):
    p, _, _ = make(qapp)
    assert not chip(p, "A · X")._toggleable and not chip(p, "B · Y")._toggleable
    assert chip(p, "C · YErr")._toggleable


def test_error_band_option_reaches_the_plot_settings(qapp):
    p, book, sheet = make(qapp)
    p._hovered(BY_ID["Line"])
    assert option(p, "Error bars").isEnabled()
    option(p, "Error bars").setCurrentIndex(1)
    cols = p.selection[2]
    series = plot_settings(book, sheet, cols, "line")["series"]
    assert series[0]["y_err"] == "C" and series[0]["style"]["err_style"] == "band"
    chip(p, "C · YErr").toggled.emit(False)
    assert not option(p, "Error bars").isEnabled()
    assert "err_style" not in plot_settings(book, sheet, p.selection[2], "line")["series"][0]["style"]


def test_column_has_no_band_choice(qapp):
    p, book, sheet = make(qapp)
    p._opts["err_style"] = "band"
    p._hovered(BY_ID["Column"])
    assert not option(p, "Error bars").isEnabled()
    style = plot_settings(book, sheet, p.selection[2], "column")["series"][0]["style"]
    assert "err_style" not in style


def test_size_color_and_display_options(qapp):
    p, book, sheet = make(qapp)
    p._hovered(BY_ID["Scatter"])
    assert not option(p, "Size by").isEnabled()
    chip(p, "E · Z").toggled.emit(True)
    option(p, "Size by").setCurrentIndex(1)
    option(p, "Color by").setCurrentIndex(1)
    option(p, "Display").setCurrentIndex(1)
    cols = p.selection[2]
    style = plot_settings(book, sheet, cols, "scatter")["series"][0]["style"]
    z = sheet.columns[3]
    assert style["size_by"] == z.id and style["color_by"] == z.id and style["display"] == "density"
    image = picker_mod.preview_image(book, sheet, cols, "scatter", picker_mod.PREVIEW_SIZE)
    assert not image.isNull()


def test_options_hidden_for_types_without_them_and_plot_uses_chosen_columns(qapp):
    p, _, _ = make(qapp)
    p._hovered(BY_ID["Area"])
    assert p.options_box.isHidden()
    chip(p, "C · YErr").toggled.emit(False)
    p._plot_selected()
    assert p.seen and [c.name for c in p.selection[2]] == ["A", "B"]


def test_line_series_color_by_reaches_the_series_style(qapp):
    x = np.arange(6.0)
    sheet = Sheet("S", [Column("A", x, role="X"), Column("B", x * 2), Column("L", np.array(["a", "b"] * 3), role="Label"),
                        Column("E", x + 20, role="Z")])
    book = Book("Data", [sheet])
    p = PlotPicker((book, sheet, sheet.columns[:3]), lambda t: True)
    p._hovered(BY_ID["Line_Series"])
    assert not option(p, "Color by").isEnabled()
    chip(p, "E · Z").toggled.emit(True)
    assert option(p, "Color by").isEnabled()
    cols = p.selection[2]
    assert "color_by" not in plot_settings(book, sheet, cols, "line_series")["series"][0]["style"]
    option(p, "Color by").setCurrentIndex(1)
    style = plot_settings(book, sheet, p.selection[2], "line_series")["series"][0]["style"]
    assert style["color_by"] == sheet.columns[3].id


def test_last_y_that_is_on_cannot_be_turned_off(qapp):
    x = np.arange(6.0)
    sheet = Sheet("S", [Column("A", x, role="X"), Column("B", x * 2), Column("C", x * 3)])
    p = PlotPicker((Book("Data", [sheet]), sheet, list(sheet.columns)), lambda t: True)
    assert chip(p, "B · Y")._toggleable and chip(p, "C · Y")._toggleable
    chip(p, "C · Y").toggled.emit(False)
    assert [c.name for c in p.selection[2]] == ["A", "B"]
    assert not chip(p, "B · Y")._toggleable
    assert chip(p, "C · Y")._toggleable and not chip(p, "C · Y").isOn()
    chip(p, "C · Y").toggled.emit(True)
    assert chip(p, "B · Y")._toggleable and chip(p, "C · Y")._toggleable


def test_many_chips_scroll_and_do_not_widen_the_dialog(qapp):
    x = np.arange(6.0)
    columns = [Column("A", x, role="X")] + [Column(f"Col{i}", x * i) for i in range(1, 15)]
    sheet = Sheet("S", columns)
    p = PlotPicker((Book("Data", [sheet]), sheet, list(columns)), lambda t: True)
    p.show()
    QApplication.processEvents()
    width = p.width()
    assert len(p.chip_bar.findChildren(ChipToggle)) == 15
    p.set_selection((p._full[0], sheet, columns[:3]))
    QApplication.processEvents()
    few = p.width()
    p.set_selection((p._full[0], sheet, list(columns)))
    # The scroll area resizes its page on a later pass of the event loop.
    for _ in range(3):
        QApplication.processEvents()
    assert p.width() == width == few
    bar = p.chip_scroll.horizontalScrollBar()
    assert bar.maximum() > 0 and p.chip_scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
    assert p.chip_scroll.width() < p.chip_bar.width()
    p.close()
