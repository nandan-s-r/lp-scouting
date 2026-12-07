"""Entity resolution, namesake protection, and cross-run / cross-sector overlap flagging."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from harness.registry import RegistryManager, normalize_sector
from harness.state import RunStateStore, utc_now


STRONG_ID_KEYS = ("cin", "llpin", "din", "sebi_reg", "domain", "linkedin_url", "ticker")


def _norm_text(value: str | None) -> str:
    if not value:
        return ""
    cleaned = re.sub(r"\b(pvt|private|ltd|limited|llp|inc|corp|india)\b", "", value.lower())
    return re.sub(r"[^a-z0-9]+", " ", cleaned).strip()


@dataclass
class DedupReport:
    canonical_entities: dict[str, dict[str, Any]]
    merged_entity_map: dict[str, str]
    namesake_alerts: list[dict[str, str]] = field(default_factory=list)
    prior_run_overlaps: list[dict[str, Any]] = field(default_factory=list)
    cross_sector_overlaps: list[dict[str, Any]] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)


def _find_strong_match(
    entity: dict[str, Any], pool: dict[str, dict[str, Any]]
) -> str | None:
    idents = entity.get("identifiers") or {}
    for key in STRONG_ID_KEYS:
        val = (idents.get(key) or "").strip().lower()
        if not val:
            continue
        for cand_id, cand in pool.items():
            cand_val = ((cand.get("identifiers") or {}).get(key) or "").strip().lower()
            if cand_val and cand_val == val and cand.get("entity_type") == entity.get("entity_type"):
                return cand_id
    return None


def _is_namesake_conflict(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a.get("entity_type") != "individual" or b.get("entity_type") != "individual":
        return False
    id_a = a.get("identifiers") or {}
    id_b = b.get("identifiers") or {}
    if id_a.get("din") and id_b.get("din") and id_a["din"] != id_b["din"]:
        return True
    if id_a.get("linkedin_url") and id_b.get("linkedin_url"):
        if id_a["linkedin_url"].rstrip("/").lower() != id_b["linkedin_url"].rstrip("/").lower():
            return True
    if a.get("family_id") and b.get("family_id") and a["family_id"] != b["family_id"]:
        return True
    city_a = _norm_text(a.get("city_or_cluster"))
    city_b = _norm_text(b.get("city_or_cluster"))
    parent_a = a.get("parent_entity_id") or ""
    parent_b = b.get("parent_entity_id") or ""
    if parent_a and parent_b and parent_a != parent_b:
        return True
    if city_a and city_b and city_a != city_b and not (a.get("family_id") and a.get("family_id") == b.get("family_id")):
        return True
    return False


def resolve_run_entities(
    store: RunStateStore,
    registry: RegistryManager,
    *,
    sector: str,
    cross_run_policy: str = "flag_and_retain",
    persist_registry: bool = True,
) -> DedupReport:
    """Resolve entities within a run and across prior runs, flagging overlaps without silent exclusion."""
    norm_sector = normalize_sector(sector)
    global_reg = registry.load_entities_registry()
    pool: dict[str, dict[str, Any]] = dict(global_reg["entities"])
    merged_map: dict[str, str] = {}
    namesake_alerts: list[dict[str, str]] = []
    prior_run_overlaps: list[dict[str, Any]] = []
    cross_sector_overlaps: list[dict[str, Any]] = []

    run_entities = store.load_entities()
    for ent in run_entities:
        eid = ent["entity_id"]
        match_id = _find_strong_match(ent, pool)

        if match_id is None:
            ent_name = _norm_text(ent.get("canonical_name"))
            for cand_id, cand in pool.items():
                if cand.get("entity_type") != ent.get("entity_type"):
                    continue
                if _norm_text(cand.get("canonical_name")) != ent_name or not ent_name:
                    continue
                if _is_namesake_conflict(ent, cand):
                    namesake_alerts.append(
                        {
                            "entity_a": eid,
                            "entity_b": cand_id,
                            "name": ent["canonical_name"],
                            "reason": "Shared name with distinct DIN/LinkedIn/company/city; kept separate.",
                        }
                    )
                    continue
                same_family = bool(ent.get("family_id") and ent.get("family_id") == cand.get("family_id"))
                same_parent = bool(
                    ent.get("parent_entity_id") and ent.get("parent_entity_id") == cand.get("parent_entity_id")
                )
                same_city = bool(
                    _norm_text(ent.get("city_or_cluster"))
                    and _norm_text(ent.get("city_or_cluster")) == _norm_text(cand.get("city_or_cluster"))
                )
                if ent.get("entity_type") != "individual" and (same_city or same_parent or same_family):
                    match_id = cand_id
                    break
                if ent.get("entity_type") == "individual" and (same_family or same_parent):
                    match_id = cand_id
                    break

        target_id = match_id if match_id is not None else eid
        existing_rec = dict(pool.get(target_id) or {})
        prior_runs = [r for r in (existing_rec.get("prior_run_ids") or []) if r != store.run_id]
        runs_seen = list(dict.fromkeys([*(existing_rec.get("prior_run_ids") or []), store.run_id]))
        sectors_seen = list(
            dict.fromkeys(
                [
                    *(existing_rec.get("cross_sector_appearances") or []),
                    *(ent.get("cross_sector_appearances") or []),
                    norm_sector,
                ]
            )
        )

        merged_record = dict(existing_rec or ent)
        aliases = list(
            dict.fromkeys(
                [*(existing_rec.get("aliases") or []), ent["canonical_name"], *(ent.get("aliases") or [])]
            )
        )
        if merged_record.get("canonical_name") in aliases:
            aliases = [a for a in aliases if a != merged_record["canonical_name"]]
        merged_record["aliases"] = aliases
        merged_record["cross_sector_appearances"] = sectors_seen
        merged_record["prior_run_ids"] = runs_seen
        merged_record["updated_at"] = utc_now()

        pool[target_id] = merged_record
        merged_map[eid] = target_id

        if prior_runs:
            prior_run_overlaps.append(
                {
                    "canonical_entity_id": target_id,
                    "name": merged_record["canonical_name"],
                    "prior_runs": prior_runs,
                    "excluded": cross_run_policy == "exclude_if_already_published",
                }
            )
        if len(sectors_seen) > 1:
            cross_sector_overlaps.append(
                {
                    "canonical_entity_id": target_id,
                    "name": merged_record["canonical_name"],
                    "sectors": sectors_seen,
                    "excluded": cross_run_policy == "exclude_if_already_published",
                }
            )

    overlap_runs_by_eid = {o["canonical_entity_id"]: o for o in prior_run_overlaps}
    overlap_sec_by_eid = {o["canonical_entity_id"]: o for o in cross_sector_overlaps}

    for prospect in store.load_candidates():
        eids = prospect.get("entity_ids") or {}
        prior_flags = list(prospect.get("prior_run_flags") or [])
        sec_flags = list(prospect.get("cross_sector_flags") or [])
        changed = False
        for role_key, raw_eid in list(eids.items()):
            if not raw_eid:
                continue
            canon_eid = merged_map.get(raw_eid, raw_eid)
            if canon_eid != raw_eid:
                eids[role_key] = canon_eid
                changed = True
            if canon_eid in overlap_runs_by_eid:
                ov = overlap_runs_by_eid[canon_eid]
                flag = f"Prior-run overlap ({', '.join(ov['prior_runs'])}) on {ov['name']}"
                if flag not in prior_flags:
                    prior_flags.append(flag)
                    changed = True
                if ov["excluded"] and prospect.get("review_status") != "Excluded":
                    prospect["review_status"] = "Excluded"
                    changed = True
            if canon_eid in overlap_sec_by_eid:
                ov_s = overlap_sec_by_eid[canon_eid]
                flag_s = f"Cross-sector overlap ({', '.join(ov_s['sectors'])}) on {ov_s['name']}"
                if flag_s not in sec_flags:
                    sec_flags.append(flag_s)
                    changed = True
        if changed:
            prospect["entity_ids"] = eids
            prospect["prior_run_flags"] = prior_flags
            prospect["cross_sector_flags"] = sec_flags
            store.save_candidate(prospect)

    if persist_registry:
        global_reg["entities"] = pool
        global_reg["aliases"].update({k: v for k, v in merged_map.items() if k != v})
        registry.save_entities_registry(global_reg)

    run_canon_ids = set(merged_map.values())
    canon_objs = [pool[cid] for cid in run_canon_ids if cid in pool]
    counts = {
        "unique_people": sum(
            1 for e in canon_objs if e["entity_type"] in {"individual", "beneficial_owner"}
        ),
        "unique_families": sum(1 for e in canon_objs if e["entity_type"] == "business_family"),
        "unique_operating_companies": sum(
            1 for e in canon_objs if e["entity_type"] == "operating_company"
        ),
        "unique_investing_entities": sum(
            1
            for e in canon_objs
            if e["entity_type"]
            in {"family_office", "family_investment_company", "holding_company", "other_vehicle"}
        ),
    }

    return DedupReport(
        canonical_entities={cid: pool[cid] for cid in run_canon_ids if cid in pool},
        merged_entity_map=merged_map,
        namesake_alerts=namesake_alerts,
        prior_run_overlaps=prior_run_overlaps,
        cross_sector_overlaps=cross_sector_overlaps,
        counts=counts,
    )
