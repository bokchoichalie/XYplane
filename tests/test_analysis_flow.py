"""Every analysis, from its sample data through the Analyze dialog to Apply, as a user does it."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import logging

import pytest
from PySide6.QtCore import QtMsgType, qInstallMessageHandler
from PySide6.QtWidgets import QApplication

import livewidgets
from xyplane.model import Graph
from xyplane.ui import analysis,analysis_samples, graph, sheet, theme
from xyplane.ui.analysis_panel import _step, set_widget_value
from xyplane.ui.mainwindow import MainWindow, iter_nodes


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


# The offscreen platform plugin says these about features it lacks; they say nothing about the analysis.
_PLATFORM_NOISE = ("This plugin does not support", "QEventDispatcherWin32Private::registerTimer")


@pytest.fixture
def qt_messages():
    seen = []

    def handler(kind, context, message):
        if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg) \
                and not message.startswith(_PLATFORM_NOISE):
            seen.append(message)

    previous = qInstallMessageHandler(handler)
    yield seen
    qInstallMessageHandler(previous)


def test_plot_menu_entries_all_have_an_icon(qapp):
    from xyplane.model import Folder, Project
    window = MainWindow(Project(Folder("Project", [])))
    graph.install(window)
    try:
        for submenu in (a.menu() for a in window.menu("Plot").actions() if a.menu() is not None):
            for action in submenu.actions():
                if action.text() != "Nothing plotted yet":
                    assert not action.icon().isNull(), action.text()
    finally:
        window.setWindowModified(False)
        window.close()


def _fill_inputs(panel, sample):
    for key, widget in panel.inputs.items():
        value = sample.chosen.get(key)
        if isinstance(value, list):
            ids = {c.id for c in value}
            for i in range(widget.count()):
                from PySide6.QtCore import Qt
                widget.item(i).setCheckState(Qt.Checked if widget.item(i).data(Qt.UserRole) in ids else Qt.Unchecked)
        elif value is not None:
            widget.setCurrentIndex(max(0, widget.findData(value.id)))


def _fill_params(panel, params):
    for key, value in params.items():
        field, widget = panel.fields[key]
        set_widget_value(field, widget, value)
    panel._on_edit()


# Analyses that make a design have no result to adjust in the panel; the others listed have no enabled number field.
_MAKE_OPS = {"doe.full", "doe.frac", "doe.taguchi", "doe.ccd", "doe.bbd"}
_NO_NUMBER_FIELD = {
    "calc.integrate", "calc.polygon", "curve.column_math", "curve.math", "curve.merge", "curve.subtract_line",
    "curve.trace", "doe.desirability", "doe.inter", "doe.main", "doe.rsm", "doe.taguchi_an", "fit.global",
    "fit.multi", "materials.tensile", "materials.toughness", "rel.staircase", "signal.envelope", "signal.fft",
    "signal.fft_filter", "stats.corr", "stats.corrmatrix", "stats.describe", "stats.discfreq", "stats.dist",
    "stats.lda", "stats.qtest", "stats.row_stats",
}
_PANEL_ON_RESULT_GRAPH = {
    "doe.inter", "doe.main", "doe.pareto", "doe.surface", "rel.basquin", "rel.growth", "rel.probplot", "rel.rhplot",
    "stats.corrmatrix", "stats.hcluster", "stats.pca",
}


def _tables_of(project):
    return [n for n in iter_nodes(project.root) if hasattr(n, "sheets")]


@pytest.mark.parametrize("op_id", sorted(analysis.OPS))
def test_analysis_runs_from_dialog_to_apply(qapp, qt_messages, caplog, op_id):
    op = analysis.OPS[op_id]
    sample = analysis_samples.build(op)
    if sample is None:
        from xyplane.model import Book, Column, Folder, Project, Sheet
        import numpy as np
        book = Book("Book1", [Sheet("Sheet1", [Column("A", np.arange(3.0), role="X")])])
        project = Project(Folder("Project", [book]))
        params = analysis_samples.make_params(op)
        chosen = {}
    else:
        project, book, params, chosen = sample.project, sample.book, sample.params, sample.chosen
    window = MainWindow(project)
    sheet.install(window)
    graph.install(window)
    analysis.install(window)
    window.show()
    try:
        window.book = book
        window.sheet = book.sheets[0]
        window.open_item(book)
        books_before = len(_tables_of(project))
        sheets_before = sum(len(b.sheets) for b in _tables_of(project))
        columns_before = sum(len(s.columns) for b in _tables_of(project) for s in b.sheets)
        with caplog.at_level(logging.WARNING):
            picker = analysis.open_picker(window)
            picker.search.setText(op.title)
            picker.tiles[op_id].click()
            picker.start_button.click()
            QApplication.processEvents()
            work = picker.work
            assert work.panel is not None and work.op is op
            record_id, owner = work.record_id, work.owner
            if sample is not None:
                _fill_inputs(work.panel, sample)
            _fill_params(work.panel, params)
            labels = work.panel.chips.labels()
            for n in range(len(labels) - 1):
                work.next_button.click()
                assert work.panel.chips.current_label() == labels[n + 1]
            assert work.next_button.text() == "Apply"
            work.next_button.click()
            QApplication.processEvents()
        errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
        assert not errors, errors
        assert not qt_messages, qt_messages
        # A design record moves to the book it makes, so look in every owner.
        owner, rec = next(((o, r) for o in analysis._owners(project) for r in analysis.records(o)
                           if r.get("id") == record_id), (None, None))
        assert rec is not None and rec.get("applied") is not None, rec and rec.get("error")
        assert not picker.isVisible() and work.panel is None
        # The form carried the example's inputs and settings into the record.
        for key, value in chosen.items():
            want = [c.id for c in value] if isinstance(value, list) else getattr(value, "id", None)
            assert rec["applied"]["inputs"][key] == want, key
        for key, value in params.items():
            assert rec["applied"]["params"][key] == pytest.approx(value), key
        assert analysis.status_of(window.project, rec) == "Applied"
        if op.make is not None:
            assert len(_tables_of(project)) > books_before
        else:
            sheets_after = sum(len(b.sheets) for b in _tables_of(project))
            columns_after = sum(len(s.columns) for b in _tables_of(project) for s in b.sheets)
            assert sheets_after > sheets_before or columns_after > columns_before

        # Adjusting afterwards in the ANALYSIS panel.
        if op.make is not None:
            assert op_id in _MAKE_OPS
            return
        panel = window.analysis_panel
        # A result graph opens after Apply and the panel follows it; the graph shows the analysis that made it, so
        # it can be adjusted there at once.
        if op_id in _PANEL_ON_RESULT_GRAPH:
            assert isinstance(panel.view, Graph) and panel.view is not owner
        assert panel.current == record_id
        keys = [k for k, (f, w) in panel.fields.items() if f.kind in ("int", "float") and w.isEnabled()]
        assert (not keys) == (op_id in _NO_NUMBER_FIELD), keys
        if keys:
            # Some fields are tied to others (two factor numbers must differ), so take the first one whose change applies.
            errors = []
            for key in keys:
                f, w = panel.fields[key]
                old = w.value()
                with caplog.at_level(logging.WARNING):
                    set_widget_value(f, w, old + (1 if f.kind == "int" else _step(f)))
                    new = w.value()
                    panel._on_edit()
                    done = new != pytest.approx(old) and panel.apply() is not None
                    QApplication.processEvents()
                if done:
                    break
                errors.append((key, panel.error.text()))
                # A failed Apply may rebuild the form, so the widget in hand can be stale.
                f, w = panel.fields[key]
                set_widget_value(f, w, old)
                panel._on_edit()
            else:
                pytest.fail(f"no number field could be changed: {errors}")
            assert not [r for r in caplog.records if r.levelno >= logging.WARNING] and not qt_messages
            rec = analysis.find_record(owner, record_id)
            assert analysis.status_of(window.project, rec) == "Applied"
            assert rec["applied"]["params"][key] == pytest.approx(new), key
    finally:
        window.setWindowModified(False)
        window.close()


def test_readjusting_skips_only_the_listed_analyses():
    makes = {op_id for op_id, op in analysis.OPS.items() if op.make is not None}
    assert makes == _MAKE_OPS
    # An analysis without a number field to adjust must be named here, so a new one cannot slip by unchecked.
    assert not (_NO_NUMBER_FIELD | _PANEL_ON_RESULT_GRAPH) & makes
    assert (_NO_NUMBER_FIELD | _PANEL_ON_RESULT_GRAPH) <= set(analysis.OPS)
    assert len(makes) == 5 and len(_PANEL_ON_RESULT_GRAPH) == 11 and len(_NO_NUMBER_FIELD) == 28


def _panels(window):
    from PySide6.QtCore import QEvent
    from xyplane.ui.analysis_panel import AnalysisPanel
    QApplication.processEvents()
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    QApplication.processEvents()
    return [w for w in livewidgets.all_widgets() if isinstance(w, AnalysisPanel)]


@pytest.mark.parametrize("leave", ["cancel", "back", "close"])
def test_leaving_the_work_screen_leaves_no_panel_behind(qapp, leave):
    op = analysis.OPS["stats.describe"]
    sample = analysis_samples.build(op)
    window = MainWindow(sample.project)
    sheet.install(window)
    graph.install(window)
    analysis.install(window)
    window.show()
    try:
        window.book = sample.book
        window.sheet = sample.book.sheets[0]
        window.open_item(sample.book)
        base = len(_panels(window))
        counts = []
        for _ in range(6):
            picker = analysis.open_picker(window)
            picker.search.setText(op.title)
            picker.tiles[op.id].click()
            picker.start_button.click()
            QApplication.processEvents()
            work = picker.work
            assert work.panel is not None
            assert len(_panels(window)) == base + 1
            if leave == "cancel":
                work.cancel()
            elif leave == "back":
                work.back()
            else:
                picker.close()
            counts.append(len(_panels(window)))
        assert counts == [base] * 6, counts
        assert not [p for p in window.findChildren(type(window.analysis_panel)) if p is not window.analysis_panel
                    and p.parent() is not None and p.isVisible()]
    finally:
        window.setWindowModified(False)
        window.close()
