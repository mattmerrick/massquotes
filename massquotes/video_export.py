from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional

# Short-form platforms often cap around 60s; we use this for UI hints and max slider.
MAX_CAROUSEL_VIDEO_SECONDS = 60


def recommended_seconds_per_slide(num_slides: int, target_total_seconds: float = 50.0) -> float:
    """Comfortable default under MAX_CAROUSEL_VIDEO_SECONDS (leave headroom)."""
    n = max(1, int(num_slides))
    return max(1.0, min(8.0, round(target_total_seconds / n * 2) / 2))


def max_seconds_per_slide_for_cap(num_slides: int, cap_seconds: float = MAX_CAROUSEL_VIDEO_SECONDS) -> float:
    """Largest seconds/slide so one carousel stays at or under cap_seconds."""
    n = max(1, int(num_slides))
    return max(0.5, round((cap_seconds / n) * 20) / 20)


def carousel_folders(run_dir: Path) -> List[Path]:
    dirs = [p for p in run_dir.iterdir() if p.is_dir() and p.name.startswith("carousel_")]
    return sorted(dirs, key=lambda p: p.name)


def slideshow_folder_to_video(
    carousel_dir: Path,
    out_mp4: Path,
    *,
    seconds_per_slide: float,
    fps: int = 30,
) -> None:
    """
    Encode ordered slide_*.png in carousel_dir to one MP4 (H.264-friendly via mp4v).
    """
    try:
        import cv2  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "Video export needs opencv. Install: pip install opencv-python-headless"
        ) from e

    slides = sorted(carousel_dir.glob("slide_*.png"))
    if not slides:
        raise ValueError(f"No slide_*.png in {carousel_dir}")

    sp = max(0.5, float(seconds_per_slide))
    first = cv2.imread(str(slides[0]))
    if first is None:
        raise ValueError(f"Could not read image: {slides[0]}")
    h, w = first.shape[:2]
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(out_mp4), fourcc, fps, (w, h))
    if not writer.isOpened():
        raise RuntimeError(f"Could not open video writer for {out_mp4}")

    frames_per_slide = max(1, int(round(sp * fps)))

    try:
        for slide_path in slides:
            img = cv2.imread(str(slide_path))
            if img is None:
                continue
            if img.shape[1] != w or img.shape[0] != h:
                img = cv2.resize(img, (w, h))
            for _ in range(frames_per_slide):
                writer.write(img)
    finally:
        writer.release()


def export_all_carousel_videos(
    run_dir: Path,
    seconds_per_slide: float,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
) -> List[Path]:
    """
    One MP4 per carousel_* folder, saved as carousel_NNN/carousel_NNN.mp4.
    Returns list of written video paths.
    """
    written: List[Path] = []
    folders = carousel_folders(run_dir)
    total = len(folders)
    for i, car_dir in enumerate(folders, start=1):
        mp4_path = car_dir / f"{car_dir.name}.mp4"
        slideshow_folder_to_video(car_dir, mp4_path, seconds_per_slide=seconds_per_slide)
        written.append(mp4_path)
        if progress:
            progress(i, total)
    return written
