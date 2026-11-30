"""Explicit inputs for structural research; no company facts inferred from prices."""

import numpy as np
import pandas as pd

from bubble_bot.contracts import finite, stamp


def capital_efficiency(revenue, capex, operating_cash, nopat=None, invested=None, scope="consolidated"):
    if scope not in {"consolidated", "ai_disclosed", "ai_estimated"}:
        raise ValueError("Economic scope must be disclosed")
    if not all(finite(v) for v in (revenue, capex, operating_cash)) or revenue <= 0 or capex < 0:
        raise ValueError("Valid revenue, positive spending convention and cash flow required")
    return {
        "scope": scope,
        "capex_to_revenue": capex / revenue,
        "capex_to_operating_cash": capex / operating_cash if operating_cash > 0 else None,
        "fcf_margin": (operating_cash - capex) / revenue,
        "roic": nopat / invested if finite(nopat) and finite(invested) and invested > 0 else None,
        "ai_economics_established": scope == "ai_disclosed",
    }


def incremental_roic(nopat_now, nopat_before, capital_now, capital_before):
    if not all(finite(v) for v in (nopat_now, nopat_before, capital_now, capital_before)):
        return None
    return (nopat_now - nopat_before) / (capital_now - capital_before) if capital_now > capital_before else None


def task_economics(compute_cost, retry_cost, review_cost, success_probability):
    if not all(finite(v) for v in (compute_cost, retry_cost, review_cost, success_probability)):
        raise ValueError("Finite task-economics assumptions required")
    if min(compute_cost, retry_cost, review_cost) < 0 or not 0 < success_probability <= 1:
        raise ValueError("Invalid task cost or success probability")
    return (compute_cost + retry_cost + review_cost) / success_probability


def relative_credit(issuer_spread, benchmark_spread, *, issuer_rating, benchmark_rating, currency, benchmark_currency):
    if issuer_rating != benchmark_rating or currency != benchmark_currency:
        raise ValueError("Credit benchmark must match rating and currency; duration matching still requires review")
    if not finite(issuer_spread) or not finite(benchmark_spread):
        return None
    return issuer_spread - benchmark_spread


def project_transition(project, event):
    statuses = {
        "rumored",
        "announced",
        "permitted",
        "financing_pending",
        "financing_committed",
        "under_construction",
        "operational",
        "delayed",
        "downsized",
        "suspended",
        "canceled",
    }
    if event.get("status") not in statuses or not event.get("evidence_ids"):
        raise ValueError("A project transition needs a recognized state and source evidence")
    at = stamp(event["available_at"])
    history = project.get("status_history", [])
    if history and at < stamp(history[-1]["available_at"]):
        raise ValueError("Project history cannot be rewritten out of order")
    return {
        **project,
        "status": event["status"],
        "status_history": [*history, event],
        "operational_capacity_confirmed": event["status"] == "operational",
    }


def earnings_asymmetry(events, prior_strength=10):
    """Separate surprise slopes with ridge shrinkage; no causal claim or precise small-sample confidence."""
    panel = pd.DataFrame(events).reindex(columns=["surprise", "abnormal_return"]).dropna()
    if len(panel) < 12 or (panel.surprise > 0).sum() < 4 or (panel.surprise < 0).sum() < 4:
        return {"status": "insufficient_sample"}
    if prior_strength <= 0:
        raise ValueError("Positive regularization is required")
    x = np.column_stack([np.ones(len(panel)), panel.surprise.clip(lower=0), panel.surprise.clip(upper=0)])
    coefficients = np.linalg.solve(x.T @ x + np.diag([0, prior_strength, prior_strength]), x.T @ panel.abnormal_return)
    return {
        "status": "exploratory_shrunk_estimate",
        "n": len(panel),
        "positive_surprise_slope": float(coefficients[1]),
        "negative_surprise_slope": float(coefficients[2]),
        "regularization": prior_strength,
        "qualification": "Requires point-in-time consensus and properly aligned event windows; not a causal response estimate",
    }


def ipo_trajectory(prices, references):
    if not references or any(not finite(v) or v <= 0 for v in references.values()):
        raise ValueError("Explicit positive IPO reference prices required")
    result = {}
    for name, reference in references.items():
        returns = prices / reference - 1
        result[name] = {"latest_return": float(returns.iloc[-1]), "first_passage": {}}
        for level in (0.1, 0.2, 0.3, 0.5):
            hits = returns[returns <= -level]
            result[name]["first_passage"][str(level)] = str(hits.index[0]) if len(hits) else None
    return result


def passive_demand(tracking_aum, old_weight, new_weight, price, float_shares, adv_usd):
    values = (tracking_aum, old_weight, new_weight, price, float_shares, adv_usd)
    if not all(finite(v) for v in values) or min(price, float_shares, adv_usd) <= 0:
        raise ValueError("Finite inputs and positive liquidity denominators required")
    if tracking_aum < 0 or not 0 <= old_weight <= 1 or not 0 <= new_weight <= 1:
        raise ValueError("Invalid index weights")
    demand = tracking_aum * (new_weight - old_weight)
    return {
        "gross_demand_usd": demand,
        "flow_to_float": demand / price / float_shares,
        "flow_to_adv": demand / adv_usd,
        "status": "unadjusted_planning_estimate_not_observed_flows",
    }


def event_study(returns, market, event_session, estimation=126, horizon=20):
    panel = pd.concat({"asset": returns, "market": market}, axis=1)
    if event_session not in panel.index:
        raise ValueError("The event must be aligned to a tradable session")
    position = panel.index.get_loc(event_session)
    train = panel.iloc[max(0, position - estimation) : position].dropna()
    after = panel.iloc[position : position + horizon]
    if len(train) < 60 or len(after) != horizon or after.isna().any().any():
        return {"status": "insufficient_data"}
    beta = np.linalg.lstsq(np.column_stack([np.ones(len(train)), train.market]), train.asset, rcond=None)[0]
    abnormal = after.asset - (beta[0] + beta[1] * after.market)
    return {
        "status": "observed",
        "alpha": float(beta[0]),
        "beta": float(beta[1]),
        "car": float(abnormal.sum()),
        "estimation_end": str(train.index[-1]),
        "qualification": "Market-model arithmetic CAR, not a causal earnings effect",
    }


def event_session(calendar, published_at):
    published = stamp(published_at)
    sessions = calendar.sessions_in_range(published.date(), (published + pd.Timedelta(days=10)).date())
    return next(s for s in sessions if calendar.session_open(s) > published)


def propagate(nodes, edges, shock, *, seed=42, draws=5000, steps=6):
    """Bounded finite-horizon planning propagation; never invert a circular revenue graph."""
    if not 0 <= shock <= 1 or not nodes or not 1 <= steps <= 20 or not 100 <= draws <= 100000:
        raise ValueError("Invalid bounded scenario")
    rng = np.random.default_rng(seed)
    values = {n: np.zeros(draws) for n in nodes}
    values[nodes[0]][:] = shock
    seen = set()
    for edge in edges:
        source, target, low, high = edge
        if source not in nodes or target not in nodes or source == target or not 0 <= low <= high <= 1:
            raise ValueError("Invalid revenue-dependency edge")
        if (source, target) in seen:
            raise ValueError("Duplicate economic dependency")
        seen.add((source, target))
    sampled = [(a, b, rng.uniform(lo, hi, draws)) for a, b, lo, hi in edges]
    for _ in range(steps):
        new = {n: values[n].copy() for n in nodes}
        for a, b, sensitivity in sampled:
            new[b] = np.maximum(new[b], np.minimum(1, values[a] * sensitivity))
        values = new
    return {
        n: {"p10": float(np.quantile(v, 0.1)), "median": float(np.median(v)), "p90": float(np.quantile(v, 0.9))}
        for n, v in values.items()
    }
