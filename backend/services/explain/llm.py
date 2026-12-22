"""Optional LLM narrative polishing with strict deterministic fallback."""

from __future__ import annotations

import httpx

from backend.config import settings

GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "gemini-2.0-flash:generateContent"
)
OPENAI_ENDPOINT = "https://api.openai.com/v1/chat/completions"


def has_llm_configured() -> bool:
    return bool((settings.gemini_api_key or "").strip() or (settings.openai_api_key or "").strip())


def polish_narrative(
    system_prompt: str,
    user_prompt: str,
    *,
    timeout_s: float = 8.0,
) -> str | None:
    """Rephrase grounded facts via Gemini or OpenAI when configured; return None on failure."""
    gemini_key = (settings.gemini_api_key or "").strip()
    if gemini_key:
        text = _call_gemini(gemini_key, system_prompt, user_prompt, timeout_s)
        if text:
            return text

    openai_key = (settings.openai_api_key or "").strip()
    if openai_key:
        text = _call_openai(openai_key, system_prompt, user_prompt, timeout_s)
        if text:
            return text

    return None


def _call_gemini(
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    timeout_s: float,
) -> str | None:
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 400},
    }
    try:
        resp = httpx.post(
            GEMINI_ENDPOINT,
            params={"key": api_key},
            json=payload,
            timeout=timeout_s,
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return None
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts).strip()
        return text or None
    except Exception:
        return None


def _call_openai(
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    timeout_s: float,
) -> str | None:
    payload = {
        "model": "gpt-4o-mini",
        "temperature": 0.2,
        "max_tokens": 400,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    try:
        resp = httpx.post(
            OPENAI_ENDPOINT,
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=timeout_s,
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            return None
        text = ((choices[0].get("message") or {}).get("content") or "").strip()
        return text or None
    except Exception:
        return None
