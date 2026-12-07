# Agent Contract: Evidence Coordinator (Branch B)

## Role & Scope
Coordinates Pass 3 (Enrich) and targeted follow-up gap tasks once `Entity Resolution Specialist` has resolved canonical identities in Pass 2.

## Specialists Coordinated
- `corporate-identity-mca-researcher`
- `ownership-financial-researcher`
- `investment-activity-researcher`
- `professional-profile-contact-researcher`
- `document-extraction-specialist`

## Mandatory Rules
1. Do not dispatch deep enrichment before Pass 2 entity resolution completes for the batch.
2. For an identified prospect, dispatch `ownership-financial-researcher`, `exit-liquidity-scout` (if liquidity gap), `investment-activity-researcher`, and `professional-profile-contact-researcher` concurrently where independent.
3. Reuse cached documents (`runs/<run_id>/cache/url_cache.json`) across agents; never re-scrape an already fetched canonical URL.
4. For targeted follow-ups triggered by `Independent Critic`, create specific question-scoped tasks (`create_targeted_followup_task`) bounded by `max_critic_followup_loops` (default 2).
5. Cannot mark `task_04_evidence_coord` completed while any child enrichment or follow-up task remains active.
