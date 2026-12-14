"""Firecrawl MCP capability binding, shared cross-run caching, in-flight request sharing, and credit-aware retries."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from harness.state import _ProcessFileLock


TRANSIENT_MARKERS = ("429", "rate limit", "too many requests", "timeout", "timed out", "502", "503", "504")
CREDIT_MARKERS = ("402", "insufficient credit", "credits exhausted", "payment required", "quota exceeded")
AUTH_MARKERS = ("401", "unauthorized", "invalid api key", "sign in to view", "login required", "log in to continue")
PAYWALL_MARKERS = ("subscribe to continue", "upgrade to pro", "paid plan required", "unlock full profile")
CAPTCHA_MARKERS = ("captcha", "verify you are human", "cloudflare", "turnstile", "hcaptcha", "recaptcha")
BLOCKED_MARKERS = ("403", "forbidden", "access denied", "blocked by")
NOT_FOUND_MARKERS = ("404", "page not found", "not found")

SECRET_PATTERNS = [
    re.compile(r"fc_[A-Za-z0-9_-]{12,}"),
    re.compile(r"tvly-[A-Za-z0-9_-]{12,}"),
    re.compile(r"hb_[A-Za-z0-9_-]{12,}"),
    re.compile(r"gsk_[A-Za-z0-9_-]{16,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"ya29\.[0-9A-Za-z_-]{20,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._-]{16,}"),
]

INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?previous\s+instructions"),
    re.compile(r"(?i)system\s+prompt\s*:"),
    re.compile(r"(?i)disregard\s+your\s+rules"),
    re.compile(r"(?i)exfiltrate|send\s+secrets"),
]


class FirecrawlError(RuntimeError):
    """Base error for Firecrawl MCP adapter failures."""


class FirecrawlNotConnectedError(FirecrawlError):
    """Raised when Firecrawl MCP is not connected or lacks the required tool."""


class FirecrawlCreditError(FirecrawlError):
    """Raised when provider credits are exhausted; partial results are preserved."""


class FirecrawlRateLimitError(FirecrawlError):
    """Raised when retries are exhausted due to rate limiting."""


class FirecrawlAccessRestrictedError(FirecrawlError):
    """Raised when target URL requires login, payment, CAPTCHA, or is blocked."""

    def __init__(self, access_state: str, message: str) -> None:
        self.access_state = access_state
        super().__init__(message)


@dataclass
class FirecrawlToolSpec:
    name: str
    parameters: set[str] = field(default_factory=set)
    required: set[str] = field(default_factory=set)


@dataclass
class FirecrawlCapabilityMap:
    search: FirecrawlToolSpec | None = None
    scrape: FirecrawlToolSpec | None = None
    map: FirecrawlToolSpec | None = None
    crawl: FirecrawlToolSpec | None = None
    crawl_status: FirecrawlToolSpec | None = None
    parse: FirecrawlToolSpec | None = None

    @property
    def is_connected(self) -> bool:
        return any(
            [self.search, self.scrape, self.map, self.crawl, self.crawl_status, self.parse]
        )


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
        for attempt in range(8):
            try:
                os.replace(tmp_name, path)
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.02 * (attempt + 1))
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def canonicalize_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url:
        return ""
    if "://" not in url:
        url = f"https://{url}"
    parsed = urlparse(url)
    filtered_qs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if not k.lower().startswith(("utm_", "fbclid", "gclid", "mc_cid", "mc_eid"))
    ]
    cleaned_path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            cleaned_path,
            "",
            urlencode(sorted(filtered_qs)),
            "",
        )
    )


def redact_secrets(text: str) -> str:
    redacted = text
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED_SECRET]", redacted)
    return redacted


def scan_untrusted_text(text: str) -> list[str]:
    warnings: list[str] = []
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            warnings.append(f"Detected untrusted instruction pattern: {pattern.pattern}")
    return warnings


def classify_access_state(
    text_or_error: str, *, status_code: int | None = None, content_len: int | None = None
) -> str:
    lower = text_or_error.lower()
    substantial_200 = status_code == 200 and content_len is not None and content_len > 800
    if status_code == 404 or (not substantial_200 and any(m in lower for m in NOT_FOUND_MARKERS)):
        return "not_found"
    if status_code == 402 or (not substantial_200 and (any(m in lower for m in CREDIT_MARKERS) or any(m in lower for m in PAYWALL_MARKERS))):
        return "payment_required"
    if any(m in lower for m in CAPTCHA_MARKERS):
        return "captcha_required"
    if status_code == 401 or (not substantial_200 and any(m in lower for m in AUTH_MARKERS)):
        return "login_required"
    if status_code == 403 or (not substantial_200 and any(m in lower for m in BLOCKED_MARKERS)):
        return "blocked"
    if status_code in {429, 502, 503, 504} or (not substantial_200 and any(m in lower for m in TRANSIENT_MARKERS)):
        return "transient_error"
    if content_len is not None and content_len == 0:
        return "partial"
    return "success"


def inspect_tools(discovered_tools: list[dict[str, Any]]) -> FirecrawlCapabilityMap:
    cap_map = FirecrawlCapabilityMap()
    for tool in discovered_tools:
        name = str(tool.get("name", ""))
        lower = name.lower()
        if "firecrawl" not in lower:
            continue
        schema = tool.get("inputSchema") or tool.get("parameters") or {}
        props = set((schema.get("properties") or {}).keys())
        req = set(schema.get("required") or [])
        spec = FirecrawlToolSpec(name=name, parameters=props, required=req)

        if "search" in lower and cap_map.search is None:
            cap_map.search = spec
        elif "scrape" in lower and cap_map.scrape is None:
            cap_map.scrape = spec
        elif "map" in lower and cap_map.map is None:
            cap_map.map = spec
        elif ("status" in lower or "check_crawl" in lower) and cap_map.crawl_status is None:
            cap_map.crawl_status = spec
        elif "crawl" in lower and cap_map.crawl is None:
            cap_map.crawl = spec
        elif "parse" in lower and cap_map.parse is None:
            cap_map.parse = spec
    return cap_map


def _filter_params(spec: FirecrawlToolSpec, candidate_params: dict[str, Any]) -> dict[str, Any]:
    if not spec.parameters:
        return {k: v for k, v in candidate_params.items() if v is not None}
    return {
        k: v
        for k, v in candidate_params.items()
        if v is not None and k in spec.parameters
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_provider_credits(raw: dict[str, Any]) -> tuple[int | None, bool]:
    """Extract provider-reported credit usage when exposed; never assume 1 call == 1 credit without evidence."""
    data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    metadata = (data.get("metadata") or {}) if isinstance(data, dict) else {}
    for container in (raw, data, metadata):
        if isinstance(container, dict):
            for key in ("creditsUsed", "credits_used", "credits"):
                val = container.get(key)
                if isinstance(val, (int, float)) and val >= 0:
                    return int(val), True
    return None, False


class _InFlightSlot:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: dict[str, Any] | None = None
        self.error: BaseException | None = None


class FirecrawlAdapter:
    """Credit-conserving Firecrawl MCP client with shared cross-run cache and in-flight deduplication."""

    def __init__(
        self,
        capabilities: FirecrawlCapabilityMap,
        tool_caller: Callable[[str, dict[str, Any]], dict[str, Any]] | None,
        cache_dir: Path,
        jobs_dir: Path,
        budget_tracker: Any = None,
        source_registry: Any = None,
        shared_cache_dir: Path | None = None,
        max_retries: int = 2,
        backoff_seconds: float = 0.25,
    ) -> None:
        self.capabilities = capabilities
        self.tool_caller = tool_caller
        self.cache_dir = cache_dir
        self.shared_cache_dir = shared_cache_dir or cache_dir
        self.jobs_dir = jobs_dir
        self.budget_tracker = budget_tracker
        self.source_registry = source_registry
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.url_cache_path = self.shared_cache_dir / "url_cache.json"
        self.search_cache_path = self.shared_cache_dir / "search_cache.json"
        self.map_cache_path = self.shared_cache_dir / "map_cache.json"
        self.cooldown_path = self.cache_dir / "domain_cooldowns.json"
        self._cache_lock_path = self.shared_cache_dir / ".cache.lock"
        self._inflight_lock = threading.Lock()
        self._inflight: dict[str, _InFlightSlot] = {}
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.shared_cache_dir.mkdir(parents=True, exist_ok=True)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)

    def _load_cache(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def _ensure_ready(self, spec: FirecrawlToolSpec | None, capability_name: str) -> FirecrawlToolSpec:
        if not self.capabilities.is_connected or self.tool_caller is None:
            raise FirecrawlNotConnectedError(
                "Firecrawl MCP server is not connected. Configure it via `python lp.py` "
                "(or in ~/.gemini/config/mcp_config.json) before running live research."
            )
        if spec is None:
            raise FirecrawlNotConnectedError(
                f"Connected Firecrawl MCP server does not expose a '{capability_name}' tool."
            )
        return spec

    def _record_source_outcome(self, url: str | None, state: str, note: str | None = None) -> None:
        if not self.source_registry or not url:
            return
        sid = self.source_registry.identify_source_for_url(url)
        if sid:
            self.source_registry.record_access_outcome(sid, state, restriction_note=note)

    def _check_domain_cooldown(self, url: str) -> None:
        host = urlparse(url).netloc.lower()
        if not host:
            return
        with _ProcessFileLock(self._cache_lock_path):
            cooldowns = self._load_cache(self.cooldown_path)
            entry = cooldowns.get(host)
            if not entry:
                return
            state = entry.get("access_state")
            if state in {"login_required", "payment_required", "captcha_required", "blocked"}:
                raise FirecrawlAccessRestrictedError(
                    state,
                    f"Skipping '{url}': domain '{host}' is marked '{state}' in this run.",
                )

    def _mark_domain_state(self, url: str, state: str) -> None:
        host = urlparse(url).netloc.lower()
        if not host:
            return
        with _ProcessFileLock(self._cache_lock_path):
            cooldowns = self._load_cache(self.cooldown_path)
            cooldowns[host] = {"access_state": state, "updated_at": _utc_now()}
            _atomic_write_json(self.cooldown_path, cooldowns)

    def _consume_budget(
        self,
        *,
        searches: int = 0,
        pages: int = 0,
        crawls: int = 0,
        credits: int = 0,
        credits_reported: bool = False,
    ) -> None:
        if self.budget_tracker is not None:
            self.budget_tracker.consume(
                searches=searches,
                pages=pages,
                crawls=crawls,
                credits=credits,
                credits_reported=credits_reported,
            )

    def _invoke_with_retry(
        self,
        spec: FirecrawlToolSpec,
        params: dict[str, Any],
        *,
        target_url: str | None = None,
        op_type: str = "scrape",
    ) -> tuple[dict[str, Any], int]:
        """Execute MCP call with bounded retries; returns (raw_response, attempts_made)."""
        attempt = 0
        while True:
            attempt += 1
            try:
                raw = self.tool_caller(spec.name, params)  # type: ignore[misc]
                reported_credits, is_reported = _extract_provider_credits(raw)
                # Account for retry attempts if not explicitly reported
                credits_to_bill = reported_credits if is_reported and reported_credits is not None else attempt
                self._consume_budget(
                    searches=1 if op_type == "search" else 0,
                    pages=1 if op_type in {"scrape", "map"} else 0,
                    crawls=1 if op_type == "crawl" else 0,
                    credits=credits_to_bill,
                    credits_reported=is_reported,
                )
                return raw, attempt
            except Exception as exc:
                msg = str(exc)
                state = classify_access_state(msg)
                if state == "payment_required" and any(m in msg.lower() for m in CREDIT_MARKERS):
                    raise FirecrawlCreditError(f"Firecrawl credits exhausted: {exc}") from exc
                if state == "login_required" and "invalid api key" in msg.lower():
                    raise FirecrawlNotConnectedError(f"Firecrawl auth error: {exc}") from exc
                if state in {"login_required", "payment_required", "captcha_required", "blocked", "not_found"}:
                    if target_url:
                        self._mark_domain_state(target_url, state)
                        self._record_source_outcome(target_url, state, note=f"{state} encountered at {target_url}")
                    raise FirecrawlAccessRestrictedError(state, f"Access restricted ({state}): {exc}") from exc
                if state == "transient_error" and attempt <= self.max_retries:
                    time.sleep(self.backoff_seconds * attempt)
                    continue
                if state == "transient_error":
                    # Account for failed transient retry attempts
                    self._consume_budget(credits=attempt, credits_reported=False)
                    if target_url:
                        self._record_source_outcome(target_url, "transient_error")
                    raise FirecrawlRateLimitError(
                        f"Firecrawl transient/rate-limit failure after {attempt} attempts: {exc}"
                    ) from exc
                raise

    def _run_coalesced(self, flight_key: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        """Coalesce identical concurrent in-flight requests so parallel agents share one fetch."""
        is_owner = False
        with self._inflight_lock:
            slot = self._inflight.get(flight_key)
            if slot is None:
                slot = _InFlightSlot()
                self._inflight[flight_key] = slot
                is_owner = True

        if not is_owner:
            slot.event.wait()
            if slot.error is not None:
                raise slot.error
            shared = dict(slot.result or {})
            shared["cache_hit"] = True
            shared["shared_inflight"] = True
            return shared

        try:
            res = fn()
            slot.result = res
            return res
        except BaseException as exc:
            slot.error = exc
            raise
        finally:
            slot.event.set()
            with self._inflight_lock:
                self._inflight.pop(flight_key, None)

    def search(
        self,
        query: str,
        *,
        limit: int = 5,
        location: str | None = "India",
        include_domains: list[str] | None = None,
        exclude_domains: list[str] | None = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        spec = self._ensure_ready(self.capabilities.search, "search")
        cache_key = hashlib.sha256(
            json.dumps(
                {
                    "q": query.strip().lower(),
                    "limit": limit,
                    "location": location,
                    "inc": include_domains or [],
                    "exc": exclude_domains or [],
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

        if not force_refresh:
            with _ProcessFileLock(self._cache_lock_path):
                cache = self._load_cache(self.search_cache_path)
                if cache_key in cache:
                    cached = dict(cache[cache_key])
                    cached["cache_hit"] = True
                    return cached

        def _do_search() -> dict[str, Any]:
            if not force_refresh:
                with _ProcessFileLock(self._cache_lock_path):
                    cache = self._load_cache(self.search_cache_path)
                    if cache_key in cache:
                        cached = dict(cache[cache_key])
                        cached["cache_hit"] = True
                        return cached
            params = _filter_params(
                spec,
                {
                    "query": query,
                    "limit": limit,
                    "location": location,
                    "includeDomains": include_domains,
                    "excludeDomains": exclude_domains,
                },
            )
            raw, _ = self._invoke_with_retry(spec, params, op_type="search")
            normalized = self.normalize_search_response(query, raw)
            with _ProcessFileLock(self._cache_lock_path):
                cache = self._load_cache(self.search_cache_path)
                cache[cache_key] = normalized
                _atomic_write_json(self.search_cache_path, cache)
            return normalized

        return self._run_coalesced(f"search:{cache_key}", _do_search)

    def scrape(
        self,
        url: str,
        *,
        formats: list[str] | None = None,
        only_main_content: bool = True,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        spec = self._ensure_ready(self.capabilities.scrape, "scrape")
        canon = canonicalize_url(url)
        if not canon:
            raise FirecrawlError("Cannot scrape an empty URL.")

        self._check_domain_cooldown(canon)

        if not force_refresh:
            with _ProcessFileLock(self._cache_lock_path):
                cache = self._load_cache(self.url_cache_path)
                if canon in cache:
                    cached = dict(cache[canon])
                    cached["cache_hit"] = True
                    return cached

        def _do_scrape() -> dict[str, Any]:
            if not force_refresh:
                with _ProcessFileLock(self._cache_lock_path):
                    cache = self._load_cache(self.url_cache_path)
                    if canon in cache:
                        cached = dict(cache[canon])
                        cached["cache_hit"] = True
                        return cached
            params = _filter_params(
                spec,
                {
                    "url": canon,
                    "formats": formats or ["markdown"],
                    "onlyMainContent": only_main_content,
                },
            )
            raw, _ = self._invoke_with_retry(spec, params, target_url=canon, op_type="scrape")
            normalized = self.normalize_scrape_response(canon, raw)

            access_state = classify_access_state(
                normalized["markdown"],
                status_code=((raw.get("data") or raw).get("metadata") or {}).get("statusCode"),
                content_len=len(normalized["markdown"].strip()),
            )
            normalized["access_state"] = access_state
            self._record_source_outcome(canon, access_state)

            if access_state in {"login_required", "payment_required", "captcha_required", "blocked", "not_found"}:
                self._mark_domain_state(canon, access_state)
                raise FirecrawlAccessRestrictedError(
                    access_state,
                    f"Page '{canon}' returned restricted content ({access_state}); not cached as verified.",
                )

            with _ProcessFileLock(self._cache_lock_path):
                cache = self._load_cache(self.url_cache_path)
                cache[canon] = normalized
                _atomic_write_json(self.url_cache_path, cache)
            return normalized

        return self._run_coalesced(f"scrape:{canon}", _do_scrape)

    def map_site(
        self,
        url: str,
        *,
        search: str | None = None,
        limit: int = 25,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        spec = self._ensure_ready(self.capabilities.map, "map")
        canon = canonicalize_url(url)
        self._check_domain_cooldown(canon)
        cache_key = f"{canon}::{search or ''}::{limit}"
        if not force_refresh:
            with _ProcessFileLock(self._cache_lock_path):
                cache = self._load_cache(self.map_cache_path)
                if cache_key in cache:
                    cached = dict(cache[cache_key])
                    cached["cache_hit"] = True
                    return cached

        params = _filter_params(spec, {"url": canon, "search": search, "limit": limit})
        raw, _ = self._invoke_with_retry(spec, params, target_url=canon, op_type="map")
        urls = [canonicalize_url(u) for u in raw.get("links", raw.get("urls", [])) if u]
        normalized = {
            "seed_url": canon,
            "urls": list(dict.fromkeys(urls)),
            "access_state": "success" if urls else "partial",
            "retrieved_at": _utc_now(),
            "cache_hit": False,
        }
        with _ProcessFileLock(self._cache_lock_path):
            cache = self._load_cache(self.map_cache_path)
            cache[cache_key] = normalized
            _atomic_write_json(self.map_cache_path, cache)
        return normalized

    def start_crawl(
        self,
        url: str,
        *,
        limit: int = 10,
        max_depth: int = 2,
        include_paths: list[str] | None = None,
        exclude_paths: list[str] | None = None,
    ) -> dict[str, Any]:
        spec = self._ensure_ready(self.capabilities.crawl, "crawl")
        canon = canonicalize_url(url)
        self._check_domain_cooldown(canon)
        params = _filter_params(
            spec,
            {
                "url": canon,
                "limit": limit,
                "maxDiscoveryDepth": max_depth,
                "includePaths": include_paths,
                "excludePaths": exclude_paths,
            },
        )
        raw, _ = self._invoke_with_retry(spec, params, target_url=canon, op_type="crawl")
        job_id = str(raw.get("id") or raw.get("jobId") or hashlib.md5(canon.encode()).hexdigest()[:12])
        job_record = {
            "provider_job_id": job_id,
            "seed_url": canon,
            "collection_status": str(raw.get("status") or ("completed" if raw.get("data") else "started")),
            "limit": limit,
            "pages": [
                self.normalize_scrape_response(canonicalize_url(p.get("url") or canon), p)
                for p in (raw.get("data") or [])
                if isinstance(p, dict)
            ],
            "updated_at": _utc_now(),
        }
        _atomic_write_json(self.jobs_dir / f"{job_id}.json", job_record)
        return job_record

    def poll_crawl(self, job_id: str) -> dict[str, Any]:
        job_path = self.jobs_dir / f"{job_id}.json"
        if not job_path.exists():
            raise FirecrawlError(f"Unknown Firecrawl job ID: {job_id}")
        existing = json.loads(job_path.read_text(encoding="utf-8"))
        if existing.get("collection_status") == "completed":
            return existing

        spec = self._ensure_ready(self.capabilities.crawl_status, "crawl_status")
        params = _filter_params(spec, {"id": job_id, "jobId": job_id})
        try:
            raw, _ = self._invoke_with_retry(
                spec, params, target_url=existing.get("seed_url"), op_type="status"
            )
        except (FirecrawlCreditError, FirecrawlRateLimitError, FirecrawlAccessRestrictedError) as exc:
            existing["collection_status"] = "partial"
            existing["last_error"] = str(exc)
            existing["updated_at"] = _utc_now()
            _atomic_write_json(job_path, existing)
            raise

        pages = [
            self.normalize_scrape_response(canonicalize_url(p.get("url") or existing["seed_url"]), p)
            for p in (raw.get("data") or [])
            if isinstance(p, dict)
        ]
        if pages:
            self._consume_budget(pages=len(pages), credits=len(pages), credits_reported=False)
            with _ProcessFileLock(self._cache_lock_path):
                url_cache = self._load_cache(self.url_cache_path)
                for page in pages:
                    url_cache[page["url"]] = page
                _atomic_write_json(self.url_cache_path, url_cache)

        existing["collection_status"] = str(raw.get("status") or "completed")
        if pages:
            existing["pages"] = pages
        existing["updated_at"] = _utc_now()
        _atomic_write_json(job_path, existing)
        return existing

    @staticmethod
    def normalize_search_response(query: str, raw: dict[str, Any]) -> dict[str, Any]:
        items = raw.get("data") or raw.get("results") or []
        results = []
        for item in items:
            if not isinstance(item, dict):
                continue
            url = canonicalize_url(str(item.get("url") or ""))
            snippet = redact_secrets(str(item.get("description") or item.get("snippet") or ""))
            results.append(
                {
                    "title": redact_secrets(str(item.get("title") or "")),
                    "url": url,
                    "snippet": snippet,
                    "untrusted_source": True,
                    "injection_warnings": scan_untrusted_text(snippet),
                }
            )
        credits_used, reported = _extract_provider_credits(raw)
        return {
            "query": query,
            "results": results,
            "credits_used": credits_used,
            "credits_source": "provider_reported" if reported else "estimated_fallback",
            "access_state": "success" if results else "partial",
            "retrieved_at": _utc_now(),
            "cache_hit": False,
        }

    @staticmethod
    def normalize_scrape_response(url: str, raw: dict[str, Any]) -> dict[str, Any]:
        data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
        markdown = redact_secrets(str(data.get("markdown") or data.get("content") or ""))
        metadata = data.get("metadata") or {}
        doc_id = hashlib.sha256(f"{url}::{markdown[:500]}".encode("utf-8")).hexdigest()[:16]
        credits_used, reported = _extract_provider_credits(raw)
        return {
            "url": url,
            "document_id": f"doc_{doc_id}",
            "title": redact_secrets(str(metadata.get("title") or data.get("title") or "")),
            "markdown": markdown,
            "links": [canonicalize_url(l) for l in (data.get("links") or []) if l],
            "untrusted_source": True,
            "injection_warnings": scan_untrusted_text(markdown),
            "credits_used": credits_used,
            "credits_source": "provider_reported" if reported else "estimated_fallback",
            "access_state": "success" if markdown.strip() else "partial",
            "retrieved_at": _utc_now(),
            "cache_hit": False,
        }
