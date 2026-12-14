"""Schema and domain-rule validation for 247 VC LP scouting records (Policy v2.0.0)."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any

try:
    import jsonschema
except ImportError:  # pragma: no cover - fallback for bare Python runtimes
    jsonschema = None  # type: ignore[assignment]

from integrations.firecrawl_adapter import SECRET_PATTERNS
from integrations.sheets_adapter import FORBIDDEN_AUTO_STATUSES


DISALLOWED_QUALIFICATION_METRICS = (
    "revenue",
    "turnover",
    "gross assets",
    "project cost",
    "funding raised",
    "market capitalization",
    "market cap",
    "valuation",
)

THRESHOLD_INR_CRORE = 150.0


@dataclass
class ValidationIssue:
    severity: str  # "error" or "warning"
    code: str
    record_id: str
    message: str


@dataclass
class ValidationResult:
    valid: bool
    issues: list[ValidationIssue] = field(default_factory=list)


def load_schema(workspace_root: Path, schema_filename: str) -> dict[str, Any]:
    path = workspace_root / "schemas" / schema_filename
    return json.loads(path.read_text(encoding="utf-8"))


def _fallback_validate(instance: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    errors: list[str] = []
    if not isinstance(schema, dict):
        return errors
    expected_type = schema.get("type")
    type_map = {
        "object": dict,
        "array": list,
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "null": type(None),
    }
    if expected_type is not None:
        types = expected_type if isinstance(expected_type, list) else [expected_type]
        allowed = tuple(type_map[t] for t in types if t in type_map)
        if allowed and not isinstance(instance, allowed):
            errors.append(f"{path}: expected type {expected_type}, got {type(instance).__name__}")
            return errors
        if isinstance(instance, bool) and "integer" in types and "boolean" not in types:
            errors.append(f"{path}: expected integer, got bool")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} is not one of {schema['enum']}")
    if isinstance(instance, dict):
        for req in schema.get("required") or []:
            if req not in instance:
                errors.append(f"{path}: '{req}' is a required property")
        props = schema.get("properties") or {}
        if schema.get("additionalProperties") is False:
            for k in instance:
                if k not in props:
                    errors.append(f"{path}: unexpected property '{k}'")
        for k, subschema in props.items():
            if k in instance:
                errors.extend(_fallback_validate(instance[k], subschema, f"{path}.{k}"))
    elif isinstance(instance, list) and "items" in schema:
        for idx, item in enumerate(instance):
            errors.extend(_fallback_validate(item, schema["items"], f"{path}[{idx}]"))
    return errors


def validate_against_schema(
    workspace_root: Path, data: dict[str, Any], schema_filename: str
) -> list[str]:
    schema = load_schema(workspace_root, schema_filename)
    if jsonschema is not None:
        validator = jsonschema.Draft202012Validator(schema)
        return [err.message for err in validator.iter_errors(data)]
    return _fallback_validate(data, schema)


def _contains_secret(payload: Any) -> bool:
    serialized = json.dumps(payload, ensure_ascii=False)
    return any(pattern.search(serialized) for pattern in SECRET_PATTERNS)


def _has_revenue_as_wealth_conflation(prospect: dict[str, Any]) -> bool:
    wealth_text = (prospect.get("personal_family_wealth_evidence") or "").lower()
    if not wealth_text or wealth_text in {"not verified", "unset"}:
        return False
    conflation_phrases = (
        "company revenue is",
        "revenue equals wealth",
        "company cash belongs to promoter",
        "annual turnover as personal wealth",
    )
    if any(p in wealth_text for p in conflation_phrases):
        return True
    fin = prospect.get("company_financials") or {}
    rev = fin.get("revenue")
    if rev is not None:
        rev_str = str(rev).strip().lower()
        if rev_str and len(rev_str) >= 3 and rev_str in wealth_text and "stake" not in wealth_text and "dividend" not in wealth_text and "sale" not in wealth_text:
            if "revenue" in wealth_text or "turnover" in wealth_text:
                return True
    return False


def _is_director_only_without_ownership(text: str) -> bool:
    lower = (text or "").strip().lower()
    if not lower or lower in {"not verified", "unset", "unknown"}:
        return True
    director_only_markers = (
        "director only",
        "non-executive director",
        "independent director",
        "listed as director on mca",
    )
    has_ownership_signal = any(
        k in lower
        for k in ("promoter", "shareholding", "%", "equity", "beneficial owner", "partner", "founder", "proprietor", "controls")
    )
    if any(m in lower for m in director_only_markers) and not has_ownership_signal:
        return True
    if "director" in lower and not has_ownership_signal:
        return True
    return False


def _validate_capital_qualification(prospect: dict[str, Any]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    pid = prospect.get("prospect_id", "?")
    cq = prospect.get("capital_qualification") or {}
    q_status = cq.get("qualification_status")
    q_basis = cq.get("qualification_basis")
    metric = (cq.get("financial_metric") or "").strip().lower()
    amount = cq.get("amount")
    currency = (cq.get("currency") or "").upper()
    own_ev = cq.get("ownership_or_control_evidence") or ""
    acct_basis = cq.get("accounting_basis")

    is_qualified_claim = q_status in {"qualified_net_worth", "qualified_company_net_assets"}
    is_promoted = prospect.get("review_status") == "Evidence-supported prospect"

    if is_qualified_claim or is_promoted:
        if any(bad in metric for bad in DISALLOWED_QUALIFICATION_METRICS):
            issues.append(
                ValidationIssue(
                    "error",
                    "DISALLOWED_QUALIFICATION_METRIC",
                    pid,
                    f"Cannot qualify ₹150 Cr threshold using '{cq.get('financial_metric')}'; must use net worth or company net assets.",
                )
            )
        try:
            numeric_amount = float(amount) if amount is not None else None
        except (TypeError, ValueError):
            numeric_amount = None
        if currency != "INR" or numeric_amount is None or numeric_amount <= THRESHOLD_INR_CRORE:
            issues.append(
                ValidationIssue(
                    "error",
                    "BELOW_150CR_THRESHOLD",
                    pid,
                    f"Qualifying amount ({amount} {currency} Cr) must be in INR and strictly above ₹150 crore.",
                )
            )
        if _is_director_only_without_ownership(own_ev):
            issues.append(
                ValidationIssue(
                    "error",
                    "DIRECTOR_ONLY_NOT_OWNERSHIP",
                    pid,
                    "Directorship alone or missing ownership/control evidence cannot qualify ₹150 Cr threshold.",
                )
            )
        if q_basis == "company_net_assets" and acct_basis == "not_specified":
            issues.append(
                ValidationIssue(
                    "error",
                    "ACCOUNTING_BASIS_UNSPECIFIED",
                    pid,
                    "Company net-assets qualification must distinguish standalone vs. consolidated accounting basis.",
                )
            )
        if not (cq.get("source_ids") or []):
            issues.append(
                ValidationIssue(
                    "error",
                    "MISSING_QUALIFICATION_SOURCE",
                    pid,
                    "Capital qualification requires explicit source_ids.",
                )
            )

    if is_promoted and not is_qualified_claim:
        issues.append(
            ValidationIssue(
                "error",
                "UNSUPPORTED_WEALTH_PROVISIONAL_ONLY",
                pid,
                f"Prospect with qualification_status='{q_status}' cannot be marked 'Evidence-supported prospect'; keep Provisional or Needs Review.",
            )
        )

    return issues


def _validate_contact_record(contact: dict[str, Any]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    cid = contact.get("contact_id", "?")
    ctype = contact.get("contact_type")
    email = (contact.get("email") or "").lower()
    src = (contact.get("exact_source") or "").lower()
    rel = (contact.get("relationship_to_principal") or "").lower()
    rel_ev = (contact.get("relationship_evidence") or "").lower()
    desig = (contact.get("designation") or "").lower()

    # Filing / secretarial emails must not be mislabeled as promoter's direct personal email
    if ctype == "direct":
        filing_indicators = ("mca", "roc", "annual return", "mgt-7", "aoc-4", "exchange filing")
        cs_prefixes = ("cs@", "secretarial@", "compliance@", "roc@", "info@", "contact@")
        cs_desig = ("company secretary", "compliance officer")
        email_is_cs = any(email.startswith(p) or f".{p}" in email for p in cs_prefixes)
        desig_is_cs = any(d in desig for d in cs_desig)
        if (any(f in src for f in filing_indicators) and (email_is_cs or desig_is_cs)) or email_is_cs:
            issues.append(
                ValidationIssue(
                    "error",
                    "FILING_EMAIL_MISATTRIBUTED_AS_DIRECT",
                    cid,
                    "Statutory filing / secretarial / generic email must not be labeled contact_type='direct'.",
                )
            )

    if any(w in rel for w in ("close", "relative", "family", "intermediary", "advisor")) or ctype == "intermediary":
        if not rel_ev or "surname" in rel_ev or "social appearance" in rel_ev or rel_ev in {"not verified", "inferred"}:
            issues.append(
                ValidationIssue(
                    "error",
                    "UNSUPPORTED_RELATIONSHIP_EVIDENCE",
                    cid,
                    "Close-person or intermediary contact requires explicit public relationship_evidence (not surname/appearance).",
                )
            )
    return issues


def count_independent_source_groups(claims: list[dict[str, Any]]) -> int:
    groups = {
        str(c.get("underlying_source_group", "")).strip().lower()
        for c in claims
        if c.get("claim_type") not in {"Not verified", "Conflicting"}
        and c.get("verification_status") not in {"rejected", "conflicting"}
        and str(c.get("underlying_source_group", "")).strip()
    }
    return len(groups)


def validate_run_records(workspace_root: Path, store: Any) -> ValidationResult:
    """Validate assignment, tasks, entities, claims, contacts, prospects, and review decisions."""
    issues: list[ValidationIssue] = []

    assignment = store.load_assignment()
    for msg in validate_against_schema(workspace_root, assignment, "assignment.schema.json"):
        issues.append(ValidationIssue("error", "SCHEMA_ASSIGNMENT", assignment.get("run_id", "?"), msg))
    if _contains_secret(assignment):
        issues.append(ValidationIssue("error", "SECRET_LEAK", assignment.get("run_id", "?"), "Secret detected in assignment."))

    for task in store.list_tasks():
        tid = task.get("task_id", "?")
        for msg in validate_against_schema(workspace_root, task, "task.schema.json"):
            issues.append(ValidationIssue("error", "SCHEMA_TASK", tid, msg))
        if _contains_secret(task):
            issues.append(ValidationIssue("error", "SECRET_LEAK", tid, "Secret detected in task."))

    for ent in store.load_entities():
        eid = ent.get("entity_id", "?")
        for msg in validate_against_schema(workspace_root, ent, "entity.schema.json"):
            issues.append(ValidationIssue("error", "SCHEMA_ENTITY", eid, msg))

    claims = store.load_claims()
    claims_by_id: dict[str, dict[str, Any]] = {}
    for claim in claims:
        cid = claim.get("claim_id", "?")
        claims_by_id[cid] = claim
        for msg in validate_against_schema(workspace_root, claim, "claim_evidence.schema.json"):
            issues.append(ValidationIssue("error", "SCHEMA_CLAIM", cid, msg))
        if _contains_secret(claim):
            issues.append(ValidationIssue("error", "SECRET_LEAK", cid, "Secret detected in claim."))
        if claim.get("claim_type") == "Estimate" and not claim.get("calculation"):
            issues.append(
                ValidationIssue(
                    "error",
                    "MISSING_CALCULATION_METADATA",
                    cid,
                    "Estimate claim must include calculation inputs, sources, dates, attribution, formula, assumptions, and limitations.",
                )
            )

    load_contacts = getattr(store, "load_contacts", None)
    if callable(load_contacts):
        for contact in load_contacts():
            cid = contact.get("contact_id", "?")
            for msg in validate_against_schema(workspace_root, contact, "contact.schema.json"):
                issues.append(ValidationIssue("error", "SCHEMA_CONTACT", cid, msg))
            if _contains_secret(contact):
                issues.append(ValidationIssue("error", "SECRET_LEAK", cid, "Secret detected in contact."))
            issues.extend(_validate_contact_record(contact))

    reviews = store.load_reviews()
    reviews_by_prospect: dict[str, list[dict[str, Any]]] = {}
    for rev in reviews:
        did = rev.get("decision_id", "?")
        for msg in validate_against_schema(workspace_root, rev, "review_decision.schema.json"):
            issues.append(ValidationIssue("error", "SCHEMA_REVIEW", did, msg))
        reviews_by_prospect.setdefault(rev.get("prospect_id", ""), []).append(rev)

    for prospect in store.load_candidates():
        pid = prospect.get("prospect_id", "?")
        for msg in validate_against_schema(workspace_root, prospect, "prospect.schema.json"):
            issues.append(ValidationIssue("error", "SCHEMA_PROSPECT", pid, msg))
        if _contains_secret(prospect):
            issues.append(ValidationIssue("error", "SECRET_LEAK", pid, "Secret detected in prospect."))

        if prospect.get("review_status") in FORBIDDEN_AUTO_STATUSES:
            issues.append(
                ValidationIssue(
                    "error",
                    "FORBIDDEN_AUTO_STATUS",
                    pid,
                    f"review_status '{prospect.get('review_status')}' is analyst-only.",
                )
            )

        vis_basis = (prospect.get("visibility_assessment_basis") or "").lower()
        if "unknown to other vcs" in vis_basis:
            issues.append(
                ValidationIssue(
                    "error",
                    "UNSUPPORTABLE_VISIBILITY_CLAIM",
                    pid,
                    "Do not claim 'Unknown to other VCs'; state supportable discovery provenance instead.",
                )
            )

        if _has_revenue_as_wealth_conflation(prospect):
            issues.append(
                ValidationIssue(
                    "error",
                    "REVENUE_AS_WEALTH_CONFLATION",
                    pid,
                    "Personal/family wealth evidence conflates company revenue/cash with promoter wealth.",
                )
            )

        issues.extend(_validate_capital_qualification(prospect))

        p_claims = [claims_by_id[cid] for cid in (prospect.get("claim_ids") or []) if cid in claims_by_id]
        indep_count = count_independent_source_groups(p_claims)
        has_primary_verified = any(
            c.get("claim_type") == "Verified fact" and c.get("verification_status") == "verified"
            for c in p_claims
        )
        has_conflict = any(
            c.get("claim_type") == "Conflicting" or c.get("verification_status") == "conflicting"
            for c in p_claims
        )

        if prospect.get("review_status") == "Evidence-supported prospect":
            own_ev = prospect.get("ownership_evidence") or ""
            if _is_director_only_without_ownership(own_ev):
                issues.append(
                    ValidationIssue(
                        "error",
                        "MISSING_OWNERSHIP_EVIDENCE",
                        pid,
                        "Prospect with missing or director-only ownership evidence belongs in Needs Review, not Evidence-supported prospect.",
                    )
                )
            if has_conflict:
                issues.append(
                    ValidationIssue(
                        "error",
                        "UNRESOLVED_CONFLICT",
                        pid,
                        "Cannot mark 'Evidence-supported prospect' while conflicting claims remain.",
                    )
                )
            if indep_count < 2 and not has_primary_verified:
                issues.append(
                    ValidationIssue(
                        "error",
                        "INSUFFICIENT_INDEPENDENT_SOURCES",
                        pid,
                        "Requires >=2 independent underlying_source_group sources or 1 primary verified filing.",
                    )
                )
            p_reviews = reviews_by_prospect.get(pid, [])
            has_critic_approval = any(
                r.get("reviewer_role") == "independent_critic"
                and r.get("verdict") == "approve_evidence_supported"
                for r in p_reviews
            )
            if not has_critic_approval:
                issues.append(
                    ValidationIssue(
                        "error",
                        "MISSING_CRITIC_APPROVAL",
                        pid,
                        "Prospect cannot be 'Evidence-supported prospect' without Independent Critic approval.",
                    )
                )

    return ValidationResult(valid=not any(i.severity == "error" for i in issues), issues=issues)
