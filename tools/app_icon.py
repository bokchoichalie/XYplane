"""Generate the compact OS/browser app icon assets from the original paper plane and angular XY monogram."""

import io
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent

PLANE_SCALE = 3.70
NOSE_ANCHOR = (912.0, 128.0)
XY_ORIGIN = (536.0, 623.0)
XY_SCALE = 1.0
HALO_STROKE_SMALL = 48.0
HALO_STROKE_LARGE = 32.0
SMALL_ICON_MAX = 32

# Exact 4-polygon paper plane geometry from branding/svg/xyplane-icon-light.svg
_ORIG_MINT_WING = [(834.0, 196.0), (606.0, 294.0), (676.0, 326.0)]
_ORIG_CENTER_FOLD = [(834.0, 196.0), (676.0, 326.0), (686.0, 396.0), (714.0, 346.0)]
_ORIG_TAIL_ACCENT = [(686.0, 396.0), (714.0, 346.0), (734.0, 358.0)]
_ORIG_ORANGE_WING = [(834.0, 196.0), (714.0, 346.0), (782.0, 386.0)]

_ORIG_GRAD_MINT = ((610.0, 295.0), (835.0, 195.0))
_ORIG_GRAD_FOLD = ((675.0, 325.0), (835.0, 195.0))
_ORIG_GRAD_ORANGE = ((710.0, 360.0), (835.0, 195.0))

# Foreground angular XY monogram anchored at (96.0, 626.0) before XY_ORIGIN placement
_BASE_XY_SUBPATHS = [
    [
        (100.10, 904.96), (96.42, 903.37), (96.38, 899.36), (152.17, 766.66),
        (152.36, 765.48), (152.17, 764.30), (96.38, 631.54), (96.10, 630.58),
        (96.00, 629.18), (96.26, 627.79), (97.02, 626.79), (98.30, 626.20),
        (100.10, 626.00), (149.28, 626.00), (152.66, 627.00), (154.60, 629.98),
        (182.08, 706.51), (182.57, 707.40), (183.29, 707.69), (184.51, 706.51),
        (211.98, 629.98), (213.97, 627.00), (217.36, 626.00), (266.10, 626.00),
        (269.81, 627.59), (270.13, 628.43), (270.23, 629.37), (270.13, 630.41),
        (269.81, 631.54), (214.03, 764.30), (213.84, 765.48), (214.03, 766.66),
        (269.81, 899.36), (270.10, 900.37), (270.20, 901.78), (269.94, 903.17),
        (269.17, 904.17), (267.89, 904.76), (266.10, 904.96), (217.36, 904.96),
        (213.97, 903.96), (211.98, 900.98), (184.51, 824.88), (184.01, 823.95),
        (183.29, 823.64), (182.08, 824.88), (154.22, 900.98), (152.28, 903.96),
        (148.90, 904.96), (100.10, 904.96),
    ],
    [
        (355.44, 904.59), (351.95, 903.18), (350.51, 899.79), (350.51, 796.18),
        (350.13, 793.75), (292.74, 631.54), (292.45, 630.67), (292.36, 629.55),
        (292.64, 628.00), (293.48, 626.89), (296.84, 626.00), (347.24, 626.00),
        (350.96, 627.00), (353.01, 629.98), (378.43, 725.19), (378.93, 726.13),
        (379.65, 726.44), (380.87, 725.19), (406.29, 629.98), (408.34, 627.00),
        (412.06, 626.00), (462.46, 626.00), (466.14, 627.40), (466.56, 631.54),
        (408.73, 793.75), (408.34, 796.18), (408.34, 899.79), (406.90, 903.18),
        (403.41, 904.59), (355.44, 904.59),
    ],
]
XY_SUBPATHS = [
    [(XY_ORIGIN[0] + (x - 96.0) * XY_SCALE, XY_ORIGIN[1] + (y - 626.0) * XY_SCALE) for x, y in pts]
    for pts in _BASE_XY_SUBPATHS
]

APP_PNG_SIZES = [16, 24, 32, 48, 64, 128, 256, 512, 1024]
WINDOWS_ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]
WEB_ICO_SIZES = [16, 32, 48]
WEB_PNG_TARGETS = [
    ("favicon-16x16.png", 16),
    ("favicon-32x32.png", 32),
    ("apple-touch-icon.png", 180),
    ("android-chrome-192x192.png", 192),
    ("android-chrome-512x512.png", 512),
]


def _hex_rgb(code: str) -> tuple[int, int, int]:
    code = code.lstrip("#")
    return tuple(int(code[i : i + 2], 16) for i in (0, 2, 4))


def _scale_pt(pt: tuple[float, float]) -> tuple[float, float]:
    return (
        NOSE_ANCHOR[0] + (pt[0] - 834.0) * PLANE_SCALE,
        NOSE_ANCHOR[1] + (pt[1] - 196.0) * PLANE_SCALE,
    )


def _scale_pts(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    return [_scale_pt(p) for p in pts]


def _xy_path_d() -> str:
    parts = []
    for pts in XY_SUBPATHS:
        cmds = [f"M{pts[0][0]:.2f},{pts[0][1]:.2f}"]
        cmds.extend(f"L{x:.2f},{y:.2f}" for x, y in pts[1:])
        cmds.append("Z")
        parts.append(" ".join(cmds))
    return " ".join(parts)


def build_svg(halo_stroke_width: float = HALO_STROKE_LARGE) -> str:
    """Return the 1024x1024 SVG source for the compact OS/browser app icon."""
    def fmt(pts: list[tuple[float, float]]) -> str:
        return " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)

    mint_wing = _scale_pts(_ORIG_MINT_WING)
    center_fold = _scale_pts(_ORIG_CENTER_FOLD)
    tail_accent = _scale_pts(_ORIG_TAIL_ACCENT)
    orange_wing = _scale_pts(_ORIG_ORANGE_WING)

    gm = (_scale_pt(_ORIG_GRAD_MINT[0]), _scale_pt(_ORIG_GRAD_MINT[1]))
    gf = (_scale_pt(_ORIG_GRAD_FOLD[0]), _scale_pt(_ORIG_GRAD_FOLD[1]))
    go = (_scale_pt(_ORIG_GRAD_ORANGE[0]), _scale_pt(_ORIG_GRAD_ORANGE[1]))
    xy_d = _xy_path_d()
    halo_stroke = int(round(halo_stroke_width))

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">\n'
        '  <defs>\n'
        '    <linearGradient id="bg-light" x1="15%" y1="5%" x2="85%" y2="95%">\n'
        '      <stop offset="0%" stop-color="#FFFFFF"/>\n'
        '      <stop offset="55%" stop-color="#F6F9FC"/>\n'
        '      <stop offset="100%" stop-color="#EBF1F8"/>\n'
        '    </linearGradient>\n'
        f'    <linearGradient id="wing-mint-light" x1="{gm[0][0]:.2f}" y1="{gm[0][1]:.2f}" '
        f'x2="{gm[1][0]:.2f}" y2="{gm[1][1]:.2f}" gradientUnits="userSpaceOnUse">\n'
        '      <stop offset="0%" stop-color="#22E8D8"/>\n'
        '      <stop offset="100%" stop-color="#0AB8C4"/>\n'
        '    </linearGradient>\n'
        f'    <linearGradient id="fold-teal-light" x1="{gf[0][0]:.2f}" y1="{gf[0][1]:.2f}" '
        f'x2="{gf[1][0]:.2f}" y2="{gf[1][1]:.2f}" gradientUnits="userSpaceOnUse">\n'
        '      <stop offset="0%" stop-color="#0B7891"/>\n'
        '      <stop offset="100%" stop-color="#0992AA"/>\n'
        '    </linearGradient>\n'
        f'    <linearGradient id="wing-orange-light" x1="{go[0][0]:.2f}" y1="{go[0][1]:.2f}" '
        f'x2="{go[1][0]:.2f}" y2="{go[1][1]:.2f}" gradientUnits="userSpaceOnUse">\n'
        '      <stop offset="0%" stop-color="#FF6817"/>\n'
        '      <stop offset="100%" stop-color="#FF9E33"/>\n'
        '    </linearGradient>\n'
        '    <filter id="plane-shadow-light" x="-15%" y="-15%" width="140%" height="140%">\n'
        '      <feDropShadow dx="0" dy="10" stdDeviation="10" flood-color="#0B2242" flood-opacity="0.18"/>\n'
        '    </filter>\n'
        '  </defs>\n'
        '  <rect x="21" y="21" width="982" height="982" rx="205" ry="205"\n'
        '        fill="url(#bg-light)" stroke="#B9CADB" stroke-width="24"/>\n'
        '  <g filter="url(#plane-shadow-light)">\n'
        f'    <polygon points="{fmt(mint_wing)}" fill="url(#wing-mint-light)"/>\n'
        f'    <polygon points="{fmt(center_fold)}" fill="url(#fold-teal-light)"/>\n'
        f'    <polygon points="{fmt(tail_accent)}" fill="#C94B12"/>\n'
        f'    <polygon points="{fmt(orange_wing)}" fill="url(#wing-orange-light)"/>\n'
        '  </g>\n'
        f'  <path d="{xy_d}" fill="url(#bg-light)" stroke="url(#bg-light)" stroke-width="{halo_stroke}" stroke-linejoin="round"/>\n'
        f'  <path d="{xy_d}" fill="#0B2242"/>\n'
        '</svg>\n'
    )


def _linear_gradient_rgb(
    size: int,
    p0: tuple[float, float],
    p1: tuple[float, float],
    stops: list[tuple[float, tuple[int, int, int]]],
    scale: float,
) -> np.ndarray:
    x0, y0 = p0[0] * scale, p0[1] * scale
    x1, y1 = p1[0] * scale, p1[1] * scale
    dx, dy = x1 - x0, y1 - y0
    denom = dx * dx + dy * dy

    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
    t = np.clip((((xs + 0.5) - x0) * dx + ((ys + 0.5) - y0) * dy) / denom, 0.0, 1.0)

    rgb = np.zeros((size, size, 3), dtype=np.float32)
    for idx in range(len(stops) - 1):
        t0, c0 = stops[idx]
        t1, c1 = stops[idx + 1]
        if idx == 0:
            mask = t <= t1
        elif idx == len(stops) - 2:
            mask = t >= t0
        else:
            mask = (t >= t0) & (t <= t1)
        local = np.clip((t - t0) / max(t1 - t0, 1e-6), 0.0, 1.0)
        for ch in range(3):
            rgb[:, :, ch] = np.where(mask, c0[ch] + (c1[ch] - c0[ch]) * local, rgb[:, :, ch])
    return np.clip(np.round(rgb), 0, 255).astype(np.uint8)


def _rounded_rect_sdf(size: int, x: float, y: float, w: float, h: float, r: float, scale: float) -> np.ndarray:
    cx = (x + w * 0.5) * scale
    cy = (y + h * 0.5) * scale
    bx = (w * 0.5 - r) * scale
    by = (h * 0.5 - r) * scale
    rs = r * scale

    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
    px = np.abs(xs + 0.5 - cx) - bx
    py = np.abs(ys + 0.5 - cy) - by
    outside = np.sqrt(np.maximum(px, 0.0) ** 2 + np.maximum(py, 0.0) ** 2)
    inside = np.minimum(np.maximum(px, py), 0.0)
    return outside + inside - rs


def _polygon_mask(size: int, pts: list[tuple[float, float]], scale: float) -> np.ndarray:
    im = Image.new("L", (size, size), 0)
    ImageDraw.Draw(im).polygon([(x * scale, y * scale) for x, y in pts], fill=255)
    return np.array(im, dtype=np.uint8) > 0


def _alpha_composite(base: np.ndarray, overlay: np.ndarray) -> np.ndarray:
    ba = base[:, :, 3:4].astype(np.float32) / 255.0
    oa = overlay[:, :, 3:4].astype(np.float32) / 255.0
    out_a = oa + ba * (1.0 - oa)
    safe_a = np.where(out_a > 1e-6, out_a, 1.0)
    out_rgb = (
        overlay[:, :, :3].astype(np.float32) * oa
        + base[:, :, :3].astype(np.float32) * ba * (1.0 - oa)
    ) / safe_a
    out = np.zeros_like(base)
    out[:, :, :3] = np.clip(np.round(out_rgb), 0, 255).astype(np.uint8)
    out[:, :, 3:4] = np.clip(np.round(out_a * 255.0), 0, 255).astype(np.uint8)
    return out


def render_master(size: int = 2048, halo_stroke_width: float = HALO_STROKE_LARGE) -> Image.Image:
    """Render a supersampled RGBA master image matching build_svg()."""
    scale = size / 1024.0
    sdf = _rounded_rect_sdf(size, 21.0, 21.0, 982.0, 982.0, 205.0, scale)
    half_stroke = 12.0 * scale

    bg_rgb = _linear_gradient_rgb(
        size,
        (0.15 * 1024.0, 0.05 * 1024.0),
        (0.85 * 1024.0, 0.95 * 1024.0),
        [(0.0, _hex_rgb("#FFFFFF")), (0.55, _hex_rgb("#F6F9FC")), (1.0, _hex_rgb("#EBF1F8"))],
        scale,
    )
    fill_alpha = np.clip(0.5 - sdf, 0.0, 1.0)
    canvas = np.zeros((size, size, 4), dtype=np.uint8)
    canvas[:, :, :3] = bg_rgb
    canvas[:, :, 3] = np.clip(np.round(fill_alpha * 255.0), 0, 255).astype(np.uint8)

    hi = size * 2
    hi_scale = hi / 1024.0

    mint_wing = _scale_pts(_ORIG_MINT_WING)
    center_fold = _scale_pts(_ORIG_CENTER_FOLD)
    tail_accent = _scale_pts(_ORIG_TAIL_ACCENT)
    orange_wing = _scale_pts(_ORIG_ORANGE_WING)

    gm = (_scale_pt(_ORIG_GRAD_MINT[0]), _scale_pt(_ORIG_GRAD_MINT[1]))
    gf = (_scale_pt(_ORIG_GRAD_FOLD[0]), _scale_pt(_ORIG_GRAD_FOLD[1]))
    go = (_scale_pt(_ORIG_GRAD_ORANGE[0]), _scale_pt(_ORIG_GRAD_ORANGE[1]))

    plane_hi = np.zeros((hi, hi, 4), dtype=np.uint8)
    mint_rgb = _linear_gradient_rgb(
        hi, gm[0], gm[1], [(0.0, _hex_rgb("#22E8D8")), (1.0, _hex_rgb("#0AB8C4"))], hi_scale
    )
    fold_rgb = _linear_gradient_rgb(
        hi, gf[0], gf[1], [(0.0, _hex_rgb("#0B7891")), (1.0, _hex_rgb("#0992AA"))], hi_scale
    )
    orange_rgb = _linear_gradient_rgb(
        hi, go[0], go[1], [(0.0, _hex_rgb("#FF6817")), (1.0, _hex_rgb("#FF9E33"))], hi_scale
    )

    m_mint = _polygon_mask(hi, mint_wing, hi_scale)
    m_fold = _polygon_mask(hi, center_fold, hi_scale)
    m_tail = _polygon_mask(hi, tail_accent, hi_scale)
    m_orange = _polygon_mask(hi, orange_wing, hi_scale)

    # Paint union silhouette first so internal shared edges never expose background pixels
    m_union = m_mint | m_fold | m_tail | m_orange
    plane_hi[m_union, :3] = fold_rgb[m_union]
    plane_hi[m_union, 3] = 255
    plane_hi[m_mint, :3] = mint_rgb[m_mint]
    plane_hi[m_fold, :3] = fold_rgb[m_fold]
    plane_hi[m_tail, :3] = _hex_rgb("#C94B12")
    plane_hi[m_orange, :3] = orange_rgb[m_orange]

    plane_img = Image.fromarray(plane_hi, "RGBA").resize((size, size), Image.Resampling.LANCZOS)

    shadow_alpha = plane_img.split()[3].point(lambda a: int(round(a * 0.18)))
    shadow_layer = Image.new("RGBA", (size, size), _hex_rgb("#0B2242") + (0,))
    shadow_layer.putalpha(shadow_alpha)
    shadow_shifted = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    shadow_shifted.paste(shadow_layer, (0, int(round(10 * scale))))
    shadow_blurred = shadow_shifted.filter(ImageFilter.GaussianBlur(radius=10 * scale))

    canvas = _alpha_composite(canvas, np.array(shadow_blurred, dtype=np.uint8))
    canvas = _alpha_composite(canvas, np.array(plane_img, dtype=np.uint8))

    # Background-matched knockout halo separates XY from the teal fold at small icon sizes
    halo_mask_hi = Image.new("L", (hi, hi), 0)
    h_draw = ImageDraw.Draw(halo_mask_hi)
    stroke_w = int(round(halo_stroke_width * hi_scale))
    rad = stroke_w * 0.5
    for pts in XY_SUBPATHS:
        scaled_pts = [(x * hi_scale, y * hi_scale) for x, y in pts]
        h_draw.polygon(scaled_pts, fill=255)
        h_draw.line(scaled_pts + [scaled_pts[0]], fill=255, width=stroke_w, joint="curve")
        for px, py in scaled_pts:
            h_draw.ellipse((px - rad, py - rad, px + rad, py + rad), fill=255)
    halo_mask = halo_mask_hi.resize((size, size), Image.Resampling.LANCZOS)
    halo_arr = np.zeros((size, size, 4), dtype=np.uint8)
    halo_arr[:, :, :3] = bg_rgb
    halo_arr[:, :, 3] = np.clip(
        np.round(np.array(halo_mask, dtype=np.float32) * fill_alpha), 0, 255
    ).astype(np.uint8)
    canvas = _alpha_composite(canvas, halo_arr)

    xy_mask_hi = Image.new("L", (hi, hi), 0)
    xy_draw = ImageDraw.Draw(xy_mask_hi)
    for pts in XY_SUBPATHS:
        xy_draw.polygon([(x * hi_scale, y * hi_scale) for x, y in pts], fill=255)
    xy_mask = xy_mask_hi.resize((size, size), Image.Resampling.LANCZOS)
    xy_layer = Image.new("RGBA", (size, size), _hex_rgb("#0B2242") + (255,))
    xy_layer.putalpha(xy_mask)
    canvas = _alpha_composite(canvas, np.array(xy_layer, dtype=np.uint8))

    border_alpha = np.clip(half_stroke + 0.5 - np.abs(sdf), 0.0, 1.0)
    border_layer = np.zeros((size, size, 4), dtype=np.uint8)
    border_layer[:, :, :3] = _hex_rgb("#B9CADB")
    border_layer[:, :, 3] = np.clip(np.round(border_alpha * 255.0), 0, 255).astype(np.uint8)
    canvas = _alpha_composite(canvas, border_layer)

    return Image.fromarray(canvas, "RGBA")


def write_ico(images_by_size: dict[int, Image.Image], sizes: list[int], out_path: Path) -> None:
    """Write a multi-resolution 32bpp PNG-compressed ICO file."""
    blobs: list[tuple[int, bytes]] = []
    for sz in sizes:
        buf = io.BytesIO()
        images_by_size[sz].save(buf, format="PNG")
        blobs.append((sz, buf.getvalue()))

    header = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + len(blobs) * 16
    directory = bytearray()
    payload = bytearray()
    for sz, blob in blobs:
        dim = 0 if sz >= 256 else sz
        directory += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset)
        payload += blob
        offset += len(blob)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + bytes(directory) + bytes(payload))


def main() -> None:
    app_svg = ROOT / "branding" / "svg" / "xyplane-app-icon-light.svg"
    docs_favicon = ROOT / "docs" / "favicon.svg"
    app_svg.parent.mkdir(parents=True, exist_ok=True)
    docs_favicon.parent.mkdir(parents=True, exist_ok=True)
    app_svg.write_text(build_svg(HALO_STROKE_LARGE), encoding="utf-8")
    docs_favicon.write_text(build_svg(HALO_STROKE_SMALL), encoding="utf-8")

    master_small = render_master(size=2048, halo_stroke_width=HALO_STROKE_SMALL)
    master_large = render_master(size=2048, halo_stroke_width=HALO_STROKE_LARGE)
    app_png_dir = ROOT / "branding" / "png" / "app"
    app_png_dir.mkdir(parents=True, exist_ok=True)

    rendered: dict[int, Image.Image] = {}
    for sz in APP_PNG_SIZES:
        master = master_small if sz <= SMALL_ICON_MAX else master_large
        im = master.resize((sz, sz), Image.Resampling.LANCZOS)
        rendered[sz] = im
        im.save(app_png_dir / f"xyplane-app-icon-light-{sz}x{sz}.png", format="PNG")

    write_ico(rendered, WINDOWS_ICO_SIZES, ROOT / "branding" / "windows" / "xyplane-light.ico")

    web_dir = ROOT / "branding" / "web"
    web_dir.mkdir(parents=True, exist_ok=True)
    write_ico(rendered, WEB_ICO_SIZES, web_dir / "favicon.ico")
    for name, sz in WEB_PNG_TARGETS:
        master = master_small if sz <= SMALL_ICON_MAX else master_large
        im = rendered.get(sz) or master.resize((sz, sz), Image.Resampling.LANCZOS)
        im.save(web_dir / name, format="PNG")


if __name__ == "__main__":
    main()
