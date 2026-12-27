"""Image, SVG and PDF files from display lists.

Python has the drawing only as a display list. The page turns it into pixels or into an SVG document
(request `encode-ops`); the file is finished here: resolution fields for PNG and JPEG, or a TIFF built from the
pixels. The page writes a PDF itself, as vector drawing.
"""

import base64
import struct
import zlib

PT_PER_INCH = 72.0
PDF_IMAGE_DPI = 300


def _encode(ops, width, height, fmt, scale=1.0, bg=None, quality=0.92, title="", **more):
    """Ask the page for `ops`, drawn `scale` times as large on `width` x `height` pixels."""
    from ._widget import GUI
    if GUI.host is None:
        raise OSError("there is no page to encode the image")
    if scale != 1.0:
        ops = [["s"], ["T", scale, 0, 0, scale, 0, 0], *ops, ["r"]]
    GUI._register_images([{"ops": ops}])
    result = GUI.request("encode-ops", ops=ops, w=int(width), h=int(height), scale=1, fmt=fmt, bg=bg,
                         quality=quality, title=title, **more)
    if not result:
        raise OSError("the page could not encode the image")
    return result


def _pixels(ops, width, height, scale=1.0, bg=None):
    """(RGBA bytes, width, height) of the drawing."""
    result = _encode(ops, width, height, "raw", scale, bg)
    return base64.b64decode(result["b64"]), int(result["w"]), int(result["h"])


def _png_with_resolution(data, dots_per_meter):
    """The PNG with a pHYs chunk, which belongs before the first IDAT chunk."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return data
    body = struct.pack(">IIB", dots_per_meter, dots_per_meter, 1)
    chunk = struct.pack(">I", len(body)) + b"pHYs" + body + struct.pack(">I", zlib.crc32(b"pHYs" + body))
    out = [data[:8]]
    at = 8
    placed = False
    while at + 8 <= len(data):
        length = struct.unpack(">I", data[at:at + 4])[0]
        kind = data[at + 4:at + 8]
        end = at + 12 + length
        if kind == b"pHYs":
            at = end
            continue
        if kind == b"IDAT" and not placed:
            out.append(chunk)
            placed = True
        out.append(data[at:end])
        at = end
    return b"".join(out)


def _jpeg_with_resolution(data, dots_per_meter):
    """The JPEG with its JFIF density set, in dots per inch."""
    if data[2:4] != b"\xff\xe0" or data[6:11] != b"JFIF\0":
        return data
    dpi = max(1, min(65535, round(dots_per_meter * 0.0254)))
    return data[:13] + b"\x01" + struct.pack(">HH", dpi, dpi) + data[18:]


def png_bytes(device):
    result = _encode(device._ops, device._w, device._h, "png")
    return _png_with_resolution(base64.b64decode(result["b64"]), device._dpm)


def jpeg_bytes(device, quality=0.92):
    result = _encode(device._ops, device._w, device._h, "jpg", bg="#ffffff", quality=quality)
    return _jpeg_with_resolution(base64.b64decode(result["b64"]), device._dpm)


def _split_alpha(rgba, width, height):
    """(samples per pixel, bytes, bytes after horizontal differencing or None). An image without transparency
    loses its alpha channel."""
    try:
        import numpy
    except ImportError:
        return 4, rgba, None
    pixels = numpy.frombuffer(rgba, dtype=numpy.uint8).reshape(height, width, 4)
    samples = 4
    if int(pixels[:, :, 3].min()) == 255:
        pixels = numpy.ascontiguousarray(pixels[:, :, :3])
        samples = 3
    predicted = pixels.copy()
    predicted[:, 1:, :] -= pixels[:, :-1, :]
    return samples, pixels.tobytes(), predicted.tobytes()


def tiff_bytes(device):
    """A baseline TIFF with one Deflate-compressed strip."""
    rgba, width, height = _pixels(device._ops, device._w, device._h)
    samples, plain, predicted = _split_alpha(rgba, width, height)
    strip = zlib.compress(predicted if predicted is not None else plain, 6)
    dpi = device._dpm * 0.0254
    resolution = struct.pack("<II", round(dpi * 1000), 1000)
    entries = [
        (256, 4, 1, width), (257, 4, 1, height), (258, 3, samples, None), (259, 3, 1, 8), (262, 3, 1, 2),
        (273, 4, 1, None), (277, 3, 1, samples), (278, 4, 1, height), (279, 4, 1, len(strip)),
        (282, 5, 1, None), (283, 5, 1, None), (284, 3, 1, 1), (296, 3, 1, 2),
        (317, 3, 1, 2 if predicted is not None else 1),
    ]
    if samples == 4:
        entries.append((338, 3, 1, 2))
    entries.sort()
    ifd_at = 8
    extra_at = ifd_at + 2 + 12 * len(entries) + 4
    bits = struct.pack("<" + "H" * samples, *([8] * samples))
    extra = bits + resolution + resolution
    strip_at = extra_at + len(extra)
    offsets = {258: extra_at, 282: extra_at + len(bits), 283: extra_at + len(bits) + 8, 273: strip_at}
    out = [b"II*\0", struct.pack("<I", ifd_at), struct.pack("<H", len(entries))]
    for tag, kind, count, value in entries:
        if value is None:
            value = offsets[tag]
            field = struct.pack("<I", value)
        elif kind == 3:
            field = struct.pack("<HH", value, 0)
        else:
            field = struct.pack("<I", value)
        out.append(struct.pack("<HHI", tag, kind, count) + field)
    out += [struct.pack("<I", 0), extra, strip]
    return b"".join(out)


def pdf_bytes(ops, device_w, device_h, page_w_pt, page_h_pt, title=""):
    """A one-page vector PDF. A drawing that has no vector form in js/pdf.js gives a page with an image. `ops` is in
    device units of a surface `device_w` x `device_h`."""
    try:
        result = _encode(ops, max(1, device_w), max(1, device_h), "pdf", title=title, pw=page_w_pt, ph=page_h_pt)
    except OSError:
        return _pdf_with_image(ops, device_w, device_h, page_w_pt, page_h_pt, title)
    return base64.b64decode(result["b64"])


def _pdf_with_image(ops, device_w, device_h, page_w_pt, page_h_pt, title=""):
    """A one-page PDF that shows the drawing as an image of PDF_IMAGE_DPI. `ops` is in device units of a
    surface `device_w` x `device_h`."""
    width = max(1, round(page_w_pt / PT_PER_INCH * PDF_IMAGE_DPI))
    height = max(1, round(page_h_pt / PT_PER_INCH * PDF_IMAGE_DPI))
    rgba, width, height = _pixels(ops, width, height, width / max(1.0, float(device_w)), "#ffffff")
    samples, plain, _ = _split_alpha(rgba, width, height)
    if samples == 4:
        # Without numpy the alpha channel is still there; the page was filled white, so dropping it is exact.
        plain = b"".join(plain[i:i + 3] for i in range(0, len(plain), 4))
    image = zlib.compress(plain, 6)
    content = f"q {page_w_pt:.3f} 0 0 {page_h_pt:.3f} 0 0 cm /Im0 Do Q".encode("ascii")
    safe_title = "".join(ch for ch in title if 32 <= ord(ch) < 127 and ch not in "()\\")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_w_pt:.3f} {page_h_pt:.3f}] "
         f"/Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>").encode("ascii"),
        (f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} /ColorSpace /DeviceRGB "
         f"/BitsPerComponent 8 /Filter /FlateDecode /Length {len(image)} >>\nstream\n").encode("ascii")
        + image + b"\nendstream",
        f"<< /Length {len(content)} >>\nstream\n".encode("ascii") + content + b"\nendstream",
        f"<< /Title ({safe_title}) /Producer (XYplane) >>".encode("ascii"),
    ]
    out = [b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"]
    offsets = []
    size = len(out[0])
    for number, body in enumerate(objects, 1):
        offsets.append(size)
        part = f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
        out.append(part)
        size += len(part)
    xref = [f"xref\n0 {len(objects) + 1}\n".encode("ascii"), b"0000000000 65535 f \n"]
    xref += [f"{offset:010d} 00000 n \n".encode("ascii") for offset in offsets]
    trailer = (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {len(objects)} 0 R >>\n"
               f"startxref\n{size}\n%%EOF\n").encode("ascii")
    return b"".join(out + xref + [trailer])


def svg_text(ops, width, height, title=""):
    return _encode(ops, width, height, "svg", title=title)["text"]


IMAGE_FORMATS = {"png": "png", "jpg": "jpg", "jpeg": "jpg", "tif": "tif", "tiff": "tif"}


def image_bytes(device, fmt, quality=0.92):
    kind = IMAGE_FORMATS.get(str(fmt).lower())
    if kind == "png":
        return png_bytes(device)
    if kind == "jpg":
        return jpeg_bytes(device, quality)
    if kind == "tif":
        return tiff_bytes(device)
    raise OSError(f"the browser build cannot write {fmt} images")
