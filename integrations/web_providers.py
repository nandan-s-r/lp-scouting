"""Unified multi-provider web research adapter (Firecrawl, Tavily, Spider Crawl, Hyperbrowser).

Allows users who supply their own API keys in `.env` (or connect MCP servers)
to verify connectivity and run search/scrape/crawl fallback across providers.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import requests

from integrations.connections import get_effective_credentials
from integrations.firecrawl_adapter import redact_secrets


def verify_provider_api_key(
    workspace_root: Path,
    provider_id: str,
    *,
    api_key: str | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Perform a minimal live check for a user-supplied .env or Vault API key (never logs the key)."""
    creds = get_effective_credentials(workspace_root)
    if provider_id == "tavily":
        key = (api_key or creds.get("TAVILY_API_KEY") or "").strip()
        if not key:
            return {"ok": False, "detail": "TAVILY_API_KEY is not set."}
        try:
            resp = requests.post(
                "https://api.tavily.com/search",
                json={"api_key": key, "query": "India", "max_results": 1, "search_depth": "basic"},
                timeout=timeout,
            )
            if resp.status_code == 200:
                return {"ok": True, "detail": "Tavily API key verified (HTTP 200)."}
            return {"ok": False, "detail": redact_secrets(f"Tavily HTTP {resp.status_code}: {resp.text[:120]}", extra_secrets=[key])}
        except Exception as exc:
            return {"ok": False, "detail": redact_secrets(f"Tavily check failed: {exc}", extra_secrets=[key])}

    if provider_id == "spider":
        key = (api_key or creds.get("SPIDER_API_KEY") or "").strip()
        if not key:
            return {"ok": False, "detail": "SPIDER_API_KEY is not set."}
        try:
            resp = requests.post(
                "https://api.spider.cloud/links",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"url": "https://example.com", "limit": 1},
                timeout=timeout,
            )
            if resp.status_code in {200, 201}:
                return {"ok": True, "detail": f"Spider API key verified (HTTP {resp.status_code})."}
            return {"ok": False, "detail": redact_secrets(f"Spider HTTP {resp.status_code}: {resp.text[:120]}", extra_secrets=[key])}
        except Exception as exc:
            return {"ok": False, "detail": redact_secrets(f"Spider check failed: {exc}", extra_secrets=[key])}

    if provider_id == "firecrawl":
        key = (api_key or creds.get("FIRECRAWL_API_KEY") or "").strip()
        if not key:
            return {"ok": False, "detail": "FIRECRAWL_API_KEY is not set (or use OAuth MCP)."}
        try:
            resp = requests.get(
                "https://api.firecrawl.dev/v1/team/credit-usage",
                headers={"Authorization": f"Bearer {key}"},
                timeout=timeout,
            )
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "ok": True,
                    "detail": "Firecrawl API key verified (HTTP 200).",
                    "credit_usage": data,
                }
            return {"ok": False, "detail": redact_secrets(f"Firecrawl HTTP {resp.status_code}: {resp.text[:120]}", extra_secrets=[key])}
        except Exception as exc:
            return {"ok": False, "detail": redact_secrets(f"Firecrawl check failed: {exc}", extra_secrets=[key])}

    if provider_id == "hyperbrowser":
        key = (api_key or creds.get("HYPERBROWSER_API_KEY") or "").strip()
        if not key:
            return {"ok": False, "detail": "HYPERBROWSER_API_KEY is not set."}
        try:
            resp = requests.get(
                "https://app.hyperbrowser.ai/api/sessions",
                headers={"x-api-key": key},
                timeout=timeout,
            )
            if resp.status_code in {200, 404}:
                return {"ok": True, "detail": f"Hyperbrowser API key accepted (HTTP {resp.status_code})."}
            return {"ok": False, "detail": redact_secrets(f"Hyperbrowser HTTP {resp.status_code}: {resp.text[:120]}", extra_secrets=[key])}
        except Exception as exc:
            return {"ok": False, "detail": redact_secrets(f"Hyperbrowser check failed: {exc}", extra_secrets=[key])}

    return {"ok": False, "detail": f"Unsupported provider for REST check: {provider_id}"}
