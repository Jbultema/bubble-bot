"""Outcomes are computed separately from matching, with maturity and purging controls."""

import numpy as np
import pandas as pd

from bubble_bot.registry import EPISODES, UNAVAILABLE_ANALOGS

VECTOR = ["QQQ.dd126", "SPY.dd126", "QQQ.r20", "QQQ.vol20", "RSP.relative20", "SMH.relative20", "breadth.long"]


def forward_outcome(prices, horizon):
    if len(prices) < horizon + 1 or prices.iloc[: horizon + 1].isna().any():
        return None
    path = prices.iloc[: horizon + 1]
    normalized = path / path.iloc[0]
    return {
        "return": float(normalized.iloc[-1] - 1),
        "additional_drawdown": float(normalized.min() - 1),
        "own_max_drawdown": float((normalized / normalized.cummax() - 1).min()),
        "time_to_trough_sessions": int(np.argmin(normalized.to_numpy())),
    }


def match_analogs(features, prices, *, cutoff=None, horizon=60, method="diagonal", limit=6, named_episodes=True):
    cutoff = pd.Timestamp(cutoff or features.index[-1])
    historical = features.loc[:cutoff]
    query = historical.iloc[-1].reindex(VECTOR).astype(float)
    available = query.dropna().index.tolist()
    if len(available) < 4:
        return {"status": "insufficient_coverage", "matches": [], "unavailable_episodes": UNAVAILABLE_ANALOGS}
    # Outcome window must mature BEFORE the query, not merely start before it.
    candidates = historical.iloc[: -horizon - 1].reindex(columns=available).dropna().astype(float)
    if len(candidates) < 252:
        return {"status": "insufficient_history", "matches": [], "unavailable_episodes": UNAVAILABLE_ANALOGS}
    scale = candidates.std().replace(0, np.nan)
    columns = scale.dropna().index
    z = (candidates[columns] - query[columns]).div(scale[columns])
    if method == "mahalanobis":
        covariance = np.cov((candidates[columns] / scale[columns]).T)
        regularized = 0.7 * covariance + 0.3 * np.eye(len(columns))
        inverse = np.linalg.pinv(regularized)
        distances = np.sqrt(np.maximum(0, np.einsum("ij,jk,ik->i", z, inverse, z)))
    elif method == "diagonal":
        distances = np.sqrt(np.square(z).mean(axis=1))
    else:
        raise ValueError("Unknown predeclared similarity method")
    ranks = pd.Series(distances, index=candidates.index).sort_values()
    selected, used_episodes = [], set()
    for date, distance in ranks.items():
        episode = next((e for e in EPISODES if pd.Timestamp(e[1]) <= date <= pd.Timestamp(e[2])), None)
        if not named_episodes:
            episode = (str(date.year), None, None, "Calendar-year block; no ex-post crisis labels")
        if episode is None or episode[0] in used_episodes:
            continue
        if any(
            abs(features.index.get_loc(date) - features.index.get_loc(pd.Timestamp(r["date"]))) <= horizon
            for r in selected
        ):
            continue
        path = prices.loc[date:, "QQQ"].iloc[: horizon + 1]
        outcome = forward_outcome(path, horizon)
        if outcome is None or path.index[-1] >= cutoff:
            continue
        used_episodes.add(episode[0])
        selected.append(
            {
                "date": str(date.date()),
                "episode": episode[0],
                "mechanism": episode[3],
                "distance": float(distance),
                "coverage": len(columns) / len(VECTOR),
                "outcome": outcome,
            }
        )
        if len(selected) == limit:
            break
    return {
        "status": "price_analog_only",
        "method": method,
        "horizon_sessions": horizon,
        "matches": selected,
        "features": columns.tolist(),
        "unavailable_episodes": UNAVAILABLE_ANALOGS,
        "limitations": [
            "Similarity distance is not a probability or empirical forecast confidence.",
            "No historical structural, financing or original-vintage macro features are available.",
            "At most one non-overlapping observation per episode; few independent cycles remain.",
            "Modern universe, adjusted-price revisions and exploratory choices constrain inference.",
        ],
    }


def evaluate_warnings(features, prices, *, horizon=20, threshold=0.1):
    """Fixed-rule, common-date non-overlap scorecard; no winning threshold search."""
    rules = {
        "QQQ below 200-day": features["QQQ.trend200"] < 0,
        "Price fracture": features["QQQ.dd126"] <= -0.10,
        "Confirmed market stress": features["market.confirmed"].astype(float) > 0,
    }
    eligible = features[["QQQ.trend200", "QQQ.dd126", "QQQ.vol20"]].notna().all(axis=1)
    rows = []
    # Selection is independent of rule state and future outcomes.
    positions = [i for i in range(len(prices) - horizon) if eligible.iloc[i]]
    selected, last = [], -horizon - 1
    for pos in positions:
        if pos - last > horizon:
            selected.append(pos)
            last = pos
    for name, flags in rules.items():
        tp = fp = fn = tn = 0
        for i in selected:
            outcome = forward_outcome(prices.QQQ.iloc[i : i + horizon + 1], horizon)
            if outcome is None:
                continue
            warning = bool(flags.iloc[i])
            event = outcome["additional_drawdown"] <= -threshold
            tp += int(warning and event)
            fp += int(warning and not event)
            fn += int(not warning and event)
            tn += int(not warning and not event)
        n = tp + fp + fn + tn
        rows.append(
            {
                "rule": name,
                "n": n,
                "warnings": tp + fp,
                "hits": tp,
                "false_alarms": fp,
                "misses": fn,
                "precision": tp / (tp + fp) if tp + fp else None,
                "recall": tp / (tp + fn) if tp + fn else None,
                "base_rate": (tp + fn) / n if n else None,
                "warning_share": float(flags[eligible].mean()),
                "horizon_sessions": horizon,
                "threshold": threshold,
                "authority": "retrospective_price_diagnostic_only",
            }
        )
    return rows


def walk_forward(features, prices, *, horizon=60, stride=63):
    """Predeclared comparison. Neither methods nor parameters are promoted."""
    records = []
    for i in range(1008, len(prices) - horizon, max(stride, horizon + 1)):
        day = prices.index[i]
        realized = forward_outcome(prices.QQQ.iloc[i : i + horizon + 1], horizon)
        if realized is None:
            continue
        old = []
        for j in range(252, i - horizon, horizon + 1):
            outcome = forward_outcome(prices.QQQ.iloc[j : j + horizon + 1], horizon)
            if outcome is not None:
                old.append(outcome)
        if not old:
            continue
        base_return = float(np.mean([r["return"] for r in old]))
        base_rate = float(np.mean([r["additional_drawdown"] <= -0.1 for r in old]))
        for method in ("diagonal", "mahalanobis"):
            matched = match_analogs(features, prices, cutoff=day, horizon=horizon, method=method, named_episodes=False)
            matches = matched["matches"]
            if len(matches) < 3:
                continue
            predicted = float(np.mean([r["outcome"]["return"] for r in matches]))
            empirical_rate = float(np.mean([r["outcome"]["additional_drawdown"] <= -0.1 for r in matches]))
            event = int(realized["additional_drawdown"] <= -0.1)
            records.append(
                {
                    "query": str(day.date()),
                    "method": method,
                    "horizon": horizon,
                    "analogs": len(matches),
                    "realized_return": realized["return"],
                    "predicted_return": predicted,
                    "absolute_error": abs(predicted - realized["return"]),
                    "baseline_error": abs(base_return - realized["return"]),
                    "empirical_frequency_brier": (empirical_rate - event) ** 2,
                    "baseline_brier": (base_rate - event) ** 2,
                }
            )
    summaries = []
    for method in ("diagonal", "mahalanobis"):
        rows = [r for r in records if r["method"] == method]
        if rows:
            summaries.append(
                {
                    "method": method,
                    "horizon": horizon,
                    "nonoverlap_queries": len(rows),
                    **{
                        name: float(np.mean([r[name] for r in rows]))
                        for name in ("absolute_error", "baseline_error", "empirical_frequency_brier", "baseline_brier")
                    },
                }
            )
    return {
        "records": records,
        "summary": summaries,
        "authority": "research_only",
        "probability_status": "empirical_frequencies_not_calibrated",
        "structural_ablation": "blocked_missing_historical_structural_features",
        "qualification": "Chronological price-only evaluation. The same small historical cycles recur; not untouched external validation.",
    }


def replay_recent(features, prices, count=40):
    records = []
    for i in range(max(0, len(prices) - count), len(prices)):
        row = features.iloc[i]
        records.append(
            {
                "session": str(prices.index[i].date()),
                "qqq_drawdown_126": float(row["QQQ.dd126"]),
                "qqq_return_20": float(row["QQQ.r20"]),
                "breadth": None if pd.isna(row["breadth.long"]) else float(row["breadth.long"]),
                "equity_clock": "S4" if row["QQQ.dd126"] <= -0.1 else "S1",
                "structural_clock": "unknown",
                "evidence_status": "retrospective_price_reconstruction",
                "original_forecast": False,
            }
        )
    return records
