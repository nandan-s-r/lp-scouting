"""Server-side public-web search and scraping router across Firecrawl, Tavily, Spider, and Hyperbrowser."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import threading
from typing import Any

import requests

from harness.budget import BudgetExceededError
from integrations.firecrawl_adapter import (
    canonicalize_url,
    classify_access_state,
    redact_secrets,
    scan_untrusted_text,
)


class WebProviderRouter:
    """Routes web search and page scraping across user-connected providers with shared caching."""

    def __init__(
        self,
        keys: dict[str, str],
        cache_dir: Path,
        credit_ledger: Any = None,
        source_registry: Any = None,
        budget_tracker: Any = None,
    ) -> None:
        self.keys = {k: v.strip() for k, v in keys.items() if v and v.strip()}
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.credit_ledger = credit_ledger
        self.source_registry = source_registry
        self.budget_tracker = budget_tracker
        self._lock = threading.Lock()
        self._url_cache: dict[str, dict[str, Any]] = {}
        self._search_cache: dict[str, dict[str, Any]] = {}

    def available_search_providers(self) -> list[str]:
        order = []
        if self.keys.get("TAVILY_API_KEY"):
            order.append("tavily")
        if self.keys.get("FIRECRAWL_API_KEY"):
            order.append("firecrawl")
        if self.keys.get("SPIDER_API_KEY"):
            order.append("spider")
        return order

    def available_scrape_providers(self) -> list[str]:
        order = []
        if self.keys.get("FIRECRAWL_API_KEY"):
            order.append("firecrawl")
        if self.keys.get("SPIDER_API_KEY"):
            order.append("spider")
        if self.keys.get("TAVILY_API_KEY"):
            order.append("tavily")
        if self.keys.get("HYPERBROWSER_API_KEY"):
            order.append("hyperbrowser")
        return order

    def _bill(self, provider_id: str, *, searches: int = 0, pages: int = 0, credits: int = 1, reported: bool = False) -> None:
        if self.budget_tracker is not None:
            self.budget_tracker.consume(
                searches=searches,
                pages=pages,
                credits=credits,
                credits_reported=reported,
                record_firecrawl_ledger=(provider_id == "firecrawl"),
            )
        if self.credit_ledger is not None and provider_id != "firecrawl":
            self.credit_ledger.record_provider_usage(
                provider_id,
                actual_reported=credits if reported else 0,
                estimated=0 if reported else credits,
            )

    def search(self, query: str, *, limit: int = 5) -> dict[str, Any]:
        q_key = hashlib.sha256(f"{query.strip().lower()}::{limit}".encode("utf-8")).hexdigest()
        with self._lock:
            if q_key in self._search_cache:
                cached = dict(self._search_cache[q_key])
                cached["cache_hit"] = True
                return cached

        providers = self.available_search_providers()
        if not providers:
            raise RuntimeError(
                "No search provider key configured. Add Firecrawl, Tavily, or Spider API key in Orbit Connections."
            )

        errors: list[str] = []
        for pid in providers:
            try:
                if pid == "tavily":
                    resp = requests.post(
                        "https://api.tavily.com/search",
                        json={
                            "api_key": self.keys["TAVILY_API_KEY"],
                            "query": query,
                            "max_results": limit,
                            "search_depth": "advanced",
                        },
                        timeout=20,
                    )
                    if resp.status_code != 200:
                        errors.append(f"tavily:{resp.status_code}")
                        continue
                    raw = resp.json()
                    self._bill("tavily", searches=1, credits=1, reported=False)
                    results = [
                        {
                            "title": redact_secrets(str(r.get("title") or "")),
                            "url": canonicalize_url(str(r.get("url") or "")),
                            "snippet": redact_secrets(str(r.get("content") or "")),
                            "untrusted_source": True,
                        }
                        for r in (raw.get("results") or [])
                    ]
                    out = {"provider": "tavily", "query": query, "results": results, "cache_hit": False}
                elif pid == "firecrawl":
                    resp = requests.post(
                        "https://api.firecrawl.dev/v1/search",
                        headers={"Authorization": f"Bearer {self.keys['FIRECRAWL_API_KEY']}", "Content-Type": "application/json"},
                        json={"query": query, "limit": limit},
                        timeout=45,
                    )
                    if resp.status_code != 200:
                        errors.append(f"firecrawl:{resp.status_code}")
                        continue
                    raw = resp.json()
                    self._bill("firecrawl", searches=1, credits=1, reported=False)
                    results = [
                        {
                            "title": redact_secrets(str(r.get("title") or "")),
                            "url": canonicalize_url(str(r.get("url") or "")),
                            "snippet": redact_secrets(str(r.get("description") or "")),
                            "untrusted_source": True,
                        }
                        for r in (raw.get("data") or [])
                    ]
                    out = {"provider": "firecrawl", "query": query, "results": results, "cache_hit": False}
                elif pid == "spider":
                    resp = requests.post(
                        "https://api.spider.cloud/search",
                        headers={"Authorization": f"Bearer {self.keys['SPIDER_API_KEY']}", "Content-Type": "application/json"},
                        json={"search": query, "num": limit},
                        timeout=25,
                    )
                    if resp.status_code != 200:
                        errors.append(f"spider:{resp.status_code}")
                        continue
                    raw = resp.json()
                    self._bill("spider", searches=1, credits=1, reported=False)
                    items = raw if isinstance(raw, list) else raw.get("content", raw.get("results", []))
                    results = [
                        {
                            "title": redact_secrets(str(r.get("title") or "")),
                            "url": canonicalize_url(str(r.get("url") or "")),
                            "snippet": redact_secrets(str(r.get("description") or r.get("content") or "")),
                            "untrusted_source": True,
                        }
                        for r in (items or [])
                        if isinstance(r, dict)
                    ]
                    out = {"provider": "spider", "query": query, "results": results, "cache_hit": False}
                else:
                    continue

                with self._lock:
                    self._search_cache[q_key] = out
                return out
            except BudgetExceededError:
                raise
            except Exception as exc:
                errors.append(f"{pid}:{exc}")

        raise RuntimeError("All configured search providers failed: " + "; ".join(errors))

    def scrape(self, url: str) -> dict[str, Any]:
        canon = canonicalize_url(url)
        if not canon:
            raise ValueError("Empty URL")
        with self._lock:
            if canon in self._url_cache:
                cached = dict(self._url_cache[canon])
                cached["cache_hit"] = True
                return cached

        providers = self.available_scrape_providers()
        if not providers:
            raise RuntimeError(
                "No scrape provider key configured. Add Firecrawl, Spider, Tavily, or Hyperbrowser key in Orbit Connections."
            )

        errors: list[str] = []
        for pid in providers:
            try:
                markdown = ""
                status_code = None
                reported_credits = None
                if pid == "firecrawl":
                    resp = requests.post(
                        "https://api.firecrawl.dev/v1/scrape",
                        headers={"Authorization": f"Bearer {self.keys['FIRECRAWL_API_KEY']}", "Content-Type": "application/json"},
                        json={"url": canon, "formats": ["markdown"], "onlyMainContent": True},
                        timeout=45,
                    )
                    status_code = resp.status_code
                    if resp.status_code == 200:
                        data = resp.json().get("data") or {}
                        markdown = str(data.get("markdown") or "")
                        reported_credits = (data.get("metadata") or {}).get("creditsUsed")
                elif pid == "spider":
                    resp = requests.post(
                        "https://api.spider.cloud/scrape",
                        headers={"Authorization": f"Bearer {self.keys['SPIDER_API_KEY']}", "Content-Type": "application/json"},
                        json={"url": canon, "return_format": "markdown"},
                        timeout=30,
                    )
                    status_code = resp.status_code
                    if resp.status_code == 200:
                        payload = resp.json()
                        item = payload[0] if isinstance(payload, list) and payload else payload
                        markdown = str((item or {}).get("content") or "")
                elif pid == "tavily":
                    resp = requests.post(
                        "https://api.tavily.com/extract",
                        json={"api_key": self.keys["TAVILY_API_KEY"], "urls": [canon]},
                        timeout=30,
                    )
                    status_code = resp.status_code
                    if resp.status_code == 200:
                        res = resp.json().get("results") or []
                        markdown = str(res[0].get("raw_content") or "") if res else ""
                elif pid == "hyperbrowser":
                    resp = requests.post(
                        "https://app.hyperbrowser.ai/api/scrape",
                        headers={"x-api-key": self.keys["HYPERBROWSER_API_KEY"], "Content-Type": "application/json"},
                        json={"url": canon, "scrapeOptions": {"formats": ["markdown"]}},
                        timeout=35,
                    )
                    status_code = resp.status_code
                    if resp.status_code == 200:
                        data = resp.json().get("data") or resp.json()
                        markdown = str(data.get("markdown") or "")
                else:
                    continue

                state = classify_access_state(markdown, status_code=status_code, content_len=len(markdown.strip()))
                if self.source_registry:
                    sid = self.source_registry.identify_source_for_url(canon)
                    if sid:
                        self.source_registry.record_access_outcome(sid, state)

                if state in {"login_required", "payment_required", "captcha_required", "blocked", "not_found"}:
                    errors.append(f"{pid}:{state}")
                    continue

                if markdown.strip():
                    self._bill(
                        pid,
                        pages=1,
                        credits=int(reported_credits) if isinstance(reported_credits, int) else 1,
                        reported=isinstance(reported_credits, int),
                    )
                    clean_md = redact_secrets(markdown)
                    doc_id = f"doc_{hashlib.sha256(f'{canon}::{clean_md[:400]}'.encode()).hexdigest()[:16]}"
                    out = {
                        "provider": pid,
                        "url": canon,
                        "document_id": doc_id,
                        "markdown": clean_md,
                        "access_state": state,
                        "injection_warnings": scan_untrusted_text(clean_md),
                        "untrusted_source": True,
                        "cache_hit": False,
                    }
                    with self._lock:
                        self._url_cache[canon] = out
                    return out
                errors.append(f"{pid}:empty")
            except BudgetExceededError:
                raise
            except Exception as exc:
                errors.append(f"{pid}:{exc}")

        return {
            "provider": None,
            "url": canon,
            "document_id": "",
            "markdown": "",
            "access_state": "blocked",
            "errors": errors,
            "cache_hit": False,
        }
