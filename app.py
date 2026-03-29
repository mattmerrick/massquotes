"""
Auto Quotes — bulk quote images: background → category + description → count → generate → ZIP.

Run from project root:
  .venv\\Scripts\\streamlit run app.py
"""

from __future__ import annotations

import io
from pathlib import Path

import streamlit as st
from PIL import Image

from massquotes.pipeline import (
    FACEBOOK_MAX_PHOTOS_PER_POST,
    MAX_ROTATING_BACKGROUNDS,
    run_generation,
    zip_run,
)
from massquotes.settings import XAI_API_KEY, default_font_path
from massquotes.templates import list_photo_template_paths
from massquotes.video_export import (
    MAX_CAROUSEL_VIDEO_SECONDS,
    max_seconds_per_slide_for_cap,
    recommended_seconds_per_slide,
)


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) != 6:
        return (30, 30, 45)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _template_preview_grid(paths: list[Path], *, columns: int = 4) -> None:
    """Show every template as a thumbnail so users can pick by look."""
    if not paths:
        return
    st.markdown("**Preview — all backgrounds in `photo/`**")
    n = len(paths)
    for row in range(0, n, columns):
        chunk = paths[row : row + columns]
        cols = st.columns(columns)
        for c, p in enumerate(chunk):
            with cols[c]:
                st.image(str(p), caption=p.name, use_container_width=True)


st.set_page_config(page_title="Auto Quotes", page_icon="✨", layout="wide")

st.title("Auto Quotes")
st.caption(
    "Single quote cards **or** swipeable slideshow carousels (hook → story → payoff) — "
    "then PNGs + ZIP."
)

if not XAI_API_KEY:
    st.error(
        "Add **XAI_API_KEY** to `.env` (see `.env.example`), then restart this app."
    )
    st.stop()

# --- 1. Background ---
st.subheader("1. Background")
bg_mode = st.radio(
    "Background type",
    ("Color", "Upload images", "Templates (photo/ folder)"),
    horizontal=True,
    label_visibility="collapsed",
)

solid_rgb = None
source_images: list[Image.Image] = []

if bg_mode == "Color":
    color = st.color_picker("Pick a color", "#1a1a2e")
    solid_rgb = _hex_to_rgb(color)
    st.markdown(
        f'<div style="height:64px;border-radius:8px;background:{color};border:1px solid #444;"></div>',
        unsafe_allow_html=True,
    )
elif bg_mode == "Upload images":
    st.caption(
        f"Upload **1–{MAX_ROTATING_BACKGROUNDS}** images. Quotes **cycle** through them in order "
        f"(quote 1 → image A, quote 2 → B, … then repeat)."
    )
    ups = st.file_uploader(
        "Images (PNG, JPG, WebP)",
        type=["png", "jpg", "jpeg", "webp"],
        accept_multiple_files=True,
    )
    if ups:
        if len(ups) > MAX_ROTATING_BACKGROUNDS:
            st.warning(f"Using only the first {MAX_ROTATING_BACKGROUNDS} files.")
            ups = ups[:MAX_ROTATING_BACKGROUNDS]
        st.markdown("**Preview — your uploads**")
        pv_cols = st.columns(min(len(ups), MAX_ROTATING_BACKGROUNDS))
        for i, u in enumerate(ups):
            with pv_cols[i]:
                st.image(u.getvalue(), caption=u.name, use_container_width=True)
        for u in ups:
            source_images.append(Image.open(io.BytesIO(u.getvalue())))
else:
    template_paths = list_photo_template_paths()
    st.caption(
        f"Built-in files from the **photo/** folder. Pick **1–{MAX_ROTATING_BACKGROUNDS}** below; "
        "rotation follows your selection order."
    )
    if not template_paths:
        st.info("No images found in **photo/**. Add `.jpg`, `.png`, or `.webp` files there.")
    else:
        _template_preview_grid(template_paths, columns=4)
        st.markdown("---")
        options = [str(p) for p in template_paths]
        sel = st.multiselect(
            "Which backgrounds to use (match the previews above)",
            options,
            format_func=lambda s: Path(s).name,
            help=f"Select up to {MAX_ROTATING_BACKGROUNDS} templates.",
            max_selections=MAX_ROTATING_BACKGROUNDS,
        )
        if sel:
            st.markdown("**Your selection**")
            scols = st.columns(min(len(sel), MAX_ROTATING_BACKGROUNDS))
            for i, s in enumerate(sel):
                with scols[i]:
                    st.image(s, caption=Path(s).name, use_container_width=True)
        for s in sel:
            source_images.append(Image.open(Path(s)))

st.divider()

# --- 2. What kind of quotes ---
st.subheader("2. Category & description")
category = st.text_input(
    "Category",
    placeholder="e.g. Gym motivation, Mom life, Sales hustle",
    help="Short label for the theme.",
)
description = st.text_area(
    "Short description (for the AI)",
    height=100,
    placeholder=(
        "e.g. Tough-love tone for people skipping leg day. "
        "No toxic positivity. Keep lines punchy."
    ),
    help="Explain tone, audience, and what to avoid. More detail = better matches.",
)

st.divider()

# --- 3. Format & volume ---
st.subheader("3. Format & volume")
content_mode = st.radio(
    "Output format",
    ("Classic — one quote per image", "Slideshow — carousel / story per folder"),
    horizontal=True,
    label_visibility="collapsed",
)
is_slideshow = "Slideshow" in content_mode

export_video = False
seconds_per_slide = 4.0

if is_slideshow:
    st.caption(
        "Each **carousel** is a multi-slide post (Instagram/Facebook swipe). "
        "AI writes a hook, middle beats, and a landing slide — more viral than one-liners."
    )
    num_carousels = st.slider("Carousels to generate", min_value=1, max_value=25, value=5, step=1)
    slides_each = st.slider("Slides per carousel", min_value=3, max_value=10, value=5, step=1)
    total_png = num_carousels * slides_each
    st.caption(f"**{total_png}** PNGs total ({num_carousels} × {slides_each}). Max ~500 images per run.")
    how_many = num_carousels
    slides_per_story = slides_each
    render_font = max(40, 48)

    export_video = st.checkbox(
        "Export MP4 video (one file per carousel)",
        value=True,
        help="Good for Reels / TikTok / Shorts — same slides as a single video.",
    )
    if export_video:
        cap = MAX_CAROUSEL_VIDEO_SECONDS
        max_sp = max_seconds_per_slide_for_cap(slides_each, cap)
        rec = min(recommended_seconds_per_slide(slides_each), max_sp)
        st.info(
            f"**≤{cap}s per carousel** is a good target for short-form. "
            f"With **{slides_each}** slides, each slide can be at most **{max_sp:.1f}s** "
            f"(≈ **{max_sp * slides_each:.0f}s** total if you max it out). "
            f"Suggested starting point: **~{rec:.1f}s** per slide."
        )
        seconds_per_slide = float(
            st.slider(
                "Seconds per slide (drag to adjust video length)",
                min_value=0.5,
                max_value=float(max_sp),
                value=float(min(rec, max_sp)),
                step=0.5,
                help="Total video length ≈ this × number of slides in each carousel.",
            )
        )
        est = seconds_per_slide * slides_each
        st.caption(
            f"Estimated length **per carousel video**: **{est:.1f}s** "
            f"({slides_each} slides × {seconds_per_slide}s). "
            f"You'll get **{num_carousels}** separate MP4 files."
        )
else:
    how_many = st.slider("Quote images to generate", min_value=5, max_value=100, value=25, step=1)
    slides_per_story = 5
    render_font = 52
    total_png = how_many
    if how_many > FACEBOOK_MAX_PHOTOS_PER_POST:
        st.info(
            f"Facebook allows **up to {FACEBOOK_MAX_PHOTOS_PER_POST} photos per post**. "
            f"Runs over {FACEBOOK_MAX_PHOTOS_PER_POST} are saved as **post_01**, **post_02**, … "
            "(one subfolder per post). Tip: pick a **parent folder** whose subfolders are those "
            "`post_*` folders to queue multiple posts at once."
        )

st.divider()

out_dir = Path("output")
out_dir.mkdir(parents=True, exist_ok=True)

ready = bool(category.strip())
if st.button("Generate", type="primary", disabled=not ready):
    need_images = bg_mode in ("Upload images", "Templates (photo/ folder)")
    if need_images and not source_images:
        st.warning("Add at least one background image (upload or template).")
        st.stop()

    font_path = default_font_path()
    if font_path is None:
        st.warning("No TTF font found; text may look small.")

    bar = st.progress(0, text="Working…")
    status = st.empty()

    def progress(done: int, total: int) -> None:
        bar.progress(
            done / max(total, 1),
            text=f"Drawing {done} / {total}",
        )
        status.text(f"{done} of {total} saved")

    def video_progress(done: int, total: int) -> None:
        bar.progress(
            done / max(total, 1),
            text=f"Encoding video {done} / {total}",
        )
        status.text(f"Video {done} of {total}")

    try:
        with st.spinner("Asking Grok for quotes and rendering images…"):
            run_dir, paths = run_generation(
                category.strip(),
                int(how_many),
                out_dir,
                description=description.strip(),
                content_mode="slideshow" if is_slideshow else "classic",
                slides_per_story=int(slides_per_story),
                width=1080,
                height=1350,
                font_path=font_path,
                font_size=int(render_font),
                batch_size=25,
                solid_rgb=solid_rgb if bg_mode == "Color" else None,
                source_images=source_images if need_images else None,
                progress=progress,
                export_video=bool(is_slideshow and export_video),
                seconds_per_slide=float(seconds_per_slide),
                video_progress=video_progress if (is_slideshow and export_video) else None,
            )
    except Exception as e:
        bar.empty()
        status.empty()
        st.exception(e)
        st.stop()

    bar.progress(1.0, text="Done")
    status.empty()

    n_png = sum(1 for p in paths if p.suffix.lower() == ".png")
    n_mp4 = sum(1 for p in paths if p.suffix.lower() == ".mp4")
    parts = [f"**{n_png}** images"]
    if n_mp4:
        parts.append(f"**{n_mp4}** videos")
    st.success(f"{', '.join(parts)} ready — folder: `{run_dir}`")
    if is_slideshow and n_mp4:
        st.caption("MP4s sit inside each **carousel_NNN** folder (same basename as the folder).")
    if (not is_slideshow) and n_png > FACEBOOK_MAX_PHOTOS_PER_POST:
        st.caption(
            f"Open **FACEBOOK_UPLOAD.txt** in that folder (or in the ZIP) for Facebook upload notes."
        )

    zdata = zip_run(run_dir, paths)
    st.subheader("Download everything")
    st.download_button(
        label=f"Download ZIP ({n_png} images" + (f", {n_mp4} videos" if n_mp4 else "") + ")",
        data=zdata,
        file_name=f"{run_dir.name}.zip",
        mime="application/zip",
        use_container_width=True,
    )

    st.subheader("Preview")
    cap = "First slide (carousel)" if is_slideshow else "First quote"
    st.image(str(paths[0]), caption=cap, use_container_width=True)
    if n_mp4:
        first_mp4 = next((p for p in paths if p.suffix.lower() == ".mp4"), None)
        if first_mp4 is not None:
            st.subheader("Video preview")
            st.video(str(first_mp4))
