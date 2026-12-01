"""Historical workbench: as-of evidence stays separate from revealed outcomes."""

import json

import numpy as np
import pandas as pd
import streamlit as st
from plotly.subplots import make_subplots

from bubble_bot.charts import style
from bubble_bot.historical_lab import RULES, read_history


def episode_performance(prices, returns, cash, start, end, catalog):
    from bubble_bot.pipeline import calendar

    dates = calendar().sessions_in_range(start, end).tz_localize(None)
    names = {r["name"]: r.get("label", r["name"]) for r in catalog}
    rows = []
    for name in returns:
        values = returns[name].reindex(dates)
        complete = len(values) > 1 and values.notna().all()
        if complete:
            values = values.copy()
            values.iloc[0] = 0
            equity = values.add(1).cumprod()
        rows.append({"Portfolio": names.get(name, name), "Return": float(equity.iloc[-1] - 1) if complete else None,
                     "Worst drawdown": float((equity / equity.cummax() - 1).min()) if complete else None,
                     "Average cash / T-bills": float(cash[name].reindex(dates).mean()) if complete and name in cash and cash[name].reindex(dates).notna().all() else None,
                     "Full window": bool(complete)})
    for market in prices:
        values = prices[market].reindex(dates)
        complete = len(values) > 1 and values.notna().all() and values.gt(0).all()
        equity = values / values.iloc[0] if complete else None
        rows.append({"Portfolio": "Market / " + market, "Return": float(equity.iloc[-1] - 1) if complete else None,
                     "Worst drawdown": float((equity / equity.cummax() - 1).min()) if complete else None,
                     "Average cash / T-bills": 0. if complete else None, "Full window": bool(complete)})
    return pd.DataFrame(rows)


def asof_discussion(row):
    active = [RULES[k] for k in RULES if row.get(k) == 1]
    known = [RULES[k] for k in RULES if pd.notna(row.get(k))]
    if active:
        main = "Observed deterioration: " + "; ".join(active) + "."
        implication = "These would justify a defined watch or defensive review at this close. They do not identify a peak date, establish a full economic bust, or prove that cash would outperform."
    elif known:
        main = "The observed dimensions do not cross the fixed warning rules at this close."
        implication = "That is evidence against these particular deterioration mechanisms, not proof that the investment cycle is healthy. Market valuation, financing or monetization may still be unobserved."
    else:
        main = "No tested direct-economic mechanism is assessable at this close."
        implication = "This is a coverage failure, not a correct all-clear. An apparent successful prediction from later releases would be hindsight leakage."
    return main + " " + implication


def portfolio_figure(prices, returns, cash, start, end, catalog):
    from bubble_bot.pipeline import calendar

    dates = calendar().sessions_in_range(start, end).tz_localize(None)
    names = {r["name"]: r.get("label", r["name"]) for r in catalog}
    figure = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.16,
                           row_heights=[.65, .35], subplot_titles=("Portfolio and market returns from the same first close", "Recorded cash / T-bill allocation"))
    colors = ["#177a6e", "#b85b3e", "#5c6380", "#a17b13", "#286a9a", "#a14066", "#526451"]
    shown = 0
    for name in returns:
        path = returns[name].reindex(dates)
        if len(path) < 2 or path.isna().any():
            continue
        path = path.copy()
        path.iloc[0] = 0
        label = names.get(name, name).replace("reentry_vol_target_fast_21d_no_trend_vol185_guard145", "i111 native")
        label = label.replace(" (common clock)", " / common clock")
        for prefix, short in (("Trade /", "Trade native / i111"), ("trade-bot /", "Trade control"),
                              ("swing-trader /", "Swing ETF control"), ("rotation-trader /", "Rotation control")):
            if name.startswith(prefix):
                label = short
                break
        color = colors[shown % len(colors)]
        figure.add_scatter(x=dates, y=path.add(1).cumprod()-1, name=label,
                           legendgroup=name, line={"color": color}, row=1, col=1)
        if name in cash and cash[name].reindex(dates).notna().all():
            figure.add_scatter(x=dates, y=cash[name].reindex(dates), name=label, legendgroup=name,
                               line={"color": color}, showlegend=False, row=2, col=1)
        shown += 1
    if not shown:
        return None
    for market in prices:
        path = prices[market].reindex(dates)
        if len(path) < 2 or path.isna().any():
            continue
        figure.add_scatter(x=dates, y=path/path.iloc[0]-1, name=market + " buy & hold",
                           line={"color": colors[shown % len(colors)], "dash": "dot"}, row=1, col=1)
        shown += 1
    if not shown:
        return None
    style(figure)
    figure.update_yaxes(tickformat=".0%", row=1, col=1)
    figure.update_yaxes(tickformat=".0%", range=[0, 1.05], row=2, col=1)
    figure.update_layout(height=680, margin={"t": 150, "l": 15, "r": 15, "b": 20},
                         legend={"orientation": "h", "y": 1.14, "yanchor": "bottom", "font": {"size": 10}})
    return figure


def render(root):
    try:
        folder, _manifest = read_history(root)
    except (OSError, ValueError, KeyError):
        st.info("No verified historical hypothesis study has been published.")
        return
    summary = json.loads((folder / "summary.json").read_text())
    st.header("Could the hypotheses have helped before the break?")
    st.caption("Availability-bounded reconstruction, not original historical forecasts. Fixed rules were frozen for this research run; economic labels and realized peaks are evaluation-only.")
    a, b, c, d = st.columns(4)
    a.metric("Cases / nominal clusters", f"{summary['episodes']} / {summary.get('nominal_clusters', summary.get('independent_clusters'))}")
    b.metric("Weekly evidence closes", f"{summary['weekly_origins']:,}")
    c.metric("Source rows quarantined", summary["quarantined_rows"])
    d.metric("Resolved economic labels", f"{summary['economic_labels_resolved']} / {summary['episodes']}")
    episodes = pd.read_csv(folder / "episodes.csv")
    columns = ["episode", "type", "market", "market_max_drawdown", "confirmed_deterioration.first",
               "confirmed_deterioration.lead_days_to_peak", "confirmed_deterioration.left_censored", "economic_label_resolved"]
    with st.expander("All cases: detection timing and market damage"):
        st.dataframe(episodes.reindex(columns=columns).rename(columns={"episode": "Case", "type": "Case type", "market": "Theme proxy",
                 "market_max_drawdown": "Market drawdown", "confirmed_deterioration.first": "First confirmed deterioration",
                 "confirmed_deterioration.lead_days_to_peak": "Calendar days before price peak", "confirmed_deterioration.left_censored": "Active at first assessable close",
                 "economic_label_resolved": "Economic label resolved"}), hide_index=True, width="stretch",
                 column_config={"Market drawdown": st.column_config.NumberColumn(format="percent")})
    st.caption("Positive lead = before the realized peak; negative = after. An active first observation is left-censored. Economic expansion controls can still suffer equity drawdowns. Related sectors and contemporaneous crises are not independent experiments.")
    mode = st.segmented_control("Research question", ["As-of case replay", "Warning scorecards", "Historical placement", "Cycle Tracker audit", "Source quality"], default="As-of case replay")
    if mode == "Source quality":
        observations = pd.read_parquet(folder / "observations.parquet")
        st.subheader("What was excluded, and why?")
        st.dataframe(observations.groupby(["audit_exclusion", "quality_qualification"], dropna=False).size().reset_index(name="Rows"), hide_index=True, width="stretch")
        rejected = observations.loc[~observations.source_eligible | ~observations.trend_comparable]
        st.dataframe(rejected[["episode", "metric", "available_date", "value", "unit", "audit_exclusion", "quality_qualification", "source_url"]], hide_index=True, width="stretch", column_config={"source_url": st.column_config.LinkColumn()})
        st.caption("Byte identity does not validate every extracted cell. Plausibility checks are conservative quarantines; index levels without verified base consistency cannot produce cross-release growth signals.")
        st.download_button("Download source audit", observations.to_csv(index=False), "historical-source-audit.csv", icon=":material/download:")
        return
    if mode == "Cycle Tracker audit":
        frame = pd.read_csv(folder / "cycle_audit.csv")
        source = json.loads((folder / "cycle_source.json").read_text())
        st.write(source.get("qualification"))
        if not frame.empty:
            frame["Further 10% loss"] = frame.additional_drawdown.le(-.1)
            table = frame.groupby(["phase", "horizon"]).agg(Origins=("origin", "size"),
                     **{"Median forward return": ("return", "median"), "Further 10% loss rate": ("Further 10% loss", "mean"),
                        "Median time to trough": ("time_to_trough_sessions", "median")}).reset_index()
            st.dataframe(table, hide_index=True, width="stretch", column_config={k: st.column_config.NumberColumn(format="percent") for k in ("Median forward return", "Further 10% loss rate")})
            st.caption("All retained origins are shown; sparse, overlapping states share realized market moves. Conditional loss rates are descriptive and not calibrated confidence. This is not a new timing strategy backtest.")
        return
    if mode == "Historical placement":
        mapping = json.loads((folder / "historical_placement.json").read_text())
        st.subheader("What does the current price state resemble?")
        st.caption(f"Query: {mapping.get('query_market')} through {mapping.get('query_close')}. " + mapping.get("qualification", ""))
        rows = [{"Case": r["episode"], "As-of date": r["date"], "Proxy": r["market"], "Distance": r["distance"],
                 "Subsequent return": r["outcome"]["return"], "Further closing loss": r["outcome"]["additional_drawdown"],
                 "Sessions to trough": r["outcome"]["time_to_trough_sessions"]} for r in mapping.get("matches", [])]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={k: st.column_config.NumberColumn(format="percent") for k in ("Subsequent return", "Further closing loss")})
        st.write("This answers a resemblance question, not where we are on a predetermined historical script. A summer-2000-like price pattern cannot establish telecom-style capital overbuild. Expansion and ordinary-correction controls remain in the candidate set.")
        return
    scores = pd.read_csv(folder / "scorecards.csv")
    if mode == "Warning scorecards":
        columns = st.columns(3)
        target = columns[0].selectbox("Outcome", ["market_loss", "economic_rollover"], format_func=lambda v: "Further 10% closing loss" if v == "market_loss" else "Registered economic rollover")
        sampling = columns[1].selectbox("Origins", ["nonoverlapping_within_case", "all_weekly_origins"])
        rule = columns[2].selectbox("Hypothesis mechanism", list(RULES), format_func=lambda k: RULES[k])
        available = scores.loc[scores.target.eq(target) & scores.sampling.eq(sampling) & scores.rule.eq(rule)]
        base = available.loc[available.publication_lag.eq(1) & available.severity.eq(1.)]
        st.dataframe(base[["episode", "type", "horizon", "origins", "warnings", "precision", "recall", "base_rate", "false_alarms", "misses", "price_rule_precision_same_origins"]], hide_index=True, width="stretch", column_config={k: st.column_config.NumberColumn(format="percent") for k in ("precision", "recall", "base_rate", "price_rule_precision_same_origins")})
        st.subheader("Do conclusions survive different assumptions?")
        sensitivity = available.groupby(["publication_lag", "severity", "horizon"]).agg(Assessed_cases=("origins", lambda s: int(s.gt(0).sum())),
                         **{"Median case precision": ("precision", "median"), "Median case base rate": ("base_rate", "median"), "False alarms across case origins": ("false_alarms", "sum")}).reset_index()
        st.dataframe(sensitivity, hide_index=True, width="stretch", column_config={k: st.column_config.NumberColumn(format="percent") for k in ("Median case precision", "Median case base rate")})
        st.caption("The base case uses a one-session publication delay. All nine severity/delay combinations are retained; no winning threshold is selected. Medians over different eligible cases are not a pooled accuracy estimate. Unknown mechanisms and unresolved economic labels are excluded, not called successes.")
        st.download_button("Download all hypothesis results", (folder / "scorecards.csv").read_bytes(), "hypothesis-scorecards.csv", icon=":material/download:")
        return
    case_ids = episodes.episode.tolist()
    most_covered = episodes.source_qualified_origins.idxmax()
    case = st.selectbox("Historical case", case_ids, index=int(most_covered), format_func=lambda v: v.replace("_", " "))
    panel = pd.read_parquet(folder / "origins.parquet")
    panel = panel.loc[panel.episode.eq(case) & panel.publication_lag.eq(1) & panel.severity.eq(1.)].sort_values("origin")
    record = episodes.loc[episodes.episode.eq(case)].iloc[0]
    origins = panel.origin.tolist()
    peak = pd.Timestamp(record.get("peak"))
    default = max(0, int(panel.origin.searchsorted(peak-pd.Timedelta(days=90)))-1) if pd.notna(peak) else len(panel)//2
    selected = st.select_slider("Evidence available at this close", options=origins, value=origins[min(default, len(origins)-1)], format_func=lambda d: str(pd.Timestamp(d).date()))
    row = panel.loc[panel.origin.eq(selected)].iloc[0]
    reveal = st.toggle("Reveal subsequent market outcomes", value=True)
    st.subheader("The assessment using only then-available releases")
    st.write(asof_discussion(row))
    flags = [{"Mechanism": RULES[k], "State": "Warning" if row[k] == 1 else "Below fixed threshold" if row[k] == 0 else "Unknown / insufficient coverage"} for k in RULES]
    st.dataframe(pd.DataFrame(flags), hide_index=True, width="stretch")
    observations = pd.read_parquet(folder / "observations.parquet")
    identifiers = [str(row[k]) for k in row.index if k.endswith(".row_id") and pd.notna(row[k])]
    evidence = observations.loc[observations.row_id.isin(identifiers)]
    st.dataframe(evidence[["metric", "value", "unit", "available_date", "source_url"]], hide_index=True, width="stretch", column_config={"source_url": st.column_config.LinkColumn()})
    prices = pd.read_parquet(folder / "prices.parquet")
    registry = pd.read_csv(folder / "case_registry.csv").set_index("episode").loc[case]
    start, end = pd.Timestamp(registry.start_date), pd.Timestamp(registry.end_date)
    shown_end = end if reveal else selected
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.14, row_heights=[.65, .35],
                        subplot_titles=("Market path from first covered close", "Then-available economic warning states"))
    for market in dict.fromkeys([record.market, "SPY", "QQQ"]):
        if market not in prices:
            continue
        values = prices[market].loc[start:shown_end].dropna()
        if len(values):
            fig.add_scatter(x=values.index, y=values/values.iloc[0]-1, name=market, connectgaps=False, row=1, col=1)
    for offset, rule in enumerate(RULES):
        shown = panel.loc[panel.origin.le(shown_end)]
        fig.add_scatter(x=shown.origin, y=shown[rule]*.55+offset, name=rule.replace("_", " "),
                        mode="lines", line_shape="hv", connectgaps=False, showlegend=False,
                        customdata=[["Warning" if value == 1 else "Below threshold" if value == 0 else "Unknown"] for value in shown[rule]],
                        hovertemplate="%{x|%b %d, %Y}<br>" + RULES[rule] + ": %{customdata[0]}<extra></extra>", row=2, col=1)
    for row_number in (1, 2):
        fig.add_vline(x=pd.Timestamp(selected).to_pydatetime(), line_dash="dash", line_color="#606b69", row=row_number, col=1)
    fig.update_yaxes(tickformat=".0%", row=1, col=1)
    fig.update_yaxes(tickvals=np.arange(len(RULES)), ticktext=["Demand/activity", "Utilization", "Supply", "Credit", "Clustered"], row=2, col=1)
    style(fig)
    fig.update_layout(height=700, margin={"t": 125, "l": 20, "r": 20, "b": 20}, legend={"orientation": "h", "y": 1.12, "yanchor": "bottom"})
    st.plotly_chart(fig, width="stretch")
    if reveal:
        st.subheader("What happened afterward? Evaluation only")
        outcomes = [{"Sessions ahead": h, "Return": row.get(f"future_{h}.return"), "Further closing loss": row.get(f"future_{h}.additional_drawdown"), "Sessions to trough": row.get(f"future_{h}.time_to_trough_sessions")} for h in (21, 63, 126)]
        st.dataframe(pd.DataFrame(outcomes), hide_index=True, width="stretch", column_config={k: st.column_config.NumberColumn(format="percent") for k in ("Return", "Further closing loss")})
        st.subheader("Bots versus buy-and-hold over the same full case window")
        bot_source = json.loads((folder / "bot_source.json").read_text())
        selected_markets = list(dict.fromkeys([record.market, "SPY", "QQQ"]))
        table = episode_performance(prices.reindex(columns=[m for m in selected_markets if m in prices]), pd.read_parquet(folder / "bot_returns.parquet"), pd.read_parquet(folder / "bot_cash.parquet"), start, min(end, prices.index[-1]), bot_source.get("catalog", []))
        st.dataframe(table, hide_index=True, width="stretch", column_config={k: st.column_config.NumberColumn(format="percent") for k in ("Return", "Worst drawdown", "Average cash / T-bills")})
        st.caption(bot_source.get("qualification", "Comparable strategy history unavailable") + " Blank results mean incomplete coverage; no shortened window is substituted. Nasdaq Composite is a price index, not QQQ or a total-return ETF.")
        comparison = portfolio_figure(prices.reindex(columns=[m for m in selected_markets if m in prices]),
            pd.read_parquet(folder / "bot_returns.parquet"), pd.read_parquet(folder / "bot_cash.parquet"),
            start, min(end, prices.index[-1]), bot_source.get("catalog", []))
        if comparison is not None:
            st.plotly_chart(comparison, width="stretch")
