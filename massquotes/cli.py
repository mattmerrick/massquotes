from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from PIL import Image

from massquotes.pipeline import (
    FACEBOOK_MAX_PHOTOS_PER_POST,
    MAX_ROTATING_BACKGROUNDS,
    run_generation,
)
from massquotes.settings import default_font_path


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(
        description="Auto Quotes — generate quote images with Grok and save PNGs."
    )
    p.add_argument(
        "--topic",
        required=True,
        help="Quote category / theme (passed to Grok).",
    )
    p.add_argument(
        "--description",
        default="",
        help="Short note on tone, audience, or style (optional).",
    )
    p.add_argument(
        "--count",
        type=int,
        default=10,
        help="Classic: number of single-quote images. Slideshow: number of carousel stories.",
    )
    p.add_argument(
        "--slideshow",
        action="store_true",
        help="Carousel mode: count = stories; each has --slides-per-story slides (hook → … → payoff).",
    )
    p.add_argument(
        "--slides-per-story",
        type=int,
        default=5,
        help="Slides per carousel when using --slideshow (3–15, default 5).",
    )
    p.add_argument(
        "--carousel-video",
        action="store_true",
        help="With --slideshow, also write carousel_NNN.mp4 per folder (needs opencv).",
    )
    p.add_argument(
        "--seconds-per-slide",
        type=float,
        default=4.0,
        help="Seconds each slide shows in --carousel-video (default 4).",
    )
    p.add_argument(
        "--output",
        type=Path,
        default=Path("output"),
        help="Base output directory (default: ./output).",
    )
    p.add_argument("--width", type=int, default=1080)
    p.add_argument("--height", type=int, default=1350)
    p.add_argument(
        "--font",
        type=Path,
        default=None,
        help="Path to a .ttf font (default: Segoe UI Bold on Windows if found).",
    )
    p.add_argument("--font-size", type=int, default=52)
    p.add_argument(
        "--batch-size",
        type=int,
        default=25,
        help="Quotes requested per Grok call (default 25).",
    )
    p.add_argument(
        "--bg-image",
        action="append",
        dest="bg_images",
        metavar="PATH",
        help=(
            "Background image path; repeat up to "
            f"{MAX_ROTATING_BACKGROUNDS} times to rotate backgrounds per quote."
        ),
    )

    args = p.parse_args(argv)
    if args.count < 1:
        print("count must be at least 1", file=sys.stderr)
        return 2
    if args.count > 500:
        print("count capped at 500 for safety; use multiple runs if needed.", file=sys.stderr)
        args.count = 500

    font_path = args.font or default_font_path()
    if font_path is None:
        print(
            "Warning: no TTF font found; text may look small. "
            "Install a font or pass --font.",
            file=sys.stderr,
        )

    def _progress(i: int, n: int) -> None:
        if i % 10 == 0 or i == n:
            print(f"  {i}/{n}")

    source_images: Optional[List[Image.Image]] = None
    if args.bg_images:
        paths = [Path(p) for p in args.bg_images[:MAX_ROTATING_BACKGROUNDS]]
        for p in paths:
            if not p.is_file():
                print(f"error: background file not found: {p}", file=sys.stderr)
                return 2
        source_images = [Image.open(p) for p in paths]
        if len(args.bg_images) > MAX_ROTATING_BACKGROUNDS:
            print(
                f"warning: using only first {MAX_ROTATING_BACKGROUNDS} --bg-image paths",
                file=sys.stderr,
            )

    content_mode = "slideshow" if args.slideshow else "classic"
    if args.slideshow:
        print(
            f"Requesting {args.count} slideshow carousels "
            f"({args.slides_per_story} slides each) from Grok…"
        )
    else:
        print(f"Requesting {args.count} quotes from Grok…")
    run_dir, _paths = run_generation(
        args.topic,
        args.count,
        args.output,
        description=args.description,
        content_mode=content_mode,
        slides_per_story=args.slides_per_story,
        width=args.width,
        height=args.height,
        font_path=font_path,
        font_size=args.font_size,
        batch_size=args.batch_size,
        source_images=source_images,
        progress=_progress,
        export_video=bool(args.slideshow and args.carousel_video),
        seconds_per_slide=max(0.5, args.seconds_per_slide),
        video_progress=_progress if (args.slideshow and args.carousel_video) else None,
    )
    print(f"Done. → {run_dir}")
    if args.slideshow:
        print("Each carousel_* folder = one swipeable post. See CAROUSEL_UPLOAD.txt.")
    elif args.count > FACEBOOK_MAX_PHOTOS_PER_POST:
        print(
            f"Facebook layout: subfolders post_01, post_02, … "
            f"(max {FACEBOOK_MAX_PHOTOS_PER_POST} images each). See FACEBOOK_UPLOAD.txt in that folder."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
