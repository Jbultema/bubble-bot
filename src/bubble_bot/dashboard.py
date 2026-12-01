"""Bubble Bot structural research workspace."""

import json
import re
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from bubble_bot.charts import analog_figure, clocks_figure, damage_figure, return_paths, style
from bubble_bot.contracts import finite
from bubble_bot.pipeline import calendar, latest, run
from bubble_bot.structural import propagate

st.set_page_config(page_title="Bubble Bot | Investment-cycle research", page_icon=":material/hub:", layout="wide")
st.markdown(
    """<style>
.block-container{max-width:1380px;padding-top:1.7rem;padding-bottom:3rem}
h1{font-size:1.85rem!important;letter-spacing:0!important;line-height:1.2!important}
h2{font-size:1.3rem!important;letter-spacing:0!important}h3{font-size:1.05rem!important}
p,li,button,label{letter-spacing:0!important}
[data-testid="stSidebar"]{background:#f1f5f3;border-right:1px solid #dfe6e2}
[data-testid="stMetric"]{border-top:2px solid #d7e2dc;padding:12px 0;min-height:106px}
[data-testid="stMetricValue"]{font-size:1.4rem!important}
[data-testid="stExpander"]{border-radius:5px!important;box-shadow:none!important}
[data-testid="stBaseButton-primary"]{background:#19786c;border-color:#19786c}
@media(max-width:640px){.block-container{padding:1rem .85rem 3rem}
[data-testid="stPlotlyChart"] .modebar-container{display:none!important}
[data-testid="stHorizontalBlock"]{flex-wrap:wrap!important}
[data-testid="stColumn"]{min-width:100%!important}
[data-testid="stHorizontalBlock"]:has(>[data-testid="stColumn"] [data-testid="stMetric"])>[data-testid="stColumn"]{min-width:calc(50% - .5rem)!important;flex:1 1 calc(50% - .5rem)!important}}
</style>""",
    unsafe_allow_html=True,
)

ROOT = Path.cwd()
VIEWS = {
    "read": "Current assessment",
    "damage": "Market & credit",
    "economics": "Capital economics",
    "scenarios": "Scenarios & transmission",
    "history": "Historical evidence",
    "lab": "Hypothesis replay lab",
    "ecosystem": "Cross-bot evidence",
    "ledger": "Evidence & accountability",
}
with st.sidebar:
    st.subheader("Bubble Bot")
    st.caption("STRUCTURAL INVESTMENT CYCLES")
    chosen = st.query_params.get("view", "read")
    if chosen not in VIEWS:
        chosen = "read"
    for key, name in VIEWS.items():
        if st.button(name, key="nav_" + key, width="stretch", type="primary" if key == chosen else "tertiary"):
            st.query_params["view"] = key
            st.rerun()
    st.divider()
    st.link_button("Portfolio Lab", "http://localhost:8512", icon=":material/open_in_new:", width="stretch")
    st.link_button("Trade Bot deep dive", "http://localhost:8502", icon=":material/open_in_new:", width="stretch")
    if st.button("Refresh shared evidence", icon=":material/sync:", width="stretch"):
        with st.spinner("Assessing shared public research artifacts"):
            try:
                run(ROOT, ROOT.parent / "portfolio-lab", refresh_sources=True)
                st.rerun()
            except (OSError, ValueError) as exc:
                st.error(str(exc))
    st.caption("Advisory only · Manual refresh\n\nNo execution or position-sizing authority")

try:
    state, folder = latest(ROOT)
except (ValueError, OSError) as exc:
    st.error("Evidence integrity check failed: " + str(exc))
    st.stop()
if not state:
    st.title("Bubble Bot")
    st.info("No assessed shared evidence is available yet.")
    st.stop()
analysis = json.loads((folder / "analysis.json").read_text())
prices = pd.read_parquet(folder / "prices.parquet")
features = pd.read_parquet(folder / "features.parquet")
f = state["market"]["features"]
st.title("Bubble Bot" if chosen == "read" else VIEWS[chosen])
st.caption(
    f"PRICE CLOSE {state['market_date']} · EVIDENCE CAPTURE {pd.Timestamp(state['as_of']).tz_convert('America/Denver').strftime('%b %d, %I:%M %p %Z')} · 3–36 MONTH RESEARCH HORIZON"
)
from bubble_bot.adapters import latest_completed

expected = str(latest_completed(calendar()).date())
if state["market_date"] != expected:
    st.warning(
        f"Price archive ends {state['market_date']}; latest completed session is {expected}. This is not a live market assessment."
    )


def note_sections(sections):
    for section in sections:
        st.subheader(section["title"])
        for paragraph in section["paragraphs"]:
            text = re.sub(
                r"\[\[([^\]]+)\]\]", lambda m: "**" + analysis["facts"][m[1]]["display"] + "**", paragraph["text"]
            )
            st.write(text)


if chosen == "read":
    st.header(analysis["note"]["headline"])
    note_sections(analysis["note"]["sections"][:1])
    cols = st.columns(3)
    for col, (label, value, detail) in zip(
        cols,
        [
            ("Structural vulnerability", "Not assessable", "AI-specific returns and utilization are missing"),
            (
                "Equity rollover",
                "Market fracture" if f.get("QQQ.dd126", 0) <= -0.1 else "No major fracture",
                "Measured separately from an investment bust",
            ),
            ("Systemic transmission", "Not established", "Broad credit alone cannot establish contagion"),
        ],
    ):
        col.metric(label, value)
        col.caption(detail)
    fundamentals = [r for r in state.get("financials", []) if finite(r.get("capex_yoy"))]
    if fundamentals:
        st.markdown("**Reported spending has not contracted in the observed issuer sample.**")
        st.write(
            "; ".join(
                f"{r['ticker']} cash capex {r['capex_yoy']:+.1%} year-on-year for the quarter ended {r['period_end']}"
                for r in fundamentals
            )
            + ". These older, newly captured reports challenge an already-underway broad spending bust, not a possible future slowdown. They do not establish AI-specific investment returns."
        )
    st.subheader("The clocks do not have to agree")
    st.plotly_chart(clocks_figure(state["cycle_clocks"]), width="stretch", config={"displayModeBar": False})
    st.caption(
        "Unknown is an evidence gap, not an early-cycle classification. Clock stages are research assessments, not calibrated forecasts."
    )
    left, right = st.columns([1.4, 1], gap="large")
    with left:
        st.subheader("A rebound versus a repair")
        st.plotly_chart(
            return_paths(prices, ["QQQ", "SPY", "SMH", "RSP"]), width="stretch", config={"displayModeBar": False}
        )
        st.caption("Total-return-adjusted shared price series · Same displayed starting close · Past half-year")
    with right:
        note_sections(analysis["note"]["sections"][1:3])
    note_sections(analysis["note"]["sections"][3:])
    if analysis.get("error"):
        st.warning(analysis["error"])
    if isinstance(analysis.get("review"), dict) and analysis["review"].get("accepted"):
        st.caption("Analyst note passed a separate, evidence-bound Codex skeptical-review session. This is model review, not independent human verification or a forecast-skill score.")
    st.subheader("The next observations with real decision value")
    for title, detail in [
        (
            "Financing terms, not just financing headlines",
            "Compare secured, guaranteed and standalone borrowing on rating-matched terms.",
        ),
        (
            "Funded investment, not announced capacity",
            "Track actual spending revisions, project commitments, cancellations and supplier orders.",
        ),
        (
            "Cash productivity, not internal usage at retail prices",
            "Separate customer cash receipts, AI margins and incremental capital returns from adoption.",
        ),
    ]:
        st.markdown("**" + title + "**")
        st.write(detail)
    st.caption("Narration: " + analysis["mode"].replace("_", " ") + ". No external model is enabled by default.")
elif chosen == "damage":
    st.header("How broad is the damage, and is credit confirming it?")
    mode = st.segmented_control("Market lens", ["Price damage", "Credit", "Breadth"], default="Price damage")
    if mode == "Price damage":
        members = state["market"]["securities"]
        st.plotly_chart(damage_figure(members), width="stretch", config={"displayModeBar": False})
        mass = state["market"]["damage_mass"]
        st.subheader("Drawdown mass must retain the missing members")
        a, b, c = st.columns(3)
        a.metric("Universe coverage", f"{mass['coverage']:.0%}")
        b.metric("Weight down at least 20% / lower bound", f"{mass['lower_20']:.0%}")
        c.metric("Weight down at least 20% / upper bound", f"{mass['upper_20']:.0%}")
        st.caption(
            state["market"]["weighting"]
            + ". Missing members widen the bounds; the covered subset is not silently reweighted."
        )
        missing = [r["ticker"] for r in members if r["drawdown_252"] is None]
        if missing:
            st.warning("No complete one-year history: " + ", ".join(missing))
    elif mode == "Credit":
        credit = state["credit"]
        if credit.get("observations"):
            panel = pd.DataFrame(credit["observations"]).tail(126)
            fig = go.Figure(
                go.Scatter(
                    x=panel.observation_date, y=panel.value, name="HY OAS", line={"color": "#785ac2", "width": 2}
                )
            )
            fig.update_yaxes(title="Spread / percentage points")
            st.plotly_chart(style(fig), width="stretch")
            st.write(credit["qualification"])
            st.link_button("FRED source", credit["source_url"], icon=":material/open_in_new:")
        st.warning(
            "AI issuer spreads, project-finance terms and CDS are unavailable. Do not infer borrower repair from this broad index."
        )
    else:
        fig = go.Figure(
            go.Scatter(
                x=features.index[-252:],
                y=features["breadth.long"].tail(252),
                line={"color": "#19786c"},
                connectgaps=False,
            )
        )
        st.plotly_chart(style(fig, percent=True), width="stretch")
        st.write(
            "Fixed nine-sector ETF participation above each 200-session average. This is not all-stock breadth or advance-decline volume."
        )
elif chosen == "economics":
    st.header("What is known about the investment economics?")
    rows = state.get("financials", [])
    if rows:
        cash_rows = [r for r in rows if finite(r.get("cash_capex")) and finite(r.get("operating_cash"))]
        if cash_rows:
            st.subheader("Spending versus internally generated cash")
            fig = go.Figure()
            for field, label, color in (
                ("operating_cash", "Operating cash flow", "#19786c"),
                ("cash_capex", "Cash capital investment", "#785ac2"),
            ):
                fig.add_trace(
                    go.Bar(
                        x=[r["ticker"] for r in cash_rows],
                        y=[r[field] / 1e9 for r in cash_rows],
                        name=label,
                        marker_color=color,
                        hovertemplate="%{x}: $%{y:.2f}bn<extra>%{fullData.name}</extra>",
                    )
                )
            fig.update_yaxes(title="USD billions / reported quarter")
            st.plotly_chart(style(fig), width="stretch")
            st.write(
                "Spending above operating cash creates a funding requirement in that quarter; spending below it leaves corporate cash after the measured investment. Neither establishes the return on AI capital."
            )
        table = pd.DataFrame(rows)[
            ["ticker", "period_start", "period_end", "duration_days", "capex_to_revenue", "fcf_margin", "scope"]
        ]
        st.dataframe(
            table,
            hide_index=True,
            width="stretch",
            column_config={
                "capex_to_revenue": st.column_config.NumberColumn("Capex / revenue", format="percent"),
                "fcf_margin": st.column_config.NumberColumn("FCF margin", format="percent"),
            },
        )
        st.write(
            "Duration-matched reported consolidated facts. These are not an AI industry aggregate. Noncash finance leases, acquisitions and segment allocations are not silently included."
        )
        for row in rows:
            st.link_button(row["ticker"] + " primary issuer source", row["source_url"], icon=":material/open_in_new:")
    else:
        st.warning(
            "No verified SEC company-fact capture is available. Consolidated economics cannot be assessed from the price panel."
        )
    with st.expander("Coverage by evidence pillar"):
        st.dataframe(pd.DataFrame(state["pillars"]), hide_index=True, width="stretch")
    st.subheader("Investment announcements are not funded demand")
    st.write(
        "Projects, financing events, pricing observations and AI-specific capital returns enter the source-bound evidence ledger. Until supplied, those clocks remain unknown."
    )
elif chosen == "scenarios":
    st.header("Keep the benign and adverse explanations alive")
    with st.expander("Create a separate monitored scenario"):
        with st.form("new_scenario"):
            scenario_name = st.text_input("Scenario name", max_chars=100)
            scenario_conditions = st.text_area("Observable conditions and what would falsify them", max_chars=3000)
            scenario_horizon = st.selectbox("Horizon / months", [3, 6, 12, 24, 36])
            save = st.form_submit_button("Register planning scenario", icon=":material/add:")
        if save:
            from bubble_bot.store import Store

            store = Store(ROOT / "data/evidence.sqlite")
            try:
                store.save_scenario(
                    {
                        "name": scenario_name,
                        "conditions": scenario_conditions,
                        "horizon_months": scenario_horizon,
                        "probability": None,
                        "authority": "planning_only",
                    }
                )
                st.success(
                    "Planning scenario registered. It will enter the next assessed snapshot; no probability or trade was created."
                )
            except ValueError as exc:
                st.error(str(exc))
            finally:
                store.close()
    for custom in state.get("custom_scenarios", []):
        with st.expander(custom["name"] + " · user-defined planning scenario"):
            st.write(custom["conditions"])
            st.caption(
                f"Horizon {custom['horizon_months']} months · Created {custom['created_at']} · No calibrated probability"
            )
    selected = st.selectbox("Scenario", list(state["scenarios"]), format_func=lambda s: s["id"] + " · " + s["name"])
    st.subheader(selected["name"])
    st.write(selected["definition"])
    st.caption("Assessment: " + selected["status"] + " · Horizon: 3–36 months · Probabilities are not calibrated")
    for hid in selected["hypotheses"]:
        h = next(h for h in state["hypotheses"] if h["id"] == hid)
        st.markdown("**" + h["name"] + ": " + h["assessment"] + "**")
        st.write("Would weaken the thesis: " + h["falsifier"])
    st.divider()
    st.subheader("Conditional funding-shock laboratory")
    st.caption("User-specified planning assumptions, not company exposure estimates or a forecast.")
    shock = st.slider("Funding contraction", 0, 100, 30, format="%d%%") / 100
    sensitivity = st.slider("Each downstream relationship / sensitivity range", 0.0, 1.0, (0.1, 0.5), step=0.05)
    nodes = ["Funded customers", "Model providers", "Compute providers", "Hardware / infrastructure"]
    result = propagate(nodes, [(nodes[i], nodes[i + 1], *sensitivity) for i in range(3)], shock)
    fig = go.Figure(
        go.Bar(
            x=list(result),
            y=[r["median"] for r in result.values()],
            error_y={
                "type": "data",
                "array": [r["p90"] - r["median"] for r in result.values()],
                "arrayminus": [r["median"] - r["p10"] for r in result.values()],
            },
            marker_color="#785ac2",
        )
    )
    st.plotly_chart(style(fig, percent=True), width="stretch")
    st.caption(
        "Median and 10th–90th percentile of bounded planning propagation. Ranges arise from assumptions, not estimated economic confidence."
    )
elif chosen == "history":
    st.header("Does the warning tell us more than price damage already does?")
    validation_pointer = ROOT / "reports/validation/latest.json"
    if validation_pointer.exists():
        from bubble_bot.contracts import digest

        pointer = json.loads(validation_pointer.read_text())
        validation_folder = Path(pointer["report"]).resolve()
        meta_file = validation_folder / "manifest.json"
        if (
            validation_folder.is_relative_to((ROOT / "reports/validation").resolve())
            and digest(meta_file) == pointer["manifest_sha256"]
        ):
            meta = json.loads(meta_file.read_text())
            summary_file = validation_folder / "summary.json"
            if digest(summary_file) == meta["artifacts"]["summary.json"]:
                summary = json.loads(summary_file.read_text())
                comparisons = summary["summary"]
                if comparisons and all(
                    r["absolute_error"] > r["baseline_error"] and r["empirical_frequency_brier"] > r["baseline_brier"]
                    for r in comparisons
                ):
                    st.warning(
                        "Both analog methods underperformed their contemporaneous baselines on return error and drawdown-event scoring. Treat historical resemblance as context, not demonstrated predictive skill."
                    )
                with st.expander("Walk-forward method comparison and recent replay"):
                    st.dataframe(pd.DataFrame(comparisons), hide_index=True, width="stretch")
                    st.caption(
                        "Lower return error and Brier scores are better. Empirical analog frequencies are not calibrated probabilities. Query outcomes do not overlap within each horizon; cycles are reused across queries."
                    )
                    replay_file = validation_folder / "recent_40_sessions.csv"
                    if digest(replay_file) == meta["artifacts"]["recent_40_sessions.csv"]:
                        st.download_button(
                            "Download 40-session reconstruction",
                            replay_file.read_bytes(),
                            "bubble-replay-40.csv",
                            icon=":material/download:",
                        )
    lens = st.segmented_control(
        "Historical question", ["Comparable states", "Warning usefulness", "Cycle Tracker"], default="Comparable states"
    )
    if lens == "Comparable states":
        method = st.selectbox("Similarity method", ["Standardized distance", "Regularized Mahalanobis"])
        analogs = state["analogs"] if method == "Standardized distance" else state["alternative_analogs"]
        st.plotly_chart(analog_figure(analogs), width="stretch")
        st.caption(
            "QQQ outcomes over 60 subsequent sessions, fully mature before the current query. Each episode contributes at most one non-overlapping match."
        )
        st.dataframe(
            pd.DataFrame(
                [
                    {k: r[k] for k in ("date", "episode", "mechanism", "distance", "coverage")}
                    for r in analogs.get("matches", [])
                ]
            ),
            hide_index=True,
            width="stretch",
        )
        st.warning(
            "Price analogs are not structural analogs. Dot-com / telecom, Japan and survivor-free sector-bust cohorts are unavailable in this shared history."
        )
    elif lens == "Warning usefulness":
        horizon = st.selectbox("Outcome horizon / sessions", [20, 60])
        rows = [r for r in state["warning_validation"] if r["horizon_sessions"] == horizon]
        st.dataframe(
            pd.DataFrame(rows).drop(columns=["authority", "horizon_sessions"]), hide_index=True, width="stretch"
        )
        st.write(
            "A hit means QQQ closed at least 10% below the comparison close inside the horizon. Non-overlapping dates are shared across every rule; warning dates do not select the cohort. This is retrospective diagnosis, not original forecast skill."
        )
        st.warning(
            "Structural incremental value is not established: a price-only test cannot validate capital-cycle intelligence. No portfolio overlay has been promoted."
        )
    else:
        records = state.get("cycle_tracker_context", [])
        st.write(
            "Cycle Tracker is a market-path heuristic, not Bubble Bot's economic clock. Its stored headline and prose can disagree; neither is imported as calibrated confidence."
        )
        if records:
            st.dataframe(
                pd.DataFrame(records).drop(columns=["readout"], errors="ignore"), hide_index=True, width="stretch"
            )
            with st.expander("Source readout and qualifications"):
                st.text(records[0].get("readout", ""))
        st.caption("No prospective skill score is claimed from stored research replays.")
elif chosen == "lab":
    from bubble_bot.history_ui import render as render_history_lab

    render_history_lab(ROOT)
elif chosen == "ecosystem":
    context = state.get("ecosystem", {})
    st.header("What the whole research system is actually saying")
    st.caption(f"Ecosystem close {context.get('as_of_session', 'unavailable')} versus Bubble Bot price close {state['market_date']}. Related price models are not independent confirmations.")
    st.subheader("Bot behavior and timing")
    bot_frame = pd.DataFrame(context.get("bots", []))
    if len(bot_frame):
        fields = ["label", "equity_risk_proxy", "cash", "cash_change_5", "cash_change_21", "selection_cadence", "last_target_change", "reason"]
        st.dataframe(bot_frame.reindex(columns=fields), hide_index=True, width="stretch", column_config={k: st.column_config.NumberColumn(format="percent") for k in ("equity_risk_proxy", "cash", "cash_change_5", "cash_change_21")})
    st.subheader("Cycle Tracker agreement and contradictions")
    st.dataframe(pd.DataFrame(context.get("cycle_tracker", [])), hide_index=True, width="stretch")
    if any(r.get("phase_conflict") for r in context.get("cycle_tracker", [])):
        st.warning("Cycle Tracker's stored structured phase and accompanying prose disagree. Bubble Bot does not turn either into a confidence score.")
    st.subheader("All captured macro indicators")
    macro = pd.DataFrame(context.get("macro", []))
    query = st.text_input("Find a macro series", key="ecosystem_macro_search")
    if len(macro):
        if query:
            macro = macro.loc[macro[["Series", "Indicator", "Category"]].astype(str).apply(lambda col: col.str.contains(query, case=False, regex=False)).any(axis=1)]
        st.dataframe(macro, hide_index=True, width="stretch", height=360, column_config={"Source": st.column_config.LinkColumn()})
    st.subheader("Positioning")
    st.dataframe(pd.DataFrame(context.get("positioning", [])), hide_index=True, width="stretch")
    st.caption("Net / open-interest fractions are not historical percentiles; scheduled publication times are not verified historical release times.")
    st.subheader("Relevant reported events")
    for row in context.get("news", []):
        st.markdown("**" + row["title"] + "**")
        st.caption(str(row["available_at"]) + " | " + str(row["coverage"]) + " | " + str(row["content_kind"]))
        st.link_button("Reported source", row["url"], icon=":material/open_in_new:", key="eco_" + row["url"])
    st.subheader("Coverage and limits")
    st.dataframe(pd.DataFrame(context.get("coverage", [])), hide_index=True, width="stretch")
else:
    st.header("Every conclusion should survive an evidence check")
    a, b, c = st.columns(3)
    a.metric("Prospective calls", state["prospective"]["registered"])
    b.metric("Matured outcomes", state["prospective"]["resolved"])
    c.metric("Forecast skill", "Not established")
    tab = st.segmented_control(
        "Evidence view", ["Hypotheses", "Source ledger", "Thesis history", "Data quality"], default="Hypotheses"
    )
    if tab == "Hypotheses":
        for h in state["hypotheses"]:
            with st.expander(h["id"] + " · " + h["name"] + " · " + h["assessment"]):
                st.write(h["thesis"])
                st.write("Falsifier: " + h["falsifier"])
                st.caption(
                    f"Independent event clusters: {h['event_clusters']} · Supporting score: {h['support']:.2f} · Counterevidence: {h['counter']:.2f}"
                )
    elif tab == "Source ledger":
        rows = state["evidence"]
        if not rows:
            st.info(
                "No source-bound economic evidence has been admitted yet. News absence is not a bullish observation."
            )
        for row in rows:
            st.markdown("**" + row["summary"] + "**")
            st.caption(row["statement_type"] + " · " + row["verification"] + " · " + row["available_at"])
            st.link_button("Source", row["source_url"], icon=":material/open_in_new:", key=row["id"])
    elif tab == "Thesis history":
        st.dataframe(pd.read_parquet(folder / "thesis_history.parquet"), hide_index=True, width="stretch")
        st.caption(
            "Capture history begins with this implementation. No reconstructed day is presented as an original live thesis."
        )
    else:
        st.json(state["data_quality"])
        st.json(state["signal_lineage"])
    st.download_button(
        "Download structural assessment",
        (folder / "readout.md").read_text(),
        "bubble-bot-readout.md",
        icon=":material/download:",
    )
    with st.expander("Verified run manifest"):
        st.json(json.loads((folder / "manifest.json").read_text()))
st.divider()
st.caption(
    "Advisory research only. Missing evidence is not zero risk. Scenario scores are not probabilities. All trades remain human decisions through Portfolio Lab."
)
