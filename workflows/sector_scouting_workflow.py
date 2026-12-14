"""Antigravity `run_workflow` orchestration script for 5-pass batched LP scouting.

Demonstrated runtime globals supplied by Antigravity `run_workflow`:
`args`, `phase`, `agent`, `parallel`, `pipeline`, `log`.
Runs real concurrent child agents inside Antigravity IDE once preflight passes.
"""

from pathlib import Path
import json


def _read_contract(name: str) -> str:
    return (Path("agents") / f"{name}.md").read_text(encoding="utf-8")


run_id = args["run_id"]
sector = args["sector"]
clusters = args.get("clusters", [])
batch_size = int(args.get("batch_size", 5))

phase("Pass 0: Intake & Research Plan")
plan_schema = {
    "type": "object",
    "required": ["clusters", "source_routes", "exclusions", "open_questions"],
    "properties": {
        "clusters": {"type": "array", "items": {"type": "string"}},
        "source_routes": {"type": "array", "items": {"type": "string"}},
        "exclusions": {"type": "array", "items": {"type": "string"}},
        "open_questions": {"type": "array", "items": {"type": "string"}},
    },
}
plan = await agent(
    prompt=(
        f"{_read_contract('lead-orchestrator')}\n\n"
        f"Run ID: {run_id}. Sector: {sector} (India). "
        f"Load context/config.json, registry/sources.json, and runs/{run_id}/assignment.json. "
        f"Save plan to runs/{run_id}/plan.json and mark task_01_plan complete via python -m harness.cli."
    ),
    schema=plan_schema,
    role="Lead Orchestrator (Planning)",
)
target_clusters = clusters or plan["clusters"]

phase("Pass 1: Parallel Discovery by Cluster & Prospect Category")
disc_schema = {
    "type": "object",
    "required": ["cluster", "discovered_prospect_ids", "discovered_entity_ids", "source_states"],
    "properties": {
        "cluster": {"type": "string"},
        "discovered_prospect_ids": {"type": "array", "items": {"type": "string"}},
        "discovered_entity_ids": {"type": "array", "items": {"type": "string"}},
        "source_states": {"type": "object"},
    },
}
scout_contract = (
    _read_contract("industry-cluster-scout")
    + "\n\n"
    + _read_contract("promoter-family-scout")
    + "\n\n"
    + _read_contract("family-office-allocator-scout")
    + "\n\n"
    + _read_contract("vc-lp-reverse-engineer")
)
discovery_results = await parallel(
    target_clusters,
    lambda cluster: agent(
        prompt=(
            f"{scout_contract}\n\n"
            f"Run ID: {run_id}. Sector: {sector}. Cluster: {cluster}. "
            f"Use only connected Firecrawl MCP tools, respect shared URL cache & budget, "
            f"route around any restricted sources via SourceRegistry, persist entities and "
            f"Discovered prospect stubs under runs/{run_id}/, and return IDs."
        ),
        schema=disc_schema,
        role=f"Discovery Scout ({cluster})",
    ),
)

prospect_ids = sorted(
    {pid for item in discovery_results for pid in item["discovered_prospect_ids"]}
)

phase("Pass 2: Entity Resolution")
res_schema = {
    "type": "object",
    "required": ["resolved_prospect_ids", "namesake_alerts", "cross_sector_overlaps"],
    "properties": {
        "resolved_prospect_ids": {"type": "array", "items": {"type": "string"}},
        "namesake_alerts": {"type": "array", "items": {"type": "string"}},
        "cross_sector_overlaps": {"type": "array", "items": {"type": "string"}},
    },
}
resolution = await agent(
    prompt=(
        f"{_read_contract('entity-resolution-specialist')}\n\n"
        f"Run ID: {run_id}. Candidate prospect IDs: {json.dumps(prospect_ids)}. "
        f"Run `python -m harness.cli dedup-check --run-id {run_id}` and return canonical prospect IDs."
    ),
    schema=res_schema,
    role="Entity Resolution Specialist",
)
resolved_ids = resolution["resolved_prospect_ids"]
batches = [resolved_ids[i : i + batch_size] for i in range(0, len(resolved_ids), batch_size)]


async def _enrich_prospect(prospect_id: str) -> dict:
    enrichment_specs = [
        ("MCA & Identity", _read_contract("corporate-identity-mca-researcher")),
        ("Ownership & Financials", _read_contract("ownership-financial-researcher")),
        ("Exit & Liquidity", _read_contract("exit-liquidity-scout")),
        ("Investment Activity", _read_contract("investment-activity-researcher")),
        ("Contact & Profile", _read_contract("professional-profile-contact-researcher")),
    ]
    enr_schema = {"type": "object", "required": ["prospect_id", "claim_ids"]}
    await parallel(
        enrichment_specs,
        lambda spec: agent(
            prompt=(
                f"{spec[1]}\n\nRun ID: {run_id}. Prospect ID: {prospect_id}. "
                f"Reuse cached files in runs/{run_id}/cache/ before scraping. "
                f"Persist ClaimEvidence JSONs and update runs/{run_id}/candidates/{prospect_id}.json."
            ),
            schema=enr_schema,
            role=f"{spec[0]} ({prospect_id})",
        ),
    )

    ver_res = await agent(
        prompt=(
            f"{_read_contract('verification-specialist')}\n\n"
            f"Run ID: {run_id}. Prospect ID: {prospect_id}. "
            f"Verify source independence, effective dates, and conflicts."
        ),
        schema={"type": "object", "required": ["prospect_id", "verdict"]},
        role=f"Verification ({prospect_id})",
    )
    crit_res = await agent(
        prompt=(
            f"{_read_contract('independent-critic')}\n\n"
            f"Run ID: {run_id}. Prospect ID: {prospect_id}. Verification: {json.dumps(ver_res)}. "
            f"Audit raw ClaimEvidence directly and issue final ReviewDecision."
        ),
        schema={"type": "object", "required": ["prospect_id", "verdict"]},
        role=f"Independent Critic ({prospect_id})",
    )
    prio_res = await agent(
        prompt=(
            f"{_read_contract('prioritization-specialist')}\n\n"
            f"Run ID: {run_id}. Prospect ID: {prospect_id}. Critic: {json.dumps(crit_res)}. "
            f"Assign transparent priority & LP-type distinction without touching analyst statuses."
        ),
        schema={"type": "object", "required": ["prospect_id", "priority"]},
        role=f"Prioritization ({prospect_id})",
    )
    return prio_res


async def _process_batch(batch_index_and_ids: tuple[int, list[str]]) -> dict:
    idx, batch_ids = batch_index_and_ids
    phase(f"Pass 3-5 Batch {idx + 1} ({len(batch_ids)} prospects)")
    reviewed = await parallel(batch_ids, _enrich_prospect)
    pub = await agent(
        prompt=(
            f"{_read_contract('sheets-publisher')}\n\n"
            f"Run ID: {run_id}. Sector: {sector}. Batch: {idx + 1}. "
            f"Run `python -m harness.cli validate-run --run-id {run_id}`, "
            f"create or reuse THIS RUN's spreadsheet (new spreadsheet for every new run, 5 tabs: "
            f"Prospects, Needs Review, Contacts, Evidence, Coverage and Usage), upsert batch rows "
            f"preserving analyst notes/statuses, and verify via read-back."
        ),
        schema={"type": "object", "required": ["spreadsheet_id", "spreadsheet_url", "verified_readback"]},
        role=f"Sheets Publisher (Batch {idx + 1})",
    )
    return {"batch": idx + 1, "reviewed": reviewed, "publication": pub}


batch_outputs = await pipeline(list(enumerate(batches)), _process_batch)
log(f"Completed run {run_id} across {len(batch_outputs)} batches.")
{"run_id": run_id, "batches": batch_outputs}
