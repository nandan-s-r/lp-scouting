"""Multi-provider contact enrichment router (Apollo, SignalHire, ContactOut, Lusha).

Provides lightweight API key verification, concurrent people enrichment via
`ThreadPoolExecutor`, strict provenance tracking, and secret redaction.
Never invents or fabricates contact data.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import re
from typing import Any

import requests

from integrations.firecrawl_adapter import redact_secrets as _base_redact_secrets

ENRICHMENT_PROVIDERS: tuple[str, ...] = ("apollo", "signalhire", "contactout", "lusha")

ENRICHMENT_ENV_MAP: dict[str, str] = {
    "apollo": "APOLLO_API_KEY",
    "signalhire": "SIGNALHIRE_API_KEY",
    "contactout": "CONTACTOUT_API_KEY",
    "lusha": "LUSHA_API_KEY",
}


def redact_secrets(text: str, *, extra_secrets: list[str] | None = None) -> str:
    """Redact known secret patterns plus any explicit caller-supplied secrets."""
    redacted = _base_redact_secrets(str(text))
    if extra_secrets:
        for secret in extra_secrets:
            if secret:
                redacted = redacted.replace(secret, "[REDACTED_SECRET]")
    return redacted


def _split_name(full_name: str) -> tuple[str, str]:
    parts = [part for part in (full_name or "").strip().split() if part]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def _dedupe_emails(values: list[str | None]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in values:
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if not cleaned or "@" not in cleaned:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def _dedupe_phones(values: list[str | None]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in values:
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if not cleaned:
            continue
        norm = re.sub(r"[\s().-]", "", cleaned)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        result.append(cleaned)
    return result


def _dedupe_strings(values: list[str | None]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in values:
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _extract_email_entries(value: Any) -> list[str]:
    out: list[str] = []
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for key in ("email", "address", "value", "work_email", "personal_email"):
            candidate = value.get(key)
            if isinstance(candidate, str):
                out.append(candidate)
    elif isinstance(value, list):
        for item in value:
            out.extend(_extract_email_entries(item))
    return out


def _extract_phone_entries(value: Any) -> list[str]:
    out: list[str] = []
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for key in (
            "raw_number",
            "sanitized_number",
            "internationalNumber",
            "localizedNumber",
            "number",
            "rawNumber",
            "phone",
            "value",
        ):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                out.append(candidate)
                break
    elif isinstance(value, list):
        for item in value:
            out.extend(_extract_phone_entries(item))
    return out


def _looks_like_linkedin(value: Any) -> str | None:
    if isinstance(value, str) and "linkedin.com/" in value.lower():
        return value.strip()
    return None


def verify_enrichment_key(
    provider: str,
    api_key: str,
    *,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Perform a minimal authentication check for an enrichment provider key."""
    prov = (provider or "").strip().lower()
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "provider": prov, "detail": "API key not configured."}

    try:
        if prov == "apollo":
            resp = requests.get(
                "https://api.apollo.io/api/v1/auth/health",
                headers={"X-Api-Key": key, "Cache-Control": "no-cache"},
                timeout=timeout,
            )
            if resp.status_code in {404, 405}:
                resp = requests.post(
                    "https://api.apollo.io/api/v1/people/match",
                    headers={
                        "X-Api-Key": key,
                        "Content-Type": "application/json",
                        "Cache-Control": "no-cache",
                    },
                    json={"name": "Health Check"},
                    timeout=timeout,
                )
            if resp.status_code in {401, 403}:
                return {"ok": False, "provider": prov, "detail": "Invalid Apollo API key"}
            if resp.status_code in {200, 422}:
                return {
                    "ok": True,
                    "provider": prov,
                    "detail": f"Apollo API key authenticated (HTTP {resp.status_code}).",
                }
            return {
                "ok": False,
                "provider": prov,
                "detail": redact_secrets(
                    f"Apollo HTTP {resp.status_code}: {resp.text[:160]}",
                    extra_secrets=[key],
                ),
            }

        if prov == "signalhire":
            resp = requests.get(
                "https://www.signalhire.com/api/v1/credits",
                headers={"apikey": key},
                timeout=timeout,
            )
            if resp.status_code in {404, 405}:
                resp = requests.post(
                    "https://www.signalhire.com/api/v1/candidate/search",
                    headers={"apikey": key, "Content-Type": "application/json"},
                    json={"items": []},
                    timeout=timeout,
                )
            if resp.status_code in {401, 403}:
                return {"ok": False, "provider": prov, "detail": "Invalid SignalHire API key"}
            if resp.status_code in {200, 400, 422}:
                return {"ok": True, "provider": prov, "detail": "SignalHire API key authenticated."}
            return {
                "ok": False,
                "provider": prov,
                "detail": redact_secrets(
                    f"SignalHire HTTP {resp.status_code}: {resp.text[:160]}",
                    extra_secrets=[key],
                ),
            }

        if prov == "contactout":
            resp = requests.get(
                "https://api.contactout.com/v1/people/linkedin?profile=https://www.linkedin.com/in/example",
                headers={"token": key},
                timeout=timeout,
            )
            if resp.status_code in {401, 403}:
                return {"ok": False, "provider": prov, "detail": "Invalid ContactOut API token"}
            if resp.status_code in {200, 400, 404, 422}:
                return {"ok": True, "provider": prov, "detail": "ContactOut token accepted."}
            return {
                "ok": False,
                "provider": prov,
                "detail": redact_secrets(
                    f"ContactOut HTTP {resp.status_code}: {resp.text[:160]}",
                    extra_secrets=[key],
                ),
            }

        if prov == "lusha":
            resp = requests.post(
                "https://api.lusha.com/v3/contacts/search-and-enrich",
                headers={"api_key": key, "Content-Type": "application/json"},
                json={"contacts": []},
                timeout=timeout,
            )
            if resp.status_code in {401, 403}:
                return {"ok": False, "provider": prov, "detail": "Invalid Lusha API key"}
            if resp.status_code in {200, 400, 422}:
                return {"ok": True, "provider": prov, "detail": "Lusha API key accepted."}
            return {
                "ok": False,
                "provider": prov,
                "detail": redact_secrets(
                    f"Lusha HTTP {resp.status_code}: {resp.text[:160]}",
                    extra_secrets=[key],
                ),
            }

        return {
            "ok": False,
            "provider": prov,
            "detail": f"Unsupported enrichment provider: {provider}",
        }
    except Exception as exc:
        return {
            "ok": False,
            "provider": prov,
            "detail": redact_secrets(str(exc), extra_secrets=[key]),
        }


def merge_enrichment_into_contact(
    contact: dict[str, Any],
    prospect: dict[str, Any],
    enrichment: dict[str, Any],
) -> dict[str, Any]:
    """Merge deduplicated enrichment outputs onto `contact` and mirror primary fields onto `prospect`."""
    merged_emails = _dedupe_emails(
        [
            contact.get("email"),
            *(contact.get("all_emails") or []),
            *(enrichment.get("emails") or []),
        ]
    )
    merged_phones = _dedupe_phones(
        [
            contact.get("phone"),
            *(contact.get("all_phones") or []),
            *(enrichment.get("phones") or []),
        ]
    )
    merged_sources = _dedupe_strings(
        [
            *(contact.get("enrichment_sources") or []),
            *(enrichment.get("sources") or []),
        ]
    )
    linkedin = contact.get("linkedin") or enrichment.get("linkedin_url") or None

    contact["all_emails"] = merged_emails
    contact["email"] = merged_emails[0] if merged_emails else contact.get("email")
    contact["all_phones"] = merged_phones
    contact["phone"] = merged_phones[0] if merged_phones else contact.get("phone")
    if linkedin:
        contact["linkedin"] = linkedin
    contact["enrichment_sources"] = merged_sources
    if not contact.get("exact_source") and merged_sources:
        contact["exact_source"] = ", ".join(merged_sources)

    if contact.get("email"):
        prospect["professional_email"] = contact["email"]
    if contact.get("phone"):
        prospect["professional_phone"] = contact["phone"]
    if contact.get("linkedin"):
        prospect["professional_linkedin"] = contact["linkedin"]

    return contact


class ContactEnrichmentRouter:
    """Concurrent multi-provider contact enrichment router."""

    merge_enrichment_into_contact = staticmethod(merge_enrichment_into_contact)

    def __init__(self, keys: dict[str, str] | None, *, timeout: float = 15.0) -> None:
        raw_keys = keys or {}
        resolved: dict[str, str] = {}
        for provider in ENRICHMENT_PROVIDERS:
            env_name = ENRICHMENT_ENV_MAP[provider]
            candidate = raw_keys.get(provider) or raw_keys.get(env_name) or ""
            cleaned = candidate.strip() if isinstance(candidate, str) else ""
            if cleaned:
                resolved[provider] = cleaned
        self._keys = resolved
        self.timeout = timeout

    def available_providers(self) -> list[str]:
        """Return configured enrichment provider IDs in canonical priority order."""
        return [provider for provider in ENRICHMENT_PROVIDERS if provider in self._keys]

    def enrich_person(
        self,
        *,
        full_name: str,
        company_name: str = "",
        linkedin_url: str | None = None,
        existing_email: str | None = None,
        existing_phone: str | None = None,
    ) -> dict[str, Any]:
        """Query all configured enrichment providers in parallel and merge results."""
        providers = self.available_providers()
        results_by_provider: dict[str, dict[str, Any]] = {}

        if providers:
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = {
                    provider: pool.submit(
                        self._run_provider,
                        provider,
                        full_name=full_name,
                        company_name=company_name,
                        linkedin_url=linkedin_url,
                        existing_email=existing_email,
                        existing_phone=existing_phone,
                    )
                    for provider in providers
                }
                for provider, future in futures.items():
                    key = self._keys[provider]
                    try:
                        results_by_provider[provider] = future.result()
                    except Exception as exc:
                        results_by_provider[provider] = {
                            "provider": provider,
                            "ok": False,
                            "source": provider,
                            "emails": [],
                            "phones": [],
                            "linkedin_url": None,
                            "error": redact_secrets(str(exc), extra_secrets=[key]),
                        }

        all_emails: list[str | None] = [existing_email]
        all_phones: list[str | None] = [existing_phone]
        resolved_linkedin: str | None = linkedin_url.strip() if isinstance(linkedin_url, str) and linkedin_url.strip() else None
        provider_results: list[dict[str, Any]] = []
        sources: list[str] = []
        errors: list[dict[str, str]] = []

        for provider in providers:
            res = results_by_provider[provider]
            provider_results.append(res)
            if res.get("ok"):
                p_emails = res.get("emails") or []
                p_phones = res.get("phones") or []
                p_linkedin = res.get("linkedin_url")
                all_emails.extend(p_emails)
                all_phones.extend(p_phones)
                if not resolved_linkedin and p_linkedin:
                    resolved_linkedin = p_linkedin
                if (p_emails or p_phones or p_linkedin) and res.get("source"):
                    sources.append(str(res["source"]))
            elif res.get("error"):
                errors.append({"provider": provider, "error": str(res["error"])})

        return {
            "emails": _dedupe_emails(all_emails),
            "phones": _dedupe_phones(all_phones),
            "linkedin_url": resolved_linkedin,
            "provider_results": provider_results,
            "sources": _dedupe_strings(sources),
            "errors": errors,
        }

    def _run_provider(
        self,
        provider: str,
        *,
        full_name: str,
        company_name: str,
        linkedin_url: str | None,
        existing_email: str | None,
        existing_phone: str | None,
    ) -> dict[str, Any]:
        if provider == "apollo":
            return self._enrich_apollo(
                full_name=full_name,
                company_name=company_name,
                linkedin_url=linkedin_url,
                existing_email=existing_email,
            )
        if provider == "signalhire":
            return self._enrich_signalhire(
                full_name=full_name,
                company_name=company_name,
                linkedin_url=linkedin_url,
                existing_email=existing_email,
                existing_phone=existing_phone,
            )
        if provider == "contactout":
            return self._enrich_contactout(
                full_name=full_name,
                company_name=company_name,
                linkedin_url=linkedin_url,
            )
        if provider == "lusha":
            return self._enrich_lusha(
                full_name=full_name,
                company_name=company_name,
                linkedin_url=linkedin_url,
            )
        return {
            "provider": provider,
            "ok": False,
            "source": provider,
            "emails": [],
            "phones": [],
            "linkedin_url": None,
            "error": f"Unsupported provider: {provider}",
        }

    def _enrich_apollo(
        self,
        *,
        full_name: str,
        company_name: str,
        linkedin_url: str | None,
        existing_email: str | None,
    ) -> dict[str, Any]:
        key = self._keys["apollo"]
        source = "apollo.io/people/match"
        first_name, last_name = _split_name(full_name)
        payload: dict[str, Any] = {
            "first_name": first_name,
            "last_name": last_name,
            "name": full_name.strip(),
            "reveal_personal_emails": True,
            "reveal_phone_number": True,
        }
        if company_name.strip():
            payload["organization_name"] = company_name.strip()
        if linkedin_url and linkedin_url.strip():
            payload["linkedin_url"] = linkedin_url.strip()
        if existing_email and existing_email.strip():
            payload["email"] = existing_email.strip()

        try:
            resp = requests.post(
                "https://api.apollo.io/api/v1/people/match",
                headers={
                    "X-Api-Key": key,
                    "Content-Type": "application/json",
                    "Cache-Control": "no-cache",
                },
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code >= 400:
                return {
                    "provider": "apollo",
                    "ok": False,
                    "source": source,
                    "emails": [],
                    "phones": [],
                    "linkedin_url": None,
                    "error": redact_secrets(
                        f"Apollo HTTP {resp.status_code}: {resp.text[:160]}",
                        extra_secrets=[key],
                    ),
                }
            data = resp.json() if resp.content else {}
            person = data.get("person") if isinstance(data, dict) else None
            if not isinstance(person, dict):
                person = {}

            emails = _dedupe_emails(
                [
                    person.get("email"),
                    *_extract_email_entries(person.get("personal_emails")),
                ]
            )
            phones = _dedupe_phones(
                [
                    *_extract_phone_entries(person.get("phone_numbers")),
                    *_extract_phone_entries(person.get("phone")),
                ]
            )
            li_url = _looks_like_linkedin(person.get("linkedin_url"))
            return {
                "provider": "apollo",
                "ok": True,
                "source": source,
                "emails": emails,
                "phones": phones,
                "linkedin_url": li_url,
                "error": None,
            }
        except Exception as exc:
            return {
                "provider": "apollo",
                "ok": False,
                "source": source,
                "emails": [],
                "phones": [],
                "linkedin_url": None,
                "error": redact_secrets(str(exc), extra_secrets=[key]),
            }

    def _enrich_signalhire(
        self,
        *,
        full_name: str,
        company_name: str,
        linkedin_url: str | None,
        existing_email: str | None,
        existing_phone: str | None,
    ) -> dict[str, Any]:
        key = self._keys["signalhire"]
        source = "signalhire.com/candidate/search"
        items = [
            value.strip()
            for value in (linkedin_url, existing_email, existing_phone)
            if isinstance(value, str) and value.strip()
        ]
        payload: dict[str, Any] = {}
        if items:
            payload["items"] = items
        if full_name.strip():
            payload["fullName"] = full_name.strip()
        if company_name.strip():
            payload["currentCompany"] = company_name.strip()

        try:
            resp = requests.post(
                "https://www.signalhire.com/api/v1/candidate/search",
                headers={"apikey": key, "Content-Type": "application/json"},
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code >= 400:
                return {
                    "provider": "signalhire",
                    "ok": False,
                    "source": source,
                    "emails": [],
                    "phones": [],
                    "linkedin_url": None,
                    "error": redact_secrets(
                        f"SignalHire HTTP {resp.status_code}: {resp.text[:160]}",
                        extra_secrets=[key],
                    ),
                }
            data = resp.json() if resp.content else {}
            emails, phones, li_url = _parse_signalhire_payload(data)
            return {
                "provider": "signalhire",
                "ok": True,
                "source": source,
                "emails": emails,
                "phones": phones,
                "linkedin_url": li_url,
                "error": None,
            }
        except Exception as exc:
            return {
                "provider": "signalhire",
                "ok": False,
                "source": source,
                "emails": [],
                "phones": [],
                "linkedin_url": None,
                "error": redact_secrets(str(exc), extra_secrets=[key]),
            }

    def _enrich_contactout(
        self,
        *,
        full_name: str,
        company_name: str,
        linkedin_url: str | None,
    ) -> dict[str, Any]:
        key = self._keys["contactout"]
        use_linkedin = bool(isinstance(linkedin_url, str) and linkedin_url.strip())
        source = "contactout.com/people/linkedin" if use_linkedin else "contactout.com/people/enrich"

        try:
            if use_linkedin:
                resp = requests.get(
                    "https://api.contactout.com/v1/people/linkedin",
                    params={"profile": str(linkedin_url).strip()},
                    headers={"token": key},
                    timeout=self.timeout,
                )
            else:
                resp = requests.post(
                    "https://api.contactout.com/v1/people/enrich",
                    headers={"token": key, "Content-Type": "application/json"},
                    json={
                        "full_name": full_name.strip(),
                        "company": company_name.strip(),
                        "include_phone": True,
                    },
                    timeout=self.timeout,
                )

            if resp.status_code >= 400:
                return {
                    "provider": "contactout",
                    "ok": False,
                    "source": source,
                    "emails": [],
                    "phones": [],
                    "linkedin_url": None,
                    "error": redact_secrets(
                        f"ContactOut HTTP {resp.status_code}: {resp.text[:160]}",
                        extra_secrets=[key],
                    ),
                }

            data = resp.json() if resp.content else {}
            profile = data.get("profile") if isinstance(data, dict) and isinstance(data.get("profile"), dict) else {}
            containers = [c for c in (profile, data) if isinstance(c, dict)]

            raw_emails: list[str] = []
            raw_phones: list[str] = []
            li_url: str | None = None
            for container in containers:
                raw_emails.extend(_extract_email_entries(container.get("emails")))
                for key_name in ("work_email", "personal_email", "email"):
                    raw_emails.extend(_extract_email_entries(container.get(key_name)))
                raw_phones.extend(_extract_phone_entries(container.get("phones")))
                raw_phones.extend(_extract_phone_entries(container.get("phone")))
                if not li_url:
                    li_url = _looks_like_linkedin(container.get("linkedin_url")) or _looks_like_linkedin(
                        container.get("url")
                    )

            return {
                "provider": "contactout",
                "ok": True,
                "source": source,
                "emails": _dedupe_emails(raw_emails),
                "phones": _dedupe_phones(raw_phones),
                "linkedin_url": li_url,
                "error": None,
            }
        except Exception as exc:
            return {
                "provider": "contactout",
                "ok": False,
                "source": source,
                "emails": [],
                "phones": [],
                "linkedin_url": None,
                "error": redact_secrets(str(exc), extra_secrets=[key]),
            }

    def _enrich_lusha(
        self,
        *,
        full_name: str,
        company_name: str,
        linkedin_url: str | None,
    ) -> dict[str, Any]:
        key = self._keys["lusha"]
        source = "lusha.com/v3/contacts/search-and-enrich"
        first_name, last_name = _split_name(full_name)
        contact_req: dict[str, Any] = {
            "clientReferenceId": "orbit-1",
            "firstName": first_name,
            "lastName": last_name,
            "companyName": company_name.strip(),
        }
        if linkedin_url and linkedin_url.strip():
            contact_req["linkedinUrl"] = linkedin_url.strip()

        payload = {
            "contacts": [contact_req],
            "reveal": ["emails", "phones"],
        }

        try:
            resp = requests.post(
                "https://api.lusha.com/v3/contacts/search-and-enrich",
                headers={"api_key": key, "Content-Type": "application/json"},
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code >= 400:
                return {
                    "provider": "lusha",
                    "ok": False,
                    "source": source,
                    "emails": [],
                    "phones": [],
                    "linkedin_url": None,
                    "error": redact_secrets(
                        f"Lusha HTTP {resp.status_code}: {resp.text[:160]}",
                        extra_secrets=[key],
                    ),
                }

            data = resp.json() if resp.content else {}
            emails, phones, li_url = _parse_lusha_payload(data)
            return {
                "provider": "lusha",
                "ok": True,
                "source": source,
                "emails": emails,
                "phones": phones,
                "linkedin_url": li_url,
                "error": None,
            }
        except Exception as exc:
            return {
                "provider": "lusha",
                "ok": False,
                "source": source,
                "emails": [],
                "phones": [],
                "linkedin_url": None,
                "error": redact_secrets(str(exc), extra_secrets=[key]),
            }


def _collect_record_dicts(payload: Any, nested_keys: tuple[str, ...]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for item in payload:
            records.extend(_collect_record_dicts(item, nested_keys))
    elif isinstance(payload, dict):
        records.append(payload)
        for key in nested_keys:
            nested = payload.get(key)
            if isinstance(nested, (list, dict)):
                if isinstance(nested, dict) and key in ("contacts", "data"):
                    # Handle keyed contact maps such as {"orbit-1": {...}}
                    for sub_val in nested.values():
                        if isinstance(sub_val, (dict, list)):
                            records.extend(_collect_record_dicts(sub_val, nested_keys))
                records.extend(_collect_record_dicts(nested, nested_keys))
    return records


def _parse_signalhire_payload(data: Any) -> tuple[list[str], list[str], str | None]:
    records = _collect_record_dicts(data, ("profiles", "contacts", "items", "results", "data", "candidate"))
    raw_emails: list[str] = []
    raw_phones: list[str] = []
    li_url: str | None = None

    for record in records:
        raw_emails.extend(_extract_email_entries(record.get("emails")))
        raw_emails.extend(_extract_email_entries(record.get("email")))
        raw_phones.extend(_extract_phone_entries(record.get("phones")))
        raw_phones.extend(_extract_phone_entries(record.get("phone")))

        contacts = record.get("contacts")
        if isinstance(contacts, list):
            for contact in contacts:
                if not isinstance(contact, dict):
                    continue
                ctype = str(contact.get("type") or "").lower()
                val = contact.get("value")
                if "email" in ctype or (isinstance(val, str) and "@" in val):
                    raw_emails.extend(_extract_email_entries(contact))
                elif any(tok in ctype for tok in ("phone", "mobile", "direct", "work_phone")):
                    raw_phones.extend(_extract_phone_entries(contact))
                else:
                    if isinstance(contact.get("email"), str):
                        raw_emails.append(contact["email"])
                    if isinstance(contact.get("phone"), str):
                        raw_phones.append(contact["phone"])

        if not li_url:
            for key in ("linkedin", "linkedinUrl", "linkedin_url", "url"):
                li_url = _looks_like_linkedin(record.get(key))
                if li_url:
                    break

    return _dedupe_emails(raw_emails), _dedupe_phones(raw_phones), li_url


def _parse_lusha_payload(data: Any) -> tuple[list[str], list[str], str | None]:
    records = _collect_record_dicts(data, ("contacts", "data", "results"))
    raw_emails: list[str] = []
    raw_phones: list[str] = []
    li_url: str | None = None

    for record in records:
        for key in ("emails", "emailAddresses", "email"):
            raw_emails.extend(_extract_email_entries(record.get(key)))
        for key in ("phones", "phoneNumbers", "phone"):
            raw_phones.extend(_extract_phone_entries(record.get(key)))
        if not li_url:
            for key in ("linkedinUrl", "linkedin_url", "linkedin"):
                li_url = _looks_like_linkedin(record.get(key))
                if li_url:
                    break

    return _dedupe_emails(raw_emails), _dedupe_phones(raw_phones), li_url
