from __future__ import annotations

from pathlib import Path
from typing import List

_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}


def project_root() -> Path:
    """massquotes package parent (repo root when installed as subfolder)."""
    return Path(__file__).resolve().parent.parent


def photo_template_dir() -> Path:
    return project_root() / "photo"


def list_photo_template_paths() -> List[Path]:
    d = photo_template_dir()
    if not d.is_dir():
        return []
    out = [p for p in d.iterdir() if p.is_file() and p.suffix.lower() in _IMAGE_EXT]
    return sorted(out, key=lambda p: p.name.lower())
