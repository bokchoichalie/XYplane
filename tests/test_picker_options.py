import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel

from xyplane.model import Book, Column, Sheet
from xyplane.plot import layout as plot_layout
from xyplane.ui import picker as picker_mod
from xyplane.ui.kit import KitButton, SegmentedButton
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


# Double Y, Multiple Y Axes and the panels: one sheet, X and Y per axis or panel, under the preview

def slot_picker(qapp, type_id="Double_Y"):
    x = np.arange(6.0)
    s1 = Sheet("S1", [Column("T", x, role="X"), Column("A", x * 2), Column("B", 10 - x), Column("C", x ** 2)])
    s2 = Sheet("Run2", [Column("T2", x / 2, role="X"), Column("P", 50 + x)])
    b1, b2 = Book("One", [s1]), Book("Two", [s2])
    p = PlotPicker((b1, s1, list(s1.columns[:3])), lambda t: True, sheets=[(b1, s1), (b2, s2)])
    p._hovered(BY_ID[type_id])
    return p, (b1, s1), (b2, s2)


def test_double_y_starts_from_the_chips_with_the_same_x(qapp):
    p, (b1, s1), _ = slot_picker(qapp)
    assert p.axes_scroll.isVisibleTo(p) and not p.mapping_box.isVisibleTo(p)
    left, right = p.slot_choices()
    assert [c.name for c in left[2:]] == ["T", "A"] and [c.name for c in right[2:]] == ["T", "B"]
    settings = plot_settings(*p.selection, "double-y")
    assert [(s["y"], s["x"], s["layer"]) for s in settings["series"]] == [("A", "T", 0), ("B", "T", 1)]
    assert settings["layout"] == {"kind": "double-y"}


def test_double_y_right_axis_from_another_book_with_its_own_x(qapp):
    p, (b1, s1), (b2, s2) = slot_picker(qapp)
    p._set_slot(1, "same", False)
    p._set_slot(1, "sheet", (b2, s2))
    settings = plot_settings(*p.selection, "double-y")
    right = settings["series"][1]
    assert (right["book"], right["sheet"], right["x"], right["y"], right["layer"]) == ("Two", "Run2", "T2", "P", 1)
    assert right["x_id"] == s2.columns[0].id
    p._set_slot(0, "x", None)
    assert "x_id" not in plot_settings(*p.selection, "double-y")["series"][0]
    # Turning Same back on puts the right axis on the left sheet and X: its Y from the other sheet no longer fits.
    p._set_slot(1, "same", True)
    assert p.slot_choices() is None and p.selection is None and not p.plot_button.isEnabled()
    p._set_slot(1, "y", s1.columns[3])
    right = p.slot_choices()[1]
    assert right[1] is s1 and right[2] is None and right[3].name == "C" and p.plot_button.isEnabled()


def test_double_y_without_a_selection_uses_the_first_sheet(qapp):
    x = np.arange(4.0)
    s = Sheet("S", [Column("T", x, role="X"), Column("A", x), Column("B", -x)])
    p = PlotPicker(None, lambda t: True, sheets=[(Book("B", [s]), s)])
    assert picker_mod.unavailable_reason(BY_ID["Double_Y"], []) != ""
    assert p._reason(BY_ID["Double_Y"]) == ""
    p._hovered(BY_ID["Double_Y"])
    assert [s["y"] for s in plot_settings(*p.selection, "double-y")["series"]] == ["A", "B"]


def test_multiple_y_axes_add_an_axis_from_another_sheet(qapp):
    p, (b1, s1), (b2, s2) = slot_picker(qapp, "Multiple_Y_Axes")
    # Two Y columns are on, but the layout needs three axes, so the third takes the next free Y.
    assert [s[3].name for s in p.slot_choices()] == ["A", "B", "C"]
    p._set_slot(0, "add", None)
    # The sheet has no Y column left for a fourth axis until it takes another sheet.
    assert p.slot_choices() is None and not p.plot_button.isEnabled()
    p._set_slot(3, "same", False)
    p._set_slot(3, "sheet", (b2, s2))
    settings = plot_settings(*p.selection, "multi-y")
    assert [(s["sheet"], s["x"], s["y"], s["layer"]) for s in settings["series"]] == [
        ("S1", "T", "A", 0), ("S1", "T", "B", 1), ("S1", "T", "C", 2), ("Run2", "T2", "P", 3)]
    assert len(settings["layers"]) == 4 and settings["layers"][3]["y_tick_dir"] == "out"
    assert settings["page"]["width_mm"] > 0
    p._set_slot(3, "remove", None)
    assert len(plot_settings(*p.selection, "multi-y")["series"]) == 3


@pytest.mark.parametrize("type_id, kind", [("Panels", "panels"), ("Stacked_Panels", "stacked-panels")])
def test_panels_take_each_panel_from_its_own_sheet(qapp, type_id, kind):
    p, (b1, s1), (b2, s2) = slot_picker(qapp, type_id)
    assert [s[3].name for s in p.slot_choices()] == ["A", "B"]
    p._set_slot(1, "same", False)
    p._set_slot(1, "sheet", (b2, s2))
    settings = plot_settings(*p.selection, kind)
    assert [(s["book"], s["x"], s["y"], s["layer"]) for s in settings["series"]] == [
        ("One", "T", "A", 0), ("Two", "T2", "P", 1)]
    assert settings["layout"]["kind"] == kind and settings["legend"] == {"show": False}


def test_add_and_remove_stop_at_the_limits(qapp):
    p, _, _ = slot_picker(qapp, "Panels")
    buttons = {b.text(): b for b in p.axes_box.findChildren(KitButton) if b.isVisibleTo(p)}
    assert buttons["Add panel"].isEnabled() and not buttons["Remove panel"].isEnabled()
    p, _, _ = slot_picker(qapp, "Double_Y")
    assert not [b for b in p.axes_box.findChildren(KitButton) if b.isVisibleTo(p)]

@pytest.mark.parametrize("type_id, kind", [("Offset_Lines", "offset-lines"), ("Waterfall", "waterfall")])
def test_offset_kinds_take_each_curve_from_its_own_sheet_on_one_layer(qapp, type_id, kind):
    p, (b1, s1), (b2, s2) = slot_picker(qapp, type_id)
    assert [s[3].name for s in p.slot_choices()] == ["A", "B"]
    p._set_slot(1, "same", False)
    p._set_slot(1, "sheet", (b2, s2))
    settings = plot_settings(*p.selection, kind)
    assert [(s["book"], s["x"], s["y"]) for s in settings["series"]] == [("One", "T", "A"), ("Two", "T2", "P")]
    assert all("layer" not in s for s in settings["series"]) and len(settings["layers"]) == 1
    assert settings["layout"]["kind"] == kind
    titles = [w.text() for w in p.axes_box.findChildren(QLabel) if w.objectName() == "PickerGroup" and w.isVisibleTo(p)]
    assert titles == ["Curve 1", "Curve 2"]


def test_offset_kinds_have_no_curve_limit(qapp):
    p, _, _ = slot_picker(qapp, "Offset_Lines")
    for _ in range(plot_layout.MAX_LAYERS):
        p._set_slot(0, "add", None)
    assert len(p._axes["slots"]) == plot_layout.MAX_LAYERS + 2
    add = next(b for b in p.axes_box.findChildren(KitButton) if b.text() == "Add curve" and b.isVisibleTo(p))
    assert add.isEnabled()
