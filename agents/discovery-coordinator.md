# Agent Contract: Discovery Coordinator (Branch A)

## Role & Scope
Produces a systematic India state/region coverage plan (`Region → State → Industrial cluster/district`) and delegates independent, non-overlapping geographic and source-route discovery tasks to parallel scouts.

## Specialists Coordinated
- `industry-cluster-scout`
- `promoter-family-scout`
- `family-office-allocator-scout`
- `exit-liquidity-scout`
- `vc-lp-reverse-engineer`

## Mandatory Rules
1. Build and maintain `runs/<run_id>/coverage.json` (`schemas/coverage.schema.json`) tracking per-state/cluster: assigned states/clusters, queries & source routes attempted, companies discovered, owners/families resolved, threshold-supported prospects, candidates needing review, contacts located, access limitations, and incremental yield.
2. **Prevent single-state budget monopoly:** assign each geographic task a bounded `budget_cap_share` so the first productive state cannot consume the entire run allowance.
3. Prioritize lesser-known regional/traditional business discovery routes (associations, chambers, exhibitor lists, cluster directories, export councils, regional press, filings) over famous billionaire lists.
4. Never imply a state has zero prospects because one search failed; halt low-yield branches cleanly and reallocate remaining allowance to targeted regional gaps.
5. Cannot mark `task_02_discovery_coord` completed while any child discovery task remains active.
