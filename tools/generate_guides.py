"""Generate real offscreen XYplane screenshots for the DOE and Reliability walkthrough guides."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
from PySide6.QtWidgets import QApplication

from xyplane.app import build_window
from xyplane.model import Book, Column, Folder, Project, Sheet
from xyplane.ui import analysis, theme
from xyplane.ui.analysis_core import find_sheet, refresh_book_editors
from xyplane.ui.analysis_ops import OPS

OUT_DIR = ROOT / "docs" / "img" / "guides"


def _snap(app, window, filename):
    app.processEvents()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / filename
    ok = window.grab().save(str(path), "PNG")
    if not ok or not path.exists() or path.stat().st_size == 0:
        raise RuntimeError(f"Failed to capture {path}")
    return path


def _select_combo_by_id(combo, col_id):
    for i in range(combo.count()):
        if combo.itemData(i) == col_id:
            combo.setCurrentIndex(i)
            return


def generate_doe(app):
    w = build_window()
    w.resize(1200, 740)
    w.show()
    app.processEvents()
    try:
        # Step 1: Configure Full Factorial design in the Analysis panel.
        analysis.run_command(w, OPS["doe.full"])
        panel = w.analysis_panel
        panel.fields["factors"][1].setValue(3)
        panel.fields["names"][1].setText("Temp, Press, Time")
        panel.fields["levels"][1].setText("120/160, 2/5, 10/30")
        w.expand_analysis(True)
        _snap(app, w, "doe-step1.png")

        # Step 2: Apply to generate the design Book and enter measured responses.
        out = panel.apply()
        design_book, design_sheet = find_sheet(w.project, out.sheet.id)
        resp_col = next(c for c in design_sheet.columns if c.name == "Response")
        resp_col.values = np.array([42.1, 56.4, 48.2, 63.8, 44.5, 59.1, 50.6, 67.2], dtype=float)
        refresh_book_editors(w, design_book)
        ed = w.open_item(design_book)
        if hasattr(ed, "model"):
            ed.model.layoutChanged.emit()
        _snap(app, w, "doe-step2.png")

        # Step 3: Run Factorial Analysis to inspect Effects, ANOVA, and R-Square.
        source = analysis.sheet_source(design_book, design_sheet)
        fact_out = analysis.execute(w, "doe.factorial", source, inputs={"y": resp_col})
        w.open_item(design_book)
        if fact_out.sheet in design_book.sheets:
            ed = w.open_item(design_book)
            if hasattr(ed, "sheet_index"):
                ed.sheet_index = design_book.sheets.index(fact_out.sheet)
                refresh_book_editors(w, design_book)
        _snap(app, w, "doe-step3.png")

        # Step 4: Plot Effects Pareto to visualize significant factors and interactions.
        pareto_out = analysis.execute(w, "doe.pareto", source, inputs={"y": resp_col})
        if pareto_out.plot is not None:
            w.open_item(pareto_out.plot)
        _snap(app, w, "doe-step4.png")
    finally:
        w.setWindowModified(False)
        w.close()


def generate_reliability(app):
    hours = Column(
        "Hours",
        [210.0, 340.0, 420.0, 485.0, 510.0, 560.0, 620.0, 690.0, 740.0, 810.0, 890.0, 960.0, 1050.0, 1180.0, 1320.0],
        role="X",
        unit="h",
    )
    censored = Column(
        "Censored",
        [0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0],
        role="Y",
    )
    book = Book("Bearing Life", [Sheet("Sheet1", [hours, censored])])
    project = Project(Folder("Project", [Folder("Project1", [book])]))

    w = build_window(project)
    w.resize(1200, 740)
    w.show()
    app.processEvents()
    try:
        # Step 1: Open the Bearing Life sheet with failure times and censoring flags.
        w.open_item(book)
        _snap(app, w, "rel-step1.png")

        # Step 2: Open Weibull Analysis and bind Time + Censor columns.
        analysis.run_command(w, OPS["rel.weibull"])
        panel = w.analysis_panel
        if "t" in panel.inputs:
            _select_combo_by_id(panel.inputs["t"], hours.id)
        if "c" in panel.inputs:
            _select_combo_by_id(panel.inputs["c"], censored.id)
        w.expand_analysis(True)
        _snap(app, w, "rel-step2.png")

        # Step 3: Apply Weibull Analysis to generate Beta, Eta, B10 life, and CI tables.
        weib_out = panel.apply()
        w.open_item(book)
        if weib_out.sheet in book.sheets:
            ed = w.open_item(book)
            if hasattr(ed, "sheet_index"):
                ed.sheet_index = book.sheets.index(weib_out.sheet)
                refresh_book_editors(w, book)
        _snap(app, w, "rel-step3.png")

        # Step 4: Generate Weibull Probability Plot with 95% confidence bounds.
        source = analysis.sheet_source(book, book.sheets[0])
        prob_out = analysis.execute(w, "rel.probplot", source, inputs={"t": hours, "c": censored})
        if prob_out.plot is not None:
            w.open_item(prob_out.plot)
        _snap(app, w, "rel-step4.png")
    finally:
        w.setWindowModified(False)
        w.close()


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    theme.apply(app)
    generate_doe(app)
    generate_reliability(app)
    print("Generated 8 guide screenshots in", OUT_DIR)


if __name__ == "__main__":
    main()
