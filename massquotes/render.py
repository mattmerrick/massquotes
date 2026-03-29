from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont


def _wrap_text(text: str, font: ImageFont.ImageFont, max_width: int) -> List[str]:
    text = re.sub(r"\s+", " ", text.strip())
    if not text:
        return []
    words = text.split()
    lines: List[str] = []
    current: List[str] = []
    for w in words:
        trial = (" ".join(current + [w])).strip()
        bbox = font.getbbox(trial)
        w_px = bbox[2] - bbox[0]
        if w_px <= max_width or not current:
            current.append(w)
        else:
            lines.append(" ".join(current))
            current = [w]
    if current:
        lines.append(" ".join(current))
    return lines


def _gradient_background(width: int, height: int) -> Image.Image:
    img = Image.new("RGB", (width, height))
    px = img.load()
    for y in range(height):
        t = y / max(height - 1, 1)
        r = int(20 + t * 40)
        g = int(25 + t * 30)
        b = int(55 + t * 80)
        for x in range(width):
            px[x, y] = (r, g, b)
    return img


def _fit_cover(im: Image.Image, width: int, height: int) -> Image.Image:
    im = im.convert("RGB")
    src_w, src_h = im.size
    scale = max(width / src_w, height / src_h)
    new_w = max(1, int(src_w * scale))
    new_h = max(1, int(src_h * scale))
    im = im.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - width) // 2
    top = (new_h - height) // 2
    return im.crop((left, top, left + width, top + height))


def build_background(
    width: int,
    height: int,
    *,
    solid_rgb: Optional[Tuple[int, int, int]] = None,
    source_image: Optional[Image.Image] = None,
) -> Image.Image:
    if source_image is not None:
        return _fit_cover(source_image, width, height)
    if solid_rgb is not None:
        return Image.new("RGB", (width, height), solid_rgb)
    return _gradient_background(width, height)


def _luminance(rgb: Tuple[int, int, int]) -> float:
    r, g, b = rgb
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0


def render_quote_image(
    quote: str,
    out_path: Path,
    *,
    width: int = 1080,
    height: int = 1350,
    font_path: Optional[Path] = None,
    font_size: int = 48,
    background: Optional[Image.Image] = None,
    solid_rgb: Optional[Tuple[int, int, int]] = None,
    source_image: Optional[Image.Image] = None,
    slide_of: Optional[Tuple[int, int]] = None,
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if background is not None:
        img = background.copy()
        if solid_rgb is not None:
            style = "solid"
        elif source_image is not None:
            style = "photo"
        else:
            style = "custom_base"
    else:
        img = build_background(width, height, solid_rgb=solid_rgb, source_image=source_image)
        if solid_rgb is not None:
            style = "solid"
        elif source_image is not None:
            style = "photo"
        else:
            style = "gradient"

    draw = ImageDraw.Draw(img)
    margin = int(width * 0.08)
    max_text_w = width - 2 * margin

    if font_path and font_path.is_file():
        font = ImageFont.truetype(str(font_path), font_size)
    else:
        font = ImageFont.load_default()

    lines = _wrap_text(quote, font, max_text_w)
    if not lines:
        lines = ["…"]

    line_heights = []
    for line in lines:
        bbox = font.getbbox(line)
        line_heights.append(bbox[3] - bbox[1])

    line_gap = int(font_size * 0.35)
    block_h = sum(line_heights) + line_gap * (len(lines) - 1)
    footer_h = int(font_size * 1.2) if slide_of else 0
    y0 = max(margin, (height - block_h - footer_h) // 2)

    if style == "solid":
        rgb = solid_rgb or (0, 0, 0)
        fill: Tuple[int, int, int] = (
            (20, 20, 28) if _luminance(rgb) > 0.55 else (250, 248, 255)
        )
    elif style in ("photo", "custom_base"):
        pad_x = int(width * 0.06)
        pad_y = int(font_size * 0.5)
        block_top = max(0, y0 - pad_y)
        block_bottom = min(height, y0 + block_h + pad_y)
        overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.rounded_rectangle(
            (margin - pad_x, block_top, width - margin + pad_x, block_bottom),
            radius=int(font_size * 0.5),
            fill=(0, 0, 0, 115),
        )
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        draw = ImageDraw.Draw(img)
        fill = (252, 252, 255)
    else:
        fill = (250, 248, 255)

    y = y0
    for line, lh in zip(lines, line_heights):
        bbox = font.getbbox(line)
        lw = bbox[2] - bbox[0]
        x = (width - lw) // 2
        draw.text((x, y), line, font=font, fill=fill)
        y += lh + line_gap

    if style == "gradient":
        bar = int(height * 0.04)
        overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.rectangle((0, 0, width, bar), fill=(0, 0, 0, 90))
        od.rectangle((0, height - bar, width, height), fill=(0, 0, 0, 90))
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    if slide_of is not None:
        draw = ImageDraw.Draw(img)
        cur, total = slide_of
        label = f"{cur} / {total}"
        sub_px = max(22, int(font_size * 0.42))
        if font_path and font_path.is_file():
            sub_font = ImageFont.truetype(str(font_path), sub_px)
        else:
            sub_font = ImageFont.load_default()
        bbox = sub_font.getbbox(label)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        bx = (width - tw) // 2
        by = height - margin - th
        sub_fill: Tuple[int, int, int]
        if style == "solid":
            rgb = solid_rgb or (0, 0, 0)
            sub_fill = (
                (90, 90, 100) if _luminance(rgb) > 0.55 else (200, 198, 210)
            )
        else:
            sub_fill = (240, 240, 245) if style == "gradient" else (220, 220, 230)
        draw.text((bx, by), label, font=sub_font, fill=sub_fill)

    img.save(out_path, format="PNG", optimize=True)
