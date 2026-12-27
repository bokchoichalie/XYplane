"""Image, PDF and SVG files written through the page's `encode-ops` request."""

import re
import shutil
import struct

import pytest
from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QImageWriter, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen
from PySide6.QtSvg import QSvgGenerator

DPI = 300
DOTS_PER_METER = round(DPI * 39.3701)


def picture(transparent=False):
    image = QImage(120, 80, QImage.Format_ARGB32)
    image.fill(Qt.transparent if transparent else QColor("#FFFFFF"))
    image.setDotsPerMeterX(DOTS_PER_METER)
    image.setDotsPerMeterY(DOTS_PER_METER)
    p = QPainter(image)
    p.fillRect(10, 10, 40, 30, QColor("#FF0000"))
    p.setPen(QPen(QColor("#0000FF"), 3))
    p.drawLine(0, 70, 120, 70)
    p.end()
    return image


def chunks(data):
    at = 8
    while at < len(data):
        length = struct.unpack(">I", data[at:at + 4])[0]
        yield data[at + 4:at + 8], data[at + 8:at + 8 + length]
        at += 12 + length


def test_png_has_the_pixels_and_the_resolution(session, tmp_path):
    path = tmp_path / "out.png"
    assert QImageWriter(str(path), b"PNG").write(picture())
    data = path.read_bytes()
    kinds = [kind for kind, _ in chunks(data)]
    assert kinds.index(b"pHYs") < kinds.index(b"IDAT")
    body = dict(chunks(data))[b"pHYs"]
    assert struct.unpack(">IIB", body) == (DOTS_PER_METER, DOTS_PER_METER, 1)
    host = session.host
    assert host._call({"op": "size", "path": str(path)}) == [120, 80]
    assert host.pixel(path, 20, 20) == [255, 0, 0, 255]
    assert host.pixel(path, 100, 20) == [255, 255, 255, 255]


def test_jpeg_carries_the_resolution(session, tmp_path):
    path = tmp_path / "out.jpg"
    writer = QImageWriter(str(path), b"JPG")
    assert writer.write(picture().convertToFormat(QImage.Format_RGB32))
    data = path.read_bytes()
    assert data[:2] == b"\xff\xd8"
    assert data[6:11] == b"JFIF\0"
    assert data[13] == 1 and struct.unpack(">HH", data[14:18]) == (DPI, DPI)
    assert session.host._call({"op": "size", "path": str(path)}) == [120, 80]


def test_tiff_reads_back_in_qt(session, tmp_path):
    for transparent, corner in ((False, [255, 255, 255, 255]), (True, [0, 0, 0, 0])):
        path = tmp_path / f"out{int(transparent)}.tif"
        writer = QImageWriter(str(path), b"TIFF")
        writer.setCompression(1)
        assert writer.write(picture(transparent))
        host = session.host
        assert host._call({"op": "size", "path": str(path)}) == [120, 80]
        assert host.pixel(path, 20, 20) == [255, 0, 0, 255]
        assert host.pixel(path, 60, 70) == [0, 0, 255, 255]
        if not transparent:
            # The fake page has no transparent surface, so only the opaque corner is known here.
            assert host.pixel(path, 110, 5) == corner


def test_unknown_image_format_fails_with_a_message(session, tmp_path):
    writer = QImageWriter(str(tmp_path / "out.bmp"), b"BMP")
    assert not writer.write(picture())
    assert "bmp" in writer.errorString().lower()


def write_pdf(path, draw):
    writer = QPdfWriter(str(path))
    writer.setResolution(1200)
    writer.setPageSize(QPageSize(QSizeF(50.8, 25.4), QPageSize.Millimeter))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
    assert (writer.width(), writer.height()) == (2400, 1200)
    p = QPainter(writer)
    draw(p)
    p.end()
    return path.read_bytes()


def check_pdf_file(data):
    assert data.startswith(b"%PDF-1.4")
    assert b"/MediaBox [0 0 144.000 72.000]" in data
    start = int(re.search(rb"startxref\n(\d+)", data).group(1))
    assert data[start:start + 4] == b"xref"
    for offset in re.findall(rb"(\d{10}) 00000 n", data):
        assert re.match(rb"\d+ 0 obj", data[int(offset):int(offset) + 12])


@pytest.mark.skipif(not shutil.which("node"), reason="the page's PDF writer runs in Node")
def test_pdf_is_a_vector_page_that_a_reader_shows(session, tmp_path):
    def draw(p):
        p.fillRect(QRectF(0, 0, 1200, 1200), QColor("#00AA00"))
        p.setClipRect(QRectF(1200, 0, 600, 1200))
        p.fillRect(QRectF(1200, 0, 1200, 300), QColor(255, 0, 0, 128))
        p.setClipping(False)
        p.setPen(QPen(QColor("#0000FF"), 60))
        p.drawLine(QPointF(1200, 600), QPointF(2400, 600))
        p.fillRect(QRectF(1800, 900, 600, 300), QBrush(QColor("#FF00FF"), Qt.Dense4Pattern))
        font = QFont("Arial")
        font.setPixelSize(200)
        p.setFont(font)
        p.setPen(QColor("#000000"))
        p.drawText(QPointF(1300, 1100), "\uc628\ub3c4 AV")

    path, png = tmp_path / "out.pdf", tmp_path / "page.png"
    data = write_pdf(path, draw)
    check_pdf_file(data)
    assert b"/Subtype /Image" not in data
    host = session.host
    page = host._call({"op": "pdf", "path": str(path), "png": str(png), "size": [480, 240]})
    assert page["pages"] == 1 and page["size"] == [144, 72]
    assert page["text"].strip() == "\uc628\ub3c4 AV"
    assert host.pixel(png, 100, 100) == [0, 170, 0, 255]
    assert host.pixel(png, 400, 120) == [0, 0, 255, 255]
    assert host.pixel(png, 300, 30)[3] in (127, 128)
    assert host.pixel(png, 420, 30)[3] == 0
    assert host.pixel(png, 265, 215) == [0, 0, 0, 255]


def test_pdf_of_a_drawing_without_a_vector_form_holds_an_image(session, tmp_path):
    data = write_pdf(tmp_path / "out.pdf", lambda p: p.drawImage(QRectF(0, 0, 1200, 800), picture()))
    check_pdf_file(data)
    assert b"/Width 600 /Height 300" in data


def test_svg_goes_to_the_file(session, tmp_path):
    path = tmp_path / "out.svg"
    gen = QSvgGenerator()
    gen.setFileName(str(path))
    gen.setSize(QSize(300, 200))
    gen.setViewBox(QRectF(0, 0, 300, 200))
    gen.setResolution(72)
    gen.setTitle("A graph")
    p = QPainter(gen)
    p.drawLine(0, 0, 300, 200)
    p.end()
    text = path.read_text(encoding="utf-8")
    assert "<svg" in text and "A graph" in text
    request = [m for m in session.host.messages if m.get("kind") == "encode-ops"][-1]
    assert request["fmt"] == "svg" and (request["w"], request["h"]) == (300, 200)
    assert any(op[0] in ("L", "LS") for op in request["ops"])


def test_an_image_gives_its_pixels(session):
    image = picture(transparent=True)
    assert image.pixel(20, 20) == 0xFFFF0000
    assert image.pixelColor(20, 20) == QColor("#FF0000")
    assert image.pixel(100, 30) == 0
    assert image.pixel(60, 70) == 0xFF0000FF


def test_pixels_follow_a_later_change_of_the_image(session):
    image = picture()
    assert image.pixel(100, 30) == 0xFFFFFFFF
    p = QPainter(image)
    p.fillRect(90, 20, 20, 20, QColor("#00FF00"))
    p.end()
    assert image.pixel(100, 30) == 0xFF00FF00
    image.fill(QColor("#102030"))
    assert image.pixel(100, 30) == 0xFF102030


def test_bits_are_in_the_byte_order_of_the_format(session):
    image = picture()
    at = (20 * 120 + 20) * 4
    assert bytes(image.constBits()[at:at + 4]) == b"\x00\x00\xff\xff"
    assert bytes(image.convertToFormat(QImage.Format_RGBA8888).constBits()[at:at + 4]) == b"\xff\x00\x00\xff"
    assert len(image.constBits()) == 120 * 80 * 4


def test_premultiplied_bits_carry_the_alpha_in_the_colours(session):
    image = QImage(4, 4, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor(255, 0, 0, 128))
    assert bytes(image.constBits()[:4]) == b"\x00\x00\x80\x80"


def test_images_compare_by_their_pixels(session):
    one = picture()
    other = QImage(120, 80, QImage.Format_ARGB32)
    other.fill(QColor("#FFFFFF"))
    assert one != other
    p = QPainter(other)
    p.setPen(QPen(QColor("#0000FF"), 3))
    p.drawLine(0, 70, 120, 70)
    p.fillRect(10, 10, 40, 30, QColor("#FF0000"))
    p.end()
    assert one == other
    assert one != QImage(60, 80, QImage.Format_ARGB32)


def test_an_image_saves_into_a_buffer_as_a_real_file(session):
    from PySide6.QtCore import QBuffer, QIODevice
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert picture().save(buffer, "PNG")
    data = bytes(buffer.data())
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and b"IDAT" in data


def test_a_file_written_again_loads_as_the_new_picture(session, tmp_path):
    path = tmp_path / "out.png"
    assert QImageWriter(str(path), b"PNG").write(picture())
    first = QImage(str(path))
    assert first.pixel(20, 20) == 0xFFFF0000
    other = picture()
    other.fill(QColor("#00FF00"))
    assert QImageWriter(str(path), b"PNG").write(other)
    second = QImage(str(path))
    assert second.pixel(20, 20) == 0xFF00FF00
    assert first != second
    assert QImage(str(path)) == second


def test_a_saved_drawing_gives_way_to_a_file_written_over_it(session, tmp_path):
    path = tmp_path / "icon.png"
    assert picture().save(str(path), "PNG")
    assert QImage(str(path)).pixel(20, 20) == 0xFFFF0000
    other = picture()
    other.fill(QColor("#00FF00"))
    assert QImageWriter(str(path), b"PNG").write(other)
    assert QImage(str(path)).pixel(20, 20) == 0xFF00FF00


def test_a_loaded_image_keeps_the_picture_the_file_had_then(session, tmp_path):
    path = tmp_path / "out.png"
    assert QImageWriter(str(path), b"PNG").write(picture())
    first = QImage(str(path))
    other = picture()
    other.fill(QColor("#00FF00"))
    assert QImageWriter(str(path), b"PNG").write(other)
    assert first.pixel(20, 20) == 0xFFFF0000
    assert QImage(str(path)) != first