"""Availability-bounded hypothesis replay. Ex-post labels never enter the signal builder."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from bubble_bot.contracts import AUTHORITY, digest, key, now, write_json
from bubble_bot.history_sources import archived_observations
from bubble_bot.pipeline import calendar, latest
from bubble_bot.research import forward_outcome

PROTOCOL = {
    "version": "historical-hypotheses-1",
    "registration_status": "retrospective_protocol_frozen_before_this_run_not_historical_preregistration",
    "publication_lags_sessions": [0, 1, 5], "base_publication_lag_sessions": 1,
    "severity_multipliers": [.8, 1., 1.2], "base_severity": 1.,
    "horizons_sessions": [21, 63, 126], "market_loss_threshold": .10,
    "economic_horizons_calendar_days": [182, 365],
    "demand_drawdown": -.10, "utilization_drop_pp": -5.,
    "supply_months_increase": .25, "credit_net_tightening_percent": 20.,
    "oil_supply_excess_fraction": .01, "inventory_increase": .10,
    "capacity_minus_demand_growth": .10, "minimum_distinct_releases": 3,
    "calendar_sampling": "last_exchange_session_each_week",
    "historical_llm_scoring": False,
    "hypothesis_selection": "Fixed economic mechanisms; no best variant selection or allocation promotion",
}
RULES = {
    "demand_rollover": "Demand below its trailing observed-release peak",
    "utilization_pressure": "Capacity utilization below its observed-release peak",
    "supply_pressure": "Supply or capacity outpacing demand / inventory accumulation",
    "financing_tightening": "Sector credit standards materially tightening",
    "confirmed_deterioration": "At least two observed economic dimensions deteriorating",
}
METRICS = {
    "demand": ["housing_starts_saar_thousands", "usgs_copper_reported_refined_consumption"],
    "utilization": ["fed_g17_semiconductor_capacity_utilization"],
    "supply_months": ["housing_new_home_months_supply"],
    "financing": ["sloos_mortgage_credit_tightening"],
    "inventory": ["eia_steo_oecd_commercial_inventory"],
    "production": ["eia_steo_world_liquids_production"],
    "consumption": ["eia_steo_world_liquids_consumption"],
}


def availability_day(release, sessions, lag):
    index = sessions.searchsorted(pd.Timestamp(release), side="left") + lag
    return sessions[index] if index < len(sessions) else pd.NaT


def release_features(observations, origins, *, publication_lag=1):
    """Only publication-bounded, non-rebased levels; no episode type or outcome input."""
    cal = calendar()
    sessions = cal.sessions.tz_localize(None)
    result = pd.DataFrame(index=pd.DatetimeIndex(origins, name="origin"))
    available = observations.loc[observations.source_eligible & observations.trend_comparable].copy()
    available["effective_date"] = [availability_day(d, sessions, publication_lag) for d in available.available_date]
    for name, identifiers in METRICS.items():
        data = available.loc[available.metric.isin(identifiers)].copy()
        if data.empty:
            continue
        # Same-release historical tables become available together, never backdated.
        data = data.sort_values(["effective_date", "period_end"]).drop_duplicates("effective_date", keep="last")
        data = data.set_index("effective_date").sort_index()
        level = data.value
        trailing = level.rolling("550D", min_periods=3)
        transformed = pd.DataFrame({name + ".level": level,
                                    name + ".drawdown": level / trailing.max() - 1,
                                    name + ".from_peak_pp": level - trailing.max(),
                                    name + ".from_median": level / trailing.median() - 1,
                                    name + ".release": data.available_date,
                                    name + ".effective": data.index,
                                    name + ".row_id": data.row_id})
        merged = pd.merge_asof(result.reset_index()[["origin"]], transformed.reset_index(),
                               left_on="origin", right_on="effective_date", direction="backward").set_index("origin")
        maximum_age = 450 if name == "demand" and data.metric.str.startswith("usgs").all() else 180 if name in {"utilization", "financing"} else 90
        stale = (merged.index.to_series() - merged[name + ".release"]).dt.days > maximum_age
        for col in transformed.columns:
            result[col] = merged[col].mask(stale)
    if {"production.level", "consumption.level"}.issubset(result):
        same_release = result["production.release"].eq(result["consumption.release"])
        result["supply.excess"] = (result["production.level"] / result["consumption.level"] - 1).where(same_release)
    result["known_families"] = [len(set(available.loc[(available.effective_date <= day) &
                                  (available.available_date >= day - pd.Timedelta(days=450)), "family"])) for day in result.index] if len(available) else 0
    return result


def flags_from_features(features, severity=1.):
    def condition(column, threshold, higher=False):
        values = features.get(column, pd.Series(np.nan, index=features.index))
        result = (values >= threshold if higher else values <= threshold).astype(float)
        return result.where(values.notna())

    demand = condition("demand.drawdown", PROTOCOL["demand_drawdown"] * severity)
    utilization = condition("utilization.from_peak_pp", PROTOCOL["utilization_drop_pp"] * severity)
    supply = condition("supply_months.from_median", PROTOCOL["supply_months_increase"] * severity, True)
    inventory = condition("inventory.from_median", PROTOCOL["inventory_increase"] * severity, True)
    excess = condition("supply.excess", PROTOCOL["oil_supply_excess_fraction"] * severity, True)
    financing = condition("financing.level", PROTOCOL["credit_net_tightening_percent"] * severity, True)
    # Missing dimensions remain unknown; a known negative is not fabricated from absence.
    supply_dimensions = pd.concat([supply, inventory, excess], axis=1)
    supply_flag = supply_dimensions.max(axis=1, skipna=True)
    dimensions = pd.concat([demand, utilization, supply_flag, financing], axis=1)
    confirmed = dimensions.sum(axis=1).ge(2).astype(float).where(dimensions.notna().sum(axis=1).ge(2))
    return pd.DataFrame({"demand_rollover": demand, "utilization_pressure": utilization, "supply_pressure": supply_flag,
                         "financing_tightening": financing, "confirmed_deterioration": confirmed}, index=features.index)


def weekly_origins(start, end):
    sessions = calendar().sessions_in_range(start, end).tz_localize(None)
    if not len(sessions):
        return sessions
    return pd.DatetimeIndex(pd.Series(sessions, index=sessions).resample("W-FRI").last().dropna().to_numpy())


def price_at_origins(prices, market, origins):
    result = pd.DataFrame(index=origins)
    if market not in prices:
        return result
    series = prices[market].dropna()
    sessions = calendar().sessions_in_range(series.index[0], series.index[-1]).tz_localize(None)
    series = series.reindex(sessions)
    result["price"] = series.reindex(origins)
    result["price_drawdown"] = (series / series.rolling(252, min_periods=126).max() - 1).reindex(origins)
    result["below_200"] = (series < series.rolling(200, min_periods=200).mean()).astype(float).where(series.rolling(200).count().eq(200)).reindex(origins)
    for horizon in PROTOCOL["horizons_sessions"]:
        for day in origins:
            if day not in series.index:
                continue
            position = series.index.get_loc(day)
            outcome = forward_outcome(series.iloc[position:position+horizon+1], horizon)
            if outcome:
                for field, value in outcome.items():
                    result.loc[day, f"future_{horizon}.{field}"] = value
    return result


def target_state(day, event, end, horizon):
    """Resolved economic labels live in evaluation only, not in release_features."""
    future = day + pd.Timedelta(days=horizon)
    if pd.notna(event):
        if day >= event:
            return None
        return bool(event <= future) if event <= future or future <= end else None
    return False if future <= end else None


def score_flags(frame, flag, event, *, horizon, nonoverlap=True):
    rows = frame.loc[frame[flag].notna() & frame[event].notna()].sort_values("origin").copy()
    if str(event).startswith("loss_"):
        rows = rows.loc[rows.get("below_200", pd.Series(np.nan, index=rows.index)).notna()]
    if nonoverlap:
        selected, previous = [], None
        for idx, row in rows.iterrows():
            if previous is None or row.origin > previous:
                selected.append(idx)
                previous = row.origin + pd.Timedelta(days=horizon) if str(event).startswith("economic_") else calendar().sessions_window(row.origin, horizon + 1)[-1].tz_localize(None)
        rows = rows.loc[selected]
    warning, event_values = rows[flag].eq(1), rows[event].eq(True)
    hits = int((warning & event_values).sum())
    alarms = int((warning & ~event_values).sum())
    misses = int((~warning & event_values).sum())
    n, warnings, events = len(rows), int(warning.sum()), int(event_values.sum())
    baseline_known = "below_200" in rows and rows.below_200.notna().all()
    baseline = rows.below_200.eq(1) if baseline_known else pd.Series(False, index=rows.index)
    baseline_hits = int((baseline & event_values).sum())
    baseline_warnings = int(baseline.sum())
    return {"origins": n, "warnings": warnings, "hits": hits, "false_alarms": alarms, "misses": misses,
            "precision": hits / warnings if warnings else None, "recall": hits / events if events else None,
            "base_rate": events / n if n else None,
            "price_rule_precision_same_origins": baseline_hits / baseline_warnings if baseline_warnings else None,
            "price_rule_warnings": baseline_warnings,
            "sampling": "nonoverlapping_within_case" if nonoverlap else "all_weekly_origins"}


def placement(prices, cases, current_market="QQQ", horizon=126):
    """Price-state resemblance across unlike themes; not a structural match or forecast."""
    def vector(series):
        return pd.DataFrame({"dd": series / series.rolling(252, min_periods=200).max() - 1,
                             "month": series.pct_change(20, fill_method=None),
                             "quarter": series.pct_change(63, fill_method=None),
                             "volatility": series.pct_change(fill_method=None).rolling(20).std() * np.sqrt(252),
                             "trend": series / series.rolling(200).mean() - 1})

    current = prices[current_market].dropna()
    query = vector(current).iloc[-1]
    cutoff = current.index[-1]
    candidates = []
    for case in cases:
        market = case["market"]
        if market not in prices:
            continue
        history = prices[market].dropna()
        vectors = vector(history)
        for pos in range(252, len(history)-horizon, 5):
            day = history.index[pos]
            if not pd.Timestamp(case["start_date"]) <= day <= pd.Timestamp(case["end_date"]) or history.index[pos+horizon] >= cutoff:
                continue
            values = vectors.iloc[pos]
            if values.isna().any():
                continue
            candidates.append({"date": day, "market": market, "episode": case["episode"], "cluster": case["episode_cluster"],
                               "values": values.to_dict(), "outcome": forward_outcome(history.iloc[pos:pos+horizon+1], horizon)})
    if not candidates:
        return {"status": "insufficient_history", "matches": []}
    matrix = pd.DataFrame([r["values"] for r in candidates])
    scale = matrix.std().replace(0, np.nan)
    distances = matrix.sub(query).div(scale).pow(2).mean(axis=1).pow(.5)
    selected, clusters = [], set()
    for i in distances.sort_values().index:
        row = candidates[i]
        if row["cluster"] in clusters:
            continue
        selected.append({"date": str(row["date"].date()), "market": row["market"], "episode": row["episode"],
                         "distance": float(distances.iloc[i]), "features": row["values"], "outcome": row["outcome"]})
        clusters.add(row["cluster"])
        if len(selected) == 6:
            break
    return {"status": "descriptive_price_state_comparison", "query_close": str(cutoff.date()),
            "query_market": current_market, "horizon": horizon, "matches": selected,
            "qualification": "Historical index / ETF proxies differ. Distances are not probabilities; all matched outcomes mature before the query. Structural similarity and incremental forecasting skill are not established."}


def cycle_audit(trade_root, prices):
    path = Path(trade_root) / "reports/cycle_rotation_assessment_20261125/prior_cycle_artifacts/cycle_path_state_history.csv"
    if not path.exists():
        return pd.DataFrame(), {"status": "missing"}
    expected_hash = digest(path)
    cycle = pd.read_csv(path)
    records = []
    for row in cycle.to_dict("records"):
        day = pd.Timestamp(row["as_of_date"])
        series = prices.QQQ.loc[day:].dropna()
        if not len(series) or series.index[0] != day:
            continue
        for horizon in (21, 63, 126):
            outcome = forward_outcome(series, horizon)
            if outcome:
                records.append({"origin": day, "phase": row["path_phase"], "horizon": horizon,
                                "raw_heuristic_score": row["path_probability"], **outcome,
                                "warning": row["path_phase"] in {"pre_break", "early_unwind", "liquidation"}})
    if digest(path) != expected_hash:
        raise ValueError("Cycle replay changed while reading")
    return pd.DataFrame(records), {"source_sha256": expected_hash,
                                    "qualification": "Reconstructed Cycle Tracker path states, not original captured forecasts. Sparse dates share cycles; raw heuristic scores are not calibrated confidence."}


def shared_strategy_paths(workspace):
    pointer_file = Path(workspace) / "reports/risk-comparison/latest.json"
    if not pointer_file.exists():
        return pd.DataFrame(), pd.DataFrame(), {"status": "missing"}
    pointer = json.loads(pointer_file.read_text())
    folder = Path(pointer["report"])
    if digest(folder / "manifest.json") != pointer["manifest_sha256"]:
        raise ValueError("Cross-bot comparison identity mismatch")
    meta = json.loads((folder / "manifest.json").read_text())
    for name in ("returns.parquet", "defensive.parquet", "strategies.json"):
        if digest(folder / name) != meta["artifacts"][name]:
            raise ValueError("Cross-bot history artifact mismatch")
    names = [meta["primary"], "trade-bot / trade_primary (common clock)",
             "swing-trader / swing_primary (common clock)", "rotation-trader / rotation_primary (common clock)"]
    returns = pd.read_parquet(folder / "returns.parquet")
    defensive = pd.read_parquet(folder / "defensive.parquet")
    names = [n for n in names if n in returns]
    catalog = [r for r in json.loads((folder / "strategies.json").read_text()) if r["name"] in names]
    return returns[names], defensive.reindex(columns=names), {"status": "retrospective_research",
            "source_manifest_sha256": pointer["manifest_sha256"], "catalog": catalog,
            "excluded": meta.get("excluded_systems"), "qualification": "Native Trade Bot and common-clock controls have different accounting and cost conventions. These are not actual accounts or original operating decisions."}


def episode_summary(row, panel, prices, targets):
    market = row["market"]
    path = prices[market].loc[row["start_date"]:row["end_date"]].dropna() if market in prices else pd.Series(dtype=float)
    result = {"episode": row["episode"], "cluster": row["episode_cluster"], "type": row["episode_type"],
              "market": market, "source_qualified_origins": int(panel.known_families.ge(2).sum()),
              "total_origins": len(panel), "economic_label_resolved": row["episode"] in targets,
              "interpretation": "Unavailable dimensions are not a successful negative warning."}
    if len(path):
        dd = path / path.cummax() - 1
        trough = dd.idxmin()
        peak = path.loc[:trough].idxmax()
        result |= {"peak": str(peak.date()), "trough": str(trough.date()), "market_max_drawdown": float(dd.min()),
                   "market_window_return": float(path.iloc[-1] / path.iloc[0] - 1),
                   "price_covered_start": str(path.index[0].date()), "price_covered_end": str(path.index[-1].date())}
    else:
        peak = pd.NaT
    for rule in RULES:
        known = panel.loc[panel[rule].notna()]
        warnings = known.loc[known[rule].eq(1)]
        first = warnings.origin.min() if len(warnings) else pd.NaT
        result[rule + ".first"] = str(first.date()) if pd.notna(first) else None
        result[rule + ".left_censored"] = bool(len(known) and known.iloc[0][rule] == 1)
        result[rule + ".lead_days_to_peak"] = (peak-first).days if pd.notna(peak) and pd.notna(first) else None
        if pd.notna(peak):
            pre = known.loc[known.origin < peak]
            result[rule + ".known_pre_peak"] = bool(len(pre))
            result[rule + ".warned_pre_peak"] = bool(pre[rule].eq(1).any()) if len(pre) else None
    return result


def read_history(root):
    root = Path(root)
    pointer = json.loads((root / "reports/historical-lab/latest.json").read_text())
    folder = Path(pointer["report"]).resolve()
    if not folder.is_relative_to(root.resolve() / "reports/historical-lab") or digest(folder / "manifest.json") != pointer["manifest_sha256"]:
        raise ValueError("Historical lab pointer mismatch")
    manifest = json.loads((folder / "manifest.json").read_text())
    for name, expected in manifest["artifacts"].items():
        path = (folder / name).resolve()
        if not path.is_relative_to(folder) or digest(path) != expected:
            raise ValueError("Historical lab artifact mutation")
    return folder, manifest


def run_history(root, trade_root):
    root, trade_root = Path(root).resolve(), Path(trade_root).resolve()
    state, source = latest(root)
    if not state:
        raise ValueError("A verified source run is required")
    code_paths = [root / "src/bubble_bot" / name for name in ("historical_lab.py", "history_sources.py", "research.py", "contracts.py")]
    code = {str(p.relative_to(root)): digest(p) for p in code_paths}
    folder = root / "reports/historical-lab" / pd.Timestamp(now()).strftime("%Y%m%dT%H%M%S%fZ")
    folder.mkdir(parents=True, exist_ok=False)
    write_json(folder / "protocol.json", {**PROTOCOL, "registered_at": now(), "code_sha256": key(code)})
    episodes, observations, receipts, inputs = archived_observations(trade_root)
    prices = pd.read_parquet(source / "prices.parquet")
    sector_cache = trade_root / "data/cache/yahoo_prices.parquet"
    if sector_cache.exists():
        before = digest(sector_cache)
        sector_prices = pd.read_parquet(sector_cache)
        if digest(sector_cache) != before:
            raise ValueError("Historical benchmark cache changed during capture")
        additions = [c for c in episodes.theme_ticker.unique() if c in sector_prices and c not in prices]
        prices = prices.join(sector_prices[additions].loc[:state["market_date"]], how="outer").sort_index()
        inputs["sector_price_cache"] = {"sha256": before, "added_columns": additions,
            "qualification": "Current revised adjusted-price capture, not original vintages; no pre-inception fill or splicing"}
    index_captures = sorted((root / "data/history").glob("*/manifest.json"))
    if index_captures:
        index_folder = index_captures[-1].parent
        index_meta = json.loads(index_captures[-1].read_text())
        if digest(index_folder / "prices.parquet") != index_meta["artifacts"]["prices.parquet"]:
            raise ValueError("Historical index capture mismatch")
        prices = prices.join(pd.read_parquet(index_folder / "prices.parquet"), how="outer").sort_index()
        inputs["historical_index_manifest"] = digest(index_captures[-1])
    target_path = trade_root / "reports/capital_cycle_targets/capital_cycle_event_manifest.csv"
    target_frame = pd.read_csv(target_path)
    inputs["objective_target_manifest"] = digest(target_path)
    targets = {r["episode"]: pd.to_datetime(r["objective_rollover_date"]) for r in target_frame.to_dict("records")
               if str(r.get("objective_label_resolved")).lower() == "true"}
    rows, summaries, cases = [], [], []
    for record in episodes.to_dict("records"):
        case = dict(record)
        if case["episode"].startswith("dotcom"):
            case["market"] = "NASDAQCOM"
        else:
            case["market"] = case["theme_ticker"]
        cases.append(case)
        end = min(pd.Timestamp(case["end_date"]), pd.Timestamp(state["market_date"]))
        origins = weekly_origins(case["start_date"], end)
        direct = observations.loc[observations.episode.eq(case["episode"])]
        outcomes = price_at_origins(prices, case["market"], origins)
        for lag in PROTOCOL["publication_lags_sessions"]:
            features = release_features(direct, origins, publication_lag=lag)
            for severity in PROTOCOL["severity_multipliers"]:
                panel = features.join(outcomes)
                for col, values in flags_from_features(features, severity).items():
                    panel[col] = values
                panel["origin"] = panel.index
                panel["episode"] = case["episode"]
                panel["cluster"] = case["episode_cluster"]
                panel["type"] = case["episode_type"]
                panel["market"] = case["market"]
                panel["publication_lag"] = lag
                panel["severity"] = severity
                for horizon in PROTOCOL["horizons_sessions"]:
                    loss = panel.get(f"future_{horizon}.additional_drawdown", pd.Series(np.nan, index=panel.index))
                    panel[f"loss_{horizon}"] = loss.le(-PROTOCOL["market_loss_threshold"]).astype(float).where(loss.notna())
                for horizon in PROTOCOL["economic_horizons_calendar_days"]:
                    event = targets.get(case["episode"])
                    panel[f"economic_{horizon}"] = [target_state(day, event, end, horizon) if case["episode"] in targets else None for day in origins]
                rows.append(panel.reset_index(drop=True))
                if lag == 1 and severity == 1.:
                    summaries.append(episode_summary(case, panel, prices, targets))
    full = pd.concat(rows, ignore_index=True)
    scorecards = []
    for (lag, severity, episode), group in full.groupby(["publication_lag", "severity", "episode"], sort=False):
        for rule in RULES:
            for horizon in PROTOCOL["horizons_sessions"]:
                for nonoverlap in (True, False):
                    scorecards.append({"episode": episode, "cluster": group.cluster.iloc[0], "type": group.type.iloc[0],
                                       "publication_lag": lag, "severity": severity, "rule": rule, "target": "market_loss",
                                       "horizon": horizon, **score_flags(group, rule, f"loss_{horizon}", horizon=horizon, nonoverlap=nonoverlap)})
            for horizon in PROTOCOL["economic_horizons_calendar_days"]:
                scorecards.append({"episode": episode, "cluster": group.cluster.iloc[0], "type": group.type.iloc[0],
                                   "publication_lag": lag, "severity": severity, "rule": rule, "target": "economic_rollover",
                                   "horizon": horizon, **score_flags(group, rule, f"economic_{horizon}", horizon=horizon)})
    scores = pd.DataFrame(scorecards)
    base = full.loc[full.publication_lag.eq(1) & full.severity.eq(1.)]
    summary = {
        "kind": "retrospective_availability_bounded_hypothesis_replay", "created_at": now(), "authority": AUTHORITY,
        "episodes": len(episodes), "nominal_clusters": int(episodes.episode_cluster.nunique()),
        "weekly_origins": len(base), "sensitivity_configs": 9,
        "source_observations": len(observations), "source_eligible": int(observations.source_eligible.sum()),
        "quarantined_rows": int((~observations.source_eligible).sum()),
        "unverified_index_base_rows": int((~observations.trend_comparable).sum()),
        "economic_labels_resolved": len(targets), "prospective_forecasts": 0,
        "qualification": "Mechanistic retrospective feasibility, not an untouched or prospective experiment. Exact source bytes verified; upstream table extraction not independently revalidated in full.",
        "conclusions": [
            "Vulnerability, deterioration and market-loss warnings are separate questions; first warning can precede or follow realized price peaks.",
            "Availability dates, one-session base lag, stale releases and missing dimensions bound every origin; current macro and current news never enter old closes.",
            "Cross-release index rebasing is unresolved. Those levels cannot establish historical production growth.",
            "Economic labels remain unresolved for many cases; unresolved does not mean no bust.",
            "Negative controls are non-rollover economic windows, not necessarily positive equity-return windows.",
            "No LLM historical forecast is scored: models may remember historical outcomes even with a cutoff prompt.",
            "This does not establish incremental timing value, calibrated bubble probabilities or a reason to change portfolio sizing.",
        ],
    }
    observations.to_parquet(folder / "observations.parquet", index=False)
    full.to_parquet(folder / "origins.parquet", index=False)
    prices.to_parquet(folder / "prices.parquet")
    scores.to_csv(folder / "scorecards.csv", index=False)
    pd.DataFrame(summaries).to_csv(folder / "episodes.csv", index=False)
    episodes.to_csv(folder / "case_registry.csv", index=False)
    target_frame.to_csv(folder / "economic_labels.csv", index=False)
    write_json(folder / "historical_placement.json", placement(prices, cases))
    cycle, cycle_source = cycle_audit(trade_root, prices)
    cycle.to_csv(folder / "cycle_audit.csv", index=False)
    write_json(folder / "cycle_source.json", cycle_source)
    strategy_returns, strategy_cash, strategy_source = shared_strategy_paths(trade_root.parent / "portfolio-lab")
    strategy_returns.to_parquet(folder / "bot_returns.parquet")
    strategy_cash.to_parquet(folder / "bot_cash.parquet")
    write_json(folder / "bot_source.json", strategy_source)
    write_json(folder / "summary.json", summary)
    write_json(folder / "source_receipts.json", receipts)
    if code != {str(p.relative_to(root)): digest(p) for p in code_paths}:
        raise ValueError("Historical research code changed; report not published")
    write_json(folder / "manifest.json", {"authority": AUTHORITY, "created_at": now(), "code_sha256": key(code),
               "source_run_manifest_sha256": digest(source / "manifest.json"), "source_inputs": inputs,
               "artifacts": {p.name: digest(p) for p in folder.iterdir() if p.is_file()}})
    write_json(root / "reports/historical-lab/latest.json", {"report": str(folder), "manifest_sha256": digest(folder / "manifest.json")})
    return folder
