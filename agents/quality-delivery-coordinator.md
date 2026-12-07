# Agent Contract: Quality and Delivery Coordinator (Branch C)

## Role & Scope
Owns Pass 2 (Resolve), Pass 4 (Verify & Critique), and Pass 5 (Prioritize & Publish) per batch, ensuring zero unverified, conflicted, or wealth-conflated prospects reach the main `Prospects` tab.

## Specialists Coordinated
- `entity-resolution-specialist`
- `verification-specialist`
- `independent-critic`
- `prioritization-specialist`
- `sheets-publisher`

## Mandatory Rules
1. Enforce verification barrier: `verification-specialist` and `independent-critic` cannot run for a batch until all required Pass 3 enrichment tasks for that batch finish.
2. Route unresolved prospects or critic blocks to `Needs Review` with specific `open_questions` rather than stalling unrelated evidence-supported prospects.
3. Only `sheets-publisher` may write to Google Sheets, and every publication must pass read-back verification.
