"""Text widths against numbers taken from the real Qt (Segoe UI, 12 px)."""

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFont, QFontMetrics, QFontMetricsF


def metrics(bold=False):
    font = QFont("Segoe UI")
    font.setPixelSize(12)
    font.setBold(bold)
    return QFontMetrics(font)


def test_laid_out_width_adds_what_the_last_character_draws_past_its_advance(session):
    fm = metrics()
    assert fm.horizontalAdvance("Under") == 32
    assert fm.size(0, "Under").width() == 33
    assert fm.boundingRect(QRect(), 0, "Under").width() == 33
    assert fm.horizontalAdvance("Scatter") == 36
    assert fm.size(0, "Scatter").width() == 37


def test_text_without_overhang_keeps_its_advance(session):
    fm = metrics()
    for text in ("Plot", "Cancel", "Worksheet", "Line + Symbol"):
        assert fm.size(0, text).width() == fm.horizontalAdvance(text)


def test_bold_overhang_and_right_bearing(session):
    fm = metrics(bold=True)
    assert fm.horizontalAdvance("A") == 8
    assert fm.size(0, "A").width() == 9
    assert QFontMetricsF(fm.font()).rightBearing("A") < 0
    assert QFontMetricsF(fm.font()).rightBearing("l") == 0


def test_text_of_a_fractional_width_fits_the_place_sized_from_its_rounded_advance():
    from PySide6 import _paint
    before = _paint._MEASURER
    _paint.set_text_measurer(lambda css, text: (6.4 * len(text), 10.0, 3.0, 0.0))
    try:
        fm = metrics()
        width = fm.horizontalAdvance("Book 1")
        assert width == 38
        assert fm.elidedText("Book 1", Qt.ElideRight, width) == "Book 1"
        assert fm.elidedText("Book 1", Qt.ElideRight, width - 1) != "Book 1"
        wrapped = fm.boundingRect(QRect(0, 0, width, 100), int(Qt.TextWordWrap), "Book 1")
        assert wrapped.height() == fm.height()
    finally:
        _paint.set_text_measurer(before)


def test_line_spacing_of_the_real_font_follows_the_rounding_of_qt(session):
    # Segoe UI asks for no space between lines: the whole line is 1.33 of the size, rounded as one number.
    for px, height, spacing in ((10, 14, 13), (12, 16, 16), (17, 22, 23), (19, 26, 25)):
        font = QFont("Segoe UI")
        font.setPixelSize(px)
        fm = QFontMetrics(font)
        assert (fm.height(), fm.lineSpacing(), fm.leading()) == (height, spacing, spacing - height)
    font = QFont("Segoe UI")
    font.setPixelSize(10)
    two_lines = QFontMetrics(font).boundingRect(QRect(0, 0, 76, 1000), 0x1000, "Needs a Label column.")
    assert two_lines.height() == 27


def test_a_page_that_gives_whole_pixels_still_gets_the_leading_of_qt():
    from PySide6 import _paint
    before = _paint._MEASURER

    def page(css, text):
        px = float(css.split("px")[0].split()[-1])
        return [6.0 * len(text), int(1.0791 * px + 0.5), int(0.2510 * px + 0.5), 0.0]

    _paint.set_text_measurer(page)
    try:
        for px, leading in ((10, -1), (12, 0), (17, 1), (19, -1)):
            font = QFont("Segoe UI")
            font.setPixelSize(px)
            assert QFontMetrics(font).leading() == leading
        font = QFont("Gulim")
        font.setPixelSize(20)
        assert QFontMetrics(font).leading() == 3
    finally:
        _paint.set_text_measurer(before)


def test_cap_height_and_x_height_come_from_the_font_itself(session):
    for family, px, cap, x in (("Segoe UI", 12, 8, 6), ("Segoe UI", 14, 10, 7), ("Consolas", 12, 8, 6),
                                ("Consolas", 20, 13, 10)):
        font = QFont(family)
        font.setPixelSize(px)
        fm = QFontMetrics(font)
        assert (fm.capHeight(), fm.xHeight()) == (cap, x)


def test_a_page_gives_the_cap_height_as_the_ink_of_a_capital_letter():
    from PySide6 import _paint
    before = _paint._MEASURER

    def page(css, text):
        px = float(css.split("px")[0].split()[-1])
        ink = {"H": 0.7002, "x": 0.5}.get(text, 0.75) * px
        return [6.0 * len(text), int(1.0791 * px + 0.5), int(0.2510 * px + 0.5), 0.0, ink]

    _paint.set_text_measurer(page)
    try:
        for px, cap, x in ((10, 7, 5), (12, 8, 6), (13, 9, 7), (20, 14, 10)):
            font = QFont("Segoe UI")
            font.setPixelSize(px)
            assert (QFontMetrics(font).capHeight(), QFontMetrics(font).xHeight()) == (cap, x)
    finally:
        _paint.set_text_measurer(before)


def test_the_strike_out_line_sits_a_whole_third_of_the_ascent_up(session):
    for px, pos in ((10, 3), (12, 4), (13, 4), (16, 5), (20, 7)):
        font = QFont("Segoe UI")
        font.setPixelSize(px)
        assert QFontMetrics(font).strikeOutPos() == pos


def test_cut_text_drops_the_character_that_fills_the_room_exactly(session):
    font = QFont("Segoe UI")
    font.setPixelSize(11)
    fm = QFontMetrics(font)
    text = "3216 \u00d7 2462 px"
    assert fm.horizontalAdvance(text) == 76 and fm.horizontalAdvance("\u2026") == 8
    for width, shown in ((76, text), (75, "3216 \u00d7 2462 \u2026"), (73, "3216 \u00d7 2462\u2026"),
                         (71, "3216 \u00d7 2462\u2026"), (70, "3216 \u00d7 246\u2026"), (65, "3216 \u00d7 246\u2026"),
                         (64, "3216 \u00d7 24\u2026"), (43, "3216 \u2026"), (7, "")):
        assert fm.elidedText(text, Qt.ElideRight, width) == shown, width
    long = "Hello world, this is long"
    assert fm.elidedText(long, Qt.ElideLeft, 61) == "\u2026his is long"
    assert fm.elidedText(long, Qt.ElideLeft, 62) == "\u2026this is long"
    assert fm.elidedText(long, Qt.ElideMiddle, 62) == "Hello\u2026 long"
    assert fm.elidedText("WWWWWWWW", Qt.ElideMiddle, 40) == "W\u2026W"
    assert fm.elidedText("iiiiiiiiiiiiiiiiiii", Qt.ElideMiddle, 30) == "iii\u2026iii"
    assert fm.elidedText("W", Qt.ElideRight, 2) == "W"
