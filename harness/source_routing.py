"""Source-aware research routing, access-state tracking, and fallback selection."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from harness.state import _ProcessFileLock, atomic_write_json, read_json, utc_now


VALID_ACCESS_STATES = {
    "untested",
    "success",
    "partial",
    "login_required",
    "payment_required",
    "captcha_required",
    "blocked",
    "not_found",
    "transient_error",
}

RESTRICTED_STATES = {
    "login_required",
    "payment_required",
    "captcha_required",
    "blocked",
}

# Claim-specific priority ordering across source IDs
CLAIM_ROUTE_PRIORITIES: dict[str, list[str]] = {
    "discovery": ["industrial_ecosystems", "company_exchange_filings", "tracxn_public", "crunchbase_public", "media_professional_fo"],
    "corporate_identity": ["mca_public", "company_exchange_filings", "tracxn_public", "crunchbase_public"],
    "ownership": ["company_exchange_filings", "mca_public", "media_professional_fo", "tracxn_public"],
    "financials": ["company_exchange_filings", "media_professional_fo", "tracxn_public"],
    "liquidity": ["company_exchange_filings", "media_professional_fo", "crunchbase_public", "tracxn_public"],
    "investment_activity": ["media_professional_fo", "crunchbase_public", "tracxn_public", "company_exchange_filings"],
    "contact_profile": ["company_exchange_filings", "media_professional_fo"],
    "document_extraction": ["company_exchange_filings", "mca_public"],
}


@dataclass
class SourceRouteDecision:
    claim_category: str
    ordered_sources: list[dict[str, Any]]
    skipped_restricted_sources: list[dict[str, str]]


class SourceRegistry:
    """Manages registry/sources.json with process-safe access-state persistence."""

    def __init__(self, workspace_root: Path) -> None:
        self.workspace_root = workspace_root
        self.path = workspace_root / "registry" / "sources.json"
        self.lock_path = workspace_root / "registry" / ".sources.lock"

    def load(self) -> dict[str, Any]:
        data = read_json(self.path, {"schema_version": "1.0.0", "sources": {}})
        data.setdefault("sources", {})
        return data

    def identify_source_for_url(self, url: str) -> str | None:
        host = urlparse(url if "://" in url else f"https://{url}").netloc.lower()
        data = self.load()
        for sid, entry in data["sources"].items():
            for domain in entry.get("domains") or []:
                dom = domain.lower().lstrip("www.")
                if host == dom or host.endswith(f".{dom}") or dom in host:
                    return sid
        return None

    def record_access_outcome(
        self,
        source_id: str,
        access_state: str,
        *,
        restriction_note: str | None = None,
    ) -> dict[str, Any]:
        if access_state not in VALID_ACCESS_STATES:
            raise ValueError(f"Invalid access_state: {access_state}")
        with _ProcessFileLock(self.lock_path):
            data = self.load()
            entry = data["sources"].get(source_id)
            if entry is None:
                raise KeyError(f"Unknown source_id: {source_id}")
            entry["access_state"] = access_state
            entry["last_access_check"] = utc_now()
            if restriction_note:
                notes = list(entry.get("restrictions_encountered") or [])
                if restriction_note not in notes:
                    notes.append(restriction_note)
                entry["restrictions_encountered"] = notes
            data["last_updated"] = utc_now()
            atomic_write_json(self.path, data)
            return entry

    def route_for_claim(
        self,
        claim_category: str,
        *,
        run_blocked_sources: set[str] | None = None,
    ) -> SourceRouteDecision:
        """Return usable sources ordered for the claim type plus skipped restricted sources."""
        data = self.load()
        sources = data["sources"]
        priority_ids = CLAIM_ROUTE_PRIORITIES.get(
            claim_category, CLAIM_ROUTE_PRIORITIES["discovery"]
        )
        blocked_set = set(run_blocked_sources or set())

        usable: list[dict[str, Any]] = []
        skipped: list[dict[str, str]] = []
        seen: set[str] = set()

        def _append_with_fallback(sid: str) -> None:
            if sid in seen or sid not in sources:
                return
            seen.add(sid)
            entry = sources[sid]
            state = entry.get("access_state", "untested")
            if sid in blocked_set or state in RESTRICTED_STATES:
                skipped.append(
                    {
                        "source_id": sid,
                        "name": entry.get("name", sid),
                        "access_state": "blocked" if sid in blocked_set else state,
                        "fallback_route": str(entry.get("fallback_route") or ""),
                    }
                )
                fb = entry.get("fallback_route")
                if fb:
                    _append_with_fallback(fb)
            else:
                usable.append(entry)

        for sid in priority_ids:
            _append_with_fallback(sid)

        return SourceRouteDecision(
            claim_category=claim_category,
            ordered_sources=usable,
            skipped_restricted_sources=skipped,
        )
