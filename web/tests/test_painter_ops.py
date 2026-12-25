"""What QPainter records for small drawing sequences."""

import json

import conftest  # noqa: F401
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen


def paint(draw, size=(40, 30)):
    image = QImage(size[0], size[1], QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    draw(p)
    p.end()
    ops = image._ops
    json.dumps(ops)
    return ops


def names(ops):
    return [op[0] for op in ops]


def test_image_starts_with_its_fill():
    assert paint(lambda p: None)[0] == ["fill", "#ffffff"]


def test_state_is_emitted_only_when_a_drawing_op_needs_it():
    def draw(p):
        p.setPen(QPen(QColor("#ff0000"), 2))
        p.setBrush(QColor("#00ff00"))
        p.drawRect(QRectF(1, 2, 3, 4))
        p.drawRect(QRectF(5, 6, 7, 8))

    ops = paint(draw)
    assert names(ops).count("p") == 1 and names(ops).count("b") == 1
    assert ["R", 1, 2, 3, 4] in ops and ["R", 5, 6, 7, 8] in ops


def test_unused_save_restore_pairs_leave_no_ops():
    def draw(p):
        p.save()
        p.setPen(QColor("#0000ff"))
        p.restore()
        p.drawLine(QPointF(0, 0), QPointF(5, 5))

    assert "s" not in names(paint(draw))


def test_save_restore_around_a_drawing_op_is_balanced():
    def draw(p):
        p.save()
        p.translate(5, 5)
        p.drawLine(QPointF(0, 0), QPointF(5, 5))
        p.save()
        p.setOpacity(0.5)
        p.drawLine(QPointF(0, 0), QPointF(5, 5))
        p.restore()
        p.restore()
        p.drawLine(QPointF(0, 0), QPointF(1, 1))

    ops = paint(draw)
    assert names(ops).count("s") == names(ops).count("r") == 2
    assert ["T", 1, 0, 0, 1, 5, 5] in ops
    # The line after the restores is drawn with the state of before the saves again.
    assert ops[-2:] == [["r"], ["L", 0, 0, 1, 1]] or ops[-3:] == [["r"], ["r"], ["L", 0, 0, 1, 1]]


def test_clips_replace_and_intersect():
    def draw(p):
        p.setClipRect(QRectF(0, 0, 20, 20))
        p.setClipRect(QRectF(10, 10, 20, 20), Qt.IntersectClip)
        p.drawLine(QPointF(0, 0), QPointF(5, 5))
        p.setClipping(False)
        p.drawLine(QPointF(0, 0), QPointF(5, 5))

    ops = paint(draw)
    clips = [op for op in ops if op[0] == "cr"]
    assert clips[0][1] == 0 and clips[1][1] == 1
    assert "cn" in names(ops)


def test_text_is_a_baseline_op_with_a_font():
    def draw(p):
        font = QFont("Arial")
        font.setPixelSize(14)
        font.setUnderline(True)
        p.setFont(font)
        p.setPen(QColor("#000000"))
        p.drawText(QPointF(3, 20), "Hello")

    ops = paint(draw)
    font_op = next(op for op in ops if op[0] == "f")
    assert "14px" in font_op[1] and font_op[2] & 1
    assert ["t", 3, 20, "Hello"] in ops


def test_paths_are_flat_number_lists():
    def draw(p):
        path = QPainterPath()
        path.moveTo(1, 2)
        path.lineTo(3, 4)
        path.cubicTo(5, 6, 7, 8, 9, 10)
        path.closeSubpath()
        p.setBrush(QBrush(QColor("#808080")))
        p.drawPath(path)

    op = next(op for op in paint(draw) if op[0] == "P")
    assert op[1] == [0, 1, 2, 1, 3, 4, 2, 5, 6, 7, 8, 9, 10, 1, 1, 2, 3]


def test_a_second_painter_on_the_same_image_resets_the_state():
    image = QImage(10, 10, QImage.Format_ARGB32)
    for _ in range(2):
        p = QPainter(image)
        p.setPen(QColor("#ff0000"))
        p.drawLine(QPointF(0, 0), QPointF(5, 5))
        p.end()
    assert "z" in names(image._ops)


def test_a_smoothly_scaled_picture_carries_its_smooth_look():
    picture = QImage(40, 30, QImage.Format_ARGB32)
    picture.fill(0xFFFFFFFF)
    plain = picture.scaled(20, 15, Qt.KeepAspectRatio)
    assert names(plain._ops) == ["fill", "N"]
    smooth = picture.scaled(20, 15, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    assert names(smooth._ops) == ["fill", "a", "N"]
    assert smooth._ops[1] == ["a", 0, 1]
    assert (smooth.width(), smooth.height()) == (20, 15)
