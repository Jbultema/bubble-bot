import json

import numpy as np
import pandas as pd
import pytest

from bubble_bot.contracts import digest, now
from bubble_bot.features import compute
from bubble_bot.issuer_releases import amount, table_cell
from bubble_bot.pipeline import calendar, latest, run
from bubble_bot.research import evaluate_warnings, replay_recent
from bubble_bot.store import Store
from bubble_bot.structural import earnings_asymmetry, project_transition, relative_credit, task_economics


@pytest.mark.parametrize("text,value", [("(35,095", -35095), ("$1,234.5", 1234.5), ("(20)", -20), ("0", 0)])
def test_financial_amounts(text, value):
    assert amount(text) == value


@pytest.mark.parametrize("text", ["nan", "inf", "not reported", "--"])
def test_invalid_financial_amounts(text):
    with pytest.raises(ValueError):
        amount(text)


def test_quarterly_table_does_not_pick_ytd():
    table = pd.DataFrame(
        [
            [None, "Three Months Ended September 30", "Nine Months Ended September 30"],
            [None, "2026", "2026"],
            ["Revenue", "100", "999"],
        ]
    )
    assert table_cell([table], "Revenue", 2026) == 100
    assert table_cell([table, table.copy()], "Revenue", 2026) == 100
    changed = table.copy()
    changed.iloc[2, 1] = 101
    with pytest.raises(ValueError, match="found 2"):
        table_cell([table, changed], "Revenue", 2026)


def test_no_year_match_fails_closed():
    with pytest.raises(ValueError):
        table_cell([pd.DataFrame([["Revenue", 100]])], "Revenue", 2026)


def test_project_announcement_not_operational():
    p = project_transition(
        {"project_id": "fixture"},
        {"status": "announced", "evidence_ids": ["a"], "available_at": "2025-01-01T12:00:00Z"},
    )
    assert not p["operational_capacity_confirmed"]
    with pytest.raises(ValueError):
        project_transition(p, {"status": "operational", "evidence_ids": [], "available_at": now()})


def test_credit_benchmarks_must_match():
    with pytest.raises(ValueError):
        relative_credit(5.0, 2.0, issuer_rating="B", benchmark_rating="AAA", currency="USD", benchmark_currency="USD")


def test_quality_adjusted_pricing_includes_retries_and_review():
    assert task_economics(1.0, 0.5, 2.0, 0.5) == 7.0
    with pytest.raises(ValueError):
        task_economics(1.0, 0.0, 0.0, 0.0)


def test_earnings_tiny_sample_abstains():
    assert earnings_asymmetry([{"surprise": 1, "abnormal_return": 0.01}])["status"] == "insufficient_sample"


def test_custom_scenarios_are_versioned_planning_not_probabilities(tmp_path):
    s = Store(tmp_path / "ledger.sqlite")
    row = {
        "name": "Resilient demand",
        "conditions": "Funded capacity grows alongside sustainable cash generation",
        "horizon_months": 12,
        "probability": None,
        "authority": "planning_only",
    }
    first = s.save_scenario(row)
    second = s.save_scenario({**row, "prior_revision_id": first["id"], "horizon_months": 24})
    assert len(s.scenarios()) == 2 and second["id"] != first["id"]
    with pytest.raises(ValueError):
        s.save_scenario({**row, "probability": 0.9})
    s.close()


def test_prospective_resolution_sealed_after_revisions(tmp_path, monkeypatch):
    monkeypatch.setattr("bubble_bot.store.now", lambda: "2020-01-02T22:00:00Z")
    s = Store(tmp_path / "ledger.sqlite")
    s.freeze(
        {
            "created_at": "2020-01-02T22:00:00Z",
            "authority": "research_only",
            "target": "QQQ_further_close_loss",
            "horizon_sessions": 5,
            "loss_threshold": 0.1,
            "probability": 0.3,
        }
    )
    dates = calendar().sessions_in_range("2020-01-03", "2020-01-10").tz_localize(None)
    p = pd.Series([100, 99, 98, 88, 90, 91], index=dates)
    result = s.evaluate(p, calendar(), as_of="2020-01-10T22:00:00Z")
    assert result[0]["outcome"] is True and result[0]["brier"] == pytest.approx(0.49)
    changed = s.evaluate(p * pd.Series([1, 2, 2, 2, 2, 2], index=dates), calendar(), as_of="2020-01-11T22:00:00Z")
    assert changed == result
    s.close()


def test_prospective_missing_session_does_not_mature(tmp_path, monkeypatch):
    monkeypatch.setattr("bubble_bot.store.now", lambda: "2020-01-02T22:00:00Z")
    s = Store(tmp_path / "ledger.sqlite")
    s.freeze(
        {
            "created_at": "2020-01-02T22:00:00Z",
            "authority": "research_only",
            "target": "QQQ_further_close_loss",
            "horizon_sessions": 5,
            "loss_threshold": 0.1,
            "probability": None,
        }
    )
    p = pd.Series(100.0, index=pd.to_datetime(["2020-01-03", "2020-01-06", "2020-01-07", "2020-01-08", "2020-01-10"]))
    assert s.evaluate(p, calendar(), as_of="2020-01-10T22:00:00Z") == []
    s.close()


def fixture_prices():
    dates = calendar().sessions_in_range("2018-01-01", "2026-01-01").tz_localize(None)
    p = np.exp(np.arange(len(dates)) * 0.0002 + np.sin(np.arange(len(dates)) / 15) * 0.03)
    return pd.DataFrame({"SPY": 100 * p, "QQQ": 90 * p}, index=dates)


def test_pipeline_and_prior_thesis_are_reproducible(tmp_path, monkeypatch):
    prices = fixture_prices()
    monkeypatch.setattr(
        "bubble_bot.pipeline.shared_inputs", lambda *a, **kw: (prices, {}, {"hashes": {}, "capture_time": now()})
    )
    first = run(tmp_path, tmp_path)
    second = run(tmp_path, tmp_path, cadence="weekly")
    state, folder = latest(tmp_path)
    assert folder == second and state["prior_run_id"] == first.name
    assert len(pd.read_parquet(second / "thesis_history.parquet")) == 2
    assert "Weekly structural review" in (second / "readout.md").read_text()
    assert state["changes"] == []
    assert digest(first / "state.json") == json.loads((first / "manifest.json").read_text())["artifacts"]["state.json"]


def test_missing_exchange_session_cannot_publish(tmp_path, monkeypatch):
    prices = fixture_prices().drop(fixture_prices().index[300])
    monkeypatch.setattr("bubble_bot.pipeline.shared_inputs", lambda *a, **kw: (prices, {}, {"hashes": {}}))
    with pytest.raises(ValueError, match="exchange sessions"):
        run(tmp_path, tmp_path)
    assert not (tmp_path / "reports/latest.json").exists()


def test_recent_replay_is_never_presented_as_original_forecasts():
    prices = fixture_prices()
    features = compute(prices)
    rows = replay_recent(features, prices)
    assert len(rows) == 40 and not any(r["original_forecast"] for r in rows)
    assert all(r["structural_clock"] == "unknown" for r in rows)
    results = evaluate_warnings(features, prices)
    assert len({r["n"] for r in results}) == 1
