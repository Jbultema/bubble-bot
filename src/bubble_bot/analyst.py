"""Grounded analytical notes and an opt-in, source-restricted analyst/reviewer adapter."""

import json
import os
import re
import shlex
import subprocess
from urllib.parse import urlparse

from bubble_bot.contracts import finite, key

PROMPT = """You are a structural investment-cycle analyst, not an execution engine.
Distinguish adoption from paid demand, revenue from free cash flow, consolidated from AI economics,
price damage from funding contraction, and structural vulnerability from market timing.
Explain mechanisms and counterarguments. Never infer credit repair from an equity rally.
Use only supplied facts. Every number must appear as [[fact_id]], never as an invented literal.
Every paragraph needs supporting fact_ids. Missing evidence means unknown, not healthy or impaired.
Historical market similarity is not structural similarity or a countdown. Never assign probabilities.
Return JSON {headline, sections:[{title, paragraphs:[{text,fact_ids}]}]} with substantive, plain prose.
Cover changes, cross-asset confirmation, economic evidence, alternatives, historical placement,
falsification, decisive next observations and Portfolio Lab relevance. No generic introduction or hype.
Use ecosystem facts to explain macro, positioning, events and every bot's actual behavior.
An unchanged monthly control is not a fresh risk-on decision; the Swing ETF control is not the stock-shadow strategy.
Keep five-, twenty- and twenty-one-session windows distinct. Observed, publication and capture dates differ.
Expose Cycle Tracker phase conflicts and dated captures; never turn its raw scores into confidence.
A current level does not establish a change: words such as unchanged, repaired, improved or deteriorated require an explicit comparison in the supplied facts.
Name the indicator whenever quoting a macro value; do not leave readers guessing which inflation or activity measure is being compared.
Do not import claims from remembered history or the user's example narrative. Missing economic inputs remain unknown.
Explain conditional implications for research positioning without account-specific allocation orders.
"""


def fact_pack(state):
    market = state["market"]
    facts = {}
    for name in (
        "QQQ.r5",
        "QQQ.r20",
        "QQQ.r60",
        "QQQ.dd126",
        "SPY.r20",
        "SPY.dd126",
        "SMH.r20",
        "RSP.r20",
        "RSP.relative20",
        "breadth.long",
        "QQQ.vol20",
    ):
        value = market["features"].get(name)
        if finite(value):
            facts[name] = {
                "value": value,
                "display": f"{value:.1%}",
                "source": "shared_price_panel",
                "type": "derived_metric",
            }
    credit = state["credit"]
    if credit.get("status") == "observed":
        for name, field, unit in (("credit.level", "latest_percent", "%"), ("credit.change", "change_20_bp", " bp")):
            if finite(credit.get(field)):
                facts[name] = {
                    "value": credit[field],
                    "display": f"{credit[field]:.0f}{unit}" if unit == " bp" else f"{credit[field]:.2f}{unit}",
                    "source": credit["source_url"],
                    "type": "derived_metric",
                    "as_of": credit["observation_date"],
                }
    for h in state["hypotheses"]:
        facts[h["id"]] = {"display": h["assessment"], "name": h.get("name"), "thesis": h.get("thesis"),
                          "falsifier": h.get("falsifier"), "source": h["evidence_ids"], "type": "analytical_assessment"}
    facts["quality"] = {
        "display": "Structural coverage is incomplete; no calibrated scenario probabilities or allocation authority",
        "source": state["run_id"],
        "type": "unknown",
    }
    facts["analogs"] = {
        "display": "; ".join(r["episode"] + " (" + r["date"] + ")" for r in state["analogs"].get("matches", [])[:3])
        or "No eligible mature comparisons",
        "source": "historical_market_features",
        "type": "conditional_comparison",
    }
    facts["changes"] = {
        "display": str(len(state["changes"])) + " hypothesis revisions since the prior archived assessment",
        "source": state.get("prior_run_id"),
        "type": "derived_metric",
    }
    if state.get("market_date"):
        facts["market.close"] = {"display": state["market_date"], "source": "Verified shared public-price export", "type": "market_close_date"}
    facts["scope.controls"] = {"display": "Frozen research controls are not executed accounts or necessarily the promoted native strategy. Swing's monthly ETF control is distinct from its stock-shadow research. Shared price inputs are not independent evidence.",
                                "source": "Portfolio Lab native telemetry export contract", "type": "system_scope_contract"}
    for row in state.get("financials", []):
        for metric in ("capex_to_revenue", "fcf_margin", "capex_yoy"):
            if not finite(row.get(metric)):
                continue
            facts[row["ticker"] + "." + metric] = {
                "value": row[metric],
                "display": f"{row[metric]:.1%}",
                "source": row["source_url"],
                "type": "derived_metric",
                "scope": "consolidated",
                "period_end": row["period_end"],
            }
    ecosystem = state.get("ecosystem", {})
    for row in ecosystem.get("facts", []):
        value = row.get("value")
        if not finite(value):
            continue
        unit = row.get("unit")
        display = f"{value:+.1%}" if unit == "percent" else f"{value*100:+.1f} pp" if unit == "percentage_points" else f"{value:+.1f} bp" if unit == "basis_points" else f"{value:,.3g}"
        facts[row["id"]] = {"value": value, "display": display, "source": row.get("source"),
                            "as_of": row.get("observed"), "label": row["label"], "type": "ecosystem_computed_signal",
                            "qualification": row.get("qualification")}
    for bot in ecosystem.get("bots", []):
        context = {"label": bot["label"], "source": "hash-bound Portfolio Lab close pack", "type": "model_rule_not_market_forecast",
                   "same_close": bot.get("latest_price_close_matches"), "eligible": bot.get("eligible_for_comparison")}
        for field, value in (("behavior", str(bot.get("reason", "Not supplied")).replace("_", " ")),
                             ("cadence", bot["selection_cadence"]), ("target_change", bot.get("last_target_change")),
                             ("evidence_close", bot.get("as_of"))):
            facts[f"bot.{bot['system']}.{field}"] = {**context, "display": str(value) if value is not None else "Not supplied"}
    for row in ecosystem.get("macro", []):
        identifier = "macro.series." + row["Series"]
        context = {"label": row["Indicator"], "observed": row["Observed"], "age_days": row["Age / days"],
                   "source": row.get("Source"), "type": "current_revised_macro_level", "qualification": row["Vintage"],
                   "units": "source units not independently verified; prefer unit-qualified derived macro metrics when quoting levels"}
        facts[identifier] = {**context, "value": row["Latest"], "display": f"{row['Latest']:,.4g}"}
        facts[identifier + ".date"] = {**context, "display": row["Observed"], "type": "observation_date_not_release_date"}
    for i, row in enumerate(ecosystem.get("positioning", [])):
        context = {"ticker": row["ticker"], "report_date": row["report_date"], "timing_quality": row["timing_quality"],
                   "fresh_flag": row.get("fresh"), "source": "Position Bot captured CFTC research panel", "type": "positioning_context_not_percentile"}
        for metric, label in (("asset_net_fraction_open_interest", "asset net / open interest"), ("fast_net_fraction_open_interest", "fast net / open interest")):
            value = row.get(metric)
            facts[f"position.{i}.{metric}"] = {**context, "label": label, "display": f"{value:.1%}" if finite(value) else "Unavailable"}
        facts[f"position.{i}.date"] = {**context, "display": row["report_date"]}
    for i, row in enumerate(ecosystem.get("news", [])[:20]):
        facts[f"news.{i}"] = {"display": row["title"], "source": row.get("url"), "type": "attributed_report",
                               "available_at": row["available_at"], "coverage": row["coverage"], "content_kind": row["content_kind"]}
    for i, row in enumerate(ecosystem.get("cycle_tracker", [])[:3]):
        context = {"market_date": row["market_date"], "phase": row["phase"], "prose_phase": row["prose_phase"], "phase_conflict": row["phase_conflict"],
                   "source": "Trade Bot Cycle Tracker captured export", "type": "uncalibrated_market_path_heuristic"}
        for field, value in (("phase", str(row["phase"]).replace("_", " ")), ("prose_phase", str(row["prose_phase"]).replace("_", " ")),
                             ("date", row["market_date"])):
            facts[f"cycle.{i}.{field}"] = {**context, "display": value}
    history = state.get("historical_research", {})
    if history:
        facts["history.quality"] = {"display": history.get("qualification", "Retrospective hypothesis replay, not original predictions"),
                                     "source": "Bubble Bot hash-bound historical lab", "type": "research_qualification"}
        facts["history.coverage"] = {"display": f"{history['episodes']} cases, {history['weekly_origins']} weekly origins, {history['sensitivity_configs']} fixed sensitivity configurations; {history['economic_labels_resolved']} economic labels resolved; {history['quarantined_rows']} suspect source cells excluded; no prospective forecasts",
                                      "source": history.get("manifest_sha256"), "type": "historical_research_coverage"}
        facts["history.rules"] = {"display": "Demand / housing-activity rollover, utilization pressure, supply accumulation and sector lending standards; confirmed deterioration requires multiple observed dimensions. Housing starts are a construction-activity proxy, not measured homebuyer demand. Related cases and shared outcomes are not independent samples.",
                                   "source": "Frozen retrospective economic-mechanism protocol", "type": "mechanism_and_proxy_qualification"}
        for i, row in enumerate(history.get("cases", [])):
            warnings = []
            for rule in ("demand_rollover", "utilization_pressure", "supply_pressure", "financing_tightening", "confirmed_deterioration"):
                first = row.get(rule + ".first")
                if not first:
                    continue
                lead = row.get(rule + ".lead_days_to_peak")
                timing = f"; {lead:+.0f} calendar days before realized price peak (negative means after)" if finite(lead) else "; price-peak timing unavailable"
                warnings.append(rule.replace("_", " ") + " first " + first + timing + "; active at first assessable close " + str(row.get(rule + ".left_censored")))
            facts[f"history.case.{i}"] = {"display": row["episode"] + ": " + ("; ".join(warnings) or "No tested economic warning assessable or triggered") + "; economic label resolved " + str(row.get("economic_label_resolved")),
                                           "source": history.get("manifest_sha256"), "type": "retrospective_mechanism_result_not_forecast"}
        for i, row in enumerate(history.get("placement", {}).get("matches", [])[:6]):
            context = {"episode": row["episode"], "origin": row["date"], "market": row["market"], "horizon_sessions": history["placement"]["horizon"],
                       "source": "Availability-matured historical price comparison", "type": "descriptive_analogy_not_forecast"}
            for metric, display in (("case", row["episode"].replace("_", " ")), ("date", row["date"]),
                                    ("return", f"{row['outcome']['return']:+.1%}"), ("loss", f"{row['outcome']['additional_drawdown']:.1%}"),
                                    ("distance", f"{row['distance']:.2f}"), ("horizon", str(history["placement"]["horizon"]))):
                facts[f"history.match.{i}.{metric}"] = {**context, "display": display}
    return facts


def baseline(state, facts):
    def paragraph(text, ids):
        return {"text": text, "fact_ids": [i for i in ids if i in facts] or ["quality"]}

    def token(name):
        return f"[[{name}]]" if name in facts else "unavailable"

    f = state["market"]["features"]
    damage = f.get("QQQ.dd126")
    headline = "Equity damage is measurable. An investment bust is not yet established."
    if finite(damage) and damage > -0.1:
        headline = "No major price fracture. Structural sustainability still needs direct evidence."
    sections = [
        {
            "title": "The market move and the underlying damage",
            "paragraphs": [
                paragraph(
                    f"QQQ returned {token('QQQ.r5')} over five sessions versus {token('QQQ.r20')} over twenty sessions, "
                    f"and sits {token('QQQ.dd126')} below its half-year closing high. A rebound and an unrepaired drawdown can coexist. "
                    "Neither tells us whether customers are earning adequate returns on AI spending.",
                    ["QQQ.r5", "QQQ.r20", "QQQ.dd126"],
                )
            ],
        },
        {
            "title": "The strongest counterargument",
            "paragraphs": [
                paragraph(
                    f"Sector participation is {token('breadth.long')} above long-term averages. RSP returned {token('RSP.r20')} "
                    f"over twenty sessions; its return difference versus SPY was {token('RSP.relative20')}. "
                    "Relative resilience only represents a genuine destination for capital when absolute returns and participation also hold. "
                    "This separates rotation away from concentrated leadership from indiscriminate liquidation.",
                    ["breadth.long", "RSP.r20", "RSP.relative20"],
                )
            ],
        },
        {
            "title": "Credit: corroboration, with a hard boundary",
            "paragraphs": [
                paragraph(
                    (
                        f"Broad high-yield spreads stand at {token('credit.level')}, changing {token('credit.change')} over twenty observations. "
                        + ("Widening alongside equity damage raises concern beyond one equity group. "
                           if (state["credit"].get("change_20_bp") or 0) > 0
                           else "This observation alone does not confirm worsening broad financing pressure. ")
                        if "credit.level" in facts
                        else "Fresh broad-credit evidence is missing. "
                    )
                    + "These are not AI issuer spreads, project-finance terms, or a measure of who can refinance. "
                    "Equity strength cannot resolve that missing evidence.",
                    ["credit.level", "credit.change", "quality"],
                )
            ],
        },
        {
            "title": "What is actually new in the structural thesis",
            "paragraphs": [
                paragraph(
                    "[[changes]]. Unassessed hypotheses stay unassessed: market losses do not prove falling utilization, "
                    "canceled projects or negative incremental capital returns. Direct economic events must have a source, "
                    "availability time and deduplicated event identity before changing that conclusion.",
                    ["changes", "quality"],
                )
            ],
        },
        {
            "title": "Where history helps, and where it does not",
            "paragraphs": [
                paragraph(
                    "The nearest eligible market-state comparisons include [[analogs]]. Matching uses price damage, participation, "
                    "volatility and relative leadership, with outcomes fully mature before the query date. "
                    "It cannot establish a telecom-style capital overbuild without comparable financing and investment data. "
                    "Recovery and ordinary-correction controls are retained to challenge the bust narrative.",
                    ["analogs", "quality"],
                )
            ],
        },
        {
            "title": "What would change the assessment",
            "paragraphs": [
                paragraph(
                    "A more constructive reading requires sustained absolute leadership repair, broad participation and independently improving financing. "
                    "A structural contraction reading needs actual spending cuts, weaker orders or funded-project cancellations; "
                    "a systemic reading additionally needs broad credit and real-activity deterioration. "
                    "Verified utilization, renewals and improving cash productivity would weaken the overbuild thesis.",
                    ["H01", "H07", "H11", "H12"],
                )
            ],
        },
        {
            "title": "Portfolio Lab relevance",
            "paragraphs": [
                paragraph(
                    "Keep the horizon distinction explicit: a vulnerable capital cycle can coexist with profitable near-term momentum. "
                    "Bubble Bot contributes a research watchlist and conflicts for review, not a separate vote to cut risk. "
                    "The price evidence is already shared with Trade Bot; counting it again would manufacture agreement. "
                    "Concentration limits or tactical overrides require separate incremental-performance validation.",
                    ["quality"],
                )
            ],
        },
    ]
    financial_paragraphs = []
    for row in state.get("financials", []):
        ticker = row["ticker"]
        ids = [ticker + ".capex_to_revenue", ticker + ".fcf_margin"]
        growth = ""
        if ticker + ".capex_yoy" in facts:
            growth = f" Reported cash spending changed [[{ticker}.capex_yoy]] year-on-year in the same quarter. "
            ids.append(ticker + ".capex_yoy")
        funding = (
            "Cash investment exceeds operating cash generation in this reported quarter; that is a funding burden, not evidence of default. "
            if row["fcf_margin"] < 0
            else "The consolidated business remains cash-generative after the measured cash investment; that does not establish adequate returns on AI capital. "
        )
        financial_paragraphs.append(
            paragraph(
                f"{ticker}'s duration-matched consolidated capex/revenue is [[{ids[0]}]] and free-cash-flow margin is [[{ids[1]}]]. "
                + growth
                + funding
                + "These measure corporate funding capacity, not the profitability of incremental AI investment. "
                "Lease-financed infrastructure and undisclosed segment economics can materially change that interpretation.",
                ids,
            )
        )
    if financial_paragraphs:
        sections.insert(4, {"title": "What reported cash economics can establish", "paragraphs": financial_paragraphs})
    return {"headline": headline, "sections": sections}


def validate_note(note, facts):
    if not isinstance(note.get("headline"), str) or not 10 <= len(note["headline"]) <= 240:
        raise ValueError("Invalid analyst headline")
    if re.search(r"\d|https?://", note["headline"]):
        raise ValueError("Headline must not introduce unsourced numeric or URL claims")
    sections = note.get("sections", [])
    if not 5 <= len(sections) <= 14:
        raise ValueError("Substantive analytical sections required")
    for section in sections:
        if not isinstance(section.get("title"), str) or re.search(r"\d|https?://", section["title"]):
            raise ValueError("Invalid section title")
        if not isinstance(section.get("paragraphs"), list) or not 1 <= len(section["paragraphs"]) <= 12:
            raise ValueError("An analytical section cannot be empty")
        for paragraph in section.get("paragraphs", []):
            text, ids = paragraph["text"], paragraph["fact_ids"]
            if not isinstance(text, str) or not 40 <= len(text) <= 5000 or not isinstance(ids, list):
                raise ValueError("Substantive evidence-bound paragraphs required")
            tokens = re.findall(r"\[\[([^\]]+)\]\]", text)
            stripped = re.sub(r"\[\[[^\]]+\]\]", "", text)
            if not ids or any(i not in facts for i in ids) or any(t not in ids for t in tokens):
                raise ValueError("Unsupported evidence reference")
            if re.search(r"\d|https?://", stripped):
                raise ValueError("All numeric and URL claims must come from evidence tokens")
    return note


def command_call(command, payload):
    result = subprocess.run(
        shlex.split(command),
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        timeout=180,
        check=True,
        env=os.environ.copy(),
    )
    if len(result.stdout) > 100_000:
        raise ValueError("Analyst response too large")
    return json.loads(result.stdout)


def analyze(state, *, root=None):
    facts = fact_pack(state)
    note = validate_note(baseline(state, facts), facts)
    mode, review, error = "deterministic_evidence_note", None, None
    if root is not None:
        from bubble_bot.analyst_runtime import config, reviewed_note

        if config(root):
            try:
                note, review = reviewed_note(root, facts, PROMPT)
                mode = "codex_analyst_separate_skeptical_review"
            except (ValueError, KeyError, TypeError, subprocess.SubprocessError, OSError) as exc:
                error = "Codex analysis failed; deterministic fallback retained: " + type(exc).__name__
                if isinstance(exc, ValueError):
                    error += ": " + str(exc)
            return {"mode": mode, "note": note, "facts": facts, "evidence_sha256": key(facts), "review": review,
                    "error": error, "qualification": "Evidence-bound model analysis with separately invoked model review, not independent human verification or demonstrated forecast skill."
                    if mode == "codex_analyst_separate_skeptical_review" else "Deterministic fallback; no reviewed model note was accepted for this assessment. No demonstrated forecast skill."}
    command = os.getenv("BUBBLE_BOT_ANALYST_COMMAND")
    reviewer = os.getenv("BUBBLE_BOT_REVIEWER_COMMAND")
    if command and reviewer:
        try:
            proposal = validate_note(command_call(command, {"instructions": PROMPT, "facts": facts}), facts)
            review = command_call(
                reviewer,
                {
                    "instructions": "Skeptically check every claim against supplied evidence. Reject causal leaps, unsupported facts and missing counterevidence. Return {approved:bool, issues:[str]}.",
                    "facts": facts,
                    "note": proposal,
                },
            )
            if review.get("approved") is True and review.get("issues") == []:
                note, mode = proposal, "configured_analyst_and_model_review"
            else:
                error = "Configured reviewer rejected the proposed note; grounded baseline retained"
        except (ValueError, KeyError, TypeError, subprocess.SubprocessError, OSError) as exc:
            error = "Configured analysis failed: " + type(exc).__name__
    return {
        "mode": mode,
        "note": note,
        "facts": facts,
        "evidence_sha256": key(facts),
        "review": review,
        "error": error,
        "qualification": "Evidence-reference and numeric validation cannot prove every prose inference. Model review is not independent human verification.",
    }


def markdown(analysis):
    facts = analysis["facts"]
    lines = ["# " + analysis["note"]["headline"], "", "Narration: " + analysis["mode"], ""]
    for section in analysis["note"]["sections"]:
        lines.extend(["## " + section["title"], ""])
        for paragraph in section["paragraphs"]:
            text = re.sub(r"\[\[([^\]]+)\]\]", lambda m: facts[m[1]]["display"], paragraph["text"])
            lines.extend([text, ""])
            sources = sorted(
                {
                    facts[i].get("source")
                    for i in paragraph["fact_ids"]
                    if isinstance(facts[i].get("source"), str) and facts[i]["source"].startswith("https://")
                }
            )
            if sources:
                def source_label(url):
                    parsed = urlparse(url)
                    if parsed.netloc == "fred.stlouisfed.org" and "/series/" in parsed.path:
                        return "FRED: " + parsed.path.rsplit("/", 1)[-1]
                    return {"www.microsoft.com": "Microsoft investor relations", "ir.aboutamazon.com": "Amazon investor relations",
                            "www.cnbc.com": "CNBC", "www.bbc.co.uk": "BBC", "nvidianews.nvidia.com": "NVIDIA newsroom"}.get(parsed.netloc, parsed.netloc)
                lines.extend(["Sources: " + ", ".join(f"[{source_label(url)}]({url})" for url in sources), ""])
    return "\n".join(lines)


def weekly_appendix(state):
    lines = [
        "",
        "## Weekly structural review",
        "",
        "| Pillar | Coverage | Verified source documents |",
        "|---|---|---|",
    ]
    for row in state["pillars"]:
        lines.append(f"| {row['name']} | {row['status']} | {row['verified_documents']} |")
    lines.extend(
        [
            "",
            "### Hypothesis balance",
            "",
            "| Hypothesis | Assessment | Support | Counterevidence | Event clusters |",
            "|---|---|---:|---:|---:|",
        ]
    )
    for h in state["hypotheses"]:
        lines.append(
            f"| {h['name']} | {h['assessment']} | {h['support']:.2f} | {h['counter']:.2f} | {h['event_clusters']} |"
        )
    lines.extend(
        [
            "",
            "Scores summarize source-qualified event clusters, not probabilities. Unobserved economics remain unresolved.",
            "",
            "### Competing paths and the observations that separate them",
            "",
        ]
    )
    for scenario in state["scenarios"]:
        lines.extend([f"- **{scenario['name']}**: {scenario['definition']}. Evidence balance: {scenario['status']}."])
    lines.extend(
        [
            "",
            "### Evidence lifecycle",
            "",
            str(state.get("evidence_review", {})),
            "",
            "A newly captured old filing is not new economic information. Repeated versions of one economic event do not become independent confirmations.",
            "",
            "### Forecast accountability",
            "",
            f"Registered: {state['prospective']['registered']}. Resolved: {state['prospective']['resolved']}. Skill is not established.",
        ]
    )
    return "\n".join(lines)
