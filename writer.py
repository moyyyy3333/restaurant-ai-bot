"""
AI copywriting and local AI provider support.

Provider order:
1. Anthropic
2. OpenAI
3. DeepSeek
4. Local Ollama (llama3.2:1b)

Falls back to None if all providers fail.
"""

import json
import re
import urllib.error
import urllib.request

import db
from config import (
    ANTHROPIC_API_KEY,
    DEEPSEEK_API_KEY,
    LLM_DAILY_BUDGET,
    OPENAI_API_KEY,
)

TIMEOUT_S = 25
OLLAMA_TIMEOUT_S = 120

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "llama3.2:1b"

MOODS = ["classic", "minimal", "warm", "bold"]

PROMPT = """You are doing copy and light art direction for a one-page demo site for a
local {label} called "{name}"{city_clause}. You only know the name, category, and city —
nothing else about them, so go on what the name and category suggest about their vibe.

Reply with ONLY a JSON object, no markdown fences, no commentary:
{{"tagline": "...", "items": [{{"title": "...", "desc": "..."}}, {{"title": "...", "desc": "..."}}, {{"title": "...", "desc": "..."}}], "accent": "#rrggbb", "mood": "..."}}

Rules:
- tagline: one short line capturing the vibe of this kind of {label}, under 8 words.
- items: exactly 3 plausible service/menu highlights for a {label} — generic enough
  to not be a factual claim about this specific business (no invented prices, hours,
  or specific dish names presented as fact). Category of offering, not menu item.
- accent: one hex color that fits the name/vibe.
- mood: exactly one of {moods} — pick whichever fits the name best.
- No emoji, no exclamation points. Plain, confident, human copy — not ad-speak.
"""


def _build_prompt(name: str, label: str, city: str) -> str:
    return PROMPT.format(
        label=label,
        name=name,
        moods=", ".join(MOODS),
        city_clause=f" in {city.title()}" if city else "",
    )


def _post_json(
    url: str,
    payload: dict,
    headers: dict,
    timeout: int = TIMEOUT_S,
) -> dict:
    req = urllib.request.Request(
        url,
        json.dumps(payload).encode("utf-8"),
        {**headers, "Content-Type": "application/json"},
    )

    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def _call_anthropic(prompt: str) -> str | None:
    try:
        data = _post_json(
            "https://api.anthropic.com/v1/messages",
            {
                "model": "claude-haiku-4-5-20251001",
                "max_tokens": 500,
                "messages": [{"role": "user", "content": prompt}],
            },
            {
                "x-api-key": ANTHROPIC_API_KEY,
                "anthropic-version": "2023-06-01",
            },
        )

        return data["content"][0]["text"]

    except (
        urllib.error.URLError,
        KeyError,
        IndexError,
        TimeoutError,
        ValueError,
    ):
        return None


def _call_openai_compatible(
    url: str,
    api_key: str,
    model: str,
    prompt: str,
) -> str | None:
    try:
        data = _post_json(
            url,
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
            },
            {"Authorization": f"Bearer {api_key}"},
        )

        return data["choices"][0]["message"]["content"]

    except (
        urllib.error.URLError,
        KeyError,
        IndexError,
        TimeoutError,
        ValueError,
    ):
        return None


def _call_ollama(prompt: str) -> str | None:
    """Generate a response using the local Ollama model."""

    try:
        data = _post_json(
            OLLAMA_URL,
            {
                "model": OLLAMA_MODEL,
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "stream": False,
            },
            {},
            timeout=OLLAMA_TIMEOUT_S,
        )

        return data["message"]["content"]

    except (
        urllib.error.URLError,
        KeyError,
        IndexError,
        TimeoutError,
        ValueError,
    ):
        return None


def _extract_json(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text.strip(), re.DOTALL)

    if not match:
        return None

    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def _generate(prompt: str) -> str | None:
    """Use the first configured provider that returns a response."""

    if ANTHROPIC_API_KEY:
        if not db.consume_daily_budget("llm", LLM_DAILY_BUDGET):
            return None

        return _call_anthropic(prompt)

    if OPENAI_API_KEY:
        if not db.consume_daily_budget("llm", LLM_DAILY_BUDGET):
            return None

        return _call_openai_compatible(
            "https://api.openai.com/v1/chat/completions",
            OPENAI_API_KEY,
            "gpt-4o-mini",
            prompt,
        )

    if DEEPSEEK_API_KEY:
        if not db.consume_daily_budget("llm", LLM_DAILY_BUDGET):
            return None

        return _call_openai_compatible(
            "https://api.deepseek.com/chat/completions",
            DEEPSEEK_API_KEY,
            "deepseek-chat",
            prompt,
        )

    # Local Ollama does not consume the paid API budget.
    return _call_ollama(prompt)


def write_copy(name: str, label: str, city: str = "") -> dict | None:
    """
    Returns:
    {
        "tagline": str,
        "items": [(title, desc), ...],
        "accent": str or None,
        "mood": str or None
    }
    """

    prompt = _build_prompt(name, label, city)

    raw = _generate(prompt)

    if not raw:
        return None

    data = _extract_json(raw)

    if not data or not isinstance(data.get("items"), list):
        return None

    items = [
        (
            str(item.get("title", "")).strip(),
            str(item.get("desc", "")).strip(),
        )
        for item in data["items"]
        if isinstance(item, dict)
        and item.get("title")
        and item.get("desc")
    ]

    if len(items) < 3:
        return None

    accent = data.get("accent")

    if not isinstance(accent, str) or not re.fullmatch(
        r"#[0-9a-fA-F]{6}", accent
    ):
        accent = None

    mood = data.get("mood")

    if mood not in MOODS:
        mood = None

    return {
        "tagline": str(data.get("tagline", "")).strip(),
        "items": items[:3],
        "accent": accent,
        "mood": mood,
    }


if __name__ == "__main__":
    result = write_copy(
        "Taqueria La Esquina",
        "restaurant",
        "houston",
    )

    print(result)