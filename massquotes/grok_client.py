from __future__ import annotations

import json
import re
from typing import Any, List, Optional

import httpx

from massquotes.settings import GROK_MODEL, XAI_API_KEY, XAI_BASE_URL


def _extract_json_array(text: str) -> List[str]:
    text = text.strip()
    # Strip markdown fences if present
    fence = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", text, re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    try:
        data: Any = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("[")
        end = text.rfind("]")
        if start == -1 or end <= start:
            raise
        data, _ = json.JSONDecoder().raw_decode(text[start : end + 1])
    if not isinstance(data, list):
        raise ValueError("Model did not return a JSON array")
    out: List[str] = []
    for item in data:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        elif isinstance(item, dict) and "quote" in item:
            q = str(item["quote"]).strip()
            if q:
                out.append(q)
    return out


def _quote_prompt(category: str, description: str, count: int, avoid_block: str) -> str:
    desc = description.strip()
    detail = f"\nDetails for tone and audience: {desc}" if desc else ""
    return (
        "You write short quotes for social-media image graphics (Instagram-style).\n"
        f"Category / theme: {category.strip()}"
        f"{detail}\n"
        f"Generate exactly {count} distinct quotes that fit this category and description.\n"
        "Each quote: one or two sentences max. No hashtags, no emojis, no quotation marks in the text.\n"
        f"Return ONLY valid JSON: an array of strings, length {count}. No other text."
        f"{avoid_block}"
    )


def generate_quotes(
    category: str,
    count: int,
    *,
    description: str = "",
    avoid: Optional[List[str]] = None,
    timeout: float = 120.0,
) -> List[str]:
    if not XAI_API_KEY:
        raise RuntimeError(
            "XAI_API_KEY is not set. Copy .env.example to .env and add your key."
        )
    avoid = avoid or []
    avoid_block = ""
    if avoid:
        tail = avoid[-20:] if len(avoid) > 20 else avoid
        avoid_block = (
            "\nDo not repeat or paraphrase these existing quotes:\n"
            + "\n".join(f"- {q[:200]}" for q in tail)
        )

    user_prompt = _quote_prompt(category, description, count, avoid_block)

    url = f"{XAI_BASE_URL}/chat/completions"
    payload = {
        "model": GROK_MODEL,
        "temperature": 0.9,
        "messages": [
            {
                "role": "system",
                "content": "You output only JSON arrays of strings. No markdown, no commentary.",
            },
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {
        "Authorization": f"Bearer {XAI_API_KEY}",
        "Content-Type": "application/json",
    }

    with httpx.Client(timeout=timeout) as client:
        r = client.post(url, json=payload, headers=headers)

    if r.is_error:
        detail = r.text[:4000]
        try:
            detail = json.dumps(r.json(), indent=2)
        except (json.JSONDecodeError, ValueError):
            pass
        hint = ""
        if r.status_code == 403:
            hint = (
                "\n\n403 Forbidden — common fixes:\n"
                "• In https://console.x.ai open your API key and enable permissions for "
                "Chat Completions (and the model you use).\n"
                "• Set GROK_MODEL in .env to a model your account can access "
                f"(currently: {GROK_MODEL!r}). Enable that model on the key, or set GROK_MODEL in .env.\n"
                "• Confirm the key is copied fully, no extra spaces, and billing/team access is OK."
            )
        elif r.status_code == 401:
            hint = (
                "\n\n401 — check XAI_API_KEY in .env (wrong key, revoked, or typo)."
            )
        raise RuntimeError(
            f"xAI HTTP {r.status_code} for POST /chat/completions\n{detail}{hint}"
        ) from None

    body = r.json()

    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"Unexpected API response: {body!r}") from e

    quotes = _extract_json_array(content)
    if len(quotes) < count:
        raise RuntimeError(
            f"Expected {count} quotes, got {len(quotes)}. Try lowering batch size or retry."
        )
    return quotes[:count]


def generate_quotes_batched(
    category: str,
    total: int,
    *,
    description: str = "",
    batch_size: int = 25,
) -> List[str]:
    """Request quotes in chunks so large totals stay within output limits."""
    if total <= 0:
        return []
    batch_size = max(1, min(batch_size, 50))
    all_q: List[str] = []
    remaining = total
    while remaining > 0:
        n = min(batch_size, remaining)
        chunk = generate_quotes(
            category,
            n,
            description=description,
            avoid=all_q[-25:] if all_q else None,
        )
        all_q.extend(chunk)
        remaining -= n
    return all_q[:total]


def _parse_slideshow_stories(
    text: str, expected_stories: int, slides_per_story: int
) -> List[List[str]]:
    raw = text.strip()
    fence = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", raw, re.IGNORECASE)
    if fence:
        raw = fence.group(1).strip()
    try:
        data: Any = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("[")
        end = raw.rfind("]")
        if start == -1 or end <= start:
            raise
        data, _ = json.JSONDecoder().raw_decode(raw[start : end + 1])
    if not isinstance(data, list):
        raise ValueError("Model did not return a JSON array")
    out: List[List[str]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        slides = item.get("slides")
        if not isinstance(slides, list):
            continue
        cleaned = [str(s).strip() for s in slides if str(s).strip()]
        if len(cleaned) != slides_per_story:
            raise ValueError(
                f"Expected {slides_per_story} slides per story, got {len(cleaned)}"
            )
        out.append(cleaned)
    if len(out) < expected_stories:
        raise RuntimeError(
            f"Expected {expected_stories} stories, got {len(out)}. Try fewer stories per run or retry."
        )
    return out[:expected_stories]


def _slideshow_prompt(
    category: str,
    description: str,
    num_stories: int,
    slides_per_story: int,
    avoid_block: str,
) -> str:
    desc = description.strip()
    detail = f"\nDetails for tone, audience, and vibe: {desc}" if desc else ""
    return (
        "You write viral SOCIAL CAROUSEL / SLIDESHOW copy (Instagram, Facebook, TikTok photo carousels). "
        "Each story is a swipeable sequence: one idea, micro-story, long quote broken into beats, or lesson.\n"
        f"Category / theme: {category.strip()}"
        f"{detail}\n"
        f"Generate exactly {num_stories} separate stories.\n"
        f"Each story must have exactly {slides_per_story} slides (strings in order).\n"
        "Slide 1: scroll-stopping hook — curiosity, tension, contrarian line, or bold claim.\n"
        "Middle slides: build the narrative, argument, or long-form thought in short beats; "
        "each slide a few sentences max, easy to read on a phone.\n"
        "Last slide: payoff — punchline, lesson, twist, or soft CTA (save for later / follow for more) without being spammy.\n"
        "No hashtags, no emojis, no quotation marks inside the JSON strings.\n"
        'Return ONLY valid JSON: an array of length '
        f'{num_stories}, each element like {{"slides": ["slide1 text", ...]}} with exactly '
        f'{slides_per_story} strings in "slides". No markdown, no commentary.'
        f"{avoid_block}"
    )


def generate_slideshow_stories(
    category: str,
    num_stories: int,
    slides_per_story: int,
    *,
    description: str = "",
    avoid: Optional[List[str]] = None,
    timeout: float = 180.0,
) -> List[List[str]]:
    if not XAI_API_KEY:
        raise RuntimeError(
            "XAI_API_KEY is not set. Copy .env.example to .env and add your key."
        )
    avoid = avoid or []
    avoid_block = ""
    if avoid:
        tail = avoid[-12:] if len(avoid) > 12 else avoid
        avoid_block = (
            "\nDo not repeat themes or opening hooks from these prior slide-1 lines:\n"
            + "\n".join(f"- {t[:180]}" for t in tail)
        )

    user_prompt = _slideshow_prompt(
        category, description, num_stories, slides_per_story, avoid_block
    )
    url = f"{XAI_BASE_URL}/chat/completions"
    payload = {
        "model": GROK_MODEL,
        "temperature": 0.88,
        "messages": [
            {
                "role": "system",
                "content": (
                    'You output only a JSON array of objects with a "slides" key. '
                    "No markdown fences, no extra text."
                ),
            },
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {
        "Authorization": f"Bearer {XAI_API_KEY}",
        "Content-Type": "application/json",
    }

    with httpx.Client(timeout=timeout) as client:
        r = client.post(url, json=payload, headers=headers)

    if r.is_error:
        detail = r.text[:4000]
        try:
            detail = json.dumps(r.json(), indent=2)
        except (json.JSONDecodeError, ValueError):
            pass
        raise RuntimeError(f"xAI HTTP {r.status_code} for POST /chat/completions\n{detail}") from None

    body = r.json()
    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"Unexpected API response: {body!r}") from e

    return _parse_slideshow_stories(content, num_stories, slides_per_story)


def generate_slideshow_stories_batched(
    category: str,
    num_stories: int,
    slides_per_story: int,
    *,
    description: str = "",
) -> List[List[str]]:
    """Several stories per API call; avoids huge single responses."""
    if num_stories <= 0:
        return []
    # Smaller batches when many slides each (large JSON out)
    per = max(1, min(6, 30 // max(slides_per_story, 1)))
    all_stories: List[List[str]] = []
    hooks: List[str] = []
    remaining = num_stories
    while remaining > 0:
        n = min(per, remaining)
        chunk = generate_slideshow_stories(
            category,
            n,
            slides_per_story,
            description=description,
            avoid=hooks if hooks else None,
        )
        all_stories.extend(chunk)
        for story in chunk:
            if story:
                hooks.append(story[0])
        remaining -= n
    return all_stories[:num_stories]
