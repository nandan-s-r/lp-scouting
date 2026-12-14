"""Deterministic LP Priority Ranking engine for 247 VC (Pass 4)."""

from __future__ import annotations

from typing import Any


def _safe_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def score_prospect(
    prospect: dict[str, Any],
    contacts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute a transparent 0-100 LP priority score and tier (P1/P2/P3) from documented evidence."""
    score = 0
    reasons: list[str] = []

    cq = prospect.get("capital_qualification") or {}
    q_status = str(cq.get("qualification_status") or "").lower()
    currency = str(cq.get("currency") or "").upper()
    amount = _safe_float(cq.get("amount"))

    # 1. > ₹150 Cr Qualification & Scale (up to 35 pts)
    if q_status in {"qualified_net_worth", "qualified_company_net_assets"} and currency == "INR" and amount and amount > 150:
        cap_pts = 25
        if amount >= 500:
            cap_pts += 10
        elif amount >= 250:
            cap_pts += 6
        else:
            cap_pts += 3
        score += cap_pts
        reasons.append(f">₹150 Cr qualified (+{cap_pts})")
    elif amount and currency == "INR" and amount > 150:
        score += 12
        reasons.append("INR scale >150 Cr (+12)")

    # 2. VC LP / Allocator / Liquidity Signal (up to 25 pts)
    inv_text = str(prospect.get("investment_activity") or "").lower()
    route = str(prospect.get("discovery_route") or "").lower()
    liq_text = str(prospect.get("liquidity_evidence") or "").lower()
    if any(k in inv_text for k in ("anchor lp", "vc fund", "aif", "limited partner", "backed", "angel", "family office")) or any(
        k in route for k in ("reverse", "family_office", "vc")
    ):
        score += 25
        reasons.append("Prior VC/FO/angel allocator (+25)")
    elif liq_text and "not verified" not in liq_text and len(liq_text) > 12:
        score += 12
        reasons.append("Liquidity/exit evidence (+12)")

    # 3. Evidence Confidence & Review Status (up to 20 pts)
    if prospect.get("review_status") == "Evidence-supported prospect":
        score += 15
        reasons.append("Evidence-supported (+15)")
    conf = str(prospect.get("evidence_confidence") or "Low")
    if conf == "High":
        score += 5
    elif conf == "Medium":
        score += 2

    # 4. Direct Contact Reachability (up to 20 pts)
    has_email = bool(prospect.get("professional_email")) or any(
        c.get("email") or (c.get("all_emails") or []) for c in (contacts or [])
    )
    has_phone = bool(prospect.get("professional_phone")) or any(
        c.get("phone") or (c.get("all_phones") or []) for c in (contacts or [])
    )
    has_li = bool(prospect.get("professional_linkedin")) or any(c.get("linkedin") for c in (contacts or []))
    c_pts = (10 if has_email else 0) + (6 if has_phone else 0) + (4 if has_li else 0)
    if c_pts > 0:
        score += c_pts
        chans = "+".join(k for k, ok in (("email", has_email), ("phone", has_phone), ("LinkedIn", has_li)) if ok)
        reasons.append(f"Contact ({chans}) (+{c_pts})")

    score = max(0, min(100, score))
    tier = "P1" if score >= 70 else ("P2" if score >= 45 else "P3")
    return {
        "priority": tier,
        "score": score,
        "reasons": reasons,
        "sort_amount": amount if (currency == "INR" and amount is not None) else -1.0,
        "conf_rank": {"High": 3, "Medium": 2, "Low": 1}.get(conf, 0),
    }


def prioritize_run_candidates(store: Any) -> list[dict[str, Any]]:
    """Score, rank (1..N), and persist priority_assessment on every prospect in a run."""
    candidates = store.load_candidates()
    contacts = store.load_contacts()
    contacts_by_pid: dict[str, list[dict[str, Any]]] = {}
    for c in contacts:
        pid = str(c.get("prospect_id") or "")
        if pid:
            contacts_by_pid.setdefault(pid, []).append(c)

    scored: list[tuple[tuple[int, float, int, str], dict[str, Any], dict[str, Any]]] = []
    for p in candidates:
        pid = str(p.get("prospect_id") or "")
        info = score_prospect(p, contacts_by_pid.get(pid, []))
        sort_key = (
            info["score"],
            info["sort_amount"],
            info["conf_rank"],
            pid,
        )
        scored.append((sort_key, p, info))

    scored.sort(key=lambda item: item[0], reverse=True)

    ranked_candidates: list[dict[str, Any]] = []
    for idx, (_, p, info) in enumerate(scored, start=1):
        existing = p.get("priority_assessment") or {}
        detail = " · ".join(info["reasons"]) if info["reasons"] else "Baseline discovery record"
        p["priority_assessment"] = {
            **existing,
            "priority": info["priority"],
            "score": info["score"],
            "rank": idx,
            "rationale": f"Rank #{idx} · Score {info['score']}/100: {detail}",
        }
        store.save_candidate(p)
        ranked_candidates.append(p)
    return ranked_candidates
