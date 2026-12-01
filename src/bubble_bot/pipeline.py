"""Manual, immutable advisory publication using shared ecosystem evidence."""

import fcntl
import json
from importlib.metadata import version
from pathlib import Path

import exchange_calendars as xcals
import pandas as pd

from bubble_bot.adapters import company_financials, credit_state, import_news, latest_completed, shared_inputs
from bubble_bot.analyst import analyze, markdown
from bubble_bot.assessment import assess
from bubble_bot.contracts import AUTHORITY, digest, key, now, verify_run, write_json
from bubble_bot.features import compute, snapshot
from bubble_bot.registry import LAYERS
from bubble_bot.research import evaluate_warnings, match_analogs
from bubble_bot.store import Store


def calendar():
    return xcals.get_calendar("XNYS", start="1990-01-01", end="2040-12-31")


def latest(root):
    pointer = Path(root) / "reports/latest.json"
    if not pointer.exists():
        return None, None
    meta = json.loads(pointer.read_text())
    folder = Path(meta["report"])
    if digest(folder / "manifest.json") != meta["manifest_sha256"]:
        raise ValueError("Bubble Bot publication pointer mismatch")
    return verify_run(folder), folder


def run(root, workspace, *, bundle=None, context=None, refresh_sources=False, cadence="daily"):
    root = Path(root)
    (root / "data").mkdir(parents=True, exist_ok=True)
    with (root / "data/update.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        return _run(root, workspace, bundle=bundle, context=context, refresh_sources=refresh_sources, cadence=cadence)


def _run(root, workspace, *, bundle, context, refresh_sources, cadence):
    if cadence not in {"daily", "weekly"}:
        raise ValueError("Unknown research cadence")
    initial_code = {str(p.relative_to(root)): digest(p) for p in sorted((root / "src").rglob("*.py"))}
    captured = now()
    if refresh_sources:
        from bubble_bot.issuer_releases import capture

        capture(root / "data/issuer-releases" / pd.Timestamp(captured).strftime("%Y%m%dT%H%M%S%fZ"))
        captured = now()
    prices, inputs, source = shared_inputs(workspace, bundle=bundle, context=context)
    cal = calendar()
    completed = latest_completed(cal, captured).tz_localize(None)
    prices = prices.loc[:completed]
    expected_prices = cal.sessions_in_range(prices.index[0], prices.index[-1]).tz_localize(None)
    if not prices.index.equals(expected_prices) or prices[["QQQ", "SPY"]].isna().any().any():
        raise ValueError("Shared benchmark history has missing or invalid exchange sessions; no fill-forward permitted")
    tickers = sorted(
        {t for values in LAYERS.values() for t in values}
        | {
            "SPY",
            "QQQ",
            "RSP",
            "SMH",
            "IWM",
            "HYG",
            "LQD",
            "IEF",
            "GLD",
            "TLT",
            "XLB",
            "XLE",
            "XLF",
            "XLI",
            "XLK",
            "XLP",
            "XLU",
            "XLV",
            "XLY",
        }
    )
    prices = prices.reindex(columns=[t for t in tickers if t in prices])
    features = compute(prices)
    market = snapshot(prices, features)
    credit = credit_state(inputs, captured)
    prior, prior_folder = latest(root)
    store = Store(root / "data/evidence.sqlite")
    try:
        issuer_financials = []
        ir_captures = sorted((root / "data/issuer-releases").glob("*/manifest.json"))
        if ir_captures:
            from bubble_bot.issuer_releases import read as read_issuer_releases

            issuer_financials = read_issuer_releases(ir_captures[-1].parent, captured, store)
            source["hashes"]["issuer_release_manifest"] = digest(ir_captures[-1])
        import_news(inputs, store)
        evidence = store.evidence(captured)
        active_evidence = [
            e
            for e in evidence
            if pd.Timestamp(e.get("review_after", pd.Timestamp(e["published_at"]) + pd.Timedelta(days=90)))
            >= pd.Timestamp(captured)
        ]
        state = assess(market, credit, active_evidence, prior)
        outcomes = store.evaluate(prices.QQQ, cal)
        forecasts = store.forecasts()
        custom_scenarios = store.scenarios()
    finally:
        store.close()
    run_id = pd.Timestamp(captured).strftime("%Y%m%dT%H%M%S%fZ")
    folder = root / "reports/runs" / run_id
    folder.mkdir(parents=True, exist_ok=False)
    financials = []
    captures = sorted((root / "data/sec").glob("*/manifest.json"))
    if captures:
        financials = company_financials(captures[-1].parent, as_of=captured)
        source["hashes"]["sec_manifest"] = digest(captures[-1])
    admitted = {row["ticker"]: row for row in financials}
    admitted.update({row["ticker"]: row for row in issuer_financials})
    financials = list(admitted.values())
    if issuer_financials:
        state["cycle_clocks"]["Industrial investment"]["basis"] = (
            "Reported cash spending is available for a small consolidated issuer sample; aggregate AI orders and project commitments remain unassessed"
        )
    analogs = match_analogs(features, prices)
    warnings = [r for horizon in (20, 60) for r in evaluate_warnings(features, prices, horizon=horizon)]
    stale = str(prices.index[-1].date()) != str(completed.date())
    state |= {
        "run_id": run_id,
        "cadence": cadence,
        "as_of": captured,
        "market_date": str(prices.index[-1].date()),
        "expected_session": str(completed.date()),
        "stale_prices": stale,
        "market": market,
        "credit": credit,
        "financials": financials,
        "custom_scenarios": custom_scenarios,
        "analogs": analogs,
        "alternative_analogs": match_analogs(features, prices, method="mahalanobis"),
        "warning_validation": warnings,
        "evidence": evidence,
        "evidence_review": {
            "active": len(active_evidence),
            "expired_requires_review": len(evidence) - len(active_evidence),
            "default_review_days": 90,
        },
        "source": source,
        "prior_run_id": prior.get("run_id") if prior else None,
        "cycle_tracker_context": inputs.get("cycle_tracker", []),
        "prospective": {
            "registered": len(forecasts),
            "resolved": len(outcomes),
            "outcomes": outcomes,
            "skill_status": "not_established",
            "automatic_registration": False,
        },
        "data_quality": {
            "stale_sources": ["shared_prices"] if stale else [],
            "missing_critical_sources": [
                "AI issuer spreads / project financing",
                "AI-specific marginal returns",
                "Utilization / quality-adjusted pricing",
                "Survivor-free historical investment cohorts",
                "Point-in-time consensus / IPO cohorts / original macro vintages",
            ],
            "structural_probabilities_calibrated": False,
        },
    }
    if prior:
        old = prior["market"]["features"]
        state["market_changes"] = {
            k: v - old[k]
            for k, v in market["features"].items()
            if v is not None and old.get(k) is not None and k in {"QQQ.dd126", "breadth.long", "QQQ.r20"}
        }
    else:
        state["market_changes"] = {}
    from bubble_bot.ecosystem import capture as ecosystem_capture

    try:
        state["ecosystem"] = ecosystem_capture(workspace, state["market_date"], at=captured, context=context)
    except (ValueError, OSError, KeyError) as exc:
        state["ecosystem"] = {"coverage": [{"System": "ecosystem", "Status": "unavailable", "Limit": type(exc).__name__}], "facts": []}
    try:
        from bubble_bot.historical_lab import read_history

        historical_folder, _historical_meta = read_history(root)
        summary = json.loads((historical_folder / "summary.json").read_text())
        state["historical_research"] = {**summary, "manifest_sha256": digest(historical_folder / "manifest.json"),
                                        "placement": json.loads((historical_folder / "historical_placement.json").read_text()),
                                        "cases": json.loads(pd.read_csv(historical_folder / "episodes.csv").to_json(orient="records"))}
    except (OSError, ValueError, KeyError):
        state["historical_research"] = {}
    analysis = analyze(state, root=root)
    state["narration"] = {"mode": analysis["mode"], "evidence_sha256": analysis["evidence_sha256"],
                          "review_accepted": bool(isinstance(analysis.get("review"), dict) and analysis["review"].get("accepted")),
                          "qualification": analysis["qualification"], "markdown": markdown(analysis), "error": analysis.get("error")}
    write_json(folder / "state.json", state)
    write_json(folder / "analysis.json", analysis)
    write_json(folder / "shared_context.json", inputs)
    readout = markdown(analysis)
    if cadence == "weekly":
        from bubble_bot.analyst import weekly_appendix

        readout += weekly_appendix(state)
    (folder / "readout.md").write_text(readout)
    prices.to_parquet(folder / "prices.parquet")
    cols = [
        c
        for c in features
        if c.startswith(("QQQ.", "SPY.", "RSP.relative", "SMH.relative", "breadth.", "market.", "vol."))
    ]
    features[cols].to_parquet(folder / "features.parquet")
    history = []
    if prior_folder:
        history = pd.read_parquet(prior_folder / "thesis_history.parquet").to_dict("records")
    history.append(
        {
            "run_id": run_id,
            "captured_at": captured,
            "market_date": state["market_date"],
            **{name: row["stage"] for name, row in state["cycle_clocks"].items()},
        }
    )
    pd.DataFrame(history).to_parquet(folder / "thesis_history.parquet", index=False)
    code = {str(p.relative_to(root)): digest(p) for p in sorted((root / "src").rglob("*.py"))}
    if code != initial_code:
        raise ValueError("Research code changed during the run; prior publication retained")
    manifest = {
        "schema_version": 1,
        "producer": "bubble-bot",
        "created_at": captured,
        "authority": AUTHORITY,
        "code_sha256": key(code),
        "code_files": code,
        "configuration_sha256": digest(root / "pyproject.toml") if (root / "pyproject.toml").exists() else None,
        "environment": {
            name: version(name)
            for name in ("numpy", "pandas", "pyarrow", "plotly", "streamlit", "exchange-calendars", "scipy", "lxml")
        },
        "source": source,
        "artifacts": {p.name: digest(p) for p in sorted(folder.iterdir()) if p.is_file()},
    }
    write_json(folder / "manifest.json", manifest)
    verify_run(folder)
    write_json(
        root / "reports/latest.json",
        {"report": str(folder.resolve()), "manifest_sha256": digest(folder / "manifest.json")},
    )
    return folder
