"""Dense curves are thinned before drawing without changing the pixels."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

import importlib

render = importlib.import_module("xyplane.plot.render")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def noisy(n=200_000, width=400.0):
    rng = np.random.default_rng(1)
    px = np.linspace(20.0, 20.0 + width, n)
    py = 150.0 + 60.0 * np.sin(px / 30.0) + rng.normal(0.0, 8.0, n)
    return px, py


def test_short_runs_keep_every_point():
    px, py = noisy(500)
    run = np.arange(500)
    assert np.array_equal(render._thin(px, py, run), run)


def test_thinning_keeps_the_ends_and_the_extremes_of_each_strip():
    px, py = noisy()
    run = np.arange(px.size)
    kept = render._thin(px, py, run)
    assert kept.size <= 4 * (np.ptp(px) / render.THIN_STRIP_PT + 1) < px.size / 5
    assert kept[0] == 0 and kept[-1] == px.size - 1 and np.all(np.diff(kept) > 0)
    strip = np.floor(px / render.THIN_STRIP_PT)
    for s in np.unique(strip)[::97]:
        members = run[strip == s]
        assert {members[0], members[-1], members[np.argmin(py[members])],
                members[np.argmax(py[members])]} <= set(kept.tolist())


def draw(px, py, idx, scale):
    img = QImage(int(460 * scale), int(320 * scale), QImage.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, False)
    p.scale(scale, scale)
    p.setPen(QPen(QColor("black"), 0))
    p.drawPolyline(QPolygonF([QPointF(px[j], py[j]) for j in idx]))
    p.end()
    return img


@pytest.mark.parametrize("scale", [1.0, 4.0])
def test_thinned_curve_draws_nearly_the_same_pixels(qapp, scale):
    px, py = noisy(60_000)
    run = np.arange(px.size)
    full, thin = draw(px, py, run, scale), draw(px, py, render._thin(px, py, run), scale)
    a = np.frombuffer(full.constBits(), np.uint8).reshape(full.height(), -1)
    b = np.frombuffer(thin.constBits(), np.uint8).reshape(thin.height(), -1)
    ink_a, ink_b = a < 128, b < 128
    assert (ink_a != ink_b).sum() <= 0.02 * ink_a.sum()
