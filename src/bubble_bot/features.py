"""Prefix-only market features; unknown members never become zero damage."""

import numpy as np
import pandas as pd

from bubble_bot.registry import LAYERS

SECTORS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]


def validate_prices(prices):
    if (
        not isinstance(prices.index, pd.DatetimeIndex)
        or prices.index.has_duplicates
        or not prices.index.is_monotonic_increasing
    ):
        raise ValueError("Unique chronological price dates required")
    if prices.columns.has_duplicates or prices.empty or "QQQ" not in prices or "SPY" not in prices:
        raise ValueError("QQQ and SPY price histories are required")
    if ((prices <= 0) & prices.notna()).any().any() or np.isinf(prices.to_numpy(dtype=float)).any():
        raise ValueError("Prices must be positive and finite where present")
    return prices


def damage_mass(drawdowns, weights=None):
    weights = pd.Series(1.0, index=drawdowns.columns) if weights is None else pd.Series(weights, dtype=float)
    if (
        weights.empty
        or weights.isna().any()
        or (weights < 0).any()
        or not np.isfinite(weights).all()
        or weights.sum() <= 0
    ):
        raise ValueError("Nonnegative finite reference weights required")
    weights = weights / weights.sum()
    dd = drawdowns.reindex(columns=weights.index)
    coverage = dd.notna().mul(weights).sum(axis=1)
    result = pd.DataFrame({"coverage": coverage})
    for threshold in (10, 20, 30, 40, 50):
        known = dd.le(-threshold / 100).mul(weights).sum(axis=1)
        result[f"mass_{threshold}"] = known.where(coverage >= 1 - 1e-9)
        result[f"lower_{threshold}"] = known
        result[f"upper_{threshold}"] = known + 1 - coverage
    return result


def compute(prices):
    prices = validate_prices(prices)
    columns = {}
    for ticker in prices:
        s = prices[ticker]
        for horizon in (1, 5, 20, 60, 126):
            columns[f"{ticker}.r{horizon}"] = s.div(s.shift(horizon)).sub(1)
        for horizon in (20, 60, 126, 252):
            columns[f"{ticker}.dd{horizon}"] = s.div(s.rolling(horizon, min_periods=horizon).max()).sub(1)
    result = pd.DataFrame(columns, index=prices.index)
    # Market features share a single family, never independent structural confirmations.
    returns = prices.pct_change(fill_method=None)
    for ticker in ("QQQ", "SPY"):
        s = prices[ticker]
        result[f"{ticker}.trend200"] = s.div(s.rolling(200, min_periods=200).mean()).sub(1)
        result[f"{ticker}.vol20"] = returns[ticker].rolling(20).std() * np.sqrt(252)
    sectors = prices.reindex(columns=SECTORS)
    long = sectors.rolling(200, min_periods=200).mean()
    complete = sectors.notna() & long.notna()
    result["breadth.coverage"] = complete.sum(axis=1) / len(SECTORS)
    result["breadth.long"] = (
        sectors.gt(long).astype(float).where(complete).mean(axis=1).where(result["breadth.coverage"] >= 1)
    )
    result["RSP.relative20"] = result.get("RSP.r20", np.nan) - result["SPY.r20"]
    result["SMH.relative20"] = result.get("SMH.r20", np.nan) - result["SPY.r20"]
    vol = result["QQQ.vol20"]
    baseline = vol.shift(1).rolling(252, min_periods=126)
    median = baseline.median()
    mad = baseline.apply(lambda a: np.median(np.abs(a - np.median(a))), raw=True)
    result["vol.robust_z"] = (vol - median).div((1.4826 * mad).replace(0, np.nan))
    result["price.fracture"] = (result["QQQ.dd126"] <= -0.10).where(result["QQQ.dd126"].notna())
    result["market.confirmed"] = (
        (result["QQQ.dd126"] <= -0.10) & (result["QQQ.trend200"] < 0) & (result["QQQ.vol20"] > 0.25)
    ).where(result["QQQ.vol20"].notna())
    return result.copy()


def snapshot(prices, features):
    day = prices.index[-1]
    universe = sorted({t for tickers in LAYERS.values() for t in tickers})
    dd = (
        prices.reindex(columns=universe)
        .div(prices.reindex(columns=universe).rolling(252, min_periods=252).max())
        .sub(1)
    )
    mass = damage_mass(dd).iloc[-1]
    securities = []
    for layer, tickers in LAYERS.items():
        for ticker in tickers:
            row = {"ticker": ticker, "layer": layer}
            for horizon in (5, 20, 60):
                value = features.iloc[-1].get(f"{ticker}.r{horizon}")
                row[f"return_{horizon}"] = None if pd.isna(value) else float(value)
            value = dd.iloc[-1].get(ticker)
            row["drawdown_252"] = None if pd.isna(value) else float(value)
            securities.append(row)
    latest = {c: None if pd.isna(v) else float(v) for c, v in features.iloc[-1].items()}
    return {
        "session": str(day.date()),
        "features": latest,
        "securities": securities,
        "damage_mass": {c: None if pd.isna(v) else float(v) for c, v in mass.items()},
        "weighting": "Equal-weight fixed modern research universe; not survivor-free or historical cap-weight AIBDM",
        "unavailable_weightings": ["Current market cap", "Frozen reference-date market cap", "AI economic exposure"],
    }
