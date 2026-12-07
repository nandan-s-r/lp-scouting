# 247 VC — Persistent Fund Context (Policy v2.0.0)

> **Scope Rule:** Strictly **LP scouting and fundraising research** for **247 VC** across India. Startup deal sourcing is explicitly out of scope.

## Confirmed Fund Facts

| Field | Value | Source | Confirmed Date |
| :--- | :--- | :--- | :--- |
| **Fund Name** | 247 VC | User-confirmed internal brief (Nandan S R) | 2026-12-02 |
| **Analyst / Owner** | Nandan S R, Analyst at 247 VC | User-confirmed internal brief | 2026-12-02 |
| **Target Fund Size** | ₹250 crore | User-confirmed internal brief | 2026-12-02 |
| **Minimum LP Commitment** | ₹1 crore *(commitment minimum only, NOT a personal-wealth threshold)* | User-confirmed internal brief | 2026-12-02 |
| **Research Capital Qualification Rule** | Individual/family net worth **> ₹150 crore** OR owned/controlled company net assets **> ₹150 crore** | User-confirmed upgrade spec | 2026-12-02 |
| **Fund Investment Sectors** | Deeptech, Enterprise technology, Consumer technology, Advanced manufacturing | User-confirmed internal brief | 2026-12-02 |
| **Prospect Geography & Discovery Order** | India: `Region → State → Industrial cluster/district → Business → Owner/family → Potential investing entity → Contact route` | User-confirmed upgrade spec | 2026-12-02 |
| **Research Priority** | Lesser-known wealthy individuals, business promoters, industrial families, and traditional-business owners *(sector/target group specified per assignment; no permanent single-category lock)* | User-confirmed upgrade spec | 2026-12-02 |
| **Sector Coupling Rule** | Fund investment sectors do **not** restrict the industries from which prospective LPs may come. | User-confirmed internal brief | 2026-12-02 |
| **Google Sheets Delivery** | **New Google spreadsheet for every new run** (`247 VC — <Sector> — <Geography> — <Date> — <Short Run ID>`); reuse only on retry/resume of the same run. | User-confirmed upgrade spec | 2026-12-02 |
| **Firecrawl Monthly Ceiling** | **1,100 credits/month** ceiling (not a spending target; billing reset date unassumed until verified with provider). | User-confirmed upgrade spec | 2026-12-02 |

## Remaining Unset Fields (Do Not Invent)

Machine-readable status lives in `context/config.json`. Never invent values for:

| Field | Status | Operational Handling |
| :--- | :--- | :--- |
| `approved_per_run_credit_cap` | `unset` | Propose conservative per-run cap and monthly reserve for user approval before first live run; persist once approved. |
| `target_prospects_per_run` | `unset` | Never exhaust the remaining credit balance merely to reach an arbitrary count. |
| `fund_legal_structure_and_eligibility` | `unset` | Passing the ₹150 Cr research threshold does not establish legal eligibility or SEBI accreditation. |
| `fund_fees_carry_tenure_performance` | `unset` | Do not cite or invent fees, carry, tenure, or portfolio track record. |
| `preferred_llm_or_extra_api` | `unset` | Use authorized Antigravity IDE capabilities only; no extra paid API subscriptions. |
| `universal_prospect_sector_exclusions` | `unset` | Do not exclude sectors globally unless confirmed. |
