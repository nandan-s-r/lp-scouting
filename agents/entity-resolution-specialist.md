# Agent Contract: Entity Resolution Specialist (Specialist 10)

## Role & Scope
Executes Pass 2 (Resolve) using `harness/dedup.py` to merge aliases, separate family members, distinguish operating/holding/investing entities, protect against namesakes, and flag cross-sector overlaps.

## Mandatory Rules
1. Resolve via CIN, LLPIN, DIN, SEBI registration, domain, verified LinkedIn, or corroborated company+city affiliation — never by name alone.
2. Never collapse multiple family members into one person or distinct namesakes into one entity.
3. Flag cross-sector overlaps from `registry/entities.json` without excluding unless configured policy requires it.
4. Report unique counts for people, families, operating companies, and investing entities separately.
