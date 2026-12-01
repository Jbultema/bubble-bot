# Bubble Bot

Structural investment-cycle research for Portfolio Lab. This system asks whether the economics supporting an investment boom are strengthening, deteriorating or simply unobserved. It is not another momentum strategy and has no allocation, sizing or execution authority.

## Run

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install -e . --no-deps
.venv/bin/bubble-bot run-daily-update --workspace ../portfolio-lab --refresh-sources
.venv/bin/python -m streamlit run src/bubble_bot/dashboard.py --server.address 127.0.0.1 --server.port 8517
```

Dashboard: http://localhost:8517. Portfolio Lab: http://localhost:8512. Portfolio Lab's **Update all & publish** captures Bubble Bot after core public-price exports and adds its advisory state to the daily archive and report. No scheduler is installed. Opening either dashboard does not run data jobs.

## Implemented

- Shared, hash-checked Trade Bot prices and Portfolio Lab public context. No account balances, actual holdings, credentials or snapshot pickles are consumed.
- Price damage at multiple horizons, participation, relative leadership, volatility and equal-weight drawdown-mass coverage bounds. Current/frozen market-cap variants require actual reference weights and are not fabricated.
- Twelve separately falsifiable hypotheses, independent economic-event deduplication, opposing evidence, six asynchronous clocks, and explicit unknowns.
- Six competing scenarios plus append-only custom planning scenarios and bounded, seeded funding-shock propagation.
- Source-hashed official issuer-release tables with matched quarterly periods, prior-year comparisons, cash-capex definitions and consolidated-versus-AI separation. Initial curated coverage: Microsoft and Amazon. SEC Company Facts capture and normalization are also implemented; live SEC access returned HTTP 403 in the initial run.
- Calculators for event studies, regularized earnings asymmetry, IPO reference-price trajectories, passive demand/float/ADV, project lifecycle, quality-adjusted task costs, capital returns and matched-credit comparisons. A calculator being implemented does not imply its production dataset exists.
- Persistent thesis snapshots, evidence review deadlines, source-linked daily/weekly reports, and an optional restricted analyst/reviewer command protocol. The default note is deterministic and clearly labeled, not represented as LLM analysis.
- Two interpretable historical market-similarity methods, mature-outcome purging, recovery/control episodes, common-cohort warning diagnostics and chronological comparisons with unconditional baselines.
- Frozen, explicitly registered prospective QQQ drawdown calls, session-correct evaluation, sealed outcomes and optional explicitly elicited probabilities. No historical reconstruction is inserted as an original forecast.
- Desktop/mobile dashboard: current assessment, market/credit, capital economics, scenarios, historical evidence and accountability.
- Availability-bounded historical hypothesis lab: fifteen economic cases, expansion controls, source-byte receipts, quarantined cells, nine fixed publication-lag/threshold sensitivities, false alarms, misses, benchmark returns, and a separate reconstructed Cycle Tracker audit.
- Public-only ecosystem evidence from Portfolio Lab: all captured macro series, native operating facts, frozen trading controls, positioning, dated news, and explicit phase conflicts. A reviewed narrative remains advisory, never a new allocation vote.

## Research Status

This is an operational **advisory research release with partial structural coverage**, not a validated bubble predictor. Price analogs cannot establish telecom-style overbuild. The first chronological analog study underperformed its contemporaneous baselines; no allocation overlay is justified. The dashboard exposes that result rather than selecting a favorable method.

Issuer cash-spending growth is counterevidence to an already-underway contraction at those issuers, not proof of sustainable AI ROIC or a prediction that future budgets cannot fall. Consolidated FCF is not AI profitability. Old disclosures newly captured by this system are not new announcements.

Missing inputs remain visible: AI issuer spreads/project terms, private financing, utilization, quality-adjusted pricing histories, original-vintage macro and consensus, delisted investment-cycle cohorts, and a qualified dot-com/telecom history. No calibrated scenario probabilities or independently validated structural skill are claimed. Check the dashboard's price-close and capture dates; it does not relabel stale prices as current.

## Commands

```sh
.venv/bin/bubble-bot status
.venv/bin/bubble-bot daily-review
.venv/bin/bubble-bot weekly-review
.venv/bin/bubble-bot refresh-issuer-releases
.venv/bin/bubble-bot refresh-sec
.venv/bin/bubble-bot import-evidence --file evidence.json
.venv/bin/bubble-bot create-scenario --file scenario.json
.venv/bin/bubble-bot historical-analogs
.venv/bin/bubble-bot validate-history
.venv/bin/bubble-bot capture-index-history
.venv/bin/bubble-bot research-hypotheses --trade-root ../trade-bot
.venv/bin/bubble-bot register-forecast --horizon 60 --loss-threshold .10
.venv/bin/bubble-bot evaluate-forecasts
.venv/bin/bubble-bot publish-state
```

Prospective registration is refused with stale price evidence. Calls originate from the first actual exchange close after registration; outcomes require every subsequent session and remain sealed against later price revisions. `publish-state` returns the verified advisory artifact; it never changes another bot's allocation.

## Verification

```sh
.venv/bin/python -m pytest -q
.venv/bin/ruff check src tests scripts
.venv/bin/python scripts/check_dashboard.py
```

Browser QA uses installed Google Chrome on macOS and never presses refresh, forecast-registration or scenario-save controls. Generated captures, SQLite evidence, historical artifacts and browser screenshots remain local under ignored `data/` and `reports/`.

See [Architecture and Boundaries](docs/architecture.md), [Research Protocol](docs/research_protocol.md), and [Analyst Protocol](docs/analyst_protocol.md).

See [Historical Hypothesis Lab](docs/historical_hypothesis_lab.md) for study definitions, initial findings, and the explicitly approved Codex analyst workflow.
