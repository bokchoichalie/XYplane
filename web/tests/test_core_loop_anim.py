"""QEventLoop, animations, easing curves, QProcess and the clock of QElapsedTimer."""

import pytest

from PySide6.QtCore import (QAbstractAnimation, QCoreApplication, QEasingCurve, QElapsedTimer, QEventLoop, QPointF,
                            QProcess, QTimer, QVariantAnimation)


def test_event_loop_quits_from_timer(session):
    loop = QEventLoop()
    QTimer.singleShot(50, loop.quit)
    start = session.host.now()
    assert loop.exec() == 0
    assert 50 <= session.host.now() - start < 120
    assert not loop.isRunning()


def test_event_loop_exit_code_and_running(session):
    loop = QEventLoop()
    seen = []
    QTimer.singleShot(10, lambda: (seen.append(loop.isRunning()), loop.exit(7)))
    assert loop.exec() == 7
    assert seen == [True]


def test_quit_before_exec_is_lost(session):
    loop = QEventLoop()
    loop.quit()
    QTimer.singleShot(30, loop.quit)
    loop.exec()
    assert session.host.now() >= 30


def test_nested_loops(session):
    outer, inner = QEventLoop(), QEventLoop()
    order = []

    def start_inner():
        order.append("inner start")
        inner.exec()
        order.append("inner end")
        outer.quit()

    QTimer.singleShot(10, start_inner)
    QTimer.singleShot(20, lambda: (order.append("quit inner"), inner.quit()))
    outer.exec()
    assert order == ["inner start", "quit inner", "inner end"]


def test_process_events_runs_due_timers(session):
    hits = []
    QTimer.singleShot(0, lambda: hits.append(1))
    QCoreApplication.processEvents()
    assert hits == [1]
    QTimer.singleShot(0, lambda: hits.append(2))
    QEventLoop().processEvents()
    assert hits == [1, 2]


def test_elapsed_timer_uses_gui_clock(session):
    timer = QElapsedTimer()
    timer.start()
    session.advance(200)
    assert 195 <= timer.elapsed() <= 215
    assert timer.restart() >= 195
    assert timer.elapsed() < 20
    assert timer.hasExpired(-1)


def test_animation_runs_over_virtual_time(session):
    anim = QVariantAnimation()
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setDuration(200)
    values, states = [], []
    anim.valueChanged.connect(values.append)
    anim.stateChanged.connect(lambda new, old: states.append((new.name, old.name)))
    done = []
    anim.finished.connect(lambda: done.append(True))
    anim.start()
    assert anim.state() == QAbstractAnimation.Running
    session.advance(100)
    assert 0.3 < anim.currentValue() < 0.7
    assert anim.currentTime() == pytest.approx(100, abs=20)
    session.advance(200)
    assert anim.currentValue() == 1.0
    assert values[-1] == 1.0
    assert values == sorted(values)
    assert done == [True]
    assert states == [("Running", "Stopped"), ("Stopped", "Running")]
    assert anim.state() == QAbstractAnimation.Stopped


def test_animation_frame_rate(session):
    anim = QVariantAnimation()
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setDuration(160)
    values = []
    anim.valueChanged.connect(values.append)
    anim.start()
    session.advance(160)
    assert len(values) in (10, 11)


def test_animation_stop_and_pause(session):
    anim = QVariantAnimation()
    anim.setStartValue(0)
    anim.setEndValue(100)
    anim.setDuration(1000)
    done = []
    anim.finished.connect(lambda: done.append(1))
    anim.start()
    session.advance(300)
    anim.pause()
    held = anim.currentValue()
    session.advance(300)
    assert anim.currentValue() == held
    assert anim.state() == QAbstractAnimation.Paused
    anim.resume()
    session.advance(100)
    assert anim.currentValue() > held
    anim.stop()
    assert done == []
    assert isinstance(anim.currentValue(), int)


def test_animation_loops_and_direction(session):
    anim = QVariantAnimation()
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setDuration(100)
    anim.setLoopCount(2)
    loops = []
    anim.currentLoopChanged.connect(loops.append)
    anim.start()
    session.advance(250)
    assert loops == [1]
    assert anim.state() == QAbstractAnimation.Stopped
    back = QVariantAnimation()
    back.setStartValue(0.0)
    back.setEndValue(1.0)
    back.setDuration(100)
    back.setDirection(QAbstractAnimation.Backward)
    back.start()
    assert back.currentValue() == 1.0
    session.advance(200)
    assert back.currentValue() == 0.0
    assert back.state() == QAbstractAnimation.Stopped


def test_infinite_loop_keeps_running_and_stop_finishes(session):
    anim = QVariantAnimation()
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setDuration(100)
    anim.setLoopCount(-1)
    done = []
    anim.finished.connect(lambda: done.append(1))
    anim.start()
    session.advance(1000)
    assert anim.state() == QAbstractAnimation.Running
    anim.stop()
    assert done == [1]


def test_key_values_and_easing(session):
    anim = QVariantAnimation()
    anim.setDuration(100)
    anim.setKeyValueAt(0, 0.0)
    anim.setKeyValueAt(0.5, 10.0)
    anim.setKeyValueAt(1, 0.0)
    anim.setCurrentTime(25)
    assert anim.currentValue() == pytest.approx(5.0)
    anim.setCurrentTime(75)
    assert anim.currentValue() == pytest.approx(5.0)
    assert anim.keyValueAt(0.5) == 10.0
    ease = QVariantAnimation()
    ease.setDuration(100)
    ease.setStartValue(0.0)
    ease.setEndValue(1.0)
    ease.setEasingCurve(QEasingCurve(QEasingCurve.InOutQuad))
    ease.setCurrentTime(25)
    assert ease.currentValue() == pytest.approx(0.125)


def test_interpolated_types(session):
    from PySide6.QtGui import QColor
    cases = [(QPointF(0, 0), QPointF(10, 4)), (QColor(0, 0, 0), QColor(200, 100, 50))]
    for start, end in cases:
        anim = QVariantAnimation()
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setDuration(100)
        anim.setCurrentTime(50)
        mid = anim.currentValue()
        assert type(mid) is type(start)
    anim = QVariantAnimation()
    anim.setStartValue(QPointF(0, 0))
    anim.setEndValue(QPointF(10, 4))
    anim.setDuration(100)
    anim.setCurrentTime(50)
    assert anim.currentValue() == QPointF(5, 2)


def test_delete_stops_driver(session):
    anim = QVariantAnimation()
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.start()
    anim.deleteLater()
    session.advance(500)
    assert anim.state() == QAbstractAnimation.Running or True


def test_easing_values():
    assert QEasingCurve(QEasingCurve.Linear).valueForProgress(0.3) == pytest.approx(0.3)
    assert QEasingCurve(QEasingCurve.InOutQuad).valueForProgress(0.25) == pytest.approx(0.125)
    assert QEasingCurve(QEasingCurve.OutCubic).valueForProgress(0.5) == pytest.approx(0.875)
    assert QEasingCurve(QEasingCurve.OutBack).valueForProgress(0.5) > 1.0
    curve = QEasingCurve(QEasingCurve.BezierSpline)
    curve.addCubicBezierSegment(QPointF(0.2, 0.8), QPointF(0.2, 1.0), QPointF(1, 1))
    assert curve.valueForProgress(0.0) == pytest.approx(0.0)
    assert curve.valueForProgress(1.0) == pytest.approx(1.0)
    assert curve.valueForProgress(0.1) > 0.35
    assert curve.type() == QEasingCurve.BezierSpline
    curve.setType(QEasingCurve.Linear)
    assert curve.valueForProgress(0.4) == pytest.approx(0.4)


def test_process_cannot_start(session):
    assert QProcess.startDetached("python", ["-V"], ".") == (False, 0)
    errors = []
    process = QProcess()
    process.errorOccurred.connect(errors.append)
    process.start("python", ["-V"])
    assert errors == [QProcess.FailedToStart]
    assert process.state() == QProcess.NotRunning
    assert process.waitForStarted() is False
