"""Unified LLM router supporting Google Gemini API and Groq API (BYOK)."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import requests

from integrations.firecrawl_adapter import redact_secrets


DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "groq": "llama-3.3-70b-versatile",
}

SUPPORTED_MODELS = {
    "gemini": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
    "groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "qwen-qwq-32b", "mixtral-8x7b-32768"],
}


class LLMError(RuntimeError):
    """Raised when Gemini or Groq API invocation fails."""


def _strip_json_fences(text: str) -> str:
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text or "", flags=re.IGNORECASE).strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_json_dict(text: str) -> dict[str, Any]:
    cleaned = _strip_json_fences(text)
    if not cleaned:
        raise LLMError("LLM returned empty response.")
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", cleaned)
        if not match:
            raise LLMError("LLM response did not contain valid JSON.")
        parsed = json.loads(match.group(1))
    if isinstance(parsed, list):
        return {"leads": parsed}
    if isinstance(parsed, dict):
        return parsed
    raise LLMError("LLM JSON response was not an object or list.")


def test_llm_key(provider: str, api_key: str, model: str | None = None, timeout: float = 12.0) -> dict[str, Any]:
    """Verify a Gemini or Groq API key with a minimal request (never echoes the key)."""
    prov = provider.lower().strip()
    chosen_model = model or DEFAULT_MODELS.get(prov)
    if not api_key or not api_key.strip():
        return {"ok": False, "provider": prov, "detail": f"Missing {prov} API key."}
    try:
        if prov == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{chosen_model}:generateContent"
            resp = requests.post(
                url,
                headers={"x-goog-api-key": api_key.strip(), "Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": "Reply with OK"}]}]},
                timeout=timeout,
            )
            if resp.status_code == 200:
                return {"ok": True, "provider": "gemini", "model": chosen_model, "detail": f"Gemini ({chosen_model}) verified."}
            return {"ok": False, "provider": "gemini", "detail": redact_secrets(f"Gemini HTTP {resp.status_code}: {resp.text[:160]}")}

        if prov == "groq":
            headers = {"Authorization": f"Bearer {api_key.strip()}", "Content-Type": "application/json"}
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers=headers,
                json={
                    "model": chosen_model,
                    "messages": [{"role": "user", "content": "Reply with OK"}],
                    "max_tokens": 8,
                },
                timeout=timeout,
            )
            if resp.status_code == 200:
                return {"ok": True, "provider": "groq", "model": chosen_model, "detail": f"Groq ({chosen_model}) verified."}
            if resp.status_code == 404 or "model_not_found" in resp.text:
                models_resp = requests.get("https://api.groq.com/openai/v1/models", headers=headers, timeout=timeout)
                if models_resp.status_code == 200:
                    model_ids = [m.get("id") for m in (models_resp.json().get("data") or []) if m.get("id")]
                    hint = f" (available: {', '.join(model_ids[:3])})" if model_ids else ""
                    return {"ok": True, "provider": "groq", "model": model_ids[0] if model_ids else chosen_model, "detail": f"Groq key verified{hint}."}
            return {"ok": False, "provider": "groq", "detail": redact_secrets(f"Groq HTTP {resp.status_code}: {resp.text[:160]}")}

        return {"ok": False, "provider": prov, "detail": f"Unsupported LLM provider: {provider}"}
    except Exception as exc:
        return {"ok": False, "provider": prov, "detail": redact_secrets(f"{prov} test error: {exc}")}


def generate_json(
    *,
    provider: str,
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    model: str | None = None,
    timeout: float = 45.0,
) -> dict[str, Any]:
    """Call Gemini or Groq and return parsed JSON object."""
    prov = provider.lower().strip()
    chosen_model = model or DEFAULT_MODELS.get(prov)
    if not api_key or not api_key.strip():
        raise LLMError(f"Missing API key for LLM provider '{prov}'.")

    if prov == "gemini":
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.2,
            },
        }
        headers = {"x-goog-api-key": api_key.strip(), "Content-Type": "application/json"}
        candidates = [chosen_model] + [m for m in SUPPORTED_MODELS["gemini"] if m != chosen_model]
        resp = None
        for idx, cand_model in enumerate(candidates):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{cand_model}:generateContent"
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if resp.status_code == 200:
                break
            if resp.status_code not in (404, 429, 500, 502, 503, 504) or idx == len(candidates) - 1:
                break
            time.sleep(1.0)
        if resp is None or resp.status_code != 200:
            code = resp.status_code if resp is not None else "unknown"
            body = resp.text[:240] if resp is not None else "no response"
            raise LLMError(redact_secrets(f"Gemini error ({code}): {body}"))
        data = resp.json()
        candidates_list = data.get("candidates") or []
        parts_list = (candidates_list[0].get("content") or {}).get("parts") or [] if candidates_list else []
        if not parts_list:
            raise LLMError("Gemini returned empty or safety-filtered response.")
        text = str(parts_list[0].get("text") or "")
        return _parse_json_dict(text)

    if prov == "groq":
        headers = {"Authorization": f"Bearer {api_key.strip()}", "Content-Type": "application/json"}
        payload = {
            "model": chosen_model,
            "messages": [
                {"role": "system", "content": system_prompt + "\nReturn strictly valid JSON."},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
        }
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=timeout,
        )
        if resp.status_code == 404 or "model_not_found" in resp.text:
            models_resp = requests.get("https://api.groq.com/openai/v1/models", headers=headers, timeout=timeout)
            if models_resp.status_code == 200:
                avail = [m.get("id") for m in (models_resp.json().get("data") or []) if m.get("id")]
                fallback_model = next((m for m in SUPPORTED_MODELS["groq"] if m in avail), avail[0] if avail else None)
                if fallback_model and fallback_model != chosen_model:
                    payload["model"] = fallback_model
                    resp = requests.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers=headers,
                        json=payload,
                        timeout=timeout,
                    )
        if resp.status_code != 200:
            raise LLMError(redact_secrets(f"Groq error ({resp.status_code}): {resp.text[:240]}"))
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise LLMError("Groq returned empty choices.")
        text = str((choices[0].get("message") or {}).get("content") or "")
        return _parse_json_dict(text)

    raise LLMError(f"Unsupported LLM provider '{provider}'. Choose 'gemini' or 'groq'.")
