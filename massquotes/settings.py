from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()


def _clean_env(value: str) -> str:
    value = (value or "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1].strip()
    return value


XAI_API_KEY = _clean_env(os.getenv("XAI_API_KEY", ""))
XAI_BASE_URL = _clean_env(os.getenv("XAI_BASE_URL", "https://api.x.ai/v1")).rstrip("/")
# Default: cheapest fast text tier on xAI pricing (see docs.x.ai/docs/models).
GROK_MODEL = _clean_env(os.getenv("GROK_MODEL", "grok-4-1-fast-non-reasoning")) or "grok-4-1-fast-non-reasoning"

# Windows common fonts; adjust if needed
_FONT_CANDIDATES = [
    Path(r"C:\Windows\Fonts\segoeuib.ttf"),
    Path(r"C:\Windows\Fonts\segoeui.ttf"),
    Path(r"C:\Windows\Fonts\arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
]


def default_font_path() -> Optional[Path]:
    for p in _FONT_CANDIDATES:
        if p.is_file():
            return p
    return None
