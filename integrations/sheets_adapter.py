"""Google Sheets schema mapping, sanitization, idempotent upsert, and read-back verification.

Never silently substitutes a local file for Google Sheets output.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any, Protocol
from urllib.parse import urlparse


PRIMARY_COLUMNS: list[str] = [
    "Priority",
    "Person / Family",
    "Business / Group",
    "Role / Ownership",
    "Potential Investing Entity",
    "Geography",
    "Sector",
    "Ownership Evidence",
    "Capital / Liquidity Evidence",
    "Investment Activity",
    "Potential Fund Relevance",
    "Public Professional Contact",
    "Evidence Confidence",
    "Open Questions",
    "Source Links",
    "Last Verified",
    "Prospect ID",
    "Review Status",
    "Relationship Status (Analyst)",
    "Analyst Notes",
]

NEEDS_REVIEW_COLUMNS: list[str] = PRIMARY_COLUMNS + ["Review Findings"]

CONTACTS_COLUMNS: list[str] = [
    "Contact ID",
    "Prospect ID",
    "Priority Rank",
    "Contact Person",
    "Designation",
    "Organization",
    "Relationship to Principal",
    "Relationship Evidence",
    "Potential Role in Investment Decision",
    "Contact Type",
    "Email",
    "Phone",
    "LinkedIn",
    "Business Address",
    "Exact Source",
    "Last Verified",
    "Uncertainty",
]

EVIDENCE_COLUMNS: list[str] = [
    "Claim ID",
    "Entity ID",
    "Prospect ID",
    "Field",
    "Value",
    "Claim Type",
    "Source URL",
    "Document ID",
    "Supporting Excerpt",
    "Publisher",
    "Underlying Source Group",
    "Publication Date",
    "Retrieval Timestamp",
    "Verification Status",
    "Conflicts",
    "Reviewer Notes",
]

COVERAGE_USAGE_COLUMNS: list[str] = [
    "Section",
    "Region / Metric",
    "State / Detail",
    "Clusters / Scope",
    "Count / Value",
    "Remaining / Yield",
    "Notes / Limitations",
]

REGIONAL_TABS: tuple[str, ...] = ("North", "East", "South", "West")

REQUIRED_TABS: list[str] = [
    "Prospects",
    "North",
    "East",
    "South",
    "West",
    "Needs Review",
    "Contacts",
    "Evidence",
    "Coverage and Usage",
]

ANALYST_PROTECTED_COLUMNS: set[str] = {
    "Relationship Status (Analyst)",
    "Analyst Notes",
}

FORBIDDEN_AUTO_STATUSES: set[str] = {
    "Contacted",
    "Interested",
    "In diligence",
    "Qualified LP",
    "Committed",
}

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
MAX_MAIN_CELL_CHARS = 240


class SheetsError(RuntimeError):
    """Base exception for Google Sheets publication."""


class SheetsNotConnectedError(SheetsError):
    """Raised when no authorized Google Sheets plugin/MCP/API client is available."""


class SheetsClient(Protocol):
    """Abstract client backed by Antigravity gsheets plugin/MCP or Google API."""

    def create_spreadsheet(self, title: str, tab_names: list[str]) -> dict[str, str]:
        """Return {'spreadsheet_id': ..., 'spreadsheet_url': ...}."""

    def read_tab(self, spreadsheet_id: str, tab_name: str) -> list[list[str]]:
        """Read all rows including header row."""

    def write_tab(self, spreadsheet_id: str, tab_name: str, rows: list[list[str]]) -> None:
        """Write full tab rows starting at A1."""


@dataclass
class ReadbackResult:
    verified: bool
    checked_rows: int
    expected_rows: int
    discrepancies: list[str] = field(default_factory=list)


def sanitize_cell_value(value: Any) -> str:
    """Escape formula triggers and strip dangerous schemes from untrusted text."""
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    if text[0] in FORMULA_PREFIXES:
        return "'" + text
    stripped = text.lstrip()
    if stripped and stripped[0] in FORMULA_PREFIXES:
        return "'" + text
    lower = text.lower()
    if lower.startswith(("javascript:", "data:", "vbscript:")):
        return "'[BLOCKED_UNSAFE_URI] " + text
    return text


def sanitize_url_list(urls: list[str]) -> str:
    """Validate URLs and join safely without formula triggers."""
    safe: list[str] = []
    for raw in urls:
        u = str(raw).strip()
        if not u:
            continue
        parsed = urlparse(u)
        if parsed.scheme.lower() in {"http", "https"}:
            safe.append(sanitize_cell_value(u))
    return "\n".join(dict.fromkeys(safe))


def build_spreadsheet_title(
    sector: str,
    *,
    geography: str = "India",
    date_str: str | None = None,
    run_id: str | None = None,
) -> str:
    cleaned_sector = " ".join(sector.strip().split())
    cleaned_geo = " ".join(geography.strip().split()) or "India"
    day = date_str or datetime.now(timezone.utc).date().isoformat()
    short_id = (run_id or "run")[-8:]
    return f"247 VC — {cleaned_sector} — {cleaned_geo} — {day} — {short_id}"


def contact_to_sheet_row(contact: dict[str, Any]) -> list[str]:
    """Convert a separate Contact record into a sanitized Contacts-tab row."""
    raw = [
        contact.get("contact_id"),
        contact.get("prospect_id"),
        contact.get("priority_rank") or "",
        contact.get("contact_person"),
        contact.get("designation"),
        contact.get("organization"),
        contact.get("relationship_to_principal"),
        contact.get("relationship_evidence"),
        contact.get("potential_role_in_investment_decision"),
        contact.get("contact_type"),
        contact.get("email") or "",
        contact.get("phone") or "",
        contact.get("linkedin") or "",
        contact.get("business_address") or "",
        contact.get("exact_source"),
        contact.get("last_verified"),
        contact.get("uncertainty"),
    ]
    return [sanitize_cell_value(cell) for cell in raw]


def concise_cell(text: str, max_chars: int = MAX_MAIN_CELL_CHARS) -> str:
    """Keep main Prospects sheet readable by summarizing long essays (full details stay in Evidence)."""
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 20].rstrip() + "... [see Evidence]"


def prospect_to_sheet_row(
    prospect: dict[str, Any],
    *,
    existing_row: dict[str, str] | None = None,
    extra_findings: str = "",
) -> dict[str, str]:
    """Map validated Prospect JSON to concise, readable, sanitized Google Sheets row dict."""
    review_status = str(prospect.get("review_status") or "Discovered")
    if review_status in FORBIDDEN_AUTO_STATUSES:
        raise SheetsError(
            f"Prospect {prospect.get('prospect_id')} attempted to auto-assign "
            f"analyst-only status '{review_status}'."
        )

    fin = prospect.get("company_financials") or {}
    cap_parts = []
    if prospect.get("personal_family_wealth_evidence") and prospect.get("personal_family_wealth_evidence") != "Not verified":
        cap_parts.append(f"Wealth/Stake: {prospect['personal_family_wealth_evidence']}")
    if prospect.get("liquidity_evidence") and prospect.get("liquidity_evidence") != "Not verified":
        cap_parts.append(f"Liquidity: {prospect['liquidity_evidence']}")
    if fin.get("revenue") or fin.get("pat") or fin.get("market_cap_or_valuation"):
        co_bits = [
            f"Rev {fin['revenue']}" if fin.get("revenue") else "",
            f"PAT {fin['pat']}" if fin.get("pat") else "",
            f"MCap/Val {fin['market_cap_or_valuation']}" if fin.get("market_cap_or_valuation") else "",
        ]
        co_summary = ", ".join(b for b in co_bits if b)
        cap_parts.append(f"Co ({fin.get('fiscal_year') or 'latest'}): {co_summary}")
    capital_liquidity_text = concise_cell(" | ".join(cap_parts) or "Not verified")

    prio = prospect.get("priority_assessment") or {}
    prio_label = prio.get("priority", "Unassigned")
    prio_reason = prio.get("rationale", "")
    priority_display = concise_cell(f"{prio_label} — {prio_reason}".strip(" —"))

    contact_bits = [
        prospect.get("contact_type_access_route") or "",
        prospect.get("professional_linkedin") or "",
        prospect.get("professional_email") or "",
        prospect.get("professional_phone") or "",
    ]
    contact_text = concise_cell(" | ".join(b for b in contact_bits if b) or "Not verified")

    geo_text = prospect.get("business_geography") or ""
    if prospect.get("residence_base") and prospect["residence_base"] not in geo_text:
        geo_text = f"{geo_text} (Base: {prospect['residence_base']})".strip()

    inv_text = prospect.get("investment_activity") or "Not verified"
    lp_dist = prio.get("lp_type_distinction")
    if lp_dist and lp_dist not in inv_text:
        inv_text = f"[{lp_dist}] {inv_text}"

    # Preserve analyst-controlled values from existing sheet rows
    existing_rel = (existing_row or {}).get("Relationship Status (Analyst)", "").strip()
    existing_notes = (existing_row or {}).get("Analyst Notes", "").strip()
    rel_status = existing_rel or (prospect.get("analyst_relationship_status") or "")
    notes = existing_notes or (prospect.get("analyst_notes") or "")

    row: dict[str, str] = {
        "Priority": sanitize_cell_value(priority_display),
        "Person / Family": sanitize_cell_value(prospect.get("person_or_family")),
        "Business / Group": sanitize_cell_value(prospect.get("business_or_group")),
        "Role / Ownership": sanitize_cell_value(concise_cell(prospect.get("role_or_ownership") or "")),
        "Potential Investing Entity": sanitize_cell_value(prospect.get("potential_investing_entity")),
        "Geography": sanitize_cell_value(geo_text),
        "Sector": sanitize_cell_value(prospect.get("wealth_creation_sector")),
        "Ownership Evidence": sanitize_cell_value(concise_cell(prospect.get("ownership_evidence") or "Not verified")),
        "Capital / Liquidity Evidence": sanitize_cell_value(capital_liquidity_text),
        "Investment Activity": sanitize_cell_value(concise_cell(inv_text)),
        "Potential Fund Relevance": sanitize_cell_value(concise_cell(prospect.get("potential_relevance_to_247_vc") or "")),
        "Public Professional Contact": sanitize_cell_value(contact_text),
        "Evidence Confidence": sanitize_cell_value(prospect.get("evidence_confidence") or "Low"),
        "Open Questions": sanitize_cell_value(concise_cell("; ".join(prospect.get("open_questions") or []))),
        "Source Links": sanitize_url_list(prospect.get("source_urls") or []),
        "Last Verified": sanitize_cell_value(
            prospect.get("last_verified") or datetime.now(timezone.utc).date().isoformat()
        ),
        "Prospect ID": sanitize_cell_value(prospect.get("prospect_id")),
        "Review Status": sanitize_cell_value(review_status),
        "Relationship Status (Analyst)": sanitize_cell_value(rel_status),
        "Analyst Notes": sanitize_cell_value(notes),
    }
    if extra_findings:
        row["Review Findings"] = sanitize_cell_value(concise_cell(extra_findings, 320))
    return row


def claim_to_evidence_row(claim: dict[str, Any]) -> list[str]:
    """Convert a ClaimEvidence record into a sanitized Evidence-tab row."""
    raw = [
        claim.get("claim_id"),
        claim.get("entity_id"),
        claim.get("prospect_id") or "",
        claim.get("field"),
        claim.get("value"),
        claim.get("claim_type"),
        claim.get("source_url"),
        claim.get("document_id"),
        claim.get("supporting_excerpt"),
        claim.get("publisher"),
        claim.get("underlying_source_group"),
        claim.get("publication_date") or "",
        claim.get("retrieval_timestamp"),
        claim.get("verification_status"),
        "; ".join(claim.get("conflicts") or []),
        claim.get("reviewer_notes") or "",
    ]
    return [sanitize_cell_value(cell) for cell in raw]


def rows_to_dicts(table: list[list[str]]) -> tuple[list[str], dict[str, dict[str, str]]]:
    """Parse 2D sheet values into (headers, {Prospect ID: row_dict})."""
    if not table:
        return [], {}
    headers = [str(h).strip() for h in table[0]]
    by_id: dict[str, dict[str, str]] = {}
    for values in table[1:]:
        row_dict = {
            headers[idx]: (values[idx] if idx < len(values) else "")
            for idx in range(len(headers))
        }
        pid = row_dict.get("Prospect ID", "").strip()
        if pid:
            by_id[pid] = row_dict
    return headers, by_id


def merge_upsert_rows(
    existing_table: list[list[str]],
    new_row_dicts: list[dict[str, str]],
    columns: list[str],
) -> list[list[str]]:
    """Idempotently upsert rows by Prospect ID while preserving existing schema and analyst notes."""
    existing_headers, existing_by_id = rows_to_dicts(existing_table)
    final_headers = existing_headers if existing_headers else list(columns)
    for col in columns:
        if col not in final_headers:
            final_headers.append(col)

    merged_by_id: dict[str, dict[str, str]] = dict(existing_by_id)
    ordered_ids: list[str] = list(existing_by_id.keys())

    for incoming in new_row_dicts:
        pid = incoming.get("Prospect ID", "").strip()
        if not pid:
            continue
        prev = merged_by_id.get(pid, {})
        combined = dict(prev)
        for key, val in incoming.items():
            if key in ANALYST_PROTECTED_COLUMNS and prev.get(key, "").strip():
                # Never overwrite manual analyst notes or relationship statuses
                combined[key] = prev[key]
            else:
                combined[key] = val
        merged_by_id[pid] = combined
        if pid not in ordered_ids:
            ordered_ids.append(pid)

    output: list[list[str]] = [final_headers]
    for pid in ordered_ids:
        row = merged_by_id[pid]
        output.append([sanitize_cell_value(row.get(col, "")) for col in final_headers])
    return output


def verify_tab_readback(
    expected_rows: list[dict[str, str]],
    readback_table: list[list[str]],
    key_fields: tuple[str, ...] = (
        "Prospect ID",
        "Person / Family",
        "Potential Investing Entity",
        "Priority",
        "Evidence Confidence",
        "Review Status",
    ),
) -> ReadbackResult:
    """Verify every expected row is present and matches key fields in read-back values."""
    _, actual_by_id = rows_to_dicts(readback_table)
    discrepancies: list[str] = []
    actual_data_count = max(0, len(readback_table) - 1)

    if actual_data_count < len(expected_rows):
        discrepancies.append(
            f"Row count mismatch: expected at least {len(expected_rows)} rows, read back {actual_data_count}."
        )

    for exp in expected_rows:
        pid = exp.get("Prospect ID", "").strip()
        actual = actual_by_id.get(pid)
        if actual is None:
            discrepancies.append(f"Missing Prospect ID '{pid}' in read-back.")
            continue
        for field_name in key_fields:
            exp_val = sanitize_cell_value(exp.get(field_name, ""))
            act_val = str(actual.get(field_name, "")).strip()
            if exp_val != act_val and not (exp_val.startswith("'") and exp_val[1:] == act_val):
                discrepancies.append(
                    f"Field mismatch for '{pid}'.'{field_name}': expected {exp_val!r}, got {act_val!r}."
                )

    return ReadbackResult(
        verified=len(discrepancies) == 0,
        checked_rows=len(expected_rows),
        expected_rows=len(expected_rows),
        discrepancies=discrepancies,
    )


class GSheetsCLIClient:
    """Live Google Sheets client backed by the installed Antigravity `gsheets` plugin CLI."""

    def __init__(self, account: str | None = None, cli_bin: str = "gsheets") -> None:
        self.account = account
        self.cli_bin = cli_bin

    @classmethod
    def resolve_cli(cls, cli_bin: str = "gsheets") -> str | None:
        return shutil.which(cli_bin)

    @classmethod
    def is_available(cls, cli_bin: str = "gsheets") -> bool:
        return cls.resolve_cli(cli_bin) is not None

    def _run_gsheets(self, args: list[str], *, expect_json: bool = True) -> Any:
        resolved = self.resolve_cli(self.cli_bin)
        if not resolved:
            raise SheetsNotConnectedError(
                "The `gsheets` CLI is not on PATH. Run the Google Sheets plugin setup script first."
            )
        env = dict(os.environ)
        if self.account:
            env["AGY_ACCOUNT"] = self.account
        cmd = [resolved, *args]
        if expect_json and "--json" not in cmd:
            cmd.append("--json")
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            if "needs authentication" in err.lower() or "no credentials found" in err.lower():
                raise SheetsNotConnectedError(f"Google Sheets authentication required: {err}")
            raise SheetsError(f"gsheets command failed ({' '.join(args)}): {err}")
        if not expect_json:
            return proc.stdout
        out = proc.stdout.strip()
        return json.loads(out) if out else None

    def find_matching_spreadsheets(self, query: str) -> list[dict[str, Any]]:
        """Search Google Drive via `gsheets readonly list` for existing matching spreadsheets."""
        items = self._run_gsheets(["readonly", "list", query]) or []
        return [
            {
                "spreadsheet_id": str(item.get("id") or ""),
                "name": str(item.get("name") or ""),
                "modified_time": item.get("modifiedTime"),
            }
            for item in items
            if isinstance(item, dict) and item.get("id")
        ]

    def create_spreadsheet(self, title: str, tab_names: list[str]) -> dict[str, str]:
        created = self._run_gsheets(["mutate", "create", "--title", title]) or {}
        sid = str(created.get("spreadsheetId") or created.get("id") or "")
        if not sid:
            raise SheetsError(f"Unexpected `gsheets mutate create` response: {created}")
        url = str(
            created.get("spreadsheetUrl")
            or f"https://docs.google.com/spreadsheets/d/{sid}/edit"
        )
        sheets = self._run_gsheets(["readonly", "list-sheets", sid]) or []
        if tab_names and sheets:
            first_sheet_id = sheets[0].get("id", 0)
            self._run_gsheets(
                [
                    "mutate",
                    "rename-sheet",
                    sid,
                    "--sheet-id",
                    str(first_sheet_id),
                    "--title",
                    tab_names[0],
                ],
                expect_json=False,
            )
            existing_titles = {tab_names[0]}
        else:
            existing_titles = {str(s.get("title", "")) for s in sheets}

        for tab in tab_names:
            if tab not in existing_titles:
                self._run_gsheets(
                    ["mutate", "add-sheet", sid, "--title", tab],
                    expect_json=False,
                )
        return {"spreadsheet_id": sid, "spreadsheet_url": url}

    def read_tab(self, spreadsheet_id: str, tab_name: str) -> list[list[str]]:
        sheets = self._run_gsheets(["readonly", "list-sheets", spreadsheet_id]) or []
        titles = {str(s.get("title", "")) for s in sheets}
        if tab_name not in titles:
            return []
        data = self._run_gsheets(
            ["readonly", "read", spreadsheet_id, f"{tab_name}!A1:AZ5000"]
        )
        if not isinstance(data, list):
            return []
        return [[str(cell) for cell in row] for row in data if isinstance(row, list)]

    def write_tab(self, spreadsheet_id: str, tab_name: str, rows: list[list[str]]) -> None:
        sheets = self._run_gsheets(["readonly", "list-sheets", spreadsheet_id]) or []
        titles = {str(s.get("title", "")) for s in sheets}
        if tab_name not in titles:
            self._run_gsheets(
                ["mutate", "add-sheet", spreadsheet_id, "--title", tab_name],
                expect_json=False,
            )
        ops = [
            {"op": "clear", "range": f"{tab_name}!A1:AZ5000"},
            {"op": "write", "range": f"{tab_name}!A1", "data": rows},
        ]
        fd, tmp_path = tempfile.mkstemp(prefix="gsheets_batch_", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(ops, handle, ensure_ascii=False)
            self._run_gsheets(
                ["mutate", "batch", spreadsheet_id, "-f", tmp_path],
                expect_json=False,
            )
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)


class GoogleAPISheetsClient:
    """Direct Google Sheets API v4 client for Render/cloud deployments (Service Account JSON)."""

    SCOPES = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]

    def __init__(
        self,
        service_account_info: dict[str, Any],
        *,
        share_emails: list[str] | None = None,
    ) -> None:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        creds = service_account.Credentials.from_service_account_info(
            service_account_info, scopes=self.SCOPES
        )
        self.service = build("sheets", "v4", credentials=creds, cache_discovery=False)
        self.drive_service = build("drive", "v3", credentials=creds, cache_discovery=False)
        self.service_account_email = service_account_info.get("client_email", "")
        self.share_emails = [e.strip() for e in (share_emails or []) if e and "@" in e]

    def _share_privately_with_team(self, spreadsheet_id: str) -> None:
        """Grant private writer access ONLY to explicitly configured team emails (never public)."""
        for email in self.share_emails:
            self.drive_service.permissions().create(
                fileId=spreadsheet_id,
                sendNotificationEmail=False,
                body={"type": "user", "role": "writer", "emailAddress": email},
            ).execute()

    def create_spreadsheet(self, title: str, tab_names: list[str]) -> dict[str, str]:
        body = {
            "properties": {"title": title},
            "sheets": [{"properties": {"title": name}} for name in tab_names],
        }
        created = self.service.spreadsheets().create(body=body).execute()
        sid = str(created.get("spreadsheetId") or "")
        url = str(
            created.get("spreadsheetUrl")
            or f"https://docs.google.com/spreadsheets/d/{sid}/edit"
        )
        if not sid:
            raise SheetsError(f"Failed to create spreadsheet: {created}")
        self._share_privately_with_team(sid)
        return {"spreadsheet_id": sid, "spreadsheet_url": url}

    def read_tab(self, spreadsheet_id: str, tab_name: str) -> list[list[str]]:
        try:
            meta = self.service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
            existing_titles = {
                s["properties"]["title"] for s in meta.get("sheets", []) if "properties" in s
            }
            if tab_name not in existing_titles:
                return []
            res = (
                self.service.spreadsheets()
                .values()
                .get(spreadsheetId=spreadsheet_id, range=f"'{tab_name}'!A1:AZ5000")
                .execute()
            )
            values = res.get("values") or []
            return [[str(c) for c in row] for row in values]
        except Exception as exc:
            raise SheetsError(f"Failed to read Google Sheet tab '{tab_name}': {exc}") from exc

    def write_tab(self, spreadsheet_id: str, tab_name: str, rows: list[list[str]]) -> None:
        meta = self.service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
        existing_titles = {
            s["properties"]["title"] for s in meta.get("sheets", []) if "properties" in s
        }
        if tab_name not in existing_titles:
            self.service.spreadsheets().batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": [{"addSheet": {"properties": {"title": tab_name}}}]},
            ).execute()

        self.service.spreadsheets().values().clear(
            spreadsheetId=spreadsheet_id, range=f"'{tab_name}'!A1:AZ5000", body={}
        ).execute()
        if rows:
            self.service.spreadsheets().values().update(
                spreadsheetId=spreadsheet_id,
                range=f"'{tab_name}'!A1",
                valueInputOption="RAW",
                body={"values": rows},
            ).execute()


