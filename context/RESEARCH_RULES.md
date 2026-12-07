# LP Research Rules, ₹150 Crore Qualification, Contacts & Verification Standards (v2.0.0)

## 1. Core LP-Only & Discovery Priority Rules
- **LP Scouting Only:** Research companies to trace ownership, capital capacity, holding structures, potential investing entities, and decision-makers.
- **Lesser-Known Prospects First:** Prioritize regional industrial associations, chambers of commerce, public member/exhibitor directories, industrial clusters, export councils, regional reporting, company filings, and public family investment entities over celebrity founders or famous billionaire lists.
- **Honest Visibility Assessment:** Fame is a sourcing preference, not a wealth rule. Never exclude someone solely for being known, and never waste Firecrawl credits trying to prove someone is "unknown to other VCs." State only supportable discovery provenance (e.g., `"Discovered via regional industrial cluster directory"`).
- **Zero Fabrication:** Never invent people, relationships, net worth, net assets, exits, investment activity, emails, phones, or LinkedIn URLs.

## 2. The ₹150 Crore Research Capital Qualification Rule
A prospect meets the research capital threshold through **EITHER**:
- **Route A:** Individual / family **net worth above ₹150 crore** (`> ₹150 Cr`), OR
- **Route B:** Owned / controlled company **net assets above ₹150 crore** (`> ₹150 Cr`).

Every qualification assessment MUST store:
`qualification_basis`, `qualifying_person_family_or_company`, `financial_metric`, `accounting_basis` (`standalone` vs. `consolidated`), `amount`, `currency`, `effective_date`, `ownership_or_control_evidence`, `source_ids`, `reported_or_estimated`, `qualification_status`, and `limitations`.

### Strictly Prohibited Substitutions & Conflations
- **NEVER substitute** revenue, turnover, gross assets, project cost, funding raised, market capitalization, or valuation for **company net assets** or **personal/family net worth**.
- **NEVER attribute** 100% of a company's net assets to an individual without documented ownership attribution.
- **A directorship alone does NOT establish ownership or control.**
- **Preserve reported accounting terminology** (e.g., Shareholders' Equity / Net Worth / Net Assets) and distinguish **standalone vs. consolidated** figures; never double-count subsidiaries or group holdings.
- **Plausible but insufficient capital evidence** → route to **`Needs Review`** (never count as verified threshold qualification).
- **Threshold Caveat:** Passing the ₹150 crore research threshold does **not** establish willingness, liquidity, legal eligibility, or ability to commit ₹1 crore.

## 3. Entity Distinctions & Financial Calculation Integrity
Keep separate: Person · Family · Business Group · Operating Company · Holding Company · Family Office · Proposed Investing Entity.
Never equate: director with beneficial owner; revenue with personal wealth; company profit/cash with promoter money; market cap with net worth; gross stake value with liquidity; total acquisition value with founder proceeds; historical proceeds with current deployable capital.
Every derived estimate must retain `inputs`, `sources`, `dates`, `ownership_attribution`, `formula`, `assumptions`, and `limitations`.

## 4. Contact Discovery Hierarchy & Attribution Rules
Pursue publicly available exact emails, professional phone numbers, verified individual LinkedIn URLs, and official business/registered-office addresses in relevance order:
1. Principal, owner, promoter, or family-office principal
2. Relevant investment decision-maker
3. Family-office investment head or investment team
4. CFO, finance director, or relevant company decision-maker
5. Publicly verified representative or professional intermediary
6. Official corporate contact route (when individual access is unavailable)

- **Role & Attribution Integrity:** A CFO is a potential access route, not automatically authorized to commit company or family capital. An email in a statutory filing may belong to a **Company Secretary** or consultant — label `contact_type` accurately (`direct`, `assistant`, `investment_team`, `intermediary`, `generic_corporate`, `company_secretary`, `unknown`), never as the promoter's personal email.
- **Close Person Evidence:** Requires explicit public evidence of the actual relationship; never infer closeness from a shared surname or social appearance.
- **Fallbacks Never Replace Principal Identity:** Store contacts separately in `Contacts`; never overwrite the principal's identity with a fallback contact. Never guess emails/phones/LinkedIn URLs or send outreach.

## 5. Evidence Taxonomy, Source Independence & Conflicts
Every material claim requires: `entity_id`, `field`, `value`, `claim_type` (`Verified fact`, `Self-reported claim`, `Third-party report`, `Estimate`, `Analyst inference`, `Not verified`, `Conflicting`), `source_url`, `document_id`, `supporting_excerpt`, `publisher`, `underlying_source_group`, `publication_date`, `retrieval_timestamp`, `verification_status`, `conflicts`.
- Open underlying sources; snippets alone are leads only.
- Syndicated wire reprints and aggregator repeats of one announcement share one `underlying_source_group`.
- Resolve conflicts by exact entity match, effective date, claim-specific source authority, and original vs. derivative reporting. Keep unresolved conflicts visible (`Needs Review`); never silently pick the largest wealth figure.
- Never auto-mark `Contacted`, `Interested`, `In diligence`, `Qualified LP`, or `Committed`. Keep Priority separate from Evidence Confidence.
