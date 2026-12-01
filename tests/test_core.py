import copy

import numpy as np
import pandas as pd
import pytest

from bubble_bot.adapters import credit_state, latest_completed, verified_file
from bubble_bot.analyst import analyze, validate_note
from bubble_bot.assessment import assess, hypothesis_scores
from bubble_bot.contracts import AUTHORITY, digest, now, verify_run, write_json
from bubble_bot.features import SECTORS, compute, damage_mass, snapshot, validate_prices
from bubble_bot.pipeline import calendar
from bubble_bot.research import forward_outcome, match_analogs
from bubble_bot.store import Store
from bubble_bot.structural import (
    capital_efficiency,
    event_session,
    event_study,
    incremental_roic,
    ipo_trajectory,
    passive_demand,
    propagate,
)


@pytest.fixture
def prices():
    dates = calendar().sessions_in_range("2015-01-01", "2025-12-31").tz_localize(None)
    rng = np.random.default_rng(42)
    common = rng.normal(0.0003, 0.012, len(dates))
    return pd.DataFrame(
        {
            t: 100 * np.exp(np.cumsum(common + rng.normal(0, 0.003, len(dates))))
            for t in ["SPY", "QQQ", "RSP", "SMH", *SECTORS]
        },
        index=dates,
    )


@pytest.fixture
def evidence():
    return {
        "event_id": "financing-001",
        "source_url": "https://www.sec.gov/Archives/example",
        "source_sha256": "a" * 64,
        "observation_at": "2025-01-01T12:00:00Z",
        "published_at": "2025-01-02T12:00:00Z",
        "available_at": "2025-01-02T12:01:00Z",
        "statement_type": "reported_claim",
        "summary": "Fixture financing event, not a real issuer observation",
        "pillar": "P07",
        "source_tier": 1,
        "verification": "verified",
        "impacts": [{"hypothesis": "H07", "direction": 1, "strength": 0.8}],
    }


def test_drawdown_mass_missing_is_not_zero():
    dd = pd.DataFrame({"A": [-0.3], "B": [np.nan]})
    result = damage_mass(dd).iloc[0]
    assert result.coverage == 0.5
    assert pd.isna(result.mass_20)
    assert result.lower_20 == 0.5 and result.upper_20 == 1


def test_frozen_weights_do_not_drop_damaged_company():
    result = damage_mass(pd.DataFrame({"A": [-0.8], "B": [0.0]}), {"A": 9, "B": 1})
    assert result.mass_50.iloc[0] == 0.9


@pytest.mark.parametrize("weights", [{"A": -1}, {"A": np.nan}, {"A": np.inf}, {"A": 0}, {}])
def test_invalid_weights_rejected(weights):
    with pytest.raises(ValueError):
        damage_mass(pd.DataFrame({"A": [-0.1]}), weights)


def test_prefix_invariance(prices):
    full = compute(prices)
    prefix = compute(prices.iloc[:1500])
    pd.testing.assert_frame_equal(full.iloc[:1500], prefix)


def test_price_drawdown_independent_calculation(prices):
    features = compute(prices)
    value = prices.QQQ.iloc[-1] / prices.QQQ.tail(126).max() - 1
    assert features["QQQ.dd126"].iloc[-1] == pytest.approx(value)


@pytest.mark.parametrize("kind", ["negative", "zero", "duplicate", "descending", "infinite"])
def test_bad_prices_fail_closed(prices, kind):
    p = prices.copy()
    if kind in {"negative", "zero", "infinite"}:
        p.iloc[-1, 0] = {"negative": -1, "zero": 0, "infinite": np.inf}[kind]
    elif kind == "duplicate":
        p = pd.concat([p, p.tail(1)])
    else:
        p = p.iloc[::-1]
    with pytest.raises(ValueError):
        validate_prices(p)


def test_evidence_dedup_and_availability(tmp_path, evidence):
    s = Store(tmp_path / "store.sqlite")
    a = s.add(evidence)
    assert s.add(evidence) == a
    assert not s.evidence("2025-01-02T12:00:59Z")
    assert len(s.evidence("2025-01-02T12:01:00Z")) == 1
    s.close()


def test_syndicated_sources_do_not_multiply_support(tmp_path, evidence):
    s = Store(tmp_path / "store.sqlite")
    for i in range(10):
        s.add({**evidence, "source_url": f"https://example.com/article/{i}"})
    h = next(h for h in hypothesis_scores(s.evidence(now())) if h["id"] == "H07")
    assert h["event_clusters"] == 1 and h["support"] == 0.8
    s.close()


def test_counterevidence_is_first_class(tmp_path, evidence):
    s = Store(tmp_path / "store.sqlite")
    s.add(evidence)
    item = copy.deepcopy(evidence)
    item["event_id"] = "repair"
    item["impacts"][0]["direction"] = -1
    s.add(item)
    h = next(h for h in hypothesis_scores(s.evidence(now())) if h["id"] == "H07")
    assert h["assessment"] == "contested" and h["net"] == 0
    s.close()


@pytest.mark.parametrize(
    "field,value",
    [
        ("available_at", "2099-01-01T00:00:00Z"),
        ("published_at", "2025-01-03T00:00:00Z"),
        ("source_url", "http://example.com"),
        ("source_url", "https://user:password@example.com"),
        ("source_sha256", "not-a-hash"),
        ("statement_type", "proven_prediction"),
        ("available_at", "2025-01-02"),
    ],
)
def test_evidence_adversarial_inputs(tmp_path, evidence, field, value):
    s = Store(tmp_path / "store.sqlite")
    with pytest.raises(ValueError):
        s.add({**evidence, field: value})
    s.close()


def test_unverified_news_never_moves_hypotheses(tmp_path, evidence):
    s = Store(tmp_path / "store.sqlite")
    s.add({**evidence, "verification": "unverified"})
    assert all(h["assessment"] == "unassessed" for h in hypothesis_scores(s.evidence(now())))
    s.close()


def test_weak_sources_never_move_hypotheses(tmp_path, evidence):
    s = Store(tmp_path / "store.sqlite")
    s.add({**evidence, "source_tier": 5})
    assert all(h["assessment"] == "unassessed" for h in hypothesis_scores(s.evidence(now())))
    s.close()


def test_missing_structural_data_does_not_imply_bust(prices):
    features = compute(prices)
    state = assess(snapshot(prices, features), {"status": "unavailable"}, [])
    assert state["structural_vulnerability"]["classification"] == "not assessable"
    assert state["cycle_clocks"]["Industrial investment"]["stage"] == "unknown"
    assert state["authority"] == AUTHORITY and state["target_holdings"] == {}
    assert all(s["calibrated_probability"] is None for s in state["scenarios"])


@pytest.mark.parametrize("method", ["diagonal", "mahalanobis"])
def test_analogs_mature_before_query_and_do_not_peek(prices, method):
    f = compute(prices)
    cutoff = prices.index[-200]
    a = match_analogs(f, prices, cutoff=cutoff, method=method)
    modified = prices.copy()
    modified.loc[modified.index > cutoff] *= 100
    b = match_analogs(compute(modified), modified, cutoff=cutoff, method=method)
    assert a == b
    assert len({r["episode"] for r in a["matches"]}) == len(a["matches"])
    for row in a["matches"]:
        assert prices.index.get_loc(pd.Timestamp(row["date"])) + 60 < prices.index.get_loc(cutoff)


def test_forward_outcome_is_not_own_drawdown():
    result = forward_outcome(pd.Series([100, 110, 90, 105]), 3)
    assert result["return"] == pytest.approx(0.05)
    assert result["additional_drawdown"] == pytest.approx(-0.1)
    assert result["own_max_drawdown"] == pytest.approx(90 / 110 - 1)
    assert forward_outcome(pd.Series([100, np.nan, 90]), 2) is None


def test_credit_current_vintage_not_historical():
    context = {"macro": {"captured_at_utc": "2026-01-01T00:00:00Z", "series": []}}
    assert credit_state(context, "2025-01-01T00:00:00Z")["status"] == "unavailable"


def test_holidays_and_early_close():
    cal = calendar()
    assert str(latest_completed(cal, "2026-11-27T18:16:00Z").date()) == "2026-11-27"
    assert str(latest_completed(cal, "2026-11-27T18:10:00Z").date()) == "2026-11-25"
    assert str(latest_completed(cal, "2026-11-26T22:00:00Z").date()) == "2026-11-25"


def test_after_hours_event_alignment():
    assert str(event_session(calendar(), "2026-11-25T22:00:00Z").date()) == "2026-11-27"


def test_consolidated_metrics_do_not_become_ai_roic():
    r = capital_efficiency(100, 30, 40, 12, 60)
    assert r["fcf_margin"] == 0.1 and r["roic"] == 0.2
    assert not r["ai_economics_established"]
    assert incremental_roic(10, 5, 100, 100) is None


def test_ipo_reference_prices_are_distinct():
    p = pd.Series([100, 90, 70], index=pd.date_range("2020-01-01", periods=3))
    r = ipo_trajectory(p, {"offering": 50, "first_close": 100})
    assert r["offering"]["latest_return"] == pytest.approx(0.4)
    assert r["first_close"]["latest_return"] == pytest.approx(-0.3)


def test_passive_demand_uses_float_and_adv():
    r = passive_demand(1e9, 0, 0.01, 10, 1e7, 1e6)
    assert r["flow_to_float"] == 0.1 and r["flow_to_adv"] == 10


def test_event_study_fit_excludes_event_outcome():
    rng = np.random.default_rng(12)
    market = pd.Series(rng.normal(0, 0.01, 200), index=pd.bdate_range("2020-01-01", periods=200))
    asset = 0.001 + 2 * market
    asset.iloc[150:170] += 0.02
    r = event_study(asset, market, market.index[150])
    assert r["beta"] == pytest.approx(2)
    assert r["car"] == pytest.approx(0.4)


def test_propagation_bounded_with_cycles_and_reproducible():
    args = (["A", "B"], [("A", "B", 0.1, 0.8), ("B", "A", 0.2, 0.9)], 0.3)
    r = propagate(*args)
    assert r == propagate(*args)
    assert all(0 <= row["p10"] <= row["median"] <= row["p90"] <= 0.3 for row in r.values())
    with pytest.raises(ValueError):
        propagate(["A", "B"], [("A", "B", 0.1, 0.5)] * 2, 0.3)


def test_immutable_manifest_detects_mutation(tmp_path):
    write_json(tmp_path / "state.json", {"producer": "bubble-bot", "authority": AUTHORITY})
    write_json(
        tmp_path / "manifest.json",
        {"authority": AUTHORITY, "artifacts": {"state.json": digest(tmp_path / "state.json")}},
    )
    verify_run(tmp_path)
    write_json(tmp_path / "state.json", {"producer": "other"})
    with pytest.raises(ValueError):
        verify_run(tmp_path)


def test_path_escape_rejected(tmp_path):
    with pytest.raises(ValueError):
        verified_file(tmp_path, "../escape", {"../escape": "a" * 64})


def test_forecasts_cannot_be_backdated(tmp_path):
    s = Store(tmp_path / "store.sqlite")
    with pytest.raises(ValueError):
        s.freeze({"created_at": "2020-01-01T00:00:00Z"})
    s.close()


def test_forecasts_frozen_not_rewritten(tmp_path):
    s = Store(tmp_path / "store.sqlite")
    row = {
        "created_at": now(),
        "authority": "research_only",
        "target": "QQQ_further_close_loss",
        "horizon_sessions": 20,
        "loss_threshold": 0.1,
        "probability": None,
    }
    id1 = s.freeze(row)
    assert s.freeze(row) == id1 and len(s.forecasts()) == 1
    s.close()


@pytest.mark.parametrize("probability", [float("nan"), -1, 1, True, "0.5"])
def test_invalid_forecast_probabilities(tmp_path, probability):
    s = Store(tmp_path / "store.sqlite")
    with pytest.raises(ValueError):
        s.freeze(
            {
                "created_at": now(),
                "authority": "research_only",
                "target": "QQQ_further_close_loss",
                "horizon_sessions": 20,
                "loss_threshold": 0.1,
                "probability": probability,
            }
        )
    s.close()


def test_narration_rejects_invented_numbers():
    note = {
        "headline": "A view",
        "sections": [{"title": "Evidence", "paragraphs": [{"text": "Loss was 30%", "fact_ids": ["x"]}]}] * 5,
    }
    with pytest.raises(ValueError):
        validate_note(note, {"x": {"display": "unknown"}})


def test_narration_rejects_fake_citations():
    note = {
        "headline": "A view",
        "sections": [{"title": "Evidence", "paragraphs": [{"text": "[[fake]]", "fact_ids": ["x"]}]}] * 5,
    }
    with pytest.raises(ValueError):
        validate_note(note, {"x": {"display": "unknown"}})


def test_grounded_analyst_cannot_invent_probability(prices):
    features = compute(prices)
    state = assess(snapshot(prices, features), {"status": "unavailable"}, [])
    state |= {
        "market": snapshot(prices, features),
        "credit": {"status": "unavailable"},
        "run_id": "fixture",
        "analogs": {"matches": []},
        "changes": [],
    }
    note = analyze(state)
    assert note["mode"] == "deterministic_evidence_note"
    assert "probability" not in note["note"]


def test_ecosystem_tokens_are_scalar_with_separate_provenance(prices):
    from bubble_bot.analyst import fact_pack

    market = snapshot(prices, compute(prices))
    state = assess(market, {"status": "unavailable"}, [])
    state |= {"market": market, "credit": {"status": "unavailable"}, "run_id": "fixture", "analogs": {"matches": []}, "changes": [],
        "ecosystem": {"bots": [{"system": "swing-trader", "label": "Swing ETF control", "selection_cadence": "monthly",
                                   "reason": "scheduled_selection_held", "as_of": "2026-11-27", "last_target_change": "2026-10-30"}],
                      "macro": [{"Series": "YIELD", "Latest": 2.79, "Indicator": "Real yield", "Observed": "2026-11-27",
                                 "Age / days": 0, "Source": "https://example.org/yield", "Vintage": "revised capture"}],
                      "cycle_tracker": [{"market_date": "2026-11-25", "phase": "early_unwind", "prose_phase": "normal_cycle", "phase_conflict": True}]}}
    facts = fact_pack(state)
    assert facts["macro.series.YIELD"]["display"] == "2.79"
    assert facts["macro.series.YIELD"]["observed"] == "2026-11-27"
    assert facts["bot.swing-trader.behavior"]["display"] == "scheduled selection held"
    assert facts["cycle.0.phase"]["display"] == "early unwind"
    assert facts["cycle.0.phase"]["phase_conflict"] is True
