"""Minimalist monochrome vector icons rendered via 4x supersampled Pillow."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw

SUPERSAMPLE = 4


def _canvas(size: int) -> tuple[Image.Image, ImageDraw.ImageDraw, float]:
    px = max(16, int(size) * SUPERSAMPLE)
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    return img, draw, px / 16.0


def _finish(img: Image.Image, size: int) -> Image.Image:
    return img.resize((size, size), Image.Resampling.LANCZOS)


def _round_line(
    draw: ImageDraw.ImageDraw,
    p1: tuple[float, float],
    p2: tuple[float, float],
    color: str,
    width: float,
) -> None:
    r = width / 2.0
    draw.line([p1, p2], fill=color, width=max(1, int(round(width))))
    for x, y in (p1, p2):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def _round_polyline(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    color: str,
    width: float,
) -> None:
    for a, b in zip(pts, pts[1:]):
        _round_line(draw, a, b, color, width)


def draw_progress_ring(
    pct: float,
    color: str = "#4CB782",
    track_color: str = "#DEDEDE",
    size: int = 12,
) -> Image.Image:
    """Cycle progress icon: crisp outer ring + proportional radial pie wedge."""
    img, draw, k = _canvas(size)
    clamped = max(0.0, min(100.0, float(pct)))

    outer_pad = 1.6 * k
    stroke = max(2, int(round(1.4 * k)))
    ring_color = color if clamped >= 100.0 else track_color
    draw.ellipse(
        (outer_pad, outer_pad, 16 * k - outer_pad, 16 * k - outer_pad),
        outline=ring_color,
        width=stroke,
    )

    if clamped > 0.0:
        inner_pad = 3.6 * k
        start_deg = -90.0
        end_deg = start_deg + 360.0 * (clamped / 100.0)
        if clamped >= 99.5:
            draw.ellipse(
                (inner_pad, inner_pad, 16 * k - inner_pad, 16 * k - inner_pad),
                fill=color,
            )
        else:
            draw.pieslice(
                (inner_pad, inner_pad, 16 * k - inner_pad, 16 * k - inner_pad),
                start=start_deg,
                end=end_deg,
                fill=color,
            )
    return _finish(img, size)


def draw_refresh(color: str = "#5C5C5E", size: int = 14) -> Image.Image:
    """Minimalist 270-degree circular arc with crisp open arrowhead."""
    img, draw, k = _canvas(size)
    w = 1.5 * k
    box = (2.6 * k, 2.6 * k, 13.4 * k, 13.4 * k)
    draw.arc(box, start=-35, end=275, fill=color, width=max(1, int(round(w))))
    # Arrowhead at ~-35 deg (top-right)
    cx, cy, r = 8.0 * k, 8.0 * k, 5.4 * k
    ang = math.radians(-35)
    tip = (cx + r * math.cos(ang), cy + r * math.sin(ang))
    _round_polyline(
        draw,
        [
            (tip[0] - 0.1 * k, tip[1] - 3.0 * k),
            tip,
            (tip[0] - 3.1 * k, tip[1] + 0.1 * k),
        ],
        color,
        w,
    )
    return _finish(img, size)


def draw_pin(color: str = "#5C5C5E", filled: bool = False, size: int = 14) -> Image.Image:
    """Minimalist monochrome diagonal pushpin icon."""
    img, draw, k = _canvas(size)
    w = 1.35 * k
    # Pin head (diamond/polygon oriented at 45 deg top-right)
    head = [
        (8.8 * k, 2.5 * k),
        (13.5 * k, 7.2 * k),
        (11.3 * k, 9.4 * k),
        (9.3 * k, 8.9 * k),
        (7.1 * k, 6.7 * k),
        (6.6 * k, 4.7 * k),
    ]
    if filled:
        draw.polygon(head, fill=color, outline=color)
    else:
        _round_polyline(draw, head + [head[0]], color, w)
    # Crossbar collar
    _round_line(draw, (5.2 * k, 6.5 * k), (9.5 * k, 10.8 * k), color, w)
    # Needle to bottom-left
    _round_line(draw, (7.2 * k, 8.8 * k), (3.1 * k, 12.9 * k), color, w)
    return _finish(img, size)


def draw_chevron(direction: str = "down", color: str = "#5C5C5E", size: int = 14) -> Image.Image:
    """Crisp 1.5px up/down chevron."""
    img, draw, k = _canvas(size)
    w = 1.55 * k
    if direction == "up":
        pts = [(3.8 * k, 10.1 * k), (8.0 * k, 5.9 * k), (12.2 * k, 10.1 * k)]
    else:
        pts = [(3.8 * k, 5.9 * k), (8.0 * k, 10.1 * k), (12.2 * k, 5.9 * k)]
    _round_polyline(draw, pts, color, w)
    return _finish(img, size)


def draw_settings(color: str = "#5C5C5E", size: int = 14) -> Image.Image:
    """Three horizontal slider bars with crisp circular knobs."""
    img, draw, k = _canvas(size)
    w = 1.35 * k
    kr = 1.85 * k
    tracks = [
        (3.8, 10.4),
        (8.0, 5.6),
        (12.2, 9.6),
    ]
    for y_l, kx_l in tracks:
        y = y_l * k
        kx = kx_l * k
        _round_line(draw, (2.4 * k, y), (13.6 * k, y), color, w)
        draw.ellipse((kx - kr, y - kr, kx + kr, y + kr), fill="#F9F9FA", outline=color, width=max(1, int(round(w))))
    return _finish(img, size)


def draw_minimize(color: str = "#5C5C5E", size: int = 14) -> Image.Image:
    """Crisp centered horizontal line."""
    img, draw, k = _canvas(size)
    _round_line(draw, (3.2 * k, 8.0 * k), (12.8 * k, 8.0 * k), color, 1.55 * k)
    return _finish(img, size)


def draw_close(color: str = "#5C5C5E", size: int = 14) -> Image.Image:
    """Crisp diagonal X cross."""
    img, draw, k = _canvas(size)
    w = 1.5 * k
    _round_line(draw, (4.0 * k, 4.0 * k), (12.0 * k, 12.0 * k), color, w)
    _round_line(draw, (12.0 * k, 4.0 * k), (4.0 * k, 12.0 * k), color, w)
    return _finish(img, size)


def draw_external_link(color: str = "#6D78D5", size: int = 12) -> Image.Image:
    """Crisp north-east external link arrow."""
    img, draw, k = _canvas(size)
    w = 1.5 * k
    _round_line(draw, (4.0 * k, 12.0 * k), (11.8 * k, 4.2 * k), color, w)
    _round_polyline(
        draw,
        [(6.0 * k, 4.2 * k), (11.8 * k, 4.2 * k), (11.8 * k, 10.0 * k)],
        color,
        w,
    )
    return _finish(img, size)


def draw_sparkle(color: str = "#6D78D5", size: int = 13) -> Image.Image:
    """Minimalist 4-point AI sparkle mark."""
    img, draw, k = _canvas(size)
    c = 8.0 * k
    outer = 6.2 * k
    inner = 1.9 * k
    pts = [
        (c, c - outer),
        (c + inner, c - inner),
        (c + outer, c),
        (c + inner, c + inner),
        (c, c + outer),
        (c - inner, c + inner),
        (c - outer, c),
        (c - inner, c - inner),
    ]
    draw.polygon(pts, fill=color)
    return _finish(img, size)


def draw_model_diamond(color: str = "#5C5C5E", size: int = 11) -> Image.Image:
    """Minimalist 1.5px diamond/rhombus outline for model tags."""
    img, draw, k = _canvas(size)
    w = 1.45 * k
    pts = [
        (8.0 * k, 2.2 * k),
        (13.8 * k, 8.0 * k),
        (8.0 * k, 13.8 * k),
        (2.2 * k, 8.0 * k),
        (8.0 * k, 2.2 * k),
    ]
    _round_polyline(draw, pts, color, w)
    return _finish(img, size)


def draw_dot(color: str = "#4CB782", size: int = 8) -> Image.Image:
    """Crisp anti-aliased status dot for pill badges."""
    img, draw, k = _canvas(size)
    pad = 2.6 * k
    draw.ellipse((pad, pad, 16 * k - pad, 16 * k - pad), fill=color)
    return _finish(img, size)


def _make_cloud_mask(canvas_px: int, expand: float = 0.0) -> Image.Image:
    """Crisp symmetric geometric cloud mask (pure Pillow, zero numpy)."""
    u = canvas_px / 100.0
    e = expand * u
    mask = Image.new("L", (canvas_px, canvas_px), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([15 * u - e, 47 * u - e, 85 * u + e, 71 * u + e], radius=12 * u + e, fill=255)
    md.ellipse([24 * u - e, 34 * u - e, 52 * u + e, 62 * u + e], fill=255)
    md.ellipse([40 * u - e, 23 * u - e, 73 * u + e, 56 * u + e], fill=255)
    return mask


def draw_gcp_icon(
    size: int = 16,
    monochrome_color: str | None = None,
    pip_color: str | None = None,
) -> Image.Image:
    """Original Indigo Cloud Badge icon (4x supersampled pure Pillow, trademark-safe)."""
    px = max(64, int(size) * SUPERSAMPLE)
    u = px / 100.0
    grad = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)

    if monochrome_color is not None:
        hc = monochrome_color.lstrip("#")
        fill_col = (int(hc[0:2], 16), int(hc[2:4], 16), int(hc[4:6], 16), 255)
        gd.rectangle([0, 0, px, px], fill=fill_col)
    else:
        y0 = int(round(6 * u))
        y1 = int(round(94 * u))
        span = max(1, y1 - y0)
        for y in range(y0, y1 + 1):
            t = (y - y0) / span
            r = int(round(109 - 43 * t))   # #6D78DA -> #424DAE
            g = int(round(120 - 43 * t))
            b = int(round(218 - 44 * t))
            gd.line([(0, y), (px, y)], fill=(r, g, b, 255))

    badge_mask = Image.new("L", (px, px), 0)
    ImageDraw.Draw(badge_mask).rounded_rectangle(
        [6 * u, 6 * u, 94 * u, 94 * u], radius=24 * u, fill=255
    )
    out = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    out.paste(grad, (0, 0), badge_mask)

    # Centered crisp white geometric cloud
    cloud_size = max(16, int(round(px * 0.68)))
    cloud_mask = _make_cloud_mask(cloud_size)
    cloud_layer = Image.new("RGBA", (cloud_size, cloud_size), (255, 255, 255, 255))
    ox = (px - cloud_size) // 2
    oy = (px - cloud_size) // 2 + int(round(2 * u))
    out.paste(cloud_layer, (ox, oy), cloud_mask)

    # Top-right status pip (explicit hex override, soft blush on error monochrome, emerald default)
    if pip_color is not None:
        pc = pip_color.lstrip("#")
        pip_rgba = (int(pc[0:2], 16), int(pc[2:4], 16), int(pc[4:6], 16), 255)
    elif monochrome_color is not None:
        pip_rgba = (255, 209, 209, 255)
    else:
        pip_rgba = (92, 224, 156, 255)
    ImageDraw.Draw(out).ellipse([70 * u, 19 * u, 83 * u, 32 * u], fill=pip_rgba)

    return _finish(out, size)


def draw_app_icon(size: int = 256) -> Image.Image:
    """Full-bleed Indigo Cloud Badge app icon (no nested squircle border)."""
    return draw_gcp_icon(size=size)


def save_app_ico(path: Path) -> Path:
    """Save multi-size Windows ICO."""
    out = Path(path)
    icon = draw_app_icon(256)
    icon.save(
        out,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return out


def make_ctk_icon(pil_img: Image.Image, size: int) -> Any:
    """Wrap a PIL image into a CustomTkinter CTkImage (lazy import for headless tests)."""
    import customtkinter as ctk

    return ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(size, size))
