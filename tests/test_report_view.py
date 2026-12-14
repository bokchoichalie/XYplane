import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from xyplane.model import Book, Column, Folder, Project, Sheet
from xyplane.ui import analysis, graph, sheet, theme
from xyplane.ui.mainwindow import MainWindow
from xyplane.ui.report import cell_text, report_blocks, report_html

X = np.arange(1.0, 11.0)
Y = 3.0 * X + 2.0 + np.array([0.1, -0.2, 0.15, -0.05, 0.2, -0.1, 0.05, -0.15, 0.1, -0.05])
Y2 = np.array([4.1, 5.0, 6.2, 7.9, 8.1, 9.7, 11.2, 12.0, 12.8, 14.5])


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture
def window(qapp):
    book = Book("Book1", [Sheet("Sheet1", [Column("A", X, role="X"), Column("B", Y), Column("C", Y2)])])
    w = MainWindow(Project(Folder("Project", [Folder("Folder 1", [book])])))
    sheet.install(w)
    graph.install(w)
    analysis.install(w)
    w.show()
    w.book = book
    yield w
    w.setWindowModified(False)
    w.close()


def run(window, op_id, *names):
    sh = window.book.sheets[0]
    return analysis.execute(window, op_id, analysis.sheet_source(window.book, sh, [c for c in sh.columns
                                                                                   if c.name in names]))


def names(blocks):
    return [[c.name for c in block] for block in blocks]


def test_linear_fit_splits_into_parameters_statistics_and_anova(window):
    out = run(window, "fit.linear", "A", "B")
    blocks = names(report_blocks(out.sheet.columns))
    assert blocks[0] == ["Parameter", "Value", "Standard Error", "t-Value", "Prob>|t|", "Lower CL", "Upper CL"]
    assert blocks[1] == ["Statistic", "Result"]
    assert blocks[2][0] == "Source"
    assert len(blocks) == 3


def test_text_column_at_the_end_of_a_table_stays_in_it(window):
    out = run(window, "stats.t1", "B")
    blocks = names(report_blocks(out.sheet.columns))
    assert blocks == [["Sample", "N", "Mean", "SD", "SEM"],
                      ["Test", "t Value", "DF", "p-value", "Difference", "Lower CI", "Upper CI", "Reject H0"]]


def test_anova_tables_and_pair_comparisons_are_apart(window):
    out = run(window, "stats.anova1", "B", "C")
    blocks = names(report_blocks(out.sheet.columns))
    assert [b[0] for b in blocks][:4] == ["Source", "Group", "Statistic", "Tukey Pair"]
    assert blocks[3][-1] == "Tukey Significant"


def test_tables_the_analysis_names_are_kept_on_the_sheet(window):
    sh = window.book.sheets[0]
    sh.columns.append(Column("D", np.array([2.0, 1.0, 4.0, 3.0, 6.0, 5.0, 8.0, 7.0, 10.0, 9.0])))
    out = run(window, "stats.corrmatrix", "B", "C", "D")
    starts = set(out.sheet.origin["tables"])
    blocks = names(report_blocks(out.sheet.columns, starts))
    assert blocks[0] == ["Variable", "B", "C", "D"]
    assert blocks[1][:2] == ["Pair X", "Pair Y"]
    assert len(blocks) == 2


def test_multiple_regression_keeps_root_mse_in_the_statistics(window):
    sh = window.book.sheets[0]
    out = analysis.execute(window, "fit.multi", analysis.sheet_source(window.book, sh, sh.columns),
                           {"y": sh.columns[1], "xs": [sh.columns[0], sh.columns[2]]})
    assert "Statistic2" not in [c.name for c in out.sheet.columns]
    stat = next(c for c in out.sheet.columns if c.name == "Statistic")
    assert "Root MSE" in list(stat.values)


def test_report_text_rounds_numbers_and_marks_missing_values():
    col = Column("V", np.array([0.123456789, np.nan, 20.0]))
    assert [cell_text(col, v) for v in col.values] == ["0.123457", "--", "20"]
    col.decimals = 2
    assert cell_text(col, col.values[0]) == "0.12"


def test_report_page_shows_the_note_and_the_values(window):
    out = run(window, "fit.linear", "A", "B")
    html = report_html(out.sheet)
    assert "Linear fit of B" in html
    assert "R-Square (COD)" in html and "Intercept" in html


def test_result_sheet_opens_as_report_and_switches_to_data(window):
    editor = window.open_item(window.book)
    out = run(window, "fit.linear", "A", "B")
    assert editor.sheet is out.sheet
    assert editor.report.isVisibleTo(editor) and not editor.view.isVisibleTo(editor)
    assert "R-Square (COD)" in editor.report.toPlainText()
    editor.view_mode.setCurrentText("Data")
    assert editor.view.isVisibleTo(editor) and not editor.report.isVisibleTo(editor)
    editor.tabs.setCurrentIndex(0)
    assert editor.view.isVisibleTo(editor) and not editor.report.isVisibleTo(editor)
    editor.tabs.setCurrentIndex(1)
    assert editor.view_mode.currentText() == "Data"
    assert editor.view.isVisibleTo(editor) and not editor.report.isVisibleTo(editor)
