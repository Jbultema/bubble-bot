"""Independent event-cluster scoring, with explicit abstention and falsification."""

from bubble_bot.contracts import AUTHORITY, finite
from bubble_bot.registry import DEPENDENCIES, HYPOTHESES, PILLARS, SCENARIOS


def hypothesis_scores(evidence):
    output = []
    for hid, (name, pillar, thesis, falsifier) in HYPOTHESES.items():
        clusters = {}
        for event in evidence:
            if event["verification"] != "verified" or event["source_tier"] > 3:
                continue
            for impact in event.get("impacts", []):
                if impact["hypothesis"] != hid:
                    continue
                weight = {1: 1.0, 2: 0.85, 3: 0.6}[event["source_tier"]]
                score = impact["strength"] * impact["direction"] * weight
                # One economic event contributes at most once per direction. Conflicts remain visible.
                cluster = clusters.setdefault(event["event_id"], {"support": 0.0, "counter": 0.0, "ids": []})
                side = "support" if score > 0 else "counter"
                cluster[side] = max(cluster[side], abs(score))
                cluster["ids"].append(event["id"])
        support = sum(c["support"] for c in clusters.values())
        counter = sum(c["counter"] for c in clusters.values())
        net = support - counter
        output.append(
            {
                "id": hid,
                "name": name,
                "pillar": pillar,
                "thesis": thesis,
                "falsifier": falsifier,
                "support": support,
                "counter": counter,
                "net": net,
                "event_clusters": len(clusters),
                "assessment": "unassessed"
                if not clusters
                else "contested"
                if support and counter
                else "supported"
                if net > 0
                else "weakened"
                if net < 0
                else "mixed",
                "evidence_ids": sorted({i for c in clusters.values() for i in c["ids"]}),
                "calibrated_probability": None,
            }
        )
    return output


def assess(market, credit, evidence, previous=None):
    f = market["features"]
    hypotheses = hypothesis_scores(evidence)
    lookup = {h["id"]: h for h in hypotheses}
    damage = f.get("QQQ.dd126")
    breadth = f.get("breadth.long")
    equity = "S4" if finite(damage) and damage <= -0.10 else "S1" if finite(damage) else "unknown"
    clocks = {
        "Equity": {
            "stage": equity,
            "basis": "Price damage only; valuation multiples are unavailable",
            "family": "equity_prices",
        },
        "Capital formation": {
            "stage": "unknown",
            "basis": "No qualified financing-volume or terms panel",
            "family": "financing",
        },
        "Credit": {
            "stage": "unknown",
            "basis": "Broad credit is context, not AI issuer refinancing evidence",
            "family": "issuer_credit",
        },
        "Industrial investment": {
            "stage": "unknown",
            "basis": "Actual spending, orders and funded projects are required",
            "family": "fundamentals",
        },
        "Operating earnings": {
            "stage": "unknown",
            "basis": "AI-specific revenue, margins and cash returns are not disclosed here",
            "family": "fundamentals",
        },
        "Macro transmission": {
            "stage": "unknown",
            "basis": "Broad credit plus real-activity deterioration required",
            "family": "macro",
        },
    }
    if lookup["H07"]["support"] >= 1.5 and lookup["H07"]["counter"] == 0:
        clocks["Credit"] |= {
            "stage": "S5",
            "basis": "Multiple verified financing-stress event clusters; qualitative inference",
        }
    if lookup["H11"]["support"] >= 1.5 and lookup["H11"]["counter"] == 0:
        clocks["Industrial investment"] |= {
            "stage": "S6",
            "basis": "Multiple verified contraction event clusters; aggregate coverage remains limited",
        }
    price_stress = finite(damage) and damage <= -0.10
    credit_widens = (
        credit.get("status") == "observed" and finite(credit.get("change_20_bp")) and credit["change_20_bp"] >= 50
    )
    rollover = "market fracture / structural confirmation missing" if price_stress else "no material price fracture"
    supported = [h for h in hypotheses if h["assessment"] == "supported"]
    scores = {
        "structural_vulnerability": {
            "classification": "not assessable" if not supported else "partial evidence",
            "direction": "unknown",
            "confidence": "insufficient structural coverage",
            "value": None,
        },
        "rollover_impulse": {
            "classification": rollover,
            "direction": "unknown",
            "confidence": "market evidence only",
            "value": None,
        },
        "systemic_transmission": {
            "classification": "broad-credit warning / macro unconfirmed" if credit_widens else "not established",
            "direction": "unknown",
            "confidence": "partial broad-market coverage",
            "value": None,
        },
    }
    scenarios = []
    for sid, (name, definition, ids, sign) in SCENARIOS.items():
        relevant = [lookup[i] for i in ids]
        has_evidence = any(h["event_clusters"] for h in relevant)
        evidence_score = sum(h["net"] for h in relevant) * sign if has_evidence else None
        scenarios.append(
            {
                "id": sid,
                "name": name,
                "definition": definition,
                "horizon_months": [3, 36],
                "status": "unresolved"
                if not has_evidence
                else "supporting evidence"
                if evidence_score > 0
                else "counterevidence"
                if evidence_score < 0
                else "mixed",
                "score": evidence_score,
                "subjective_probability": None,
                "calibrated_probability": None,
                "probability_status": "not_calibrated",
                "hypotheses": ids,
            }
        )
    pillars = []
    for pid, name in PILLARS.items():
        count = sum(e.get("pillar") == pid and e["verification"] == "verified" for e in evidence)
        status = "partial" if count or pid in {"P01", "P02", "P07", "P10", "P11"} else "missing"
        pillars.append({"id": pid, "name": name, "status": status, "verified_documents": count})
    prior = {h["id"]: h for h in (previous or {}).get("hypotheses", [])}
    changes = [
        {
            "hypothesis": h["id"],
            "before": prior[h["id"]]["assessment"],
            "after": h["assessment"],
            "evidence_ids": h["evidence_ids"],
        }
        for h in hypotheses
        if h["id"] in prior
        and tuple(h[k] for k in ("assessment", "support", "counter", "event_clusters"))
        != tuple(prior[h["id"]].get(k) for k in ("assessment", "support", "counter", "event_clusters"))
    ]
    return {
        "schema_version": "1.0.0",
        "producer": "bubble-bot",
        "authority": AUTHORITY,
        "status": "partial",
        **scores,
        "cycle_clocks": clocks,
        "hypotheses": hypotheses,
        "dependencies": DEPENDENCIES,
        "scenarios": scenarios,
        "pillars": pillars,
        "changes": changes,
        "breadth_counterargument": "Broad participation challenges indiscriminate liquidation"
        if finite(breadth) and breadth >= 0.5
        else "Broad participation is weak or unavailable",
        "signal_lineage": {
            "signal_families": ["equity_prices", "market_breadth", "broad_credit"],
            "incremental_information": sorted(
                {e["pillar"] for e in evidence if e["verification"] == "verified" and e.get("impacts")}
            ),
            "independent_of_trade_bot": False,
        },
        "evidence_ids": [e["id"] for e in evidence],
        "target_holdings": {},
        "limitations": [
            "Evidence scores are not probabilities or causal estimates.",
            "Absence of verified contraction evidence is not evidence that investment is healthy.",
            "Prices, breadth and volatility share the same source family across bots.",
            "No trade, exposure reduction, or strategy promotion is authorized.",
        ],
    }
