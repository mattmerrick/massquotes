from __future__ import annotations

import re
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PIL import Image

from massquotes.grok_client import (
    generate_quotes_batched,
    generate_slideshow_stories_batched,
)
from massquotes.render import build_background, render_quote_image
from massquotes.settings import default_font_path
from massquotes.video_export import export_all_carousel_videos

# Facebook limits multi-photo posts; batch uploads work with a parent folder + subfolders.
FACEBOOK_MAX_PHOTOS_PER_POST = 20

# Rotate between this many backgrounds (uploads and/or photo/ templates).
MAX_ROTATING_BACKGROUNDS = 5

_FACEBOOK_README = """Facebook multi-photo upload (max 20 images per post)

This export is split into subfolders: post_01, post_02, … — each folder has at most 20 images.

Tip: In Meta Business Suite / Creator Studio, choose a parent folder that contains these
post_* subfolders so you can create multiple posts at once, or upload one post_* folder
at a time (all images inside = one post, up to 20).
"""

_CAROUSEL_README = """Slideshow / carousel export

Each folder named carousel_001, carousel_002, … is ONE swipeable multi-photo post.
Upload every image in that folder in order (slide_01.png, slide_02.png, …) so the
story reads correctly. Bottom corner shows slide position (e.g. 3 / 7).

Instagram / Facebook: create a carousel post and select all slides from one carousel_* folder.
You can still use classic single-image posts from other runs side by side.

If you enabled video export: each folder may also contain carousel_NNN.mp4 — same slides as a
single video (good for Reels/TikTok-style upload).
"""


def _slug(s: str, max_len: int = 48) -> str:
    s = s.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = s.strip("-") or "quotes"
    return s[:max_len]


def run_generation(
    category: str,
    count: int,
    output_root: Path,
    *,
    description: str = "",
    content_mode: str = "classic",
    slides_per_story: int = 5,
    width: int = 1080,
    height: int = 1350,
    font_path: Optional[Path] = None,
    font_size: int = 52,
    batch_size: int = 25,
    solid_rgb: Optional[Tuple[int, int, int]] = None,
    source_images: Optional[List[Image.Image]] = None,
    progress: Optional[Callable[[int, int], None]] = None,
    export_video: bool = False,
    seconds_per_slide: float = 4.0,
    video_progress: Optional[Callable[[int, int], None]] = None,
) -> Tuple[Path, List[Path]]:
    """
    Fetch content from Grok, render PNGs, write manifest.
    content_mode: "classic" (count = number of single-quote images) or
                  "slideshow" (count = number of carousels; slides_per_story each).
    If source_images has multiple entries, backgrounds rotate in order across all rendered images.
    Returns (run_dir, list of png paths).
    """
    content_mode = (content_mode or "classic").strip().lower()
    if content_mode not in ("classic", "slideshow"):
        content_mode = "classic"
    slides_per_story = max(3, min(int(slides_per_story), 15))
    batch_size = min(max(1, batch_size), 50)

    if content_mode == "slideshow":
        num_stories = max(1, min(int(count), 40))
        total_png = num_stories * slides_per_story
        if total_png > 500:
            num_stories = 500 // slides_per_story
            total_png = num_stories * slides_per_story
        count_effective = num_stories
    else:
        count_effective = max(1, min(int(count), 500))

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    slug = _slug(category)
    run_dir = output_root / f"{stamp}_{slug}"
    run_dir.mkdir(parents=True, exist_ok=True)

    if content_mode == "slideshow":
        stories = generate_slideshow_stories_batched(
            category,
            count_effective,
            slides_per_story,
            description=description,
        )
        image_total = sum(len(s) for s in stories)
        (run_dir / "CAROUSEL_UPLOAD.txt").write_text(_CAROUSEL_README, encoding="utf-8")
    else:
        stories = None
        quotes = generate_quotes_batched(
            category,
            count_effective,
            description=description,
            batch_size=batch_size,
        )
        image_total = len(quotes)

    fp = font_path or default_font_path()
    imgs = source_images or []
    if len(imgs) > MAX_ROTATING_BACKGROUNDS:
        imgs = imgs[:MAX_ROTATING_BACKGROUNDS]
    bg_caches: List[Image.Image] = []
    if solid_rgb is not None:
        bg_caches = [build_background(width, height, solid_rgb=solid_rgb)]
    elif imgs:
        bg_caches = [build_background(width, height, source_image=im) for im in imgs]

    paths: List[Path] = []
    split_for_facebook = (
        content_mode != "slideshow" and image_total > FACEBOOK_MAX_PHOTOS_PER_POST
    )
    if split_for_facebook:
        (run_dir / "FACEBOOK_UPLOAD.txt").write_text(_FACEBOOK_README, encoding="utf-8")

    manifest = run_dir / "manifest.txt"

    with manifest.open("w", encoding="utf-8") as mf:
        mf.write(f"category: {category}\n")
        if description.strip():
            mf.write(f"description: {description.strip()}\n")
        mf.write(f"mode: {content_mode}\n")
        if content_mode == "slideshow":
            mf.write(f"carousels: {count_effective}\n")
            mf.write(f"slides_per_story: {slides_per_story}\n")
        mf.write(f"images: {image_total}\n")
        mf.write(f"size: {width}x{height}\n")
        if split_for_facebook:
            mf.write(
                f"facebook_layout: subfolders post_01..post_N, "
                f"max {FACEBOOK_MAX_PHOTOS_PER_POST} images each\n"
            )
        if len(imgs) > 1:
            mf.write(f"backgrounds_rotating: {len(imgs)} images (cycles per render order)\n")
        mf.write("\n")

        if content_mode == "slideshow" and stories is not None:
            flat_i = 0
            for si, story_slides in enumerate(stories, start=1):
                car_dir = run_dir / f"carousel_{si:03d}"
                car_dir.mkdir(parents=True, exist_ok=True)
                n_slides = len(story_slides)
                for j, q in enumerate(story_slides, start=1):
                    flat_i += 1
                    fname = f"slide_{j:02d}.png"
                    out = car_dir / fname
                    rel = f"carousel_{si:03d}/{fname}"
                    if bg_caches:
                        bi = (flat_i - 1) % len(bg_caches)
                        render_quote_image(
                            q,
                            out,
                            width=width,
                            height=height,
                            font_path=fp,
                            font_size=font_size,
                            background=bg_caches[bi],
                            solid_rgb=solid_rgb,
                            source_image=imgs[bi] if imgs else None,
                            slide_of=(j, n_slides),
                        )
                    else:
                        render_quote_image(
                            q,
                            out,
                            width=width,
                            height=height,
                            font_path=fp,
                            font_size=font_size,
                            slide_of=(j, n_slides),
                        )
                    mf.write(f"{rel}\t{q}\n")
                    paths.append(out)
                    if progress:
                        progress(flat_i, image_total)
        else:
            for i, q in enumerate(quotes, start=1):
                if split_for_facebook:
                    post_n = (i - 1) // FACEBOOK_MAX_PHOTOS_PER_POST + 1
                    slot = (i - 1) % FACEBOOK_MAX_PHOTOS_PER_POST + 1
                    sub = run_dir / f"post_{post_n:02d}"
                    sub.mkdir(parents=True, exist_ok=True)
                    fname = f"quote_{slot:02d}.png"
                    out = sub / fname
                    rel = f"post_{post_n:02d}/{fname}"
                else:
                    fname = f"quote_{i:04d}.png"
                    out = run_dir / fname
                    rel = fname

                if bg_caches:
                    bi = (i - 1) % len(bg_caches)
                    render_quote_image(
                        q,
                        out,
                        width=width,
                        height=height,
                        font_path=fp,
                        font_size=font_size,
                        background=bg_caches[bi],
                        solid_rgb=solid_rgb,
                        source_image=imgs[bi] if imgs else None,
                    )
                else:
                    render_quote_image(
                        q,
                        out,
                        width=width,
                        height=height,
                        font_path=fp,
                        font_size=font_size,
                    )
                mf.write(f"{rel}\t{q}\n")
                paths.append(out)
                if progress:
                    progress(i, image_total)

    if content_mode == "slideshow" and export_video:
        vpaths = export_all_carousel_videos(
            run_dir,
            max(0.5, float(seconds_per_slide)),
            progress=video_progress,
        )
        with manifest.open("a", encoding="utf-8") as mf:
            mf.write("\n")
            mf.write(f"export_video: yes\n")
            mf.write(f"seconds_per_slide: {seconds_per_slide}\n")
            for v in vpaths:
                mf.write(f"video\t{v.relative_to(run_dir)}\n")
        paths.extend(vpaths)

    return run_dir, paths


def zip_run(run_dir: Path, png_paths: List[Path]) -> bytes:
    buf = BytesIO()
    run_dir = run_dir.resolve()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in png_paths:
            p = p.resolve()
            arc = p.relative_to(run_dir).as_posix()
            zf.write(p, arcname=arc)
        manifest = run_dir / "manifest.txt"
        if manifest.is_file():
            zf.write(manifest, arcname="manifest.txt")
        fb_readme = run_dir / "FACEBOOK_UPLOAD.txt"
        if fb_readme.is_file():
            zf.write(fb_readme, arcname="FACEBOOK_UPLOAD.txt")
        car_readme = run_dir / "CAROUSEL_UPLOAD.txt"
        if car_readme.is_file():
            zf.write(car_readme, arcname="CAROUSEL_UPLOAD.txt")
    return buf.getvalue()
