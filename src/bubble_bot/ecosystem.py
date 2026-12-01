"""Source-qualified ecosystem context; no accounts and no manufactured consensus."""

import json
import re
from pathlib import Path

import pandas as pd

from bubble_bot.adapters import verified_file
from bubble_bot.contracts import digest, finite, now

BOT_LABELS = {"trade-bot": "Trade Bot / frozen technology control", "swing-trader": "Swing / monthly ETF control",
              "rotation-trader": "Rotation / native-specification control"}


def capture(workspace, market_date, *, at=None, context=None):
    workspace = Path(workspace)
    at = pd.Timestamp(at or now())
    synchronized = context is not None and (Path(context) / "ecosystem_receipt.json").exists()
    if synchronized:
        root = Path(context)
        receipt_path = root / "ecosystem_receipt.json"
        manifest = json.loads(receipt_path.read_text())
        if manifest.get("public_evidence_only") is not True or manifest.get("schema_version") != 1:
            raise ValueError("Unqualified synchronized ecosystem pack")
        artifacts = manifest["artifacts"]
        pack_name = "ecosystem_pack.json"
        pack = json.loads(verified_file(root, pack_name, artifacts).read_text())
        close = pack["as_of_session"]
        if close > market_date or pd.Timestamp(manifest["captured_at_utc"]) > at:
            raise ValueError("Future synchronized ecosystem evidence")
        source_identity = digest(receipt_path)
        analysis_name = "ecosystem_analysis.json"
    else:
        pointer = json.loads((workspace / "reports/market-desk/latest.json").read_text())
        root = Path(pointer["report"])
        if digest(root / "manifest.json") != pointer["manifest_sha256"]:
            raise ValueError("Ecosystem publication identity mismatch")
        manifest = json.loads((root / "manifest.json").read_text())
        candidates = [s for s in manifest["sessions"] if s <= market_date]
        if not candidates:
            raise ValueError("No ecosystem close at or before this market date")
        close = candidates[-1]
        artifacts = manifest["artifacts"]
        pack_name = f"sessions/{close}/pack.json"
        pack = json.loads(verified_file(root, pack_name, artifacts).read_text())
        source_identity = pointer["manifest_sha256"]
        analysis_name = "desk_analysis.json"
    coverage, facts = [], []
    for item in pack["facts"]:
        if finite(item.get("value")):
            facts.append({"id": "ecosystem." + item["id"], "value": item["value"], "unit": item.get("unit"),
                          "label": item["label"], "source": "Portfolio Lab verified close pack", "observed": close,
                          "qualification": "Reconstructed research control, not a captured allocation recommendation"})
    if analysis_name in artifacts:
        prior_analysis = json.loads(verified_file(root, analysis_name, artifacts).read_text())
        if prior_analysis.get("evidence", {}).get("as_of_session") == close:
            for item in prior_analysis["evidence"].get("facts", []):
                if item["id"].startswith("macro.metric.") and finite(item.get("value")):
                    facts.append({"id": "ecosystem." + item["id"], "value": item["value"], "unit": item.get("unit"),
                                  "label": item["label"], "observed": item.get("observation"),
                                  "source": item.get("source_url", item.get("source")),
                                  "qualification": "Current revised derived macro measure; not a historical release surprise"})
    bots = []
    for item in pack["bots"]:
        row = {k: item.get(k) for k in ("system", "as_of", "status", "eligible_for_comparison", "equity_risk_proxy", "cash",
                    "defensive_proxy_exposure", "cash_change_5", "cash_change_21", "last_target_change", "reason", "semantics")}
        row["label"] = BOT_LABELS.get(item["system"], item["system"])
        row["selection_cadence"] = next((item.get("rules", {}).get(k) for k in ("control_selection_cadence", "cadence", "rebalance")
                                          if item.get("rules", {}).get(k) is not None), "Not supplied")
        row["latest_price_close_matches"] = close == market_date
        bots.append(row)
        coverage.append({"System": item["system"], "Evidence": row["label"], "Observed": item.get("as_of"),
                         "Status": "same_close" if close == market_date and item.get("eligible_for_comparison") else "dated_or_excluded",
                         "Limit": "Control is not necessarily the currently promoted native strategy"})
    macro_rows, positioning, events, cycle = [], [], [], []
    hashes = {"ecosystem_source_identity": source_identity, "pack": digest(root / pack_name)}
    for name, kind in (("trade-bot/macro_context.json", "macro"), ("position_bot.json", "positioning"),
                       ("fundamental_event.json", "event"), ("trade-bot/cycle_context.json", "cycle"),
                       ("trade-bot/interpretation_context.json", "operating")):
        relative = name if synchronized else "context/" + name
        if relative not in artifacts:
            coverage.append({"System": kind, "Status": "missing", "Limit": "No hash-bound source capture in this archive"})
            continue
        path = verified_file(root, relative, artifacts)
        hashes[kind] = digest(path)
        data = json.loads(path.read_text())
        captured = pd.Timestamp(data.get("captured_at_utc")) if isinstance(data, dict) and data.get("captured_at_utc") else None
        if captured is not None and (captured.tzinfo is None or captured > at):
            coverage.append({"System": kind, "Status": "future_or_ambiguous_capture_excluded"})
            continue
        if kind == "macro":
            for series in data.get("series", []):
                observations = sorted([o for o in series.get("observations", []) if finite(o.get("value")) and o["observation_date"] <= market_date], key=lambda o: o["observation_date"])
                if not observations:
                    continue
                last = observations[-1]
                macro_rows.append({"Series": series["id"], "Indicator": series["name"], "Category": series.get("category"),
                                   "Latest": last["value"], "Change / 20 observations": last["value"] - observations[-21]["value"] if len(observations) > 20 else None,
                                   "Observed": last["observation_date"], "Age / days": (pd.Timestamp(market_date)-pd.Timestamp(last["observation_date"])).days,
                                   "Source": series.get("source_url"), "Vintage": "current revised capture; not historical close-known"})
            coverage.append({"System": "Trade Bot macro", "Status": "current_revised_context", "Observed": str(captured),
                             "Evidence": f"{len(macro_rows)} series exposed; changes measured in observations, not uniform calendar months",
                             "Limit": "Observation date is not original release availability; do not replay these values into the past"})
        elif kind == "positioning":
            for item in data.get("observations", []):
                release = pd.Timestamp(item.get("scheduled_release_at"))
                if pd.isna(release) or release.tzinfo is None or release > at:
                    continue
                positioning.append({k: item.get(k) for k in ("ticker", "report_date", "scheduled_release_at", "fresh", "timing_quality",
                                      "asset_net_fraction_open_interest", "fast_net_fraction_open_interest", "participant_semantics")})
            coverage.append({"System": "Position Bot", "Observed": data.get("as_of_session"), "Status": data.get("status"),
                             "Evidence": f"{len(positioning)} positioning observations", "Limit": data.get("qualification")})
        elif kind == "event":
            for item in data.get("news", {}).get("items", []):
                available = pd.Timestamp(item.get("available_at_utc"))
                if pd.isna(available) or available.tzinfo is None or available > at:
                    continue
                title = item.get("display_title", item.get("title", ""))
                relevant = bool(re.search(r"\b(AI|artificial intelligence|data.?cent(?:er|re)|Nvidia|CoreWeave|Anthropic|OpenAI|semiconductor|credit|financing)\b", title, re.IGNORECASE))
                if relevant:
                    events.append({"title": title, "source": item.get("source"), "url": item.get("url"),
                                   "coverage": item.get("coverage"), "content_kind": item.get("content_kind"),
                                   "available_at": available.isoformat(), "reported_not_established_cause": True})
            coverage.append({"System": "Event Trader", "Status": data.get("status", data.get("data_qualification", {}).get("status")),
                             "Observed": str(captured), "Evidence": f"{len(events)} relevant dated news observations",
                             "Limit": "; ".join(data.get("errors", [])) or "News observations are not validated event-trading signals"})
        elif kind == "cycle":
            for item in data[:20]:
                if item.get("market_date", "9999") > market_date:
                    continue
                matches = re.findall(r"Dominant nowcast phase:\s*\*\*([a-z_]+)\*\*", item.get("readout", ""))
                prose = matches[0] if matches else None
                cycle.append({"market_date": item.get("market_date"), "phase": item.get("dominant_phase"),
                              "heuristic_score": item.get("dominant_phase_probability"), "prose_phase": prose,
                              "phase_conflict": prose is not None and prose != item.get("dominant_phase"),
                              "qualification": "Market-path heuristic; raw score is not calibrated forecast confidence"})
            coverage.append({"System": "Cycle Tracker", "Status": "conflicted" if any(r["phase_conflict"] for r in cycle) else "dated_heuristic",
                             "Observed": cycle[0]["market_date"] if cycle else None,
                             "Limit": "Header and narrative disagreement must be shown, not resolved by selecting the preferred phase"})
        else:
            decision = data.get("tables", {}).get("operating_decision", [])
            for row in decision[:1]:
                for metric in ("target_defensive_weight", "risk_budget_multiplier"):
                    if finite(row.get(metric)):
                        facts.append({"id": "ecosystem.operating." + metric, "value": row[metric], "unit": "percent" if metric.endswith("weight") else "number",
                                      "label": "Promoted Trade Bot " + metric.replace("_", " "), "observed": data.get("market_date"),
                                      "source": "Trade Bot operating decision", "qualification": "Separate from the frozen control; no account holdings"})
    return {"as_of_session": close, "requested_price_close": market_date, "captured_at": at.isoformat(),
            "facts": facts, "bots": bots, "macro": macro_rows, "positioning": positioning, "news": events,
            "cycle_tracker": cycle, "coverage": coverage, "source_hashes": hashes,
            "synchronized_current_inputs": synchronized,
            "authority": "interpretation_only", "account_data_allowed": False,
            "unresolved_dimensions": ["AI issuer credit and completed financing terms", "AI-specific paid demand and incremental capital returns",
                                      "Verified index inclusion / lock-up records", "Original-vintage historical macro and complete historical event cohorts"]}
